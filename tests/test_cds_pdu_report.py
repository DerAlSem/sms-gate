"""A delivery report that arrives in PDU mode (SG-49).

`AT+CMGF` is global to the modem; while a send or a read holds it at 0, a report on the
URC port comes as two lines — `+CDS: <len>`, then the PDU hex. Production saw the first
line alone: `Could not parse a +CDS line: '+CDS: 25'`.

Sample PDU: built by hand from 3GPP TS 23.040 §9.2.2.3 (SMS-STATUS-REPORT), there being
no modem capture to hand. Layout: SMSC `00`; first octet `06` (TP-MTI=2, TP-MMS set);
TP-MR `2A` (42); TP-RA `0B 91 9730610810F5` (+79031680015, international); TP-SCTS
`42114051030021` (2024-11-04 15:30:00 +03:00); TP-DT `42114051035021` (15:30:05 +03:00);
TP-ST `00`. The TPDU is 25 octets, which is the `25` of the production line.
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

import app.modem.manager as manager_mod
from app.db import queries
from app.db.connection import close_db, get_db, init_db
from app.db.migrate import run_migrations
from app.modem.manager import ModemManager
from app.modem.parser import parse_cds_pdu, is_cds_pdu_header
from app.modem.pdu import decode_status_report
from app.settings_store import store

PDU = "00062A0B919730610810F5" "42114051030021" "42114051035021" "00"
HEADER = "+CDS: 25"
PHONE = "+79031680015"
MSK = timezone(timedelta(hours=3))


def test_decoder_reads_every_field():
    sr = decode_status_report(PDU)
    assert sr.mr == 42
    assert sr.recipient == PHONE
    assert sr.scts == datetime(2024, 11, 4, 15, 30, 0, tzinfo=MSK)
    assert sr.dt == datetime(2024, 11, 4, 15, 30, 5, tzinfo=MSK)
    assert sr.st == 0


def test_decoder_reads_negative_zone_and_failure_status():
    # tz octet 0x29 = 0x21 with the sign bit (bit 3) set: 12 quarters west, -03:00.
    pdu = PDU.replace("42114051030021", "42114051030029")[:-2] + "40"
    sr = decode_status_report(pdu)
    assert sr.scts.utcoffset() == -timedelta(minutes=15 * 12)
    assert sr.st == 0x40


def test_decoder_refuses_a_deliver_and_a_cut_pdu():
    with pytest.raises(ValueError):
        decode_status_report("0004" + PDU[4:])   # first octet 04: SMS-DELIVER
    with pytest.raises(ValueError):
        decode_status_report(PDU[:-10])


def test_parse_cds_pdu_gives_the_same_report_as_the_text_form():
    r = parse_cds_pdu(HEADER, PDU)
    assert (r.modem_ref, r.delivered, r.status_code, r.recipient) == (42, True, 0, PHONE)
    assert r.submitted_at == datetime(2024, 11, 4, 15, 30, tzinfo=MSK)
    assert r.raw_line == HEADER + "\n" + PDU


def test_header_length_is_not_enforced_but_garbage_is_refused():
    # Firmwares differ on whether <length> counts the SMSC prefix; a PDU that decodes wins.
    assert parse_cds_pdu("+CDS: 26", PDU).modem_ref == 42
    assert parse_cds_pdu(HEADER, "ZZ") is None
    assert parse_cds_pdu(HEADER, "") is None


def test_header_detection_leaves_the_text_form_alone():
    assert is_cds_pdu_header("+CDS: 25")
    assert not is_cds_pdu_header('+CDS: 6,42,"+7903",145,"a","b",0')


# --- through the reader loop ------------------------------------------------------


class ScriptedPort:
    def __init__(self, chunks):
        self._chunks = list(chunks)
        self.in_service = True

    async def read_urc(self, timeout=1.0):
        if self._chunks:
            return self._chunks.pop(0)
        await asyncio.sleep(0.01)
        raise asyncio.TimeoutError


def _run(body):
    async def go():
        await init_db(":memory:")
        await run_migrations()
        await queries.create_app("app1", "token-app1")
        await store.load()
        return await body()
    try:
        return asyncio.run(go())
    finally:
        asyncio.run(close_db())


async def _drive(m, chunks, settle=0.2):
    m._reader_link = ScriptedPort(chunks)
    task = asyncio.get_event_loop().create_task(m.reader_loop())
    await asyncio.sleep(settle)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


async def _records():
    db = await get_db()
    async with db.execute(
        "SELECT modem_ref, outcome, raw_line FROM delivery_reports ORDER BY id"
    ) as cur:
        return [tuple(r) for r in await cur.fetchall()]


def _manager(monkeypatch):
    m = ModemManager("/dev/null", "/dev/null")
    monkeypatch.setattr(manager_mod, "spawn_delivery_dispatch", lambda *a, **kw: None)
    monkeypatch.setattr(manager_mod, "notify", lambda *a, **kw: None)
    return m


async def _sent(ref=42):
    mid = await queries.create_message("app1", PHONE, "hi")
    await queries.set_message_sent(mid, ref)
    await queries.add_message_part(mid, ref, 1, 1)
    db = await get_db()
    await db.execute("UPDATE messages SET sent_at = datetime('now','-600 seconds') WHERE id=?", (mid,))
    await db.execute("UPDATE message_parts SET sent_at = datetime('now','-600 seconds') WHERE message_id=?", (mid,))
    await db.commit()
    return mid


async def _status(mid):
    db = await get_db()
    async with db.execute("SELECT status FROM messages WHERE id=?", (mid,)) as cur:
        return (await cur.fetchone())[0]


def test_pdu_report_is_attributed_and_recorded_like_the_text_one(monkeypatch):
    async def body():
        m = _manager(monkeypatch)
        mid = await _sent()
        await _drive(m, [f"{HEADER}\r\n{PDU}\r\n".encode()])
        return await _status(mid), await _records()

    status, records = _run(body)
    assert status == "delivered"
    assert [(r[0], r[1]) for r in records] == [(42, "attributed")]


def test_pdu_line_split_across_chunks_still_joins(monkeypatch):
    async def body():
        m = _manager(monkeypatch)
        await _sent()
        await _drive(m, [f"{HEADER}\r\n".encode(), f"{PDU[:20]}".encode(), f"{PDU[20:]}\r\n".encode()])
        return await _records()

    assert [(r[0], r[1]) for r in _run(body)] == [(42, "attributed")]


def test_pdu_hex_does_not_reach_unhandled_urc(monkeypatch, caplog):
    async def body():
        m = _manager(monkeypatch)
        await _sent()
        await _drive(m, [f"{HEADER}\r\n{PDU}\r\n".encode()])

    with caplog.at_level("INFO"):
        _run(body)
    assert "Unhandled URC" not in caplog.text


def test_a_ringing_call_leaves_no_caller_number_in_the_journal(monkeypatch, caplog):
    """A module that an older build subscribed to caller ID keeps announcing calls until
    it is reset: some thirty lines a call, each `+CLIP` carrying a subscriber's number."""
    async def body():
        m = _manager(monkeypatch)
        await _drive(m, [f'RING\r\n+CLIP: "{PHONE}",145,,,,0\r\n+QIND: "x"\r\n'.encode()])

    with caplog.at_level("INFO"):
        _run(body)
    unhandled = [r.getMessage() for r in caplog.records if "Unhandled URC" in r.getMessage()]
    assert unhandled == ["Unhandled URC: '+QIND: \"x\"'"]
    assert PHONE not in caplog.text


def test_urc_between_header_and_pdu_does_not_lose_the_report(monkeypatch):
    async def body():
        m = _manager(monkeypatch)
        mid = await _sent()
        await _drive(m, [f"{HEADER}\r\nRING\r\n{PDU}\r\n".encode()])
        return await _status(mid), await _records()

    status, records = _run(body)
    assert status == "delivered"
    assert [r[1] for r in records if r[0] == 42] == ["attributed"]


def test_header_followed_only_by_another_urc_is_unparsable_after_the_wait(monkeypatch, caplog):
    async def body():
        monkeypatch.setattr(manager_mod, "_CDS_PDU_WAIT", 0.05)
        m = _manager(monkeypatch)
        await _drive(m, [f"{HEADER}\r\nRING\r\n".encode()], settle=0.4)
        return await _records()

    with caplog.at_level("ERROR"):
        records = _run(body)
    assert [(r[1], r[2]) for r in records if r[1] == "unparsable"] == [("unparsable", HEADER)]
    assert "Could not parse a +CDS PDU report" in caplog.text


def test_header_whose_pdu_never_comes_is_given_up_on(monkeypatch):
    async def body():
        monkeypatch.setattr(manager_mod, "_CDS_PDU_WAIT", 0.05)
        m = _manager(monkeypatch)
        await _drive(m, [f"{HEADER}\r\n".encode()], settle=0.4)
        return await _records()

    records = _run(body)
    assert [(r[1], r[2]) for r in records] == [("unparsable", HEADER)]


def test_unreadable_pdu_is_unparsable(monkeypatch):
    async def body():
        m = _manager(monkeypatch)
        await _drive(m, [f"{HEADER}\r\n00FF\r\n".encode()])
        return await _records()

    records = _run(body)
    assert [r[1] for r in records] == ["unparsable"]
