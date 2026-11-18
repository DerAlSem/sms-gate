"""`GET /numbers/{phone}/operator` — the gateway's answer to "who carries this number".

Asked by GM+ before a payment link goes out, so the cashier can be told a МегаФон number
will not get the text (SG-53). The door reads the cache and never waits for the resolver;
what it must not do is turn "not known yet" into an error or into a guess.
"""

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.api.router as api_router
from app.db import queries
from app.db.connection import close_db, init_db
from app.db.migrate import run_migrations
from app.settings_store import store

AUTH = {"Authorization": "Bearer token-app1"}
PHONE = "+79851600019"


@pytest.fixture
def client():
    async def setup():
        await init_db(":memory:")
        await run_migrations()
        await queries.create_app("app1", "token-app1")
        await store.load()

    asyncio.run(setup())
    application = FastAPI()
    application.include_router(api_router.router)
    try:
        yield TestClient(application)
    finally:
        asyncio.run(close_db())


@pytest.fixture
def spawned(monkeypatch):
    calls = []
    monkeypatch.setattr(api_router, "_spawn_lookup", calls.append)
    return calls


def _save(phone, operator, region="Москва"):
    asyncio.run(queries.save_number_operator(phone, operator, region))


def _ask(client, phone=PHONE, headers=AUTH):
    return client.get(f"/numbers/{phone}/operator", headers=headers)


def test_a_cached_operator_is_returned_with_its_region_and_age(client, spawned):
    _save(PHONE, "МТС")
    body = _ask(client).json()
    assert body["known"] is True
    assert body["operator"] == "МТС"
    assert body["region"] == "Москва"
    assert body["checked_at"]
    assert body["sms_text"] is True        # the shipped rule sends the rest by sms_out
    assert spawned == []                   # nothing to resolve


def test_megafon_is_not_carried_by_sms_text(client, spawned):
    _save(PHONE, "МЕГАФОН")                # either spelling the cache holds
    body = _ask(client).json()
    assert body["known"] is True
    assert body["sms_text"] is False


def test_the_flag_follows_the_rule_not_a_name(client, spawned):
    import json
    asyncio.run(store.set_many({"operator_routes": json.dumps(
        [{"operator": "МТС", "routes": ["flash_call"]},
         {"operator": "*", "routes": ["sms_out"]}], ensure_ascii=False)}))
    _save(PHONE, "МТС")
    assert _ask(client).json()["sms_text"] is False


def test_no_cache_row_is_unknown_and_starts_the_lookup(client, spawned):
    r = _ask(client)
    assert r.status_code == 200
    body = r.json()
    assert body["known"] is False
    assert body["operator"] is None and body["sms_text"] is None
    assert spawned == [PHONE]              # behind the answer, for the next ask


def test_a_row_naming_nobody_is_unknown_not_an_operator(client, spawned):
    _save(PHONE, None)
    body = _ask(client).json()
    assert body["known"] is False
    assert body["operator"] is None and body["sms_text"] is None
    assert spawned == [PHONE]


def test_a_foreign_number_is_unknown_and_never_looked_up(client, spawned):
    r = _ask(client, "+14155552671")
    assert r.status_code == 200
    assert r.json()["known"] is False
    assert spawned == []


def test_a_national_format_is_normalised(client, spawned):
    _save(PHONE, "МТС")
    assert _ask(client, "89851600019").json()["phone"] == PHONE


def test_garbage_is_refused(client, spawned):
    assert _ask(client, "hello").status_code == 422


def test_a_token_is_required(client, spawned):
    assert _ask(client, headers={}).status_code == 403   # HTTPBearer, as on every door
    assert _ask(client, headers={"Authorization": "Bearer nope"}).status_code == 401


def test_an_unreadable_rule_leaves_the_flag_unsaid(client, spawned, monkeypatch):
    from app.verification import rule

    def broken(operator):
        raise rule.UnreadableRule("hand-edited into nonsense")

    monkeypatch.setattr(rule, "route_for", broken)
    _save(PHONE, "МТС")
    body = _ask(client).json()
    assert body["known"] is True and body["operator"] == "МТС" and body["sms_text"] is None
