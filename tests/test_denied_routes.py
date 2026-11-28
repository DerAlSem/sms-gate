"""SG-52: rungs an application is denied (owner's decision of 05.11.2026).

GM+ takes a login code over `sms_out` and `flash_call` only. The setting that says so is
blank on shipping, so the first test is that blank changes nothing; the rest are the two
places a denied rung could still get through — the offer and the walk down the rule.
"""

import asyncio

import pytest

from app.db import queries
from app.settings_store import store, validate_raw
from app.verification import app_routes, ladder, placement
from app.verification.routes import FLASH_CALL, SMS_OUT, TG_GATEWAY, TG_USER

# The fixtures are the door tests' own: the same bare app, the same scripted vendor.
from tests.test_the_door_that_walks_the_ladder import (  # noqa: F401
    AUTH, PHONE, alerts, app, client, vendor, _open, _select,
)


def _deny(raw: str):
    asyncio.run(store.set_many({"verification_denied_routes": raw}))


def _offered(client):
    return [o["route"] for o in _open(client)["routes"]]


def test_blank_denies_nothing(client, vendor):
    assert TG_GATEWAY in _offered(client)


def test_a_denied_rung_is_not_offered(client, vendor):
    _deny('{"app1": ["tg_gateway"]}')
    assert TG_GATEWAY not in _offered(client)


def test_a_denied_rung_cannot_be_selected_and_the_vendor_is_never_asked(client, vendor):
    calls, _ = vendor
    body = _open(client)                     # offered while nothing is denied
    assert TG_GATEWAY in [o["route"] for o in body["routes"]]
    _deny('{"app1": ["tg_gateway"]}')        # the owner closes it before the pick

    r = _select(client, body["id"])

    assert r.status_code == 422
    assert r.json()["detail"]["error"] == "route_not_offered"
    assert calls["checked"] == [] and calls["sent"] == [], \
        "a denied rung reached the vendor"


def test_another_application_is_not_affected(client, vendor):
    _deny('{"gmp_app": ["tg_gateway"]}')
    assert TG_GATEWAY in _offered(client)


def test_a_denied_rung_is_dropped_from_the_walk_but_the_selected_one_stays(
        client, vendor, monkeypatch):
    """The rule may carry on past the selected rung to a denied one."""
    async def rule_with_telegram_after_sms():
        await store.set_many({"operator_routes": '[{"operator":"МегаФон",'
                              '"routes":["sms_out","tg_gateway","flash_call"]},'
                              '{"operator":"*","routes":["sms_out"]}]'})
    asyncio.run(rule_with_telegram_after_sms())
    asyncio.run(store.set_many({"verification_templates":
                                '[{"app_id":"app1","template":"code {code}"}]'}))
    _deny('{"app1": ["tg_gateway"]}')
    seen = {}

    async def fake_walk(verification_id, *, rungs, **kw):
        seen["rungs"] = list(rungs)
        return ladder.Walk(carried_by=rungs[0])

    monkeypatch.setattr(placement.ladder, "walk", fake_walk)

    r = asyncio.run(placement.place(
        _open(client)["id"], app_id="app1", operator="МегаФон", phone=PHONE,
        route=SMS_OUT, modem=client.app.state.modem))

    assert seen["rungs"] == [SMS_OUT, FLASH_CALL]
    assert r.carried_by == SMS_OUT


@pytest.mark.parametrize("raw", [
    "", '{"gmp_app": []}', '{"gmp_app": ["tg_user", "tg_gateway"]}',
])
def test_valid_values_are_accepted(raw):
    validate_raw("appdeny", raw)


@pytest.mark.parametrize("raw", [
    "{", "[]", '{"gmp_app": "tg_user"}', '{"gmp_app": ["nope"]}',
    '{"gmp_app": ["tg_user", "tg_user"]}', '{"": ["tg_user"]}',
])
def test_malformed_values_are_refused_at_save(raw):
    with pytest.raises(ValueError):
        validate_raw("appdeny", raw)


def test_parse_never_raises_on_old_garbage():
    assert app_routes.parse("{") == {}
    assert app_routes.denied_for("[]", "gmp_app") == frozenset()
    assert app_routes.denied_for('{"gmp_app": ["tg_user"]}', None) == frozenset()
    assert app_routes.denied_for('{"gmp_app": ["tg_user"]}', "gmp_app") == {TG_USER}
