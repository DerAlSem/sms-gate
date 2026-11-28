---
id: doc-1
title: admin-sms-console
type: specification
created_date: '2026-09-25T11:58:00Z'
updated_date: '2026-11-28T10:47:12Z'
---
# admin-sms-console Specification

## Purpose
TBD - created by archiving change merge-inbound-and-dialogs-into-sms-tab. Update Purpose after archive.
## Requirements
### Requirement: One SMS view carries both directions

The admin console SHALL present outbound and inbound messages in a single view, reachable
from one navigation entry. It SHALL NOT offer separate navigation entries for inbound
messages or for dialogs.

Each row SHALL show the message's direction, so that a stream carrying both is readable
without opening anything.

#### Scenario: Both directions appear in one table

- **WHEN** the SMS view is opened and the selected period contains both a sent and a
  received message
- **THEN** both appear as rows in the same table, each marked with its direction

#### Scenario: Inbound and dialog navigation entries are gone

- **WHEN** any admin page is rendered
- **THEN** the navigation offers no `Inbound` entry and no `Dialogs` entry

#### Scenario: Old inbound and dialog URLs still answer

- **WHEN** `/admin/inbound` or `/admin/dialogs` is requested
- **THEN** the response redirects to the SMS view

#### Scenario: A dialog deep link opens the conversation it named

- **WHEN** `/admin/dialogs/<phone>` is requested
- **THEN** the response redirects to the SMS view filtered to that number over all time,
  with that number's most recent row expanded

### Requirement: Rows are keyed by direction and ordered deterministically

The view SHALL identify a row by its direction together with its id — outbound and inbound
are numbered by two independent sequences, so an id alone is ambiguous.

Rows SHALL be ordered by `created_at` for outbound and `received_at` for inbound, most
recent first, and SHALL break ties on equal timestamps by direction and then by id
descending. The same column SHALL be the one the period bounds.

`CURRENT_TIMESTAMP` has one-second resolution, so equal timestamps are ordinary; an
unbroken tie under `LIMIT`/`OFFSET` lets a row appear on two pages or on neither.

#### Scenario: Interleaved by time, not by id

- **WHEN** an inbound message arrives after an outbound message was created, and the
  inbound id happens to be lower
- **THEN** the inbound message is listed above the outbound one

#### Scenario: Equal timestamps still page deterministically

- **WHEN** more messages share one timestamp than fit on a page
- **THEN** every message appears exactly once across the pages, in a stable order

#### Scenario: Colliding ids stay distinct

- **WHEN** an outbound message and an inbound message share the same id
- **THEN** each row addresses its own record, and an action taken on one does not affect
  the other

### Requirement: A period governs what the view lists and counts

The SMS view and the statistics view SHALL each be bounded by a selected period, chosen
from **24 hours**, **7 days**, **30 days**, **a year** and **all time**. When no period is
given, or the given one is not recognised, the selected period SHALL be **30 days**.

A period other than *all time* SHALL be a window measured back from the present. The
options SHALL be labelled by the window they actually apply — a control labelled "month"
over a rolling 30-day window would answer a different question from the one it appears to
answer.

The navigation links between the SMS view and the statistics view SHALL carry the currently
selected period.

#### Scenario: 30 days is the default

- **WHEN** the SMS view is opened without a period
- **THEN** the table lists messages from the last 30 days and the 30-day option is shown
  as selected

#### Scenario: An unrecognised period falls back to the default

- **WHEN** the SMS view is opened with a period value that is not one of the five
- **THEN** the view renders the 30-day period rather than failing

#### Scenario: A message outside the period is absent

- **WHEN** the period is *7 days* and a message is 10 days old
- **THEN** that message is not listed and is not counted

#### Scenario: All time restores the full history

- **WHEN** the period is *all time*
- **THEN** every message is eligible for listing, with no lower time bound

#### Scenario: The period follows the operator across views

- **WHEN** the period is *a year* on the SMS view and the statistics view is opened from
  the navigation
- **THEN** the statistics view opens on the same period

### Requirement: Filters compose with the period, and status implies outbound

The view SHALL offer a phone-number filter, a status filter and a direction filter, and
SHALL apply them together with the selected period. The record count shown SHALL be the
count of rows matching every active filter within the period, not the count of all
messages.

Status is a property of outbound messages only. An active status filter SHALL force the
direction to outbound, and the control that selects the inbound direction SHALL NOT carry a
status filter with it — the combination "delivered inbound" has no meaning, and silently
returning an empty table for it would read as a fault.

The rule is one-directional on purpose. Both controls submit on every request, so a server
that also let the direction clear the status could not tell which of the two the operator
had just changed; making the status the deciding one, and having the inbound control drop
the status as it navigates, leaves no ambiguous state to resolve.

#### Scenario: Count reflects the filtered set

- **WHEN** the period is *30 days*, a phone filter is active, and 3 messages match
- **THEN** the view reports 3 records

#### Scenario: Direction filter narrows to one direction

- **WHEN** the direction filter is set to inbound
- **THEN** only received messages are listed

#### Scenario: Choosing a status forces the outbound direction

- **WHEN** the status filter is set to `delivered` while the direction filter is inbound
- **THEN** the view lists delivered outbound messages and shows the direction as outbound

#### Scenario: The inbound control carries no status with it

- **WHEN** the table is filtered by a status and the control selecting the inbound
  direction is rendered
- **THEN** that control's target carries no status filter, so following it lists inbound
  messages

### Requirement: Every phone number placed in a URL is percent-encoded

Every link, redirect target and form field that carries a phone number in a query SHALL
percent-encode it, and every handler SHALL read back the number it was given. A number in
E.164 form begins with `+`, which decodes to a space in a query string.

#### Scenario: A number survives the round trip through a query string

- **WHEN** `/admin/dialogs/<phone>` for `+79001234567` is requested and the redirect is
  followed
- **THEN** the SMS view filters on `+79001234567`, not on a number with a leading space

#### Scenario: Paging preserves the filtered number

- **WHEN** a phone-filtered table is paged
- **THEN** the next page is filtered on the same number

### Requirement: A row expands into the conversation with its number

Selecting a row SHALL reveal, in place, the conversation with that row's number — messages
of both directions in chronological order, each outbound one carrying its status and, when
present, its error. The expanded conversation SHALL appear exactly once, under the selected
row, even when the same number occupies several rows of the table.

Expansion SHALL be addressed by the row's key, not by its number, and SHALL leave the
period, the filters and the page unchanged.

The conversation SHALL NOT be bounded by the selected period. The period bounds what the
table lists; a conversation cut off mid-thread cannot be read.

The conversation SHALL show at most the most recent 100 messages, offering the rest on
request. It is rendered inside the list page and re-rendered after every action, so an
unbounded thread would be paid for repeatedly.

#### Scenario: The thread opens in place

- **WHEN** a row for a number with earlier traffic is selected
- **THEN** the conversation with that number appears below that row, and the table around
  it keeps its period, filters and page

#### Scenario: One conversation, not one per row

- **WHEN** the selected row's number has several rows within the period
- **THEN** the conversation is rendered once, under the selected row

#### Scenario: The thread predates the period

- **WHEN** the period is *24 hours* and the selected row's number was last written to a
  year ago
- **THEN** the expanded conversation still shows that year-old message

#### Scenario: A long thread is capped

- **WHEN** a number's conversation holds more than 100 messages
- **THEN** the most recent 100 are shown, with the earlier ones available on request

#### Scenario: An expansion key that names nothing

- **WHEN** the view is requested with an expansion key for a row that does not exist
- **THEN** the table renders normally with nothing expanded, rather than failing

### Requirement: The conversation panel carries the message actions

The expanded conversation SHALL offer, subject to each action's own preconditions:

- **reply** — send a new SMS to that number;
- **re-send** — queue a fresh copy of an outbound message;
- **delete** — remove a message;
- **block / unblock** — add the number to the blacklist or lift the block.

After any of these actions the view SHALL return to the same period, the same filters, the
same page, and the same conversation expanded.

Re-send and reply keep the guarantees `outbound-send` already states for them — phone
normalisation, refusal for a blacklisted destination, the `failed`/`expired` precondition on
re-send, and `admin` ownership. This capability adds only where those actions are reachable
from and where they return to.

#### Scenario: Acting leaves the operator where they were

- **WHEN** a reply is sent from a conversation opened on page 2 of a phone-filtered,
  7-day-bounded table
- **THEN** the view returns to page 2 of that same filtered, 7-day-bounded table with the
  same conversation expanded

### Requirement: Actions are offered only where they can succeed

The view SHALL offer **reply** and **block** only for a row whose counterparty is a valid
phone number, and SHALL group a conversation by the stored sender string exactly as stored.
A received message's sender is stored as the network delivered it and need not be a phone
number: a service sender arrives as a name such as `Tinkoff`.

Offering a reply to a name would produce a validation failure at send time, and offering a
block would write a non-number into the blacklist.

#### Scenario: A service sender offers no reply

- **WHEN** a row whose sender is `Tinkoff` is expanded
- **THEN** the conversation is shown without a reply field and without a block action

#### Scenario: A service sender's messages still group together

- **WHEN** several messages arrive from `Tinkoff`
- **THEN** they appear in one conversation under that sender

### Requirement: Destructive actions verify the request's origin

Deleting a message and blocking a number SHALL be rejected when the request carries an
`Origin` or `Referer` that is not this console's own.

The console authenticates with HTTP Basic and holds no per-request token, so a browser will
attach cached credentials to a cross-site form post. This change adds the first irreversible
action reachable that way.

#### Scenario: A cross-site delete is refused

- **WHEN** a delete is posted with an `Origin` header naming another site
- **THEN** the request is refused and the message remains

#### Scenario: An ordinary same-origin action succeeds

- **WHEN** a delete is posted from the console itself
- **THEN** it is carried out

### Requirement: Deletion is refused while anything still depends on the message

Deleting an outbound message SHALL be permitted only when **all** of the following hold:

- its status is `delivered` or `failed`. **`expired` is not deletable.** While the message's
  most recent part is inside `delivery_report_max_age_hours` it remains eligible for a late
  delivery report, which `delivery-dispatch` requires to correct itself. Past that window it
  is no longer eligible, and the refusal SHALL stand on a second reason: an `expired` message
  is one whose outcome the gateway never learned, and the record of an unanswered question is
  not the operator's routine tidying — the eligibility rule may acquire a bound without the
  deletion rule acquiring one;
- no message re-sent from it is still in flight — that is, every message whose `resent_from`
  names it is itself `delivered` or `failed`. `delivery-dispatch` requires `resent_from` in
  **every** notification for the re-sent message, and that field is read at notification
  time;
- it is at least 24 hours old. `GET /sms/{id}` is the authoritative status source an
  application polls to recover a dropped webhook; deleting a fresh message replaces that
  answer with a 404 indistinguishable from "no such message".

Deleting an outbound message SHALL remove its per-part delivery records in the same
transaction, and SHALL clear the `resent_from` reference of any message that named it. If
the request is refused, nothing SHALL be removed.

The delivery reports `outbound-send` records SHALL survive the deletion of the message they
name, and SHALL NOT hold a database reference that makes deleting it fail. They are the
account of what the network said, not part of the message; they carry the recipient's number
and outlive the row, and they are removed by their own retention rather than by this
operation. The claim that no soft delete exists is about the message and its parts.

Deleting an inbound message SHALL remove that message.

Deletion and manual blocking SHALL each be recorded in the log with the number, the
direction, the id and the beginning of the text. There is no soft delete, so the log is the
only trace that survives.

#### Scenario: An in-flight message cannot be deleted

- **WHEN** deletion is requested for a message in `sent` or `pending` state
- **THEN** the request is refused and the message remains

#### Scenario: An expired message cannot be deleted

- **WHEN** deletion is requested for a message in `expired` state
- **THEN** the request is refused

#### Scenario: An expired message past the report window still cannot be deleted

- **WHEN** deletion is requested for an `expired` message whose most recent part is older than `delivery_report_max_age_hours`
- **THEN** the request is still refused, even though no delivery report can arrive for it any more

#### Scenario: Deleting a message leaves its delivery reports

- **WHEN** an eligible message with recorded delivery reports is deleted
- **THEN** the deletion succeeds and those records remain until their own retention removes them

#### Scenario: A fresh message cannot be deleted

- **WHEN** deletion is requested for a `delivered` message created an hour ago
- **THEN** the request is refused

#### Scenario: A message with an in-flight re-send cannot be deleted

- **WHEN** deletion is requested for a `failed` message whose re-sent copy is still `sent`
- **THEN** the request is refused, so the copy's notifications keep carrying `resent_from`

#### Scenario: Deleting takes the part records with it

- **WHEN** an eligible multipart message with recorded parts is deleted
- **THEN** the message and its part records are gone, and no orphaned part record remains

#### Scenario: A refused deletion changes nothing

- **WHEN** deletion is refused for any reason
- **THEN** the message, its part records and every reference to it are unchanged

#### Scenario: Telegram notification references are untouched

- **WHEN** an outbound message is deleted
- **THEN** rows in `notify_refs` are unaffected — its `message_id` is a Telegram message id,
  not a gateway message id

#### Scenario: Deleting an inbound message

- **WHEN** deletion is requested for a received message
- **THEN** that message is removed and the conversation no longer shows it

### Requirement: Blocking refuses new sends on every path, and unblocking keeps the history

Blocking a number from the conversation SHALL mark it blocked without disturbing the
automatic failure counter that `outbound-send` accumulates against it, and unblocking SHALL
lift the block while keeping that counter and its recorded failures.

Deleting the blacklist row on unblock would hand a number that earned its threshold a fresh
budget of failures.

While a number is blocked, **every** path that creates an outbound message SHALL refuse it,
including a reply arriving through Telegram. Messages already accepted for that number are
governed by `outbound-send`, which fails a queued message whose destination was blacklisted
after acceptance.

#### Scenario: Unblocking preserves the failure count

- **WHEN** a number with recorded failures is blocked from a conversation and then unblocked
- **THEN** it is no longer blocked, and its failure count and last error are unchanged

#### Scenario: A Telegram reply to a blocked number is refused

- **WHEN** a Telegram reply is received for a number that is blacklisted
- **THEN** no message is created and none is queued

#### Scenario: Blocking is reversible from the same place

- **WHEN** a number is blocked from its conversation
- **THEN** the same conversation offers unblocking

### Requirement: Statistics are reported for the selected period

The statistics view SHALL count only messages within the selected period, SHALL report the
number of **received** messages alongside the outbound status counts, and SHALL break the
period down over time buckets sized to it: hourly for *24 hours*, daily for *7 days* and
*30 days*, monthly for *a year* and *all time*. Buckets SHALL be computed in MSK, as the
rest of the console is.

A message SHALL belong to a period by the time it was created — received, for an inbound
message — and SHALL be counted under its current status. Status is a present-tense fact, not
an event inside the window.

#### Scenario: Cards count the period, not all history

- **WHEN** the statistics view is opened with the period *7 days*
- **THEN** each status card counts only messages created in the last 7 days

#### Scenario: A message created before the period but delivered inside it is not counted

- **WHEN** the period is *7 days* and a message created 10 days ago was delivered yesterday
- **THEN** it is not counted

#### Scenario: Received messages are reported

- **WHEN** the statistics view is opened
- **THEN** it reports how many messages were received in the period

#### Scenario: The breakdown is bucketed to the period

- **WHEN** the period is *a year*
- **THEN** the breakdown has one row per month rather than one row per day

#### Scenario: Buckets fall on MSK days

- **WHEN** a message was created at 23:30 UTC, which is 02:30 MSK the next day
- **THEN** it is bucketed into the MSK day

### Requirement: An unreachable modem is shown on every page of the console

When the gateway has no usable link to the modem, every admin page SHALL carry a
prominent notice saying so, rather than the fact being available only on the diagnostics
page.

An operator who notices that SMS have stopped does not begin at the diagnostics page —
they begin wherever they were, most often the message list. Confining the fact to one
page means the console can look entirely normal while nothing is being sent or received,
which is precisely the state that needs announcing.

The notice SHALL be rendered from the same health snapshot the diagnostics page reads, so
that the two cannot disagree about whether the modem is reachable.

The notice SHALL be absent when the link is in service, so that its presence carries
information.

#### Scenario: The modem is unreachable
- **WHEN** an operator opens any admin page while the gateway has no usable link
- **THEN** that page carries a notice that the modem is not detected

#### Scenario: The modem is reachable
- **WHEN** an operator opens any admin page while the link is in service
- **THEN** no such notice is shown

#### Scenario: The notice agrees with the diagnostics page
- **WHEN** the notice is shown and the operator opens the diagnostics page
- **THEN** the diagnostics page reports the link as unusable as well

### Requirement: The console is served while the modem is unreachable

Every admin page SHALL be served whether or not the modem can be reached, and a page
SHALL NOT fail because the modem is absent.

The console's data comes from the database. Its dependence on the modem today is
incidental — a shared process whose startup awaited the link — not a dependence on modem
data. A page that cannot be opened reports nothing at all, which is the worst available
answer to "what is wrong with the modem".

Pages whose content is read from the modem itself, such as the diagnostics page, SHALL
render with that content reported as unavailable rather than failing.

#### Scenario: Opening the message list with no modem
- **WHEN** an operator opens the message list while the modem is unplugged
- **THEN** the page renders with its messages, carrying the not-detected notice

#### Scenario: Opening the diagnostics page with no modem
- **WHEN** an operator opens the modem diagnostics page while the modem is unplugged
- **THEN** the page renders, reporting that the values could not be read, rather than returning an error



### Requirement: Verifications are listed however their route reached the person

The console SHALL list verifications on a page of their own, `/admin/verifications`,
reachable from one navigation entry beside the SMS view. The list SHALL NOT depend on a
message existing for the number: a route that places no message — flash_call dials,
tg_user writes to a messenger — leaves nothing to expand on the SMS view, and this list
is the surface that shows such a verification anyway.

Every listed verification SHALL carry its number, its application, its status, its
selected route and when it began. Its rungs — each rung's route, the vendor's outcome
and its reason, the vendor's own reference, the cost as recorded, and the refund mark —
SHALL sit behind a click on that row (the owner's choice, SG-46, over showing every
rung at once): the row answers "whose login, when, by which route", the expansion
answers "what did each rung do and what did it cost". The expansion SHALL be carried by
the URL (`open=<id>`), so a link opens it, and only the opened verification's rungs are
rendered.

The queries behind this list and behind the SMS view's per-number panel SHALL select
their columns from one shared list that does not include `code`: both surfaces render a
number next to its live secret, and the secret must not be the third thing on either.

The list SHALL be bounded by the same periods as the SMS view, filterable by a phone
fragment, and ordered newest first with a tie-break on id, so that verifications sharing
a one-second timestamp page deterministically.

#### Scenario: A flash_call verification with no message at all is visible

- **WHEN** a verification was carried by flash_call and the number has no message in
  either direction
- **THEN** it appears on the verifications page with its route, the vendor's outcome,
  the vendor's own reference, the cost as recorded, and when it began

#### Scenario: Every route is listed alike

- **WHEN** verifications were carried by different routes — one by sms_out, one by
  tg_user, one by flash_call
- **THEN** all appear in the same list, each with its selected route; opened, each shows
  its own rungs and no other verification's, and one with no rung attempted yet says so

#### Scenario: The code reaches neither screen

- **WHEN** a pending verification with a live code is rendered on the verifications page
  or under a number's conversation
- **THEN** the code appears on neither, and the rows the queries hand to both surfaces
  carry no code column at all

#### Scenario: The phone filter and the period bound the list

- **WHEN** the list is filtered by a phone fragment or bounded by a period
- **THEN** only verifications whose number matches the fragment and whose beginning
  falls inside the window are listed, and all time lifts the bound

### Requirement: The diagnostics page does not paint a missing reading as a fault

The modem diagnostics page SHALL render a reading the modem refused, and one the modem did
not answer, distinctly from a reading that failed — and neither in the style the page uses
for faults. A reading that failed SHALL keep that style.

Three rows would otherwise be permanently in the error style on a perfectly healthy modem:
`AT+CIREG?` and `AT+QCFG="servicedomain"` are refused by this firmware, and `AT+CLIP?` has
never answered. A page that is partly red whenever it is opened teaches its reader that red
means nothing there, and the next red row — the one that is a fault — is read the same way.
The page exists to be looked at during an incident, so this is the one place that cost is
paid in full.

**The page says what happened, not why.** A refused row reports that the modem refused the
command; it does not report that the firmware lacks it. The page is not where a cause is
inferred, and the inference is wrong for any command the modem refuses for a reason of its
own — a SIM that has failed refuses `AT+CPIN?`, and that row must stay a fault.

Each row SHALL show the modem's own response whatever the outcome, so a reader can tell a
firmware without the command from a gateway that has stopped asking properly.

A reading SHALL be rendered in words rather than as the raw fields it was decoded into. The
rows on this page are read by a person deciding what to do next, and `ims_conf=1 volte_cap=0`
asks them to remember a vendor's digit order; the decoders this page already renders supply
a named state beside the number for exactly that reason.

#### Scenario: A row's command is refused by the firmware
- **WHEN** an operator opens the modem diagnostics page and a command was refused
- **THEN** the row says the modem refused the command, not styled as a fault, and shows what the modem answered

#### Scenario: A row's command did not answer
- **WHEN** a command timed out
- **THEN** the row says nothing was measured, distinctly from a refusal and not styled as a fault

#### Scenario: The SIM has failed
- **WHEN** `AT+CPIN?` is answered with an error about the SIM
- **THEN** the row is shown as a fault, in the style the page uses for faults

### Requirement: The voice route's state is visible on the diagnostics page

The page SHALL show what the module is configured to do about IMS, whether the voice route
is available, and when that was last successfully measured.

The configuration has three states and the page SHALL render all three distinctly: a
compulsory enable, a compulsory disable, and the factory position that defers the decision
to the carrier profile stored on the module. Rendering the third as "off" tells a reader
somebody disabled the route when nobody did, and sends them looking for a person who does
not exist.

This is the page an operator opens when asking whether an incoming call can still reach this
SIM. The alert says the state changed; the page is where somebody checks the answer before
and after acting on it, where the configuration is told apart from the outcome it produced,
and where a state that has not been measurable for hours is distinguishable from one that is
fine.

#### Scenario: An operator checks the voice route
- **WHEN** the modem diagnostics page is opened
- **THEN** it reports what the module is configured to do about IMS, whether the voice route is available, and when it was last measured

#### Scenario: The state has not been measurable
- **WHEN** the voice route has not been successfully measured recently
- **THEN** the page says so rather than showing the last known value as if it were current
