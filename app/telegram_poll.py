"""Telegram long-poll loop: turns an operator's reply (to a notification post in the
configured channel) into an outbound SMS to the number that notification was about.

Long polling (getUpdates) is an outbound connection, so it works behind CGNAT where a
webhook could not. The bot must be an admin of the channel; channel posts are
admin-only, so updates from the configured chat are inherently operator-only.
"""

import asyncio
import logging

import httpx

from app.db import queries

logger = logging.getLogger(__name__)

_TELEGRAM_DIRECT = "https://api.telegram.org"


def _bases() -> list:
    """Routes to try, in order — the same order `alerting` sends by, and for the same
    reason: the relay is the route that works during the outage this exists for, so it
    is the one ordinary traffic must exercise. The direct route stays as the fallback,
    which also covers the relay itself being down. One setting (`alert_relay_base`)
    serves every caller, so the routes cannot drift the way three copies of a delivery
    path once did."""
    from app.settings_store import store
    bases = []
    relay = (store.alert_relay_base or "").strip().rstrip("/")
    if relay:
        bases.append(relay)
    bases.append(_TELEGRAM_DIRECT)
    return bases


async def _api_get(token: str, method: str, params: dict, timeout: int):
    """One Bot API GET by the first route that answers, raising only if none did.

    A bad status from one route is not a final answer while another route is untried —
    a 502 from the relay's nginx is the relay speaking, not the vendor, and treating it
    as an answer would make a dead relay indistinguishable from a quiet channel."""
    errors = []
    for base in _bases():
        url = f"{base}/bot{token}/{method}"
        try:
            async with httpx.AsyncClient(timeout=timeout + 10) as client:
                resp = await client.get(url, params=params)
            resp.raise_for_status()
            return resp
        except Exception as e:
            errors.append(f"{base}: {type(e).__name__}: {e}")
    raise RuntimeError("; ".join(errors))


async def _get_updates(token: str, offset: int, timeout: int):
    """One getUpdates call. Returns the list of update dicts (possibly empty).

    The long-poll `timeout` travels to whichever route answers untouched: the relay's
    read timeout is sized against it, and shrinking it to fit a route would turn long
    polling into an error every cycle."""
    params = {"offset": offset, "timeout": timeout,
              "allowed_updates": '["channel_post","message"]'}
    resp = await _api_get(token, "getUpdates", params, timeout)
    return resp.json().get("result", [])


async def _delete_webhook(token: str) -> None:
    await _api_get(token, "deleteWebhook", {}, 0)


async def _drain_backlog(token: str) -> int:
    """Skip updates that arrived before startup: return last_update_id + 1 (0 if none)."""
    updates = await _get_updates(token, 0, 0)
    if not updates:
        return 0
    return updates[-1]["update_id"] + 1


async def _handle_update(update: dict, chat_id, modem) -> None:
    post = update.get("channel_post") or update.get("message")
    if not post:
        return
    if str(post.get("chat", {}).get("id")) != str(chat_id):
        return
    reply = post.get("reply_to_message")
    if not reply:
        return
    phone = await queries.find_notify_ref(reply.get("message_id"))
    if phone is None:
        logger.info("Telegram reply to unknown/expired notification, ignored")
        return
    text = post.get("text")
    if not text:
        return
    # Blocking has to mean the same thing on every path that creates a message. This
    # one had no check, which was survivable while blocking meant a trip to its own
    # tab; it is now one click inside any conversation, so "blocked, and it replied
    # anyway" is a click away.
    if await queries.is_phone_blocked(phone):
        logger.info("Telegram reply to blacklisted %s, ignored", phone)
        return
    message_id = await queries.create_message("telegram", phone, text)
    await modem.enqueue(message_id, phone, text, "telegram")
    logger.info("Telegram reply -> SMS id=%d to=%s", message_id, phone)


async def telegram_poll_loop(token: str, chat_id, modem, *, timeout: int = 30) -> None:
    """Poll Telegram for replies and turn them into SMS. Never returns."""
    logger.info("Telegram poll loop started")
    try:
        await _delete_webhook(token)
    except Exception:
        logger.warning("deleteWebhook failed (continuing)", exc_info=True)
    offset = 0
    try:
        offset = await _drain_backlog(token)
    except Exception:
        logger.warning("Backlog drain failed (continuing)", exc_info=True)
    while True:
        try:
            updates = await _get_updates(token, offset, timeout)
            for update in updates:
                offset = update["update_id"] + 1
                await _handle_update(update, chat_id, modem)
        except Exception:
            logger.exception("Telegram poll error; backing off")
            await asyncio.sleep(5)
