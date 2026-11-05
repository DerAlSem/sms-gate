"""Rungs an application is not to be carried by, whatever the ladder would offer it.

The owner's decision of 05.11.2026 (task SG-52): the GM+ application takes a login code
over `sms_out` and `flash_call` only. Telegram is a rung of GM+'s own now, tried before this
gateway is asked at all, so this gateway offering `tg_user` or `tg_gateway` to `gmp_app`
would only repeat a message the person already did not get there.

Configured as a setting rather than written into the code, for the reason the route order
is: which application may be carried by which rung is the owner's, and it has to change
the moment the owner says so, without a deployment. Blank — the shipped state — denies
nothing, so shipping this code changes no behaviour; the day the owner fills it in is the
day the rungs go.

One reader on the offering side (`app.api.router._registry`, which also serves the
re-proof at selection and the status door) and one on the walking side
(`app.verification.placement.place`). Both are needed: a rung the offer withholds can
still be reached by a walk that carries on down the operator's rule after the rung the
application selected, and a rule that names `tg_gateway` after `sms_out` would otherwise
spend Telegram's money for an application that was told it would not.
"""

from __future__ import annotations

import json

from app.verification.routes import ALL_ROUTES

KEY = "verification_denied_routes"


def validate(raw: str) -> None:
    """Refuse what cannot be read as `{"app_id": ["route", ...]}`; blank is allowed."""
    if raw.strip() == "":
        return
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("must be a JSON object of app_id → list of denied routes")
    for app_id, routes in data.items():
        if not str(app_id).strip():
            raise ValueError("an application id is blank")
        if not isinstance(routes, list):
            raise ValueError(f"{app_id}: the denied routes must be a list")
        seen: set[str] = set()
        for name in routes:
            if name not in ALL_ROUTES:
                raise ValueError(
                    f"{app_id}: unknown route {name!r} — known routes are "
                    f"{', '.join(sorted(ALL_ROUTES))}"
                )
            if name in seen:
                raise ValueError(f"{app_id}: route {name!r} is listed twice")
            seen.add(name)


def parse(raw: str) -> dict[str, frozenset[str]]:
    """The stored denials. Unreadable or absent means nothing is denied.

    Never raises: it is read on the offering path. A value that does not parse was refused
    at save time, so reaching here with one means a row older than this setting.
    """
    if not raw or not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(app_id): frozenset(str(r) for r in routes if str(r) in ALL_ROUTES)
        for app_id, routes in data.items()
        if isinstance(routes, list)
    }


def denied_for(raw: str, app_id: str | None) -> frozenset[str]:
    """The rungs `app_id` may not be carried by."""
    if not app_id:
        return frozenset()
    return parse(raw).get(app_id, frozenset())
