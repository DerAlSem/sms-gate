# Contract: GM+ login codes through the sms-gate verification door

**Revision 2 — 2026-11-05** (task SG-52; revision 1 was SG-32). What changed against
revision 1, so GM+ can cite it: Telegram is no longer a gateway route for GM+ (§0, §2.2,
§4); the selection rule is "the first of `sms_out` / `flash_call` the gateway offers"
(§2.2, §3); the gateway is the LAST rung of the GM+ ladder, reached only after GM+'s own
Telegram and Max rungs (§0); a call is for a login code only (§0, §5).

For: the Claude session working in the GM+ codebase (`gmp_app`). Written from the gateway's
code at `sms-gate` commit `a8324ed` (branch `feature/tg-user-verification`, task SG-32) and
amended for revision 2 from the code of branch `task/gmp-login-contract` (SG-52);
every value below is read from `app/api/router.py`, `app/api/schemas.py`,
`app/db/queries.py` and `app/verification/app_routes.py`, not from memory. When this file and the gateway disagree, the gateway
is right — ask its owner, do not guess.

## 0. Task in one paragraph

GM+ today sends its login code as plain text with `POST /sms/send`. Replace that, for
login codes only, with the verification door: the gateway mints the code, delivers it by
**SMS (`sms_out`) or a flash call (`flash_call`) and nothing else**, and checks what the
person types. Every other SMS GM+ sends stays on `POST /sms/send` unchanged.

Owner's decision of 05.11.2026, three consequences:

- **Telegram is not a gateway route for GM+.** `tg_user` and `tg_gateway` are never
  offered to `gmp_app` once the gateway is configured for it (§7); Telegram and Max are
  GM+'s own rungs, with service accounts GM+ runs itself.
- **The gateway is the last rung.** GM+ generates the code for its own rungs itself and
  calls `POST /verifications` only when its ladder has reached the gateway. The gateway
  mints and carries a code only for a verification GM+ opened here.
- **A call is for a login code only.** A payment link never goes through `/verifications`
  at all, by SMS or by call.

## 1. Transport

- Base URL and bearer token: **the same ones GM+ already uses for `POST /sms/send`**. No
  new credential.
- Header: `Authorization: Bearer <token>`. Missing/invalid → `401 {"detail": "Invalid or missing token"}`.
- JSON in, JSON out. `phone` in E.164 (`+79991234567`); the gateway normalises with region
  `RU` and answers `422` (pydantic shape) on an invalid number.
- **Ignore unknown response fields.** The gateway adds fields without notice.
- All business refusals are `422` with `detail` an object carrying `error` (string key).
  A foreign or unknown `id` is `404 {"detail": "Verification not found"}`.

## 2. Endpoints

### 2.1 Create — `POST /verifications`

Request (`extra="forbid"`: any other field → 422; supplying `code` → 422):
```json
{"phone": "+79991234567"}
```
200:
```json
{"id": 9, "status": "pending",
 "routes": [{"route": "sms_out", "instruction": "Wait for an SMS…", "number": null},
            {"route": "flash_call", "instruction": "Wait for a call…", "number": null}]}
```
- `routes`: rungs that can carry this number now, in the gateway's configured order. For
  `gmp_app` they are drawn from `sms_out` and `flash_call`. **For a МегаФон number the list
  is `flash_call` alone**: the gateway has proved that MegaFon refuses its SMS, so no
  `sms_out` is offered. That is the normal answer for those subscribers, not a fault. Until the gateway is switched
  over (§7) the list may still contain `tg_user` / `tg_gateway`; GM+ ignores them (§2.2).
- `instruction` is English and is **not** for display to GM+ users (see §4).

422 `detail.error` on create:
| `error` | meaning | GM+ action |
|---|---|---|
| `number_blacklisted` | the gateway will not send to this number | tell the user the code cannot be sent to this number |
| `no_route_available` | nothing can carry this number right now | tell the user to try later |
| `no_template` | GM+ has no template configured at the gateway | operator problem: log loudly, show a generic error |

503 `detail.error = "no_code_available"`: too many open verifications for this number → try later.

### 2.2 Select a route — `POST /verifications/{id}/route`

Request: `{"route": "<one of routes[].route>"}`.

**Selection rule (mandatory): send the first entry of `routes` whose `route` is `sms_out`
or `flash_call`. Never send a Telegram route (`tg_user`, `tg_gateway`), even if offered. If
`routes` holds neither of the two, treat it like `no_route_available` (§2.1).** GM+ chooses
from what the gateway offered; the gateway's order is the preference order. A selected
Telegram route is refused for `gmp_app` once §7 is done (`route_not_offered`).

200:
```json
{"id": 9, "route": "sms_out", "status": "pending", "reason": null, "code": null}
```
- `route` in the response is the rung that **actually carried** the code. It can differ
  from the one selected when the selected rung could not deliver and the gateway walked
  down its own rule inside this one request (never to a Telegram rung for `gmp_app`).
  Drive the UI from the response's `route`, never from what was selected.
- `status` is `pending` (code on its way — the normal case) or `failed` (nothing could
  carry it; `reason` says why). It is never `confirmed` here.
- `code` is always `null` for the routes GM+ will get. The gateway never hands the code to
  the application on these routes.
- The request can take up to ~10 s (the gateway's ladder bound). Client timeout: **15 s**.

422 `detail.error` on select:
| `error` | GM+ action |
|---|---|
| `route_not_offered` | the offer decayed — create a new verification and select again |
| `already_selected` | a route is already chosen — do not select again; go to §2.3 |
| `refused` | nothing was sent (a limit or the routing rule) — tell the user to try later |
| `verification_failed`, `verification_expired`, `verification_confirmed` | this verification is over — create a new one |
| `expired`, `not_found` | same as above |

### 2.3 Check the code — `POST /verifications/{id}/check`

Request: `{"code": "4821"}` (string, as typed; four digits).

200: `{"id": 9, "status": "<status>", "outcome": "<outcome>"}`

| `outcome` | GM+ action |
|---|---|
| `confirmed` | log the user in |
| `wrong_code` | show "wrong code", allow retry |
| `no_attempts_left` | verification is over (5 wrong attempts) — offer a new code |
| `expired` | over (5 minutes passed) — offer a new code |
| `already_confirmed` | treat as confirmed only if this same session confirmed it; otherwise offer a new code |

404 → unknown id.

### 2.4 Status — `GET /verifications/{id}`

200 fields used by GM+: `status` (`pending|confirmed|failed|expired`), `route`, `reason`,
`expires_at` (ISO UTC). Optional: poll every 2–3 s while the code screen is open, to show
"not delivered" early when `status` becomes `failed`. Not required for correctness —
`/check` alone is enough.

## 3. The flow GM+ implements

```
login_code_requested(phone):
    v = POST /verifications {phone}              # §2.1, handle 422/503
    pick = first(r.route for r in v.routes if r.route in ("sms_out", "flash_call"))
    if pick is None: treat as no_route_available      # §2.2
    s = POST /verifications/{v.id}/route {route: pick}   # §2.2, timeout 15 s
    if s.status == "failed": show "code could not be delivered", offer retry (new verification)
    else: store v.id in the user's login session; show hint for s.route (§4)

code_entered(code):
    r = POST /verifications/{id}/check {code}    # §2.3

resend_pressed():
    create a NEW verification (a finished or pending one is never re-sent)
```

Store only the verification `id` against the login session. Never store or log the code —
GM+ never sees it.

## 4. What the user is shown (by the response's `route`)

| `route` | text (ru) |
|---|---|
| `sms_out` | «Код отправлен по SMS» |
| `flash_call` | «Вам позвонят. Не отвечайте: код — последние 4 цифры номера» |
| `tg_user`, `tg_gateway` | **not used by GM+** — never offered to it once §7 is done; if one ever arrives in a response, show «Код отправлен» and report it as a gateway misconfiguration |
| anything else | «Код отправлен» |

## 5. Invariants — do not break

1. For a verification opened here, GM+ never generates, sends or stores the code itself —
   the gateway does. (GM+'s own Telegram and Max rungs generate their own codes and never
   open a verification here.)
2. `POST /sms/send` stays for every non-code message.
3. Fallback to the old `/sms/send` code path **only** on transport failure or HTTP 5xx from
   `POST /verifications` — never on a 422. A 422 is an answer, and the old path would not
   reach МегаФон subscribers anyway.
4. Only `sms_out` and `flash_call` are ever sent as a selection; no Telegram route is.
5. `POST /verifications` is called only after GM+'s own rungs have been exhausted, and only
   for a login code — never for a payment link.
6. Unknown response fields and unknown `route` values do not raise.

## 6. Acceptance (GM+ side)

Unit tests with the gateway mocked (httpx/respx or equivalent), one per line:

1. `sms_out` and `flash_call` offered → `sms_out` (first in the gateway's order) selected.
2. `tg_user` / `tg_gateway` offered first → skipped, the first `sms_out`/`flash_call` selected.
3. Only Telegram routes offered → handled as `no_route_available`, nothing selected.
4. select → `status: failed` → "not delivered" + retry creates a new verification.
5. each 422 key in §2.1 and §2.2 → the action in its table.
6. `/check` → each `outcome` → the action in its table.
7. 5xx / timeout on create → old `/sms/send` path used; 422 on create → it is **not**.
8. resend → a new `POST /verifications`, never a second select on the old id.
9. no code value appears in logs or storage.

Live check (owner only, never on customers' numbers): one login on `+79851600019` that
reaches the gateway, expected an SMS (and, separately, a flash call), then a successful
`/check`. A flash call is not charged to a customer; it is the gateway's own spend.

## 7. Preconditions on the gateway side (owner, not GM+)

- `verification_templates` has an entry for `gmp_app` that applies to `sms_out`
  (otherwise `no_template` when nothing else can carry a code).
- Setting `verification_denied_routes` is `{"gmp_app": ["tg_user", "tg_gateway"]}` (admin
  → Settings → Verification). **This is the switch for §0.** Blank — the shipped state —
  keeps the revision-1 behaviour: `tg_user` is offered if its session is signed in on the
  host. GM+ built to this revision works either way (§2.2).
- Moving the Telegram session of the service account from the gateway to GM+ is **one
  action together with setting the denial above**: one session in two places makes Telegram
  drop both (`AUTH_KEY_DUPLICATED`). Do both, or neither.
- For МегаФон subscribers `flash_call` is the only rung left once Telegram is closed (§0), so
  when it cannot carry — empty uCaller balance, the paid-attempts ceiling
  (`verification_paid_per_hour` / `verification_paid_per_day`) reached, `may_spend` off —
  `POST /verifications` answers `422 no_route_available` for them. Set
  `flash_call_balance_floor` so the alert comes before the money runs out.
- `flash_call` carries only with a funded uCaller account (`ucaller_key`,
  `ucaller_service_id`) and `may_spend` enabled for `gmp_app`; without either, only
  `sms_out` is offered, and the flow above still works.
- sms-gate commit `733d24d` or later is deployed.
