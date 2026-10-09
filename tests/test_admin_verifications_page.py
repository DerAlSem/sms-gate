# tests/test_admin_verifications_page.py
"""Every number's verifications, on a page of their own.

The messages view stitches a number's verifications under that number's SMS row, so a
route that places no message — flash_call dials, tg_user writes to a messenger — is
invisible at any click: there is no row to expand. This page is the whole list, codes
and all vendors' references, reached without a single message existing.

The rungs sit behind a click on the row (SG-46, the owner's choice): the list answers
"whose login, when, by which route", and the expansion answers "what did each rung do,
what did it cost" — the same split the SMS list makes between a row and its conversation.

The two traps of the sibling file are guarded here too: the code must never reach the
screen, and the cost is printed as recorded (a refund already zeroed it).
"""

import asyncio
import base64

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.admin.router import router
from app.db import queries
from app.db.connection import get_db, init_db, close_db
from app.db.migrate import run_migrations
from app.settings_store import store
from app.verification import ladder

_AUTH = {"Authorization": "Basic " + base64.b64encode(b"admin:change-me").decode()}

PHONE = "+79991112233"
OTHER = "+79994445566"
CODE = "483921"


def _run(body):
    async def wrapper():
        await init_db(":memory:")
        await run_migrations()
        await store.load()
        try:
            await body()
        finally:
            await close_db()
    asyncio.run(wrapper())


def _anchor(verification_id: int) -> str:
    """How a verification is found on the page — see the sibling file for why not `#id`."""
    return f'id="verification-{verification_id}"'


async def _page(**params) -> str:
    """The verifications list, as a support call reaches it — no message needs to exist."""
    app = FastAPI()
    app.include_router(router)
    c = TestClient(app, cookies={"lang": "ru"})
    r = c.get("/admin/verifications", headers=_AUTH, params=params or None,
              follow_redirects=True)
    assert r.status_code == 200, r.status_code
    return r.text


async def _app_row() -> None:
    await queries.create_app("sp_app", "tok-sp")


async def _verification(phone: str = PHONE, *, code: str = CODE) -> int:
    return await queries.create_verification(
        "sp_app", phone, code=code, ttl_seconds=300)


async def _carried(vid: int, *, route: str, vendor_ref: str, cost: float) -> None:
    """The route was selected, placed, and confirmed — the shape a paid rung leaves."""
    await queries.select_route(vid, "sp_app", route=route)
    rung = await queries.record_verification_rung(vid, route=route,
                                                  outcome=ladder.ATTEMPTING)
    await queries.set_rung_outcome(rung, outcome=ladder.CARRIED,
                                   vendor_ref=vendor_ref, cost=cost)


def test_a_flash_call_verification_is_listed_with_no_message_at_all():
    """The owner's case 09.10: verification 127, rung 132 carried at 0.8 ₽, and the
    messages page could not show it — flash_call writes no SMS row to expand."""
    async def body():
        await _app_row()
        vid = await _verification()
        await _carried(vid, route="flash_call", vendor_ref="uc-57415246", cost=0.8)
        assert await queries.check_verification(
            vid, "sp_app", code=CODE, max_attempts=3) == "confirmed"

        html = await _page()
        assert _anchor(vid) in html, "the verification is not on the page"
        assert PHONE in html, "the number the verification is about is not shown"
        assert "flash_call" in html, "the selected route is not shown"
        assert "confirmed" in html
    _run(body)


def test_the_rungs_of_a_verification_are_behind_the_click():
    """A row carries the facts of the verification; the rungs — outcome, reason, the
    vendor's reference, the cost — appear when that row is opened, and only then."""
    async def body():
        await _app_row()
        vid = await _verification()
        await _carried(vid, route="flash_call", vendor_ref="uc-57415246", cost=0.8)

        collapsed = await _page()
        assert _anchor(vid) in collapsed, "positive control: the row is rendered"
        assert "uc-57415246" not in collapsed, "the vendor reference shows without a click"
        assert ladder.CARRIED not in collapsed, "a rung outcome shows without a click"
        assert "0.8" not in collapsed, "a rung cost shows without a click"

        opened = await _page(open=str(vid))
        assert ladder.CARRIED in opened, "the vendor's outcome is not shown when opened"
        assert "uc-57415246" in opened, "the vendor's own reference is not shown when opened"
        assert "0.8" in opened, "what the rung cost is not shown when opened"
    _run(body)


def test_opening_one_verification_shows_only_its_rungs():
    async def body():
        await _app_row()
        mine = await _verification()
        await _carried(mine, route="flash_call", vendor_ref="uc-mine", cost=0.8)
        theirs = await _verification(OTHER, code="111112")
        await _carried(theirs, route="tg_user", vendor_ref="tg-theirs", cost=0.07)

        html = await _page(open=str(mine))
        assert _anchor(mine) in html and _anchor(theirs) in html
        assert "uc-mine" in html
        assert "tg-theirs" not in html, "another verification's rung is in this expansion"
    _run(body)


def test_verifications_of_every_route_are_listed_alike():
    """Visibility must not depend on the route writing messages: the messenger rung and
    the SMS rung stand next to the call rung on the same page, whatever their rungs
    say once opened."""
    async def body():
        await _app_row()
        flash = await _verification(PHONE)
        await _carried(flash, route="flash_call", vendor_ref="uc-1", cost=0.8)
        tg = await _verification(OTHER, code="111112")
        await _carried(tg, route="tg_user", vendor_ref="tg-2", cost=0.07)
        sms = await _verification(PHONE, code="333313")
        await _carried(sms, route="sms_out", vendor_ref="uc-3", cost=0.0)

        html = await _page()
        for vid in (flash, tg, sms):
            assert _anchor(vid) in html, f"verification {vid} is not on the page"
        for route in ("flash_call", "tg_user", "sms_out"):
            assert route in html, f"a verification of route {route} lost its selected route"
    _run(body)


def test_a_verification_with_no_rung_yet_says_so_when_opened():
    """A verification exists from the moment it is created, before anything is placed —
    opening it must say no rung was attempted, not an empty expansion."""
    async def body():
        await _app_row()
        vid = await _verification()
        html = await _page(open=str(vid))
        assert _anchor(vid) in html
        assert "pending" in html
        assert "Ни один рунг не начат" in html
    _run(body)


def test_the_code_is_on_no_screen():
    """Same guarantee as the messages view: this page also renders a number next to its
    live secret, and the secret must not be the third thing on it."""
    async def body():
        await _app_row()
        vid = await _verification()
        for html in (await _page(), await _page(open=str(vid))):
            assert _anchor(vid) in html, "positive control: the verification must be rendered"
            assert CODE not in html, "the code reached the screen"
    _run(body)


def test_the_rows_handed_to_the_page_have_no_code_in_them():
    """Not the page but the row behind it — the query, not the markup, carries the
    guarantee for this list exactly as `verifications_for_phone` does for its own."""
    async def body():
        await _app_row()
        await _verification()
        rows = await queries.list_verifications_page("30d", None, 50, 0)
        assert rows, "positive control: there is a verification to read"
        for row in rows:
            assert "code" not in row.keys(), f"the code is in the row: {row.keys()}"
    _run(body)


def test_the_phone_filter_and_the_period_bound_the_list():
    async def body():
        await _app_row()
        mine = await _verification(PHONE)
        theirs = await _verification(OTHER, code="111114")

        db = await get_db()
        await db.execute(
            "UPDATE verifications SET created_at = datetime('now', '-40 days') "
            "WHERE id = ?", (theirs,))
        await db.commit()

        html = await _page()
        assert _anchor(mine) in html
        assert _anchor(theirs) not in html, "a verification older than the window is listed"

        html = await _page(phone=PHONE[-4:])
        assert _anchor(mine) in html
        assert _anchor(theirs) not in html, "the phone filter let another number through"

        html = await _page(period="all")
        assert _anchor(mine) in html and _anchor(theirs) in html
    _run(body)


def test_the_records_counter_declines_in_russian():
    """SG-46: the counter used to read «1 записей» — the ru catalog had no plural forms
    for it and the templates never asked for them. Both had to change together: a
    pluralized block is an ngettext call, and an ngettext call against a catalog with
    one msgstr renders nothing at all."""
    async def body():
        await _app_row()
        one = await _verification(PHONE)
        two = await _verification(OTHER, code="111115")
        three = await _verification(OTHER, code="111116")
        more = []
        for n in range(3):
            more.append(await _verification("+7999000110" + str(n), code=f"22222{n}"))

        assert "1 запись" in await _page(phone=PHONE[-4:])
        assert _anchor(one) in await _page(phone=PHONE[-4:])
        assert "2 записи" in await _page(phone=OTHER[-4:])
        assert "6 записей" in await _page()
        assert len(more) == 3
    _run(body)
