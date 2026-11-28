"""A host that stored the removed `call_in` rung, started on a build without it.

Left in place the stored values break in three different ways, and the worst is silent
from the console: an unknown name in `operator_routes` makes the whole rule unreadable,
which stops every send. The other two refuse the next save of their settings section.
History is the opposite case — calls and verifications already recorded stay as they are.
"""

import asyncio
import base64
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.admin.router import router
from app.db import queries
from app.db.connection import close_db, get_db, init_db
from app.db.migrate import run_migrations
from app.settings_store import store
from app.verification import rule

PHONE = "+79261234888"
AUTH = {"Authorization": "Basic " + base64.b64encode(b"admin:change-me").decode()}

OLD = {
    "verification_route_order": "call_in,sms_out,flash_call,tg_gateway,sms_in",
    "verification_denied_routes": '{"gmp_app": ["call_in", "tg_user"]}',
    "operator_routes": json.dumps([
        {"operator": "МегаФон", "routes": ["call_in", "tg_gateway", "flash_call"]},
        {"operator": "Теле2", "routes": ["call_in"]},
        {"operator": "Билайн", "routes": ["call_in", "sms_out"]},
        {"operator": "Yota", "routes": ["flash_call", "call_in", "sms_out"]},
        {"operator": "*", "routes": ["sms_out"]},
        {"operator": "?", "routes": ["sms_out"]},
    ], ensure_ascii=False),
    "verification_call_in_ttl_seconds": "120",
    "verification_proof_max_age_seconds": "300",
}


async def _store_raw(values):
    """Written past `set_many`, which would refuse them: the old build wrote these."""
    db = await get_db()
    for key, value in values.items():
        await db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
    await db.commit()


async def _stored(key):
    db = await get_db()
    async with db.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cur:
        row = await cur.fetchone()
    return None if row is None else row[0]


@pytest.fixture
def host():
    """A database as the old build left it, then started by this one."""
    async def setup():
        await init_db(":memory:")
        await run_migrations()
        await queries.create_app("app1", "token-app1")
        await _store_raw(OLD)
        db = await get_db()
        await db.execute(
            "INSERT INTO inbound_calls (phone, raw_number, outcome) "
            "VALUES (?, ?, 'confirmed')", (PHONE, PHONE))
        await db.commit()
        vid = await queries.create_verification("app1", PHONE, code="1234",
                                                ttl_seconds=300)
        await queries.select_route(vid, "app1", route="call_in")
        await queries.record_verification_rung(vid, route="call_in", outcome="selected")
        await run_migrations()
        await store.load()
        return vid

    vid = asyncio.run(setup())
    try:
        yield vid
    finally:
        asyncio.run(close_db())


def test_the_stored_settings_no_longer_name_the_rung(host):
    assert store.verification_route_order == "sms_out,flash_call,tg_gateway,sms_in"
    assert json.loads(store.get("verification_denied_routes")) == {"gmp_app": ["tg_user"]}
    assert asyncio.run(_stored("verification_call_in_ttl_seconds")) is None


def test_a_setting_that_no_longer_exists_leaves_no_row(host):
    assert asyncio.run(_stored("verification_proof_max_age_seconds")) is None


def test_the_routing_rule_is_readable_and_an_emptied_entry_refuses(host):
    assert rule.route_for("МегаФон") == ["tg_gateway", "flash_call"]
    assert rule.route_for("Теле2") == [rule.REFUSE]
    assert rule.route_for("МТС") == ["sms_out"]
    assert rule.route_for("Yota") == ["flash_call", "sms_out"]


def test_removing_the_head_does_not_start_ordinary_sms(host):
    """The modem sender reads the first route only. `[call_in, sms_out]` sent no ordinary
    message; promoting `sms_out` would start sending them without anyone asking."""
    assert rule.route_for("Билайн") == [rule.REFUSE]


def test_the_api_neither_offers_nor_takes_the_rung(host):
    from app.api.router import router as api

    app = FastAPI()
    app.include_router(api)
    app.state.modem = _Modem()
    client = TestClient(app)
    auth = {"Authorization": "Bearer token-app1"}
    asyncio.run(store.set_many({"gateway_msisdn": "+79990001122"}))
    created = client.post("/verifications", json={"phone": "+79261234889"}, headers=auth)
    assert created.status_code == 200, created.text
    assert "call_in" not in created.text
    r = client.post(f"/verifications/{created.json()['id']}/route",
                    json={"route": "call_in"}, headers=auth)
    assert (r.status_code, r.json()["detail"]["error"]) == (422, "route_not_offered")


def test_history_is_kept(host):
    async def read():
        db = await get_db()
        async with db.execute("SELECT phone, outcome FROM inbound_calls") as cur:
            calls = [tuple(r) for r in await cur.fetchall()]
        row = await queries.get_verification(host, "app1")
        return calls, row["route"]

    assert asyncio.run(read()) == ([(PHONE, "confirmed")], "call_in")


def test_a_second_start_changes_nothing(host):
    async def twice():
        before = {key: await _stored(key) for key in OLD}
        await run_migrations()
        return before, {key: await _stored(key) for key in OLD}

    before, after = asyncio.run(twice())
    assert before == after


@pytest.mark.parametrize("key,value", [
    ("operator_routes", "{not json at all"),
    ("operator_routes", '{"operator": "*"}'),
    ("verification_denied_routes", '["call_in"]'),
    ("verification_denied_routes", '{"gmp_app": 5}'),
    ("verification_denied_routes", '{"gmp_app": "call_in"}'),
])
def test_a_value_that_was_already_unreadable_is_left_exactly_as_it_was(host, key, value):
    async def start():
        await _store_raw({key: value})
        await run_migrations()
        return await _stored(key)

    assert asyncio.run(start()) == value


@pytest.mark.parametrize("path", [
    "/admin/settings", "/admin/modem", "/admin/verifications", "/admin/stats",
    f"/admin/messages?open={PHONE}", "/admin/apps",
])
def test_the_console_renders_over_the_old_rows(host, path):
    app = FastAPI()
    app.include_router(router)
    app.state.modem = _Modem()
    r = TestClient(app).get(path, headers=AUTH)
    assert r.status_code == 200, r.text


def test_the_verification_section_saves_what_it_shows(host):
    app = FastAPI()
    app.include_router(router)
    form = {key: store.get(key) for key in
            ("verification_route_order", "verification_denied_routes", "operator_routes")}
    r = TestClient(app).post("/admin/settings", headers=AUTH, data=form,
                             follow_redirects=False)
    assert r.status_code == 303, r.text


class _Modem:
    link_in_service = True
    can_transmit = False
    can_receive = True

    def health_snapshot(self):
        return {"modem_detected": True}

    async def collect_diagnostics(self, only=None):
        return [{"key": "gateway", "cmd": "—", "parsed": {"modem_detected": True}}]
