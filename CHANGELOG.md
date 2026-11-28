# Changelog

All notable changes to this project are documented here.
This project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed
- An open `sms_in` verification is no longer ended when a cheaper rung starts working during
  its window. The sweep asks that rung's own precondition: reception and the gateway's number.
- `POST /verifications/{id}/check` no longer confirms an open `sms_in` verification. The
  application is handed that code to display, so accepting it back proved the number with
  nothing having arrived from it. It now answers `422 not_checkable` and spends no attempt.

### Removed
- The `verification_proof_max_age_seconds` setting: no precondition check ever reported when
  its evidence was taken, so no value of it changed anything. Its stored row is deleted at
  startup.
- **Voice on the modem.** The `call_in` verification rung (the subscriber calls the gateway),
  the IMS watch and its three alerts, the caller-ID subscription, `RING`/`+CLIP` handling, the
  IMS, caller-ID and call-count rows of the modem page, and the `deploy/ims-*.py` probes. At
  startup `call_in` is taken out of the stored rung order, per-application denials and routing
  rule, and `verification_call_in_ttl_seconds` is deleted. The `inbound_calls` table and its
  rows are kept. Nothing is written to the module. `sms_in` is unchanged.

## [0.18.0] - 2026-09-03

A delivery report could land on a message it was not about.

### Fixed
- **A delivery report is attributed to the message it is about, or to no message.** The
  report was matched by the modem's message reference alone, and that reference is one
  octet: it counts 0–255 and starts again, roughly every three weeks at this volume. The
  gateway has been round that loop eight times. Matching was also unbounded in age — a
  message expires five minutes after it is sent and stayed eligible for a delivery report
  for ever — so a report arriving late, which is the *normal* case for a permanent failure
  because the network exhausts its retries first, was applied to whichever message happened
  to hold that reference at the time. The wrong message changed status, the operator alert
  named the wrong number, the owning application was told a message failed that had been
  delivered, and the failure was counted against an uninvolved destination, moving it toward
  a blacklist whose count unblocking deliberately does not reset.
- **A misattributed positive report could manufacture a delivery.** When one part of a
  multipart message is reported delivered and none failed, the timeout completes the message
  as `delivered` rather than expiring it. A report misattributed to a part of an unrelated
  message satisfied that condition, so a message no report ever named was recorded as
  delivered — and recorded as a delivery the gateway had *concluded*, which is the record an
  operator reads when a customer says they never received it. Separately,
  `message_parts_all_delivered` answered "all delivered" for a message with no part records
  at all: "nothing is outstanding" and "nothing is known" are different answers and only the
  first is a delivery.
- **A part record is no longer the network's to overwrite.** `message_parts` was keyed on
  the modem's reference and written with `INSERT OR REPLACE`, so a send that reused a
  reference did not add a row — it took the row of the message that used that reference
  before, and that message lost every trace of what it put on the wire. The table could
  therefore never hold more than 256 rows, and production held exactly 256. Of 131 messages
  still eligible for a late report, exactly one still had its part records, and 130 carried a
  reference the table attributed to a different message. Parts are now identified by their
  message and segment number, and each carries its own submit time.
- **The reader loop survives a report it cannot handle.** It was the one path in that loop
  with no exception handling, while the sibling loops already had it. Losing the loop is
  silent and total — no delivery reports and no inbound SMS — and this release is what starts
  feeding it text the network chooses.

### Added
- **Every `+CDS` is written down, in a `delivery_reports` ledger**, with its fields, its raw
  line, which part it was attributed to, and **every** candidate considered with its own
  outcome. A report that cannot be placed is kept rather than discarded, so the complaint
  this release answers — a report about a message that can never be corrected — is not
  reproduced by the fix. A line the parser cannot read is recorded too, and logged as an
  error: our own parser failing on a live line is the one event that must not reach nobody.
  Records are pruned after 30 days, on the expiry sweep rather than at startup.
- **An operator is notified when a report could not be placed**, under
  `notify_unplaced_reports` (on by default), de-duplicated on the report's reference so a
  wrapped counter cannot turn one fault into a storm. Dropping a report is not neutral: the
  message goes on to `expired` and its application is told so.
- **`delivery_report_max_age_hours`** (default 168) bounds how old a part may be and still
  accept a report. Measured, not guessed: across 1544 reported deliveries the mean report
  arrived 93 seconds after submission and the slowest took 13 hours, none over a day, while
  the negative verdict that prompted this work took 27 hours. Seven days is six times the
  worst verdict this gateway has seen. A report outside the window is recorded rather than
  lost.
- **`delivery_report_strict_attribution`** (default **off**) refuses a report whose recipient
  address contradicts the only candidate. This is the one rule here that can turn a real
  delivery into an expiry, so it ships switched off and is turned on against the ledger's own
  evidence rather than an argument. Off, the contradiction is recorded and the report is
  attributed as before.
- **The report's recipient address and submit timestamp are read** from the `+CDS` line and
  used to eliminate a candidate they contradict or to order candidates they can separate.
  They are never *required*: an empty address, an unreadable timestamp or a part whose submit
  time is unknown leaves attribution exactly where it was. A rule that turned deliveries into
  expiries on a formatting difference would be worse than the defect it replaces.

### Changed
- **`message_parts` is rebuilt** onto `(message_id, seq)`, in its own transaction, carrying
  every existing row over with its status intact and backfilling each part's submit time from
  its message. Rehearsed on a copy of the production database before release.
- **`docs/api.md` no longer promises without qualification** that a late `+CDS` corrects an
  `expired` message. It does, inside the window; past it the report is recorded and no second
  notification is sent.

## [0.17.0] - 2026-08-29

The gateway used to take its admin console down with the modem.

### Changed
- **The gateway serves HTTP whether or not it can reach the modem.** Establishing the link
  happened during startup, before uvicorn began listening, so a modem unplugged from USB did
  not mean "a gateway without a modem" — it meant `502 Bad Gateway` across the whole console,
  restarting and failing again on a loop. The operator went looking for what was wrong with the
  modem and was told nothing at all, though the console reads the database and never needed the
  modem for anything. The link is now brought up by a background task instead, and no state of
  the hardware can stop the console being served.
- **Reopening a lost port no longer ends in a service restart.** The budget behind it is gone.
  A restart cannot reopen a device that is not plugged in; its only observable effect was to
  spend systemd's restart limits until it stopped trying altogether, which is the indefinite
  outage the reopen exists to prevent. Attempts now continue for as long as the process runs,
  spacing out to a ceiling so an absent modem costs neither the processor nor the journal.
- **One operation brings the link into service**, used the first time it comes up and every time
  it comes back: open both ports, apply the init sequence including the `CNMI` subscription,
  reconcile the modem's stored messages. This is what the restart used to accomplish for free —
  naming it is what made retiring the restart safe rather than a quiet loss. The old startup
  path is deleted rather than left unused, because two ways to establish a link drift apart, and
  these two already had.
- **A message due while there is no modem is held, not failed.** Absent hardware is not a refusal
  by the network: failing here turned a brief unplug into lost SMS and reported `failed` to the
  owning application for messages the network never saw. Held messages keep their attempt count
  and their existing pending deadline, and `POST /sms/send` still accepts and queues throughout.

### Added
- **Every admin page carries a notice when the modem is not detected.** An operator who notices
  that SMS have stopped begins wherever they were, usually the message list — confining the fact
  to the diagnostics page let the console look entirely normal while nothing was being sent or
  received. The notice is rendered from the same health snapshot that page reads, so the two
  cannot disagree, and an alert fires once per outage rather than once per attempt.

## [0.16.0] - 2026-08-01

One conversation used to be spread across three tabs, and every view counted all of history.

### Changed
- **`Inbound` and `Dialogs` are gone as tabs; there is one `SMS` tab.** It lists outbound and
  inbound in a single stream ordered by time, and a row expands in place into the conversation
  with that number — the timeline that used to be its own page, plus the actions that used to be
  scattered: reply, re-send, delete, block. The split was an artifact of how the features were
  built, not of how the gateway is used: the only question anyone ever asked spanned all three.
  `/admin/inbound`, `/admin/dialogs` and `/admin/dialogs/{phone}` keep answering, as redirects —
  the last one lands with that conversation open.
- **The SMS table and the statistics view are bounded by a selected period** — 24 hours, 7 days,
  30 days, a year, all time — defaulting to 30 days. The options are named after the window they
  apply: these are rolling windows, and a control labelled "month" over a rolling 30 days would
  answer a different question from the one it appears to answer.
- **Statistics counts inbound messages** and buckets its breakdown to fit the period (hourly,
  daily, monthly) instead of always showing 14 days. With the `Inbound` tab gone, nothing else
  reported how much arrived.
- **Unblocking a number no longer deletes its failure history.** It used to delete the row
  outright, which was tolerable while unblocking meant a trip to its own tab. Blocking is now one
  click inside any conversation, and its inverse must not hand a number that earned its
  blacklist threshold a fresh budget of failures. This changes the existing `Blacklist` tab too.

### Added
- **An outbound message can be deleted** — but only when nothing still depends on it: its status
  is `delivered` or `failed`, no re-sent copy is still in flight, and it is at least a day old.
  Each condition guards a promise already made. `expired` is not deletable because a late
  delivery report still corrects it to `delivered`; a live re-sent copy still owes `resent_from`
  to every notification it sends; and a fresh message is still answerable through
  `GET /sms/{id}`, which is how an application recovers a dropped webhook. A refusal says which
  of the three stopped it. There is no soft delete, so both deletion and manual blocking are
  logged.
- **Destructive posts check the request's origin.** The console authenticates with HTTP Basic
  and carries no per-request token, so a browser attaches cached credentials to a cross-site
  form post — and this release introduces the first irreversible action reachable that way.

### Fixed
- **A Telegram reply to a blacklisted number is refused.** That path created and queued a message
  with no blacklist check, unlike the API and the admin UI. Survivable while blocking meant a
  trip to its own tab; with a block button in every conversation, "blocked, and it replied
  anyway" was one click away.
- **A wide table no longer drags the whole page sideways on a phone** — it scrolls inside its own
  box instead.
- **`docs/i18n.md` gave a translation-extraction command that silently extracted nothing.** The
  mapping paths in `babel.cfg` are repo-root-relative, so `pybabel extract … app` produced an
  empty catalog and the following `update` marked every existing string obsolete.

## [0.15.0] - 2026-08-01

The alert gets out, and the fix gets there. Both had been quietly true only on paper: a relay
that two of three senders used, and a deploy that reported success while the running unit stayed
as it was. Neither failed loudly, which is why both survived so long.

### Fixed
- **Everything that raises an alert now leaves by the same door, and what cannot get out is
  kept.** Three scripts outside the application raise alerts — the uplink watchdog, the tunnel
  watchdog and the systemd notifier — and each carried its own copy of the delivery path. When
  the relay was added it reached two of them. The one it missed was the uplink watchdog, whose
  failover alert was the message that had actually been lost, and it kept posting directly for
  months while the README and a ticked spec task both said otherwise. Copies do not drift
  evenly; they drift in whichever one nobody remembers.
  Delivery, credentials, route order and retention now live in a single sender the three hand
  their text to. An alert no route will carry is held on disk — one readable record per line,
  bounded so a long outage cannot fill the disk the database lives on — and delivered in the
  order it was raised once a route returns, each stamped with how late it is, because a delayed
  alert read without its age is read as current and sends the operator after a fault that has
  already ended. The uplink watchdog drains the spool on every tick, since a held alert would
  otherwise wait for the next alert to be raised, and if the held one says the uplink failed
  that could be a very long time.
  Covered by tests, which the two previous attempts at this were not: eleven cases driving the
  real script against a fake curl. The notifier's own smoke test was folded into the suite at
  the same time — it had been a standalone script, which is to say it had not been running.
- **A unit file that was committed and deployed did not reach systemd.** Everything under
  `deploy/` was installed as a copy, so a commit changing a unit landed in `/opt/sms-gate` and
  stopped there. Nothing noticed: the deploy reported success, the service restarted, and the
  change was simply absent. It happened silently to `RestartSec` in 0.12.0, to a uvicorn bind,
  to two nginx blocks, and — for months — to the tunnel watchdog's ability to deliver an alert
  over the backup uplink, which is to say the watchdog for the only entrance to the house was
  mute in the one situation it exists for.
  The deploy hook now calls a root-owned installer that compares content, copies only what
  differs, reloads systemd and prints what it changed. Three things about it are deliberate.
  It lives outside the deployed tree and is updated by hand, because a manifest a push could
  edit is not a manifest. It installs only environment-neutral files: this repository
  publishes the shape and not the address, so the tunnel watchdog and the nginx blocks hold
  examples here and real values on the machine, and installing them would point a monitor at
  an address nothing answers on. And it restarts no services — stopping `wwan-backup` tears
  down the backup data session, which during a wired outage would take the only working uplink
  with it.
  The prerequisite came first and was worth as much: machine-specific values moved out of the
  files a deploy overwrites, into an env file and a systemd drop-in. The published unit had
  hardcoded the placeholder tunnel name in `After=`/`Wants=`, so installing it would have made
  systemd try to start a `wg-quick` instance with no configuration — which is precisely why
  that file had been edited in place, and precisely how it came to diverge.
  Push access to this repository is now equivalent to root on the deployment host, since a
  unit file names a command. That cannot be narrowed away while deploys install units at all;
  it is recorded rather than glossed.
- **The alert saying the uplink had failed took the one route that is dead during an uplink
  failure.** The carrier the backup channel runs on blocks `api.telegram.org`, so the failover
  alert was raised at the exact moment the direct route could not carry it, while the restore
  alert — sent once the wire was back — arrived normally. The operator was told the outage had
  ended and never that it had begun.
  A relay at the far end, reached over the tunnel and working on either uplink, was built for
  this and wired into the gateway's notifier and the tunnel watchdog. The uplink script, which
  raises the failover alert this all started with, was never converted and still posted
  directly. The README and the deployment notes said the house sent through the relay; that
  was true of every sender but the one that mattered.
  Found by testing rather than by reading: two restart tests on 2026-08-01 each logged
  `alert: Telegram unreachable after 3 attempts` while the backup was carrying, and each
  restore alert went out silently minutes later. `alert()` now tries the relay first and the
  direct route as fallback, with retries covering both — retries matter more here than
  elsewhere, because the alert is raised the instant the route changes, before WireGuard has
  handshaked from its new source address.
  A `wwan-backup test-alert` subcommand comes with it. The alert path could previously be
  checked only by staging a real failover, which is a genuine outage spent answering a
  question about a route; blackholing Telegram's ranges around the new subcommand answers the
  same question in seconds and proves which route delivered.
- **Messages were reported as failures while arriving whole.** The gateway called a
  multipart message delivered only once every part had been reported, and one network on
  this SIM reports the final segment and no more. Those messages never completed, sat until
  the timeout, and were swept to `expired` — a status the owning application was then told
  over the webhook. Twenty-two of them in the existing record: twenty-two deliveries
  reported as failures.
  On that operator, single-part messages were 180 delivered and 0 expired while two-part
  messages were 1 delivered and 21 expired; every other operator was unremarkable. Four test
  messages to a consenting recipient reproduced it exactly, and the recipient confirmed all
  four arrived.
  At the timeout — and only there — a message with at least one part confirmed and none
  failed is now completed as `delivered` rather than expired. Until the timeout fires there
  is no evidence the remaining reports are not coming, so the ordinary path is untouched. A
  message with nothing confirmed still expires: silence about everything is absence of
  evidence, and inventing a delivery from it would trade a wrong `expired` for a wrong
  `delivered`.
  The conclusion is recorded as one. A delivery the gateway worked out is distinguishable
  from a delivery the network reported, because the first question on a complaint is which
  of the two you are reading.

## [0.14.0] - 2026-07-30

The gateway stops depending on which uplink is alive.

### Added
- **Reachable over whichever uplink is carrying traffic.** The backup uplink is an LTE modem
  behind carrier-grade NAT: no address to resolve to, no port that can be opened. So a wired
  outage took the gateway with it — modem, SIM and service healthy, and nobody able to reach
  them, or to log in and see why. A permanent tunnel dialled *outward* to a machine with a
  static address is the only shape that survives, because its return traffic rides a
  connection the carrier already permitted.
- **The tunnel is up at all times, not raised on failure.** A path used only during an outage
  is first tested by the outage — the same class of fault as a loop that dies in silence or a
  data session reporting `connected` while carrying nothing, both of which this project has
  already paid for. Always-on means a failover changes no DNS record at all, so there is no
  propagation window in either direction and no state machine to get right twice.
  **Measured across a failover: no interrupted request at five-second resolution, in either
  direction.** The session outlives the address change, so there is no handshake to redo.
- **The tunnel joins two endpoints, not two networks.** A tunnel is a route by default, and
  the constraint that matters is not the one most guides supply: `AllowedIPs` limits routing,
  not access, so everything bound to `0.0.0.0` still answers on the address the tunnel adds.
  Closed with a filter on the interface — including a `forward` chain, without which
  container ports reached by NAT stay open while the check appears to pass.
- `deploy/wg-watchdog/` — asks whether the tunnel is **carrying**, not whether its unit is
  active. WireGuard has no connection to lose: with the interface deleted, `systemctl
  is-active` still answers `active`. Verified live.
- `deploy/reachability/` — asks from outside whether the public hostname answers, and requires
  a marker only the application emits. A front end returns its own error page when it cannot
  reach the origin, and a name that answers with somebody else's error is a name that answers.
  Also warns before the certificate expires.
- `deploy/nginx/` — both server blocks and the alert relay, with placeholder values. They had
  existed only on the machines, which is how three separate changes came to be committed,
  deployed and inert at the same time.
- Administrative access survives the loss of the primary uplink, over the same tunnel, keys
  only — the far end hosts other public applications, and a compromise of any of them would
  otherwise become a brute-force attempt over a channel nobody watches.

### Fixed
- **Alerts get out during the outage they describe.** The mobile carrier cannot reach
  Telegram, so every alert raised while the backup uplink carries was lost. Observed: the
  failover alert never arrived and the restore alert, eight minutes later, did — being told an
  outage ended and never that it began. The gateway now sends through a relay at the far end,
  over the tunnel, which works on either uplink. Tried **first**, so it is the route ordinary
  traffic exercises; the direct route is the fallback and covers the relay being down.
- **An alert that no route could carry is held and delivered later**, bounded, and stamped
  with its age — a late alert read without one is read as current, and sends an operator after
  a fault that has already ended.
- **A rejected Telegram token no longer loses every alert in silence.** A non-200 returned
  `None` from the sender, which the caller reads as delivered-without-an-id.

### Changed
- **BREAKING for deployment:** `deploy/sms-gate.service` binds uvicorn to the loopback and
  trusts the forwarding header from it. Requires `systemctl daemon-reload` **and** re-copying
  the unit — the installed unit is a copy, not a link, so a deploy alone leaves it untouched.
- **Requests are logged with the caller's own address** rather than the proxy's. Nothing
  recorded where a request came from, which was survivable while reaching the gateway meant
  being on this network — not with one public entrance and long-lived tokens behind it.
- `HOST` and `PORT` are documented as what they are: unused. The bind has always come from the
  unit file while the README promised they controlled it.
- Configuration files carry placeholder hostnames and addresses. The reasoning generalises;
  one installation's origin address does not.

### Notes
- **Not yet verified: the cold start.** Whether the tunnel comes up after a reboot, and in
  particular after a reboot while the wired link is already down, is the one path still owed a
  live test. It is the most likely real scenario and the only one where failure means the
  machine is unreachable until somebody stands in front of it.
- The direct path still serves the hostname by address. It is retired after a soak, so that
  rollback stays real while the new path is unproven.
- A delivery report arriving during an outage is still unrecoverable, as before.

## [0.13.0] - 2026-07-29

### Changed
- **A re-enumerating modem is now a pause, not a restart cycle.** The gentle rung for a
  lost link reopens the port in place — bounded attempts, each bounded in time as well —
  and the service restart stays as what an exhausted reopen earns. Reopening and
  initialising are one act under the serial lock, issued through a new `_init_unlocked`:
  `init()` goes through `command()`, which takes the same non-reentrant lock, so the naive
  version deadlocks — and wrapped in the recovery timeout that reads as "recovery took
  five minutes and achieved nothing".
- **The reopen budget is a deadline, and it is the wait the startup path already gives the
  same device.** Found in live verification: five attempts three seconds apart is twelve
  seconds, and a modem unbound from USB was still absent at twelve — so the gateway
  restarted over a device that was merely still coming back, which is the outcome this
  change exists to remove. `connect()` waits 60 s for that same node at startup, for that
  same reason; two answers to one question drift, and the smaller one governed the path
  where it mattered more. The budget is now `_DEVICE_WAIT` by identity, pinned by a test,
  with each attempt still bounded on its own.
- **Giving up on a lost link restarts at once, without the hard-reset settling period.**
  That 40-second wait exists so nothing touches a modem the gateway has just deliberately
  reset. A lost link is reached without issuing a single AT command, so there is nothing
  rebooting to wait for — and on prod 2026-07-29 the device came back five seconds after
  the reopen gave up, while the gateway spent the next forty seconds not looking. The
  settle now belongs to the remedy that needs it rather than to the rung.
- **A node that is absent and one that is not yet permitted count alike as "not back
  yet".** A recreated node carries its ownership only once udev has applied its rules, so
  the first attempts after a re-enumeration can fail on permission rather than absence.
- **Reopening is cancellation-safe.** Every exit path leaves the link either fully open and
  initialised or explicitly unusable. Recovery reopens the gate that suspends sending
  however the reopen ended, so a link left merely undefined is one the sender discovers
  one command timeout at a time.
- **A restored link is reconciled with the modem's stored messages.** Inbound SMS
  accumulate in modem memory during an outage and the `+CMTI` announcing them go with the
  link; the restart's startup scan is what used to drain them. Indexes queued before the
  outage are dropped rather than trusted — they describe what was announced, not what
  arrived while nothing was listening.
- **The unsolicited-result port is recovered by the same mechanism**, waiting on the
  recovery gate instead of growing a reopen loop of its own. Two bounded budgets, each able
  to end the service, is the worse failure — and a second reopener could race the settling
  period after a deliberate modem reset. It is reopened after the command port and without
  an init sequence: it has no writer, so the URC subscription is applied through the
  command port and takes effect for both.

### Fixed
- **Re-reading the modem's memory cannot deliver an inbound SMS twice.** A stored message
  is deleted only after it has been persisted, so an interruption between the two left it
  to be found again — latent while scanning happened once per restart, likely now that a
  restored link scans every time. Keyed on a hash of the PDU, not the modem index, which
  names a slot rather than a message.
- **A settings override in the test suite no longer leaks into every test after it.**
  `monkeypatch.setattr(store, ...)` on a `__getattr__`-served setting restores the value it
  read *through* `__getattr__`, pinning it as a real instance attribute for the rest of the
  session — so later tests silently ran against the wrong setting.

- **One operator alert per outage, sent once the outcome is known.** Found in live
  verification: the reopen sent three red alerts for a pause that healed itself in 14
  seconds, where the restart it replaces sent one — alerting *more* for a better outcome,
  which is how an operator learns to stop reading them. The steps on the way to a reopen
  are now WARNING; a single `link` notification reports the restored port with its reopen
  count and how long it took; the rungs that give up and restart the service stay at ERROR.
  Deduplicated per port, so a flapping modem yields one message per window carrying the
  count of the ones it stood in for.

### Added
- The diagnostics page reports the link itself: its state, when it was last known good, how
  often it has been reopened, and the state of the URC port. Until now it said what the
  gateway believed about the *modem* and nothing about the link underneath — during the
  incident the only external symptom was silence.

## [0.12.0] - 2026-07-29

### Fixed
- **A modem that disappears from USB no longer takes the gateway down with it.** On
  2026-07-29 at 01:28 the modem re-enumerated, every device node was recreated, and the
  gateway's file descriptors went stale. It stayed down for **5 hours 10 minutes** while
  reporting `active (running)`, until an operator restarted it by hand.
- **A lost link is now a named failure, distinct from a modem that answers badly.** The
  modem layer had exactly one word — `ATCommandError` — so `serial.SerialException` was
  caught nowhere: it escaped `registration_state()` and the watchdog step before the
  recovery ladder was consulted, and was swallowed 316 times. `ModemTransportError` is a
  **sibling**, not a subclass, because a subclass would be absorbed by
  `registration_state()`, which reports "could not tell" — and the send path reads that as
  permission to transmit.
- **A cleanly closed port counts as a lost link.** It raises nothing at all: reads return
  no bytes, immediately and for ever, so the reader spun to its deadline and reported an
  ordinary AT timeout — routing the fault back into handling that cannot fix it.
- **The ladder's rungs are escalation levels, and the remedy is chosen by cause.** Every
  rung is an AT command, so a missing port made every rung raise and abort the step that
  returns the level which ends the process. A lost link now acts on the first observation,
  spends no AT remedy, and its exit is not gated by the hard-reset cooldown — restarting
  is not a reset, so nothing is being hammered.
- **A message is held, not failed, when the link goes.** It used to be failed at zero
  attempts with a `failed` webhook — which the caller answers by SMS-ing an operator — bypassing
  the whole retry ladder. Holding is allowed only when no byte was written *and* no part
  was accepted; a multipart whose first part is at the SMSC still fails, because a retry
  would transmit it again under the same concatenation reference.
- **A device absent at startup is waited for.** A restart provoked by a lost link lands
  while the modem is still re-enumerating; treating that as fatal turned the remedy into
  an indefinite outage, since five failed starts stop the unit permanently. The 60s wait
  is paired with `RestartSec`, raised to 30s, so five failed starts span 450s and cannot
  exhaust the start limit. A fast crash still trips it in seconds.
- **A background loop can no longer die unnoticed.** `gather(..., return_exceptions=True)`
  returned each loop's exception and dropped it, which is how the URC reader — no `+CDS`,
  no `+CMTI` — died in total silence. Cancellation during shutdown is not treated as a
  death, and a deliberate exit delivers its own explanation before ending.
- Dropped and undeliverable notifications are counted and logged, instead of vanishing.

### Changed
- **BREAKING for deployment:** `deploy/sms-gate.service` changed (`RestartSec` 10 → 30).
  Requires `systemctl daemon-reload`; a plain restart will not pick it up.
- The hard-reset cooldown marker is no longer tracked in git. It is runtime state written
  by the running gateway, so a deploy would overwrite the server's own cooldown with
  whatever the repository happened to hold.
- **The backup uplink re-addresses its interface when a session outlives its netdev.** Same
  re-enumeration, seen from the other side: the QMI data session survived while `wwan0`
  was recreated without an address, so the channel looked connected and carried nothing.

## [0.11.1] - 2026-07-29

### Fixed
- **The backup uplink survives the modem being replaced underneath it.** A USB
  re-enumeration at 01:28 recreated every device node; the QMI proxy kept a descriptor to
  the device that no longer existed, and every request through it was accepted and then
  timed out. The channel stayed down for six hours.
- **A cold start now uses the modem's default profile, named by number.** With no session
  present, a start request carrying an explicit `apn=internet.tele2.ru,ip-type=4` was
  refused with `no-service` continuously, while the default profile succeeded on the first
  attempt — holding that identical APN and that identical IPv4 PDP type. The values were
  never in dispute; the form of the request was. The profile number is read from the modem
  rather than assumed, because `--wds-start-network` requires an argument: passing the flag
  bare is a parse error, and passing it bare in front of another flag is worse — that flag
  is swallowed as the value and the request silently becomes something nobody wrote. An
  explicit APN survives as an override.
- **One QMI client, acquired once and reused.** The id is only ever printed by a
  *successful* reply, so a script that learns its client from success alone acquires a
  fresh one on every failure and can never name what it leaked: 131 refused attempts
  consumed roughly 150 of the modem's finite pool until every WDS request timed out, and
  only rebooting the modem cleared it. The client is now allocated explicitly, up front.
- **A broken session no longer disables failover.** `cmd_up` exited the whole script on
  failure, so while QMI was down the primary uplink was never tested and its counters never
  advanced. The incident hid this because only one thing was broken at a time.
- **Retrying is bounded**, and slows rather than stops: a channel that gave up entirely
  could never notice it had recovered. Giving up alerts the operator and shows in `status`.
- **Access to the device is renewed on repeated timeouts, never on refusals.** A refusal is
  the network answering; reacting to it by restarting a process we do not own would turn an
  ordinary carrier outage into an escalation.
- The network interface is confirmed present before it is configured, as the control
  device already was.

### Added
- `tests/test_wwan_backup.sh` — 13 assertions against stubbed `qmicli`/`ip`/`ping`, which
  record what was asked so the tests can assert the *form* of each request, not just its
  result. The script's config is overridable from the environment so it can run in a
  sandbox; `/etc/default/wwan-backup` still wins over both.

## [0.11.0] - 2026-07-24

### Added
- **The gateway no longer transmits into a network it knows is missing.** Before sending,
  it asks the modem whether it is registered and holds the message back on a definite
  no — rescheduling it shortly, without counting an attempt, because a message never
  offered to the network should lose time rather than chances.
- The check is made **fresh, at send time**, inside the serial session the send needs
  anyway. An earlier sketch of this leaned on the watchdog's once-a-minute sample and was
  rejected: declining to send must not rest on minute-old information.
- A check that cannot be completed does not hold the message. `registration_state()`
  distinguishes "not registered" from "could not tell", where `registration_ok()` folds
  both into False — right for the watchdog, which acts on doubt, wrong here, since a
  gateway that stops sending whenever it cannot ask a question is worse than one that
  tries and reports a real failure.

### Notes
- **The measured value is small, and the change is scoped accordingly.** Registration was
  lost four times in thirty days, never long enough to reach even a soft recovery — about
  ten minutes of outage a month, most of which contain no message at all. This is worth
  single-digit messages a year.
- What makes it worth doing is *which* messages. Retries already recover a send that
  never reached the modem. The one class they cannot recover is a multipart whose first
  part was accepted before the network went away — and that failure is created by
  starting a send into a network about to refuse it. Prod message 976 was exactly this.
- Holding stays bounded by the existing pending deadline, so a message held through a
  long outage still reaches a terminal status and its application is still told. No new
  setting: the deadline and the backoff already bound it.

## [0.10.1] - 2026-07-24

### Changed
- **No behaviour change.** `ModemHealth` is extracted from `ModemManager`: the gateway's
  belief about the modem and the escalation ladder were one invariant spread across four
  methods written at different times, which is where this feature's sharpest bug came
  from — a single "have we tried the gentle thing" bit answering for two different
  problems, so a soft recovery performed for a lost registration let the next send stall
  open with a hard reset.
- Deciding is now free of I/O: `decide()` is a pure state transition over *is it
  registered*, *is it stalled* and *may we hard-reset*, returning the rung to act on.
  Performing the recovery, reading the cooldown marker and driving the serial port stay
  with the caller — so the ladder is asserted as a table of histories rather than only
  through a live modem.
- 17 tests added for rungs the previous shape could reach only indirectly, including the
  symmetric case that had no coverage at all: a registration outage must not inherit the
  ladder a send stall climbed.

Evidence this preserves behaviour: the existing suite passes with a single line changed,
and that line is a moved attribute's path — not a scenario and not an assertion.
384 → 401 tests.

## [0.10.0] - 2026-07-24

### Added
- **Repeated send failures now drive modem recovery.** Until now the watchdog judged the
  modem on one thing: whether `AT+CEREG?` reported registration. A modem that answers
  every command politely and refuses to send looked healthy while message after message
  failed. A *stall* — three different messages failing, or one exhausting its whole retry
  budget, with no successful send in between — now fails the health check and escalates
  on the existing ladder. Permanent failures are neutral: they describe the destination.
- `send_stall_recovery_enabled` switches the coupling off on its own. A mechanism that
  can restart the service needs a switch that does not also give up registration-driven
  recovery.
- The admin modem page reports what the gateway itself believes — whether a recovery is
  running, how many messages have failed since the last success, and why the modem is
  considered unhealthy. Taken mid-recovery, a diagnostics run otherwise shows an
  unregistered modem with no signal: a true reading of a radio the gateway switched off
  itself, and an easy one to misread as dead hardware.

### Fixed
- **The fourth retry could never run.** The pending deadline was `sum(backoff) + 120`,
  but between two scheduled attempts the clock also absorbs the failing attempt, one
  scheduler tick, and possibly a wait for the serial port behind a six-part send. With
  slow attempts the last one fell outside the deadline and the message was swept as
  `never transmitted` having used three of its four — a four-attempt budget that
  delivered three. Shipped in 0.9.0; the margin is now derived per attempt.
- **A soft recovery no longer risks silencing the modem.** `CFUN=4 → CFUN=1` is followed
  by re-issuing the `CNMI` subscription. If a firmware drops it, the gateway stops
  receiving `+CDS` and `+CMTI` — every message expires, every inbound SMS is missed, and
  no health check notices. This mattered more once recovery became frequent.
- The watchdog task is always started and consults its setting each tick, so toggling
  `modem_watchdog_enabled` takes effect without a restart.

### Safety
- **Recovery can no longer manufacture the failures it reacts to.** Sending and inbound
  reading are suspended while recovery runs, and resume only once the modem reports
  registration again — `AT+COPS=0` acknowledges a request to reselect, not a completed
  attach. A message held back this way consumes no attempt, so recovery costs it time
  rather than chances. Recovery is bounded, and the sender's backstop is derived from
  that bound.
- **The escalation ladder is per problem.** A soft recovery performed for a registration
  outage no longer lets the next stall skip straight to a hard reset and a service
  restart. Recovery also consumes the stall evidence, so reaching a hard reset requires
  messages to fail again — on a gateway with two hours between messages, an unconsumed
  stall would otherwise have driven a restart with nothing able to clear it.
- Escalation is logged with the cause under distinct templates, so Telegram's
  deduplication cannot hide a stall behind an earlier registration failure.

### Notes
- Two independent reviews rejected the first design of this coupling as either inert or
  self-amplifying; the findings and what was done about them are recorded in
  `openspec/changes/archive/2026-07-24-add-send-failure-recovery/`.
- Still deliberately out of scope: holding sends back while the modem is merely known to
  be unregistered, and a dedicated operator alert when a stall is declared.

## [0.9.0] - 2026-07-24

### Added
- **Automatic retry of transient send failures.** A message that never reached the modem
  — no response, a prompt timeout, `+CMS` 38/41/42/331/332/350/500, a bare `ERROR` — is
  re-attempted with growing delays instead of being failed on the first try. The delays
  live in the new `send_retry_backoff` setting (default `30,120,300`: four attempts
  inside about eight minutes), and their count fixes the attempt count. An empty value
  disables retrying and is the rollback switch.
- `failed` now means "the gateway stopped trying". The status, its `delivery-dispatch`
  webhook and the operator alert are emitted only once the budget is exhausted or the
  failure is not retryable, so a brief network blip no longer reads as a delivery
  failure to the consuming app. The message keeps its `id` throughout.
- `messages.attempts`, `messages.next_attempt_at` and `messages.last_attempt_error`
  (additive migration). `GET /sms/{id}` gains an additive `attempts` field, and the admin
  message list shows the attempt count and last error on a message still being retried.
- `pending` is swept for the first time: a message past the retry deadline is failed and
  its app notified, instead of sitting in `pending` forever.
- A message left `pending` by a restart is picked up and transmitted.

### Fixed
- **One AT timeout no longer desyncs every command after it.** A read that gave up left
  its reply in flight, so the next command read the previous command's answer and every
  reply after it was one out of phase; a timeout at the `> ` prompt additionally left the
  modem treating our next writes as message text. Failed reads now drain the port, the
  send path cancels a pending prompt with ESC, and the mode restore can no longer mask
  the real send error. Observed in production on 2026-07-24: id 976 timed out during a
  brief deregistration and id 977 then failed with `timeout waiting for '> ', got: 'OK'`
  — a reply belonging to an earlier command.
- The sender loop caught only `ATCommandError`, so an encoder or database error killed it
  permanently and in silence. It now fails the message, logs a traceback and keeps going.

### Safety
- **A message is never transmitted twice.** Three independent vetoes: a failure carrying
  `pdu_submitted` (the SMSC may hold a message whose confirmation never came back — six
  historical failures have this shape), a multipart whose first part was already
  accepted, and `next_attempt_at` cleared before transmission so an attempt cut short by
  a crash or a hard reset is never rescheduled. The scheduler is additionally bounded by
  message age and batch size, so no deploy can resurrect old traffic.

### Notes
- Coupling send failures to the modem watchdog was designed, reviewed and **deliberately
  left out**: as specified it either never escalated or produced a loop in which recovery
  switches the radio off, the interrupted sends feed the counter that triggered it, and
  the service exits every 30 minutes. It needs sending quiesced across recovery and a
  counter over distinct messages — its own change.
- The outbound send path now has a normative spec (`openspec/specs/outbound-send`),
  adopted from the existing code before it was changed.

## [0.8.1] - 2026-07-24

### Documentation
- Delivery dispatch shipped in 0.8.0 but only `docs/api.md` and
  `docs/delivery-webhook.md` described it — the rest of the docs still read as if the
  gateway only ever *received* webhooks and never sent them. Now covered in:
  - **README** (RU+EN) — a Features entry for outbound status webhooks (what the body
    carries, that routing is by `app_id`, that `GET /sms/{id}` stays authoritative), and
    Configuration names both `inbound_dispatch` and `delivery_dispatch`.
  - **`docs/architecture.md`** — the system diagram never showed the gateway calling out
    at all; adds that arrow plus a *Webhook Dispatch* component explaining why the two
    directions route differently (an inbound SMS carries no application identity, so it
    routes by prefix; an outbound message already knows its owner, so it routes by
    `app_id`).
  - **`docs/database.md`** — `messages.resent_from` was missing from the schema.
  - **`docs/project-structure.md`** — `delivery_dispatch.py` and `webhook.py` were absent,
    and the send/report flow did not mention the status push.

## [0.8.0] - 2026-07-24

### Added
- **Delivery dispatch** — the outbound counterpart of `inbound_dispatch`. When a message
  changes status (`sent`, `delivered`, `failed`, `expired`) the gateway POSTs
  `{id, status, error, occurred_at, resent_from?}` to the owning application's webhook,
  routed by `messages.app_id`. Configure routes under `delivery_dispatch` on
  `/admin/settings`; `pending` is never pushed (the API already returns it). Best-effort
  with the same retry ladder and `dispatch_error` alert as inbound — `GET /sms/{id}`
  stays authoritative, so a dropped notification self-heals on the next poll. Full
  receiving-side contract in [`docs/delivery-webhook.md`](docs/delivery-webhook.md).
- `messages.resent_from` (nullable) links an admin re-send to the message it replaces, so
  an application can attribute the outcome of a re-sent SMS to its original id.

### Changed
- Settings of type `json` are now typed `routes` with a `route_key`, shared by
  `inbound_dispatch` (`prefix`) and `delivery_dispatch` (`app_id`); the "Inbound
  dispatch" section is now "Dispatch". The webhook retry/timeout transport moved to a
  shared `app/modem/webhook.py`.
- `expire_stale_messages` returns the ids it expired, so the bulk sweep notifies each
  affected app instead of changing status silently.

## [0.7.0] - 2026-07-23

### Added
- **Alert on a failed inbound webhook.** A dispatch that never reached the receiving
  application was visible only as WARNING lines in `journalctl` — the SMS is stored and
  the modem is fine, so nothing raised the alarm. A `dispatch_error` notification now
  carries the prefix, url, phone, text and the reason for the last failure, deduplicated
  on the url so a dead endpoint alerts once per window rather than once per message.
  Toggle `notify_dispatch_errors`, default **on**. An SMS with no matching prefix stays
  silent — that is not a gateway fault.
- First `openspec/` change in the repo: `add-delivery-dispatch` specifies the outbound
  counterpart of `inbound_dispatch` (push message status to the owning app's webhook,
  routed by `messages.app_id`). Spec only — not implemented yet.

## [0.6.0] - 2026-07-23

### Added
- **Resend** button on failed/expired rows in the outbox. It queues a *new*
  message rather than reviving the old one: the failed attempt keeps its error as
  history, and delivery reports key off `modem_ref`, which a re-send changes anyway.

### Fixed
- **Inbound dispatch silently dropped messages when `webhook_url` held stray
  whitespace.** A leading space made httpx raise `UnsupportedProtocol` before the
  request left the box — three retry warnings in the log and nothing else. Routes
  are now validated on save (each entry must be an object with a non-empty `prefix`
  and an `http://`/`https://` `webhook_url`), stripped before storing, and stripped
  again on read so rows written earlier start routing without a manual edit.
- The dialogs list rendered last activity as raw UTC while every other page shows
  Moscow time; it now goes through the same `msk` filter.

### Changed
- Dropped the 160-char cap on the dialog reply form — an artificial GSM-7
  single-part limit. The sender already splits long texts into parts (UCS2 for
  Cyrillic) and the manager rejects anything over `max_sms_parts` with a clear error.

## [0.5.0] - 2026-06-20

### Added
- **Modem diagnostics** — `/admin/modem` (page, in the nav) and `/admin/modem.json`
  show live registration, signal, operator and SMSC (`CEREG/CREG/CGREG/CSQ/COPS/CSCA`
  plus Quectel `QNWINFO/QCSQ`), collected under the existing serial lock with an `AT`
  liveness short-circuit.
- **Modem registration watchdog** — a loop checks `AT+CEREG?` every 60 s and
  auto-recovers a modem that lost the network: soft recovery (`CFUN=4→1` + `COPS=0`)
  after 3 failures, escalating to a hard reset (`CFUN=1,1`) + service restart, gated to
  at most one hard reset per 30 min. Toggle `modem_watchdog_enabled` (default on).

### Changed
- `describe_at_error` now names `+CMS ERROR 350` and gives a generic
  "network/SMSC rejection" description for other unrecognised CMS 300-511 codes.

## [0.4.0] - 2026-06-16

### Added
- Reply-to-SMS over Telegram: reply to a notification post in the channel and the
  gateway sends that text back as an SMS to the number the notification was about.
  Uses long polling (`getUpdates`, CGNAT-friendly), a `notify_refs` message_id→phone
  map, and a `telegram_replies_enabled` toggle (default off; takes effect after
  restart). Replies are accepted only from the configured `alert_chat_id`.

## [0.3.2] - 2026-06-15

### Changed
- Delivery-failure status is now human-readable everywhere it surfaces
  (Telegram notification, `messages.error` / admin, blacklist `last_error`):
  e.g. `service rejected (temporary, st=99)` instead of a bare `st=99`.
  Decoded via the new `describe_tp_status` (GSM 03.40 TP-Status).

## [0.3.1] - 2026-06-14

### Changed
- Telegram notifications are now HTML-formatted: a bold title line
  (`📨 Inbound` / `🔴 Send failed` / `🚫 Delivery failed`) and a clean
  `+phone: text` body, removing the previous doubled event type. Sent with
  `parse_mode=HTML`; all dynamic fields are escaped and truncated before
  wrapping so the markup is always well-formed.

### Added
- `instance_name` setting (section "Alerting", blank = server hostname) — the
  label shown in notifications, e.g. `gateway.example.com`.

## [0.3.0] - 2026-06-14

### Added
- Per-type Telegram notifications, each toggled in the admin UI (section
  "Alerting"): system errors (default on), send failures, delivery
  failures / blacklist, and inbound SMS (the last three default off).
- `notify(event_type, text, dedup_extra=None)` for typed event notifications,
  sharing the Telegram delivery machinery with the log handler.

### Changed
- Refactored alerting: delivery (bounded queue + daemon worker + windowed
  dedup + truncation) extracted into a reusable `TelegramNotifier`;
  `TelegramAlertHandler` is now a thin ERROR-level adapter over it.
- Send-failure logs downgraded ERROR→WARNING so they no longer also fire the
  system-error alert (the typed `send_error` notification covers them).

## [0.2.0] - 2026-06-14

### Added
- Outbound Cyrillic and Unicode SMS via PDU-mode sending, with automatic
  GSM 7-bit / UCS2 encoding (`app/modem/pdu_encode.py`, `app/modem/gsm7.py`).
- Multipart (UDH-concatenated) outbound SMS, reassembled into one message on
  the recipient's handset.
- Per-part delivery tracking via the new `message_parts` table; a message is
  marked `delivered` only when every part's `+CDS` report arrives.
- `max_sms_parts` setting (default 6) capping multipart length.

### Changed
- Outbound send path moved from AT text mode to PDU mode (`send_sms_pdu`).
- API `text` field limit raised from 160 to 1000 characters.
- `+CMS`/`+CME` errors are now surfaced as clean, human-readable messages
  instead of raw byte dumps, and no longer block for the full send timeout.
- Admin UI gained a favicon.

## [0.1.0]

- Initial release: HTTP SMS API, delivery tracking, inbound PDU decoding with
  multipart reassembly, admin UI, operator/region lookup, auto-blacklist.
