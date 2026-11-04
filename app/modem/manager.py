import asyncio
import logging
import os
import re
import time
import sqlite3
from dataclasses import dataclass
from datetime import timezone
from pathlib import Path

from app.config import settings
from app.settings_store import store
from app.modem.at_commands import ATSerial, ATCommandError, ModemFailure, ModemTransportError
from app.modem.delivery_dispatch import spawn_delivery_dispatch
from app.modem.dispatch import dispatch_inbound
from app.modem.errors import is_retryable
from app.modem.health import ModemHealth, COOLDOWN, HARD, OK, SOFT, STALL, TRANSPORT, WAIT
from app.modem.attribution import ATTRIBUTED, BY_RECENCY, UNPLACED, attribute
from app.modem import calls
from app.modem.calls import CallWatch
from app.verification import placement, refusals, routes, rule, ucaller
from app.lookup.operator import cached_operator, resolve_within_bound
from app.verification.dispatch import announce_verification_outcomes
from app.verification.probes import build_probes
from app.modem.parser import (
    parse_cds, parse_cds_pdu, is_cds_pdu_header, parse_clip, parse_cmti, parse_cmgr_pdu, parse_cmgl_pdu, describe_tp_status,
    classify_at_outcome, VALUE, FAILURE,
)
from app.phone import validate_and_normalize
from app.modem.pdu import decode_deliver, inbound_pdu_key
from app.modem.pdu_encode import encode_submit
from app.modem import assembler
from app.modem.voice_route import VoiceRouteWatch
from app.modem.diag import (
    decode_cpin, decode_reg, decode_csq, decode_cops,
    decode_csca, decode_qnwinfo, decode_qcsq, decode_clip, decode_clip_test,
    decode_servicedomain, decode_cireg, decode_qcfg_ims, summarise_for_alert,
    ALERT_KEYS,
)
from app.db import queries
from app.alerting import notify

logger = logging.getLogger(__name__)


def _as_stored_time(value) -> str | None:
    """An aware datetime as the UTC string SQLite's own `CURRENT_TIMESTAMP` writes, so
    the ledger's timestamps compare with every other timestamp in this database."""
    if value is None:
        return None
    return value.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


# A code is four digits and nothing around it. Written with lookarounds rather than `\b`
# so that a longer run of digits — an order number, a time — is not mined for a code it
# happens to contain.
_FOUR_DIGITS = re.compile(r"(?<!\d)\d{4}(?!\d)")


def _redacted(text: str, codes: set[str] | None) -> str:
    """The message with any code currently live for this number taken out.

    Only codes that are actually live, so an ordinary message that happens to contain four
    digits — a time, a flat number, an amount — reaches the operator as written. A
    redaction that ate every message would have hidden a feature rather than protected a
    secret.
    """
    if not codes:
        return text
    return _FOUR_DIGITS.sub(
        lambda m: "****" if m.group(0) in codes else m.group(0), text)


def _is_permanent_status(code: int) -> bool:
    """GSM 03.40 TP-Status: 0x40–0x5F = permanent error (SC stops trying)."""
    return 0x40 <= code <= 0x5F


# The PDU line of a PDU-mode delivery report, and how long it may trail its `+CDS: <len>`
# header before the header is given up on as a lost report.
_HEX_LINE = re.compile(r"^(?:[0-9A-Fa-f]{2})+$")
_CDS_PDU_WAIT = 5.0

_WD_INTERVAL = 60
_WD_FAIL_THRESHOLD = 3
_WD_HARD_RESET_COOLDOWN = 1800
_WD_HARD_RESET_SETTLE = 40

# Ceiling on one recovery. It is not just the AT commands: recovery must first take the
# serial port, which a six-part send can hold for `max_sms_parts` x (prompt + response +
# drain) — minutes. Without a stated ceiling the gate-closed window is unbounded and the
# sender's backstop below would be a number picked against nothing.
_RECOVERY_TIMEOUT = 300.0
# `AT+COPS=0` acknowledges a request to reselect, not a completed attach. Sending during
# the reattach produces precisely the failures recovery exists to stop.
_RECOVERY_SETTLE = 30.0
_RECOVERY_POLL = 2.0
# How long to wait before re-checking a message held back because the modem is off the
# network. The outages seen in production last a minute or two, so re-checking on the
# shortest configured backoff step is the natural granularity.
_HOLD_RETRY_FALLBACK = 30
# Backstop for a gate that never reopens. Derived from the ceiling above rather than
# guessed, and necessarily longer than _WD_HARD_RESET_SETTLE, since the hard path keeps
# sending suspended until the process exits. Not a scheduling knob — an escape hatch.
_SEND_GATE_TIMEOUT = _RECOVERY_TIMEOUT + _RECOVERY_SETTLE + 60.0

# How the linker paces itself while there is no modem. Attempts never stop — the gateway
# has no remedy beyond waiting for the device, so a budget that expires would only
# convert waiting into giving up — but they widen towards a ceiling, because a device
# absent for hours must cost neither the processor nor the journal. The ceiling is
# generous on purpose: a device that returns is noticed within it, and nothing else is
# waiting on the difference.
_LINK_RETRY_BASE = 3.0
_LINK_RETRY_CEILING = 60.0

# How long a deduplication key is kept. It guards against re-reading a copy still in
# modem memory, and that copy is deleted by the first scan that recognises the key — so a
# week outlives what it guards by a wide margin, while keeping the table from growing
# without end.
_INBOUND_SEEN_RETENTION = 7 * 24 * 3600

# How long a delivery-report record is kept. Thirty days, so the decision to turn
# `delivery_report_strict_attribution` on is taken against a full window of real
# evidence rather than against an argument — the ledger is what answers "how many
# contradictions did we record while the switch was off".
_DELIVERY_REPORT_RETENTION = 30 * 24 * 3600

# Per attempt, on top of its scheduled delay: the failing exchange itself (a prompt
# timeout plus the drain, or a full response timeout) and one retry-scheduler tick.
_ATTEMPT_ALLOWANCE = 60
# One episode of waiting for the serial port behind a long multipart send, which holds
# it for `max_sms_parts` x (prompt + response + drain).
_PORT_CONTENTION_ALLOWANCE = 240


def _hard_reset_marker() -> Path:
    return Path(settings.db_path).parent / "modem_hard_reset_at"


def _hard_reset_on_cooldown() -> bool:
    p = _hard_reset_marker()
    if not p.exists():
        return False
    try:
        return (time.time() - float(p.read_text().strip())) < _WD_HARD_RESET_COOLDOWN
    except (ValueError, OSError):
        return False


def _mark_hard_reset() -> None:
    try:
        _hard_reset_marker().write_text(str(time.time()))
    except OSError:
        pass


# The budget most of these deserve: a register read the firmware answers out of its own
# memory, where two seconds is already generous.
_DIAG_LOCAL = 2.0
# (key, command, decoder, timeout). The timeout is per row rather than one flat number
# so that a row which genuinely costs more has somewhere to say so. No row needs that
# today: `clip` was given a larger budget on the theory that it was interrogating the
# network, and the measurement refuted it — given eight seconds it spent all eight and
# still did not answer. It is back on the local budget, because a query that never
# answers must not cost more than one that does, and this sweep also runs on the alert
# path, holding the command port during an incident.
# Asked in two places — the page's sweep and the watchdog's tick — and named once so
# they cannot drift onto two different commands.
_IMS_QUERY = 'AT+QCFG="ims"'

_DIAG_QUERIES = [
    ("sim",        "AT+CPIN?",   decode_cpin,      _DIAG_LOCAL),
    ("eps_reg",    "AT+CEREG?",  decode_reg,       _DIAG_LOCAL),
    ("cs_reg",     "AT+CREG?",   decode_reg,       _DIAG_LOCAL),
    ("ps_reg",     "AT+CGREG?",  decode_reg,       _DIAG_LOCAL),
    ("signal",     "AT+CSQ",     decode_csq,       _DIAG_LOCAL),
    ("operator",   "AT+COPS?",   decode_cops,      _DIAG_LOCAL),
    ("smsc",       "AT+CSCA?",   decode_csca,      _DIAG_LOCAL),
    ("net_info",   "AT+QNWINFO", decode_qnwinfo,   _DIAG_LOCAL),
    ("signal_lte", "AT+QCSQ",    decode_qcsq,      _DIAG_LOCAL),
    # Calling-line identification, asked in two halves because they fail — and cost —
    # differently. `AT+CLIP=?` asks the firmware whether it knows the command at all; it
    # answers out of its own tables, so it stays on the local budget. `AT+CLIP?` reports
    # `<n>,<m>`, and `m` is the NETWORK's provisioning of caller ID on this subscription
    # — the modem has to go and ask, which is why the live modem timed out on it at two
    # seconds while the capability query answered at once.
    # Both are read-only, as this whole sweep is; neither changes modem state.
    ("clip_caps",  "AT+CLIP=?",  decode_clip_test, _DIAG_LOCAL),
    ("clip",       "AT+CLIP?",   decode_clip,      _DIAG_LOCAL),
    # Why a modem that is registered, reports caller ID and receives SMS is still never
    # paged for a voice call. Measured 2026-09-14: inbound SMS lands, an incoming call
    # reaches this modem never, and the caller hears voicemail without one ring — so the
    # two domains have parted, and these read where. `servicedomain` says which domains
    # the module registers for at all; `CIREG` says whether VoLTE is even available as a
    # route; `CEER` may name the last failure in the network's own words.
    ("svc_domain", 'AT+QCFG="servicedomain"', decode_servicedomain, _DIAG_LOCAL),
    ("ims_reg",    "AT+CIREG?",  decode_cireg,     _DIAG_LOCAL),
    # The voice route, read the way this firmware will actually answer. `AT+CIREG?` is
    # refused by this build and `AT+QCFG="ims"` is not, which is the whole reason this
    # row exists — and the two are kept side by side deliberately: the refused one is
    # legible as a refusal now, and a firmware that gains the command starts being
    # reported from its answer with no edit here.
    #
    # Local budget, and the vendor says so rather than us guessing: maximum response
    # time 300 ms (LTE-A(Q) IMS Application Note V1.0 §2.3.1). It is answered out of the
    # module's own memory, and the settings it reports are stored there too.
    ("ims",        _IMS_QUERY,   decode_qcfg_ims,  _DIAG_LOCAL),
    ("last_error", "AT+CEER",    lambda r: {},     _DIAG_LOCAL),
]


@dataclass
class OutgoingMessage:
    message_id: int
    phone: str
    text: str
    app_id: str = ""


class ModemManager:
    def __init__(self, send_port: str, read_port: str, baudrate: int = 115200) -> None:
        self._sender = ATSerial(send_port, baudrate)
        # The port carrying unsolicited results, given the same transport as the command
        # port rather than being opened by hand inside `reader_loop`. It gets the shared
        # failure classification, the shared usable/unusable state and the shared reopen
        # for free — which is the point: two bounded reconnectors, each able to end the
        # process, is the worse failure.
        self._reader_link = ATSerial(read_port, baudrate)
        self._read_port = read_port
        self._baudrate = baudrate
        self._queue: asyncio.Queue[OutgoingMessage] = asyncio.Queue()
        self._inbound_indices: asyncio.Queue[int] = asyncio.Queue()
        self._bg_tasks: set[asyncio.Task] = set()
        # Ids the sender holds queued or in flight. The scheduler skips them, so a
        # message cannot be enqueued twice and sent twice.
        self._held: set[int] = set()
        # Modem belief and the recovery ladder live together in one object: they are one
        # invariant, and spreading them across this class is what let a stall inherit a
        # recovery performed for a different problem.
        self._health = ModemHealth(_WD_FAIL_THRESHOLD, _WD_FAIL_THRESHOLD)
        # The voice route is watched, not recovered: nothing here has a remedy the
        # gateway can carry out, which is why it lives beside the ladder rather than in
        # it. Its episode state dies with the process on purpose — a route already lost
        # at startup is an episode too, and the first reading raises it.
        self._voice_route = VoiceRouteWatch()
        # The registration answer the observation took, handed to the step that follows
        # it in the same tick. Two answers from two moments are not a pair.
        self._pending_poll: tuple[bool, bool] | None = None
        # Which arriving `RING` or `+CLIP` belongs to which call. The modem announces one
        # call many times — fifteen pairs in sixteen seconds, measured — and both things
        # built on this must happen once per call, not once per line.
        self._calls = CallWatch()

    # Thin views onto the health object, kept because this class reads them in several
    # places and because they are what the tests observe.
    @property
    def _modem_gate(self) -> asyncio.Event:
        return self._health.gate

    @property
    def _wd_fails(self) -> int:
        return self._health.fails

    @_wd_fails.setter
    def _wd_fails(self, value: int) -> None:
        self._health.fails = value

    @property
    def _wd_soft_tried(self) -> bool:
        return self._health.soft_tried

    @_wd_soft_tried.setter
    def _wd_soft_tried(self, value: bool) -> None:
        self._health.soft_tried = value

    @property
    def _stalled_ids(self) -> set[int]:
        return self._health.failed_ids

    def _note_send_failure(self, message_id: int, error: str, *, exhausted: bool) -> None:
        self._health.note_send_failure(message_id, error, exhausted=exhausted)

    def _note_send_success(self) -> None:
        self._health.note_send_success()

    def _clear_stall(self) -> None:
        self._health.clear_stall()

    @property
    def _stalled(self) -> bool:
        return self._health.stalled(enabled=store.send_stall_recovery_enabled)

    async def _await_modem_gate(self, what: str = "sending") -> None:
        if self._modem_gate.is_set():
            return
        # Not `capitalize()`: it lowercases the rest, which turns "reading URCs" into
        # "reading urcs" in the one log line an operator reads during an outage.
        logger.info(
            "%s suspended while the modem is recovered", what[0].upper() + what[1:]
        )
        try:
            await asyncio.wait_for(self._modem_gate.wait(), timeout=_SEND_GATE_TIMEOUT)
        except asyncio.TimeoutError:
            logger.warning(
                "Recovery gate still closed after %.0fs — resuming %s anyway",
                _SEND_GATE_TIMEOUT, what,
            )

    async def _await_reattach(self) -> None:
        """Hold on after recovery until the modem is actually back on the network."""
        loop = asyncio.get_event_loop()
        deadline = loop.time() + _RECOVERY_SETTLE
        while loop.time() < deadline:
            # A remedy that could not put the port back has nothing to reattach. Polling
            # a link known to be gone spends the settle period proving it again, and the
            # ladder's next rung — the restart — is waiting on the other side of it.
            if not self._sender.usable:
                return
            try:
                if await self._sender.registration_ok():
                    return
            except Exception:
                pass
            await asyncio.sleep(_RECOVERY_POLL)
        logger.warning(
            "Modem had not re-registered %.0fs after recovery — resuming anyway",
            _RECOVERY_SETTLE,
        )

    async def _recover(self, action, *, reopen: bool = True) -> None:
        """Run a recovery operation with sending suspended.

        Clearing the evidence is part of recovering, not tidiness: a stall only lifts on
        a successful send, and on a quiet gateway there may be nothing to send for an
        hour — the stall would survive untouched and drive the ladder to a service
        restart on evidence already acted upon. Escalating further has to be earned by
        messages failing again.
        """
        self._modem_gate.clear()
        try:
            try:
                await asyncio.wait_for(action(), timeout=_RECOVERY_TIMEOUT)
            except asyncio.TimeoutError:
                logger.error("Recovery did not finish within %.0fs", _RECOVERY_TIMEOUT)
            except Exception:
                # A remedy the gateway could not carry out counts as attempted. Every
                # rung here is an AT command, so a fault that stops AT commands reaching
                # the modem stops every rung — and if that escapes, the step never
                # returns the level that ends the process. Escalation must not depend on
                # the modem cooperating with its own recovery.
                logger.exception("Recovery could not be carried out — counting it as attempted")
            if reopen:
                await self._await_reattach()
        finally:
            self._clear_stall()
            if reopen:
                self._modem_gate.set()

    def _notify_reopened(self, reopened: list[ATSerial], seconds: float) -> None:
        detail = ", ".join(
            f"{link.port} (reopen #{link.reopens})" for link in reopened
        )
        logger.info("Link restored in %.0fs — %s", seconds, detail)
        notify(
            "link",
            f"restored after {seconds:.0f}s without restarting — {detail}",
            dedup_extra=",".join(link.port for link in reopened),
        )

    def _drop_queued_inbound_indices(self) -> None:
        """Discard indexes announced before the outage; the scan supersedes them.

        They cannot stand in for the scan — they describe what was announced before the
        link died, not what arrived while nothing was listening — and reading them
        afterwards means reading slots the scan has just emptied and the modem is free to
        refill.
        """
        dropped = 0
        while True:
            try:
                self._inbound_indices.get_nowait()
            except asyncio.QueueEmpty:
                break
            self._inbound_indices.task_done()
            dropped += 1
        if dropped:
            logger.info(
                "Dropped %d inbound index(es) superseded by the inbox scan", dropped
            )

    @property
    def link_in_service(self) -> bool:
        """Both ports open and initialised — the condition `ensure_link` restores."""
        return self._sender.in_service and self._reader_link.in_service

    @property
    def can_transmit(self) -> bool:
        """Whether this gateway's SIM can send. The command port, and only it.

        Split out of `link_in_service` on 21.09.2026 because two rungs hold on the two
        directions and the conjunction made them one question. `sms_out` is the gateway
        sending; `sms_in` is the subscriber sending to us. Asking both of them "are both
        ports up" meant `sms_in` could never be offered once `sms_out` was — it sits
        last in the offer order and is dropped whenever anything earlier proves itself,
        so an identical precondition retires it outright.
        """
        return self._sender.in_service

    @property
    def can_receive(self) -> bool:
        """Whether an SMS addressed to this gateway would be read. The URC port.

        The same link `+CMTI` arrives on, which is what `scan_inbox` and the reader loop
        wait for. A sender port that is gone does not stop a message arriving here, and
        that state — receive but not transmit — is the one in which asking the person to
        text us is the right offer rather than the dear one.
        """
        return self._reader_link.in_service

    @property
    def caller_id_held(self) -> bool:
        """Whether the gateway holds the caller-ID subscription on the link in service.

        Its own record, not a question put to the modem — `AT+CLIP?` does not answer on
        this device. Exposed here because the `call_in` rung's precondition asks it, and a
        chooser reaching into the serial object for it would be reaching past the one
        actor that owns the ports.
        """
        return self._sender.caller_id_subscribed

    def suspend_until_linked(self) -> None:
        """Close the gate before any loop starts, unless the link is already up.

        The gate starts open, which was right when startup would not finish until the
        link was up. Now the loops start first, so without this a sender could claim a
        message in the moment before the linker has opened anything — and every loop that
        waits on the gate would sail past it into a port that does not exist.
        """
        if not self.link_in_service:
            self._modem_gate.clear()

    # `connect()` used to live here: open the command port, run the init sequence, and let
    # `lifespan` await the whole thing before serving. It is gone rather than merely
    # unused, because leaving it would leave two ways to establish the link — and the two
    # it replaced had already drifted once, when the startup wait and the reopen budget
    # had to be pinned to each other by hand after a prod incident. `ensure_link` below is
    # the only way in now.

    async def linker_loop(self) -> None:
        """Own bringing the link up, for as long as the process runs.

        This is where the link now comes from. It used to come from startup, which made a
        reachable modem a precondition for serving HTTP at all: an unplugged device meant
        uvicorn never listened and the console answered `502 Bad Gateway` — taking away
        the one page that could have explained the fault.

        It is also the only actor that establishes the link. The watchdog no longer has a
        rung for a missing port, so there is nothing here to race: one loop closes the
        gate, restores both ports, and opens it again.

        Attempts do not stop. The old reopen budget ended in a process restart, and a
        restart cannot reopen a device that is not plugged in — its only observable effect
        was to spend the supervisor's restart limits until it gave up altogether, which is
        the indefinite outage the spec warns about.
        """
        logger.info("Linker started")
        delay = _LINK_RETRY_BASE
        announced = False
        while True:
            if self.link_in_service:
                announced = False
                delay = _LINK_RETRY_BASE
                await self._wait_for_link_lost()
                continue
            await self._recover(self.ensure_link)
            if self.link_in_service:
                continue
            if not announced:
                # After the first attempt has failed, never before it. Every start begins
                # with the link down, so announcing on entry would fire on every deploy
                # and every restart — and it did, in the 48 milliseconds between this loop
                # starting and the port opening. An alert that cries wolf on a healthy
                # gateway is worth less than none.
                #
                # Once per episode, not once per attempt: the gateway can no longer
                # announce an unreachable modem by dying, so this is the only thing that
                # says so, and a notification per attempt is how an operator learns to
                # stop reading them.
                announced = True
                logger.error("No modem: the link is not in service — retrying until it is")
                notify("link", f"modem not detected on {self._sender.port} — retrying",
                       dedup_extra="absent")
            await asyncio.sleep(delay)
            delay = min(delay * 2, _LINK_RETRY_CEILING)

    async def _wait_for_link_lost(self) -> None:
        """Sleep until either port reports itself gone, or a poll interval passes.

        The interval is the backstop: a port can stop being in service without anyone
        setting the event — nothing sets it when a reconnect leaves the link half up.
        """
        waiters = [
            asyncio.ensure_future(link.link_lost.wait())
            for link in (self._sender, self._reader_link)
        ]
        try:
            await asyncio.wait(
                waiters, timeout=_LINK_RETRY_CEILING,
                return_when=asyncio.FIRST_COMPLETED,
            )
        finally:
            for waiter in waiters:
                waiter.cancel()
            # Taken, so a link that is back does not spin this loop on a stale event.
            self._sender.link_lost.clear()
            self._reader_link.link_lost.clear()

    async def ensure_link(self) -> bool:
        """Bring the link into service: open both ports, initialise, reconcile the inbox.

        One operation with one definition of done, used the first time the link comes up
        and every time it comes back. This is what the process restart used to do for
        free — it was the remedy that reliably worked precisely because it did all of this
        in one sweep — so retiring the restart without gathering the work here would
        remove a crude remedy and put nothing in its place.

        Reports failure by returning False rather than raising: an attempt that did not
        succeed is an ordinary outcome with another attempt waiting, not an error worth a
        traceback.
        """
        started = time.monotonic()
        reopened: list[ATSerial] = []
        if not self._sender.in_service:
            if not await self._sender.reconnect():
                return False
            reopened.append(self._sender)
        if not self._reader_link.in_service:
            # Second, and without an init sequence of its own — it has no writer, so it
            # cannot issue commands at all; the URC subscription that matters is applied
            # through the command port above and takes effect for both. The ordering is
            # deliberate: the subscription is back in place before this port starts
            # listening for what it produces.
            if not await self._reader_link.reconnect(init=False):
                return False
            reopened.append(self._reader_link)
        # The reconciliation the restart used to provide for free, and the reason this
        # would otherwise make inbound delivery *worse* than the restart it replaces: SMS
        # accumulate in modem memory while the link is down, and the +CMTI announcing them
        # go with the link. Without this they would sit unread until some later restart.
        self._drop_queued_inbound_indices()
        await self.scan_inbox()
        if reopened:
            # One notification, once the outcome is known, in place of one per step on the
            # way there. Three red alerts for a pause that healed itself in fourteen
            # seconds is how an operator learns to stop reading them.
            self._notify_reopened(reopened, time.monotonic() - started)
        return True

    async def disconnect(self) -> None:
        await self._sender.close()
        await self._reader_link.close()

    async def enqueue(self, message_id: int, phone: str, text: str, app_id: str = "") -> None:
        # Held before the message is queued, never after: the scheduler skips held ids,
        # and a gap here would let it claim a message the sender is about to send.
        self._held.add(message_id)
        await self._queue.put(OutgoingMessage(message_id, phone, text, app_id))

    def _retry_deadline(self) -> int:
        """How long a message may stay `pending` before the gateway gives up on it.

        Derived from the backoff so the budget and the deadline cannot disagree — but the
        margin has to cover more than "a slow final attempt", which is what the first
        version assumed and got wrong. Between two scheduled attempts the clock also
        absorbs the failing attempt itself (a prompt timeout plus the drain, or a full
        response timeout), one scheduler tick of granularity, and possibly a wait for the
        serial port behind a six-part send that can hold it for minutes.

        With the old `sum(backoff) + 120` the last attempt fell outside the deadline
        whenever attempts ran slowly: the message was swept as `never transmitted`
        having used three of its four attempts, so the ladder was quietly one short of
        what the spec promises.
        """
        backoff = store.send_retry_backoff_parsed
        return (
            sum(backoff)
            + (len(backoff) + 1) * _ATTEMPT_ALLOWANCE
            + _PORT_CONTENTION_ALLOWANCE
        )

    async def sender_loop(self) -> None:
        """Pick messages from queue and send via modem."""
        logger.info("Sender loop started")
        while True:
            msg = await self._queue.get()
            try:
                await self._send_one(msg)
            except Exception:
                # Anything that is not an AT failure — an encoder bug, a SQLite error,
                # a raise inside the part callback. Before this the exception escaped
                # `while True` and killed the sender permanently, in silence.
                logger.exception(
                    "Unhandled error sending message %d (app=%s to=%s)",
                    msg.message_id, msg.app_id or "?", msg.phone,
                )
                await self._finally_fail(msg, "internal error while sending", attempt=0)
            finally:
                # In `finally` so a held id is released down every path; a leaked one
                # would make the message invisible to the scheduler forever.
                self._held.discard(msg.message_id)
                self._queue.task_done()

    async def _operator_for(self, phone: str) -> str | None:
        """This number's operator, resolved under the routing bound. None if not.

        The decision itself — a stale row used as it stands, the bound spent only on a
        number with no operator at all, nothing ever failed for want of one — lives in
        `app.lookup.operator.resolve_within_bound`, because the verification door has to
        make the same one. It used to live here alone, and the door made a different
        decision for a year: task 6.4.

        Kept as a method because it is the seam the sender's own tests steer, and because
        what the sender does with a `None` is the sender's: the rule's unknown-operator
        entry answers, and what it answers with is the owner's.
        """
        return await resolve_within_bound(phone)

    @staticmethod
    async def _cached_operator(phone: str) -> str | None:
        """The operator already on record, or None — including when the row names nobody."""
        return await cached_operator(phone)

    async def _refuse_what_the_rule_routes_elsewhere(
        self, msg: OutgoingMessage
    ) -> bool:
        """Refuse an item the rule does not route to this sender. True when refused.

        The rule exists because operators withdraw the modem route, and the replacement
        rungs have no field for words: a flash call's whole payload is the last four
        digits of the calling number, and `sendVerificationMessage` accepts a `code` and
        a `code_length` with no message body at all. Free text addressed to a subscriber
        of a diverted operator is therefore something nothing in force for that operator
        can carry — and until this check existed the send path never asked, so it went
        out over the modem instead. That is the automatic failover this capability
        refuses by name: not decided by anybody, merely arrived at, and for a МегаФон
        subscriber it reads to the application as a delivery and behaves to the person as
        a silence.

        Four properties, each of which an implementation could drop while looking right:

        - **It stands before `encode_submit` and before the modem gate**, so a refused
          item costs no AT command, no registration query and no place in the queue for
          the serial port.
        - **It consumes no attempt.** A refusal is not a failed send: retried, it would
          ask the same rule four more times and then be reported as a send failure, which
          names the modem for something the modem was never offered.
        - **It is counted, per operator and per application.** That count is the one
          instrument that says what a rule set during an outage is still costing after
          the outage, and `refusals.record` is where it is kept.
        - 🔴 **It is audible on a stock install.** `refusals.record` alerts on the
          `routing` event, which ships **on**; `_finally_fail` alerts on `send_error`,
          which ships **off**. A refusal raised only through the latter is silent on
          exactly the installs that have the rule in force, which is all of them.

        Where the operator comes from is `_operator_for`, and it is not simply the cache:
        a number with no row is resolved here, under a bound of this sender's own, so
        that `?` means "the lookup did not answer" rather than "the lookup has not been
        asked". Routing a first message on an empty cache would take the `?` entry — the
        modem — for the very subscriber this rule diverts away from it.
        """
        # 🔴 **A verification's code was routed by the ladder, and the ladder read the
        # rule to do it.** Asking again here would refuse exactly the item this change
        # exists to place: a ladder written `[tg_gateway, sms_out]` puts the modem behind
        # a paid rung deliberately, so the rule's **first** route is not `sms_out` and
        # the check below would refuse the code — naming `tg_gateway` in the reason, on a
        # message the ladder had already decided, and consuming the verification's one
        # placement. The hazard is task 4.1's, named there before this rung existed.
        #
        # Read from the database rather than from the queued item, and that is the whole
        # reason it is a query: the restart resume path builds its items out of
        # `messages` rows alone, so an ownership carried in the queue would be dropped by
        # the one path that re-sends.
        if await queries.verification_of_message(msg.message_id) is not None:
            return False

        operator = await self._operator_for(msg.phone)

        try:
            assigned_routes = rule.route_for(operator)
        except rule.UnreadableRule as exc:
            # Never read as an empty rule — empty, it would send the whole of a diverted
            # operator's traffic straight back to the route that is rejecting it. The
            # alert was raised by `route_for` itself; what is left here is to refuse.
            await self._refuse(
                msg, operator, rule.REFUSE,
                f"the stored routing rule cannot be read, so no route can be named for "
                f"this number: {exc}",
            )
            return True

        if rule.refuses(assigned_routes):
            await self._refuse(
                msg, operator, rule.REFUSE,
                f"the routing rule offers no way out for "
                f"{operator or 'an operator it could not resolve'}",
            )
            return True

        # The first route named, and only it. Walking further down the entry looking for
        # a route that happens to fit would be the rerouting this requirement forbids in
        # the same sentence — and it would put the modem back under a paid rung by
        # accident, which is what the whole capability exists to stop.
        assigned = assigned_routes[0]
        if assigned == routes.SMS_OUT:
            await queries.record_message_routing(
                msg.message_id, route=assigned, operator=operator)
            return False

        named = operator or "an operator that could not be resolved"
        if routes.carries(assigned, routes.ARBITRARY_TEXT):
            why = (f"the route the rule names for {named} is {assigned}, and this is "
                   f"the modem")
        else:
            why = (f"the route the rule names for {named} is {assigned}, which cannot "
                   f"carry {routes.ARBITRARY_TEXT}")
        await self._refuse(msg, operator, assigned, why)
        return True

    async def _refuse(
        self, msg: OutgoingMessage, operator: str | None, route: str, error: str
    ) -> None:
        """Count the refusal, then fail the message. In that order, deliberately.

        A count written after the failure would be lost to anything that threw between
        them, and the count is the only record that survives the message. Written first,
        the worst case is a refusal counted for a message the catch-all then fails with a
        worse-worded reason — the item did not go out either way.
        """
        logger.warning(
            "Refused message %d (app=%s to=%s operator=%s): %s",
            msg.message_id, msg.app_id or "?", msg.phone, operator or "?", error,
        )
        await queries.record_message_routing(
            msg.message_id, route=route, operator=operator)
        await refusals.record(
            operator=operator, app_id=msg.app_id or "?", route=route)
        await self._finally_fail(msg, error, attempt=0, dedup=f"unroutable:{route}")

    async def _send_one(self, msg: OutgoingMessage) -> None:
        # First of everything, and before the text is so much as encoded: this sender is
        # the `sms_out` route, and the rule decides whether that is the route this item
        # was assigned. Below this line the modem is asked to do things.
        if await self._refuse_what_the_rule_routes_elsewhere(msg):
            return

        parts = encode_submit(msg.phone, msg.text, ref=msg.message_id % 256)
        if len(parts) > store.max_sms_parts:
            error = f"message too long: {len(parts)} parts > max {store.max_sms_parts}"
            logger.warning(
                "Rejected message %d (app=%s to=%s): %s",
                msg.message_id, msg.app_id or "?", msg.phone, error,
            )
            await self._finally_fail(msg, error, attempt=0, dedup="too_long")
            return

        # Before claiming, so a message held back by recovery consumes no attempt: a
        # recovery window costs a message time, never chances.
        await self._await_modem_gate()

        if await self._hold_while_unregistered(msg):
            return

        total = len(parts)
        # Counted before any byte goes out, so an attempt cut short by a crash leaves
        # the message unscheduled rather than looking untouched.
        attempt = await queries.begin_message_attempt(msg.message_id)
        reached_sent = False

        async def on_part_sent(seq: int, ref: int) -> None:
            nonlocal reached_sent
            try:
                await queries.add_message_part(msg.message_id, ref, seq, total)
            except sqlite3.IntegrityError:
                # A part record for this message and segment already exists. On the old
                # schema this was swallowed by `INSERT OR REPLACE`; it is a fault worth
                # seeing, and it is not a reason to fail the message — it can only fire
                # after the network already accepted this segment, and failing here would
                # invite an operator resend and a second delivery to the recipient.
                logger.error(
                    "Part record conflict: message %d already has a record for part %d "
                    "(new ref=%d discarded); the segment was sent regardless",
                    msg.message_id, seq, ref,
                )
            if seq == 1:
                reached_sent = True
                await queries.set_message_sent(msg.message_id, ref)
                spawn_delivery_dispatch(msg.message_id, "sent")

        try:
            await self._sender.send_sms_pdu(parts, on_part_sent)
        except ModemTransportError as e:
            # The link went while this message was in hand. Holding is allowed only when
            # nothing of it reached the modem — no byte written *and* no part accepted.
            # A multipart whose first part was accepted must not be held: the retry would
            # transmit that part a second time under the same concatenation reference.
            if not e.pdu_submitted and not reached_sent:
                await self._hold_after_claim(msg, e)
                return
            await self._handle_send_failure(msg, e, attempt, reached_sent)
            return
        except ATCommandError as e:
            await self._handle_send_failure(msg, e, attempt, reached_sent)
            return
        self._note_send_success()
        logger.info(
            "Sent message %d in %d part(s) on attempt %d", msg.message_id, total, attempt
        )

    async def _hold_while_unregistered(self, msg: OutgoingMessage) -> bool:
        """Decline to transmit while the modem is definitively off the network.

        Asked fresh rather than taken from the watchdog's once-a-minute sample: refusing
        to send must not rest on minute-old information. The message keeps its whole
        budget, because it was never offered to the network — and the pending deadline
        still terminates it, so declining cannot become indefinite retention.
        """
        try:
            if await self._sender.registration_state() is not False:
                return False    # registered, or we could not tell — try it
            reason = "held: modem not registered"
        except ModemTransportError:
            # Not "could not tell". That reading exists because a gateway which stops
            # sending whenever it cannot ask a question is worse than one that tries and
            # reports a real failure — but here there is nothing to ask: the port is not
            # there, and writing into it cannot succeed. Asked *before* the attempt is
            # claimed, so the message keeps its whole budget.
            reason = "held: link to the modem is gone"

        backoff = store.send_retry_backoff_parsed
        delay = backoff[0] if backoff else _HOLD_RETRY_FALLBACK
        await queries.schedule_message_retry(msg.message_id, delay, reason)
        logger.info(
            "Holding message %d (app=%s to=%s): %s — retrying in %ds",
            msg.message_id, msg.app_id or "?", msg.phone, reason, delay,
        )
        return True

    async def _hold_after_claim(self, msg: OutgoingMessage, error: ModemFailure) -> None:
        """Decline a message whose attempt was already claimed, giving the claim back.

        The link can go after `begin_message_attempt` and before any byte is written —
        the mode switch that opens a send is itself a command. Without giving the claim
        back the message would carry a spent attempt *and* no schedule, which makes it
        invisible to the scheduler until its deadline: declined and then stranded, which
        is worse than either.
        """
        backoff = store.send_retry_backoff_parsed
        delay = backoff[0] if backoff else _HOLD_RETRY_FALLBACK
        reason = f"held: {error}"
        await queries.hold_message_after_attempt(msg.message_id, delay, reason)
        logger.info(
            "Holding message %d (app=%s to=%s): %s — retrying in %ds, attempt returned",
            msg.message_id, msg.app_id or "?", msg.phone, error, delay,
        )

    async def _handle_send_failure(
        self, msg: OutgoingMessage, error: ModemFailure, attempt: int, reached_sent: bool
    ) -> None:
        text = str(error)
        backoff = store.send_retry_backoff_parsed
        exhausted = attempt > len(backoff)
        self._note_send_failure(msg.message_id, text, exhausted=exhausted)
        retryable = is_retryable(
            text,
            pdu_submitted=getattr(error, "pdu_submitted", False),
            already_sent=reached_sent,
        )
        if retryable and attempt <= len(backoff):
            delay = backoff[attempt - 1]
            await queries.schedule_message_retry(msg.message_id, delay, text)
            logger.warning(
                "Attempt %d for message %d (app=%s to=%s) failed: %s — retrying in %ds",
                attempt, msg.message_id, msg.app_id or "?", msg.phone, text, delay,
            )
            # One alert per window regardless of message: the operator wants to know the
            # gateway is struggling, not to receive one message per deferral.
            notify("send_error",
                   f"{msg.phone} (id {msg.message_id}): attempt {attempt} failed, "
                   f"retrying in {delay}s — {text}",
                   dedup_extra="retrying", phone=msg.phone)
            return

        logger.warning(
            "Failed to send message %d (app=%s to=%s text=%r) after %d attempt(s): %s",
            msg.message_id, msg.app_id or "?", msg.phone, msg.text, attempt, text,
        )
        await self._finally_fail(msg, text, attempt)

    async def _finally_fail(
        self, msg: OutgoingMessage, error: str, attempt: int, dedup: str | None = None
    ) -> None:
        """The one place a send path writes `failed` — and therefore the one place the
        owning app is told the gateway has stopped trying."""
        await queries.set_message_failed(msg.message_id, error)
        spawn_delivery_dispatch(msg.message_id, "failed", error)
        suffix = f" (after {attempt} attempts)" if attempt > 1 else ""
        notify("send_error",
               f"{msg.phone} (id {msg.message_id}): {error}{suffix}",
               dedup_extra=dedup or error, phone=msg.phone)

    async def retry_loop(self, interval_seconds: int = 15) -> None:
        """Re-queue messages whose next attempt is due, and give up on the too-old."""
        logger.info("Retry loop started")
        while True:
            await asyncio.sleep(interval_seconds)
            try:
                await self._retry_step()
            except Exception:
                # A failing tick must not stop the scheduler: it is the only thing that
                # moves a retrying message, and its death would be silent.
                logger.exception("Retry step failed")

    async def _retry_step(self) -> None:
        deadline = self._retry_deadline()

        for row in await queries.stale_pending_messages(deadline):
            if row["id"] in self._held:
                continue                      # still being transmitted
            error = row["last_attempt_error"] or "never transmitted"
            await queries.set_message_failed(row["id"], error)
            spawn_delivery_dispatch(row["id"], "failed", error)
            logger.warning(
                "Gave up on message %d after %ds pending: %s", row["id"], deadline, error
            )

        for row in await queries.due_pending_messages(deadline):
            if row["id"] in self._held:
                continue
            # The number may have been blacklisted since acceptance — by a delivery
            # report on a different message, for instance. Both other enqueue paths
            # check; a retry must not be the way around it.
            if await queries.is_phone_blocked(row["phone"]):
                error = "number blacklisted while pending"
                await queries.set_message_failed(row["id"], error)
                spawn_delivery_dispatch(row["id"], "failed", error)
                continue
            logger.info(
                "Re-queueing message %d for attempt %d", row["id"], row["attempts"] + 1
            )
            await self.enqueue(row["id"], row["phone"], row["text"], row["app_id"])

    async def reader_loop(self) -> None:
        """Listen on read port for +CDS delivery reports."""
        logger.info("Reader loop started on %s", self._read_port)
        # Not opened here any more. The linker owns both ports, so this loop starts
        # before there is anything to read from and waits on the same gate it already
        # waits on after a loss — one actor opening ports, one place that decides when
        # they are in service.
        await self._await_link_restored()
        buf = b''
        # `+CDS: <len>` waiting for its PDU line: (header, monotonic time it arrived).
        pending_cds: tuple[str, float] | None = None
        while True:
            if pending_cds is not None and time.monotonic() - pending_cds[1] > _CDS_PDU_WAIT:
                await self._on_cds_pdu(pending_cds[0], None)
                pending_cds = None
            try:
                chunk = await self._reader_link.read_urc(timeout=1.0)
            except asyncio.TimeoutError:
                continue
            except ModemTransportError as e:
                # It no longer raises out of the loop to end the service. Ending it is the
                # last remedy, not the first — and it deliberately does not reconnect on
                # its own either: a second bounded reconnector could race the settling
                # period after a deliberate modem reset, a window that exists precisely so
                # nothing touches a rebooting modem, and could decide to end the service
                # in parallel with the watchdog. Reporting the link gone is enough; the
                # one coordinated recovery either puts this port back or ends the process.
                logger.warning("Reader link lost: %s", e)
                buf = b''      # a half-line from before the outage is not a URC
                if pending_cds is not None:
                    await self._on_cds_pdu(pending_cds[0], None)
                    pending_cds = None
                await self._await_link_restored()
                continue
            buf += chunk

            while b'\n' in buf:
                line, buf = buf.split(b'\n', 1)
                decoded = line.decode(errors='replace').strip()
                if not decoded:
                    continue
                logger.debug("Serial read: %r", decoded)

                if pending_cds is not None and _HEX_LINE.match(decoded):
                    header = pending_cds[0]
                    pending_cds = None
                    await self._on_cds_pdu(header, decoded)
                    continue
                # Any other line is handled as usual and the header keeps waiting: a
                # RING or +CLIP can land between the two lines of one report. The wait
                # is bounded by the check at the top of the loop.

                if is_cds_pdu_header(decoded):
                    if pending_cds is not None:
                        # A second header: the first one's PDU is not coming.
                        await self._on_cds_pdu(pending_cds[0], None)
                    pending_cds = (decoded, time.monotonic())
                elif decoded.startswith('+CDS:'):
                    await self._on_cds_line(decoded)
                elif decoded == 'RING' or decoded.startswith('+CLIP:'):
                    # Guarded exactly as `+CDS` is, and for the same reason: losing this
                    # loop is silent and total, and a call now reaches the database from
                    # it. A locked table costs the call; it must not cost the `+CMTI`
                    # behind it, which is somebody's message.
                    try:
                        if decoded == 'RING':
                            await self._on_ring()
                        else:
                            await self._on_clip_line(decoded)
                    except Exception:
                        logger.exception("Could not record an incoming call: %r", decoded)
                elif decoded.startswith('+CMTI:'):
                    index = parse_cmti(decoded)
                    if index is not None:
                        logger.info("+CMTI: index=%d enqueued", index)
                        await self._inbound_indices.put(index)
                else:
                    # Every other thing the modem volunteers on this port. It used to
                    # reach only the `logger.debug` above, and the service never raises
                    # the level past INFO — so an event with no handler left no trace at
                    # all, and "we have no handler for this" was indistinguishable from
                    # "it never arrived". An incoming call is exactly that class of
                    # event: `RING` needs no subscription, the modem volunteers it, and
                    # today it would vanish. Unhandled is not the same as uninteresting,
                    # and the port is quiet enough that saying so costs nothing.
                    logger.info("Unhandled URC: %r", decoded)

    async def _await_link_restored(self) -> None:
        """Wait for the one coordinated recovery to put this port back.

        Nothing is reopened here. Waiting on the recovery gate is what keeps this port
        away from a modem that is deliberately being reset: the hard rung leaves the gate
        closed on purpose and the process exits during the settle, so this simply never
        gets a turn.
        """
        while not self._reader_link.in_service:
            await self._await_modem_gate("reading URCs")
            if self._reader_link.in_service:
                return
            # The gate is open and the port is still gone: the watchdog has not reached
            # this observation yet. Its own tick is what acts on it.
            await asyncio.sleep(_RECOVERY_POLL)

    async def _on_ring(self) -> None:
        """A call is ringing. Written down before anything is known about who is calling.

        `RING` needs no subscription — the modem volunteers it — so it is the one part of
        an incoming call that always arrives. Recording the call here rather than waiting
        for its number is what keeps the nameless ones, and those are the ones worth
        keeping: a caller-ID subscription dropped without a `CFUN` cycle presents as
        nothing but a rise in calls that carry no number.
        """
        call, is_new = self._calls.observe()
        if not is_new:
            return          # the same call, still ringing
        call.row_id = await queries.record_inbound_call(outcome=calls.NO_NUMBER)

    async def _on_clip_line(self, line: str) -> None:
        """The caller's number, joined to the call its `RING` opened.

        Only the first `+CLIP` of a call says anything new; the fourteen after it repeat
        it. A `+CLIP` with no `RING` before it opens a call of its own, because the join
        must not be the thing that loses the event it was meant to connect.

        Nothing is said back to the modem. Ending the call is the owner's decision of
        18.09.2026, but every step of it is still an assertion — that `ATH` ends an
        *unanswered* incoming call on this firmware, that the command port can be taken
        from the sender without displacing a send — and none of them has been observed.
        Confirmation never depended on the hang-up, which is why waiting costs nothing.
        """
        call, _ = self._calls.observe()
        if call.row_id is None:
            call.row_id = await queries.record_inbound_call(outcome=calls.NO_NUMBER)
        if call.named:
            return          # the same number, said again
        raw = parse_clip(line)
        if raw is None:
            # The caller withheld it, or the network could not supply it. With the
            # subscription recorded as held this is an ordinary outcome and not a fault:
            # it confirms nothing, and the call stays among those carrying no number.
            logger.info("Incoming call with no usable caller number: %r", line)
            return
        phone = self._canonical_caller(raw)
        call.named = phone is not None
        # Offered to the open verifications before the row is written, so that what is
        # written is what happened rather than a first guess corrected a moment later.
        # At most one verification can take it: the `call_in` rung is forbidden from
        # having two windows open on one number, which is what makes a call — carrying no
        # code at all — attributable.
        verification_id = None
        if phone is not None:
            verification_id = await queries.confirm_by_inbound_call(
                phone, method=calls.CALL_IN)
        if verification_id is not None:
            outcome = calls.CONFIRMED
        elif phone is not None:
            outcome = calls.UNATTRIBUTED
        else:
            outcome = calls.NO_NUMBER
        await queries.attach_inbound_call_number(
            call.row_id,
            phone=phone,
            raw_number=raw,
            outcome=outcome,
            verification_id=verification_id,
        )
        logger.info("Incoming call from %s%s",
                    phone or f"{raw!r} (not a usable number)",
                    f" confirmed verification {verification_id}" if verification_id else "")

    @staticmethod
    def _canonical_caller(raw: str) -> str | None:
        """The caller's number in the one form the rest of the gateway matches on.

        Canonicalised before storage rather than at comparison time, per the project's
        own convention: a national-format caller has to match a number stored in E.164,
        and matching is not the place to discover that. What the network said is kept
        beside it either way.

        None where what arrived is not a number at all — a service caller, a short code.
        Nothing can be attributed by it, which is the same position as a withheld number
        and is recorded as such.
        """
        try:
            return validate_and_normalize(raw, store.phone_region, restrict_region=False)
        except ValueError:
            return None

    async def _on_cds_line(self, line: str) -> None:
        """One `+CDS` from the port, from raw text to a recorded outcome.

        A line the parser cannot read is recorded under its own outcome and logged at
        error level. It is not a quiet fourth case of attribution: our own parser failing
        on a line the network sent is either a wire-format change or the group-renumbering
        fault, and that fault presents as every delivery in the system turning into a
        failure. It must not be the one class of event that reaches nobody.
        """
        report = parse_cds(line)
        if report is None:
            logger.error("Could not parse a +CDS line: %r", line)
            await self._record_report(raw_line=line, outcome="unparsable")
            return
        await self._deliver_report(report, line)

    async def _on_cds_pdu(self, header: str, pdu: str | None) -> None:
        """A report in PDU mode: `+CDS: <len>` and the PDU hex that followed it.

        Same outcomes as the text form. `pdu` is None when the second line never came
        (or was a different URC); that is recorded as unparsable, as is a PDU that does
        not read — the report is lost either way and must not be lost silently.
        """
        report = parse_cds_pdu(header, pdu) if pdu else None
        if report is None:
            raw = f"{header}\n{pdu}" if pdu else header
            logger.error("Could not parse a +CDS PDU report: %r", raw)
            await self._record_report(raw_line=raw, outcome="unparsable")
            return
        await self._deliver_report(report, report.raw_line)

    async def _deliver_report(self, report, line: str) -> None:
        try:
            await self._handle_cds(report)
        except Exception:
            # The guard `inbound_loop` and `retry_loop` already have, and the one path
            # that did not. Losing this loop is silent and total — no `+CDS` and no
            # `+CMTI` — and this change is what starts feeding it text the network chose:
            # a phone number, a timestamp, and a route through attribution, the ledger and
            # the alerting layer. The report is abandoned; the port keeps being read.
            # ERROR rather than a notify() of its own: `notify_system_errors` defaults
            # to on and routes ERROR records to the operator, so this already reaches
            # somebody without adding a switch that would have to be found first.
            logger.exception(
                "Failed to handle a +CDS report (ref=%s st=%s); abandoning it",
                report.modem_ref, report.status_code,
            )
            await self._record_report(
                raw_line=report.raw_line or line,
                outcome="unprocessable",
                reason="handling the report raised",
                modem_ref=report.modem_ref,
                recipient=report.recipient,
                status_code=report.status_code,
            )

    async def _record_report(self, **fields) -> None:
        """Write the account of a report, and never let it undo the report.

        The status write is the commitment and this is the account of it: an attribution
        that happened and was not written down is a gap in the account, while a record
        written for an attribution that then failed is a false account — and the account
        is what the decision to flip strict attribution is taken on.
        """
        try:
            await queries.record_delivery_report(**fields)
        except Exception:
            logger.exception(
                "Could not record delivery report (outcome=%s ref=%s); the attribution "
                "it describes stands", fields.get("outcome"), fields.get("modem_ref"),
            )

    async def _handle_cds(self, report) -> None:
        # Both re-read per report, as `delivery_timeout_seconds` is re-read per sweep:
        # a settings change applies without a restart, and the values in force are
        # recorded on the row so a decision can be read back against the rule it was made
        # under.
        window_hours = store.delivery_report_max_age_hours
        strict = store.delivery_report_strict_attribution
        rows = await queries.parts_matching_ref(report.modem_ref)
        decision = attribute(
            report, rows, window_hours=window_hours, strict=strict,
        )

        phone = None
        if decision.outcome == ATTRIBUTED:
            phone = await self._apply_report(report, decision)
        elif decision.outcome == UNPLACED:
            # The only outcome that notifies. Every consequence of dropping a report is
            # otherwise invisible: a message still `sent` goes on to `expired` and its
            # application is told so, and a dropped negative report also suppresses the
            # destination's failure count and the alert that would have named it.
            logger.warning(
                "+CDS could not be placed: ref=%d st=%d ra=%s — %s",
                report.modem_ref, report.status_code, report.recipient, decision.reason,
            )
            notify(
                "delivery_unplaced",
                f"ref {report.modem_ref}, st={report.status_code}, "
                f"to {report.recipient or 'unknown'}: {decision.reason}",
                dedup_extra=report.modem_ref,
            )
        else:
            # superseded — ordinary network behaviour, recorded and silent.
            logger.info(
                "+CDS superseded: ref=%d already answered by message %s part %s",
                report.modem_ref, decision.message_id, decision.seq,
            )

        # After the status write, deliberately. See `_record_report`.
        await self._record_report(
            raw_line=report.raw_line,
            outcome=decision.outcome,
            reason=decision.reason,
            modem_ref=report.modem_ref,
            recipient=report.recipient,
            submitted_at=_as_stored_time(report.submitted_at),
            discharged_at=_as_stored_time(report.discharged_at),
            status_code=report.status_code,
            decided_by=decision.decided_by,
            message_id=decision.message_id,
            seq=decision.seq,
            candidates=decision.candidates,
            window_hours=window_hours,
            strict=strict,
        )

    async def _apply_report(self, report, decision) -> str:
        """Apply an attributed report to the part attribution chose."""
        message_id, seq = decision.message_id, decision.seq
        context = await queries.get_message_any(message_id)
        phone = context["phone"] if context else ""

        if report.delivered:
            await queries.set_part_delivered(message_id, seq)
            if await queries.message_parts_all_delivered(message_id):
                await queries.set_message_delivered(message_id)
                spawn_delivery_dispatch(message_id, "delivered")
                logger.info("+CDS delivered: id=%d phone=%s", message_id, phone)
            else:
                logger.info(
                    "+CDS part delivered: id=%d seq=%d (awaiting other parts)",
                    message_id, seq,
                )
        else:
            await queries.set_part_failed(message_id, seq)
            desc = describe_tp_status(report.status_code)
            error = f"Delivery failed: {desc}"
            await queries.set_message_delivery_failed(message_id, error)
            spawn_delivery_dispatch(message_id, "failed", error)
            logger.warning("+CDS failed: id=%d phone=%s %s", message_id, phone, desc)
            if _is_permanent_status(report.status_code):
                if decision.decided_by == BY_RECENCY:
                    # An irreversible penalty may not rest on a tiebreak. Blocking a
                    # destination 422s every later send to it, and unblocking
                    # deliberately does not reset the count.
                    logger.warning(
                        "Not counting a permanent failure against %s: message %d was "
                        "chosen by recency alone", phone, message_id,
                    )
                else:
                    await queries.record_permanent_fail(
                        phone, error, store.blacklist_threshold,
                    )
            notify("delivery_error", f"{phone} (id {message_id}): {desc}",
                   dedup_extra=report.status_code, phone=phone)
        return phone

    async def inbound_loop(self) -> None:
        """Read SMS at indexes posted from reader_loop, persist, then delete from SIM."""
        logger.info("Inbound loop started")
        while True:
            index = await self._inbound_indices.get()
            # Reading the SIM during recovery fails against a radio we switched off, and
            # the index is dropped for good — the message would sit unread until the
            # next restart's inbox scan.
            await self._await_modem_gate("inbound reading")
            try:
                response = await self._sender.read_sms(index)
                pdu_hex = parse_cmgr_pdu(response)
                if pdu_hex is None:
                    logger.warning("Could not parse +CMGR for index %d: %r", index, response)
                else:
                    await self._process_inbound_pdu(pdu_hex, index)
            except ModemFailure as e:
                logger.error("Inbound processing failed for index %d: %s", index, e)
            except Exception:
                logger.exception("Unexpected error processing inbound index %d", index)
            finally:
                self._inbound_indices.task_done()

    async def _process_inbound_pdu(self, pdu_hex: str, index: int) -> None:
        """Decode PDU → assembler → delete from SIM → dispatch (if message is complete)."""
        key = inbound_pdu_key(pdu_hex)
        if await queries.inbound_pdu_seen(key):
            # Persisted by an earlier read whose delete never happened — the link died
            # in between. Finish that job rather than deliver the message a second time.
            logger.info(
                "Inbound index %d was already handled — deleting the modem's copy", index
            )
            await self._sender.delete_sms(index)
            return
        try:
            sms = decode_deliver(pdu_hex)
        except ValueError as e:
            # Not a DELIVER (e.g. a stale status report) or a corrupt PDU.
            # Raw hex is logged — delete it so it does not accumulate in modem memory.
            logger.warning("Skipping PDU index=%d: %s pdu=%s", index, e, pdu_hex)
            await self._sender.delete_sms(index)
            return
        full = await assembler.handle_inbound(sms.sender, sms.text, sms.concat)
        # Marked between persisting and deleting, not after the delete: the delete is a
        # serial round-trip, and a dying link is exactly what interrupts it. What is left
        # unguarded is one database write instead of one AT exchange — and it fails in the
        # safe direction, since a crash there costs a duplicate rather than the message.
        await queries.mark_inbound_pdu_seen(key)
        await self._sender.delete_sms(index)
        if full is not None:
            logger.info("Inbound saved: phone=%s len=%d", sms.sender, len(full))
            # Do not await dispatch — fire-and-forget; errors are logged internally.
            await self.handle_inbound_text(sms.sender, full)

    async def handle_inbound_text(self, phone: str, text: str) -> None:
        """One complete inbound message, from the person to everything that wants it.

        Three things happen to it and they are deliberately independent. It may confirm a
        verification — only by the pair of this number and this verification's code, and
        only on the rung where the person is the sender. It is announced to the operator,
        with any live code taken out of the announcement first. And it is dispatched and
        stored exactly as it is today, because verification neither deletes, hides nor
        reclassifies traffic that was not meant for it: the gateway receives ordinary
        messages from people, and a person replying to a verification with a question
        must still be visible in the console.
        """
        live = await queries.open_codes_for(phone)
        confirmed = None
        for candidate in _FOUR_DIGITS.findall(text):
            if candidate not in live:
                continue
            confirmed = await queries.confirm_by_inbound_message(
                phone, code=candidate, method=routes.SMS_IN)
            if confirmed is not None:
                logger.info("Inbound message confirmed verification %d", confirmed)
                break
        self._spawn_dispatch(phone, text, redact=live)

    def _spawn_dispatch(self, phone: str, text: str, *, redact: set[str]) -> None:
        """Fire-and-forget dispatch with a strong reference: the event loop holds
        tasks weakly, and a sleeping retry-ladder could be collected by the GC.

        `redact` is applied to the *announcement only*. A verification's code may not
        appear in an operator notification, and this is the live path that would carry it
        out — notifications relay message text to Telegram. What reaches the application
        and the message store is untouched: that is the traffic, and it stays exactly as
        it is today.

        Required rather than defaulted, and this is the boundary it guards: every inbound
        text leaves for the operator through here, so a new caller that has not thought
        about live codes fails on the signature rather than quietly announcing one. An
        empty set is the way to say "nothing to hide", out loud.
        """
        notify("inbound", f"{phone}: {_redacted(text, redact)}", phone=phone)
        task = asyncio.create_task(dispatch_inbound(phone, text))
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)

    async def scan_inbox(self) -> None:
        """Drain whatever SMS already sit in modem memory.

        Run at startup and again every time the link is restored in place — which is what
        makes the deduplication above load-bearing rather than theoretical.
        """
        try:
            gone = await queries.prune_inbound_seen(_INBOUND_SEEN_RETENTION)
        except Exception:
            # Housekeeping must never be the reason inbound goes unread — nor the reason
            # an operator is paged. WARNING, not ERROR: the alert handler listens at
            # ERROR, and a prune that failed costs a table that grows, not a message that
            # is lost. The traceback is kept, because the cause is worth having.
            logger.warning(
                "Could not prune the inbound deduplication keys", exc_info=True
            )
        else:
            if gone:
                logger.info("Pruned %d expired inbound deduplication key(s)", gone)
        try:
            response = await self._sender.list_all_sms()
        except ModemFailure as e:
            logger.warning("Inbox scan failed: %s", e)
            return
        items = parse_cmgl_pdu(response)
        if not items:
            logger.info("Inbox scan: empty")
            return
        logger.info("Inbox scan: found %d stored SMS", len(items))
        for index, pdu_hex in items:
            try:
                await self._process_inbound_pdu(pdu_hex, index)
            except ModemFailure as e:
                logger.error("Failed to drain index %d: %s", index, e)
            except Exception:
                logger.exception("Unexpected error draining index %d", index)

    async def parts_flush_loop(self, max_age_seconds: int = 300) -> None:
        """Periodically finalises incomplete multipart groups (a part was lost)."""
        logger.info("Parts flush loop started, max_age=%ds", max_age_seconds)
        while True:
            await asyncio.sleep(60)
            try:
                for phone, text in await assembler.flush_stale_parts(max_age_seconds):
                    # Through the same door as a whole message. A flushed group is still
                    # a person's text arriving: if the part carrying the code survived,
                    # it confirms, and if it did, the code must not ride out in the alert.
                    await self.handle_inbound_text(phone, text)
            except Exception:
                logger.exception("Parts flush failed")

    async def keepalive_loop(self, interval_seconds: int = 1800) -> None:
        """Periodically query network registration so the operator sees the modem as active."""
        logger.info("Keepalive loop started, interval=%ds", interval_seconds)
        while True:
            await asyncio.sleep(interval_seconds)
            try:
                response = await self._sender.check_registration()
                logger.info("Keepalive AT+CREG? -> %s", response.strip())
            except ModemFailure as e:
                logger.warning("Keepalive AT+CREG? failed: %s", e)

    async def _poll(self) -> tuple[bool, bool]:
        """Ask the modem whether it is registered. Returns (registered, link_lost).

        Never raises. The watchdog acts on doubt, and an exception is a stronger form of
        doubt than a negative answer — but for five hours on 2026-07-29 an exception was
        no answer at all: it escaped this step before the ladder was consulted and was
        swallowed by the loop above, so nothing was ever counted.
        """
        try:
            registered = await self._sender.registration_ok()
        except ModemTransportError as e:
            logger.warning("Registration poll found the link gone: %s", e)
            return False, True
        except Exception:
            logger.exception("Registration poll failed")
            return False, False
        # The URC port counts as the link too. It carries every +CDS and +CMTI, and losing
        # it is silent and total — but it cannot be polled, only observed. Folding it in
        # here is what gives both ports one cause, one ladder and one recovery, instead of
        # two budgets that can each decide to end the process.
        if not self._reader_link.usable:
            logger.warning("The link to %s is gone", self._read_port)
            return registered, True
        return registered, False

    async def _take_poll(self) -> tuple[bool, bool]:
        """The tick's one registration answer, polled here if nobody polled it already.

        The observation above the switch needs it and so does the ladder, and asking
        twice means both paying for a second `AT+CEREG?` on the tick that fires most
        often exactly when the port is worst, and treating two answers from two moments
        as a pair. Polling lazily keeps `_watchdog_step` usable on its own.
        """
        cached, self._pending_poll = self._pending_poll, None
        return cached if cached is not None else await self._poll()

    async def _watchdog_step(self) -> str:
        registered, link_lost = await self._take_poll()
        # A modem that answers every command and still cannot send is unhealthy too.
        # One check, one ladder — not because two would race over the port (the gate and
        # the serial lock already prevent that) but because there must be exactly one
        # escalation counter and one place that decides to end the process.
        stalled = self._stalled
        previous = self._health.cause
        action = self._health.decide(
            registered=registered,
            stalled=stalled,
            hard_reset_allowed=not _hard_reset_on_cooldown(),
            link_lost=link_lost,
        )
        cause = self._health.cause

        if action == OK:
            if previous is not None:
                logger.info("Modem healthy again")
            return OK
        if previous is not None and cause != previous:
            logger.info(
                "Modem problem changed from %s to %s — restarting the ladder",
                previous, cause,
            )
        if cause == STALL:
            logger.warning(
                "Modem is registered but cannot send (%d message(s) failed, "
                "budget exhausted: %s)",
                len(self._health.failed_ids), self._health.budget_exhausted,
            )
        if action == WAIT:
            return WAIT

        # The remedy belongs to the cause, not to the level. For a lost link neither
        # level is an AT command: the port is not there to carry one, and an
        # implementation that kept the old level-to-command mapping would spend the whole
        # escalation writing into a missing port — the incident's failure mode, reached
        # by a different route.
        if cause == TRANSPORT:
            # The ladder has no rung for this any more. Both of the ones it had were
            # about getting the port back — reopening it, and failing that, restarting
            # the process to reopen it — and the linker now does the first for as long as
            # it takes, which makes the second pointless: a restart cannot reopen a
            # device that is not plugged in.
            #
            # Returning WAIT rather than acting is what keeps the two apart. Two actors
            # each closing the gate and each reconnecting the same ports is a race with
            # nothing to win; the linker owns the link, and the watchdog owns the radio.
            self._health.fails = 0
            self._health.soft_tried = False
            return WAIT

        if action == SOFT:
            logger.warning("Modem unhealthy: %s — soft recovery", cause)
            await self._recover(self._sender.soft_recover)
            return SOFT
        if action == COOLDOWN:
            # The observations ride as an argument, never formatted in: TelegramAlertHandler
            # dedups on `record.msg`, the template, so an interpolated snapshot would make
            # every escalation a fresh signature and turn one alert per window into a wall.
            logger.error(
                "Modem still unhealthy; hard reset on cooldown — %s",
                await self._alert_observations(),
            )
            await self._recover(self._sender.soft_recover)
            return COOLDOWN
        # Two distinct ERROR templates, not one with a parameter: the Telegram handler
        # deduplicates on the template, so a shared one would hide whichever cause came
        # second behind the first.
        observations = await self._alert_observations()
        if cause == STALL:
            logger.error(
                "Modem cannot send and does not recover; hard reset + service restart — %s",
                observations,
            )
        else:
            logger.error(
                "Modem unrecoverable; hard reset + service restart — %s", observations
            )
        _mark_hard_reset()
        # Not reopened: watchdog_loop sleeps for the settle period and then exits, and
        # nothing must touch a rebooting modem in the meantime.
        await self._recover(self._sender.hard_reset, reopen=False)
        return HARD

    async def _observe_voice_route(self) -> tuple[bool, bool] | None:
        """Read the voice route and say what changed. Never raises.

        🔴 Never raising is the whole contract, and it is not politeness. This runs
        before the ladder decides, so a read that raised would stop the ladder advancing
        for exactly as long as the fault lasted — and the fault is when the ladder is
        needed. Placed after the decision instead, it would swallow the returned rung and
        with it the settle and the `os._exit(1)` that must follow a hard reset, leaving
        the process alive across a modem reboot it had just ordered. Both re-open an
        incident an archived change closed.

        Returns the registration answer for the step that follows, or `None` if it never
        got one — in which case the step polls for itself.
        """
        try:
            registered, link_lost = await self._poll()
        except Exception:                       # noqa: BLE001 - see docstring
            logger.exception("Voice route observation could not poll registration")
            return None
        parsed = None
        # A port that has been reported gone carries nothing. The configuration is not
        # gated on registration, but it is gated on there being a link to ask down.
        if not link_lost:
            try:
                raw = await self._sender.command(_IMS_QUERY, timeout=_DIAG_LOCAL)
                parsed = decode_qcfg_ims(raw)
            except Exception as e:              # noqa: BLE001 - see docstring
                # Not measured, which is a reading in its own right: it feeds the
                # staleness clock and stops the page showing the last value as current.
                logger.info("Voice route not measured: %s: %s", type(e).__name__, e)
        try:
            for alert in self._voice_route.observe(
                registered=registered, parsed=parsed, now=time.time()
            ):
                self._report_voice_route(alert)
        except Exception:                       # noqa: BLE001 - see docstring
            logger.exception("Voice route observation failed")
        return registered, link_lost

    def _report_voice_route(self, alert) -> None:
        """One condition, to the journal and to whoever is awake.

        `logger.warning` and not `logger.error`: an ERROR record is itself delivered to
        Telegram by the alert handler, so an error line plus this notification would
        wake the same person twice for one condition.
        """
        if alert.good:
            logger.info("Voice route: %s", alert.text)
        else:
            logger.warning("Voice route: %s", alert.text)
        notify(alert.event, alert.text, dedup_extra=alert.state)

    async def _alert_observations(self) -> str:
        """What the modem said, for the alert that is about to wake someone.

        Never raises. An alert that is lost because gathering its evidence failed is
        strictly worse than one that says the evidence is unavailable — and this runs on
        the path where the modem is, by definition, already misbehaving.

        Collected before the remedy, because the remedy is what changes the answer.
        """
        try:
            return summarise_for_alert(
                await self.collect_diagnostics(only=ALERT_KEYS)
            )
        except Exception as e:                      # noqa: BLE001 - see docstring
            return f"observations unavailable: {type(e).__name__}: {e}"

    async def _wait_for_tick(self) -> None:
        """Wait for the next poll, or for someone to report the link gone.

        The send path meets a lost link first, and at the moment it matters. Making that
        observation wait up to a full interval to be noticed is a minute spent already
        knowing the answer. The event is cleared once taken, so a link that stays lost
        still escalates on the ordinary cadence rather than spinning.
        """
        # Either port: the reader loop meets its own loss first, and it has no other way
        # to ask for a recovery.
        waiters = [
            asyncio.ensure_future(link.link_lost.wait())
            for link in (self._sender, self._reader_link)
        ]
        try:
            done, _ = await asyncio.wait(
                waiters, timeout=_WD_INTERVAL, return_when=asyncio.FIRST_COMPLETED
            )
            if done:
                logger.info("Watchdog woken early: a link was reported gone")
        finally:
            for waiter in waiters:
                waiter.cancel()
            self._sender.link_lost.clear()
            self._reader_link.link_lost.clear()

    async def watchdog_loop(self) -> None:
        """Periodically ensure the modem is registered; soft/hard recover if not."""
        logger.info("Modem watchdog started")
        while True:
            await self._wait_for_tick()
            # 🔴 Above the switch below, deliberately. That switch exists so an operator
            # can take over judgement about *remedies* — whether to cycle the radio,
            # whether to reset the module. Observing and reporting is not a remedy, and
            # an operator silencing the watchdog to investigate a flapping registration
            # must not thereby opt out of ever learning the voice route is gone. The live
            # `modem-link` spec refuses the same coupling for the link, and an archived
            # task records this trap being found and fixed here once already.
            self._pending_poll = await self._observe_voice_route()
            if not store.modem_watchdog_enabled:
                # Recovery is the operator's job now, so stop accumulating a suspicion
                # nothing will act on.
                self._health.forget()
                # A lost link used to be the exception this switch did not cover, and it
                # was enforced here by ending the process. It no longer needs enforcing:
                # the linker is a task of its own and does not consult this setting, so
                # silencing the watchdog to investigate a flapping registration still
                # cannot opt out of recovering the port. The switch means what it says —
                # the operator has taken over judgement about the *modem* — and the port
                # is not that kind of judgement call either way.
                continue
            try:
                action = await self._watchdog_step()
            except Exception:
                logger.exception("Watchdog step failed")
                continue
            if action == HARD:
                # The settle belongs to the remedy, not to the rung. It exists so that
                # nothing touches a modem the gateway has just deliberately reset — the
                # restart would otherwise land mid-reboot and fail to open the port.
                #
                # A lost link no longer reaches this rung at all — the linker owns the
                # port and never gives it up — so the only way here is a modem the
                # gateway has just deliberately reset, and the settle always applies.
                # The restart that follows is about the modem's own reboot, not about
                # the link: the ports go with the reset, and the linker brings them back
                # whether this process is the one that started or the next one.
                await asyncio.sleep(_WD_HARD_RESET_SETTLE)
                os._exit(1)

    def health_snapshot(self) -> dict:
        """What the gateway itself believes about the modem, for the admin page.

        The link is reported alongside it, because until now the page said what the
        gateway believed about the *modem* — whether it is recovering, whether sends have
        stalled — and nothing at all about the link underneath. During the incident the
        only external symptom was silence and the only evidence was a traceback in the
        journal. A link being reopened over and over is precisely the condition an
        operator should not have to read logs to see.
        """
        snapshot = self._health.snapshot(held=len(self._held), stalled=self._stalled)
        snapshot.update(self._sender.link_snapshot())
        snapshot["urc_link"] = "open" if self._reader_link.usable else "lost"
        # Whether the gateway holds the caller-ID subscription on the link now in service
        # — its own record, since the modem will not answer the question. It is here
        # because it is the difference between two pages that look identical: one where
        # nameless calls mean callers withholding their numbers, and one where they mean
        # the gateway lost the subscription and nothing said so.
        snapshot["caller_id"] = (
            "held" if self._sender.caller_id_subscribed else "not held"
        )
        # The one fact the console's banner reads. It is here rather than derived in the
        # template so the banner and the diagnostics page cannot disagree about whether
        # the modem is reachable — and it is the whole link, not one port, because a
        # gateway with only its command port is not one that can receive anything.
        snapshot["modem_detected"] = self.link_in_service
        # The voice route, from the watcher rather than from the sweep: the sweep's row
        # reports the module's two digits in the vendor's terms, and whether the route is
        # *available* is a conclusion gated on registration. "voice route: unavailable"
        # on a page during a reset is the same wrong statement as the alert would be.
        snapshot.update(self._voice_route.snapshot())
        return snapshot

    async def collect_diagnostics(self, only: tuple[str, ...] | None = None) -> list[dict]:
        """Read-only modem health snapshot via the existing serial lock. An AT
        liveness pre-check short-circuits a wedged modem; one failing query never
        breaks the sweep. Never raises.

        `only` narrows the sweep to the named keys. It exists for the alert path, which
        holds the command port while the modem is already misbehaving and prints four of
        these readings: there, every command asked for and not printed is time added to
        the alert, to the recovery behind it and to any send queued behind the lock. The
        page is a surface an operator chose to open and gets the whole sweep.
        """
        # First, so the operator sees it before the readings: during a recovery the radio
        # is deliberately off, and an unannotated snapshot reads as a dead modem.
        state = [{"key": "gateway", "cmd": "—", "parsed": self.health_snapshot()}]
        # Before the modem is asked anything, and therefore still there when it has
        # stopped answering. A caller-ID subscription dropped without a `CFUN` cycle is
        # invisible to the record above — the gateway believes it holds something it does
        # not — and the only symptom is calls arriving with no number where they used to
        # carry one. That is a rate, and a rate needs a count to be read off.
        #
        # Read the way every other row of this sweep is read — one reading that fails
        # does not break it. This method is also the alert path's source, and it promises
        # never to raise; a database that cannot be read during an incident is exactly
        # when that promise is called in.
        try:
            state.append({"key": "calls", "cmd": "—", "parsed": {
                "calls_total": await queries.count_inbound_calls(),
                "calls_without_number": await queries.count_calls_without_number(),
            }})
        except Exception as e:
            state.append({"key": "calls", "cmd": "—",
                          "error": f"could not read the call log: {type(e).__name__}: {e}"})

        try:
            await self._sender.command("AT", timeout=2.0)
        except Exception as e:
            return state + [{"key": "alive", "cmd": "AT",
                             "error": f"modem not responding: {type(e).__name__}: {e}"}]

        out: list[dict] = list(state)
        for key, cmd, decoder, timeout in _DIAG_QUERIES:
            if only is not None and key not in only:
                continue
            item = {"key": key, "cmd": cmd}
            try:
                raw = await self._sender.command(cmd, timeout=timeout)
                item["raw"] = raw.strip()
                item["parsed"] = decoder(raw)
                item["outcome"] = VALUE
            except ModemFailure as e:
                item["error"] = str(e)
                # Decided here, where the modem's response is still in hand. One level
                # up there is only the normalised string, and a refusal and a failed SIM
                # are indistinguishable in it — which is how `AT+CIREG?` answering
                # `ERROR` became a standing verdict that this module had no voice path.
                said = getattr(e, "response", "") or ""
                if said.strip():
                    item["raw"] = said.strip()
                item["outcome"] = classify_at_outcome(said)
            except Exception as e:
                # Ours, not the modem's: nothing was refused and nothing timed out. It
                # stays a failure so the page shows it in the style a fault deserves.
                item["error"] = f"{type(e).__name__}: {e}"
                item["outcome"] = FAILURE
            out.append(item)
        return out

    async def verification_loop(self) -> None:
        """Expire what is due, announce every ended verification, prune the old.

        A loop rather than a lazy check, because the case that matters never asks: the
        person who never got the call has no reason to come back with a code, so nothing
        would trigger an expiry computed on demand and the application would hold a
        session open for ever.

        A minute, the same tick as the message expiry sweep. A verification's default
        life is five minutes, so a minute is fine enough to keep "expired" honest while
        costing one query a minute on a gateway that is mostly idle.
        """
        logger.info("Verification loop started")
        while True:
            await asyncio.sleep(60)
            try:
                await self.verification_step()
            except Exception:
                logger.exception("Verification sweep failed")

    async def verification_step(self) -> None:
        """One pass, split out of the loop so a test can drive the ordering.

        The order is the mechanism. Rungs that have died under an open verification are
        ended *first*, so their reason is announced in the same pass rather than the next
        one — and so that a verification whose route died a second before its deadline is
        reported as the outage it was rather than as an expiry.
        """
        await self._end_verifications_whose_route_died()
        await announce_verification_outcomes()

    async def _end_verifications_whose_route_died(self) -> None:
        """A rung proven at the offer can stop holding while the person is still dialling.

        The gap is not small. A verification's default life is five minutes, and one
        recovery of this modem is bounded at three hundred seconds of gate-closed time
        plus a thirty-second settle — so a recovery can consume a whole window. "Expired",
        told to a person who did call, on time, from the right number, is the gateway
        reporting the one thing that did not happen.

        🔴 What this cannot do is recover the call. Inbound SMS has a buffer — messages
        accumulate in modem memory while the link is down and are reconciled by a scan
        when it returns — and a call has none: it exists nowhere in the modem, nowhere in
        the log, and the caller heard the carrier's voicemail. The asymmetry is a property
        of the bearer. What is forbidden is concealing it, which is why the reason names
        the outage instead of the clock.

        🔴 **Only the rungs the subscriber acts on are re-proved** — the owner's decision of
        23.09.2026, task 7.2. On `call_in` and `sms_in` the event is still ahead: the
        precondition has to hold for the whole window, because a subscription that has
        lapsed means the call or message the person is about to send will confirm nothing.
        On the rungs this gateway places, the selection *was* the placement — the door
        walked the ladder inside it, a vendor was contacted and billed, and the person has
        already heard the call or read the code. Re-proving that precondition afterwards
        asks whether we *could* place it again, which is not a question anything is waiting
        on; and answering "no" destroys a verification that is already paid for. Live, the
        owner editing `ucaller_key` on `/admin/` would end every open paid verification
        within the minute, with a reason saying the route had lost a precondition it had in
        fact already used.

        The boundary is read from `placement` rather than listed here. A list of rung names
        in this sweep would drift away from `PLACED_HERE` silently, and the drift is only
        visible when it costs money.
        """
        open_rows = [row for row in await queries.open_verifications_with_a_route()
                     if not placement.places_here(row["route"])]
        if not open_rows:
            return
        for row in open_rows:
            # A registry per row, because the rung is being re-proved *under* this
            # verification: its own open window must not be the reason its rung looks
            # unavailable.
            registry = self._verification_registry(excluding=row["id"])
            offered = {o.route for o in await registry.offer(row["phone"])}
            if row["route"] in offered:
                continue
            if await queries.fail_verification(
                row["id"],
                reason=f"the {row['route']} route lost the precondition it was "
                       f"offered on",
            ):
                logger.warning(
                    "Verification %d ended: its %s route lost its precondition",
                    row["id"], row["route"],
                )

    def _verification_registry(self, *, excluding: int | None = None):
        """The ladder as the settings have it right now, against this modem."""
        return routes.Registry(
            probes=build_probes(self, ims_proof=getattr(self, "ims_proof", None),
                                excluding=excluding,
                                tg_token=store.tg_gateway_token,
                                ucaller_bearer=ucaller.configured_bearer() or "",
                                # The sweep re-proves only rungs nothing is placed for,
                                # and `tg_user` is placed: there is no application to ask.
                                app_id=None),
            order=[name.strip()
                   for name in store.verification_route_order.split(",")
                   if name.strip()],
            probe_timeout=store.verification_probe_timeout,
            max_proof_age=store.verification_proof_max_age_seconds,
            gateway_number=store.gateway_msisdn,
        )

    async def expire_loop(self) -> None:
        """Periodically mark stale 'sent' messages as 'expired'.
        Reads the timeout from the settings store each iteration (hot-apply)."""
        logger.info("Expire loop started")
        while True:
            await asyncio.sleep(60)
            await self._expire_step()

    async def _expire_step(self) -> None:
        """One sweep. Split out of the loop above so it can be driven by a test — the
        ordering inside it is the whole mechanism and deserves to be pinned."""
        timeout = store.delivery_timeout_seconds
        # First, and the order is the mechanism: a message the network partly confirmed is
        # completed here, which takes it out of `sent`, so the sweep below never sees it.
        # Twenty-one such messages had been reported to their owner as failures while
        # arriving whole.
        #
        # The application is told the conclusion, not the reasoning: one `delivered`, and no
        # `expired` before it. Sending both would be honest about the sequence and harmful
        # in practice — a receiver that acts on `expired` has already acted by the time a
        # correction lands, and in this estate a failure webhook is answered by messaging a
        # person.
        for message_id in await queries.complete_partly_reported_messages(timeout):
            spawn_delivery_dispatch(message_id, "delivered")
        # Bulk writer: one sweep can expire many messages, and each owes its app a
        # notification — hence the returned ids rather than a bare UPDATE.
        for message_id in await queries.expire_stale_messages(timeout):
            spawn_delivery_dispatch(message_id, "expired")
        # Here rather than beside `prune_inbound_seen`, which runs from `scan_inbox` — at
        # startup and on link recovery. A gateway that never loses its link would not
        # prune this table for months, and the retention would be a comment.
        gone = await queries.prune_delivery_reports(_DELIVERY_REPORT_RETENTION)
        if gone:
            logger.info("Pruned %d delivery report record(s) past retention", gone)


