import asyncio

from app.modem.manager import ModemManager
from app.modem.at_commands import ATCommandError


class FakeSender:
    def __init__(self, responses, raise_for=()):
        self.responses = responses
        self.raise_for = set(raise_for)
        self.calls = []

    in_service = True

    async def command(self, cmd, timeout=5.0):
        self.calls.append(cmd)
        if cmd in self.raise_for:
            raise ATCommandError(f"{cmd} failed")
        return self.responses.get(cmd, "OK")

    def link_snapshot(self):
        # The snapshot now carries the link's own state alongside the modem's.
        return {"link": "open", "link_last_good": "—", "link_reopens": 0}


def _mgr(sender):
    m = ModemManager("/dev/null", "/dev/null")
    m._sender = sender
    return m


def test_collect_parses_and_captures_errors():
    responses = {
        "AT": "OK",
        "AT+CPIN?": "+CPIN: READY",
        "AT+CEREG?": "+CEREG: 0,1",
        "AT+CSQ": "+CSQ: 17,99",
        "AT+COPS?": '+COPS: 0,0,"Tele2",7',
        "AT+CSCA?": '+CSCA: "+79262000331",145',
    }
    sender = FakeSender(responses, raise_for={"AT+QCSQ"})
    out = asyncio.run(_mgr(sender).collect_diagnostics())
    by_key = {i["key"]: i for i in out}
    assert by_key["sim"]["parsed"] == {"state": "READY"}
    assert by_key["eps_reg"]["parsed"]["status"] == "registered (home)"
    assert by_key["signal"]["parsed"]["dbm"] == -79
    assert "error" in by_key["signal_lte"]
    assert "raw" not in by_key["signal_lte"]
    assert "AT" in sender.calls


def test_collect_short_circuits_on_dead_modem():
    """A wedged modem still gets the gateway's own view first — that is precisely when
    the operator needs to know whether a recovery is running and the radio is off on
    purpose."""
    sender = FakeSender({}, raise_for={"AT"})
    out = asyncio.run(_mgr(sender).collect_diagnostics())
    assert [item["key"] for item in out] == ["gateway", "alive"]
    assert "error" in out[1]
    assert sender.calls == ["AT"]


def test_collect_reports_what_the_gateway_believes():
    sender = FakeSender({})
    m = _mgr(sender)
    m._modem_gate.clear()
    out = asyncio.run(m.collect_diagnostics())
    assert out[0]["key"] == "gateway"
    assert out[0]["parsed"]["recovering"] is True


# ------------------------------------------- the sweep carries an outcome, not a string

from app.modem.parser import VALUE, REFUSAL, SILENCE, FAILURE


class ReplyingSender(FakeSender):
    """A sender whose failures carry what the modem actually said, as the real one does."""

    def __init__(self, responses, refuse=None):
        super().__init__(responses)
        self.refuse = refuse or {}

    async def command(self, cmd, timeout=5.0):
        self.calls.append(cmd)
        if cmd in self.refuse:
            said = self.refuse[cmd]
            raise ATCommandError(f"{cmd}: {said}", response=said)
        return self.responses.get(cmd, "OK")


def _sweep(**kw):
    sender = ReplyingSender({"AT": "OK", **kw.pop("responses", {})}, **kw)
    return {i["key"]: i for i in asyncio.run(_mgr(sender).collect_diagnostics())}


def test_a_refusal_is_carried_as_a_refusal_with_what_the_modem_said():
    """`AT+QCFG="servicedomain"` on this build. The row must not claim the firmware lacks
    the command — only that the modem would not carry it out — and must show its words."""
    by_key = _sweep(refuse={'AT+QCFG="servicedomain"': "\r\nERROR\r\n"})
    assert by_key["svc_domain"]["outcome"] == REFUSAL
    assert "ERROR" in by_key["svc_domain"]["raw"]


def test_the_sim_fault_stays_a_fault():
    """The positive control. Without it, an implementation that renders everything as
    "not measured" passes: this is the reading that named the 2026-09-06 outage."""
    by_key = _sweep(refuse={"AT+CPIN?": "+CME ERROR: 13"})
    assert by_key["sim"]["outcome"] == FAILURE


def test_a_command_that_never_answered_is_a_silence():
    by_key = _sweep(refuse={"AT+CEER": ""})
    assert by_key["last_error"]["outcome"] == SILENCE


def test_an_answered_row_is_a_value():
    by_key = _sweep(responses={"AT+CPIN?": "+CPIN: READY"})
    assert by_key["sim"]["outcome"] == VALUE
    assert by_key["sim"]["parsed"] == {"state": "READY"}


def test_the_sweep_and_the_init_ask_nothing_about_voice_and_write_nothing_of_it():
    """The owner removed voice on 28.11.2026: the gateway neither watches IMS nor
    subscribes to the caller's number, and it writes nothing about either to the module."""
    from app.modem.at_commands import INIT_COMMANDS

    sender = FakeSender({})
    asyncio.run(_mgr(sender).collect_diagnostics())
    asked = " ".join(sender.calls + INIT_COMMANDS)
    assert "AT+CPIN?" in sender.calls, "the sweep did not run; this asserts nothing"
    for word in ('"ims"', "CIREG", "CLIP"):
        assert word not in asked, asked


