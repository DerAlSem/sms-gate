---
id: SG-4
title: reach-people-in-messengers
status: Backlog
assignee: []
created_date: '2026-09-25T11:59:00Z'
updated_date: '2026-11-28T13:09:30Z'
due_date: '2026-12-05'
labels:
  - migrated
dependencies: []
references:
  - openspec/changes/reach-people-in-messengers
ordinal: 4000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Why

Since 06.09.2026 ~18:30 MSK МегаФон has been refusing this gateway's outbound SMS.
Measured on the production ledger on 08.09: of 55 messages sent to МегаФон since the
outage began, 49 came back `failed` and 6 were delivered — roughly one in nine gets
through. Six probes that day differed in wording, in alphabet and in whether they
carried a code at all, and all six were rejected identically. The cause is the sender's
route to that operator. Nothing in the message and nothing in this codebase changes it.

The gateway has exactly one way to reach a subscriber: the modem. That was never a
design decision, it was the absence of one.

**Owner's decision, 12.09.2026:** the second way out is not another way to send SMS and
not a paid vendor. It is a pool of **user accounts** in Telegram and MAX, owned by the
gateway, which write to a person's private chat. They carry verification codes and
payment links — everything an SMS carries — and they are addressed by phone number, so
no prior link between a phone and a chat is needed.

⚠️ **`upper()` and `LIKE` in SQLite are ASCII-only.** `number_operators` holds МегаФон
under two spellings — `МЕГАФОН` (120 numbers) and `МегаФон` (57) — and a
case-insensitive match silently counts only one. Every figure here matches both
spellings explicitly.

## What Changes

- **A send acquires a ladder of routes.** The modem stops being the only way out. The
  gateway tries routes in a configured order and stops at the first that accepts the
  message; a route that cannot be used is skipped, not retried forever.
- **Two new routes exist: `tg_user` and `max_user`** — user accounts, addressed by the
  recipient's phone number. Telegram resolves the number by contact import; MAX resolves
  it by `search_by_phone`. Neither needs the person to have met us inside the messenger.
- **The route that carried a message becomes observable.** The message row records it,
  `GET /sms/{id}` returns it, and the delivery webhook carries it, so the consuming
  application can tell the person where the code went.
- **The gateway can be asked when a number was last reached.** A read-only door reports,
  per route, when that route last carried a message to a number, whether the delivery was
  reported or inferred, and the blacklist state — built from records this change already
  requires, contacting no vendor. It answers about a channel and never about an identity:
  the applications each see only their own traffic, and only the gateway sees the number
  across all of them.
- **An application can force the ladder lower.** A request may name routes to skip, which
  is how a "it never arrived — send me an SMS" button is served without the gateway
  owning any timer.
- **The sender identity is derived from the caller's credential**, and a brand it is not
  permitted to use is refused rather than substituted.
- **Per-sender rate limits** bound how fast one account writes to strangers, because the
  account is limited by the recipient's spam report, not by our own volume.

Explicitly **not** in this change, by the owner's decisions:

- **no paid route, and therefore no spend ceiling.** The rungs are the application's own
  bot, `tg_user`, `max_user`, and the modem. Nothing in this ladder escalates into a paid
  channel, so the 07–08.09 decision against automatic failover is not touched. A ceiling
  becomes mandatory for whichever change adds a paid route.
- **no phone↔chat registry, and no bot route in the gateway.** The top rung is the
  consuming application's own bot, and the application owns it: the gateway holds no
  foreign bot token and no foreign `chat_id`.
- **no code generation in the gateway.** The application keeps generating and checking
  its own code. `POST /verifications` belongs to whichever change needs a route whose
  code is born at the vendor.
- **authorization stays in the application.** This change is about delivery.

## What the critique circle changed

One circle, both critics, run on 12.09.2026 against the first redaction of these deltas.
Thirty-two findings; the consolidation is here rather than in a design document because a
resolution that lives in prose does not bind.

The structural answer to most of them is one decision: **the ladder sits above the
existing modem path and the modem is always its last rung.** Every requirement of that
path then applies to a modem attempt exactly as before — the part budget, the hold while
the modem is off the network, the retry budget, `failed` written in one place — so the
ladder cannot short-circuit them and none of them needed rewriting.

The findings that changed behaviour rather than wording:

- **A messenger acceptance is `delivered` with delivery inferred, never `sent`.** The
  expiry sweep selects on `status = 'sent'` with no route predicate, so every messenger
  delivery would have been reported to its application as `expired` five minutes later.
  Verified in code, not accepted on a critic's word.
- **An attempt has a fourth outcome, `indeterminate`.** With three, a connection lost
  after the frame was written had to be called "unavailable", and the ladder would send
  the same code down the next rung: two different codes, neither working.
- **An absent route list means the modem alone.** Settings are seeded from code defaults
  for any key with no row, so an empty default would have failed every message on the
  first restart after deployment, on a host carrying live customer traffic. Verified in
  code.
- **Delivery evidence that suppresses a blacklist count must be modem evidence.**
  `has_delivered_to` has no route predicate, so one messenger delivery would have made a
  number with a dead SIM permanently immune to blacklisting. Verified in code.
- **Every path that creates an outbound message must offer it to the ladder.** There are
  four today, and an invariant placed on one of them is not an invariant. Verified by
  reading all four call sites.
- **The class of a message must be a stated, recorded rule.** The whole configuration is
  keyed on it, and the live parking template is `SokolParking: ####` — a rule keyed on
  "the text is four digits" would have excluded 446 of the 448 messages this change was
  measured on from the ladder it was built for.
- **Rate bounds must be durable and claimed atomically, and bounded per recipient too.**
  This process exits by design; an in-memory window would hand an account a fresh
  allowance inside the same hour on every restart, and doubling the rate to strangers is
  the documented route to a permanent limit.
- **A rung ledger, an aggregate alert, disclosure records, a reply path, an opt-out, a
  sender presentation, and the session treated as a credential.** Each closes a way this
  design could have failed silently or left a person unanswerable.

Deliberately **not** resolved, and named instead:

- **Whether the blacklist should gate the messenger routes at all.** It is built from SMS
  failures, so a number blacklisted for a dead SIM is also denied the messenger route
  that would reach it. The specification keeps today's behaviour — the blacklist gates
  every route — and says so explicitly rather than by accident. Narrowing it to the modem
  rung is the owner's decision and has not been taken.
- **The legal standing of a cross-application reachability answer.** The owner decided on
  13.09.2026 that the door answers across every application's traffic — the narrow
  alternative would tell an application only what it already knows — and the specification
  is normative on it. What is **not** settled is what that makes this gateway: answering
  one application with evidence produced by another's traffic links the customers of two
  brands through one service, which is a different object than delivering on each
  application's behalf separately. The design keeps the answer to routes, times, evidence
  strength and blacklist state, and forbids application identity, text and counts, which
  narrows the exposure but does not decide the question. It goes to a lawyer in the same
  package as the messenger user accounts, and no agent's reading substitutes for it.

## Measured, not quoted

Messages per month, by originating application, read from the production ledger 08.09:

| App | Jun | Jul | Aug | 01–08.09 |
|---|---|---|---|---|
| `sp_app` (parking) — total | 314 | 276 | 265 | 183 |
| `sp_app` → МегаФон | 55 | 94 | 46 | 77 |
| `gmp_app` — total | 29 | 178 | **297** | 71 |
| `gmp_app` → МегаФон | 6 | 36 | **63** | 18 |

Half the МегаФон traffic is not the parking app: in August МегаФон received 111 messages,
46 from `sp_app` and 63 from `gmp_app`, and the latter is growing (6 → 36 → 63).

**Three classes of message, not two** (448 `sp_app` and 368 `gmp_app` messages since
01.08):

| Class | What it is | Who sends it | Volume |
|---|---|---|---|
| four-digit code | one template, `SokolParking: ####` | `sp_app` | 446 of 448 |
| longer code | five digits or more | `gmp_app` | 237 |
| free text | wording and links, up to 472 characters | `gmp_app` | 19 carry links |

A messenger route carries all three. A flash call carries only the first, which is why
the classes are named here: a later paid route will not serve the other two, and the
configured order is per class for that reason.

## External contracts — reference or captured sample, never a guess

- **Telegram**, user account: `Telethon` 1.45.0 (MTProto). A phone number becomes an
  addressable entity through contact import. ⚠️ **Unproven here:** unlike the MAX side,
  this mechanism is cited to no file and no captured sample, and nothing captured shows
  what an import returns for a hidden or a non-existent number — which is exactly the
  fact the "no account exists on that number" scenario is written on. Tasks 3.1 and 4.1
  capture both before the classifier is written.
- **MAX**, user account: `MaxApiTeam/PyMax` (MIT). Method names read from its source, not
  from its description: `src/pymax/infra/user.py:55 search_by_phone(phone) -> User`,
  `:75 add_contact`, `src/pymax/infra/message.py:19 send_message`,
  `src/pymax/api/users/payloads.py:26 ImportContactsPayload  # phone -> contact`.
  Login is phone + SMS code, the session persists in SQLite, transport is TCP or
  WebSocket — an outbound connection, so CGNAT does not block it.
- ⚠️ **PyMax talks to an unofficial internal API** and says so: "may change without
  notice", and the responsibility for account blocks is ours. It proves the mechanism
  exists; it does not prove we are permitted. The vendor's own surface for clients is the
  Open Client API programme (`go.max.ru/openclient`), whose technical terms are invisible
  until admission. This is why the library is required to live behind the route interface.
- ⚠️ **The permission asymmetry is ours, not the vendors'.** The paragraph above says of
  MAX that the library proves the mechanism and not the permission. No equivalent
  statement is made for Telegram, and none is available: no cited term permits an
  automated user account to carry transactional traffic. Treat both routes as
  mechanism-proven and permission-unproven until a lawyer says otherwise.
- ⚠️ **"The limit lands on the account, not the SIM" is our inference** from a FAQ that
  speaks about accounts. Its load-bearing corollary — that a lost account can be replaced
  on the same number — is supported by nothing we have read.
- 🔴 **Not to be repeated: "MAX cannot address a phone number".** True of the Bot API,
  where only `user_id`/`chat_id` exist and `chat_id` arrives solely from a `bot_started`
  event. False of a client. The claim was made in this line of work on 12.09 from bot
  documentation and withdrawn the same day.
- **The risk that comes with the route:** `telegram.org/faq_spam` — an account is limited
  when a recipient presses "Report spam"; "if you have been sending unwanted messages to
  random strangers… you lose the ability to do so", a few days first, "forever" on
  repetition, and **links are named among the reasons**. The class of traffic that makes
  this route valuable is also the one that carries the risk. The limit lands on the
  account, not on the SIM: SMS is unaffected.
- **Both messengers let a person hide from lookup by phone** (Telegram's privacy setting;
  MAX's `search_by_phone` privacy access). Such a recipient is a route miss that cannot
  be predicted, only observed — which is what the ladder is for.
<!-- SECTION:DESCRIPTION:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
## 1. Vocabulary, configuration and their refusals

- [x] 1.1 **Method vocabulary — SETTLED by the owner on 18.09.2026.** One flat field, names
      disambiguated; not the two axes this task proposed. The values are `sms_out` (the
      gateway's SIM sends), `sms_in` (the subscriber texts the gateway), `call_in` (the
      subscriber calls the gateway's SIM), `flash_call` (uCaller dials — our modem does not
      participate), `tg_gateway`, `tg_user`, `max_user`, `app_bot`. Three of this change's four
      values are adopted verbatim; **only `modem` changes, to `sms_out`.** The deltas here stop
      being provisional on the wire values and SHALL be updated to that name — this session did
      not touch this change's spec files, because they belong to whoever is driving it.
      Decided in `verify-by-inbound-contact` task 1.1 and applied there and in
      `route-sends-by-operator`.
- [ ] 1.2 Typed setting: per message class, the ordered list of routes. Refused at save
      time with the offending part named. Absent or empty means the modem alone.
- [ ] 1.3 Typed setting: `app_id` → permitted brands with one default; brand → exactly one
      account. Refused at save when an account is bound to two brands, and when an
      application has permitted brands but no default.
- [ ] 1.4 Typed setting: the message-class rule, and the per-account and per-recipient
      rate bounds. Refused at save when the sum of rung deadlines exceeds the first retry
      interval.
- [ ] 1.5 Failing tests first for 1.2–1.4, each including its refusal case and the
      unparsable-rule alert.

## 2. Class, ladder and the seam with the modem path

- [ ] 2.1 Classifier, with a test asserting the **literal** live templates:
      `SokolParking: 1234` is the four-digit code class, and a 472-character message with
      a link is free text. A text matching no class takes the named default.
- [ ] 2.2 Route interface with four outcomes — accepted, miss, unavailable, indeterminate
      — and a configured deadline per call.
- [ ] 2.3 The ladder: offer in configured order, stop at the first acceptance, skip a
      route that cannot carry the class or is unavailable, **stop entirely** on
      indeterminate. The modem is always last; when no earlier rung accepts, hand the
      message to the existing modem path untouched. The ladder writes no terminal status.
- [ ] 2.4 Test that an indeterminate outcome does not reach a lower rung. This is the
      double-code defect; it is the one test that must exist before any route ships.
- [ ] 2.5 Never substitute another brand's account. Test with the permitted account forced
      into each of `limited`, `logged out` and `missing` by fixture, not by waiting for
      reality.
- [ ] 2.6 Record the route before the status write; expose it in `GET /sms/{id}`, the
      delivery webhook and the admin conversation view.
- [ ] 2.7 Accept `force_sms` and a list of routes to skip; refuse an unknown name with 422
      naming it; give each 422 cause its own `error` key.
- [ ] 2.8 Migration: route column, class column, the durable rung ledger, the rate
      records, the disclosure records, the messenger suppression list. **Backfill `modem`
      on every message that already reached `sent`.** Verify on a copy of the production
      database that the backfill leaves no `sent`-or-later message with a null route.
- [ ] 2.9 Enumerating test over every path that creates an outbound message — today
      `app/api/router.py:29`, `app/telegram_poll.py:70`, `app/admin/router.py:229` and
      `:264`, `app/modem/manager.py:680` — that fails when one of them bypasses the ladder.
- [ ] 2.10 Modem evidence is gathered only over messages offered to the modem rung, and
      does not persist across a period with none offered.
- [ ] 2.11 Blacklist suppression counts modem-reported deliveries only.

## 3. Telegram user account (`tg_user`)

- [ ] 3.1 **Capture the real errors first**, before the classifier is written: on
      `+79851600019` and on a number known to have no Telegram account, record what
      Telethon actually raises for no-account, for privacy-restricted, for flood-wait and
      for a connection lost after the request. Store the captures with the change.
- [ ] 3.2 Wrap Telethon behind the route interface: login, session, resolve, send, undo the
      contact entry. No Telethon type crosses the interface.
- [ ] 3.3 Map each captured error to one of the four outcomes, citing the capture. Anything
      uncaptured is indeterminate.
- [ ] 3.4 Durable rate bounds and the atomic claim; test the restart case by restarting.
- [ ] 3.5 Session marked secret, excluded from backups and from git; 2FA set; a rehearsed
      re-login on the probe account, with the code withheld from inbound dispatch and from
      the alert channel.

## 4. MAX user account (`max_user`)

- [ ] 4.1 Capture the real errors first, as in 3.1, through PyMax.
- [ ] 4.2 Wrap PyMax behind the same interface: `search_by_phone`, `add_contact`,
      `send_message`, and the removal of the contact afterwards.
- [ ] 4.3 Test that any client failure or hang fails only this route and that the ladder
      still reaches the modem.
- [ ] 4.4 Same outcome mapping, same durable bounds, same session handling as section 3.

## 5. Accounts, presentation and answerability

- [ ] 5.1 Owner: a number per brand, two accounts on each. Record number, brand, messenger
      and account id in the settings of 1.3 — not in prose.
- [ ] 5.2 Record each account's presentation: display name, username, photo, description
      naming the service. Verify by looking at the account as a stranger sees it.
- [ ] 5.3 First-contact message identifies who is writing and why.
- [ ] 5.4 Replies reach the operator by the inbound path; a refusal suppresses messenger
      routes for that number without blacklisting it out of SMS.
- [ ] 5.5 Aggregate alert: N consecutive non-acceptances on a route, or zero acceptance
      share while messages are still offered. Plus the limited/logged-out alert.
- [ ] 5.6 Disclosure records queryable by number, so a person who asks can be answered.

## 6. The reachability door

- [x] 6.1 Owner's decision, taken 13.09.2026: **the answer spans every application's
      traffic.** The narrow alternative would tell an application only what it already
      knows. Normative in `number-reachability`; the legal question it raises is not
      closed by it and goes to the lawyer with the messenger accounts.
- [ ] 6.2 `GET /reachability/{phone}` behind `get_app_id`, the same credential
      `POST /sms/send` demands, with a test that an uncredentialed call is refused. The
      answer: per route, the last reach with its time and its evidence strength, plus
      blacklist state and when it was blocked. No boolean anywhere in the response.
- [ ] 6.3 Test that a number never offered to a route is answered differently from a
      number offered and never accepted. These are the two states with opposite remedies;
      an implementation that returns nothing for both satisfies a careless reading.
- [ ] 6.4 Test that the door contacts no vendor and consumes no rate allowance — assert on
      the route interface being untouched, not on a timing observation.
- [ ] 6.5 Test that the answer carries no `app_id`, no message text and no counts, for a
      number whose only traffic belongs to another application.
- [ ] 6.6 Migration: the append-only record of questions put to the door — asking
      application, number, time. Separate from the disclosure records of 2.8, which account
      for numbers sent to a vendor rather than numbers asked about.
- [ ] 6.7 Answer the reachability question in the admin console too, so the operator
      diagnosing "the customer says nothing arrived" reads it where they already are.

## 7. Verification

- [ ] 7.1 Run the suite and compare the failure list **by name** against the four known
      macOS failures, not by count: a fifth hides inside "four".
- [ ] 7.2 On the production host, prove the ladder to `+79851600019` only: a messenger
      rung carries a code, `GET /sms/{id}` reports the route, and the delivery webhook
      carries it.
- [ ] 7.3 Prove on the production host that a messenger-delivered message is `delivered`
      with delivery inferred and is **still** `delivered` after
      `delivery_timeout_seconds` has passed. This is the expiry defect; it cannot be
      proven by a unit test that does not run the sweep.
- [ ] 7.4 Prove the forced descent: `force_sms` on a number reachable in Telegram is
      carried by the modem.
- [ ] 7.5 On the production host, ask the door about `+79851600019` after 7.2 has run: the
      answer names the route that carried the code, the time, and the evidence strength —
      and asking it a second time changes nothing about the number.

02.10–03.10, секция 4 (max_user) — код построен, ветка feature/max-user-rung (ворктри .claude/worktrees/max-user-rung, коммит d479775, замок @max-user-rung): обёртка app/routing/max_user.py (PyMax 2.4.1 за интерфейсом Route; шаг-классификация без вендорской таблицы — её даёт только живой захват 4.1), носитель app/verification/max_user_carrier.py (зеркало tg_user: бренд-карта, шаблон, введение, durable-лимиты, леджеры, алерты), проводка routes/placement (PLACED_HERE, AHEAD_OF_THE_RULE — как tg_user, в правиле НЕ писать)/probes/config(max_session_dir)/requirements(brands.number_of_account — номер обязателен, PyMax авторизуется телефоном). Полный набор 1580 зелёных; укусы: 3 мутации (worded-routes, проводка placement, «не miss при нечитаемом поиске») — все краснеют; контракт PyMax сверен inspect'ом с установленным пакетом. ОСТАЁТСЯ: 4.1 живой захват ошибок с сессией аккаунта (владелец: MAX уже заведён на номере ГМ+, у SokolParking — номер Сокола; без захвата таблица опкодов не пишется сознательно), затем выкат и живая проба на +79851600019, настройка messenger_brands (сессии .db подписать руками), решение владельца о вписывании в маршруты приложений.

04.10, подпись сессии MAX (учётка ГМ+, +79998866822) — приостановлена владельцем. Установлено: (1) SMS-код MAX на номер НЕ высылался вовсе — входящих в модеме за 03-04.10 ноль, на телефон тоже не приходил (номер виртуальный, 999); (2) QR-вход (WebClient, QrAuthFlow) дошёл до стадии 2FA-пароля в первой попытке — аккаунт защищён 2FA (подсказка «Неточно»); (3) подтверждение нового устройства по QR требует на телефоне не просто скана, а подтверждения в уведомлении/кодах подтверждения MAX, и MAX дополнительно просит вставить SIM аккаунта — она стоит в модеме шлюза; владелец вынет сим, подтвердит и вернёт, «чуть позже». Инструменты: ~/макс-скрипт ~/.claude/tmp/maxqr.py (QR-цикл с файловым 2FA-паролем, PNG в /tmp/max-qr.png, пароль /tmp/max-pass.txt); deploy/max-sign-in.py в ветке (SMS+файлы) — SMS-путь мёртв, останется QR. После подтверждения: сессия data/max-sessions/gmplus.db → проверка TCP-клиентом (в maxqr.py уже есть) → захват 4.1.

Директива владельца 09.10 (живой кейс): сообщение 2873 (gmp_app → +79043576484, sms_out, оператор Йота) упёрлось в постоянный отказ SMSC 0x41 «incompatible destination» — ретраев нет, сообщение погасло, человек не получил ничего. Владелец: раз дестинейшн несовместим — лестница обязана достраиваться дальше (следующий рунг отправки: аккаунты мессенджеров). Требование к дизайну лестницы отправок: постоянный провал рунга доставки =.advance на следующий рунг, а не терминальный failed+alert; асинхронность исхода (отчёт приходит после того, как лестница уже остановилась на carried) — часть задачи.

05.11.2026, владелец: работа над шлюзом остановлена, задача отложена до пересмотра 05.12.2026. Ничего не закрыто — состояние на момент паузы сохранено.

28.11, из архивируемой SG-24 (дубль этой задачи). Ветки feature/reach-people-in-messengers и feature/max-user-rung и их ворктри удалены; коммиты найдены git fsck и закреплены локально: rescue/sg-4-messengers (30 коммитов, лестница /sms, ручка достижимости, tg_user; по её tasks.md закрыто 31 из 44; от master отстала на 314 коммитов, пробный мерж даёт конфликты) и rescue/sg-4-max-user (3 коммита поверх master того времени: app/routing/max_user.py, носитель, deploy/max-sign-in.py, тесты). В master из этой работы — только ступень tg_user лестницы верификации (SG-32). План 25.09 и полный хендофф — в SG-24 (backlog task view SG-24). Не забыть при возобновлении: подпись сессии MAX приостановлена владельцем 04.10; директива 09.10 о достройке лестницы после постоянного отказа не реализована; юридическое заключение — SG-11.

28.11.2026, СНЯТА владельцем, не выполнена: аккаунт MAX заведён в GM+, в шлюз его добавлять не будем; выбран вариант «архивировать целиком». Вместе с задачей отпали: лестница отправки через мессенджеры для обычных сообщений, дверь достижимости номера, ступень max_user и требование 09.10 о переходе к следующему маршруту после постоянного отказа SMS. В master из заявки остаётся ступень tg_user лестницы верификации (SG-32). Текст заявки: git show 8799fee:openspec/changes/reach-people-in-messengers/proposal.md (и tasks.md, specs/). Код — локальные ветки rescue/sg-4-messengers и rescue/sg-4-max-user, не тронуты, на удалённых репозиториях их нет. Захват контракта Telegram перенесён в tests/fixtures/tg-user/.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Ждёт тебя: ничего.

Сделано: задача снята владельцем 28.11.2026 и отправлена в архив; каталог заявки удалён, захват Telegram перенесён в тесты.

Найдено: обычный текст на МегаФон шлюз не доставляет и после снятия задачи (отказы 09.10–20.11: gmp_app 48, mprz_bot 8, turbo_route_bot 1).
<!-- SECTION:FINAL_SUMMARY:END -->
