---
id: doc-8
title: verification-tg-user
type: specification
created_date: 2026-09-26 15:37
updated_date: '2026-11-05T12:37:00Z'
---
# verification-tg-user Specification

## Purpose
The `tg_user` rung of the verification ladder: a verification code sent as a Telegram
message from the application's own support account (for GM+, `@gmplus_support`), ahead of
the rungs the routing rule gives the number's operator. Code: `app/verification/tg_user_carrier.py`
(ladder semantics), `app/routing/tg_user.py` (the wire), `app/verification/placement.py`
(wiring and the ladder it continues into). Introduced by SG-32; verified live 26.09.2026
(verification 7, `rung_ledger` row `message_id=-7`, `outcome=accepted`).

Scope: this document covers only the `tg_user` rung. The rest of the verification door
(`POST /verifications`, route selection, `/check`) is not yet described here; the
consumer-facing contract is `docs/contracts/gmp-verification.md`.

## Requirements
### Requirement: The account is the application's, read from the brand map

The gateway SHALL choose the Telegram account a verification is sent from only through
`messenger_brands` (application → brand → one account per messenger), read per call. An
application with no `tg_user` account there SHALL NOT be offered the rung and SHALL raise
nothing about it.

#### Scenario: An application without an account
- **WHEN** an application absent from `messenger_brands` creates a verification
- **THEN** `tg_user` is not among the offered `routes`
- **AND** the journal says nothing about the rung

### Requirement: An unwired rung is absent and spends no allowance

The rung SHALL be put on the ladder only when `TG_API_ID`, `TG_API_HASH` and
`TG_SESSION_DIR` are all set and the session file `<TG_SESSION_DIR>/<account>.session`
exists. Otherwise the rung SHALL be absent (not present and refusing), no allowance of the
account SHALL be claimed, and the journal SHALL say
`tg_user route is configured but not wired: <what is missing>` — once per verification
assembly, not at startup.

#### Scenario: The session file is missing
- **WHEN** an application with a `tg_user` account creates a verification and the session file does not exist
- **THEN** the rung is not placed and the account's hourly and daily counts are unchanged
- **AND** the journal names the missing file

### Requirement: The code travels inside the application's words, with an introduction the first time

The message SHALL be the application's verification template with the code, read from
the store at the moment of sending. The first message from an account to a number SHALL be
prefixed by the brand's recorded introduction; "already written" is decided by an
`accepted` row in `rung_ledger` for the pair (route, account). A brand that owes an
introduction and records none SHALL make the rung `INCAPABLE` before Telegram is asked
anything. An application with no verification template SHALL likewise be `INCAPABLE`.

#### Scenario: First code to a number
- **WHEN** `@gmplus_support` has never written to +7… and brand `gmplus` records the introduction `Это Сервисный Аккаунт GM+.`
- **THEN** the person receives `Это Сервисный Аккаунт GM+.`, a blank line, then the template with the code (`s-g: 7329`)

#### Scenario: The verification ended before the send
- **WHEN** the verification's code is gone by the time the rung composes its message
- **THEN** nothing is sent, the claimed allowance is released, and the rung answers `FAILED`

### Requirement: Telegram's four answers map onto the ladder

| wire outcome | ladder | effect |
|---|---|---|
| `accepted` | `CARRIED` | the verification is carried by `tg_user` |
| `miss` (no Telegram on the number, or hidden from lookup by phone) | `DECLINED` | the ladder moves to the next rung |
| `unavailable` (session, ban, flood, our failure) | `REFUSED` | loud alert naming the account and whose refusal it was (SG-48); the ladder moves on |
| `indeterminate` (no answer in time) | `UNANSWERED` | the ladder moves on; a duplicate code is accepted |

A `tg_user` refusal SHALL NOT withhold the modem (`sms_out`); only a paid vendor's refusal
does. A deadline that expires SHALL NOT cancel the offer: the ladder stops waiting and the
offer finishes on its own bound, so the session file is never left locked.

#### Scenario: The number has no Telegram
- **WHEN** the selected `tg_user` answers `miss`
- **THEN** the ladder carries the code by the next rung the routing rule gives the operator, and the response's `route` names that rung

#### Scenario: Our own limit refuses
- **WHEN** the account's hourly allowance is spent
- **THEN** the rung answers `REFUSED`, the alert says the limit is ours (fixed in `messenger_limits`), not Telegram's

### Requirement: The refusal alert says whose refusal it was, and names the account

An `unavailable` alert SHALL name the account by its `@username` when a connect of the
running process has seen one (`get_me`, cached on the route), else by the account string
the brand map holds; reading the name SHALL NOT touch the network — the alert fires
precisely when the network may be the thing that died. The text SHALL say which of the
three causes refused, and SHALL NOT blame Telegram for a refusal Telegram did not make
(SG-48: three hours of our own DNS degradation on 04.11.2026 went out as «Telegram
refused the account … until the account is restored», which reads as a ban):

- this gateway's own limit — «Telegram was not contacted», fixed in `messenger_limits`;
- Telegram refusing the account — a named vendor error (`refused_by_vendor` on the
  attempt), «until the account is restored»;
- the rung unreachable — a connect or resolve that failed before anything was sent,
  including local faults such as `database is locked`: «the account could not be asked»,
  ours or the network's.

Which of the three it was SHALL be carried machine-readable on the route's attempt
(`refused_by_vendor`), never recovered by matching the reason text — the invented verdict
the messenger spec forbids.

#### Scenario: DNS outage during connect
- **WHEN** connect fails with a timeout and no named vendor error
- **THEN** the alert says the account could not be asked and the failure is ours or the network's, and the codes go by the rung below

#### Scenario: The account is named without asking the network
- **WHEN** the brand map holds a number and a connect of the running process saw `@username`
- **THEN** the alert names `@username`; no network call is made for the alert

### Requirement: A miss is final — no contact is imported to get past it

After `ResolvePhone` answers `PHONE_NOT_OCCUPIED`, the rung SHALL answer `miss` without
calling `ImportContacts` and SHALL leave no contact on the account. Telegram answers a
number hidden from lookup by phone ("My contacts") only to an account the person keeps in
their own contacts; the support account is in nobody's, so an import finds exactly whom
resolve found (`tests/fixtures/tg_contact_import.json`, SG-36: open, absent and two hidden
numbers, one of them the live `gmp_app` miss of 26.09).

#### Scenario: The number hides from lookup by phone
- **WHEN** a number with a Telegram account and "find me by phone: My contacts" is offered `tg_user`
- **THEN** the rung answers `miss`, the account's contact list is unchanged, and the code goes by the next rung

### Requirement: A selected tg_user continues into the operator's ladder

`tg_user` SHALL stand in front of the routing rule, not inside it: the ladder for a
selected `tg_user` is `[tg_user] + <the rule's rungs for the operator>`. `tg_user` SHALL
NOT be written into `operator_routes`, because the `/send` modem sender reads the rule's
first rung and would refuse all ordinary traffic.

#### Scenario: МегаФон number, Telegram misses
- **WHEN** a МегаФон number selects `tg_user` and Telegram answers `miss`
- **THEN** the ladder continues with МегаФон's rungs from `operator_routes`, excluding `tg_user`

### Requirement: Account limits are durable

Every send SHALL first claim the account's allowance in `messenger_rate_claims`
(per hour, per day, per recipient window from `messenger_limits`) atomically; the claim
SHALL survive a process restart. Ledger ids for verifications SHALL be the verification id
negated, so they never meet message ids in `rung_ledger` or `messenger_rate_claims`.

#### Scenario: Restart between two sends
- **WHEN** the service restarts after an account used its hourly allowance
- **THEN** the next verification in that hour is still refused by the limit

### Requirement: Each worded rung writes the code into its own template

`verification_templates` entries SHALL carry `app_id`, `template` and an optional `route`
(`sms_out` or `tg_user` — the rungs that carry a code inside our words; any other route is
refused at save). A rung SHALL read the entry for `(app_id, route)`, else the application's
entry with no `route`, else it has no template and is `INCAPABLE`. Two entries for one pair
SHALL be refused at save. A template SHALL carry exactly one of `{code}` (digits) or
`{code_words}` (capitals, one word per digit, space-separated: `1204` → `ОДИН ДВА НОЛЬ
ЧЕТЫРЕ`). The accept door's `no_template` refusal SHALL ask each offered rung for its own
template. Introduced by SG-34 (owner, 26.09.2026: SMS codes go spelled out).

#### Scenario: GM+ with a template per rung
- **WHEN** `gmp_app` has `{"route":"tg_user","template":"… {code}"}` and `{"route":"sms_out","template":"GM+: {code_words}"}`, and Telegram misses
- **THEN** the Telegram offer carried `… 1204`, and the SMS the modem sends reads `GM+: ОДИН ДВА НОЛЬ ЧЕТЫРЕ`

#### Scenario: Only a Telegram template, only the modem left
- **WHEN** an application's only template names `tg_user` and the only offered rung is `sms_out`
- **THEN** `POST /verifications` answers `422 no_template`

### Requirement: An application may be denied rungs

Setting `verification_denied_routes` (JSON `{"app_id": ["route", ...]}`, blank by default,
every route name checked against the known rungs at save) SHALL name rungs an application
is never carried by. A denied rung SHALL be absent from `routes` of `POST /verifications`,
from the re-proof at `POST /verifications/{id}/route` (so selecting it answers
`422 route_not_offered`) and from the status door's offers; and SHALL be dropped from the
rungs the ladder walks after the rule's own order, except the rung the consumer selected.
Blank SHALL deny nothing. Introduced by SG-52 (owner, 05.11.2026: GM+ takes a code over
`sms_out` and `flash_call` only; Telegram is GM+'s own rung).

#### Scenario: GM+ is denied Telegram
- **WHEN** the setting is `{"gmp_app": ["tg_user", "tg_gateway"]}`
- **THEN** `POST /verifications` for `gmp_app` offers neither, and another application's offer is unchanged

#### Scenario: The rule continues past the selected rung to a denied one
- **WHEN** the rule names `sms_out, tg_gateway, flash_call` for the operator, `gmp_app` is denied `tg_gateway` and selects `sms_out`
- **THEN** the walk is `sms_out`, `flash_call`
