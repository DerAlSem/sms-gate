"""The doors: create, select, check, poll.

The shape is the owner's decision of 18.09.2026 and it is what this change exists to add.
Creating a verification **proves** routes; it does not place anything. The consumer picks
one, and only then does the gateway begin carrying it. A list to choose from is not a
licence to hop: the gateway never moves a verification to another route by itself, because
a person told to watch Telegram whose verification silently becomes an SMS is looking at
the wrong screen while the right one already shows the code.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.db import queries
from app.db.connection import close_db, get_db, init_db
from app.db.migrate import run_migrations
from app.settings_store import store
from app.verification.routes import SMS_IN, SMS_OUT, TG_GATEWAY

PHONE = "+79261234888"
AUTH = {"Authorization": "Bearer token-app1"}


class FakeModem:
    link_in_service = True
    can_transmit = True
    can_receive = True

    def health_snapshot(self):
        return {"modem_detected": True}

    async def enqueue(self, *args, **kwargs):
        return None


class TextingOnly(FakeModem):
    """Receives and cannot transmit: nothing cheaper proves itself, so `sms_in` is offered."""

    link_in_service = False
    can_transmit = False


class Down(TextingOnly):
    can_receive = False


def _only_texting(app):
    app.state.modem = TextingOnly()


def _text_the_code(vid):
    async def confirm():
        code = (await queries.get_verification(vid, "app1"))["code"]
        return await queries.confirm_by_inbound_message(PHONE, code=code, method=SMS_IN)

    return asyncio.run(confirm())


@pytest.fixture
def app():
    """The public router on a bare app, as the other door tests build it.

    Deliberately not `app.main:app`: its lifespan opens serial ports and starts the modem
    loops, and none of that is what a door is being asked about here.
    """
    from fastapi import FastAPI

    from app.api.router import router

    async def setup():
        await init_db(":memory:")
        await run_migrations()
        await queries.create_app("app1", "token-app1")
        await queries.create_app("app2", "token-app2")
        await store.load()
        # Words for app1: the modem is the rung a stock fixture can offer.
        await store.set_many({
            "gateway_msisdn": "+79990001122",
            "verification_templates": '[{"app_id":"app1","template":"code {code}"}]',
        })

    asyncio.run(setup())
    application = FastAPI()
    application.include_router(router)
    application.state.modem = FakeModem()
    try:
        yield application
    finally:
        asyncio.run(close_db())


@pytest.fixture
def client(app):
    return TestClient(app)


def _create(client, phone=PHONE, headers=None, **extra):
    return client.post("/verifications", json={"phone": phone, **extra},
                       headers=headers or AUTH)


# --- creation proves, and places nothing ------------------------------------------------

def test_creation_answers_with_an_id_and_the_routes_that_can_carry_it(client):
    r = _create(client)
    assert r.status_code == 200, r.text
    body = r.json()
    assert isinstance(body["id"], int)
    # `sms_out` rides here from 21.09.2026 (task 4.17c): the shipped rule sends an
    # unresolved operator to the modem, and the modem can transmit in this fixture.
    assert [o["route"] for o in body["routes"]] == [SMS_OUT]


def test_the_answer_says_what_the_person_must_do_and_names_no_estate(app, client):
    _only_texting(app)
    body = _create(client).json()
    instruction = body["routes"][0]["instruction"]
    assert "+79990001122" in instruction
    for word in ("SIM", "modem", "ttyUSB", "vendor", "Quectel"):
        assert word.lower() not in instruction.lower()


def test_nothing_is_placed_before_a_selection(client):
    """No call placed, no message composed, no vendor charged — and the row says so by
    holding no route at all."""
    vid = _create(client).json()["id"]

    async def row():
        return dict(await queries.get_verification(vid, "app1"))

    assert asyncio.run(row())["route"] is None


def test_the_creation_answer_never_carries_the_code(client):
    """A code returned to an application lets that application confirm a verification
    without the code ever reaching the person. Which is the whole guarantee, gone."""
    body = _create(client).json()
    assert "code" not in body


def test_an_application_that_supplies_its_own_code_is_refused(client):
    """The party that answers "is this code correct" must be the party that knows what to
    compare against; splitting the secret from its matcher is what makes short codes
    unsafe."""
    r = _create(client, code="1234")
    assert r.status_code == 422
    assert "code" in r.text


def test_a_blocked_number_is_refused_without_opening_anything(client):
    """Task 4.21, first half — and the second sentence of the name is the load-bearing one.

    🔴 **It was unasserted until 21.09.2026, and measured rather than suspected:** moving
    the blacklist check to *after* `create_verification` — so that a blocked number is
    refused having had a row opened, a live code generated and every probe spent — left
    the whole suite green, this test included. A guard whose name states a property
    nothing reads is the loudest half of a defect hiding the quiet half.

    Both halves are here now. The refusal is the loud one; the row that must not exist is
    the quiet one, and it is the one that matters: an open verification on a blacklisted
    number is a live code in the store for a number the gateway has decided not to write
    to, and `open_codes_for` counts it against every later request for that number.
    """
    async def block():
        await queries.block_phone(PHONE)

    async def opened():
        return await queries.verifications_for_phone(PHONE)

    asyncio.run(block())
    r = _create(client)
    assert r.status_code == 422
    assert "blacklist" in r.text.lower()
    assert asyncio.run(opened()) == [], \
        "a blacklisted number was refused, but a verification had already been opened"


def test_an_unblocked_number_on_the_same_door_still_opens_one(client):
    """The positive control. Same door, same application, same number — the only
    difference is the blacklist, so a guard that passed by opening nothing for anybody
    fails here."""
    body = _create(client).json()

    async def opened():
        return await queries.verifications_for_phone(PHONE)

    assert [row["id"] for row in asyncio.run(opened())] == [body["id"]]


def test_no_route_proving_itself_is_refused_in_the_same_answer(app, client):
    """6.7 — rather than opening a verification whose only possible outcome is to expire."""
    app.state.modem = Down()
    r = _create(client)
    assert r.status_code == 422
    assert "no_route_available" in r.text

    async def count():
        db = await __import__("app.db.connection", fromlist=["x"]).get_db()
        async with db.execute("SELECT COUNT(*) FROM verifications") as cur:
            return (await cur.fetchone())[0]

    assert asyncio.run(count()) == 0, "a verification was opened that can only expire"


# --- selection --------------------------------------------------------------------------

def test_the_consumer_picks_a_route_and_the_gateway_carries_it_by_that_one(app, client):
    _only_texting(app)
    vid = _create(client).json()["id"]
    r = client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)
    assert r.status_code == 200, r.text
    assert r.json()["route"] == SMS_IN

    async def row():
        return dict(await queries.get_verification(vid, "app1"))

    assert asyncio.run(row())["route"] == SMS_IN


def test_a_route_that_was_never_offered_is_refused_with_that_reason(client):
    vid = _create(client).json()["id"]
    r = client.post(f"/verifications/{vid}/route", json={"route": "flash_call"},
                    headers=AUTH)
    assert r.status_code == 422
    assert "not_offered" in r.text


def test_a_route_whose_precondition_has_since_lapsed_is_refused(app, client):
    """Refused with that reason rather than attempted: the proof decays after the offer,
    and the gap between offer and selection is where it decays."""
    _only_texting(app)
    vid = _create(client).json()["id"]
    app.state.modem = Down()
    r = client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)
    assert r.status_code == 422
    assert "not_offered" in r.text


def test_a_second_selection_is_refused_rather_than_hopping(app, client):
    """The gateway never moves a verification to another route by itself, and it does not
    let the door do it either — one route at a time."""
    _only_texting(app)
    vid = _create(client).json()["id"]
    client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)
    r = client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)
    assert r.status_code == 422
    assert "already_selected" in r.text


# --- ownership ---------------------------------------------------------------------------

def test_another_application_cannot_see_or_spend_a_verification(client):
    """Indistinguishable from a missing one, and no attempt spent: one token walking
    another's verifications does worse than read them."""
    vid = _create(client).json()["id"]
    other = {"Authorization": "Bearer token-app2"}
    assert client.get(f"/verifications/{vid}", headers=other).status_code == 404
    assert client.post(f"/verifications/{vid}/check", json={"code": "0000"},
                       headers=other).status_code == 404

    async def attempts():
        return dict(await queries.get_verification(vid, "app1"))["attempts"]

    assert asyncio.run(attempts()) == 0


# --- poll ---------------------------------------------------------------------------------

def test_the_poll_names_the_method_that_confirmed(app, client):
    """An application whose stakes do not tolerate the weakest of these must be able to
    see what it got, and must not have to assume the strongest."""
    _only_texting(app)
    vid = _create(client).json()["id"]
    client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)

    assert _text_the_code(vid) == vid
    body = client.get(f"/verifications/{vid}", headers=AUTH).json()
    assert body["status"] == "confirmed"
    assert body["method"] == SMS_IN
    assert "code" not in body


# --- 4.47 — the template refusal, and it belongs to the rung rather than the application

def test_an_application_with_no_template_is_refused_at_accept(app, client):
    """The requirement's own words: SHALL NOT accept a request it already knows it
    cannot fulfil in order to fail it afterwards.

    The reason names the template. Refused as `no_route_available` it would send an
    operator looking at the modem, the rule and the ladder for a setting that is one
    line of configuration — and refused *after* acceptance it would spend a code, a row
    and the person's patience to say the same thing.
    """
    async def clear():
        await store.set_many({"verification_templates": "[]"})

    asyncio.run(clear())
    r = _create(client)
    assert r.status_code == 422, r.text
    assert "template" in r.text.lower(), r.text

    async def opened():
        return await queries.verifications_for_phone(PHONE)

    assert asyncio.run(opened()) == [], \
        "a verification was opened for a code that could never have been composed"


def test_the_same_estate_with_a_template_opens_one(app, client):
    """The positive control on the refusal: the only thing that differs is the setting."""
    async def configure():
        await store.set_many({"verification_templates":
                              '[{"app_id":"app1","template":"code {code}"}]'})

    asyncio.run(configure())
    r = _create(client)
    assert r.status_code == 200, r.text
    assert [o["route"] for o in r.json()["routes"]] == [SMS_OUT]


def test_a_template_for_another_rung_does_not_serve_the_modem(app, client):
    """SG-34: the template belongs to the rung. An application whose only template names
    `tg_user` has no words for `sms_out`, and when the modem is all that is left the
    request is refused exactly as if it had none."""
    async def configure():
        await store.set_many({"verification_templates":
                              '[{"app_id":"app1","route":"tg_user","template":"c {code}"}]'})

    asyncio.run(configure())
    r = _create(client)
    assert r.status_code == 422, r.text
    assert "template" in r.text.lower(), r.text


def test_a_template_naming_the_modem_serves_it(app, client):
    """The positive control: the same estate, the template naming `sms_out`."""
    async def configure():
        await store.set_many({"verification_templates":
                              '[{"app_id":"app1","route":"sms_out",'
                              '"template":"КОД {code_words}"}]'})

    asyncio.run(configure())
    r = _create(client)
    assert r.status_code == 200, r.text


def test_no_template_does_not_refuse_a_verification_a_paid_rung_can_carry(app, client):
    """The requirement's second scenario, and the reason the refusal follows the **rung**.

    Neither paid rung carries text of ours — `sendVerificationMessage` takes a `code` and
    no message body at all — so an application with no template is still served by them.
    A refusal keyed on the application, or on the rule naming `sms_out` for this
    operator, would refuse a request this gateway can in fact fulfil: the consumer may
    pick the Telegram rung, and a rung the rule does not name is still carried alone.
    """
    async def configure():
        await store.set_many({"verification_templates": "[]",
                              "tg_gateway_token": "a-token"})

    asyncio.run(configure())
    r = _create(client)
    assert r.status_code == 200, r.text
    assert TG_GATEWAY in [o["route"] for o in r.json()["routes"]]


def test_no_template_does_not_refuse_one_the_subscriber_carries(app, client):
    """The same argument for the rung on which the **person** reaches us: it carries a
    code by construction and there is no wording of ours anywhere in them."""
    _only_texting(app)
    async def clear():
        await store.set_many({"verification_templates": "[]"})

    asyncio.run(clear())
    r = _create(client)
    assert r.status_code == 200, r.text
    assert SMS_IN in [o["route"] for o in r.json()["routes"]]


# --- the one exception, and it follows the rung rather than the application -------------

def test_the_code_comes_back_only_when_the_person_is_the_one_who_must_type_it(app, client):
    """On `sms_in` the person reads the code from the screen in front of them and texts it
    from the number being verified, so the owning application must be able to display it —
    it has no other way. The exception follows the rung, not the application.

    It is handed over **on selection**, not on creation: at creation no rung is chosen,
    and handing the code to an application that then picks a rung the gateway carries
    would give away the secret for nothing.
    """
    # Nothing cheaper proves itself, so this rung is on the ladder — which is the only
    # state in which it can be selected at all: the modem cannot transmit and can still
    # receive, which is the whole case for offering `sms_in`.
    _only_texting(app)
    vid = _create(client).json()["id"]
    r = client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)
    assert r.status_code == 200, r.text
    assert r.json()["code"].isdigit() and len(r.json()["code"]) == 4


def test_the_same_application_on_another_rung_is_not_given_the_code(client):
    """The exception is a route's, not an application's. A code returned on a rung the
    gateway itself carries lets the application confirm without the person ever being
    reached, which is the whole guarantee gone."""
    vid = _create(client).json()["id"]
    r = client.post(f"/verifications/{vid}/route", json={"route": SMS_OUT}, headers=AUTH)
    assert r.status_code == 200, r.text
    assert r.json().get("code") is None


# --- the record of a selected rung --------------------------------------------------

def test_the_selected_rung_is_recorded_as_a_rung_attempted(app, client):
    """7.1 — per rung, not per verification, because a ladder has more than one and a
    column on the verification would answer "what did this cost" by overwriting half."""
    _only_texting(app)
    vid = _create(client).json()["id"]
    client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)

    async def rungs():
        from app.db.connection import get_db
        db = await get_db()
        async with db.execute(
            "SELECT verification_id, route, outcome FROM verification_rungs"
        ) as cur:
            return [tuple(r) for r in await cur.fetchall()]

    assert asyncio.run(rungs()) == [(vid, SMS_IN, "selected")]


# --- a rung that failed ends it, and the answer says what is left -----------------------

def _fail(vid, reason="route_unavailable"):
    async def go():
        return await queries.fail_verification(vid, reason=reason)
    return asyncio.run(go())


def test_a_failed_rung_ends_the_verification_and_the_answer_carries_what_is_left(app, client):
    """6.5 — moving on is the consumer's act, and an act needs something to act on.

    The gateway does not hop. What it owes instead is the remaining ladder, named in the
    same answer as the reason, so that selecting again is something the consumer can do
    rather than something it must rediscover by opening a verification and reading the
    list it gets back.
    """
    _only_texting(app)
    vid = _create(client).json()["id"]
    client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)
    assert _fail(vid) is True
    app.state.modem = FakeModem()

    body = client.get(f"/verifications/{vid}", headers=AUTH).json()
    assert body["status"] == "failed"
    assert body["reason"] == "route_unavailable"
    assert [o["route"] for o in body["routes"]] == [SMS_OUT]


def test_the_rung_that_failed_is_not_among_what_is_left_though_it_could_prove_itself(
        app, client):
    """The positive control, and the reason this guard is not the one above.

    The modem receives throughout this test, so `sms_in` would prove itself if asked: its
    absence from the remaining ladder is because it is the rung that failed, not because
    it could not answer. Without this, a registry that simply stopped offering `sms_in`
    would pass the guard above while saying something else entirely.
    """
    _only_texting(app)
    vid = _create(client).json()["id"]
    assert [o["route"] for o in _create(client).json()["routes"]] == [SMS_IN]

    client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)
    assert _fail(vid) is True

    body = client.get(f"/verifications/{vid}", headers=AUTH).json()
    assert SMS_IN not in [o["route"] for o in body["routes"]]


def test_what_is_left_says_what_the_person_must_do(app, client):
    """A route named without its instruction is not an offer — same contract as creation."""
    _only_texting(app)
    vid = _create(client).json()["id"]
    client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)
    _fail(vid)
    app.state.modem = FakeModem()

    offers = client.get(f"/verifications/{vid}", headers=AUTH).json()["routes"]
    assert offers, "nothing was left to offer, so this guard asserted nothing"
    for offer in offers:
        assert offer["instruction"].strip(), \
            f"{offer['route']} was named with no instruction, which is not an offer"


def test_a_verification_still_being_carried_is_offered_nothing(app, client):
    """Because a list handed over while one rung is live reads as a licence to hop, and
    the whole of 6.5 is that it is not one."""
    _only_texting(app)
    vid = _create(client).json()["id"]
    client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)

    body = client.get(f"/verifications/{vid}", headers=AUTH).json()
    assert body["status"] == "pending"
    assert body["routes"] == []


def test_a_confirmed_verification_is_offered_nothing(app, client):
    """Nothing is left to do, and a ladder under a confirmation invites a second one."""
    _only_texting(app)
    vid = _create(client).json()["id"]
    client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)

    assert _text_the_code(vid) == vid
    assert client.get(f"/verifications/{vid}", headers=AUTH).json()["routes"] == []


def test_selecting_again_on_a_verification_that_failed_is_refused_as_ended(app, client):
    """The owner's decision of 19.09.2026: failure is terminal, and a fresh verification
    is what carries the next attempt.

    Refused **as ended**, not as `already_selected`. That answer is about the route and
    would send a consumer looking for a way to release it; what actually happened is that
    the verification is over, and the list it now carries is for the next one.
    """
    _only_texting(app)
    vid = _create(client).json()["id"]
    client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)
    assert _fail(vid) is True

    r = client.post(f"/verifications/{vid}/route", json={"route": SMS_OUT}, headers=AUTH)
    assert r.status_code == 422
    assert "verification_failed" in r.text
    assert "already_selected" not in r.text


def test_a_verification_still_open_is_still_refused_as_already_carried(app, client):
    """The positive control: the ending check must not swallow the hop refusal, which is
    the older and more load-bearing of the two."""
    _only_texting(app)
    vid = _create(client).json()["id"]
    client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)

    r = client.post(f"/verifications/{vid}/route", json={"route": SMS_OUT}, headers=AUTH)
    assert r.status_code == 422
    assert "already_selected" in r.text


# --- the check door is not a way round the arriving message -----------------------------

def _open_texting(app, client):
    _only_texting(app)
    vid = _create(client).json()["id"]
    r = client.post(f"/verifications/{vid}/route", json={"route": SMS_IN}, headers=AUTH)
    assert r.status_code == 200, r.text
    return vid, r.json()["code"]


def _check(client, vid, code):
    return client.post(f"/verifications/{vid}/check", json={"code": code}, headers=AUTH)


def _status_of(client, vid):
    return client.get(f"/verifications/{vid}", headers=AUTH).json()


def test_the_code_handed_to_the_application_confirms_nothing_at_the_check_door(app, client):
    """On `sms_in` the application is given the code to show it. Accepted back here, it
    would prove the number with nothing ever having come from it."""
    vid, code = _open_texting(app, client)
    r = _check(client, vid, code)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert (detail["error"], detail["route"]) == ("not_checkable", SMS_IN)
    assert _status_of(client, vid)["status"] == "pending"


def test_a_refused_check_spends_no_attempt_and_the_message_still_confirms(app, client):
    vid, code = _open_texting(app, client)
    wrong = "0000" if code != "0000" else "1111"
    for _ in range(store.verification_max_attempts + 1):
        assert _check(client, vid, wrong).status_code == 422
    assert _status_of(client, vid)["attempts"] == 0
    _text_the_code(vid)
    body = _status_of(client, vid)
    assert (body["status"], body["method"]) == ("confirmed", SMS_IN)


def test_a_confirmed_arriving_message_is_still_answered_at_the_check_door(app, client):
    """The refusal is about confirming. A finished verification is reported as finished."""
    vid, code = _open_texting(app, client)
    _text_the_code(vid)
    r = _check(client, vid, code)
    assert (r.status_code, r.json()["outcome"]) == (200, "already_confirmed")


def test_an_expired_arriving_event_verification_is_answered_as_expired(app, client):
    """Past its deadline and not yet swept: the deadline is the word, not the route."""
    vid, code = _open_texting(app, client)

    async def overdue():
        db = await get_db()
        await db.execute("UPDATE verifications SET expires_at = "
                         "datetime('now', '-1 seconds') WHERE id = ?", (vid,))
        await db.commit()

    asyncio.run(overdue())
    r = _check(client, vid, code)
    assert (r.status_code, r.json()["outcome"]) == (200, "expired")
