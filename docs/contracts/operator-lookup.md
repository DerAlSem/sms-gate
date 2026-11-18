# Contract: who carries a number — `GET /numbers/{phone}/operator`

For: the Claude session working in the GM+ codebase (task GM-743). Task SG-53 on the
gateway; read from `app/api/router.py` and `app/api/schemas.py`. When this file and the
gateway disagree, the gateway is right.

## Why it exists

A cashier sending a payment link chooses the channel. SMS (2.5 ₽) is a separate choice,
and must come with an honest warning that **the gateway does not send text to МегаФон**:
`POST /sms/send` for a МегаФон number goes to `flash_call`, which cannot carry arbitrary
text (SG-6.1, SG-52). GM+ needs the operator **before** sending. The gateway answers from
its own cache (voxlink, MNP-aware); GM+ keeps no cache and makes no voxlink call of its own.

## Request

`GET /numbers/{phone}/operator` — same base URL and bearer token as `POST /sms/send`.
`phone` is E.164 (`+79851600019`) or national (`89851600019`); the gateway normalises it.
Send the `+` as `%2B` if your HTTP client encodes it.

## Answer 200

```json
{"phone": "+79851600019", "known": true, "operator": "МегаФон",
 "region": "Москва", "checked_at": "2026-11-12T08:30:00", "sms_text": false}
```

- `known` — the gateway has an operator for this number.
- `operator` — string as stored (`МегаФон` / `МЕГАФОН` both occur: never compare by `==`;
  use `sms_text`). `null` when unknown.
- `sms_text` — **the field to branch on.** `false`: the gateway's routing rule does not
  carry plain text to this subscriber by SMS (today: МегаФон) — show the warning.
  `true`: SMS text is carried. `null`: cannot say (operator unknown). Computed from the
  gateway's live rule, so it follows a rule change with no change on your side.
- `checked_at` — UTC, naive ISO; when the cache row was written (`null` with no row).
- `region` — informational; may be `null`.

## Not knowing

`known: false`, `operator: null`, `sms_text: null`, still HTTP 200. Causes: number never
looked up, lookup under way, voxlink unavailable, number outside `+7`. **The door never
waits for voxlink**, so a first ask about a new number answers `known: false` and starts
the lookup; ask again after a few seconds. Recommended: ask when the send dialog opens,
and again on selecting SMS if the first answer was unknown. Treat `null` as "no warning
possible", not as "safe": the send itself still goes by the gateway's rule.

## Errors

- `401 {"detail": "Invalid or missing token"}` — a token that is wrong or inactive.
- `403 {"detail": "Not authenticated"}` — no `Authorization` header at all (the framework's
  answer, the same on every gateway door).
- `422 {"detail": {"error": "invalid_phone", "phone": "<as given>"}}` — not a phone number.
- A valid foreign number is **not** an error: 200, `known: false`.

## Ignore unknown response fields. The gateway adds them without notice.
