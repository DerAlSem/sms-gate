#!/usr/bin/env python3
"""Task 3.1 — capture what kurigram actually raises, before any mapping is written.

`messenger-delivery` forbids the alternative in as many words: "A verdict recognised by
a string match invented by us SHALL NOT be written." This gateway has paid for that rule
once already, in the modem's `+CMS`/`+CME` table, where 96 was filed as permanent when it
is not.

Run it, read the JSON it writes, and only then write the mapping of task 3.3 — citing the
capture by its `probe` name.

    export TG_API_ID=...            # from my.telegram.org, the owner's to obtain
    export TG_API_HASH=...
    export TG_SESSION=/secure/path/gmplus.session   # must already exist and be signed in
    export TG_PROBE=+79851600019    # ours; the only number we may send to
    export TG_NO_ACCOUNT=+7...      # a number known to have NO Telegram account
    python capture_telegram.py

**The client is kurigram, not Telethon.** Telethon was archived on 2026-02-21 with no
successor from its author, and so were pyrogram and pyrofork; of the four Python MTProto
clients exactly one is still being pushed to. kurigram installs under the import name
`pyrogram`, which is why every import below reads `pyrogram` — it is the live fork, not
the archived original.

**What this does to numbers.** Every probe below discloses its number to Telegram before
any verdict — that is the nature of resolution and the reason the gateway records a
disclosure for a miss. So only two numbers are ever passed here: our own probe number and
one the owner has named. Never a customer's.

**Two of the four outcomes are deliberately NOT produced here, and that is not laziness.**

- *flood-wait* — producing it means sending until Telegram stops us, on the one account we
  have, which is exactly the act that costs an account permanently on its second
  occurrence. The name is taken from the vendor instead: `pyrogram.errors.FloodWait`,
  carrying both `.seconds` and `.value`. That is a named vendor error, which the
  specification accepts in place of a sample.
- *connection lost after the request left* — produced by `connection_lost`, which cuts the
  transport mid-call rather than asking Telegram for anything. It costs the vendor's
  opinion of us nothing.

**Four facts were read off the library's own source and are recorded under
`library_contract` in the output, marked as read rather than probed.** Each one changes
the wrapper of task 3.2, and none of them is visible from a probe:

1. `Session.invoke` swallows a `FloodWait` whose wait is at or below `sleep_threshold`
   (default **10 s**) — it sleeps and retries, and our code never sees the error. Our
   configured deadline for `tg_user` is **8 s**, so the default would spend the whole
   rung inside the library and report nothing. This harness passes `sleep_threshold=0`
   so that every flood-wait surfaces as an exception, and the wrapper must do the same.
2. The same loop retries `OSError` up to `MAX_RETRIES` (**10**) with `RETRY_DELAY` (**1 s**)
   and then raises a **bare builtin `TimeoutError`** — not an `RPCError`. A severed
   transport therefore takes tens of seconds to give up and arrives as a type carrying no
   vendor identity at all. That is the shape `indeterminate` has to recognise.
3. `Client.resolve_peer` answers a phone **from the session file first**
   (`get_peer_by_phone_number`) and only asks Telegram on a miss, because `fetch_peers`
   writes `peer.phone` into that file after every call that returned users. Two
   consequences: a repeat probe here is not a repeat question to Telegram, and the session
   file is not only a credential — it accumulates the phone numbers of everyone we have
   resolved. Task 3.5 has to treat it as personal data, not just as a secret.
4. `RPCError.raise_it` appends a line to **`unknown_errors.txt` in the current working
   directory** whenever it meets an error id its tables do not carry. On the host that is
   a file written into whatever directory the service happened to start in.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent


def _redact(phone: str) -> str:
    """Captures are committed. The shape of the number matters; the number does not."""
    return phone[:4] + "…" + phone[-2:] if len(phone) > 6 else "…"


def _env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"{name} is not set — see the module docstring")
    return value


def _record(results: list, probe: str, question: str, **fields) -> None:
    results.append({"probe": probe, "question": question, **fields})
    print(f"  {probe}: {fields.get('outcome_evidence', fields)}")


def _describe(exc: BaseException) -> dict:
    """What a mapping is allowed to key on, in the order of how much it is worth.

    `id` is the **server's own string** (`PHONE_NOT_OCCUPIED`), carried as a class
    attribute rather than parsed back out of a message — key on that. `exception` and
    `code` are next. `message` is recorded for a human reading the capture, and a mapping
    SHALL NOT key on it: the library builds it by formatting, and it is not a contract.
    """
    cls = type(exc)
    described = {
        "exception": cls.__name__,
        "module": cls.__module__,
        "mro": [c.__name__ for c in cls.__mro__[:4]],
        "id": getattr(cls, "ID", None),
        "code": getattr(cls, "CODE", None),
        "name": getattr(cls, "NAME", None),
        "message": str(exc)[:300],
    }
    for attr in ("value", "seconds"):
        if hasattr(exc, attr):
            described[attr] = str(getattr(exc, attr))[:120]
    return described


def _library_contract() -> dict:
    """The four facts read off the library's source. Read, not probed — and said so.

    Values are pulled from the library rather than typed in, so a version that changes
    them changes the capture instead of leaving a stale number in a docstring.
    """
    from pyrogram.raw.all import layer
    from pyrogram.session.session import Session

    return {
        "read_from_source_not_probed": True,
        "layer": layer,
        "flood_wait_swallowed_at_or_below_seconds": Session.SLEEP_THRESHOLD,
        "our_tg_user_deadline_seconds": 8,
        "oserror_retries": Session.MAX_RETRIES,
        "oserror_retry_delay_seconds": Session.RETRY_DELAY,
        # Load-bearing: each attempt is bounded by this, so a severed transport gives up
        # after MAX_RETRIES * (WAIT_TIMEOUT + RETRY_DELAY), not after MAX_RETRIES seconds.
        "per_request_wait_timeout_seconds": Session.WAIT_TIMEOUT,
        "oserror_gives_up_as": "builtin TimeoutError, carrying no vendor identity",
        "phone_resolution_is_cached_in_the_session_file": True,
        "unknown_error_id_appends_to": "unknown_errors.txt in the working directory",
    }


async def main() -> None:
    import pyrogram
    from pyrogram import Client, errors, raw

    api_id, api_hash = int(_env("TG_API_ID")), _env("TG_API_HASH")
    session, probe = Path(_env("TG_SESSION")), _env("TG_PROBE")
    no_account = _env("TG_NO_ACCOUNT")
    # Optional, and the only one that is: the state it produces cannot be arranged from
    # here. `privacy-restricted` needs an account that HAS Telegram but has set "who can
    # find me by my phone number" to Nobody, and which is not a mutual contact of ours —
    # Telegram resolves mutual contacts even under that setting. Absent it, the capture
    # still runs and says in the output which outcome it could not produce, rather than
    # leaving a reader to infer that the probe was forgotten.
    hidden = os.environ.get("TG_HIDDEN", "").strip()

    # A missing file is refused rather than opened. `SQLiteStorage.open` creates the
    # database when it is absent, so a mistyped path would not fail — it would mint a
    # fresh unauthorised session beside the typo and report "not signed in".
    if not session.is_file():
        sys.exit(f"TG_SESSION does not exist: {session} — pass the path of a session file "
                 "that is already signed in, not the path one should be created at")

    results: list[dict] = []
    client = Client(
        name=session.stem,          # kurigram composes `workdir / (name + ".session")`
        workdir=session.parent,
        api_id=api_id,
        api_hash=api_hash,
        # Every flood-wait must reach us as an error. At the default of 10 s the library
        # sleeps one off silently, and our whole rung is 8 s — see the docstring.
        sleep_threshold=0,
    )

    # `connect()` IS the authorisation check: it answers True when the session it loaded
    # is signed in. There is no separate call, and `start()` is not used — it would begin
    # an interactive login, and the code arrives on the account's own phone.
    if not await client.connect():
        sys.exit(
            "this session is not signed in. Sign it in interactively once, on the "
            "owner's machine, and keep the session file: the login code arrives on the "
            "account's own phone and no unattended run can read it."
        )

    # Assigned by hand because `start()` is what normally sets it, and the high-level
    # `send_message` below parses its result against it.
    me = client.me = await client.get_me()
    print(f"signed in as id={me.id} @{me.username}")

    # ---------------------------------------------------------------- resolution, twice
    #
    # Two calls turn a phone into a user, and they differ in the dimension the
    # specification cares about most. `ResolvePhone` adds NO contact and names its failure
    # (`PhoneNotOccupied`, server string `PHONE_NOT_OCCUPIED`); `ImportContacts` adds one
    # that must be undone, and reports "no account" as an *absence* from `users` with no
    # error at all. Which we ship depends on what these two probes answer for a number
    # that exists but hides from lookup by phone — a state neither call is documented for.
    #
    # Both go through `invoke` with the raw function rather than through `resolve_peer`,
    # which would answer from the session file's peer cache and ask Telegram nothing.
    numbers = [("probe", probe), ("no_account", no_account)]
    if hidden:
        numbers.append(("hidden", hidden))
    for label, number in numbers:
        try:
            resolved = await client.invoke(raw.functions.contacts.ResolvePhone(phone=number))
            _record(results, f"resolve_phone.{label}", "what does resolve say for this number",
                    phone=_redact(number), raised=None,
                    outcome_evidence=type(resolved).__name__,
                    peer=type(getattr(resolved, "peer", None)).__name__,
                    users=[getattr(u, "id", None) for u in getattr(resolved, "users", [])])
        except Exception as exc:  # noqa: BLE001 — capturing is the point
            _record(results, f"resolve_phone.{label}", "what does resolve say for this number",
                    phone=_redact(number), raised=_describe(exc),
                    outcome_evidence=type(exc).__name__)

        try:
            imported = await client.invoke(raw.functions.contacts.ImportContacts(
                contacts=[raw.types.InputPhoneContact(client_id=0, phone=number,
                                                      first_name="probe", last_name="")]))
        except Exception as exc:  # noqa: BLE001
            _record(results, f"import_contacts.{label}",
                    "does import distinguish absent from hidden",
                    phone=_redact(number), raised=_describe(exc),
                    outcome_evidence=type(exc).__name__)
        else:
            # Undone immediately, whatever the result. The specification requires it: left
            # alone the account accumulates the service's customer list on the vendor's
            # servers, and the recipient may see themselves added as somebody's contact.
            #
            # `DeleteContacts` takes `InputUser`, and a raw invoke resolves nothing on our
            # behalf — handing it the `User` objects it just returned would serialise the
            # wrong constructor. Each one is rebuilt from the pair the server gave us.
            #
            # Its own try, and recorded on the same row rather than as a second one: an
            # undo that failed after an import that succeeded is one fact about one probe,
            # and two rows would read as if the import itself had failed.
            deletable = [raw.types.InputUser(user_id=u.id, access_hash=u.access_hash)
                         for u in imported.users if getattr(u, "access_hash", None) is not None]
            undo: dict = {"undone": len(deletable),
                          "unremovable": len(imported.users) - len(deletable)}
            try:
                if deletable:
                    await client.invoke(raw.functions.contacts.DeleteContacts(id=deletable))
            except Exception as exc:  # noqa: BLE001
                undo["undo_failed"] = _describe(exc)
            _record(results, f"import_contacts.{label}",
                    "does import distinguish absent from hidden",
                    phone=_redact(number), raised=None,
                    outcome_evidence=f"users={len(imported.users)} "
                                     f"imported={len(imported.imported)} "
                                     f"retry={len(imported.retry_contacts)}",
                    users=[u.id for u in imported.users],
                    retry_contacts=list(imported.retry_contacts), **undo)

    # ---------------------------------------------------------------- the positive path
    #
    # Without it the capture is a list of failures, and a mapping built from failures
    # alone cannot tell "this route works and the recipient is absent" from "this route
    # is broken". Only ever to our own probe number.
    try:
        sent = await client.send_message(probe, "gateway capture probe — ignore")
        _record(results, "send.probe", "what a success looks like",
                phone=_redact(probe), raised=None,
                outcome_evidence=f"{type(sent).__name__} id={sent.id}",
                chat_id=getattr(getattr(sent, "chat", None), "id", None))
    except Exception as exc:  # noqa: BLE001
        _record(results, "send.probe", "what a success looks like",
                phone=_redact(probe), raised=_describe(exc),
                outcome_evidence=type(exc).__name__)

    # ------------------------------------------------- the request that left and no answer
    #
    # The expensive outcome. Classified as `unavailable`, a connection lost after the
    # frame was written sends the same code down the next rung and the person receives
    # two, neither working. Produced by cutting our own transport, so Telegram is not
    # asked for anything and no allowance is spent.
    #
    # The wait is long on purpose: the library retries an `OSError` `MAX_RETRIES` times
    # `RETRY_DELAY` apart, each attempt bounded by `WAIT_TIMEOUT`, before giving up. That
    # latency is itself part of what the capture is for — the rung's deadline is 8 s.
    #
    # 🔴 The ceiling is DERIVED from the library, not typed in, because a typed one
    # measured the wrong thing. The first live run (22.09.2026) waited a flat 60 s and
    # recorded `seconds_to_answer = 60.02` with a bare `TimeoutError` — which was OUR
    # deadline firing, not the library's, with three of ten retries done. Since Python
    # 3.11 `asyncio.TimeoutError` IS the builtin `TimeoutError`, so the two are
    # indistinguishable by type and the probe could not tell it had measured itself.
    # A version that changes the constants now changes the ceiling with them.
    from pyrogram.session.session import Session as _Session
    give_up_after = _Session.MAX_RETRIES * (_Session.WAIT_TIMEOUT + _Session.RETRY_DELAY)
    ceiling = give_up_after + 30
    cut_at = asyncio.get_running_loop().time()
    try:
        task = asyncio.create_task(
            client.invoke(raw.functions.contacts.ResolvePhone(phone=probe)))
        await asyncio.sleep(0.02)
        await client.disconnect()
        await asyncio.wait_for(task, timeout=ceiling)
        _record(results, "connection_lost", "what a severed transport raises",
                raised=None, seconds_to_answer=round(asyncio.get_running_loop().time() - cut_at, 2),
                our_ceiling_seconds=ceiling, library_gives_up_after_seconds=give_up_after,
                outcome_evidence="returned anyway — the cut was too late")
    except Exception as exc:  # noqa: BLE001
        answered_in = round(asyncio.get_running_loop().time() - cut_at, 2)
        # Said out loud rather than left for a reader to notice: if the answer arrived at
        # the ceiling, this row is about this harness and not about Telegram.
        whose = ("OUR ceiling, not the library — this row measures the harness"
                 if answered_in >= ceiling - 1 else "the library gave up on its own")
        _record(results, "connection_lost", "what a severed transport raises",
                raised=_describe(exc), seconds_to_answer=answered_in,
                our_ceiling_seconds=ceiling, library_gives_up_after_seconds=give_up_after,
                whose_deadline=whose, outcome_evidence=type(exc).__name__)

    # -------------------------------------- privacy-restricted, when it can be arranged
    if not hidden:
        _record(results, "resolve_phone.hidden",
                "what does resolve say for a number hidden from lookup by phone",
                raised=None,
                outcome_evidence="NOT PRODUCED — TG_HIDDEN was not set. This is one of "
                                 "the four outcomes the task names, and it is the "
                                 "difference between a miss and a wrong verdict; the "
                                 "capture is incomplete without it")

    # -------------------------------------------------------------- flood-wait, by name
    _record(results, "flood_wait", "deliberately NOT produced",
            raised={"exception": errors.FloodWait.__name__,
                    "module": errors.FloodWait.__module__,
                    "mro": [c.__name__ for c in errors.FloodWait.__mro__[:4]],
                    "id": errors.FloodWait.ID,
                    "code": errors.FloodWait.CODE,
                    "carries": ["seconds", "value"]},
            outcome_evidence="taken from the vendor reference, not from a sample: "
                             "producing it means spending the one account we have")

    # ------------------------------------------------- the error with no vendor identity
    #
    # Also by name. `raise_it` falls back to `UnknownError` for any id its tables do not
    # carry, and an error we cannot name is exactly what `indeterminate` is for. Recorded
    # here so task 3.3 has something to cite instead of inventing a catch-all.
    from pyrogram.errors.rpc_error import UnknownError
    _record(results, "unknown_error", "what an unlisted error id arrives as",
            raised={"exception": UnknownError.__name__,
                    "module": UnknownError.__module__,
                    "mro": [c.__name__ for c in UnknownError.__mro__[:4]],
                    "code": UnknownError.CODE},
            outcome_evidence="taken from the vendor source: the fallback for an id the "
                             "library's tables do not carry, and it also appends to "
                             "unknown_errors.txt in the working directory")

    try:
        await client.disconnect()
    except Exception:  # noqa: BLE001
        pass

    out = HERE / f"kurigram-{pyrogram.__version__}.json"
    out.write_text(json.dumps({
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "client": {"distribution": "kurigram", "import_name": "pyrogram",
                   "version": pyrogram.__version__},
        "library_contract": _library_contract(),
        "account": {"id": me.id, "username": me.username},
        "complete": bool(hidden),
        "missing_outcome": None if hidden else "privacy-restricted (TG_HIDDEN unset)",
        "probes": results,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nwritten: {out}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        sys.exit(1)
