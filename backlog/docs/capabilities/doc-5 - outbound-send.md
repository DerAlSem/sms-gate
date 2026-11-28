---
id: doc-5
title: outbound-send
type: specification
created_date: '2026-09-25T11:58:00Z'
updated_date: '2026-11-28T12:31:31Z'
---
# outbound-send Specification

## Purpose

The path an outbound SMS travels: `POST /sms/send` → in-memory queue → the sender loop →
AT/PDU transport → the `messages` status a consuming app polls or receives by webhook.

`delivery-dispatch` owns *how* a status change reaches the owning app; this seam owns
*which* status a message ends up in and *when*.

**Adoption note.** Reverse-engineered from code on 2026-07-24 at `1c95cad` (`adopt-code`),
then promoted with the operator. Changes `add-send-retries`, `add-send-failure-recovery` and
`hold-sends-while-unregistered` archived into it the same day. Every requirement carries a status tag: only `normative`
is binding and swept. `descriptive` records what the code does today without endorsing it;
`unbacked` marks an accepted gap with no code behind it yet.
## Requirements
### Requirement: A send request is accepted synchronously and queued

`POST /sms/send` SHALL reject a blacklisted destination with HTTP 422 and body
`{"error": "number_blacklisted", "phone": <phone>}` without persisting a message.

Otherwise it SHALL persist the message in status `pending`, return its id immediately,
and hand it to the modem queue for asynchronous sending. Acceptance SHALL NOT wait for
the modem.

[normative · evidence: app/api/router.py:15-30, app/db/queries.py:32-41 · conf: high]

#### Scenario: A send is accepted
- **WHEN** an app POSTs a send for a number that is not blacklisted
- **THEN** the response is `{"id": <id>, "status": "pending"}` before the modem is touched

#### Scenario: A send targets a blacklisted number
- **WHEN** an app POSTs a send for a blacklisted number
- **THEN** the response is HTTP 422 with `error: number_blacklisted` and no message row is created

### Requirement: A message too long for the configured part budget is rejected without touching the modem

The sender SHALL encode the text to SMS-SUBMIT PDUs and, when the result needs more parts
than the `max_sms_parts` setting, SHALL mark the message `failed` with an error naming
both counts, notify the owning app, and raise an operator alert — without issuing any AT
command.

[normative · evidence: app/modem/manager.py:109-121 · conf: high]

#### Scenario: A message exceeds the part budget
- **WHEN** a text encodes to 5 parts and `max_sms_parts` is 4
- **THEN** the message is `failed` with `message too long: 5 parts > max 4` and no `AT+CMGS` is sent

### Requirement: A message becomes `sent` when its first part is accepted by the modem

Parts SHALL be transmitted sequentially within one serial session. Each part's `+CMGS`
reference SHALL be recorded before the next part is transmitted, and the message SHALL
move to `sent` on the first part's reference.

Each part recorded from this change onward SHALL record the time its own `+CMGS` reference
was received. The message's `sent_at` dates the message and is set once, on the first part;
a later segment is not that time.

Parts that predate this rule SHALL carry the message's `sent_at`, because a per-segment
submit time was never recorded and cannot be recovered. The approximation can only make a
later segment look older than it was, never newer, and a part that looks too old is kept by
the unknown-and-late rules rather than dropped by them.

[normative · evidence: app/modem/manager.py (`on_part_sent`, and the conflict that is logged without failing the message), app/db/queries.py (plain INSERT, each part's own `sent_at`), app/db/migrate.py (the base DDL), app/db/migrate.py (the rebuild, its guard and the backfill) · conf: high]

#### Scenario: A two-part message is transmitted
- **WHEN** part 1 of a two-part message receives `+CMGS: 10`
- **THEN** the message is `sent` and part 1 is recorded before part 2 is transmitted

#### Scenario: A reference is reused by a later message
- **WHEN** a part is recorded under a reference some earlier message also used
- **THEN** both part records exist afterwards, each against its own message, and the earlier one keeps its status

#### Scenario: The second segment carries its own time
- **WHEN** part 2 of a message is accepted a minute after part 1
- **THEN** part 2's recorded time is when part 2 was accepted, not the message's `sent_at`

#### Scenario: A part carried over from before the rule
- **WHEN** an existing part record is carried forward
- **THEN** it holds its message's `sent_at`, and that value is treated as a submit time like any other

### Requirement: A message identity survives every automatic delivery attempt

The id returned by `POST /sms/send` SHALL identify one delivery intent for its whole
life. Automatic re-attempts SHALL reuse that id and SHALL NOT create additional rows —
an app that polls `GET /sms/{id}` or receives a webhook always looks at the same message.

Creating a new message linked by `resent_from` SHALL remain reserved for the operator's
explicit admin resend, which is a decision taken *after* a message has finally failed.

[normative · evidence: app/modem/manager.py:139-171, app/db/queries.py:108-152,
app/admin/router.py:196-233 · conf: high · resolves U3]

#### Scenario: An automatic attempt follows a transient failure
- **WHEN** the gateway re-attempts a message after a transient failure
- **THEN** `GET /sms/{id}` for the original id reflects the outcome and no new row exists

### Requirement: A failed read leaves the port usable for the next command

A read that ends without its expected terminator SHALL drain the port until it goes quiet
before raising, so a late reply is never handed to the next command.

A send that fails SHALL cancel any pending `> ` prompt with ESC before issuing further
commands, because a modem left at the prompt consumes subsequent writes as message text.

Restoring the text-mode default after a send SHALL be best-effort and SHALL NOT replace
the error that caused the send to fail.

[normative · evidence: app/modem/at_commands.py:60-113, 124-180 · conf: high]

#### Scenario: A reply arrives after its read gave up
- **WHEN** `AT+CSQ` times out and its reply lands afterwards
- **THEN** the next command reads its own reply, not the stale one

#### Scenario: A send times out at the prompt
- **WHEN** the modem never emits `> ` after `AT+CMGS`
- **THEN** ESC is written before the mode restore, and the caller sees the original timeout error

### Requirement: A message is `delivered` only when every part is reported delivered

On a positive `+CDS` the part SHALL be marked delivered, and the message SHALL move to
`delivered` only once no part is outstanding. On a negative `+CDS` the message SHALL move
to `failed` carrying the decoded TP-status, and a permanent status SHALL count toward the
destination's blacklist threshold — **except where attribution chose that part by recency
alone**, because blocking a destination is irreversible in practice and may not rest on a
tiebreak.

Only TP-status `0` is a positive report; every other status is negative, the temporary ones
(`0x20–0x3F` and `0x60–0x7F`) included. A temporary status fails the message at once and
SHALL NOT count toward the blacklist threshold, which only `0x40–0x5F` does. The failed
message is no longer eligible for attribution, so a later report does not change it.

This holds while reports are still expected. It SHALL NOT survive the timeout: a network
that reports one segment of a multipart message and no more would otherwise leave every
such message outstanding for ever, and the sweep would call a delivery a failure.

Both writes SHALL address the part by its message and segment — the part attribution chose —
and SHALL NOT address parts by the reference they share.

A message with no part records at all SHALL NOT be treated as having every part delivered:
"nothing is outstanding" and "nothing is known" are different answers, and only the first is
a delivery.

[normative · evidence: app/db/queries.py (both writes address `(message_id, seq)`), app/db/queries.py (no part rows is not a delivery), app/modem/manager.py (`_apply_report`) · conf: high]

#### Scenario: One part of two is reported delivered
- **WHEN** part 1 is reported delivered and part 2 is outstanding
- **THEN** the message stays `sent`

#### Scenario: The remaining reports never come
- **WHEN** the timeout is reached with at least one part confirmed and none failed
- **THEN** the message is `delivered`, not `expired`

#### Scenario: Another message's part shares the reference
- **WHEN** a report is attributed to one part and another message's part carries the same reference
- **THEN** only the attributed part changes status

#### Scenario: A message has no part records
- **WHEN** `message_parts_all_delivered` is asked about a message with no part rows
- **THEN** the answer is that parts are outstanding, not that all are delivered

#### Scenario: A temporary status
- **WHEN** a report carries a temporary TP-status, such as `0x24` or `0x63`
- **THEN** the message becomes `failed` carrying the decoded status, and the destination's failure count is not incremented

#### Scenario: A late negative report after expiry
- **WHEN** a message swept to `expired` receives a negative report inside the window
- **THEN** it becomes `failed`, its app is notified after the `expired` notification, and a permanent status counts toward the destination's blacklist — unless that part was chosen by recency alone

### Requirement: A delivery report in PDU mode is read as the same report

`AT+CMGF` is global to the modem, so a report that arrives while a send or a read holds it
at 0 comes as two lines: `+CDS: <length>`, then the SMS-STATUS-REPORT PDU in hex. The
reader SHALL join the two and produce the same delivery report as the text form, so that
attribution and the ledger cannot tell them apart. The PDU line SHALL NOT reach "Unhandled
URC".

A header whose PDU does not come (none within a few seconds, a second header, or the
link is lost) or whose PDU does not read (not a STATUS-REPORT, truncated, length
disagrees with the header) SHALL be recorded `unparsable` and logged at ERROR. The loop
SHALL NOT wait on it indefinitely, and the line that followed SHALL still be handled.

#### Scenario: A PDU report arrives
- **WHEN** `+CDS: 25` is followed by a STATUS-REPORT PDU for a sent message
- **THEN** the message is attributed and marked delivered, and one `attributed` record is written

#### Scenario: The PDU never comes
- **WHEN** `+CDS: 25` is followed by no PDU within the wait
- **THEN** an `unparsable` record and an ERROR are written

#### Scenario: Another URC falls between the two lines
- **WHEN** `+CDS: 25`, another unsolicited line, then the PDU arrive
- **THEN** that line is handled and the report is attributed as usual

### Requirement: A `sent` message with no delivery report expires

A sweep SHALL run every 60 seconds and move every message that has been `sent` longer
than `delivery_timeout_seconds` to `expired`, notifying the owning app per message. The
timeout SHALL be re-read each sweep so a settings change applies without a restart.

A message SHALL expire only when **nothing** about it was confirmed. Where at least one
part was reported delivered and none was reported failed, the sweep SHALL complete it as
`delivered` instead — the network said it handed over part of the message and never said
otherwise about the rest, which is evidence of delivery rather than of its absence. Absence
of *any* report remains absence of evidence, and still expires.

The evidence SHALL be evidence about *that* message. A message SHALL NOT be completed as
`delivered` on the strength of a part record no report attributed to that message ever set —
otherwise a single misattributed positive report manufactures a delivery for a message no
report ever named, and the record states that the gateway concluded it.

A message completed this way SHALL be distinguishable afterwards from one whose every part
was confirmed. "We were told" and "we concluded" are different facts, and an operator
diagnosing a complaint needs to know which one they are reading.

[normative · evidence: app/db/queries.py (`complete_partly_reported_messages`, now fed only by parts a report attributed to that message), app/db/queries.py (`expire_stale_messages`), app/modem/manager.py (the sweep, and the ledger prune on it) · conf: high]

#### Scenario: No report arrives in time
- **WHEN** a message has been `sent` for longer than the configured timeout and no part was ever confirmed
- **THEN** it becomes `expired` and its app is notified once

#### Scenario: Some parts were confirmed and the rest never were
- **WHEN** the timeout is reached, one part of two is confirmed delivered, and neither is failed
- **THEN** the message becomes `delivered`, its app is notified once, and the record shows the status was inferred rather than reported

#### Scenario: A part was reported failed
- **WHEN** a part has been reported failed
- **THEN** the timeout does not turn the message into a delivery

#### Scenario: The confirmation belongs to another message
- **WHEN** the timeout is reached for a message whose parts no report was attributed to
- **THEN** it expires, and is not completed as `delivered`

### Requirement: The modem recovery ladder escalates and is rate-limited

The watchdog SHALL poll registration every 60 seconds, SHALL soft-recover
(`CFUN=4→1`, `COPS=0`) after 3 consecutive failures, and SHALL escalate to a hard reset
plus service exit, gated to at most one hard reset per 30 minutes.

A poll that could not be completed SHALL count as a failed poll rather than as no poll at
all. The watchdog acts on doubt, and an exception is a stronger form of doubt than a
negative answer; a poll whose failure is discarded leaves the ladder standing still for as
long as the fault lasts.

A remedy the gateway could not carry out SHALL be recorded as attempted and SHALL NOT stop
the ladder. Escalation must not depend on the modem cooperating with its own recovery: if
an unperformable remedy aborts the step, escalation halts at exactly the fault that most
needs it.

The ladder's rungs SHALL name escalation levels, and the remedy at each level SHALL be
chosen by the cause. Losing the link is a distinct cause from a failed registration, with
its own remedies — no rung of it issues AT commands, because none can reach the modem.

The number of failed observations required before acting SHALL belong to the cause. Three
consecutive polls exist to avoid reacting to one unlucky registration sample; a port that
cannot be written is not a sample, and waiting three minutes to act on it buys nothing. A
lost link SHALL be acted upon on the first observation.

[normative · evidence: app/modem/health.py:decide, app/modem/manager.py:_watchdog_step,
watchdog_loop, _recover · conf: high]

#### Scenario: Registration keeps failing
- **WHEN** three consecutive registration polls fail
- **THEN** a soft recovery runs before any hard reset is considered

#### Scenario: The registration poll raises instead of answering
- **WHEN** the poll cannot be completed at all
- **THEN** it counts as a failed poll and the ladder advances

#### Scenario: A recovery remedy cannot be carried out
- **WHEN** a remedy's AT commands cannot reach the modem
- **THEN** it counts as attempted and the ladder continues to its next level

#### Scenario: The link is lost rather than the registration
- **WHEN** the watchdog finds the link to the modem gone
- **THEN** it acts on the first observation, on the remedies belonging to a lost link, rather than spending the registration ladder on it

### Requirement: A send failure is classified by phase before it is classified by text

The gateway SHALL treat a failure as un-retryable whenever message bytes had already
been written to the modem when it occurred, regardless of the error text. The failing
exchange SHALL carry that fact to the caller; the caller SHALL NOT infer it from the
error text, which is identical either side of the write.

Among failures that occurred before any message byte was written, a failure SHALL be
permanent when retrying it cannot change the outcome: a message over the `max_sms_parts`
budget; `+CMS` 1, 21, 28, 50, 69 or 96; `+CMS` 301-305, 321 or 330; `+CMS` 310, 311 or
313 and the `+CME` codes for the same conditions, 10, 11 and 13.

Every other pre-transmission failure SHALL be treated as transient, and an unrecognised
failure SHALL default to transient.

This classification SHALL be independent of the TP-status classification applied to
delivery reports.

[normative · evidence: app/modem/errors.py, app/modem/at_commands.py:14-26, 158-183 · conf: high]

#### Scenario: The modem goes silent after the PDU was written
- **WHEN** a send fails with `no response from modem (timeout)` after the PDU and its Ctrl-Z were written
- **THEN** the failure is un-retryable, because the SMSC may hold the message

#### Scenario: An unlisted code arrives
- **WHEN** a pre-transmission send fails with a `+CMS` code that is in no classification list
- **THEN** the failure is transient

### Requirement: Transient send failures are retried before the message is failed

A transient failure on a message that has not been transmitted SHALL schedule another
attempt instead of failing the message. The message SHALL stay `pending`, SHALL keep its
id, and SHALL NOT produce a `failed` webhook for that attempt.

The number of attempts SHALL be one more than the number of delays configured in
`send_retry_backoff`, and the n-th retry SHALL be scheduled for the n-th delay after the
failure. An empty `send_retry_backoff` SHALL disable retrying. The setting SHALL be
re-read per use so a change applies without a restart.

A message SHALL become `failed` — notifying the owning app and alerting the operator,
naming the last error and how many attempts it took — when the failure is not retryable
or the attempts are exhausted.

[normative · evidence: app/modem/manager.py:173-215, app/settings_store.py · conf: high]

#### Scenario: A transient failure with budget left
- **WHEN** the first attempt fails with a prompt timeout and `send_retry_backoff` is `30,120,300`
- **THEN** the message stays `pending`, no `failed` webhook is emitted, and another attempt is scheduled 30 seconds later

#### Scenario: The budget is exhausted
- **WHEN** the fourth attempt fails and `send_retry_backoff` is `30,120,300`
- **THEN** the message becomes `failed`, its app is notified once, and the alert names four attempts

### Requirement: A message is never transmitted twice

An attempt SHALL be recorded, and the message's schedule cleared, before any byte of it
is written to the modem. A message with no schedule SHALL NOT be re-queued.

Consequently a message whose attempt did not conclude — because the process was killed,
the modem was hard-reset, or the code raised between transmission and the status write —
SHALL never be automatically re-attempted. Recovering such a message SHALL require an
operator.

Independently, once any part of a message has been accepted by the modem, a later failure
SHALL fail the message immediately whatever its classification, because re-sending would
deliver an already-transmitted part a second time and reuse its concatenation reference.

The record of whether message bytes reached the modem SHALL be carried by every failure
that can occur after they were written, however that failure is classified. This fact is
what the rule above is decided on, and a failure class that cannot carry it would report
a transmitted message as untransmitted — turning a rule that exists to prevent a duplicate
SMS into the thing that causes one.

A remedial action taken while a failure is on its way to the caller SHALL NOT replace it.
Restoring modem state after a failed send is best-effort, and if it fails in turn it would
substitute its own error for the original — discarding both the reason the send failed and
the record of whether the message was written.

[normative · evidence: app/db/queries.py:begin_message_attempt,
app/modem/at_commands.py:send_sms_pdu, app/modem/manager.py:_send_one · conf: high]

#### Scenario: The process dies mid-send
- **WHEN** the service is killed after a message's PDU was written and before its status was updated
- **THEN** the message is not re-queued after the restart, and is swept to `failed` once past its deadline

#### Scenario: The second part of a two-part message fails
- **WHEN** part 1 is accepted and part 2 fails with a timeout
- **THEN** the message becomes `failed` at once and no retry is scheduled

#### Scenario: The link is lost after the message was written
- **WHEN** the link to the modem is lost after a message's PDU and Ctrl-Z were written
- **THEN** the failure reports that the message was written, and the message is failed rather than retried

#### Scenario: Restoring modem state fails after a failed send
- **WHEN** the attempt to restore the modem's default mode itself fails against a lost link
- **THEN** the caller still receives the original failure, still carrying whether the message was written

### Requirement: Retries are scheduled and never block other messages

A message awaiting a retry SHALL leave the send queue.

A scheduler SHALL re-queue messages whose scheduled time has passed, and SHALL NOT
re-queue a message the sender already holds queued or in flight, nor one whose
destination has been blacklisted since acceptance — such a message SHALL be failed.

Each scheduler pass SHALL be bounded in batch size and SHALL NOT re-queue a message older
than the retry deadline. A pass that raises SHALL be logged and SHALL NOT stop the
scheduler.

[normative · evidence: app/modem/manager.py:217-250, app/db/queries.py:155-203 · conf: high]

#### Scenario: The destination is blacklisted mid-ladder
- **WHEN** a message is due for a retry and its number has been blacklisted since acceptance
- **THEN** the message is failed rather than re-queued

#### Scenario: A scheduler pass fails
- **WHEN** a scheduler pass raises a database error
- **THEN** the failure is logged and the next pass still runs

### Requirement: A message may not stay `pending` indefinitely

A message SHALL be failed, and its owning app notified, once it has been `pending` longer
than the retry deadline — the sum of the configured backoff delays plus a margin for a
slow final attempt.

[normative · evidence: app/modem/manager.py:226-236, app/db/queries.py:184-203 · conf: high]

#### Scenario: A message outlives its budget
- **WHEN** a message has been `pending` for longer than the retry deadline
- **THEN** it becomes `failed` and its app receives one notification

### Requirement: An unexpected error does not stop the sender

The sender SHALL survive any error while sending a message, not only a failed AT
exchange: the message SHALL be failed, the error logged with a traceback, and the loop
SHALL continue. Whatever the outcome, the sender SHALL release its claim on the message.

Losing the link to the modem SHALL be the one exception to failing the message, and only
when no byte of that message has been written and no part of it has been accepted. Such a
message was never offered to the modem, so failing it would spend its whole retry budget at
zero attempts on a moment when transmission was impossible, and would tell the owning app
the message had finally failed.

In every other case — bytes written, or any part already accepted — the
never-transmitted-twice rule SHALL keep precedence and the message SHALL fail. A multipart
message whose first part was accepted SHALL NOT be held, because holding it schedules a
retry that would transmit that part a second time under the same concatenation reference.

[normative · evidence: app/modem/manager.py:sender_loop, _send_one · conf: high]

#### Scenario: The database errors mid-send
- **WHEN** recording a transmitted part raises a database error
- **THEN** the message is failed, the sender keeps running, and the message is no longer held

#### Scenario: The link is lost before the message is written
- **WHEN** the link to the modem is lost while a message is due and before any of its bytes are written
- **THEN** the message is held rather than failed, and no attempt is counted against it

#### Scenario: The link is lost after the PDU was written
- **WHEN** the link is lost after a message's PDU and Ctrl-Z were written
- **THEN** the message fails immediately, because the SMSC may already hold it

#### Scenario: The link is lost between the parts of a multipart message
- **WHEN** part 1 has been accepted and the link is lost before part 2 is written
- **THEN** the message fails immediately rather than being held, so part 1 is never transmitted twice

### Requirement: A message still on its way does not report an error

While a message is `pending`, the reason its last attempt failed SHALL be recorded
separately from the `error` field a consuming application reads. `error` SHALL continue
to mean "why this message finally failed".

[normative · evidence: app/db/queries.py:133-152 · conf: high]

#### Scenario: An app polls a message between attempts
- **WHEN** an app reads a message whose first attempt failed and whose retry is scheduled
- **THEN** its status is `pending` and its `error` is null

### Requirement: Queued messages survive a restart

A message accepted as `pending` and never transmitted SHALL be transmitted after a
service restart, subject to the retry deadline and to the never-transmitted-twice
requirement above.

[normative · evidence: app/db/queries.py:32-47, app/modem/manager.py:238-250 · conf: high]

#### Scenario: The service restarts before transmission
- **WHEN** a message is accepted and the service restarts before it is handed to the modem
- **THEN** the message is transmitted after the restart rather than staying `pending` forever

### Requirement: Repeated send failures are evidence the modem needs recovery

The gateway SHALL track the messages that have failed transiently since the last
successful send, and SHALL treat the modem as unhealthy when, with no send having
succeeded in between, either three *different* messages have failed transiently, or one
message has exhausted its entire retry budget on transient failures.

Attempts of a single message SHALL count once toward the three, however many it makes:
repeated failure against one destination is evidence about that destination. The
budget-exhaustion clause exists because this gateway carries around a dozen messages a
day, roughly two hours apart, so waiting for three distinct messages would take hours —
long enough to be no signal at all.

A failure counts when its error is not a permanent one, whether or not the message was
eligible for a retry — a timeout after the PDU was written is not retryable, but it is
still evidence about the modem. A permanent failure, a message rejected before any AT
command is issued, an internal error that never reached the modem, and a message failed
by the pending sweep SHALL neither count toward this nor clear it. A successful send
SHALL clear it.

An unhealthy modem in this sense SHALL make the watchdog's health check fail exactly as a
failed registration poll does, so that recovery escalates on the existing ladder — soft
recovery, then a hard reset gated to once per thirty minutes, then the service exit. No
separate recovery path SHALL be introduced.

The ladder's progress SHALL belong to the problem that earned it: when the reason the
modem is unhealthy changes between a failed registration and a send stall, the escalation
SHALL start again from the first rung. Otherwise a soft recovery performed for a
registration outage would let the next stall open with a hard reset and a service restart.

Because recovery consumes the evidence, a single stall SHALL escalate no further than one
soft recovery; reaching a hard reset SHALL require messages to fail again afterwards.

The gateway SHALL provide a setting that disables this coupling on its own, leaving
recovery driven by registration alone. A mechanism able to restart the service needs a
switch that does not also give up the rest of the watchdog.

Performing a recovery SHALL discard the tracked evidence, so escalating further requires
messages to fail again. Without this a stall declared on a quiet gateway would survive
untouched — there being nothing to send that could clear it — and drive the ladder to a
service restart on evidence already acted upon.

When the watchdog is disabled this SHALL have no effect, and the tracked evidence SHALL be
discarded.

#### Scenario: The modem answers but will not send
- **WHEN** three different messages fail transiently with no successful send between them, while every registration poll succeeds
- **THEN** the watchdog's next check fails and escalates on its own ladder

#### Scenario: One message uses up its whole ladder
- **WHEN** a single message fails transiently on all four of its attempts and no send succeeds in between
- **THEN** the modem is treated as unhealthy, because nothing has got out for the length of the budget

#### Scenario: A message fails its ladder but other sends succeed
- **WHEN** a message exhausts its attempts transiently but other messages send successfully in between
- **THEN** the modem is not treated as unhealthy — the evidence points at the destination

#### Scenario: A send succeeds between failures
- **WHEN** two messages fail transiently and the next message sends successfully
- **THEN** the evidence is discarded and no recovery is triggered

#### Scenario: The failures are permanent
- **WHEN** three different messages fail with `+CMS ERROR: 1 (unassigned number)`
- **THEN** the modem is not treated as unhealthy

#### Scenario: Nothing is sent after a recovery
- **WHEN** a stall triggers a soft recovery and no message is sent for the next hour
- **THEN** no further recovery is triggered, because the evidence was consumed

#### Scenario: A stall follows a registration outage
- **WHEN** registration failures have already caused a soft recovery, registration returns, and the sends that failed meanwhile declare a stall
- **THEN** the stall begins its own escalation rather than proceeding straight to a hard reset

#### Scenario: The coupling is switched off
- **WHEN** the stall-recovery setting is disabled and messages fail transiently
- **THEN** the health check depends on registration alone

#### Scenario: The watchdog is disabled
- **WHEN** `modem_watchdog_enabled` is false and three different messages fail transiently
- **THEN** no recovery is attempted and the evidence is discarded

### Requirement: Sending is suspended while the modem is being recovered

The gateway SHALL NOT begin transmitting a message, nor read an inbound message from the
modem, while recovery is in progress, and SHALL resume when it completes. An inbound read
issued against a switched-off radio fails and its notification is discarded, leaving the
message unread until the next restart.

Recovery SHALL NOT be considered complete when its commands return: reselecting an
operator is a request, not a completed attach. The gateway SHALL wait for the modem to
report registration, up to a bound, before resuming — sending during the reattach
produces exactly the failures the recovery was meant to stop, which would re-arm the
stall that triggered it.

A recovery that restores the modem SHALL also restore the subscription that delivers
`+CDS` and `+CMTI`. Losing it is silent and total: every message would expire and every
inbound SMS would be missed, with no health check able to notice.

A message held back this way SHALL NOT have an attempt counted against it, because it was
never offered to the modem — a recovery window SHALL cost a message time, never chances.

Recovery itself SHALL be bounded, so the suspension has a stated ceiling rather than an
open-ended one — it must first take the serial port, which a long multipart send can hold
for minutes. The sender's own wait SHALL be bounded by more than that ceiling: releasing
it during a legitimate recovery is worse than not suspending at all, because the wait was
spent as well. A gateway that tries and fails can be diagnosed; one that
silently stops trying cannot. That timeout SHALL exceed the longest legitimate closure —
a hard reset and its settling period — so the bound never releases a send into a modem
that is still rebooting.

Sending SHALL be resumed even if recovery fails, so a raised exception cannot leave the
gateway permanently unable to send.

#### Scenario: Recovery runs while messages are queued
- **WHEN** soft recovery is cycling the radio and a message is due
- **THEN** the message is not transmitted until recovery finishes, and its attempt count is unchanged

#### Scenario: The modem has not come back yet
- **WHEN** the recovery commands have returned but the modem does not yet report registration
- **THEN** sending stays suspended until it does, or until the bound elapses

#### Scenario: An inbound notification arrives during recovery
- **WHEN** an inbound message is announced while the radio is being cycled
- **THEN** it is read after recovery rather than lost

#### Scenario: Recovery raises
- **WHEN** a recovery operation raises an exception
- **THEN** sending is resumed rather than left suspended

#### Scenario: Recovery never finishes
- **WHEN** the recovery gate stays closed beyond the sender's timeout
- **THEN** the sender attempts the message rather than holding it indefinitely

### Requirement: A message is not transmitted while the modem is known to be off the network

Before transmitting, the gateway SHALL determine whether the modem is currently
registered, and SHALL hold the message back when the answer is a definitive negative.

The determination SHALL be made at send time rather than taken from the watchdog's
periodic sample: refusing to send is a decision that must not rest on information that
may be a minute old.

A held message SHALL NOT have an attempt counted against it, and SHALL be rescheduled to
be tried again shortly. Holding costs a message time, never chances — spending its retry
budget on a period when delivery was impossible would leave it finally failed having
never been transmitted at all.

A check that cannot be completed — an AT error, a timeout, an unparseable reply — SHALL
NOT hold the message. Not knowing is not a refusal, and a gateway that stops sending
whenever it cannot ask a question is worse than one that tries and reports a real failure.

A lost link SHALL NOT be read as "not knowing". It is not a question the modem failed to
answer but the absence of anything to ask, and it SHALL hold the message on the same terms
as a definitive negative. Transmitting into a port that no longer exists cannot succeed, so
the reasoning that favours trying over refusing does not apply to it.

Holding SHALL leave the message schedulable. An attempt is recorded and the message's
schedule cleared before any byte is written, and a message left with no schedule is never
re-queued by design — so a decision to hold taken after that point SHALL restore both the
attempt count and the schedule, or SHALL be taken before either is disturbed. A held
message that is neither counted nor scheduled is invisible to the scheduler and reaches its
deadline having never been offered to the modem again, which is the outcome holding exists
to prevent.

Holding SHALL remain bounded by the existing pending deadline, so a message the gateway
declines to attempt still reaches a terminal status and its application is still told.
This bound SHALL apply to a message held for a lost link exactly as it does to one held
for an unregistered modem.

[normative · evidence: app/modem/manager.py:_hold_while_unregistered,
app/db/queries.py:begin_message_attempt, app/modem/at_commands.py:registration_state · conf: high]

#### Scenario: The modem is off the network
- **WHEN** a message is due and the modem reports it is not registered
- **THEN** the message stays `pending` with its attempt count unchanged, and is tried again shortly

#### Scenario: The network comes back
- **WHEN** a message was held and the modem is registered on the next try
- **THEN** it is transmitted normally

#### Scenario: The registration check fails with an AT error
- **WHEN** the registration query times out or returns an unparseable reply while the link is usable
- **THEN** the message is attempted rather than held

#### Scenario: The registration check finds no link at all
- **WHEN** the registration query fails because the link to the modem is gone
- **THEN** the message is held with its attempt count unchanged, rather than attempted

#### Scenario: A held message remains due
- **WHEN** a message is held after its attempt was recorded and its schedule cleared
- **THEN** it is left with an attempt count and a schedule that bring it back to the sender, not stranded until its deadline

#### Scenario: The outage outlives the message
- **WHEN** the modem stays unregistered until the message is past its deadline
- **THEN** the message becomes `failed` and its application is notified, rather than being held indefinitely

#### Scenario: The link stays lost until the message expires
- **WHEN** the link cannot be restored before the held message passes its deadline
- **THEN** the message becomes `failed` and its application is notified

#### Scenario: A multipart send during an outage
- **WHEN** a two-part message is due while the modem is not registered
- **THEN** no part is transmitted, so the message cannot end up with one part delivered and no way to retry

### Requirement: An alert names only what the gateway observed

An alert raised by the recovery ladder SHALL NOT name a cause the gateway did not observe.

On 2026-09-06 every alert of a two-hour outage read `check antenna/operator` while the
modem was refusing its own SIM. Both named parties were healthy. An alert that names the
wrong cause is worse than one that names none, because it is acted on: it sent the operator
to check the two things that were working, and the fault was found only by reading a
sibling service's journal.

The text SHALL carry the observations the gateway already holds — SIM state, registration,
signal, operator. Where those observations are unavailable, the alert SHALL say so rather
than fall back to a guess.

**Gathering those observations SHALL cost no more than the observations themselves.** The
alert asks the modem only for the readings it prints. It runs while the modem is by
definition already misbehaving and it holds the command port for the whole sweep, so every
command on that path delays the alert, the recovery behind it, and any send queued behind
the lock. Running the whole diagnostic sweep — with commands this firmware refuses and one
that waits out its timeout — to print four readings is what this rule forbids.

This also decides what a new reading costs. The diagnostics page is a surface an operator
chose to open and can afford to be thorough; the alert path is not. Without the separation
every reading added to the page lengthens every future incident, and the pressure becomes to
keep the page thin — the opposite of what an operator needs when the page is the only place
a fault is visible.

**The readings the alert asks for and the readings it prints SHALL be one declaration.**
Split into two lists they drift, and the drift is silent in the worst direction: a reading
that was never asked for is rendered as unavailable, which is exactly how a modem that
failed to answer is rendered, so a gateway that stopped asking looks like a modem that
stopped answering.

This requirement is about what the alert *reports*, not about what the ladder *decides*.
The ladder's causes and remedies are unchanged: a registration failure with an unusable SIM
still walks the registration ladder, and this text does not pretend otherwise.

[normative · evidence: app/modem/diag.py (`_ALERT_READINGS`, `ALERT_KEYS`), app/modem/manager.py (`_alert_observations`, `collect_diagnostics(only=…)`) · conf: high]

#### Scenario: The ladder escalates while the modem is reachable
- **WHEN** an alert is raised for a modem that answers AT commands
- **THEN** it carries the SIM, registration, signal and operator the gateway read, and does not assert a cause those readings do not support

#### Scenario: The observations cannot be read
- **WHEN** the snapshot cannot be collected at the moment the alert is raised
- **THEN** the alert says the observations are unavailable rather than naming a likely cause

#### Scenario: The same fault persists across many escalations
- **WHEN** escalations repeat on their normal cadence with the observations unchanged
- **THEN** the operator is not sent one full snapshot every few minutes for hours

#### Scenario: An alert gathers its observations
- **WHEN** the gateway collects modem observations for an alert
- **THEN** only the readings that appear in the alert are asked of the modem

#### Scenario: A reading is added to the diagnostics page
- **WHEN** a new query is added to the sweep an operator sees
- **THEN** the alert path is not lengthened by it

#### Scenario: A reading is added to the alert
- **WHEN** a reading is added to what the alert prints
- **THEN** it is asked of the modem by the same declaration, rather than printed as unavailable

### Requirement: A link that was never established holds a message on the same terms as one that was lost

A message due while the gateway has no link at all SHALL be held, not failed, on exactly
the terms already required for a link that was lost: no attempt counted against it,
rescheduled to be tried again shortly, and bounded by the existing pending deadline.

The spec already refuses to read a lost link as "not knowing", on the reasoning that it is
not a question the modem failed to answer but the absence of anything to ask. A link that
has never come up — because the device was absent when the gateway started, or was
unplugged — is the same absence, and the same reasoning governs it. Reading it as a send
failure instead would turn a brief unplug into lost SMS, and would report `failed` to the
owning application for messages the network was never offered.

The determination SHALL be made before an attempt is claimed. A link known to be absent is
known before anything is written, so the message need never have its attempt count or
schedule disturbed and then restored.

While the gateway has no link, held messages SHALL continue to accumulate as `pending`
rather than being rejected at the API, since accepting and queueing a send has never
required the modem.

#### Scenario: A message is due with no modem attached
- **WHEN** a message becomes due while the gateway has never established a link
- **THEN** it stays `pending` with its attempt count unchanged, and is tried again shortly

#### Scenario: The modem is attached later
- **WHEN** the link is established while messages are held
- **THEN** they are transmitted without having spent any of their retry budget

#### Scenario: A held message outlives its deadline
- **WHEN** the modem is still absent when a held message reaches its pending deadline
- **THEN** it reaches a terminal status and its application is told, as any other pending message would

#### Scenario: A send is requested with no modem attached
- **WHEN** an application submits a message while the gateway has no link
- **THEN** the request is accepted and queued, as it is when the modem is present

## Resolved intent

- **U1 — When may `failed` reach the app?** Resolved 2026-07-24: only once the retry
  budget is exhausted. Retries are transparent to consumers and `delivery-dispatch` keeps
  its current status vocabulary. Motivation: GM+ reacts to `failed` by SMS-ing an operator
  (prod id 977), and a transient failure must not trigger that.
- **U2 — What is the retry budget?** Resolved 2026-07-24: at most 4 attempts, backing off
  to roughly 8 minutes total, so the observed ~3-minute deregistration window is covered
  with margin while a payment link is still fresh.
- **U3 — Does a retry keep the message id?** Resolved 2026-07-24: yes — see the message
  identity requirement above.

### Requirement: Every delivery report is recorded, and only a report about nothing wakes an operator

The gateway SHALL write a record for every `+CDS` line it reads, before or at the moment it
acts on it, and SHALL keep that record whether or not the report changed anything. Only the
raw line and the time of receipt SHALL be required in a record; every parsed field SHALL be
optional, so a line the parser cannot read is recorded too rather than becoming the one
event that leaves no trace.

A record SHALL carry the outcome of attribution, the values the window and the strict switch
held when the decision was made, and **every part whose reference matched**, each with its
own outcome — chosen, contradicted, outside the window, or superseded.

Every part sharing the reference SHALL therefore be collected **before** the window and
message-status filters are applied, and those filters SHALL be recorded as outcomes rather
than performed as a database `WHERE` clause that discards the rows unseen. A lookup that
filters first cannot name what it excluded: the record answers "nothing matched" where the
truth was "one match, too old", the question the switch is flipped on becomes unanswerable,
and — worse — a superseded report becomes indistinguishable from a report about nothing and
starts waking an operator on ordinary traffic.

Attribution SHALL end in exactly one of three outcomes, and only the last of them notifies
an operator:

- **attributed** — a part was chosen and updated;
- **superseded** — the reference matched a part whose message has already reached
  `delivered` or `failed`, or a part whose status a report has already set. This is ordinary
  network behaviour, not a fault: a multipart message completed at the timeout still
  receives its remaining reports afterwards. Recorded, silent;
- **unplaced** — no part matched, every candidate was eliminated, or the only match fell
  outside the window. Recorded **and notified**, under a toggle of its own that SHALL
  default to on, and de-duplicated on the report's reference so a wrapped counter cannot
  turn one fault into a storm.

An unplaced report is notified because every consequence of discarding one is otherwise
invisible: a message still `sent` goes on to `expired` and its application is told so, and a
negative report that is discarded also suppresses the destination's failure count and the
delivery alert that would have named it.

The reference and status a parsed report yields SHALL NOT change when further fields are
captured from the same line. The values are read by position, and a capture added ahead of
them silently shifts every later one — a failure that turns every delivery in the system
into its opposite while every test that builds a report by hand still passes.

Records SHALL be pruned on a named retention with a stated default, on a recurring schedule
that runs while the gateway is running normally — not only at startup and not on modem link
recovery, either of which leaves a gateway that stays up pruning nothing for months.

A line the parser cannot read SHALL be recorded under an outcome of its own and SHALL be
logged at error level. It is not a quiet fourth case of attribution: our own parser failing
on a line the network sent is either a wire-format change or the group-renumbering fault
above, and that fault presents as every delivery in the system turning into a failure. It
SHALL NOT be the one class of event that reaches nobody.

A report that parsed but whose handling raised SHALL be recorded as `unprocessable`,
kept apart from `unparsable` because the two say different things about what broke.

Writing a record SHALL NOT be able to undo or prevent an attribution: the status write is
the commitment, the record is the account of it, and a record that fails to write SHALL be
logged and abandoned rather than allowed to fail the report.

[normative · evidence: app/db/migrate.py (the ledger and its indexes), app/db/queries.py (record and prune), app/modem/manager.py (`_on_cds_line`, `_record_report`, `_handle_cds`), app/modem/manager.py (retention), app/modem/manager.py (pruned on the sweep), app/alerting.py (the `delivery_unplaced` event), app/settings_store.py (`notify_unplaced_reports`, default on), app/modem/parser.py (the positional capture groups the record's fields depend on) · conf: high]

#### Scenario: A report is attributed
- **WHEN** a report is applied to a part
- **THEN** a record exists naming that message and segment, and no operator notification is raised

#### Scenario: A late report for a message already completed
- **WHEN** a report arrives for a part of a message the timeout already completed as `delivered`
- **THEN** the record says superseded and names that part, no status changes, and no operator notification is raised

#### Scenario: A report about nothing
- **WHEN** no part matches a report's reference at all
- **THEN** the record carries the reference, the recipient address and the reason, and an operator notification is raised

#### Scenario: A storm of unplaced reports
- **WHEN** several unplaced reports carrying the same reference arrive inside the alert de-duplication window
- **THEN** the operator is notified once

#### Scenario: A line the parser cannot read
- **WHEN** a `+CDS` line does not match the expected shape
- **THEN** a record exists holding the raw line and the time it arrived

#### Scenario: Capturing more fields does not move the old ones
- **WHEN** the captured sample `+CDS: 6,42,"+79991234567",145,"26/04/17,12:00:01+12","26/04/17,12:00:03+12",0` is parsed
- **THEN** the reference is 42 and the status is 0, before and after the recipient address and submit timestamp are captured from the same line

#### Scenario: The record cannot be written
- **WHEN** writing a record fails
- **THEN** the attribution it describes still stands, and the failure is logged

#### Scenario: A record outlives its retention
- **WHEN** a record is older than the retention
- **THEN** it is pruned, and pruning removes no record newer than that

### Requirement: A delivery report is attributed to one part, by more than its reference

The modem's message reference SHALL NOT be the identity of a part record. A part SHALL be
addressed by its message and its segment number. Recording a part SHALL NOT change or remove
the recorded status of any part already recorded — including another segment of the same
message — and SHALL NOT silently discard the reference or submit time it was given: where a
part record for that message and segment already exists, the attempt is a fault to be
raised, not a conflict to be resolved. That fault SHALL be logged and SHALL NOT fail the
message: it can only fire after a segment the network already accepted, so failing the
message would invite an operator resend and a second delivery to the recipient.

A part is a **candidate** for a report when its reference matches, its message is `sent` or
`expired`, and its own submit time is not older than `delivery_report_max_age_hours`. A part
whose submit time is unknown SHALL count as inside the window: unknown is not old, and a
comparison that answers "does not qualify" for a missing value fails closed in a rule that
must fail open.

A part whose status a report has already set SHALL NOT be preferred over a candidate no
report has reached. Where such a part is the only match, the outcome is superseded and its
status stands.

**Where a candidate is chosen — whether it was the only one, or was selected by the rules
below — the gateway SHALL apply the report to it.** The obligation is positive: a gateway
that attributed nothing at all would satisfy every necessary condition above.

#### Contradiction

A candidate addressed to a different number than the report names SHALL be eliminated,
**including when it is the only candidate** — a rule applied only to ties would leave the
single-candidate misattribution exactly where it is.

The two numbers SHALL be compared by their significant digits: every non-digit removed from
each, the last ten digits of each taken, those two tails compared. They SHALL NOT be
compared by canonicalizing the report's address against a configured region, which raises on
a valid foreign number — silently switching the rule off — or resolves a national-format
address into a *different* valid number, which would eliminate the correct sole candidate.
Where **either** side yields fewer than ten digits, nothing SHALL be eliminated: a length
difference is not a disagreement.

This is the only rule in this capability that can refuse a delivery, and it SHALL be
governed by `delivery_report_strict_attribution`, which SHALL default to **off** and SHALL
be re-read for each report. While it is off, a contradiction SHALL be recorded and SHALL NOT
eliminate.

#### Choosing between candidates

Where more than one candidate remains and the report's submit time is known, the gateway
SHALL prefer the candidate whose own submit time is nearest to it. Otherwise, and where that
does not separate them, the gateway SHALL take the most recently sent, and SHALL record that
the choice was made by recency alone.

The chosen candidate SHALL carry how it was chosen out of attribution, because two
consumers depend on it: the record, and the blacklist. **A report attributed by recency
alone SHALL NOT count toward the destination's blacklist.** An irreversible penalty may not
rest on a tiebreak.

The report's submit timestamp SHALL be read as `YY/MM/DD,hh:mm:ss` followed by a signed
offset in **quarter-hours** from UTC — `+12` is UTC+03:00 — and one that does not parse SHALL
be treated as absent rather than as any particular time. **The distance between the two
clocks** SHALL NOT eliminate a candidate, however large it is; the window, which is about a
part's age and not about that distance, is the only rule that excludes on time.

[normative · evidence: app/modem/attribution.py (significant digits), app/modem/attribution.py (the chain), app/modem/attribution.py (nearest, then recency), app/db/queries.py (`parts_matching_ref`, unfiltered by design), app/db/queries.py (the part insert), app/modem/manager.py (the decision reaching its three consumers), app/modem/manager.py (the recency blacklist carve-out), app/modem/parser.py (`scts`, quarter-hours), app/settings_store.py (both settings) · conf: high]

#### Scenario: The reference has been reused since the message was sent
- **WHEN** message A was sent under reference 42, message B is later sent under reference 42, and a report for reference 42 naming A's recipient arrives while strict attribution is on
- **THEN** A's part is updated and B is left untouched

#### Scenario: The only candidate is addressed to someone else
- **WHEN** strict attribution is on, a report for reference 42 names a number differing in its last ten digits from the only qualifying part's message
- **THEN** no part and no message change, the record carries both numbers, and an operator notification is raised

#### Scenario: The same report while the switch is off
- **WHEN** strict attribution is off and that same contradicting report arrives
- **THEN** the part is updated as it would have been before this change, and the contradiction is recorded

#### Scenario: A qualifying candidate is updated
- **WHEN** one part qualifies and nothing contradicts it
- **THEN** that part's status is set from the report

#### Scenario: A chosen candidate is updated
- **WHEN** two parts qualify and the rules select one of them
- **THEN** that part's status is set from the report — choosing is not the obligation, applying is

#### Scenario: The address is national where ours is international
- **WHEN** a report names `89031680015` and the only candidate is addressed to `+79031680015`
- **THEN** the candidate is not eliminated, because the last ten digits agree

#### Scenario: One side is too short to compare
- **WHEN** a report names an address of six digits, or the candidate's stored number holds fewer than ten
- **THEN** nothing is eliminated

#### Scenario: The network sends no recipient address
- **WHEN** a report carries an empty address and one part qualifies on reference and window
- **THEN** that part is updated exactly as it is today

#### Scenario: The clocks disagree
- **WHEN** a report's submit timestamp is hours away from the submit time of the only qualifying part
- **THEN** that part is still updated

#### Scenario: The timestamp offset is quarter-hours
- **WHEN** a report carries `"26/04/17,12:00:01+12"`
- **THEN** it is read as 12:00:01 at UTC+03:00, not UTC+12:00

#### Scenario: The report carries no usable timestamp
- **WHEN** two candidates qualify and the report's submit time cannot be read
- **THEN** the most recently sent is chosen and the record says the choice was made by recency

#### Scenario: Two parts qualify
- **WHEN** two parts share a reference, agree with the report's address and fall inside the window
- **THEN** the one whose submit time is nearest the report's is updated, and both are named in the record

#### Scenario: Two parts qualify and nothing separates them
- **WHEN** two such parts cannot be separated by submit time and the report is a permanent failure
- **THEN** the most recently sent is updated, the record says recency, and the destination's failure count is not incremented

#### Scenario: A part's submit time is unknown
- **WHEN** the only part matching a reference has no recorded submit time
- **THEN** it qualifies, rather than being excluded as too old

#### Scenario: An already-reported part does not shadow an unreported one
- **WHEN** two parts share a reference, one already reported delivered and one never reported, and both otherwise qualify
- **THEN** the unreported one is chosen

#### Scenario: The report is older than the window
- **WHEN** the only part matching a reference belongs to a message sent longer ago than `delivery_report_max_age_hours`
- **THEN** no status changes, and the record says unplaced **and names the part it bounded out** — not that nothing matched

#### Scenario: The same report arrives twice
- **WHEN** a second report arrives for a part already reported delivered, and no other part matches
- **THEN** the part keeps that status, the outcome is superseded, and no operator notification is raised

### Requirement: The delivery-report window is a positive number of hours or it is the default

`delivery_report_max_age_hours` SHALL be a positive integer with a stated default and SHALL
be re-read for each report. It SHALL be refused when saved as zero or below, and a stored
value that cannot be read as a positive integer SHALL fall back to the default rather than
be taken literally.

A window of zero discards every report the gateway receives and would announce itself only
as every message expiring — a setting whose worst value looks like a network outage is one
the settings layer has to refuse rather than the operator has to remember.

[normative · evidence: app/settings_store.py (the spec, default 168), app/settings_store.py (the `posint` type: refused at zero or below), app/settings_store.py (`get` falls back to the default rather than taking a broken row literally), app/modem/manager.py (re-read per report) · conf: high]

#### Scenario: The window is set to zero
- **WHEN** an operator saves `delivery_report_max_age_hours` as `0` or a negative number
- **THEN** the save is refused and the previous value stands

#### Scenario: The stored window is unusable
- **WHEN** the stored value cannot be read as a positive integer
- **THEN** the default is used and every report is still considered

### Requirement: A malformed delivery report SHALL NOT stop the gateway receiving reports

Parsing a report's fields and attributing it SHALL NOT be able to end the loop that reads
unsolicited results from the modem. A report the gateway cannot parse or cannot process
SHALL be recorded, logged and abandoned, and reading SHALL continue.

Losing that loop is silent and total — no `+CDS` and no `+CMTI` — and this change makes the
loop read text chosen by the network and hand it to a number parser that raises. The sibling
loops already hold this line; this one does not.

[normative · evidence: app/modem/manager.py (`_on_cds_line`: unparsable recorded and logged, handling wrapped and the report abandoned), app/modem/manager.py (the reader loop that calls it) · conf: high]

#### Scenario: The recipient address is not a number
- **WHEN** a report arrives whose address field cannot be interpreted
- **THEN** it is recorded and abandoned, and the next `+CDS` on the port is still processed

#### Scenario: Attribution raises
- **WHEN** processing a report raises an unexpected error
- **THEN** the error is logged, the reader loop continues, and a later `+CMTI` is still handled

### Requirement: A message whose operator's route cannot carry text is failed without touching the modem

When the routing rule assigns a message's recipient to a route that carries only verification
codes, the sender SHALL mark the message `failed` with an error naming the operator and the
route, notify the owning app on its `delivery-dispatch` route, and raise an operator alert —
without issuing any AT command and without consuming a retry.

The message SHALL NOT be sent over the modem instead. Rerouting it there is the automatic
failover this design refuses, and it would put traffic back on exactly the route an operator
has already been rejecting.

The message SHALL NOT be rejected at `POST /sms/send` with an HTTP error. Acceptance stays
synchronous and unchanged; the refusal arrives as a status like every other outcome, because
the applications affected — `gmp_app`, `mprz_bot`, `turbo_route_bot` — already handle
`failed` and do not handle a new HTTP code. What changes for them is that the failure comes
at once and carries a reason, instead of after the retry ladder with `service rejected
(temporary, st=99)`.

This is a refusal that applies to applications sending ordinary text, not codes. Measured on
08.09.2026: about seventy such messages a month are addressed to МегаФон, and the count is
growing. `phone-verification` is the door those applications would use instead if the traffic
were codes; it is not, so for them this is a route that has become unavailable, said out loud.

The alert SHALL arrive on the configuration the gateway ships with, and SHALL be deduplicated
on the operator and the route. The existing send-failure notification is governed by
`notify_send_errors`, which defaults to off — a refusal routed through it would be raised for
nobody on a stock install, which is every install that has this defect. Deduplication matters
for the opposite reason: the measured traffic is about seventy refusals a month and growing,
and one alert per refused message teaches the operator to ignore the channel that also carries
"the vendor is out of credit".

#### Scenario: Free text addressed to an operator routed to the call route
- **WHEN** an application sends arbitrary text to a МегаФон number while the rule routes МегаФон to `flash_call`
- **THEN** the message is `failed` with an error naming МегаФон and the route, the app is notified, an alert is raised, and no `AT+CMGS` is sent

#### Scenario: The refusal does not consume the retry ladder
- **WHEN** a message is refused for want of a usable route
- **THEN** it is not retried, because no retry could change the outcome

#### Scenario: The refusal is audible on a stock install
- **WHEN** a message is refused for want of a usable route on a gateway whose notification settings were never touched
- **THEN** the operator is alerted, and repeated refusals for the same operator and route are deduplicated within the alert window

#### Scenario: The rule is removed
- **WHEN** the operator's entry is removed from the routing rule
- **THEN** subsequent messages to that operator are sent over the modem again, with no code change
