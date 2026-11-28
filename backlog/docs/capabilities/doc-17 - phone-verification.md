---
id: doc-17
title: phone-verification
type: specification
created_date: '2026-11-28T10:50:28Z'
updated_date: '2026-11-28T13:12:27Z'
---
# phone-verification Specification

## Purpose

The verification door: `POST /verifications`, `POST /verifications/{id}/route`,
`POST /verifications/{id}/check`, `GET /verifications/{id}` — what an application may ask, what
the gateway promises about the code, the vendors' outcomes and the cost. Single rungs are
described in `verification-flash-call` and `verification-tg-user`, retention in
`verification-retention`, the way out per operator in `outbound-routing`. The one rung on
which the subscriber acts — `sms_in`, a code texted to the gateway's own number — is
described here.
Merged from the `route-sends-by-operator` claim (SG-6) on 2026-11-28, and what is built of the
`verify-by-inbound-contact` claim (SG-7) on the same day. That claim's incoming-call rung
`call_in` was removed by the owner's decision of 28.11.2026 (SG-57): the gateway takes no
voice call, watches no IMS state and subscribes to no caller number.

## Requirements

### Requirement: A verification request names only the number, and the gateway answers with the method

`POST /verifications` SHALL accept the number to be verified and nothing else that decides
how. The gateway SHALL answer with the verification's id and with the rungs that can prove,
at that moment, that they can carry this number — cheapest first — and SHALL NOT accept a
request it already knows it cannot fulfil in order to fail it afterwards. The method is
**chosen from what is offered**, at `POST /verifications/{id}/route`, and that door answers
with what became of the choice.

The door is two-step on purpose: the ladder is walked only after the consumer has chosen where it starts, so that no paid route is placed that nobody picked. Which rungs an application is never offered is `verification-tg-user` ("An application may be denied rungs").

The response SHALL describe what the person must do — expect a message in Telegram, or expect a
call and read its last four digits, or expect an SMS, or text the code to a number — and SHALL NOT expose which SIM, modem or
vendor account is involved. The application SHALL NOT have to look up an operator or hold a
table of which networks work.

The bar on disclosure is on identity, not on address: a method that requires the person to look
somewhere, or to address the gateway, SHALL carry what they need to do that and nothing else
about the estate. "Open Telegram" is the address; which Gateway account paid for it is the
identity. The `sms_in` rung is the same case in the other direction — it names the number the
subscriber texts — and this capability SHALL remain the single
owner of `POST /verifications`, `POST /verifications/{id}/route`,
`POST /verifications/{id}/check` and `GET /verifications/{id}`, a method being a variant
within it rather than a capability of its own. 

Because the paid route is a ladder, the method named in the response is the rung that actually
accepted the verification, not the first rung attempted. An application told to expect a
Telegram message for a person the Gateway declined would put the wrong instruction on the
screen, which is worse than no instruction: the person waits in the wrong place while a phone
they are holding rings.

🔴 **Where a rung asks the subscriber to reach the gateway, the number SHALL be carried as
data and not only inside the sentence.** The owner's decision of 22.09.2026. The instruction is
English and the gateway does not translate it — `docs/i18n.md` covers the admin console and
there is no gettext in this package at all — so an application whose person reads another
language had two options and both were bad: show them English, or recover the digits with a
regular expression over our prose. The second is the worse one, because it makes our wording an
**unwritten part of the contract**, which breaks silently on the day somebody improves a
sentence, on the consumer's side, in front of a person at a barrier. The remedy is a field
rather than a translation: the estate holds the number as configuration and can hand it over as
data, leaving the wording to the application that owns the screen.

The field SHALL be absent — `null` — on every rung where the gateway is the one that acts.
There is nothing for the person to dial on those, and an address handed back invites an
application to send somebody to a number that is expecting nothing. It SHALL agree with the
sentence beside it: a field that disagrees is worse than no field, because an application will
trust the data.

🔴 **The number handed over as data SHALL be held in the same normalised form the gateway
requires of a subscriber's number, and SHALL be refused at the moment it is saved if it is
not.** The whole point of the field is that an application builds on it without reading our
prose — a `tel:` link, a line of its own text — so a number kept exactly as it was typed puts
the gateway's own data-entry into the application's screen. A national spelling is the ordinary
way a person writes it and is not wrong anywhere else in this estate, because every other door
normalises on the way in; this one does not, and the failure it produces is mute: the
subscriber dials an address that reaches nothing, the window closes, and the verification
reports itself expired, which is indistinguishable from a person who simply never called.
Checking it when it is saved rather than when it is used is the same reasoning already settled for the callback address — otherwise the refusal arrives hours later, from
somewhere else, and names the wrong thing.

**It SHALL be additive**, and additive is a property of the schema rather than a claim in a
commit message: a consumer written before the field SHALL still be able to construct and read
the response. That is guarded against the model itself and not only through the door — the door
always supplies the field, so a guard driven through HTTP stays green whether the default
exists or not, and the promise would break with the whole suite passing.

#### Scenario: The gateway's own number is saved in a national spelling
- **WHEN** the gateway's number is saved written the way a person ordinarily writes it
- **THEN** it is either normalised or refused at that moment, and never handed to an application in that shape

#### Scenario: The number a rung asks the subscriber to reach is handed over as data
- **WHEN** a verification is offered a rung on which the subscriber must text the gateway
- **THEN** the answer carries that number as its own field as well as inside the instruction, and carries none on the rungs where the gateway acts

#### Scenario: A number on an operator routed to the call
- **WHEN** a verification is requested for a МегаФон number while the rule routes МегаФон to `[tg_gateway, flash_call]`, and the consumer then selects the Telegram rung for a subscriber the Gateway declines
- **THEN** the creation carries the verification id and the rungs on offer, and the selection answers naming the call method, the call having been placed inside it

#### Scenario: The rung that accepted is the method reported
- **WHEN** the same selection is made for a subscriber the Gateway confirms
- **THEN** the selection answers naming the Telegram method rather than the call, and no call is placed

#### Scenario: A number on an operator routed to the modem
- **WHEN** a verification is requested for a number on any other operator
- **THEN** the response names the SMS method, and the code is sent from the gateway's own number as it is today

#### Scenario: The application is not told the route
- **WHEN** any verification is created
- **THEN** the response describes what the person must do, and names no SIM, modem or vendor

#### Scenario: Several routes can carry it
- **WHEN** a verification is requested for a number that more than one route can prove it can carry
- **THEN** the answer carries the verification's id and lists those routes in the configured order

#### Scenario: No route can carry it
- **WHEN** a verification is requested and no route can prove its precondition
- **THEN** the request is refused in that same answer (`no_route_available`), and no verification is left open to expire

### Requirement: A route is offered only while its precondition is proven

A route SHALL be offered only when its precondition holds at the moment of asking. Asking
SHALL place nothing: no vendor is contacted to send, no call is placed and no message is
composed. A precondition that cannot be read, or whose probe has not answered within the bound,
SHALL count as unmet.

| rung | offered when |
|---|---|
| `sms_out` | the modem can transmit and the routing rule names `sms_out` for this operator |
| `flash_call` | a uCaller credential is held |
| `tg_gateway` | a Telegram Gateway token is held |
| `tg_user` | the application has an account, its session and keys, and a template |
| `sms_in` | the modem can receive (the URC port is in service) and `gateway_msisdn` is set |

`sms_in` and `sms_out` hold on opposite directions on purpose: with the sending port gone and
the receiving one alive, asking the person to text the gateway is the right offer. Vendor
balance and reachability from the current uplink are not preconditions today.

**`sms_in` SHALL NOT be offered where a rung earlier in the configured order proved itself.** It
is the only rung on which the subscriber pays — one message at their tariff — and the weakest
on evidence. "Cheaper" means earlier in the configured order and nothing else.

#### Scenario: A precondition cannot be read
- **WHEN** a rung's probe raises or does not answer within the bound
- **THEN** that rung is absent from the answer and the others are offered

#### Scenario: The modem receives and cannot transmit
- **WHEN** the sending port is out of service, the URC port is in service and the gateway's number is set
- **THEN** `sms_in` is offered if nothing earlier in the order proved itself, and `sms_out` is not

#### Scenario: The gateway holds no number of its own
- **WHEN** `gateway_msisdn` is blank
- **THEN** `sms_in` is not offered

#### Scenario: A cheaper rung proved itself
- **WHEN** a rung earlier in the configured order proved itself for this number
- **THEN** `sms_in` is not offered

### Requirement: The order and membership of the ladder are configuration

The rungs offered, and their order, SHALL be the `verification_route_order` setting. Changing it
SHALL NOT change what any rung proves; a rung removed from it SHALL never be offered. The
shipped order is `sms_out,flash_call,tg_gateway,sms_in`.

A rung this build no longer knows SHALL NOT break a host that stored it. At startup the gateway
takes `call_in` out of `verification_route_order`, `verification_denied_routes` and
`operator_routes` (an entry left naming nothing becomes `refuse`, and so does an entry that
`call_in` headed and `sms_out` would now head: it sent no ordinary message and SHALL NOT start
to) and drops its window setting. A value that could not be read before is left as it was.
Stored verifications naming it and the `inbound_calls` table are history and are kept; a
verification still open on it is ended by the sweep below.

#### Scenario: A host stored the retired rung
- **WHEN** the gateway starts over settings that name `call_in`
- **THEN** the settings no longer name it, the routing rule is readable, the admin console saves them, and the other rungs are offered

#### Scenario: The retired rung stood in front of the modem
- **WHEN** the gateway starts over a rule entry `call_in, sms_out`
- **THEN** the entry reads `refuse`

#### Scenario: A module still announces a call
- **WHEN** the URC port delivers `RING` or `+CLIP` from a module subscribed by an older build
- **THEN** the line is dropped unread and no caller number reaches the journal at the service's log level

#### Scenario: A consumer selects the retired rung
- **WHEN** `call_in` is selected on a verification
- **THEN** the selection is refused as `route_not_offered`

### Requirement: The consumer selects one route, and a failed verification is over

A verification SHALL be carried by one route at a time, chosen by the consumer through
`POST /verifications/{id}/route`; a second selection SHALL be refused. The selection SHALL
re-prove the offer and refuse a rung that is not offered at that moment. The only movement
between rungs is the walk inside a selection described below; after the selection has answered,
the gateway SHALL NOT move the verification by itself.

Failure is terminal (the owner's decision of 19.09.2026). A selection on an ended verification
SHALL be refused as ended. The status of a failed verification SHALL list the rungs that can
prove themselves at the moment it is read, without the one that failed; any other status
carries no list.

#### Scenario: A second selection
- **WHEN** a route is selected on a verification that already holds one
- **THEN** it is refused as `already_selected`

#### Scenario: What is left after a failure
- **WHEN** a failed verification is read and the rung it was carried by could still prove itself
- **THEN** the listed routes do not include that rung

### Requirement: The gateway generates the code and never accepts one from the application

The gateway SHALL generate the code. A request that supplies its own code SHALL be rejected
rather than silently honoured.

The reason is not tidiness. The party that answers "is this code correct" must be the party
that knows what to compare against; splitting the secret from its matcher is what makes short
codes unsafe.

A code SHALL be four digits, by the owner's decision of 07.09.2026. Every route SHALL be able
to carry it: `sendVerificationMessage` accepts a caller-supplied `code` of four to eight
numeric characters, so four is within it, and the `sms_out` route composes it into text. Two
verifications open at the same time for the same number SHALL NOT carry the same code, because
an answer could then not be attributed to either with certainty.

**The code is an attribution tag, not a second factor.** Whoever starts a verification may be
shown the code (on `sms_in` they must be), so a person entering somebody else's number can read
it. What the code does is bind one arriving answer to one open verification, so that an
unrelated message from the same person confirms nothing. What binds a person to a number is the
origin of the event, on every route without exception, and a longer code would not add that.

Where a route's vendor can also generate a code of its own, the gateway SHALL NOT let it. On
`tg_gateway` this means `code` SHALL always be supplied and `code_length` SHALL NOT be used:
delegating generation puts the secret at the vendor and leaves the matcher here with nothing
to compare against, which is the same split this requirement forbids on the application's side.

The `flash_call` route is the one exception, and it runs the other way: there the code is the last
four digits of a number the vendor allocates, so what the gateway supplies is a request rather
than a decision. That case is governed below.

#### Scenario: An application tries to choose the code
- **WHEN** a verification request supplies its own code
- **THEN** the request is rejected

#### Scenario: Two open verifications for one number
- **WHEN** a second verification is opened for a number that already has one open
- **THEN** the two do not share a code

### Requirement: The gateway answers whether a code is correct, and the answer is single-use and bounded

`POST /verifications/{id}/check` SHALL take a code and answer whether it is this
verification's. Confirming SHALL be possible once: a verification already confirmed, expired,
or out of attempts SHALL NOT be confirmed again, and the answer SHALL say which of those it
is rather than a bare no.

A verification SHALL expire, and SHALL allow a bounded number of wrong answers before it stops
accepting any. Four digits is a small space and the only thing standing between it and a
guessing attack is the attempt limit; without one, a caller reaches the right answer in a few
thousand requests.

**Both bounds SHALL be settings, and their shipped defaults SHALL be five minutes and five
attempts — the owner's decision of 18.09.2026.** Neither number is arbitrary and neither is
free to drift:

- five minutes is `delivery_timeout_seconds`, which is 300 in `app/settings_store.py`. A
  verification that outlives the message carrying it would sit open waiting on an outcome the
  sender has already abandoned;
- five attempts is `blacklist_threshold`, which is 5 in the same table. A person who has
  exhausted an operator's patience five times over is the same person either way, and two
  different numbers for "enough" is two support answers to one question;
- from below, five minutes is propped by the vendor's free repeat, which cannot be used sooner
  than sixty seconds after the original: a window shorter than a few multiples of that leaves
  the free remedy unreachable;
- from above, it is propped by the vendor's ten-hour block on a number that exceeds its
  per-number limits. Every minute a verification stays open is a minute in which the person
  asks again, and asking again is what walks into that block.

An open verification carried by `sms_in` SHALL NOT be confirmed at this door, and SHALL NOT
be charged an attempt there: it answers `422 not_checkable` and the verification stays open
for the arriving message. Its application is handed the code to display, so that code coming
back from the application is no event from the number. Once ended, it is answered with its
ordinary outcome.

Where a route's vendor holds its own expiry, the gateway SHALL set it from the verification's
remaining lifetime rather than from a constant of its own. On `tg_gateway` that is `ttl`, whose
supported range is 30 to 3600 seconds, so five minutes sits inside it; setting it to anything
longer than the verification would also forfeit the automatic refund on non-delivery, which is
tied to that same `ttl`.

The attempt count SHALL be kept here and SHALL NOT be delegated to a vendor that offers to keep
it. Telegram's `checkVerificationStatus` will match a code and report
`code_max_attempts_exceeded` on a counter of its own; using it would mean two authorities
counting the same thing, on different routes, with different limits, and a person exhausting
one while the other still says four left. The gateway matches the code it generated.

Confirming a verification and consuming an attempt SHALL each be decided by a single
conditional update, on the rows it changed, and SHALL NOT be decided by reading the state and
writing it back. The gateway already refuses that shape elsewhere for the same reason: a
concurrent writer moves the state between the read and the write, and a person at a barrier
double-taps `Confirm` as a matter of course.

#### Scenario: The right code
- **WHEN** the code the person read from the calling number is checked
- **THEN** the verification is confirmed, and the time of confirmation is recorded

#### Scenario: The application sends back the code it was shown
- **WHEN** the right code is checked on an open `sms_in` verification
- **THEN** the answer is `422 not_checkable`, no attempt is spent and the verification stays open

#### Scenario: The same code checked twice
- **WHEN** a confirmed verification is checked again with the same code
- **THEN** it is not confirmed a second time, and the answer says it was already confirmed

#### Scenario: Repeated wrong answers
- **WHEN** wrong codes are checked up to the configured limit
- **THEN** further checks are refused for that verification even if the right code follows

#### Scenario: Two checks arrive at once
- **WHEN** two checks for the same verification are handled concurrently
- **THEN** it is confirmed at most once and one attempt is consumed at most once, whichever of them wins

#### Scenario: The right code after expiry
- **WHEN** the correct code is checked after the verification expired
- **THEN** it is not confirmed, and the answer says it expired

#### Scenario: The vendor's expiry follows the verification's
- **WHEN** a verification is handed to `tg_gateway`
- **THEN** the `ttl` sent with it is the verification's remaining lifetime, not a constant of the adapter's own

#### Scenario: The attempt limit is not the vendor's
- **WHEN** a verification carried by `tg_gateway` is checked with a wrong code
- **THEN** the attempt is consumed against this gateway's limit, and the vendor's own code-checking endpoint is not called

### Requirement: A placed call is not a delivered code, and the two are not reported as one

On the call route the vendor reports whether it managed to place the call. That is all it
reports: uCaller's `call_status` is `-1` while the outcome is still being established, `0`
when it could not connect, and `1` when the call was made. It says nothing about whether the
subscriber saw the number or read the digits.

The gateway SHALL treat `call_status: 1` as the analogue of an SMS having been sent, not of a
code having been received, and SHALL NOT report a verification as confirmed on the strength of
it. A verification SHALL become confirmed only through the check above.

The gateway SHALL bound how long it waits for `-1` to resolve and SHALL record an unresolved
outcome as unknown rather than as either success or failure. The vendor's documentation gives
a resolution time of one second to one minute.

The rest of this requirement governs the `flash_call` route alone, and SHALL NOT be carried across to
the other routes. On `tg_gateway` and on `sms_out` the code is the gateway's own from end to end,
and a rule that prefers a vendor-reported code there would prefer a value no vendor sets.

The code a verification is matched against SHALL be the one the vendor reports for that call,
not the one requested. `code` is optional on `initCall` and `getInfo` reports a `code` of its
own; nothing in the reference promises the vendor can always allocate a number ending in the
four digits we asked for. Where the reported code differs from the requested one the gateway
SHALL adopt the reported code or fail the verification with that reason, and SHALL NOT match
against digits the vendor never dialled — that failure is indistinguishable, from the outside,
from every subscriber suddenly typing the wrong code, and every instance of it is paid for.

The comparison is valid only while the verification still holds its code. Every ending —
confirmation, failure, expiry — spends it, and a person confirms within seconds while the
vendor reports within a minute, so a sweep comparing the report against a spent code
manufactures a disagreement out of an honest echo: measured 08.10, all six production
"different digits" rungs were exactly that artefact, each on a verification this gateway's
own code had already confirmed, and the control probes v121/v122 settled the direction —
the report is an honest echo of the requested code. The gateway SHALL compare the report
only against a code the verification still holds, SHALL record a rung whose verification is
already confirmed as carried whatever the late report says — the confirmation is this
gateway's own evidence and outranks it — and SHALL keep what that report did say, for a
denial of the call under a live confirmation is evidence against the vendor.

**The vendor's refusal is told apart by the presence of an `error`, and SHALL NOT be told
apart by `status` alone.** Measured 22.09.2026: `initCall` for an unreachable subscriber
answers `status: false` carrying no `error` and no numeric error code, and carrying instead
the ordinary payload — an allocated `ucaller_id`, the masked number, and **our own code as a
string under the same `code` key the error envelope uses for its number**. So a reading of
"not `status` → `code` is the error" returns the verification code as an error code, and a
reading of "not `status` → nothing was created" discards an authorisation that exists, is
queryable, costs money on a real number and carries two free repeats.

The gateway SHALL therefore treat an answer as a refusal only when it carries `error`, SHALL
record the `ucaller_id` of any answer that carries one whatever `status` says, and SHALL parse
both envelope shapes. ⚠️ The observation is from the vendor's **test** number, which it serves
as a simulation; whether a live failure to connect answers in the same shape is not
established, which is why both shapes are required rather than the observed one.

#### Scenario: The vendor refuses without saying so in `status`
- **WHEN** `initCall` answers `status: false` with no `error` and an allocated `ucaller_id`
- **THEN** the authorisation is treated as placed and followed up by its id, and the `code` field is read as the verification code rather than as an error code

#### Scenario: The call is placed
- **WHEN** the vendor reports `call_status: 1`
- **THEN** the verification is open and awaiting a code, and it is not reported as confirmed

#### Scenario: The call could not be connected
- **WHEN** the vendor reports `call_status: 0`
- **THEN** the verification fails with that reason and the application is told, so it can offer the person another attempt

#### Scenario: The vendor called from a number that does not carry our code
- **WHEN** the code the vendor reports for a call differs from the one the gateway supplied
- **THEN** the verification matches the reported code or fails with that reason, and the operator is alerted

#### Scenario: The outcome does not resolve
- **WHEN** `call_status` is still `-1` when the wait bound is reached
- **THEN** the outcome is recorded as unknown, and it is neither counted as a placed call nor as a failure

### Requirement: Telegram's delivery report says more than a call's, and still does not say the code was used

On `tg_gateway` the vendor reports a `delivery_status` whose `status` is one of `sent`,
`delivered`, `read`, `expired` or `revoked`. The gateway SHALL record it and SHALL treat
`delivered` as the analogue of a delivery report on the modem route — evidence the message
arrived — and `read` as evidence it was opened. It SHALL treat neither as confirmation: a
verification SHALL become confirmed only through a correct code at `POST /verifications/{id}/check`.

`expired` SHALL fail the verification with that reason. The gateway SHALL record that the fee
for it was refunded, which the vendor reports as `is_refunded` on the same object, rather than
assuming either that it was or that it was not.

**When a verification becomes terminal — confirmed, expired, or out of attempts — the gateway
SHALL ask the vendor to revoke any message still outstanding for it** with
`revokeVerificationMessage`, because the call is free and may yet do something. It SHALL NOT
treat the vendor's answer as evidence that the code stopped being readable, and **no guarantee
of this capability SHALL rest on revocation succeeding.**

🔴 **Measured 18.09.2026, twice, and it is the reason this requirement is worded that way.**
`revokeVerificationMessage` answered `{"ok": true, "result": true}` both for a message the
subscriber had already read and for one revoked within a second of delivery, before it could be
read. In both trials the message stayed visibly in the chat, and `delivery_status.status`
remained `read` and `delivered` respectively — it never became `revoked`. The vendor's `true`
therefore reports that the request was accepted, not that anything was withdrawn, and the two
are indistinguishable through the API.

🟢 **And the vendor says why, which a re-reading of its reference on 20.09.2026 established:**
*"this does not guarantee that the message will be deleted. For example, if the message has
already been delivered or read, it will not be removed."* So the inertness is documented
behaviour rather than a defect, and the bound on it is now known: **what was never tried is
revoking a message that had not yet been delivered.** All three trials — two free, one billed
— revoked something already delivered or read, which is precisely the case the vendor excludes.
The requirement stands unchanged, because a guarantee that holds only when delivery has not
happened is no guarantee at the moment we would want one.

⚠️ Those two trials ran on an unfunded account using free messages to the account holder's own
number, and this paragraph used to say that a **paid** message to a third party might revoke
differently. **It does, and the sample that decided it was taken 20.09.2026.** Revoking a
billed message to a third party answered the same `true` — and the status that followed
carried `verification_status: expired`, a field absent from all seven earlier captures, the
one taken after a revocation among them, while `delivery_status` read `delivered` and still
not `revoked`. So revocation is not inert on the paid path: it closes the verification.

**What does not change is the requirement.** What still nobody has observed, on either path,
is a message leaving the recipient's screen — and that, not the verification's state, is what
a guarantee would have to rest on. `delivery_status` never becoming `revoked` is now measured
on both paths rather than one.

This is the same shape as `call_status: 1` on the other rung, and it earns the same treatment:
a vendor's acknowledgement is a fact about our request, never about the subscriber's screen.
The guarantee that a finished verification stops being usable is therefore carried **here** —
the code is matched by this gateway, and a terminal verification refuses it regardless of what
is still sitting in a chat. What is lost without a working revocation is tidiness and the
shared-device case, not the guarantee.

**The asymmetry between the two paid rungs is worth stating rather than discovering.** This
route can prove that a code arrived; the `flash_call` route cannot, and says so above. The change's
own unproven link — whether a paid route reaches a МегаФон subscriber at all — is therefore
answerable on this rung from the vendor's own report, and on the other rung only by asking the
person. That does not make the rungs interchangeable, and it does not reorder the ladder: it
means the two rungs will never be equally well evidenced, and a comparison of their success
rates is comparing two different measurements.

🔴 **Two different fields say `expired`, they mean different things, and one of them is about money.** Settled 20.09.2026 by re-reading the vendor's reference against the sample. `DeliveryStatus.status` carries `sent`, `delivered`, `read`, `expired` and `revoked`; `VerificationStatus.status` carries `code_valid`, `code_invalid`, `code_max_attempts_exceeded` and `expired`. So the scenario below is watching the right field for what it claims — **delivery** expiry, which is the one the refund is tied to — and the sample's `verification_status: expired` beside a `delivery_status` of `delivered` is coherent rather than contradictory: the message arrived, and the revocation closed the code window.

The gateway SHALL therefore never record or act on a bare `expired`: every reading of that word SHALL name which of the two fields it came from.  Delivery expiry means the fee comes back and nothing reached the subscriber; verification expiry means the code window is shut and says nothing about money or delivery. A ledger that confused them would refund a verification that was delivered, or charge for one that never arrived.

#### Scenario: The message is delivered
- **WHEN** the vendor reports `delivery_status.status` of `delivered`
- **THEN** the verification is open and awaiting a code, and it is not reported as confirmed

#### Scenario: The message is read
- **WHEN** the vendor reports `delivery_status.status` of `read`
- **THEN** the verification is still not confirmed, and only a correct code confirms it

#### Scenario: The message expires unread
- **WHEN** the vendor reports `delivery_status.status` of `expired`
- **THEN** the verification fails with that reason, and the refund the vendor reports is recorded against it

#### Scenario: A finished verification asks for its message back
- **WHEN** a verification carried by `tg_gateway` is confirmed, expires or runs out of attempts while its message is still outstanding
- **THEN** revocation is requested at the vendor, and the verification is terminal whether or not the request changes anything

#### Scenario: The vendor says it revoked and the message is still there
- **WHEN** revocation answers `true` but the message remains readable by the subscriber
- **THEN** the code is still refused by this gateway, because the terminal state decides it and the vendor's answer does not

### Requirement: A vendor callback changes nothing until its signature verifies

Where a vendor delivers outcomes by callback, the gateway SHALL verify that the callback is the
vendor's before it changes any state. Telegram's Gateway signs each callback with an
`X-Request-Signature` (HMAC-SHA-256) over a body timestamped by `X-Request-Timestamp`; the
gateway SHALL check both, SHALL reject a callback whose signature does not verify or whose
timestamp is outside a configured tolerance, and SHALL change no verification's state on a
rejected one.

An unauthenticated callback endpoint that moves a verification's state is a way to confirm a
verification without the code ever reaching the person — the same guarantee the code-secrecy
requirement protects, given away at a different door. The endpoint is public by necessity: the
vendor has to reach it.

This does not reopen the uCaller webhook. `inboundCallWaiting` stays out of this capability because
its payload is not documented, and a parser may not be written from guesses; the difference here
is that the Gateway's callback body, its headers and its signature scheme are all in the
vendor's reference. A rejected callback SHALL be counted, because a run of them is either an
attack or a rotated secret, and both need to be visible.

🔴 **What a rotation costs SHALL be stated, because it is not only a run of refusals.** The
credential is read on every call, so a rotation takes effect with no restart — and the messages
already bought keep reporting for as long as their window lasts. Those reports are signed with
the key that has just been replaced, so every one of them is rejected; and the callback is the
**only** way a refund ever reaches this gateway. A rotation therefore silently drops refunds
for messages in flight, and the error runs one way: recorded spend stays higher than the money
actually spent, which is the one direction the ledger is elsewhere written to forbid. Whether
the previous credential is honoured for a grace period, or the loss is merely made visible, is
the owner's to decide — but it SHALL NOT be left unsaid, because the day it happens the
refusals look exactly like an attack and the missing refunds look like nothing at all.

#### Scenario: A callback that does not verify
- **WHEN** a callback arrives whose signature does not verify
- **THEN** no verification changes state, and the rejection is counted

#### Scenario: A callback replayed later
- **WHEN** a correctly signed callback arrives with a timestamp outside the configured tolerance
- **THEN** it is rejected on the same terms

#### Scenario: A callback that verifies
- **WHEN** a correctly signed and timely callback reports a delivery outcome
- **THEN** the verification's recorded delivery outcome is updated from it

### Requirement: A callback nobody is told about never arrives

The Gateway takes its reporting address as a `callback_url` **on each request** and holds none
of its own. The gateway SHALL therefore send that address with every message it buys on
`tg_gateway`, and the address it sends SHALL be one this gateway serves — assembled from the
configured public address and the callback door's own path, rather than written a second time
beside it.

Where no public address is configured the gateway SHALL send no address at all rather than a
partial one, SHALL still buy and send the message, and SHALL say once, where the rung is
assembled, that nothing about the message's delivery, expiry or refund will come back. That is
a degraded estate rather than a broken one: the person still receives a code, and the
verification still ends on its own deadline — what is lost is the vendor's half of the ledger,
which is where the delivery-expiry ending and the refund record both live.

🔴 **Measured, and it is why this requirement exists.** Until 21.09.2026 nothing in `app/`
supplied the address: the signed-callback door, the revocation sweep and the delivery-expiry
ending were all built, guarded and green, and none of them could fire in production — a
mechanism whose whole input arrives from outside is invisible to every test that does not ask
what was handed to the vendor. The parameter carrying it had a blank default, and every caller
there had ever been took it.

#### Scenario: The vendor is told where to report
- **WHEN** a message is bought on `tg_gateway` and a public address is configured
- **THEN** the vendor is given the address of the callback door this gateway serves

#### Scenario: No public address is configured
- **WHEN** a message is bought on `tg_gateway` and no public address is configured
- **THEN** no address is sent, the message is bought and sent regardless, and the gateway says that nothing will report back

### Requirement: The vendor's per-number limits are enforced here, before the vendor enforces them

uCaller allows four authorisations per number per minute with at least fifteen seconds between
them, and thirty per number per day; exceeding them blocks that number for ten hours. The
gateway SHALL enforce these limits itself and refuse the request with a reason, rather than
letting the vendor discover them.

A limit discovered at the vendor costs the subscriber ten hours during which they cannot log
in at all — a far worse outcome than being told to wait fifteen seconds. The limits SHALL be
configurable, because they are the vendor's numbers and not ours, and a vendor may change
them.

The daily ceiling SHALL state the window it counts in, and that window SHALL be configurable
to match the vendor's. Where ours and the vendor's cannot be reconciled the gateway SHALL
count on the stricter of the two. This is not pedantry: this database stores naive UTC and the
vendor is Russian, so a calendar day read in the wrong zone leaves a three-hour window in which
our counter has reset and theirs has not — and the gateway confidently places the call that
costs the subscriber ten hours.

**Telegram's reference publishes no rate limits at all, and that SHALL NOT be read as their
absence.** The external-contract gate says a vendor's reference binds what we may assert
about it, and silence is not a statement that a limit does not exist — it is the absence of one.
The per-number limits configured here SHALL therefore be applied to the **ladder as a whole**
rather than to the `flash_call` rung alone. They exist to keep a person from being blocked by a
vendor, and a rung whose block conditions are unpublished is the one to be more careful with,
not less. If a live sample later shows the Gateway publishing or enforcing its own, the limits
become the stricter of the two, exactly as they already do for a calendar day.

The window SHALL be counted **rolling backwards from now** rather than as a calendar day, and
the count SHALL be taken over the rung attempts of both paid routes rather than over
verifications: what the vendor counts is an authorisation placed, and one verification places
more than one — that is what a ladder is.

#### Scenario: A second attempt too soon
- **WHEN** a verification is requested for a number eight seconds after the previous one
- **THEN** the request is refused with a reason naming the wait, and no call is placed

#### Scenario: The daily ceiling
- **WHEN** a number reaches the configured daily ceiling
- **THEN** further requests for it are refused until the ceiling resets, and the operator can see that it happened

### Requirement: A repeat uses the vendor's free repeat, and a retried request does not buy a second call

🔴 **The vendor's free repeat is unavailable to this account, and that is measured rather
than assumed.** On 22.09.2026 `initRepeat` answered `405 Method Not Allowed` to a call made
in the same breath as a `getInfo` reporting `repeatable: true` and `repeat_times: 2`, on both
documented call forms, sixty-five seconds after the original — so it is not the window, not
the HTTP method, and not the allowance, none of which the vendor signalled with the codes it
reserves for them (`11`, `12`). Why is not visible from outside: tariff, a cabinet setting,
or a mechanism the vendor is retiring.

**So the operative path is the one below: a repeat request SHALL open a new, paid
verification whose code differs, SHALL close the previous one, and SHALL tell the application
that the identifier changed.** The gateway SHALL NOT call `initRepeat` while it answers `405`,
and SHALL NOT present a repeat to the application as free.

Should the method become available, the gateway SHALL use the vendor's repeat of the existing
verification rather than opening a new one — uCaller documents two repeats per verification at
no charge, no sooner than sixty seconds after the original — and SHALL still withhold it until
the sample condition below is met.

Every call to the vendor SHALL carry an idempotency key unique to the **attempt** — the
original call and each repeat being separate attempts — so that a retry of our own HTTP
request (a timeout, a restart mid-flight) cannot place and pay for a second call, while a
legitimate repeat remains possible. A key unique to the verification cannot do both jobs at
once: deduplicating our retry by it would also deduplicate the repeat.

⚠️ **The vendor's own answer to a deduplicated call SHALL NOT be acted on until it has been
observed.** `initCall` returns `exists` only where `unique` was passed, `unique` has been
passed in no capture taken so far, and the external-contract gate binds assertions as firmly as
parsers: the field may be read into the adapter's result on the strength of the reference, and
nothing may branch on it on the strength of a guess.

**It is also unreachable today, and that is the more useful half of the statement.** Nothing in
this gateway retries `initCall`: a carrier is called once per rung row, the ladder does not
re-enter a rung, and no restart path replays one. So a reader for `exists` would be a guard
that is green because its branch cannot be entered — a shape this project has already paid for more than once. When the path is built, or when a paid probe produces the first sample carrying the
field, the norm to write is that a deduplicated call SHALL NOT be recorded as a fresh attempt:
it was neither placed nor charged a second time, and counting it would spend both ceilings twice
for one authorisation.

Cost is not the only reason. A second call for the same verification carries a *different*
last four digits, and the person is then reading digits from one call while the gateway
expects the other. It follows that a repeat SHALL be offered only once it is established from
a captured live sample that the vendor repeats from the same number; until that is
established the gateway SHALL open a new verification instead and SHALL tell the application
that the digits have changed.

When the vendor's free repeats for a verification are exhausted, a further request SHALL open
a new, paid verification whose code differs, SHALL close the previous one so that its code
confirms nothing, and SHALL tell the application that the identifier changed. Otherwise a late
call from the closed verification hands the person digits that spend one of their few
attempts.

A repeated request for a number that already has an open verification SHALL answer with that
verification's id and its method rather than with a bare refusal. The idempotency key protects
the vendor's side of a lost response; it does nothing for an application that lost ours and is
left holding a ringing phone with no id to check a code against.

[partly backed · read from the code on 2026-11-28. Backed: the idempotency key per attempt
(`ucaller.idempotency_key` over the rung) and `initRepeat` never being called. **Unbacked:**
there is no repeat door, and `POST /verifications` does not look for an open verification on
the number — a second request opens a second one with its own code instead of answering with
the first one's id, and the previous one is not closed.]

#### Scenario: The person asks for the call again while the vendor refuses to repeat
- **WHEN** a repeat is requested and the vendor's `initRepeat` is unavailable
- **THEN** a new paid verification with a different code is opened, the previous one is closed, the application is told the identifier changed, and the repeat is never presented as free

#### Scenario: The person asks for the call again once the vendor allows it
- **WHEN** a repeat is requested more than sixty seconds after the original, within the free allowance, and the vendor's repeat is available and established to call from the same number
- **THEN** the vendor's repeat is used, the code stays the same, and nothing is charged

#### Scenario: Our own request is retried after a timeout
- **WHEN** the gateway retries a vendor call it is not sure was received
- **THEN** the idempotency key prevents a second call being placed and charged

#### Scenario: The free repeats are used up
- **WHEN** a person asks for the call again after the vendor's free repeats are exhausted
- **THEN** a new paid verification with a different code is opened, the previous one is closed, and the application is told the identifier changed

#### Scenario: The application lost our response and asks again
- **WHEN** a verification is requested for a number that already has one open
- **THEN** the answer carries the open verification's id and method instead of a bare refusal

### Requirement: The application learns a verification's outcome without polling the modem

The owning application SHALL be able to learn that a verification was confirmed, failed or
expired, by a push to the route already configured for it in `delivery_dispatch`, or by
asking `GET /verifications/{id}`. A push SHALL be distinguishable from a message status push,
so that a receiver cannot mistake a verification id for a message id.

**A confirmation SHALL name the method that proved it** (`check` or `sms_in`), in the push and
in the poll alike: the methods are not equally strong, and an application SHALL be able to see
what it got and refuse it. The poll answers at once; the push leaves on the verification sweep,
which runs once a minute.

#### Scenario: The outcome is pushed
- **WHEN** a verification is confirmed and the application has a configured route
- **THEN** the application is notified without having asked, and the body identifies it as a verification and names the method

#### Scenario: The outcome is polled
- **WHEN** the application asks for a verification's state after confirmation
- **THEN** it is told the verification is confirmed, when, and by which method

### Requirement: What verifications cost is visible before the bill is

The gateway SHALL record the vendor's reported cost of each paid verification and SHALL raise
an operator alert when the vendor's reported balance falls below a configured floor.

A prepaid vendor fails by running out, and it fails at the worst moment: the balance is fine
until it is not, and the first symptom is every verification failing at once. uCaller reports
it for nothing: `getInfo` returns `cost` and `balance` on every enquiry.

🔴 **Telegram does not, and the shape of this alert follows from that.** Measured 20.09.2026
within one request: `checkSendAbility` answered `remaining_balance: 99.99`, and the send that
followed it answered `remaining_balance: 0` with nothing in between that could have spent it.
So on the `tg_gateway` rung the gateway SHALL read the balance **only from a confirming
`checkSendAbility`**, and SHALL NOT read it from a send, from a status or from a decline —
where the field is either absent or not the account's balance. An 18.09 reading that took the
zero at face value was wrong and had no way to know it: the account genuinely held zero then,
and the field agreed by coincidence.

The consequence is normative because it costs money: a confirming check is the billed call, so
**Telegram's balance cannot be polled for free.** The floor on this vendor SHALL therefore be
held against the balance that arrives with ordinary traffic, and the gateway SHALL NOT place a
check of its own merely to read it. A balance late by one verification is the cheaper error; a
paid poll buys nothing the next real check does not deliver, and on an idle rung it spends
exactly when nothing is being verified.

**There are two balances now, and the floor SHALL be held against each of them separately.** A
single floor over a sum would be satisfied by one funded account while the other is empty, and
the empty one is a rung of the same ladder. Every alert SHALL name which vendor it is about.

**A paid rung whose floor is not configured SHALL be reported as unwatched rather than read as
satisfied.** An absent or zero floor is how a floor stops existing without anybody deciding
that it should, and a floor that never fires is indistinguishable from a vendor that never
runs out — the same silence, from opposite causes. The failure this guards is the ordinary
one: a third paid vendor is added, its adapter works, and nobody notices that its balance is
watched by nothing until the day it empties.

🔴 **Being unwatched SHALL be answerable without an event, and SHALL be said where the floor's
own alerts are said.** Reported on the arrival of a balance — that is, only once the rung is
already carrying traffic — the rung nobody has used yet, which is exactly the one the norm was
written about, says nothing at all; and said into the log, while the floor it belongs to wakes
the operator, it is a warning read only by somebody who already suspects something, which does
not guard against nobody noticing. That is the failure restated, not prevented. The two halves
of one mechanism SHALL NOT differ in loudness, and the quiet half is the one that reports a
guard that is dead rather than a balance that is low.

**A rung this gateway holds no credential for is outside that report.** It is never offered —
the registry refuses it at the probe and the carrier map leaves it out — so it spends nothing
and its missing floor costs nothing; reporting it on every start would teach an operator to
ignore the channel that also carries "this vendor is running out". The same argument the
refusal report makes for leaving `*` and `?` out of its own.

🔴 **The vendor-side balance is the only ceiling that applies to a stolen credential, and it
SHALL be held deliberately small.** This is the owner's decision of 22.09.2026, and it is a norm
rather than an operational habit because the reasoning is invisible from the code: this
gateway's spend ceiling bounds what *this gateway* asks for, and a leaked token is spend
authority **at the vendor** — exercised without any request passing through here, so neither the
ceiling, nor the per-number limits, nor the entitlement is consulted at all. A balance sized to
years is therefore the size of the loss; a balance sized to weeks is the size of the loss. The
gateway SHALL NOT compensate for this with a balance alarm on the Telegram rung: the balance
there is readable only inside a billed confirming check, so a stolen token drains the account
between our readings, and on a rung nobody is verifying on there are no readings at all.

🔴 **A refund is tied to non-delivery and to nothing else, which makes it unobservable on
demand.** The vendor is explicit both ways: *"If a message is not delivered within the
specified `ttl`, the request fee will be refunded automatically"* and *"If a message is
successfully delivered within the `ttl`, it will not be refunded."* A `checkSendAbility` that
confirms is a statement that the subscriber is reachable, and every message we have ever sent
was delivered within a second. So the refund path cannot be exercised by a probe: it is
reached only by a subscriber who was confirmed reachable and then was not reached. Nothing
here may be built on having seen one, and the ledger SHALL treat a refund as an event that
arrives late and rarely rather than as a step in the ordinary sequence.

**A refund SHALL lower the recorded spend, not be left as an asterisk.** Telegram reports
`is_refunded` on the request it refunded, and a verification whose fee came back cost nothing;
a ledger that records the charge and ignores the refund overstates the bill in the one
direction that makes the route look worse than it is, and it does so silently — every reader
would have to remember to subtract, and the first one who forgets reports a number that never
existed. What the vendor said SHALL stay recorded in words beside it, because the vendor's own
account of the fee is evidence and our arithmetic is not.

**A refund once recorded SHALL NOT be undone by a later write.** The spend of a refunded
request is settled, and nothing in the ordinary sequence has cause to put a charge back on it:
the fee is recorded between the ability check and the send, and the refund arrives with a
callback long afterwards. The rule belongs at the write rather than in a comment, because a
resurrected charge is a bill with no explanation attached — and the refund is exactly the
event rare enough that nobody would think to look for one.

The gateway SHALL also record, separately from both, what it spent **without getting anything
for it**: an ability check that did not answer within the bound may have been confirmed and
charged at the vendor without our ever learning the `request_id`. Such a fee cannot be spent
and cannot be refunded. It is the only class of spend this design cannot attribute to a
verification, and if it is not counted it appears as a balance that drifts for no reason.

#### Scenario: The balance runs low
- **WHEN** one vendor's reported balance falls below the configured floor while the other's is healthy
- **THEN** the operator is alerted once within the dedup window, with that vendor named, before verifications start failing

#### Scenario: Telegram's balance is read from the only call that tells the truth
- **WHEN** a send or a status answers with a `remaining_balance` of its own
- **THEN** it is not taken as the account's balance, and the floor is held against the figure last returned by a confirming `checkSendAbility`

#### Scenario: A refunded request
- **WHEN** the vendor reports a request as refunded
- **THEN** the recorded spend for that verification falls to nothing, rather than keeping the charge with a note beside it

#### Scenario: A fee that bought nothing
- **WHEN** an ability check does not answer within the bound
- **THEN** it is counted as possibly-charged spend attributable to no verification, and the count is readable beside the attributed spend

#### Scenario: A month's spend is answerable
- **WHEN** an operator asks what the call route cost last month
- **THEN** the answer comes from recorded per-verification costs, not from the vendor's invoice

#### Scenario: The spend is answerable per application
- **WHEN** an operator asks which application spent it
- **THEN** the answer comes from the application recorded on each verification

### Requirement: A verification is a stored thing with an owner, a deadline and a secret that stops existing

A verification SHALL be persisted before the vendor is called, carrying at minimum its id, the
application that requested it, the normalised number, the code, the attempts spent, the
deadline, its state, and — per rung attempted — that rung's route, the vendor's identifiers for
it, its reported cost and whether that cost was refunded.

Per rung rather than per verification, because a ladder has more than one: a verification that
tried Telegram and then placed a call holds two vendor identifiers, two costs and one code, and
a row shaped for a single route answers "what did this person's login cost" by overwriting half
of it. The verification SHALL name which rung carried the code it is matching against.

It SHALL belong to the application that created it. `GET /verifications/{id}` and
`POST /verifications/{id}/check` SHALL answer only to that application, and SHALL be
indistinguishable from a missing verification to any other. Without this, one application's
token walks another's verifications by id — and worse than reading them, it spends their
attempts, locking a real person out of a barrier they are standing at. The gateway already
holds this line for messages, where the scoped read is the default and the unscoped one exists
separately and only for the admin console.

A verification's state SHALL survive a restart: one interrupted while awaiting the vendor's
outcome SHALL be resolved or recorded as unknown by a sweep, not lost with the process.

A verification SHALL be deleted once past a configured retention, and its code SHALL stop
being readable once the verification is confirmed, expired or out of attempts. This row holds
a subscriber's number together with a live secret; every other store in this gateway that
holds subscriber data has a retention rule, and this one has the strongest reason for it.

The recorded cost SHALL be answerable per application as well as in total.

**A single verification SHALL be readable by an operator beside the messages for the same
number**, showing every rung attempted, each rung's vendor outcome and identifier, whether the
verification was confirmed and by which method, the cost recorded against each rung and whether
it was refunded. The counters answer "how much"; a support call is always about one person, and
it arrives with that person's number rather than with a verification id.

**The cost shown SHALL be the cost as recorded, and no gross figure SHALL be shown beside it.**
A refund lowers the recorded spend to nothing rather than leaving an asterisk next to it, and a
screen that helpfully prints what was originally charged restores the asterisk it replaced.

#### Scenario: The state outlives the process
- **WHEN** the gateway restarts while a verification awaits the vendor's outcome
- **THEN** the verification is still there and is resolved or recorded as unknown, not silently dropped

#### Scenario: Another application asks about a verification
- **WHEN** an application that did not create a verification asks for it or checks a code against it
- **THEN** it is answered as if no such verification exists, and no attempt is spent

#### Scenario: One person's verification, beside their messages
- **WHEN** an operator opens the conversation with a number that has verifications
- **THEN** each of them is shown with every rung attempted, the vendor's outcome and reference for each, what it is recorded as costing and whether that cost was refunded

#### Scenario: A refunded rung on the screen
- **WHEN** a rung whose charge was refunded is shown
- **THEN** its cost reads as the nothing it now is, with no charged figure beside it

#### Scenario: A finished verification stops holding a usable secret
- **WHEN** a verification is confirmed, expires or runs out of attempts
- **THEN** its code is no longer readable, and the row is removed once past the configured retention

### Requirement: The code never appears outside the matcher

A verification's code SHALL NOT appear in an API response, in an operator notification, or in
a log line, with exactly one exception that follows the rung and not the application: **the
selection of `sms_in` SHALL return the code to the owning application**, which has no other way
to show it to the person who must text it back. It is handed over on selection and never on
creation, because at creation no rung is chosen.

A code returned to an application lets that application confirm a verification without the code
ever reaching the person, and the gateway has live paths that would carry it out: notifications
relay message text to Telegram, and the admin console renders it. On the operator notification
of an inbound message every code live for that number SHALL be redacted; the stored message and
the webhook to the application carry the text as received.

⚠️ **Known gap (SG-59).** `POST /verifications/{id}/check` does not look at the rung: the code
returned on `sms_in`, presented there, confirms the verification with method `check` and no
message from the number at all.

#### Scenario: The code is not in the response
- **WHEN** a verification is created or asked about, or a rung the gateway places is selected
- **THEN** none of those answers carries the code

#### Scenario: The rung where the person types the code back
- **WHEN** the consumer selects `sms_in`
- **THEN** the selection answer carries the code

#### Scenario: The code is not in an alert or a log
- **WHEN** a verification fails, or a message carrying its code arrives, and the operator is told
- **THEN** the alert and the log do not carry the code

### Requirement: An inbound message confirms only by the pair of number and code

An open `sms_in` verification SHALL be confirmed only by a message that **both** comes from the
number being verified **and** carries that verification's code. Neither half alone confirms or
consumes anything. The code is looked for as a run of exactly four digits anywhere in the text;
a longer run is not mined for it. A multipart message is read once assembled. The number is
matched as the modem decodes it (E.164 for an internationally addressed sender).

A confirmation SHALL record the method `sms_in`. A wrong code from the right number SHALL leave
the verification pending and consume no attempt: the guess must originate from the number being
verified, so the only party who could spend the attempts is the person themselves, mistyping.

#### Scenario: The right code from the right number
- **WHEN** a message carrying the code arrives from the number being verified
- **THEN** the verification is confirmed and the method recorded is `sms_in`

#### Scenario: The right code from another number
- **WHEN** a message carrying a live code arrives from a different number
- **THEN** nothing is confirmed and nothing is consumed

#### Scenario: The wrong code from the right number
- **WHEN** a message from the number being verified carries another code
- **THEN** the verification stays pending and no attempt is consumed

#### Scenario: A message on a verification carried by another rung
- **WHEN** a message carries the code of a verification not carried by `sms_in`
- **THEN** it confirms nothing

### Requirement: A confirmation by an arriving message is bounded as one by a check is

It SHALL happen at most once and never after the deadline, decided by one conditional update
on the rows it changed.

#### Scenario: A message after expiry
- **WHEN** a message with the right code arrives after the deadline
- **THEN** the verification is not confirmed

#### Scenario: The same message twice
- **WHEN** the confirming message is received again
- **THEN** nothing changes

### Requirement: Traffic that confirms nothing is kept

Verification SHALL NOT delete, hide or reclassify inbound messages: every one, confirming or
not, is stored, announced and dispatched as any inbound message is. A person replying with a
question stays visible in the console.

#### Scenario: An unrelated message
- **WHEN** a message arrives that matches no open verification
- **THEN** it is stored and visible exactly as inbound messages are

### Requirement: A verification request passes the same gates a send passes

`POST /verifications` SHALL normalise the number by the rule `POST /sms/send` applies, and
SHALL refuse a number the gateway holds blocked, with the same vocabulary and without creating
a verification or placing a call.

Every existing door into sending checks the blacklist — the API, the admin console's resend
and reply, the Telegram reply path — and the sender checks it again before a retry. A new
public door that skips it is a hole, not a simplification. Normalisation matters for a second
reason beyond consistency: the operator table is keyed on the normalised number, so an
unnormalised one resolves to no operator at all and takes the default route — which for a
МегаФон subscriber is the route that does not work.

A failed call SHALL NOT count toward the destination's permanent-failure threshold: the call
route does not share the modem's evidence about a number, and a number the modem has been
failing to reach is exactly the number this route exists to serve.

🔴 **The blacklist SHALL also be asked on the boundary of the paid ladder, and not only at the
door that opens a verification.** A number can be blocked while a verification for it is
already open — by a delivery report crossing the threshold on another message, or by an
operator's hand — and a door that asked once at acceptance never asks again. That window is as
wide as the verification's own deadline, and inside it the ladder places a paid call to
somebody this gateway has decided not to contact at all.

**It SHALL be a gate of the ladder rather than a check written into each door.** The invariant
belongs on the boundary where state changes irreversibly — the moment before anything is
contacted — and a list of doors is a census: never complete, and stale in silence the day the
next way into the paid ladder is added. The gate list exists so that a door added later cannot
be a door that forgot one, and this is asked first in it, ahead of the entitlement: an
application that may not spend is a configuration and a ceiling reached is a busy day, while a
blocked number is a decision already taken, at any price, for every application.

🔴 **Which gates are asked SHALL follow the rungs of the walk, not the door it came through.**
The blacklist is about the person and SHALL be asked on every walk, at any price. The three
that are about money — the application's entitlement to spend, this gateway's spend ceiling,
and this number's paid-attempt limits — SHALL be asked only when the rungs remaining in the
walk include a paid one. A walk whose only rung is the modem buys nothing, and refusing it for
want of an entitlement to spend refuses a *free* send in the name of money that was never going
to move. This is not a corner: `may_spend` ships off for every application and the shipped rule
sends every operator it does not name to `sms_out` alone, so on stock settings the money gates
stand in front of the free route and nothing else. The same error runs the other way through
the ceiling and the per-number limits, where a busy paid hour, or one paid attempt on this
number eight seconds ago, silences a modem send that costs nothing.

Since 22.09.2026 this number's own limits satisfy that by construction rather than by being
listed: they are taken at the statement that records a **paid** rung, so a walk with no paid
rung in it never asks them. The requirement stands over both shapes — what it forbids is a
money question asked of a walk that spends no money, wherever the question lives.

A refusal here SHALL end the verification with that reason, like any other gate's: the route
was claimed before the walk, so a door that merely answered and left the verification open
would leave a route claimed with nothing placed.

#### Scenario: A blocked number is asked to verify
- **WHEN** a verification is requested for a number the gateway holds blocked
- **THEN** it is refused with that reason, no verification is created and no call is placed

#### Scenario: Two selections for one number arrive together
- **WHEN** two verifications for the same number each select a paid rung at the same moment
- **THEN** one of them is carried and the other is refused by the number's own limits, and the vendor is contacted once

#### Scenario: A free walk is not asked the money questions
- **WHEN** every rung remaining in a walk is free and the application holds no entitlement to spend
- **THEN** the walk is not refused for the entitlement, the ceiling, or the number's paid-attempt limits, and the blacklist is still asked

#### Scenario: The number arrives in a different shape
- **WHEN** a verification is requested with a number written unnormalised
- **THEN** it is normalised before the operator is looked up, exactly as a send would normalise it

#### Scenario: A call that did not connect does not blacklist the number
- **WHEN** a call route verification fails to connect
- **THEN** the number's permanent-failure count is unchanged

### Requirement: Accepting a verification is bounded and does not hang on the vendor

Acceptance proves preconditions and places nothing. The set of probes SHALL be bounded **as a
whole** by `verification_probe_timeout` rather than probe by probe; a probe that has not
answered by then is unmet, its rung is absent from the answer, and the abandonment is counted.

Every call to the vendor SHALL be bounded by a configurable timeout. The selection of a route SHALL answer with the verification's id and its method within that bound; a vendor that has
not answered SHALL leave the verification in a stated in-flight state rather than failing the
request, and its outcome SHALL reach the application by the ordinary push or poll.

**The ladder's rung SHALL be decided within that same bound**, and the bound SHALL cover the
ladder as a whole rather than each rung separately — otherwise two rungs of a slow day take
twice the time the application was promised. A rung that has not answered when the bound is
reached SHALL be abandoned in favour of the next, and the last rung's silence SHALL leave the
verification in flight as above.

The method SHALL NOT be answered as unknown or as pending. It is the only part of the response
the person acts on: an application that cannot say whether to watch Telegram or the phone has
nothing to put on the screen, and the person is already standing at the barrier.

That is why the abandoned check is counted rather than shrugged at. A Gateway that answers
slowly instead of refusing turns the cheap rung off silently: every verification still
completes, by call, at full price, and the only visible symptom is the bill.

The gateway already refuses to make acceptance wait on a slow thing it does not control —
`outbound-send` states that acceptance does not wait for the modem — and it already bounds its
one existing outbound lookup for the same reason. Without a bound the parking app's HTTP
request hangs on uCaller's, the person watches a spinner, the app times out its own client,
and the call may well have been placed and charged in the meantime.

#### Scenario: The vendor is slow
- **WHEN** the vendor has not answered within the configured bound
- **THEN** the request is answered with the verification's id and method, and the verification is in flight rather than failed

#### Scenario: A probe is slow
- **WHEN** a rung's probe has not answered within the probe bound
- **THEN** the answer arrives within that one bound without the rung, naming those that proved themselves

#### Scenario: A paid rung is configured with no floor
- **WHEN** a paid rung is configured and no balance floor is set for it
- **THEN** that it is unwatched is reported without waiting for the rung to carry anything, and as loudly as the floor itself would report

#### Scenario: A rung that calls its vendor twice does not spend the bound twice
- **WHEN** a rung makes a second vendor call after the first has consumed part of the ladder's bound
- **THEN** the second call is bounded by what remains of it, and the ladder as a whole still answers within the one bound

#### Scenario: A slow rung does not extend the promise
- **WHEN** the first rung of a ladder consumes most of the bound before the second is tried
- **THEN** the response still arrives within the one bound, naming a method

### Requirement: Selecting a rung the gateway places walks the ladder inside that selection

A route SHALL NOT be offered, selected, recorded, and then left unplaced. Where the selected
rung is one **this gateway** acts on — as opposed to one where the subscriber acts — the
ladder SHALL be walked before the selection is answered, and the answer SHALL state what
became of it.

**The ladder walked SHALL be the routing rule's answer for this subscriber's operator, from
the selected rung onwards.** Rungs ahead of the selected one SHALL NOT be attempted: they
were offered and not taken, or were never offered, and attempting one would place a route
nobody chose — on this ladder, a paid one. Rungs behind it are the ladder continuing, which
is what a ladder is; and because it settles inside the one answer, the person is never told
to watch Telegram and then moved somewhere else.

**One exception: `tg_user`** stands in front of the rule and continues into the operator's ladder (`verification-tg-user`). Rungs an application is denied are dropped from the walk there too.

**Any other selected rung the rule does not name for that operator SHALL be carried alone.** The
owner's decision of 21.09.2026. The offer has already stated that this rung can prove it
will carry this number, and the rule is a statement about an operator's traffic rather than
about a verification whose route a consumer chose by hand — so the choice is honoured, and
the rule contributes only the continuation, which in that case is none.

**The route SHALL be claimed before anything is spent, and the rung that carried SHALL then
replace the claim.** The claim is what makes two simultaneous selections unable to both buy
the same code, so it cannot wait until after the vendor has been paid; and a claim left
standing would leave the verification naming a rung that declined it, which is the defect
this capability names by hand — an application told to expect a Telegram message for a person
the Gateway declined puts the wrong instruction on the screen. A verification that has stopped
being open SHALL NOT be moved at all: on a paid rung that is money spent on a verification
nobody is waiting for any more, and it SHALL be reported rather than recorded as a delivery.

**A gate's refusal SHALL end the verification with that reason and SHALL be answered as a
refusal.** Nothing was contacted and nothing was charged, so no rung SHALL be recorded — a
row saying otherwise would put a refusal of ours into the count of what the vendors did. But
the route was claimed before the walk, so a verification left open after a refusal is a route
claimed with nothing placed: the same defect, one door further in. It is emphatically not a
vendor failure and SHALL NOT be reported as one.

**The gateway's own bookkeeping SHALL NOT count as vendor spend.** The spend ceiling and the
per-number limits count every recorded rung on a paid route whatever its outcome —
deliberately, because an ability check that never answered may have been charged without our
learning its `request_id`. A second row written for the gateway's own convenience is
therefore money: it halves both ceilings for the one rung that actually spends, and, being a
paid attempt aged zero seconds against a minimum gap of fifteen, it refuses the very
selection that wrote it while looking exactly like a gate doing its job.

🔴 **The per-number limits SHALL be decided and taken in one act, not read and then acted
on.** Today the gate asks what this number has already spent, and the row recording *this*
attempt is written only after every gate has passed — so two selections for one number that
arrive together both read an empty history, both are allowed, and both reach a vendor inside a
gap the gateway promised would be fifteen seconds. The claim on the route does not close this:
it is keyed on the verification, and these are two verifications, which this capability
explicitly permits for one number. The cost is not one extra call — it is the vendor holding
the number for ten hours, which is the outcome the whole limit exists to prevent and the one
thing nothing we do afterwards shortens.

The shape SHALL be the one this capability already uses where two requests can arrive
together: **a single conditional operation that both decides and records**, the way confirming
a code and consuming an attempt are each decided by one conditional update. It SHALL NOT be a
row written earlier and then read by the same gate — that is the gateway's own bookkeeping
counted as vendor spend, forbidden immediately above, and it would refuse the very selection
that wrote it.

**A walk's own rungs SHALL NOT count against that walk.** A ladder claims its second paid rung
while the first one's row is zero seconds old, so a count that read its own walk would refuse
the ladder the right to advance at all — the same defect the paragraph above forbids, one level
deeper. Every *other* request still counts them, which is what this requirement asks for: what
the vendor counts is an authorisation placed, and one verification places more than one.

**The one bound SHALL be handed to each rung as what is left of it, and each carrier SHALL
hold it as a deadline rather than as a duration.** A rung that calls its vendor more than once
SHALL give the second call what is left of the bound, not the whole of what it was handed:
handing the same number to both is how one rung spends the ladder's budget twice, and the
phrase "applies the bound to its own vendor calls" is satisfied by exactly that wrong
implementation — which is why it no longer says so. 🔴 Two carriers once disagreed on this point, and such a disagreement is invisible to every guard that only asks whether
the bound reached the vendor. The ladder does not abandon a rung by force, and that is
deliberate: cancelling a carrier between a confirmed ability check and the record of its
`request_id` would leave a fee nobody can attribute. The guarantee therefore rests on the
carriers, and a carrier that omits the bound SHALL NOT silently fall back on a vendor
method's own default — which on this vendor is five seconds for the check and ten for the
send, fifteen against a bound that may be one.

#### Scenario: The rung the consumer chose is actually placed
- **WHEN** a consumer selects the Telegram rung for a subscriber the Gateway will confirm
- **THEN** the vendor is asked and the code is sent, and the answer names that rung as the method

#### Scenario: The rung that carried is not the rung that was chosen
- **WHEN** the Gateway declines the subscriber and the next rung of the rule carries the verification
- **THEN** the answer and the stored verification both name the rung that carried, not the one selected

#### Scenario: A rung the rule does not name for this operator
- **WHEN** a consumer selects the Telegram rung for a subscriber the rule routes to the modem
- **THEN** that rung is carried alone, and the route the rule named is not attempted

#### Scenario: The ladder does not reach behind the consumer's choice
- **WHEN** the rule names a dearer rung ahead of the one the consumer selected
- **THEN** the dearer rung is not attempted at all

#### Scenario: A gate refuses before any rung
- **WHEN** the application holds no entitlement to spend and a paid rung is selected
- **THEN** the selection is refused with that reason, no vendor is contacted, no rung is recorded, and the verification is ended rather than left open

#### Scenario: One attempt is counted once
- **WHEN** a paid rung is selected and attempted once
- **THEN** the spend ceiling and the subscriber's own allowance each count it once

#### Scenario: The bound reaches the vendor
- **WHEN** the ladder's bound is narrower than the vendor methods' own defaults
- **THEN** both vendor calls are made under the bound rather than under those defaults

#### Scenario: A verification that ended while the vendor was being asked
- **WHEN** a rung carries a verification that has since stopped being open
- **THEN** the verification is not re-pointed at that rung, and the discrepancy is reported

### Requirement: An open verification ends by itself, and its end is announced

A periodic sweep SHALL move open verifications past their deadline to expired, and the owning
application SHALL be notified once per verification when that happens. Every writer of a
verification's state SHALL notify, and a test SHALL enumerate those writers and fail when one
of them does not.

An expiry computed only when somebody next asks never fires for the case that matters: the
person who never got the call has no reason to come back with a code, so nothing triggers the
lazy check, and the application holds a session open forever waiting for an answer that will
not be computed. The gateway resolved exactly this for messages with a sweep and a
notification per row, and `delivery-dispatch` already carries the enumerating test as a
standing requirement.

#### Scenario: Nobody ever comes back with a code
- **WHEN** a verification passes its deadline with no check attempted
- **THEN** the sweep expires it and the application is notified once

### Requirement: A verification whose route stops working ends with a named reason

An open verification **on the rung the subscriber is the one to act on** — the `sms_in`
rung — whose selected route has lost the precondition it was offered on SHALL be
**terminated with that reason and the application notified**, rather than left to reach its
deadline and be reported as expired. A verification still open on a rung this build no longer
knows ends the same way.

The norm on preconditions stands at the offer; the proof decays afterwards. The gap is not
small: a verification's default lifetime is five minutes, while one recovery of this modem is
bounded at three hundred seconds of gate-closed time plus a thirty-second settle, and the hard
rung of the escalation exits the process outright. A recovery can therefore consume a
verification's whole window, and "expired" told to a person who could not be heard is the
gateway reporting the one thing that did not happen.

🔴 **On a rung this gateway places, the precondition SHALL NOT be re-proved once the rung has
been selected.** The owner's decision of 23.09.2026. On `sms_in` the event is still ahead — the
person has yet to text — so the precondition has to hold for the whole window. On
`tg_gateway`, `flash_call`, `sms_out` and `tg_user` the selection **is** the placement: the
ladder is walked inside it, the rung is contacted and, where it costs money, billed, and by the
time any sweep could look the person may already have heard the call or read the code. Asking
again whether that rung *could* be placed answers a question nothing is waiting on, and
answering "no" destroys a verification that is already paid for — so withdrawing a credential
mid-window SHALL NOT be read as the route having failed. The boundary between the two kinds
SHALL be the one the gateway already keeps for deciding what it places
(`placement.PLACED_HERE`) rather than a second list maintained beside it: two lists of rung
names drift apart silently, and this one drifts into money.

The reason the sweep writes names the route and the precondition it lost
(`the sms_in route lost the precondition it was offered on`). It does not name an outage.

The sweep SHALL ask the selected rung's own precondition and nothing else. It is not an offer:
that `sms_in` is left out of an offer whenever an earlier rung proves itself is a matter of
price, so a cheaper rung coming back SHALL NOT end an open verification.

Every writer of a verification's terminal state SHALL notify, on this path as on expiry.
Messages that arrive while the link is down accumulate in modem memory and are reconciled by a
scan when it returns.

[normative · `_end_verifications_whose_route_died` filters by `placement.places_here`; `PLACED_HERE` in app/verification/placement.py; guarded by tests/test_the_sweep_narrowing_is_not_orphaned.py and tests/test_verification_outcome_reaches_the_app.py — read 28.11.2026]

#### Scenario: The route dies under an open verification the subscriber has yet to act on
- **WHEN** an open `sms_in` verification's route loses the precondition it was offered on
- **THEN** the verification ends with that reason and the application is notified, rather than expiring silently

#### Scenario: A cheaper rung comes back under an open verification
- **WHEN** the modem regains transmission while an `sms_in` verification is open and reception never failed
- **THEN** the verification stays open

#### Scenario: A credential is withdrawn while a paid rung is in flight
- **WHEN** the credential behind an already-selected `tg_gateway` or `flash_call` verification is changed or cleared
- **THEN** that verification is left alone, because the call was placed and the code sent before the credential went away

#### Scenario: The boundary is the one the gateway already keeps
- **WHEN** a rung moves into or out of the set of rungs this gateway places
- **THEN** what the sweep re-proves moves with it, because the sweep reads that set rather than a list of its own

### Requirement: The text of an SMS-carried verification comes from the application's own template, and there is no default

Where a verification is carried on the `sms_out` route, its text SHALL be composed from a
template configured **per application**, in the manner `delivery-dispatch` already configures a
dispatch route per application. A request from an application that has no template SHALL be
refused, with a reason naming the missing template, at the moment the request is accepted
rather than when the message is composed.

There SHALL be no built-in default text, and the gateway SHALL NOT compose wording of its own.
This is the owner's decision of 18.09.2026, and the reason is that a default is a wording
decision taken silently on behalf of applications that do not share a voice: `sp_app` sends
`SokolParking: ####` and nothing else — 446 of 448 messages since 01.08 — while the others are
free text under other names. A person reading a code signed by something they do not recognise
treats it as the fraud it resembles.

🔴 **On the `tg_gateway` rung that argument is inherited and cannot be answered, and the spec
SHALL say so rather than imply otherwise.** `sendVerificationMessage` accepts no body: the
subscriber is shown the vendor's own wording from the vendor's own sender — observed
18.09.2026 as *"Your code is 1173"* from "Verification Codes", with no branding of ours. The
one documented lever is `sender_username`, and it is not a display name of our choosing: the
vendor requires *a verified channel owned by the same account that owns the Gateway API token*.
The setting exists and reaches the vendor (`tg_gateway_sender_username`, blank by default), so
obtaining such a channel is one save away and is the owner's to obtain; until then the rung
carries an unbranded code and this is accepted rather than unnoticed.

⚠️ **Whether that text is always English or follows the recipient's Telegram language is NOT
established, and SHALL NOT be assumed in either direction.** Every probe of it is a paid
message to a real person, so it is observed for free at the first production verification on
this rung and not before. The gateway SHALL NOT describe the rung to an application as
carrying wording in the person's language while this is unknown.

Refusing at accept rather than at compose matters for money as much as for tidiness: by compose
time the request has passed the entitlement and the ceiling, and on a ladder it may already have
bought a rung. A missing template is knowable before any of that.

A template SHALL be validated when it is saved: it SHALL carry exactly one of `{code}` or `{code_words}`, and a template carrying none, carrying one twice, carrying both, or carrying an unknown placeholder SHALL be refused at save time. A template that silently drops the code sends a person a message with
nothing in it to type.

Two entries for one pair of application and rung SHALL be refused at save time (the pair is described in `verification-tg-user`). Which of the two wins
would otherwise be decided by the order of the list, invisibly — the same argument the routing
rule makes about two spellings of one operator.

A stored value that cannot be read SHALL NOT be read as an absence of templates. Absent refuses
the application, which is loud and recoverable; read as empty, the gateway would compose around
whatever an empty string means to the compose step, and a person would receive a message with
nothing in it to type. The unreadable case SHALL raise an operator alert and SHALL refuse.

Composing SHALL substitute the code and SHALL NOT interpret the rest of the template. A
template is operator-supplied text, and a formatter would read every brace in it as a field —
`{0}` reaches into the arguments and `{a.b}` into attributes — so a wording typo would become a
failed send at the moment a person is waiting for a code.

Templates govern the rungs that carry a code inside our words, `sms_out` and `tg_user`. `tg_gateway` has no message body to supply —
`sendVerificationMessage` takes a `code` and no text — and `flash_call` carries no text at all, so an
application without a template SHALL still be served by those rungs. The refusal follows the
rung, not the application.

**The refusal at accept SHALL be keyed on the rungs this verification has left, and SHALL
NOT be keyed on the routing rule.** A verification is refused at accept when no rung still
available to it can carry a code without wording of ours, and the application has none —
because then the code could never be written down, whichever rung the consumer picks.

⚠️ **This narrows what this requirement said until 21.09.2026**, which was that a
verification is refused when its operator is *routed* `sms_out`. Read that way it refuses
requests the gateway can in fact fulfil, and the reason is the owner's decision of the same
day that a rung the rule does not name is still carried alone: a consumer offered the
Telegram rung may pick it for a number the rule sends to the modem, and be carried with no
text of ours anywhere. Refusing that at accept is the same requirement's other half — "SHALL
NOT accept a request it already knows it cannot fulfil" — read backwards into a request it
can.

#### Scenario: An application with no template asks for an SMS-carried verification
- **WHEN** a verification is requested by an application with no template, and every rung still available for that number carries a code only inside wording of ours
- **THEN** it is refused at accept with a reason naming the missing template, no verification is opened and no message is composed

#### Scenario: The same application while a rung that needs no wording is still available
- **WHEN** the same application requests a verification and a paid rung, or a rung on which the subscriber reaches the gateway, is still available for that number
- **THEN** the absence of a template does not refuse it, because neither the paid rungs nor the inbound ones carry text of ours — even where the routing rule sends that operator to the modem

#### Scenario: A template that would drop the code
- **WHEN** a template with no code placeholder is saved
- **THEN** the save is refused with that reason

#### Scenario: One pair with two templates
- **WHEN** a list naming the same application and rung twice is saved
- **THEN** the save is refused, because which of the two wins would be decided by the order of the list

#### Scenario: The stored templates cannot be read
- **WHEN** the stored setting is not a readable list of templates
- **THEN** an operator alert is raised and every application is refused an `sms_out`-carried code, rather than the setting being read as no templates at all

### Requirement: A verification carried by the modem takes that message's outcome

A verification on the `sms_out` route SHALL own the message it creates: the message SHALL be
marked as belonging to a verification, and its status changes SHALL NOT be pushed to the
application as message statuses. The verification's own outcome SHALL be derived from them —
`sent` leaves it open, `failed` or `expired` fails it with that reason and notifies the
application under the verification's id.

The call route has this: `call_status: 0` fails the verification and the application is told.
The modem route, which carries every operator the rule does not move to the paid routes, has no such
rule — and the modem has a dozen ways to fail that are already named and handled. Without
this, a code the network has already refused to carry leaves the person waiting at the barrier
until a deadline, and the application learns nothing until then. It also closes the hole in the
other direction: the live rule that every status writer notifies would otherwise push a raw
message id to an application that only ever asked for a verification.

**The rung SHALL be honoured for the whole life of the message, and not only at the moment it
was placed.** The ladder reads the rule when it places; the sender reads it again when it
sends; and between those two reads lie a queue, a retry backoff and — after a restart — the
resume path. An operator moved wholly onto the paid rungs during an outage is exactly the
change an owner makes inside that window, and every code already queued for them then belongs
to an operator the rule routes to `flash_call`. The sender SHALL carry it regardless. Refusing
it there would fail a code for a rule that changed after the person was told to expect it —
naming a paid rung in the reason, on a message the modem was perfectly able to carry, and
spending the verification's one placement to say so. Ordinary text for that operator SHALL
still be refused, which is what makes this a carve-out for the ladder's decision rather than a
hole in the rule.

#### Scenario: The SMS carrying a code fails
- **WHEN** the message carrying a verification's code is failed or expired by the sender
- **THEN** the verification fails with that reason and the application is notified under the verification's id

#### Scenario: A verification's message does not notify as a message
- **WHEN** the status of a message belonging to a verification changes
- **THEN** no message-status push is sent for it; the verification's own notification carries the outcome

#### Scenario: The rule moves out from under a code already placed
- **WHEN** the routing rule is re-pointed away from the modem after the ladder placed a verification's message on it
- **THEN** the sender carries that message regardless, while ordinary text for the same operator is still refused
