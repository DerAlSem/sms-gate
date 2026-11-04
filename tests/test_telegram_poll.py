import asyncio

import app.telegram_poll as tp
from app.db.connection import init_db, close_db
from app.db.migrate import run_migrations
from app.db import queries


class FakeModem:
    def __init__(self):
        self.enqueued = []

    async def enqueue(self, message_id, phone, text, app_id=""):
        self.enqueued.append((message_id, phone, text, app_id))


def _reply_update(update_id, chat_id, reply_to_id, text):
    return {
        "update_id": update_id,
        "channel_post": {
            "chat": {"id": chat_id},
            "text": text,
            "reply_to_message": {"message_id": reply_to_id},
        },
    }


def test_known_reply_enqueues_sms():
    async def run():
        await init_db(":memory:")
        await run_migrations()
        await queries.add_notify_ref(100, "+79991234567")
        modem = FakeModem()
        await tp._handle_update(_reply_update(1, -100123, 100, "ответ абоненту"), -100123, modem)
        await close_db()
        return modem.enqueued
    enq = asyncio.run(run())
    assert len(enq) == 1
    _mid, phone, text, app_id = enq[0]
    assert phone == "+79991234567"
    assert text == "ответ абоненту"
    assert app_id == "telegram"


def test_wrong_chat_ignored():
    async def run():
        await init_db(":memory:")
        await run_migrations()
        await queries.add_notify_ref(100, "+79991234567")
        modem = FakeModem()
        await tp._handle_update(_reply_update(1, -999, 100, "x"), -100123, modem)
        await close_db()
        return modem.enqueued
    assert asyncio.run(run()) == []


def test_no_reply_ignored():
    async def run():
        await init_db(":memory:")
        await run_migrations()
        modem = FakeModem()
        upd = {"update_id": 1, "channel_post": {"chat": {"id": -100123}, "text": "hi"}}
        await tp._handle_update(upd, -100123, modem)
        await close_db()
        return modem.enqueued
    assert asyncio.run(run()) == []


def test_unknown_ref_no_enqueue():
    async def run():
        await init_db(":memory:")
        await run_migrations()
        modem = FakeModem()
        await tp._handle_update(_reply_update(1, -100123, 777, "x"), -100123, modem)
        await close_db()
        return modem.enqueued
    assert asyncio.run(run()) == []


def test_empty_text_ignored():
    async def run():
        await init_db(":memory:")
        await run_migrations()
        await queries.add_notify_ref(100, "+79991234567")
        modem = FakeModem()
        await tp._handle_update(_reply_update(1, -100123, 100, ""), -100123, modem)
        await close_db()
        return modem.enqueued
    assert asyncio.run(run()) == []


def test_drain_backlog_returns_last_plus_one(monkeypatch):
    async def fake_get_updates(token, offset, timeout):
        return [{"update_id": 7}, {"update_id": 8}]
    monkeypatch.setattr(tp, "_get_updates", fake_get_updates)
    assert asyncio.run(tp._drain_backlog("tok")) == 9


def test_drain_backlog_empty_returns_zero(monkeypatch):
    async def fake_get_updates(token, offset, timeout):
        return []
    monkeypatch.setattr(tp, "_get_updates", fake_get_updates)
    assert asyncio.run(tp._drain_backlog("tok")) == 0


def test_reply_to_a_blacklisted_number_is_ignored():
    """Blocking has to mean the same thing on every path that creates a message.

    This one had no check — survivable while blocking meant a trip to its own tab,
    but it is now one click inside any conversation, so "blocked, and it replied
    anyway" was a click away.
    """
    async def run():
        await init_db(":memory:")
        await run_migrations()
        await queries.add_notify_ref(100, "+79991234567")
        await queries.block_phone("+79991234567")
        modem = FakeModem()
        await tp._handle_update(_reply_update(1, -100123, 100, "ответ"), -100123, modem)
        rows = await queries.list_thread_page("all", None, None, "out", 10, 0)
        await close_db()
        return modem.enqueued, rows
    enqueued, rows = asyncio.run(run())
    assert enqueued == []
    assert rows == [], "and nothing was persisted either"


# --- the route the poller takes: relay first, direct as fallback (SG-2) ---
#
# The operator's reply channel is a Telegram call like any other, and for months it held
# the vendor's address as a module constant — the one shape the outbound-reachability
# requirement exists to remove: a caller that cannot be repointed without an edit nobody
# knows is due. These pin the behaviour against the routes, not against URLs in isolation.

import pytest

from app.settings_store import store


def _fake_async_http(monkeypatch, outcomes):
    """Fake httpx.AsyncClient where `outcomes[url_prefix]` is an Exception to raise or an
    (status, body) tuple to answer with. Returns the list of (url, params) it saw."""
    seen = []

    class FakeResp:
        def __init__(self, code, body):
            self.status_code, self._body = code, body

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self):
            return self._body

    class FakeClient:
        def __init__(self, timeout=None):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None):
            seen.append((url, dict(params) if params else {}))
            for prefix, outcome in outcomes.items():
                if url.startswith(prefix):
                    if isinstance(outcome, Exception):
                        raise outcome
                    return FakeResp(*outcome)
            raise AssertionError(f"unexpected route: {url}")

    monkeypatch.setattr(tp.httpx, "AsyncClient", FakeClient)
    return seen


def test_get_updates_calls_the_relay_first_when_configured(monkeypatch):
    """With a relay configured, the call is made through it — trailing slash and all —
    and the vendor's address is never touched while the relay answers."""
    seen = _fake_async_http(
        monkeypatch, {"http://relay.invalid": (200, {"result": [{"update_id": 5}]})})
    monkeypatch.setitem(store._cache, "alert_relay_base", "http://relay.invalid/")
    updates = asyncio.run(tp._get_updates("T", 0, 0))
    assert updates == [{"update_id": 5}]
    assert [u for u, _ in seen] == ["http://relay.invalid/botT/getUpdates"]


def test_get_updates_falls_back_to_the_direct_route(monkeypatch):
    seen = _fake_async_http(monkeypatch, {
        "http://relay.invalid": RuntimeError("no route"),
        "https://api.telegram.org": (200, {"result": []}),
    })
    monkeypatch.setitem(store._cache, "alert_relay_base", "http://relay.invalid")
    assert asyncio.run(tp._get_updates("T", 0, 0)) == []
    assert [u for u, _ in seen] == [
        "http://relay.invalid/botT/getUpdates",
        "https://api.telegram.org/botT/getUpdates",
    ]


def test_get_updates_without_a_relay_goes_direct(monkeypatch):
    seen = _fake_async_http(
        monkeypatch, {"https://api.telegram.org": (200, {"result": []})})
    monkeypatch.delitem(store._cache, "alert_relay_base", raising=False)
    assert asyncio.run(tp._get_updates("T", 0, 0)) == []
    assert [u for u, _ in seen] == ["https://api.telegram.org/botT/getUpdates"]


def test_a_relay_error_page_is_a_route_failure_not_an_answer(monkeypatch):
    """A 502 from the relay's nginx is an answer, but it is the relay's, not the vendor's —
    the poller must treat it as this route failing and try the next one."""
    seen = _fake_async_http(monkeypatch, {
        "http://relay.invalid": (502, {}),
        "https://api.telegram.org": (200, {"result": []}),
    })
    monkeypatch.setitem(store._cache, "alert_relay_base", "http://relay.invalid")
    assert asyncio.run(tp._get_updates("T", 0, 0)) == []
    assert len(seen) == 2


def test_every_route_failing_raises_for_the_loop_to_back_off(monkeypatch):
    _fake_async_http(monkeypatch, {"http://relay.invalid": RuntimeError("no"),
                                   "https://api.telegram.org": RuntimeError("no")})
    monkeypatch.setitem(store._cache, "alert_relay_base", "http://relay.invalid")
    with pytest.raises(Exception):
        asyncio.run(tp._get_updates("T", 0, 0))


def test_get_updates_keeps_the_long_poll_timeout(monkeypatch):
    """The relay must see the real poll timeout, or its read timeout cannot be sized
    against it — long polling degraded to an error every cycle is the failure this pins."""
    seen = _fake_async_http(
        monkeypatch, {"https://api.telegram.org": (200, {"result": []})})
    monkeypatch.delitem(store._cache, "alert_relay_base", raising=False)
    asyncio.run(tp._get_updates("T", 12, 30))
    assert seen[0][1]["timeout"] == 30


def test_delete_webhook_goes_through_the_relay_first(monkeypatch):
    seen = _fake_async_http(
        monkeypatch, {"http://relay.invalid": (200, {"ok": True})})
    monkeypatch.setitem(store._cache, "alert_relay_base", "http://relay.invalid")
    asyncio.run(tp._delete_webhook("T"))
    assert [u for u, _ in seen] == ["http://relay.invalid/botT/deleteWebhook"]
