---
id: SG-6
title: route-sends-by-operator
status: Done
assignee:
  - '@task/close-migrated'
created_date: '2026-09-25T11:59:00Z'
updated_date: '2026-11-28T10:51:53Z'
due_date: '2026-12-05'
labels:
  - migrated
dependencies: []
documentation:
  - backlog/docs/capabilities/doc-16 - outbound-routing.md
  - backlog/docs/capabilities/doc-17 - phone-verification.md
  - backlog/docs/capabilities/doc-5 - outbound-send.md
  - backlog/docs/capabilities/doc-3 - delivery-dispatch.md
ordinal: 6000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Why

The gateway has exactly one way to reach a subscriber: the modem. That was never a design
decision, it was the absence of one — and the assumption underneath it is that the SIM will
keep being allowed to carry this traffic. It has already been withdrawn once: this SIM has
been blocked before, and on 06.09.2026 at about 18:30 MSK messages bound for a МегаФон
subscriber began coming back `0x63` (service rejected) while every other operator delivered
normally in the same minutes.

A probe that day sent six messages to one operator-confirmed МегаФон number, differing in
wording, in alphabet, and in whether they carried a code at all. All six were rejected
identically. The cause is the sender's route to that operator. Nothing in the message and
nothing in this codebase can change it.

**The recurring event is not "МегаФон is refusing".** It is "the modem route stopped working
for some part of the estate", and its blast radius has been total before. A branch that
names МегаФон would encode the shape of one symptom; the next withdrawal would need code
again, during an outage, which is the worst moment to be writing any.

**Owner's decision, 08.09.2026:** the second route is not a second way to send SMS. It is
https://developer.ucaller.ru — a flash call, where the code is the last four digits of the
calling number. Our modem does not participate at all; the vendor's infrastructure calls the
subscriber's phone. It is therefore a way to deliver a *verification code*, and only that.

## What Changes

- **A verification stops being an SMS the application composes.** The application asks the
  gateway to verify a number; the gateway generates the code, chooses how to deliver it, and
  answers whether a code the person typed is the right one. This is the contract already
  drafted for `verify-by-inbound-contact` (renamed from `verify-by-inbound-code` on
  18.09.2026) — the same door, with a third method behind it. 🔴 **That contract was never
  sent to the parking developer**; the owner said so on 18.09.2026 and the earlier claim here
  was wrong.
- **A send acquires a route.** The modem stops being the only way out and becomes one route
  of three: Telegram's Gateway API, uCaller's flash call, and itself.
- **The paid way out is a ladder, not a route** — Telegram Gateway first, the flash call
  behind it — so that a subscriber the Gateway cannot reach costs nothing before the call is
  placed. Owner's decision of 18.09.2026.
- **Route selection is a configured rule keyed on the recipient's operator**, not a branch.
  Today it carries one entry — МегаФон to `[tg_gateway, flash_call]` — set without deploying code,
  and the *order* of that list is part of what is configured.
- **Spending on a paid route is an entitlement of the application, off by default.** Three of
  the four applications never send codes; today any active token could open a paid
  verification.
- **The text of an SMS-carried code comes from a per-application template**, and an
  application without one is refused rather than given wording the gateway invented.
- **The rule and both vendors' credentials live in `settings`**, marked secret, changeable
  without a restart. `.env` is at most a one-time seed and never the place a value lives.
- **A message that its operator's route cannot carry is failed at once**, not attempted and
  not silently rerouted. A flash call carries four digits and nothing else; free text,
  a link, or a multipart notice cannot travel it.

Explicitly **not** in this change, by the owner's decisions of 07–08.09.2026:

- **no automatic failover between the modem and the paid way out.** A route that starts
  failing does not reroute itself, in either direction. The ladder added on 18.09.2026 is not
  that: its rungs are both paid, its order is configured rather than discovered, it advances
  only on a rung *declining to carry* rather than on one failing after it accepted, and the
  spend ceiling that made escalation unsafe to talk about in the first place is now a norm of
  this change rather than a future one.
- **no migration of the other operators.** The modem keeps МТС, Билайн, Теле2 and the rest.
- **`verify-by-inbound-contact` (renamed from `verify-by-inbound-code`) is not edited by this
  change, but it now edits this one.** It was frozen on 08.09.2026 as the reserve path and
  unfrozen by the owner on 12.09.2026. On 18.09.2026 the owner decided its routes are rungs
  **inside `phone-verification`** rather than a capability of their own, so that change carries
  `MODIFIED` and `REMOVED` blocks against requirements authored here — including the removal of
  `A verification request names only the number, and the gateway answers with the method`, which
  its list-of-routes answer replaces. 🔴 **It must not be archived before this change**, or
  those blocks address requirements the living spec does not hold and merge silently into
  nothing; its `check-base.sh` and the registry row `sms-gate/20260918-04` hold that order.

## Measured, not quoted

From the gateway's own ledger on the production host, read on 08.09.2026. Two figures
carried in the first draft of this proposal were wrong and are corrected here.

⚠️ **`upper()` and `LIKE` in SQLite are ASCII-only.** `number_operators` holds МегаФон under
two spellings — `МЕГАФОН` (120 numbers) and `МегаФон` (57) — and a case-insensitive match
silently counts only one of them. Every figure below matches both spellings explicitly. The
first attempt at this table did not, and undercounted МегаФон by half.

Messages per month, by originating application:

| App | Jun | Jul | Aug | 01–08.09 |
|---|---|---|---|---|
| `sp_app` (parking) — total | 314 | 276 | 265 | 183 |
| `sp_app` → МегаФон | 55 | 94 | 46 | 77 |
| `gmp_app` — total | 29 | 178 | **297** | 71 |
| `gmp_app` → МегаФон | 6 | 36 | **63** | 18 |
| `mprz_bot` → МегаФон | 0 | 0 | 2 | 6 |
| `turbo_route_bot` → МегаФон | 12 | 4 | 0 | 1 |

**Half the МегаФон traffic is not the parking app.** In August — the last full month —
МегаФон received 111 messages, of which 46 came from `sp_app` and 63 from `gmp_app`, which
is growing (6 → 36 → 63). This is the fact that shapes the change: a flash call can serve
`sp_app` completely and `gmp_app` not at all.

**What each application sends** (448 `sp_app` and 368 `gmp_app` messages since 01.08):

| | `sp_app` | `gmp_app` |
|---|---|---|
| carries a four-digit run | 446 of 448 | 325 of 368 |
| carries a five-digit-or-longer run | **0** | 237 |
| carries a link | **0** | 19 |
| text length | 8–26 chars | 11–472 chars |

`sp_app` is one template, `SokolParking: ####`, and nothing else. `gmp_app` is free text.

**The refusal is heavy, not total.** Between 06.09 18:30 MSK and 08.09, 55 messages went to
МегаФон numbers: 49 failed and **6 were genuinely delivered** — real `+CDS` reports, with
`delivery_inferred = 0`, so not the sweep's inference. Roughly one in nine still gets
through, spread across both days rather than clustered before the block bit. That does not
save the channel — a confirmation code that arrives 11% of the time is unusable — but
"0 of 16" from the earlier note was a small sample, and the true shape is a filter, not a
wall.

**Cost.** uCaller charges 0,80 ₽ per verification (the landing page offers "from 0,4" at
volume; the docs' worked example shows `cost: 0.3`). At the three-month mean of 65 `sp_app`
verifications to МегаФон per month, that is **≈ 52 ₽/month**, against 2,92 ₽ per SMS at
P1SMS — the provider the first draft of this change was written around — which would have
been ≈ 190 ₽/month for the same traffic. The vendor's two free repeats per verification are
not charged.

## The single unverified link

**We have never proved that a flash call reaches a МегаФон subscriber.** The whole change
stands on it. Voice availability is not SMS availability: a busy line, a diversion, a
call-blocker app or a hidden-number filter each break a call where an SMS would have
arrived, and none of them show up until tried.

It costs one call to `+79851600019` (an operator-confirmed МегаФон number the owner has
released for probes) once an API key exists. **Task 1.1, before anything else is built.**

**The ladder of 18.09.2026 adds a second unverified link rather than removing the first.**
Whether that number is reachable in Telegram at all is equally unknown, and it decides which
rung ever runs in practice: a subscriber base with no Telegram is a ladder whose first rung is
always declined, paying for the check to learn nothing. The measurement the messenger session
called cheap and refused to take without permission — what share of these numbers is reachable —
is the same question, and it stays the owner's to give.

What is genuinely cheaper here is the *mechanism* probe, as opposed to the reachability one: the
vendor states that `sendVerificationMessage` is **"always free of charge when used to send codes
to your own phone number"**, so the Gateway rung can be proved end to end — code supplied by us,
`ttl`, delivery report, callback signature — for nothing, against the owner's own number, before
any balance is funded. That probe does not answer whether a *customer's* МегаФон number is
reachable; it answers whether our half works, which is the half we can fix.

Neither rung is proved by the other. A ladder whose first rung is unproven and whose second is
unproven has two ways to be void, and the tasks keep them apart.

## Checked against the messenger work, 12.09.2026

The owner parked this change on 11.09 to deliver codes over Telegram and MAX instead, with a
standing instruction to check with that work before returning here. Done 12.09; the facts below
came from that session, not from this code, and none of them is a decision.

**By mechanism, the messenger path covers the parking app completely.** It carries arbitrary
text including links (4096 characters on Telegram, 4000 on MAX), needs no prior binding — a
user account addresses a subscriber by phone number directly — and therefore works for a
*first* login, which is the parking case. It needs **no change in `sp_app` at all**: the ladder
sits behind the existing `POST /sms/send`, and the answer merely gains an optional "carried by"
field. Where a flash call serves `sp_app` and cannot serve `gmp_app` at all, this serves both.

**By share, nobody has measured it.** How many parking numbers are actually reachable on
Telegram or MAX is unknown. It is cheap to measure without sending anything, but it means
running live customer numbers through a third-party unofficial API, and that is the owner's
decision to give.

**This change's endpoint is not made redundant by it.** `POST /verifications` exists for one
reason that does not go away: with uCaller the code is born at the vendor — it is the last four
digits of the calling number — so the application cannot know it. For a messenger or an SMS
there is no such need.

⚠️ **Two conflicts the owner has to settle, and neither is resolvable from code:**

1. **Telegram's Gateway API is a direct competitor to uCaller and was not in this proposal.**
   Official, delivers a code by phone number with no bot and no binding, `checkSendAbility`
   *before* sending, `checkVerificationStatus` for the code the person typed, a TTL of 30–3600
   seconds, and roughly a dollar a month at the measured 111 МегаФон messages — the same order
   of price as uCaller's 0,80 ₽.

   Read from the vendor's own reference on 12.09.2026, because the first draft of this paragraph
   got it wrong and a peer session caught it. A confirmed sendability check is **not** free —
   *"If the ability to send is confirmed, a fee will apply according to the pricing plan"* — but
   it is not a second charge either: *"Within the scope of a `request_id`, only one fee can be
   charged. Calling `sendVerificationMessage` once with the returned `request_id` will be free
   of charge"*, and *"If a message is **not** delivered within the specified `ttl`, the request
   fee will be refunded automatically"*.

   So the axis that matters here survives the correction, in a narrower form: **an unreachable
   subscriber costs nothing either way** — a negative check is free, and a positive check whose
   message then fails to arrive is refunded. Against that, this change pays for a *placed call*
   and learns nothing about whether the person read the digits: `call_status: 1` means the call
   was made, which this proposal already states says nothing about the subscriber seeing the
   number. And the single unverified link above — whether a flash call reaches a МегаФон
   subscriber at all — is answerable here only by buying a balance and trying.

   The owner has seen this option and chose user accounts for the *messenger* work; that does
   not settle it for the paid fallback, which is this change.
2. **The messenger ladder's bottom rung is "SMS / uCaller" — automatic escalation into a paid
   channel.** This change forbids exactly that, by the owner's decision of 07–08.09, on the
   grounds that escalation without a spend ceiling turns a fault into an unbounded bill. The
   ceiling now exists as a norm here (see `outbound-routing`), so the two can be reconciled —
   but as written the two designs contradict each other, and the reconciliation is a decision.

**A new legal branch appeared that this change's Telegram note does not cover.** The user-account
route carries its own exposure — Telegram restricts an account on spam reports, naming links
among the triggers, first for days and on repeat permanently; the MAX library in question
declares itself an unofficial internal API; MAX's official client surface is an application-only
programme. Our own open branch (a bot asking for a phone number as grounds for login) is
untouched by their design and remains unresolved and waiting on a lawyer — both belong in front
of the same lawyer.

## The paid way out becomes a ladder, 18.09.2026

**Owner's decision, taken on the reconciliation above.** The competitor the messenger session
found does not replace uCaller and is not made to choose against it: it goes *in front* of it.
A verification for an operator routed to the paid way out first asks Telegram's Gateway whether
the subscriber can be reached there, and only a subscriber it cannot reach is worth the price of
a call.

The reason is the shape of the two vendors' billing, not a preference between them:

- **an unreachable subscriber costs nothing.** `checkSendAbility` refusing is free;
- **a reachable one costs one fee, and only one.** *"Within the scope of a `request_id`, only
  one fee can be charged. Calling `sendVerificationMessage` once with the returned `request_id`
  will be free of charge"*;
- **a code that does not arrive is refunded.** *"If a message is not delivered within the
  specified `ttl`, the request fee will be refunded automatically"*;
- **uCaller charges for a call that was placed**, and `call_status: 1` says nothing about
  whether anyone read the digits.

🔴 **What this is not: a free probe.** The vendor is explicit that *"if the ability to send is
confirmed, a fee will apply"*. The first draft of the messenger reconciliation got this wrong
and was corrected on 12.09.2026 against the reference; the correction survives here as a design
constraint rather than a footnote. A confirmed check is money already spent, so **every gate
that could refuse a verification — the blacklist, the per-number limits, the application's
entitlement, the spend ceiling — is evaluated before the ladder is touched at all**, and a
confirmed check is always followed by the send it paid for. A check that times out is worse than
either outcome: it may have been confirmed and charged at the vendor without our learning the
`request_id`, and such a fee can be neither spent nor refunded. It is counted separately,
because otherwise it appears only as a balance that drifts.

**What the ladder does not fix.** It widens how a *code* reaches a МегаФон subscriber and does
nothing at all for the applications that are not sending codes. `sendVerificationMessage` takes
a code and no message body, so `gmp_app`'s free text with links has no more of a field to travel
in than a flash call gave it. The cost to the other applications, stated below, is unchanged.

**What it adds that the call route never had: evidence.** The Gateway reports `sent`,
`delivered`, `read`, `expired` or `revoked`. The change's single unverified link — does a paid
route reach a МегаФон subscriber — becomes answerable from the vendor's own report on this rung,
and stays unanswerable except by asking a person on the other. The two rungs will therefore never
be equally well evidenced, and their success rates are not comparable quantities.

**What it costs in new failure points, honestly.** A second prepaid account that can run out; a
second credential that can be wrong; a second vendor that can be slow rather than refusing, which
turns the cheap rung off silently and shows up only as a bill. Hence: the balance floor is held
against each vendor separately, every alert names which vendor it is about, the spend ceiling
counts the two rungs together rather than each alone, and an abandoned ability check is counted.

## MAX advertises the Gateway shape and sells no product behind it, 21.09.2026

Task 2.9, read from the vendor's own pages on 21.09.2026. The owner was right about what
`business.max.ru` says, and the wording is **metadata, not a product page** — it lives in the
page head and nowhere in the page:

> `<meta name="description">` — *"Единая платформа для уведомлений по номеру телефона, кодов
> подтверждения, рассылок и автоматизации процессов через мини-приложения и чат-боты"*
>
> `<meta name="keywords">` — *"…уведомления по номеру, … подтверждение кода, альтернатива SMS,
> … 2FA в мессенджере…"*

The visible page sells four things and none of them is that: чат-боты, мини-приложения, каналы,
Цифровой ID. `dev.max.ru/docs/maxbusiness/selectionservices` names the same four as the whole of
what a verified profile may connect. There is no fifth door, no price list, no `sendCode`.

**Wall one — nothing in the API can address a phone number.** The reference at
`dev.max.ru/docs-api` addresses `chatId` and `user_id`; the string `phone` does not occur in it
at all (checked with `chatId` and `user_id` as positive controls, so the empty result is a fact
about the page rather than about the grep). Every mention of a телефон in that reference travels
**inbound**: the `request_contact` button, by which a person hands their own number to a bot they
have already opened. So the record of 12.09.2026 — *"в MAX номером адресовать нельзя"* — needs no
correction after all. It needed a citation, and now has one.

**Wall two — the contract forbids it outright, and this is the harder wall.** *Требования к
содержанию и функциональности Приложений Разработчиков*, `dev.max.ru/docs/legal/requirements`,
«Редакция от 16.12.25», clause 1.5 among the things a Developer is forbidden to publish:

> *"используют API либо иную техническую интеграцию с Программным обеспечением Компании для
> формирования, передачи или отправки **Авторизационных сообщений**, Транзакционных сообщений и
> Сервисных сообщений, а также для рассылки рекламных и маркетинговых или иных массовых сообщений
> пользователям, **за исключением случаев, прямо предусмотренных Договором с Компанией вне
> зависимости от наличия технической возможности**."*

And the term is defined to be exactly our traffic — *Правила размещения*,
`dev.max.ru/docs/legal/rules`, «Редакция от 11.06.26»:

> *"**Авторизационные сообщения** — сообщения, содержащие либо инициирующие передачу одноразовых
> кодов (в т.ч. QR-коды), токенов, ссылок, или иных данных, которые действительны для одного
> сеанса, операции или транзакции, и предназначены для аутентификации, идентификации или
> верификации при взаимодействии со сторонними информационными ресурсами."*

🔴 **The clause anticipates the workaround and closes it by name.** *"Вне зависимости от наличия
технической возможности"* means a route that happens to work is still forbidden — so no amount of
ingenuity with bots, channels or mini-apps turns this into a permitted rung. The single exception
is a *Договор с Компанией*: a negotiated contract, not a self-serve product. That is an owner
move (`partner_support@max.ru`, or the «Поддержка MAX для бизнеса» chat), and until such a
contract exists nothing on this rung may be built or asserted.

**The ИП gate, answered from the vendor and not second-hand.** The reported restriction — "since
August 2025 only Russian legal entities may create and publish bots, ИП and самозанятые excluded"
— is **not what the vendor's current pages say**, in either direction the task warned about:

> `dev.max.ru/docs/maxbusiness/connection` — *"Подключение к платформе MAX для партнёров и её
> сервисам — чат-ботам, мини-приложениям, каналам — доступно для юрлиц, ИП и самозанятых, которые
> являются резидентами РФ. Подключение к сервису Цифрового ID доступно только для юрлиц и ИП
> (резидентов РФ)"*, and *"Физические лица и нерезиденты пока не смогут пройти верификацию"*.
>
> The *Правила* define the Developer who publishes — footnote ¹ — as *"Юридическое лицо,
> индивидуальный предприниматель, … а также лица, применяющие специальный налоговый режим «Налог
> на профессиональный доход» (Самозанятые)"*.

So an ИП may publish bots, mini-apps, channels and Digital ID; a самозанятый everything but
Digital ID. Registering is not narrower than publishing here — the same three categories carry
both. The restriction as reported does not hold, and it is recorded as refuted rather than
carried forward.

⚠️ **Both quoted documents change silently by their own terms** — the *Требования* say so in
6.1: changes take effect on publication, with no notice. The edition dates above are what pins
this verdict; a re-read is cheap and is what should happen before anyone acts on it.

**Two facts found here that belong to `reach-people-in-messengers`, not to this change.** They
are recorded and deliberately not acted on from this branch:

- MAX *does* have a verification primitive, and it is the **inbound** shape our sibling change is
  named after: the `request_contact` button returns `attachments[].type: "contact"` with a payload
  `{vcf_info, max_info, hash}`, where `hash == HMAC-SHA256(access_token, vcf_info)` and `vcf_info`
  is a VCARD carrying `TEL;TYPE=cell:79990000000` — the number **without** a `+`, as uCaller also
  returns it. Matching the hash proves the person controls the number bound to their MAX account.
  It still requires the person to have opened the bot, so it is not a route we can initiate;
- the user-side terms, `legal.max.ru/ps`, forbid *"использовать без специального на то разрешения
  Компании автоматизированные скрипты (программы, боты, краулеры) … для взаимодействия с Сервисом
  и его функциональностью"*. That change's proposal records that **no** cited term permits an
  automated user account to carry traffic; there is now a cited term that **forbids** it absent
  permission. It belongs in front of the same lawyer as the rest of that question.

## The door that walks the ladder, 21.09.2026

Task 4.56 recorded that the Telegram rung could be selected and that nothing placed it. The
owner chose the expensive cure — build the door rather than withdraw the rung — and the
parenthetical claiming two other tasks blocked it turned out to be wrong.

**4.17 does not block, and the re-measurement is the reason to believe it.** The earlier
reading was taken from `ladder.walk`'s call sites; this one was taken from the door's
requirements, by assembling all four arguments `walk` demands out of what `app/` already
held — `rule.route_for` for the order, `gates.for_paid_ladder` for the gates,
`tg_carrier.carrier` for the one carrier that exists, and one new setting for the bound — and
driving the walk both ways. A confirming subscriber is carried and recorded with the vendor's
reference and cost; a declining one leaves the ladder skipping `flash_call` loudly and failing
with a reason that names both rungs. uCaller is only the second rung's **carrier**, and its
absence is the `absent` path that was built and guarded long before this.

Two questions were the owner's, because two specs contradicted each other in plain text and
each called its own answer the owner's. This change says the method reported is the rung that
actually accepted; `verify-by-inbound-contact` says the gateway never moves a verification to
another route by itself and that this "survives the ladder". **Settled 21.09.2026: the ladder
settles inside the selection and the answer names the rung that carried.** The two norms are
then not in conflict — what the neighbour forbids is a move after the consumer has been
answered, and there is none: the ladder is over before the reply leaves, which is also the
only reading under which "the response names a method rather than pending" means anything.

**Second decision, same day: a rung the rule does not name for that operator is carried
alone.** The Gateway rung is offered on a held token to any number, while the shipped rule
sends every operator but МегаФон to the modem — so a consumer can pick Telegram for a
subscriber the rule routes elsewhere, and the pick is honoured. The rule contributes the
continuation of the ladder and nothing else. One consequence is named rather than taken: an
entry set to `refuse` names no continuation either, so it does not block a rung a consumer
selected by hand. That is unreachable today — no shipped entry refuses — and it is the
owner's to reverse.

### What the measurement found that nobody had asked about

Three defects, and none of them was in the plan. The first would have blocked every Gateway
selection while looking like correct behaviour.

- 🔴 **the door's own `selected` row is money.** Both spend counters count every recorded rung
  on a paid route whatever its outcome — deliberately, because an ability check that never
  answered may have been charged without our learning its `request_id`. So the row the door
  wrote for bookkeeping already counted as a paid attempt *before this session*: selecting
  `tg_gateway` spent one unit of the ceiling and one of the subscriber's allowance while
  placing nothing. With a walking door it would have been a paid attempt aged zero seconds
  against a minimum gap of fifteen — and the per-number gate would have refused every single
  selection with `too_soon`, indistinguishable from a gate working properly;
- 🔴 **the consumer's claim would have won over the rung that carried.** `walk` marked the
  carrier with `select_route`, which writes only where the route is still null. Correct for a
  walk nobody claimed first; wrong for a door that must claim before spending, because the
  claim is what stops two selections from both buying the same code. The norm it would have
  broken was already guarded one layer down, and it would have come back through the door;
- 🔴 **a gate's refusal left the verification open with a route claimed and nothing placed** —
  4.56 again, one door further in.

### And one that was still open: the vendor is not told where to report — closed 21.09.2026

`tg_carrier` accepts a `callback_url` and nothing in `app/` supplies one, because no setting
holds this gateway's own public address. The signed-callback door, its verification and the
revocation sweep are all built and guarded — and if the vendor takes that address per request,
none of them can fire in production. What is measured is our side only: whether the Gateway
also accepts an account-side callback address is **not established**, and no capture speaks to
it, so the work starts with the vendor's own reference rather than with a setting. Entered as
task 4.57.

🟢 **Answered, and the answer was the awkward one.** The vendor's reference and the cabinet
were both read **by layers**, which is the discipline this change learnt the same day over
MAX's `<meta>` advertising:

- `core.telegram.org/gateway/api`, raw HTML. `callback_url` occurs four times in the whole
  page: once as a row of `sendVerificationMessage`'s parameter table — *"An HTTPS URL where
  you want to receive delivery reports related to the sent message, 0-256 bytes"* — and three
  times in the *Report delivery* prose, every one of them phrased around the request: *"When
  you include a `callback_url` parameter in your request"*, *"All reports submitted to your
  `callback_url`, **if you provided one***". The `<meta>` layer holds six tags and speaks to
  none of it;
- `gateway.telegram.org`, the account side, both of the layers that can be read without an
  account: zero occurrences of `callback` or `webhook` in the page's raw HTML, and zero in
  `/js/gateway.js` — the bundle that carries the cabinet's own behaviour, not the marketing
  page's. Its API-settings handler enumerates what it submits, `{account_id, ip_list}`, so
  the enumeration is exhaustive by construction rather than by reading. Positive control on
  the same file and the same grep: `ip_list` five times, alongside `revokeToken`,
  `getLogHistory` and `saveApiSettings`, which is the cabinet's whole vocabulary.

⚠️ **The negative names its layers.** What was not read is the cabinet behind the login — no
account is held from here — so the claim is "neither the reference nor the two public layers
of the cabinet holds a callback address", not "the vendor has no such setting anywhere".
Every reading the reference does offer points the same way.

So the address is ours to send on every message, and it now is: `tg_gateway_callback_base`
holds this gateway's public address, `tg_callback.url_for` assembles it over the door's own
`PATH`, and `placement.carriers_for` supplies it. Blank ships and stays legitimate — the rung
carries — and what blank costs is said out loud where the carrier is assembled.

🔴 **A trap the same reading turned up, and it is not about callbacks.** The one thing the
Gateway cabinet's API settings *do* hold is `ip_list`: an allow-list of addresses the token
may be used from. Nothing fills it today, and nothing here proposes to — but the day somebody
does, the address to put in it is this host's **egress** address, which is already known not
to be the one it looks like. An allow-list filled with the address someone assumes is ours
would refuse every verification, and the vendor's refusal would read as a credential problem.

**`sender_username` rode along and moved 1.11 rather than closing it.** The reference is
specific: *"Username of the Telegram channel from which the code will be sent. The specified
channel, if any, must be verified and owned by the same account who owns the Gateway API
token."* It is therefore not a display name of our choosing — the only lever on what the
subscriber sees costs a **verified channel** under the account that holds the token, which is
the owner's to obtain. The setting exists and reaches the vendor; the channel does not exist,
and what the vendor answers to one that fails its condition is unmeasured, because every
probe of it is a paid message to a real person.

## The rung this change routes away from could not carry, 21.09.2026

The whole of this change is about when to leave the modem. It turned out the modem was
never there to leave: `sms_out` was a name in the vocabulary, a route in the rule, and the
second entry in the shipped offer order — and nothing in the service could carry a
verification over it.

Measured before anything was written, and each of the four is its own absence:

- `placement.carriers_for` built exactly one carrier, `tg_gateway`. `ladder.walk` therefore
  met `sms_out` as a rung nothing carries — `ABSENT`, alerted about, advanced past, **to the
  dearer rung**;
- `probes.build_probes` built three probes and `sms_out` was not among them, so the registry
  could never offer it;
- `enqueue` had four call sites — the API, the admin console twice, and the restart resume —
  and not one of them belonged to a verification;
- so no row in this schema had ever carried a verification's code, and the requirement that a
  verification owns the message it creates had no message to own.

**Why it read as blocked for a week.** The carrier was bundled into task 4.17, whose other
half is the uCaller adapter, which is genuinely blocked on an account the owner has to open.
The bundle was never true of this half: the modem is this gateway's own hardware — no account,
no balance, no vendor. That is the same shape as the lesson of 20.09.2026, one level up: a
statement about *requirements* was taken from where a task happened to be filed.

**Three decisions were taken here, and the owner may overturn any of them.**

**The modem is placed by the gateway like every other rung it acts on.** `placement`'s comment
said the opposite — that the modem sender picks its own work up, and a ladder placing it would
place it twice — and described a mechanism nothing had built. The ladder was already the other
reading in code: `_MODEM_ROUTES` and the withholding rule of 20.09.2026 are a branch about a
modem rung standing **inside** a ladder, and under the old reading they were unreachable.

**The sender does not re-decide the route the ladder chose, and it learns that from the
database.** `_send_one` asks the rule afresh and refuses anything whose *first* rung is not
`sms_out` — so a verification the ladder placed on the modem *behind* a paid rung would have
been refused, naming `tg_gateway` in the reason, on a message already decided. The ownership
is a column on `messages` rather than a field on the queued item, because the restart resume
path builds its items out of rows alone: carried in the queue, the fact would be dropped by
the one path that re-sends, and the symptom would be a code refused on its retry.

**The rung is offerable — the owner's answer of 21.09.2026, task 4.17c — and the two
collisions that held it up are settled rather than accepted.** Registering the probe was four
lines; it was written and withdrawn the same hour, because measuring it showed a collision
nothing had named, and the withdrawal is what made both of these findable.

*`sms_in` is not retired, and it was only ever going to be because of a conjunction.* Both
probes were written on `modem.link_in_service`, which is two ports and-ed together, while
`sms_in` is dropped whenever anything earlier in the order proves itself: identical
preconditions meant `sms_out` proving was `sms_in` never being offered again — and `sms_in`
is the whole subject of the sibling change `verify-by-inbound-contact`. They are two
directions, and they are now two properties: `can_transmit`, the command port, for the
gateway sending; `can_receive`, the URC port, for the subscriber sending to us. A sender port
gone with the reader alive is a real state, and it is exactly the one in which asking the
person to text us is the right offer rather than the dear one.

*The routing rule is part of the rung's precondition, and it is read in the probe.* An
operator the rule diverts away from the modem must not be **offered** the modem: the answer
would be honoured — a rung the rule does not name is still carried, alone — and the code would
go out over the route that operator has been rejecting. That is this change's whole subject,
reached through the offer rather than through the ladder, and it would have looked like a
consumer's free choice. In the probe rather than at the door because `offer` has three call
sites and a rule read at each of them is a census, while a probe is asked once, about this
number, which is the shape of the question.

⚠️ **Both new properties were unguarded the moment they were written**, and that is worth
recording because it is the same shape as everything else here: every probe test runs against
a fake modem, so wiring `can_transmit` to the reader port and `can_receive` to the sender port
changed nothing anywhere. A guard on the real manager closes it.

🔴 **What this says about the guards that were green all week.** Everything downstream of an
`sms_out`-borne code — the template, its save-time validation, the refusal count, the
withholding rule — was built and guarded against a rung that could not carry. None of those
guards was wrong; every one of them was asked about a mechanism whose input never arrived.
That is the 21.09.2026 lesson in its second form: a guard reading what a layer *returns* is
blind to what never reaches it at all.

## Capabilities

### New Capabilities

- `outbound-routing`: which way out a message or a verification takes, what the rule is, in
  what order the paid ways out are tried, who is allowed to pay for them, where their
  credentials live, and what happens when the chosen route cannot carry what it was handed.
- `phone-verification`: verifying that a person holds a phone number — the request, the
  code, the choice of method, and the answer to "is this the right code".

### Modified Capabilities

- `outbound-send`: a message may now be refused before the modem is touched, because its
  operator's route cannot carry text.
- `delivery-dispatch`: the same per-application routes now carry verification outcomes as well
  as message statuses, and the two must not be mistakable for each other. The live capability
  fixes both the body and the rule that every status writer notifies, so carrying a second kind
  of thing over it changes it and cannot be left undeclared.

## What this costs the other applications

`gmp_app`, `mprz_bot` and `turbo_route_bot` do not send codes and cannot use either paid route:
a flash call has no text field, and the Gateway's verification message has no body of ours.
Their МегаФон traffic — about 70 messages a month and growing — will be **failed at accept
time** with a named reason instead of failing after the retry ladder. Owner's decision of
08.09.2026, taken with this consequence stated: the outcome is the same failure either way,
delivered sooner and with a reason a human can act on.

Two hazards follow, and both are tasks rather than prose:

1. **If МегаФон recovers and the rule is left set, those applications stay broken silently.**
   The refusal must be countable per operator, so the rule's cost is visible.
2. **The parking app must adopt the new endpoint before any of this helps a single person.**
   Until it does, МегаФон users get nothing new. The gateway side can be finished and
   verified independently, but the outcome for a customer waits on the parking developer.

## Open questions — design, not implementation

**All three of the questions this chapter carried are answered, and so is the entitlement the
critic round left open. The owner took all four on 18.09.2026**, and they are norms now rather
than questions:

1. **How long a verification stays open, and how many attempts it allows** — five minutes and
   five attempts, as settings. Both coincide with numbers the gateway already holds:
   `delivery_timeout_seconds` is 300 and `blacklist_threshold` is 5. 🔴 It also diverges from
   the contract already in the parking developer's hands, which states ten minutes; that
   letter is task 3.1 and it is the owner's to send.
2. **Where the SMS method's text comes from** — a per-application template, refused at accept
   when absent, with no built-in default. A default would be a wording decision taken silently
   for applications that do not share a voice.
3. **Where the routing rule lives** — `settings`, marked secret where it is a credential.
   `.env` was never a candidate once the code was read: `seed_from_env()` copies a variable
   into `settings` only for a key with no row, so it is a one-time seed and not a home.
4. **Whether spending on a paid route is an entitlement of the application** — yes, and off by
   default, including for a newly issued token.

**Nothing remains open. Both questions this chapter carried are answered:**

1. ~~**Whether a Gateway message that was accepted and then not delivered within its `ttl`
   escalates to a call.**~~ ✅ **Decided by the owner 22.09.2026: it does not.** The spec's
   default becomes a decision. The argument for escalating was real — the refund makes the
   attempt nearly free and the person is still at the barrier — and it loses on two counts: it
   is the automatic escalation into a paid channel this change refuses everywhere else, reached
   from the other side; and by the time the `ttl` has run out the person has already waited out
   that window, so a call afterwards is no longer the same attempt to log in. A fresh
   verification is the honest shape and it already works. See "Struck by the owner" below.
2. ~~**Which word survives for the flash-call route.**~~ ✅ **Decided by the owner 18.09.2026:**
   one flat field, names disambiguated — `flash_call` (the vendor dials), `call_in` (the
   subscriber calls our SIM), `sms_out` (our SIM sends), `sms_in` (the subscriber texts us),
   `tg_gateway`, `tg_user`, `max_user`, `app_bot`. `call` is retired outright and `modem` is
   retired in favour of `sms_out`. Applied throughout this change.

## Struck by the owner, 22.09.2026

A refusal is recorded by the owner before archiving, never by the session that found it. Four
tasks were put to the owner with their measurements and their costs, and struck. Their bodies
are kept here rather than deleted: the measurement behind each is what makes the refusal
reviewable, and a task that vanishes takes its evidence with it.

### 1.10 — the size of the Gateway balance

> - [ ] 1.10 **Now that 1.9 has left the IP restriction off, the balance is the only cap there is — keep it deliberately small.** A leaked Gateway token is spend authority at the vendor, and this change's spend ceiling does **not** protect it: the ceiling bounds what *our gateway* asks for, while a stolen token is spent without touching our gateway at all. The vendor-side balance is the only cap that applies, so it is the cap — a top-up sized to weeks, not to years

**Struck as an action of the owner's, and the reasoning is now a norm** (`phone-verification`)
rather than a task: the vendor-side balance is the only ceiling that applies to a stolen token,
because this gateway's own spend ceiling bounds what *this gateway* asks for and a stolen token
is spent without touching it at all. So the balance is held at weeks rather than years. There is
nothing for the code to do, and a norm outlives the change while a task does not.

Deliberately **not** paired with an alert on the balance falling: Telegram Gateway's
`remaining_balance` is readable only inside the answer to a billed `checkSendAbility`, so a
stolen token drains the account between our readings — and on a quiet gateway there are no
readings at all.

### 1.11 — what the subscriber sees on the Gateway rung

> - [ ] 1.11 **Settle what the subscriber actually sees on this rung, and whether we can change any of it.** The probe's message arrived from "Verification Codes" reading *"Your code is 1173"* — no branding of ours, and in English. `sendVerificationMessage` accepts no body, so the wording is not ours to set; the one documented lever is `sender_username`, a verified channel, and it was not tried. ⚠️ **Whether the text is always English or follows the recipient's Telegram language is NOT established** and must not be assumed either way. This matters beyond taste: the spec forbids the gateway inventing default wording on the modem route precisely because a code signed by something a person does not recognise reads as fraud — and on this rung we inherit exactly that, with no template to fix it. It is also half of what task 3.1 has to describe to the parking developer 🟡 **Half settled 21.09.2026 by the vendor's reference, and it moved the lever out of the gateway's hands.** `sender_username` is *"Username of the Telegram channel from which the code will be sent. The specified channel, if any, must be verified and owned by the same account who owns the Gateway API token."* So it is not a display name of our choosing: it costs a **verified channel** under the account that holds the token, which is the owner's to obtain and not a setting to flip. The setting now exists and reaches the vendor (`tg_gateway_sender_username`, blank by default, 4.57), so the moment a channel exists this is one save away. What the vendor answers to a channel that does not meet its condition is **not measured** — every probe of it is a paid message to a real person. The language question is untouched and still must not be assumed either way

**Struck, and what is known and what is not are both now norms.** The wording and the language
of that message are the vendor's and not ours; the single lever is `sender_username`, which
costs a **verified channel** owned by the account that holds the token, and the setting for it
already exists and reaches the vendor (`tg_gateway_sender_username`, blank by default). So
obtaining the channel is one save away at any later moment and blocks nothing.

🔴 **The language question is recorded as unestablished and is not to be assumed in either
direction.** It is not known whether the text is always English or follows the recipient's
Telegram language, every probe of it is a paid message to a real person, and it will be observed
for free the first time a Gateway verification runs in production (task 5.5).

### 2.6 — escalating an undelivered Gateway message to a call

> - [ ] 2.6 **Owner: whether a Gateway message that was accepted and then not delivered within its `ttl` escalates to a call.** The spec's default is that it does not — the fee is refunded and the verification fails with that reason — and nothing may be built as escalation until this is answered. The argument for escalating is real: the refund makes the attempt nearly free, and the person is still standing at the barrier. The argument against is that it is the automatic escalation into a paid channel this change otherwise refuses, arrived at from the other side

**Answered: it does not escalate**, which was the spec's default, and it is now a decision
rather than a default. The argument for escalating was real — the refund makes the attempt
nearly free and the person is still at the barrier — and two things settle it against.

It is the automatic escalation into a paid channel that this change refuses everywhere else,
arrived at from the other side. And the `ttl` is not seconds: by the time a Gateway message has
failed to be delivered within its window, the person has already waited out that window, and a
call arriving afterwards is no longer the same attempt to log in. A fresh verification is the
honest shape for it, and it already works.

### 2.8 — permission to measure Telegram reachability across our numbers

> - [ ] 2.8 **Owner: permission to measure what share of our numbers is reachable in Telegram.** It needs no message sent and costs nothing for an unreachable number, but it means running live customer numbers through a vendor. It is the measurement that decides whether the cheap rung is worth its check: a base with little Telegram is a ladder that pays to be declined before calling anyway
## 3. Agree the contract with the parking developer

**Refused: the measurement is not to be run.** It would mean passing live customer numbers to a
third-party vendor, which is a disclosure of personal data, and the decision is the owner's
alone. The ladder does not need it: a subscriber unreachable in Telegram costs nothing and is
carried to the call rung, which is the behaviour the ladder was built for.

What stays unmeasured is therefore named rather than quietly assumed: **how much latency and how
many requests are spent on a rung that mostly declines.** That is a cost of the refusal, and it
is accepted.

## Status

**Rewritten 08.09.2026** from the P1SMS draft of 07.09.2026, on the owner's decision to use
uCaller. **Critiqued 11.09.2026** — one round, both critics, seeded with the mechanical pass;
32 findings deduplicated to 20 and checked against the code before being accepted. Three were
corrected by that check: the unknown-operator hole is narrower than reported, because
`record_operator` is awaited before a message is created and resolves a first-time number
synchronously; what it did confirm is that the requirement claiming nothing is delayed cited
that same code as its evidence. The round added 22 scenarios and one capability delta
(`delivery-dispatch`), and it is closed — the ceiling is one round.

Two of its findings were left for the owner rather than written as norms: an entitlement
deciding which applications may spend on a paid route (today any active token can), and the
rewriting of tasks 5.2 and 5.3, which as written prove the change on live customer traffic. The
first is now a norm — see below. The second is still the owner's, and tasks 5.2 and 5.3 carry
it.

**Parked 11.09.2026, unparked 18.09.2026, and updated the same day** with the owner's answers to
all four open decisions and with the ladder. The intent is the one this change was written for —
get a code to a МегаФон subscriber without the modem — so this is an update to it and not a
change of its own.

🔴 **A second critic round ran on 22.09.2026, by the owner's decision, and the reasoning above
was the thing it overturned.** The sentence that stood here — "the ceiling is one round and it
was spent on 11.09.2026" — was true of a redaction that no longer existed: between that round
and this one the change unparked into a ladder, grew a door and a call rung, and took 66 new
scenarios, eight new requirements and some 1561 lines of spec over 7238 lines of new code. The
gate's rule is that the layer closes when a pass over the **final** redaction produces no
edits, and "the spec was fresh when the round was run" is not that. The round was one, narrow,
and a pair (`system-architect` + `gap-finder`), with its ceiling named before launch — two
workers, about $10 — and its target the norms written after 11.09 and the code that executes
them. It produced edits, so the premise above was wrong; it does not license a third.

Seven findings, every one verified against the code rather than taken on a reviewer's word, and
none refuted: money gates standing in front of the *free* modem ladder (found independently by
both critics, and enough on its own to make the capability refuse every stock-settings
verification on the day it ships); eleven bites named as the basis of a norm that exist in no
commit on any ref; the number's paid limits read-then-acted rather than decided in one act; a
carrier holding the ladder's bound as a duration instead of a deadline; the gateway's own number
handed out as data without a form check; "nobody is watching this balance" said only into the
log and only on an event; and a credential rotation silently dropping refunds in flight. One
critic's *remedy* was wrong where its finding was right — the spec had already reasoned that
remedy away — which is the whole reason a finding and its cure are checked separately. The
verdicts are kept beside the spec, whole, in `critique-2026-09-22-*.md`; the resolutions are
tasks 4.60–4.66.

**Five of the seven are built, on the same day.** The free-walk gates (4.61), the deadline
(4.63), the limits taken in one act (4.62), the gateway's own number normalised at the save
(4.64), and all eleven missing bites written and run (4.60) — 83 mutations, no survivors. The
remaining two are the owner's to decide and are not the session's to take: which channel says
"nobody is watching this balance" (4.65), and whether a rotated credential is honoured for a
grace period (4.66). The bites, in turn, found two holes of their own and re-aimed four
mutations; both are recorded against 4.60, because "a bite confirms" and "a bite searches" are
different claims and only the second is worth the money.

Also run, before the round and after the merge: `openspec validate --strict`, `check.py`, and a
diff of scenario names against the census taken before the merge — 135 before, 140 after, none
lost.

The vendor contracts behind the two paid rungs were taken from official references and neither
from a live sample:

- **uCaller**, read 08.09.2026 — satisfies the external-contract gate for `initCall`, `getInfo`
  and `initRepeat`. The `inboundCallWaiting` webhook is deliberately absent from this change:
  its payload fields are not in the documentation, and a parser for it may not be written from
  guesses.
- **Telegram Gateway**, read 18.09.2026 — `checkSendAbility`, `sendVerificationMessage`,
  `checkVerificationStatus` and `revokeVerificationMessage`, with their parameters, the
  `RequestStatus` / `DeliveryStatus` objects, the `ttl` range of 30–3600 s, the fee and refund
  rules quoted above, and the callback's `X-Request-Timestamp` / `X-Request-Signature` headers.
  Its callback *is* documented, which is why this change may specify verifying it where it may
  not specify parsing uCaller's.

**No live sample has been captured for either.** Tasks 1.3 and 1.6 exist to capture them, and no
adapter is written before they are.
<!-- SECTION:DESCRIPTION:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
The unverified links come first. The ladder has two rungs and each is unproven on its own:
everything below is worth nothing if neither a Telegram message nor a flash call reaches a
МегаФон subscriber. **Start with 1.5** — it is the only probe that costs nothing and needs no
funded balance.

## 1. Prove the links before building anything

- [x] 1.1 Owner: create the uCaller account and fund the balance — the first call fails without it. Where the credentials live is settled (2.3: `settings`, marked secret), so the account and the balance are now the whole of the blocking part
      🟢 **Done by the owner 22.09.2026** — the account exists and the balance is funded
      by card. The owner holds the API key and is ready to save it.
      ⚠️ **There is nowhere to save it yet, and that is the next session's first job.** No
      `settings` entry for uCaller exists: `Spec(` gives `tg_gateway_token` and no
      sibling. The entry is 2.3's — a secret in `settings`, never `.env`, because
      `seed_from_env` copies a variable only into a key with no row and is therefore
      already spent from the second start onwards.
      🟢 **The home exists as of 22.09.2026 — task 4.17d.** The reference was read by
      layers and the answer is **two** values, not one: `ucaller_key` (secret) and
      `ucaller_service_id`. The owner pastes each verbatim into the settings page; the
      gateway joins them into `Authorization: Bearer <key>.<service_id>` itself.
      🔴 **The earlier reading — "a single bearer string carrying both an API key and a
      service id", 08.09.2026 — was right about the header and wrong about what to
      store.** The vendor takes the pair three interchangeable ways and its cabinet hands
      the two values over separately, so a joined value would have put the dot in the
      owner's hands — and a bearer whose dot is missing or doubled looks *configured* on
      the settings page and arrives as a `401` on the first paid call. Reference captured
      verbatim in `captures/ucaller-reference-2026-09-22.md`.
- [ ] 1.2 Place one `initCall` to `+79851600019` (the operator-confirmed МегаФон number the owner released for probes) and confirm the phone actually rings and shows a number whose last four digits match the `code` we passed. **If it does not ring, the `flash_call` rung is void** — and that is now survivable rather than fatal, provided 1.5 and 1.7 show the Gateway rung carrying it
      ⚠️ **Narrowed by 1.3, not replaced by it.** The wire shapes are captured and the
      parser no longer waits on this. What only a live call can still answer: does a real
      handset ring, do the last four digits match the `code` we passed, what a charge
      actually costs (1.4), and whether a live failure to connect answers in the same
      shape the test number did. It remains the owner's call and it remains paid.
- [x] 1.3 Capture the live responses of `initCall` and `getInfo` verbatim into the change folder — the contract so far comes from the vendor's reference only, and no parser is written against a reference when a sample is one call away
      🟢 **Done 22.09.2026, both outcomes, for nothing.** Five answers in
      `captures/uc-1.3-*.json`, findings in `captures/ucaller-samples-1.3.md`: the
      credential self-test, `initCall`/`getInfo` for the reachable test number
      (`call_status: 1`) and for the unreachable one (`call_status: 0`).
      🔴 **And the first sample already broke what the reference would have been parsed
      into.** `initCall` for the unreachable number answers `status: false` with **no
      `error` and no numeric code** — carrying instead an allocated `ucaller_id`, the
      masked number, and our own code as a string under the very `code` key the
      documented error envelope uses for its number. A parser reading "not `status` →
      `code` is the error" gets `"1234"`; one reading "not `status` → nothing was
      created" throws away an authorisation that exists and has two free repeats. The
      norm is now in the spec: a refusal is told apart by the presence of `error`.
      ⚠️ Not observed at all: `call_status: -1`. Both outcomes arrived already resolved,
      so the bound on waiting for it still rests on the reference.
      🟢 **This was free and did not wait on 1.2.** The reference publishes test numbers:
      `79000000001` always succeeds, `79000000002` always fails as unreachable, and "все
      тестовые авторизации не будут тарифицироваться" — so both wire shapes, including
      `call_status: 1` and `call_status: 0`, can be captured against the live API for
      nothing as soon as the credential is in `settings`. Read 22.09.2026;
      `captures/ucaller-reference-2026-09-22.md` §8.
      ⚠️ What a test capture cannot show is a *populated* one: `phone_info` may be empty,
      a free authorisation presumably costs 0, and a parser written only against test
      answers has never seen a charge. Capture a real one too when 1.2 happens, and label
      which is which.
- [ ] 1.4 Confirm from the captured `getInfo` what `cost` and `balance` actually are for our account, and whether the 0,80 ₽ list price is what we are charged
      ⚠️ **The reference sharpens the question, 22.09.2026.** `getInfo`'s `balance` is
      documented as "Состояние баланса **до списания** этой операции" — the balance
      before this call was charged, so read as the current balance it is high by exactly
      `cost`, and a floor held against it fires one verification late. And `cost`'s type
      column says `bool` while its example carries `0.3`, which is a vendor typo worth
      not writing a parser to.
      🟢 **Half measured 22.09.2026:** the account holds **1000,00 ₽**, and it is
      identical before and after both test authorisations at `cost: 0.00` — so "test
      calls are not charged" is now a measurement rather than a promise, and `cost` is a
      number rather than the `bool` its type column claims. What is still unmeasured is a
      **charge**: the 0,80 ₽ list price is neither confirmed nor refuted, and at zero
      cost `balance` before and after a charge are indistinguishable, so the "balance
      before the charge" reading above cannot be checked on these samples either.
      🟢 **`getBalance` called 22.09.2026** — `rub_balance: 1000.00`, tariff `uni`
      («Единый»), the same number `getInfo` reports as `balance`, and the account stood at
      1000,00 ₽ after it. So uCaller's balance is pollable where Telegram Gateway's is
      not, and the inference from the missing `cost` field is not contradicted. ⚠️ It is
      still not *proved* free — a charge would only show on the next reading — and the two
      balances cannot be told apart on this account at all, because `getInfo.balance` is
      documented as the balance before the charge and there has not been a charge.
- [x] 1.5a Owner: open **gateway.telegram.org**, "Log in to Start", confirm in Telegram, then copy the token from `gateway.telegram.org/account/api`. 🔴 **This is a different door from the one that is shut:** the Gateway needs no `my.telegram.org` and no `api_id`/`api_hash` — those are the user-account route's, and their refusal on 18.09.2026 does not reach here. Costs nothing and unblocks 1.5 by itself
- [x] 1.5 **Prove the Gateway rung end to end for nothing, before any balance exists.** Free testing is tied to the login: *"you'll be able to send free verification messages to the Telegram account tied to the number you used to log in"* — so the owner logs in with the number the probe will target. Send a code we generated to it, with an explicit `ttl`, and watch the whole mechanism: the code we supplied arrives unchanged, the `delivery_status` moves, the callback is signed, `revokeVerificationMessage` withdraws it. **Done 18.09.2026 and it proved more than expected.** Our code arrives unchanged, delivery is `sent`→`delivered` in one second and `read` at 71 s, `request_cost` is 0 on an account whose `remaining_balance` is 0 — so the whole mechanism runs before any Fragment top-up. 🔴 **Revocation, however, is observably inert:** `ok/true` twice, message still on screen both times, `delivery_status` never `revoked`. Findings and their limits are in `captures/README.md`. Proves our half of the rung and nothing about a customer's reachability, which is 1.7
- [ ] 1.6 Capture the live `checkSendAbility`, `sendVerificationMessage` and callback payloads verbatim into the change folder, including the callback headers. The reference gives field names; the sample gives what is actually populated, and the signature cannot be verified against a document. **Half done 18.09.2026 — `captures/` holds `sendVerificationMessage`, `checkVerificationStatus` and `revokeVerificationMessage` with their notes. 🟢 **`checkSendAbility` arrived 20.09.2026 with task 1.7** — `probe-1.7-check-able.json` and `probe-1.7-check-declined.json`, both halves of it. Still missing: the callback — ⚠️ **which was said to ride with 1.9 for want of a public HTTPS address, and that was wrong: `sms.deralsem.ru` answers publicly from edge and reaches this house over the live `wg-burns` tunnel, so the callback can be captured as soon as there is a request to report on**.** Not tickable until both arrive
- [x] 1.7 Owner: fund the Gateway balance — *"To send messages to other Telegram users via the Gateway API, you'll need to fund your account"*, and the funding page routes through **Fragment**, not a card. That is the one friction this rung has that uCaller does not, and it is worth knowing before the account is opened rather than after. Then run `checkSendAbility` against `+79851600019`. **This is the Gateway rung's equivalent of 1.2 and it is a separate question from 1.5** — whether a МегаФон subscriber is reachable in Telegram at all decides whether the cheap rung ever runs, or whether every verification pays for a declined check before calling anyway. 🟢 **Done 20.09.2026, and it answered more than it asked.** The balance was funded through Fragment and both numbers went in one run, from derserver over the wire. **The subscriber is reachable: `checkSendAbility` against `+79851600019` confirmed, `request_cost: 0.01`, `remaining_balance: 99.99` — so the cheap rung runs.** The decline, captured for nothing against a real working number whose owner has no Telegram, is spelled **`PHONE_NUMBER_NOT_AVAILABLE`**; `DECLINE_ERRORS` is no longer empty and an ordinary unreachable subscriber no longer raises an alert. Three further findings, each of which contradicts something we had written: `remaining_balance` is the account's balance **only** in the answer to `checkSendAbility` (the send answered `0` while the account held 99.99 — 18.09 could not tell, because the account really was empty then), so Telegram's balance cannot be polled for free; revocation on the **paid** path is not inert after all — it sets `verification_status: expired`, though `delivery_status` still never becomes `revoked`; and one `updated_at` serves two delivery statuses, so it is no transition clock. 🟢 **The probe argument also became a measurement, which was the owner's condition of 20.09:** the vendor answers in **178–285 ms** over the wire against a `verification_probe_timeout` of 5 s — roughly eighteenfold headroom — so the probe stays as it is. Samples and the full reading are in `captures/README.md`
- [x] 1.8 Confirm from the captured `RequestStatus` what `request_cost` and `remaining_balance` are for our account, and confirm a refund appears as `is_refunded` by letting one message expire unread inside a short `ttl`. **Half done 20.09.2026:** `request_cost` is `0.01` per confirmed check and `remaining_balance` is real — but only in the answer to `checkSendAbility`, which is the billed call, so the balance cannot be read for nothing (recorded as a requirement in `phone-verification`). ⚠️ **The refund half is untouched and is now the weakest thing in the change:** `is_refunded` has been absent from ten captures running, no message has ever been left to expire unread, and the ladder's economics — "a confirmed but undelivered message is refunded" — rest entirely on one sentence of the vendor's reference. 🔴 **And it cannot be bought for `0.01` after all — the reference settles that too, 20.09.2026.** The refund hangs on non-**delivery**: *"If a message is successfully delivered within the `ttl`, it will not be refunded."* A confirmed `checkSendAbility` says the subscriber is reachable, and every message we have sent was delivered within a second — so there is no way to stage a refund deliberately. It is reached only by a subscriber confirmed reachable who then is not reached, which is a wild event and not a probe. **This task's refund half is therefore not work but a watch**, and the honest options are to wait for one in production or to close it with a named refusal
      🔴 **Closed 22.09.2026 by the owner: the refund half is struck and the watch is kept.**
      The first half stands measured — `request_cost` is 0.01 per confirmed check and
      `remaining_balance` is real. The refund half is not work and never was: a refund hangs on
      **non-delivery** within the `ttl`, a confirmed `checkSendAbility` says the subscriber is
      reachable, and every message this gateway has sent was delivered inside a second — so
      there is no way to stage one deliberately, and ten captures running have carried no
      `is_refunded`. Recorded rather than deleted: the ladder's economics rest on one sentence
      of the vendor's reference, and the spec now says so in those words. A row in the waiting
      registry carries the watch, with a probe that reads the database for the first refund
      actually recorded; it matures on its own if one ever arrives.
- [x] 1.9 **Decided 18.09.2026: the restriction stays off.** ⚠️ **Rewritten 18.09.2026 against live measurement: all three premises this task was written on are wrong.** (1) **The house does not egress from the house's address.** `home.deralsem.ru` resolves to `46.188.29.113`, but everything this host emits leaves from **`193.233.254.161`** — measured from the gateway itself against both a proxied and a direct destination, which answered the same address. That is `ffm`, a machine in the owner's own estate on a static address, and it is the **home router** that puts traffic there: neither this host's routing table nor anything in this repo does. The router also intercepts DNS — `gatewayapi.telegram.org` answers `198.18.13.246` on the house's link, an address belonging to that proxy rather than to Telegram, and naming the carrier's resolver explicitly returns the same fake answer, so the interception is on the path and not in the choice of server. (2) **There IS a tunnel, and this task's first reading of it was wrong.** ⚠️ **Corrected 18.09.2026 after the owner objected.** `wg-quick@wg-edge` is indeed `inactive` and `disabled` — but `wg-edge` is the placeholder name this repo's documentation uses, not the deployed one. The live tunnel is **`wg-burns`**: the house at `10.67.67.3`, edge at `10.67.67.1`, and `/etc/wg-tunnel-check.env` names it outright (`UNIT=wg-quick@wg-burns`, `PEER_ADDR=10.67.67.1`), so `reach-the-gateway-on-any-uplink`'s own watchdog is watching it and exiting zero. Edge serves **`sms.deralsem.ru`** from a server block of its own, proxying to `10.67.67.3` over that tunnel, and the name answers publicly from `178.250.157.233`. 🔴 **Reading a tunnel's absence off a placeholder name was the mistake, and it costs more than this task: 1.6's missing callback sample is no longer blocked for want of a public HTTPS address, and the captures note saying there is none is wrong.** What the tunnel does not do is carry egress — the house holds exactly one route into it, `10.67.67.1`. (3) **Edge would not present its stable address to Telegram anyway.** On `mprz.ru`, whose address is `178.250.157.233`, `ip route get 149.154.167.99` answers `dev wg0 src 10.66.66.2`, and `wg0`'s routes are exactly `91.108.4.0/22` and `149.154.160.0/20` through a foreign endpoint — so egressing the vendor calls through edge would show Telegram somebody else's address while showing uCaller edge's own. The candidate set that survives is therefore two, not three: **lock to `193.233.254.161`**, which costs nothing because it is already the address, at the price of a lock this repo can neither see nor be told about when the router's configuration moves under it; or **leave the restriction off** and let the vendor-side balance be the only cap, which is 1.10. ⚠️ **And the correction above strengthens the second rather than reopening the first:** now that the tunnel is known to be live, egressing the vendor calls through it is technically available — and it would show Telegram the foreign endpoint's address behind edge's `wg0`, which is somebody else's to change and cannot be allowlisted at all. ⚠️ **The restriction's shape is undocumented** — neither `core.telegram.org/gateway` nor the API reference mentions it at all — so whether it takes one address, a list or a CIDR has to be read off the cabinet before either option can be priced 🟢 **The owner chose to leave it off, and the argument that decided it is that the address is not ours to promise.** `193.233.254.161` costs nothing to allowlist because it is already the address, but it is held by the home router's configuration — which lives in no repository, in no history, and in nobody's changelog. A lock on it fails on the day that configuration moves, it fails silently, and the first witness is a verification code that was never sent. That is a worse failure than the one the lock defends against, because the defence it buys is already bought better by 1.10: a balance sized to weeks bounds a leaked token whatever address it is spent from. ⚠️ **This decision is cabinet configuration and lands as no requirement** — the gateway's behaviour does not change either way. What it does change is that 1.10 stops being a second cap and becomes the only one
- [x] 1.13 **Settle which field reports expiry, because our one sample and our one scenario disagree.** The spec's scenario watches `delivery_status.status` for `expired`; the 20.09.2026 capture put `expired` under **`verification_status`** while `delivery_status` read `delivered`. A gateway watching only the delivery field would have missed it. What is not established is whether the vendor's delivery vocabulary carries `expired` at all — that is a question for its reference, which has not been re-read against this. Costs nothing: it is a read, not a call. Until it is answered, nothing may be built that treats either field as the single authority on expiry. 🟢 **Answered the same day by re-reading the reference, and the answer is worse than the question.** Both vocabularies carry `expired` and they mean different things: `DeliveryStatus` is `sent`/`delivered`/`read`/`expired`/`revoked`, `VerificationStatus` is `code_valid`/`code_invalid`/`code_max_attempts_exceeded`/`expired`. The scenario was watching the right field all along — delivery expiry is the one the refund hangs on — and the sample was coherent, not contradictory. What the re-read bought instead is a named trap: **a bare `expired` is ambiguous between a refund and a shut code window**, and the spec now requires every reading of it to name its field
- [ ] 1.12 🔴 **The cheap rung does not survive a failover to the backup uplink, and that is a routing problem rather than an allowlist one.** Measured 18.09.2026 by real address bound to `wwan0`: `gatewayapi.telegram.org` and `api.telegram.org` both time out at fifteen seconds with no connection established, while `api.ucaller.ru` answers over the same interface in 0.17 s — so the interface carries traffic and it is Telegram specifically that does not arrive. The house reaches Telegram at all only through the proxy on the home router, and the backup uplink does not pass through it. Three consequences this change has to carry rather than assume away. The `tg_gateway` rung is unavailable for the whole duration of a wired outage, so the ladder spends its single acceptance bound (4.38) waiting on a rung that cannot answer before the `flash_call` rung is tried — and `flash_call` is reachable there, measured. The Gateway's signed callback cannot arrive over that uplink either, which bears on 1.6 and on whatever 1.9 decides. And the gateway's own Telegram alerting is dead in the same window, which belongs to `backup-uplink` rather than here, but which means an outage on this route reports itself to nobody. **The carrier is what drops it, and only it:** over the same `wwan0`, `cloudflare.com` answers in 0.34 s and `www.google.com` in 0.44 s, while both Telegram ranges — `149.154.167.99` and `91.108.56.130` — time out. 🔴 **And the owner has settled what that means, 18.09.2026: this is a defect, not a law.** The OpenWRT gateway at the house already exists and Telegram is fully reachable there — which is why the wired path works and why our probe over it succeeded. What is supposed to happen when the wire drops and `wwan-backup` fires is that the modem path is carried by WireGuard too. **It is not, and nothing on this host would make it so:** `ip rule` holds nothing beyond table 100 for the wired source address; a failover falls to the plain `default via 100.108.32.169 dev wwan0`; the only enabled WireGuard instance is `wg-quick@wg-burns`, whose single route is `10.67.67.1`; and `wwan-backup.sh` never touches WireGuard at all. ⚠️ **The fix is `backup-uplink`'s and not this change's** — it is the uplink that is missing its egress, and every other thing the gateway emits to Telegram during an outage is missing it identically, the operator alerts first among them. What this change owes is only to stop assuming: until that gap is closed, the `tg_gateway` rung is unavailable for the duration of a wired outage and the ladder must reach `flash_call` without spending its acceptance bound waiting on it. 🟢 **And a cheap fix is in view either way:** a route for Telegram's two ranges into `wg-burns` would reach edge, which already forwards exactly those ranges over `wg0` — which makes the rung uplink-independent, and which also puts Telegram's view of us behind an address nobody can allowlist, reinforcing what 1.9 decided

## 2. Decide what the proposal left open

- [x] 2.1 How long a verification stays open and how many wrong codes it tolerates. **Decided 18.09.2026: five minutes and five attempts, both settings.** They coincide with numbers the gateway already holds — `delivery_timeout_seconds` is 300 and `blacklist_threshold` is 5 — so a verification neither outlives the message carrying it nor answers "enough" differently from the blacklist. Propped from below by the free repeat, unusable sooner than sixty seconds, and from above by the vendor's ten-hour block on a number that asks too often. 🔴 Diverges from the ten minutes already stated to end users in the contract at the parking developer; task 3.1 carries that letter
- [x] 2.2 Where the SMS method's text comes from now that the gateway generates the code. **Decided 18.09.2026: a per-application template, refused at accept when absent, with no built-in default.** A default is a wording decision taken silently for applications that do not share a voice — `sp_app` is `SokolParking: ####` in 446 of 448 messages, the others are free text under other names, and a code signed by something a person does not recognise reads as the fraud it resembles. The template governs the `sms_out` route only: neither paid rung carries text of ours
- [x] 2.3 Where the routing rule and the credentials live. **Decided 18.09.2026: `settings`, with every credential marked secret.** `.env` was never a candidate once the code was read — `seed_from_env()` copies a variable into `settings` only for a key with no row, so it is a one-time seed and not a home — and a value there would need a restart to change, which drops sending sessions. Precedent for the secret flag is `alert_bot_token`
- [x] 2.4 Run `system-architect` and `gap-finder` on the delta. **Done 11.09.2026**, one round, both critics, seeded with `openspec validate --strict` and `check.py`. 32 findings deduplicated to 20, each checked against the code before acceptance; the accepted ones landed as normative requirements, not as prose. The ceiling is one round and it is spent
- [x] 2.5 Whether spending on a paid route is an entitlement of the application. **Decided 18.09.2026: yes, and off by default, including for a newly issued token.** Three of the four applications never send codes, so a default of on means the first mistake in any of them is billed rather than logged. It is not routing — the rule stays keyed on the operator alone — and a refusal for want of it is never reported to the application as a vendor failure, nor quietly carried over the modem instead
- [x] 2.7 **Which word survives for the flash-call route — DECIDED by the owner 18.09.2026.** One flat field, names disambiguated: `flash_call` for the vendor's call (our modem does not participate), `call_in` for the subscriber calling our SIM, `sms_out` for our SIM sending, `sms_in` for the subscriber texting us, plus `tg_gateway`, `tg_user`, `max_user`, `app_bot`. **`call` is retired outright** — it meant two different mechanisms in two changes — and `modem` is retired in favour of `sms_out`. Applied across this change's specs and tasks and in `verify-by-inbound-contact`; `reach-people-in-messengers` records it in its own task 1.1
- [x] 2.9 **Closed 21.09.2026 with a named refusal, and the refusal stands on two independent walls.** Read from the vendor's own pages that day; the whole record, with verbatim quotes and edition dates, is in `proposal.md` under "MAX advertises the Gateway shape and sells no product behind it, 21.09.2026". In short: the owner read the page correctly and the wording is **`<meta name="description">` and `<meta name="keywords">`** — *"уведомления по номеру телефона, кодов подтверждения"*, *"альтернатива SMS"*, *"2FA в мессенджере"* — while the page itself sells чат-боты, мини-приложения, каналы and Цифровой ID, and `selectionservices` names those four as the whole of what a verified profile may connect. 🔴 **Wall one:** no API method addresses a phone number — `dev.max.ru/docs-api` carries `chatId` and `user_id` and not one occurrence of `phone` (positive controls run, so the empty result is a fact about the page); every телефон in that reference travels **inbound**, via `request_contact`. The 12.09.2026 record needed no correction, only a citation. 🔴 **Wall two, the harder one:** *Требования*, «Редакция от 16.12.25», clause 1.5 forbids a Developer to publish an Приложение that uses *"API либо иную техническую интеграцию … для … отправки **Авторизационных сообщений**"* — defined in the *Правила* as one-time codes for authentication or verification against third-party resources — *"за исключением случаев, прямо предусмотренных Договором с Компанией **вне зависимости от наличия технической возможности**"*. The clause closes the workaround by name. The only door left is a negotiated contract, which is an **owner** move (`partner_support@max.ru`), not code. **The ИП gate is answered and the reported restriction refuted from the vendor, not second-hand:** connection and the *Правила* footnote ¹ admit юрлица, ИП and самозанятые (Цифровой ID: ЮЛ and ИП only); физлица and нерезиденты cannot verify at all. ⚠️ Both documents change silently by their own terms — the edition dates are what pins this, and a re-read is cheap

## 3. Agree the contract with the parking developer

- [x] 3.1 Settle the contract's shape here, then hand it over — **there is nothing to reconcile
      with.** 🔴 The owner said on 18.09.2026, twice, that the contract was never given to the
      parking developer: *«контракт отдадим, когда поймем, что и как по итогу»*. The earlier text
      of this task read the opposite from an artifact believed sent on 07.09.2026 and built four
      «divergences already in the developer's hands» on it; a draft that was written is not a
      draft that was sent, and every task that treated the difference as a negotiation was work
      against a party that does not yet exist. What survives is the substance, which is now ours
      alone to choose: plural `/verifications` rather than singular `/verify`; a lifetime of five
      minutes rather than ten (2.1); the verification id in a field distinct from `id`; and the
      method vocabulary, settled by the owner on 18.09.2026 as one flat field — `sms_out`,
      `sms_in`, `call_in`, `flash_call`, `tg_gateway`, `tg_user`, `max_user`, `app_bot`.
      Settled 21.09.2026 by reconciling the four against the code rather than by
      choosing them again, because all four were already built: `/verifications` is
      plural on every one of the four doors (`app/api/router.py`);
      `verification_ttl_seconds` ships at **300 s**; the push carries
      `verification_id` and **no `id` at all** (4.15a); and `routes.ALL_ROUTES` holds
      the eight names flat, with `rule` validating against exactly that set. So the
      task closed as a sverka, as the handoff predicted.
      🔴 **What the sverka found is a fifth substance nobody had named, and it is
      recorded as 3.4:** the number a subscriber must dial or text reaches the
      application only inside an English `instruction` string. The four settled items
      were all about vocabulary and shape; this one is about whether the application
      can put a Russian screen in front of a person at all, and it is not ours to
      settle alone.
- [ ] 3.2a Then write the integration contract with real examples and hand it over, once the shape is settled and not before — the owner's condition of 18.09.2026. Until `sp_app` adopts it, no МегаФон subscriber sees any improvement
      🟡 **Half done, and the half that remains is not ours.** The document is written:
      `docs/verification-api.md`, 21.09.2026 — the four doors with real request and
      response bodies, the push, the four vocabularies (routes, statuses, check
      outcomes, confirmation methods), and the semantics a consumer would otherwise
      discover by shipping. **Handing it over is the owner's act**, his condition of
      18.09.2026, and this task stays open until he has done it.
      English, like `docs/delivery-webhook.md` — the closest analogue and the other
      document in `docs/` that calls itself an integration contract. `ru`-only
      `verification-rungs.md` is addressed to whoever runs the gateway; this one is
      addressed to a developer outside it. **Decided by me; the owner may overturn it**,
      and the Russian half is mechanical to add if he wants one.
      Held to the code by `tests/test_verification_contract_doc.py` — 17 guards, bitten
      by 25 mutations with no survivors, half of them played against the *code* rather
      than the document, because a contract that only guards its own prose rots in the
      one direction that matters. The guards already earned themselves: the first draft
      of the poll's field table was missing `created_at` and `confirmed_at`.
- [x] 3.2 Quote no invented number in the contract. **The draft carries TWO placeholders, not one** — `+79001234567` in the JSON example and `+7 900 123-45-67` in the screen copy — and both must go before it is handed over. (An earlier note here said one of them had gone out in the frozen `verify-by-inbound-code` contract; nothing went out — see 3.1.) The fix is not "use the real one": **for the call method there is no gateway number at all** (the vendor calls, from a number nobody knows in advance), and for the SMS method the gateway does not hold its own MSISDN anywhere in its settings. The contract SHALL name digits only if the gateway holds them as configuration, and otherwise say the sender is the gateway's SIM
      Closed 21.09.2026 the only way that survives the next draft: the contract prints
      **no telephone number anywhere**, and the rule is enforced on the *shape* of a
      number rather than on the two strings the old draft happened to carry — the next
      placeholder will be different digits, and a guard listing yesterday's passes on
      tomorrow's. `test_the_document_prints_no_telephone_number` fails on any run of
      five or more digits; its paired positive control fails if the document stops
      explaining that `gateway_msisdn` ships blank, because a document that had merely
      gone quiet about numbers would satisfy the first guard perfectly.
      Where digits are genuinely needed the contract points at the `instruction` string,
      which the gateway interpolates from `gateway_msisdn` — the one place the estate
      holds them as configuration, exactly as this task requires.
- [x] 3.3 Confirm with the developer whether `sp_app` can receive a webhook, or will poll. Both are supported; the answer decides which one is documented as the recommended path
      **Decided by the owner 22.09.2026 without waiting for the answer, because the
      recommendation is ours and not theirs: polling.** Both paths stay supported and neither
      is deprecated. The reason is the threshold, and the threshold decides whether any
      МегаФон subscriber ever sees an improvement — polling asks nothing of `sp_app`: no
      public address, no signature check, no handling of a push that arrives twice. And the
      screen is already open in front of the person, so a poll a second inside a five-minute
      window is tens of requests rather than load. `docs/verification-api.md` renamed the
      section that was called "Polling is the floor" to say what we recommend rather than
      what is merely possible.
- [x] 3.4 🔴 **The number the subscriber must dial or text reaches the application only inside an English sentence.** `RouteOffer` is `{route, instruction}`, and `instruction` is built in `routes._instruction` by interpolating `gateway_msisdn` into an English template — "Call {number} from the number being verified…". The gateway does not translate it: `docs/i18n.md` covers the admin UI and nothing else, and there is no gettext anywhere in `app/verification/`. So an application whose person reads Russian has two options and both are bad — show them English, or re-word it and have nowhere to read the digits from but a regular expression over our prose. **The remedy is a field, not a translation:** the estate holds the number as configuration and can hand it over as data, leaving the wording to the application that owns the screen. Additive, so no consumer breaks. **Owner's call**, because the contract's substance was settled by him on 18.09.2026 and this is a fifth item added to it; named here rather than built so the decision is his. Until it is decided, the contract says so in as many words — `docs/verification-api.md`, "The instruction is English"
      ✅ **Decided 22.09.2026: the field is added.** `RouteOffer.number` carries the address
      as data beside the sentence, filled on the rungs that ask the subscriber to reach us
      (`call_in`, `sms_in`) and `null` wherever the gateway is the one that acts — on those
      there is nothing to dial, and an address handed back would invite an application to
      send somebody to a number that is expecting nothing.
      **Additive, and guarded as a property of the schema rather than claimed in prose**:
      `RouteOffer` still constructs without the field. That guard is written against the
      model directly and deliberately — the door always passes the field, so every guard
      driven through HTTP stays green whether the default exists or not, and the promise
      would break with the whole suite passing.
      `bite-the-number-as-data.sh`, four mutations: the field assembled and then dropped at
      the door (implemented-but-unreachable, the shape this change has paid for three
      times), the number handed back on **every** rung, the field disagreeing with the prose
      — worse than no field, because an application will trust the data — and the default
      removed. Contract updated: the example carries the field, and the paragraph asking the
      developer to "say so if you need them as data" is replaced by an instruction **not** to
      parse digits out of our prose, which would make our wording an unwritten contract that
      breaks the day somebody improves a sentence.

## 4. Implement, tests first

🟢 **The base capability's core is being built in `verify-by-inbound-contact`, by the
owner's decision of 19.09.2026 — do not build it twice.** Landed there already: the
`verifications` and `verification_rungs` tables, the `verification_ttl_seconds` /
`verification_max_attempts` / `verification_retention_days` settings, and the store's
conditional confirm, attempt limit, ownership scoping, expiry sweep and retention
(`app/db/queries.py`, `tests/test_verification_store.py`). The doors and the route
chooser follow there.

What stays here: everything vendor-side — the uCaller and Telegram Gateway adapters,
the callback signature, the `sms_out` template, the cost ledger's vendor half, and the
operator routing rule itself. Those are blocked on accounts and balances (1.1, 1.7)
rather than on code.

- [x] 4.1 Test: a verification for an operator the rule routes to `flash_call` is not picked up by the modem sender, and one routed to `sms_out` is
      🔴 **Half of this is now a live hazard rather than an open test, and it was created
      by 4.6a.** The modem sender refuses anything whose **first** rung in the rule is
      not `sms_out`. A verification the ladder deliberately routed to a modem rung
      standing behind a paid one would therefore be refused by the sender — the ladder
      chose `sms_out`, and the sender asks the rule instead of asking what was chosen.
      🔴 **Closed by 4.17b on 21.09.2026, and the prediction in this task was right
      about the hazard and wrong about the carrier.** The carrier was never 1.1's to
      unblock — the modem needs no account — and the fact the sender has to honour does
      not ride on the queued item at all: it is read from `messages.verification_id`,
      because the restart resume path re-enqueues from rows and would drop anything
      carried in the queue. `tests/test_the_modem_rung_carries_a_code.py` holds it,
      including the restart shape and the positive control that ordinary free text on
      the same rule is still refused.
      **What is left of this task is its first half** — that a verification for an
      operator the rule routes to `flash_call` is not picked up by the modem sender —
      and at **placement** it is unreachable by construction, measured 21.09.2026 and
      re-checked 22.09.2026 against the same three files: `sms_carrier` is the only thing
      that creates a verification-owned message, it runs only where `ladder.walk` walks to
      `sms_out`, and `placement.ladder_from` returns either the rule's own list from the
      chosen rung onwards or the chosen rung **alone**. A guard written against placement
      is green and empty.
      🔴 **The one state that does reach it was written 22.09.2026, and the answer in it
      is the opposite of what this task predicted.** The state is *time*: the ladder reads
      the rule when it places and the sender reads it again when it sends, and between
      those two reads lie a queue, a retry backoff and the restart resume path. An
      operator moved wholly onto the paid rungs during an outage is exactly the change
      made inside that window, and every code already queued for them then belongs to an
      operator the rule routes to `flash_call`. The sender carries it — the owner's
      decision of 21.09.2026, task 4.17b — because refusing it would fail a code for a
      rule that changed after the person was told to expect it, and spend the
      verification's one placement to say so.
      Built and bitten: `test_a_rule_re_pointed_after_placement_does_not_strand_the_code`
      in `tests/test_the_modem_rung_carries_a_code.py`, with the positive control that
      ordinary text on that same re-pointed rule is still refused, and four mutations in
      `bite-rule-repointed-after-placement.sh` — one of which leaves 4.17b's own guard
      green and reddens only this one, which is what earns it its place. The norm and its
      scenario are now in the spec rather than only in this note.
      🔴 **Struck by the owner 22.09.2026 — the first half, and the task closes with it.** The
      behaviour it asks for was decided against by name on 21.09.2026, so it cannot be satisfied
      and not for want of work. What stands in its place is the norm that the rung is honoured
      for the whole life of the message, its scenario, its guard and its four mutations.
- [x] 4.2 Test (positive control): a plain send to any operator not in the rule still goes over the modem, unchanged
      Taken **in the same file and the same session as 4.6**, not after it: three times
      on this change a guard has stood green over a place nothing could reach, and the
      last two were caught only because a positive control sat beside them. Four
      controls carry it — an operator with no entry (`*`), a number with no
      `number_operators` row at all (`?`), the identical МегаФон send once its entry is
      rewritten to `sms_out`, and the two undiverted sends asserting `attempts == 1` and
      a PDU actually handed to the modem. The third is the one with teeth: it is the
      same message, the same harness and the same modem as the refusal beside it, and
      the only thing that differs is the rule.
- [x] 4.3 Test: the rule matches `МЕГАФОН` and `МегаФон` identically, and matches a name with surrounding whitespace. **This test fails on any implementation built on SQLite `upper()`/`LIKE` or on `==`**
- [x] 4.4 Test: a number with no row in `number_operators` takes the default route without waiting for a lookup, and the missing operator is recorded
      `tests/test_send_path_operator_lookup.py`. 🔴 **"Without waiting" turned out to
      name the DOOR and not the gateway, and settling that was the owner's**
      (20.09.2026): the application's answer does not wait, the sender does, under a
      bound of its own. Taken literally — nobody waits anywhere — this task would have
      **defeated 4.6 on the message 4.6 exists for**: the first text ever addressed to a
      МегаФон subscriber would be routed against an empty cache, take the `?` entry,
      which ships pointing at the modem, and go out over the route that operator has
      been rejecting. The test named for that race is the first in the file.
      The recording half is `messages.routed_route` + `messages.routed_operator`, written
      by the sender at the moment it decides — the only moment both facts are true
      together, since a later lookup fills `number_operators` in and would make the
      message look as though it had been routed for an operator nobody knew at the time.
      **Two columns rather than one, and that is the guarantee:** `routed_operator IS
      NULL` alone cannot tell an unresolved operator from a row older than the column,
      while `routed_route IS NOT NULL AND routed_operator IS NULL` is exactly "routed
      without a known operator".
- [x] 4.5 Test: the operator lookup being unreachable fails nothing and delays nothing
      Same file. "Delays nothing" was **not** held before today — every send of an
      unresolved number waited `voxlink_timeout` at the door — and it is asserted on the
      clock rather than on a mock: a bound living inside the thing being waited for is
      not a bound, and `voxlink.lookup` fails open on `httpx` errors only. Stated as a
      run of twelve sends rather than one, because the failure is cumulative: a bound
      spent per message turns a dead lookup into a queue that never drains, and one
      message cannot show that.
- [x] 4.4a Implement the division of waiting — the door spawns the lookup, the sender resolves under `operator_lookup_bound`
      Entered as its own task for the reason 4.14a and 4.6a were: 4.4 and 4.5 are test
      tasks, and what they needed did not exist.
      `app/api/router.py` spawns `record_operator` with a strong reference instead of
      awaiting it; `ModemManager._operator_for` reads the cache and, only where it holds
      no operator at all, waits on the lookup under `operator_lookup_bound` (its own
      setting, 5 s — `voxlink_timeout` bounds how patient one HTTP call is, this bounds
      how long a message may sit in a single-file queue while its way out is decided).
      **A stale row is used as it stands:** it still names an operator, refreshing it
      changes no decision this rule can make, and every send behind it would pay.
      Expiry, a raise and an answer naming nobody are one outcome — `?` answers.
      🔴 **The suite reached the real network for the first time in its life, and that
      was this task's doing.** `record_operator` used to be awaited only at the door,
      which most tests bypass; now the sender calls it, so every send of an unresolved
      number made an HTTP request — slow where voxlink is unreachable and
      **non-deterministic where it is not**, which is how one existing test went red
      against somebody else's database. Closed by `conftest._no_real_operator_lookup`,
      which replaces the name `httpx` **inside `app.lookup.voxlink`** and nothing else:
      the first attempt set `AsyncClient` on the shared module object and took the
      Gateway adapter's transport down with it, in nine red tests.
      Ten mutations in `bite-lookup.sh`, all red — among them one that survived the
      first round and was right to: NULL and blank are not the same test, and the fold
      that makes a blank operator absent exists for the writer that has not been written
      yet.
- [x] 4.6 Test: arbitrary text addressed to an operator routed to `flash_call` is `failed` at once with a reason naming the operator, notifies the app, alerts the operator, issues no AT command and consumes no retry
      `tests/test_send_path_refuses_an_uncarryable_route.py`, fifteen tests, each of the
      five claims asserted separately — four of them can hold while the fifth does not.
      Thirteen mutations in `bite-send-refusal.sh`, all red.
      🔴 **Two of those thirteen survived the first round, and what they found was
      real:** declaring `tg_gateway` able to carry words, and making an unknown route
      carry everything, left every send-path test green. The send path asks "is this
      item assigned to me?" before it asks "could the assigned route carry it?", so the
      declaration only ever decided the wording of the reason — a second filter above it
      swallowing the mutation, which is the failure `_gates.md` names. The remedy was to
      assert the declaration where it lives (`routes.carries`) rather than through a
      path that dominates it, plus one test on the wording the declaration feeds
      directly. A third survivor is benign and left alone: deleting the `rule.refuses`
      branch still refuses, because the general path refuses identically — it is kept
      for the empty-list case and for a reason an operator can act on.
      ⚠️ The verification half of this mechanism is **task 4.1 and is not reachable
      yet**: no carrier enqueues an `sms_out`-borne code, because that is task 4.17.
      When it lands, the guard below refuses it on any operator whose first rung is
      paid, and 4.1 is what must catch that.
- [x] 4.6a Implement the refusal on the send path — `rule.route_for` called from `_send_one`, before `encode_submit` and before the modem gate
      Entered as its own task for the reason 4.14a was: 4.6 is a test task, and the
      mechanism under it did not exist at all. `rule.route_for` was called from nowhere
      on the send path, and the requirement it serves was marked `[unbacked]`.
      **This is the first change on this branch that alters live behaviour.** Plain text
      to a МегаФон subscriber stops going out: the shipped rule routes that operator to
      `[tg_gateway, flash_call]`, and neither rung has a field for words. The owner chose
      it as the next task on 20.09.2026 knowing that.
      🔴 **The alert is raised by `refusals.record` on the `routing` event, not by
      `_finally_fail`.** `_finally_fail` notifies `send_error`, which ships **off** — a
      refusal carried only by it is silent on exactly the installs that have the rule in
      force, which is all of them. This is the trap task 4.25 already caught once.
      **The send path is the missing producer of the refusal count.** Until now
      `refusals.record` had one caller, `ladder.walk`, which has no live caller of its
      own; the seventy-odd refusals a month the count was built for are these.
      Where each piece sits: `routes._CARRIES` and `routes.carries` declare what a route
      can carry (absent means cannot — the three messenger routes have no adapter and no
      wire contract anybody has read); `ModemManager._refuse_what_the_rule_routes_elsewhere`
      reads the operator from the cache without waiting for a lookup, reads the rule live,
      and refuses unless the **first** route named is `sms_out`; `ModemManager._refuse`
      counts first and fails second, so that the record that outlives the message is the
      one written under the fewer assumptions.
      ⚠️ **Written on the assumption that the door resolves the operator first, and
      that assumption lasted one task.** It was true here: `record_operator` was awaited
      before `create_message`, so the cache always held the row by the time the sender
      read it. 4.4a removed that, and moved the resolving into the sender under a bound
      of its own — see 4.4. Nothing in this task was wrong; the reason it was safe moved.
- [x] 4.7 Test: an application-supplied code is rejected by `POST /verifications`
      The mechanism was already there and already guarded — `refuse_a_supplied_code` in
      `app/api/schemas.py`, and the inherited
      `test_an_application_supplied_code_is_refused`. Bitten rather than believed:
      disarming the validator reddens. What the inherited guard did not say is that the
      refusal happens **before** a row exists, so a request rejected late would leave the
      number carrying a live code nobody asked for. Said now, with the positive control
      that a request naming only the number is still accepted.
- [x] 4.8 Test: `call_status: 1` does not confirm a verification; only a correct code at `/check` does
      Held twice and at two altitudes, because one of them alone is satisfied by a carrier
      nothing calls: `test_a_placed_call_does_not_confirm_the_verification` drives the
      carrier, and `test_a_placed_call_leaves_the_verification_awaiting_a_code` drives a
      real `POST /verifications/{id}/route` through the registry, the rule and placement
      and then reads the row. Bitten by mutation 3 of `bite-flash-call.sh`, which reads a
      failure to connect as a placed call and turns eight guards red.
- [x] 4.9 Test: `call_status: -1` that never resolves within the bound is recorded as unknown, not as success and not as failure
      🔴 **Unknown needed a word of its own, and the ladder did not have one.** Every
      existing outcome is wrong here in an expensive direction: advancing buys the same
      code at the other vendor while this call is already placed and paid for, and failing
      tells the application the code is not coming while a phone may be about to ring. So
      `ladder.UNRESOLVED` with its own branch — the ladder stops and the verification stays
      pending on its own deadline.
      ⚠️ **And this is the ordinary case on this rung rather than the exotic one.** The
      vendor takes "от 1 сек до 1 минуты" to decide; the ladder's whole patience ships at
      ten seconds, and a person is standing in front of a synchronous HTTP request for all
      of it. Waiting longer is not available.
      🔴 **What is therefore NOT built is learning the outcome afterwards.** A
      `call_status` that resolves in the vendor's fortieth second is read by nobody: the
      rung keeps its `unresolved` row and its `ucaller_id`, and the verification ends on
      its own deadline unless a code is checked. Closing it is a sweep over open
      `flash_call` rungs inside `announce_verification_outcomes`, which is the one pass
      that already sees every ending and already asks a vendor (`_withdraw_outstanding_message`).
      Named in `flash_carrier`'s docstring and given task 4.17e rather than left to be
      discovered.
- [x] 4.10 Test: a confirmed verification cannot be confirmed twice; an expired one cannot be confirmed; wrong codes exhaust the attempt limit and further checks are refused even when the right code follows
      🔴 **Two of the three conditions were held by a second filter and nothing said so.**
      `status = 'pending'` and `attempts < ?` can each be deleted from the confirming
      update with the suite green: a terminal verification has had its code nulled, so the
      update fails on `code = ?` instead. Measured, not reasoned. The guards therefore put
      the code **back** into a terminal row before offering it — the only way to assert
      about the condition that is not the one already proved. The day destruction is
      deferred, which is what 4.30 is about, the guarantee would otherwise be held by
      nothing.
      The attempt-ceiling branch turned out to answer wrongly in a reachable state; that
      is 4.10a.
- [x] 4.11 Test: two verifications open at the same time for one number do not share a code
      🔴 **The guard was hollow and the mechanism unguarded entirely.** The inherited
      `test_two_open_verifications_for_one_number_do_not_share_a_code` asserts what
      `open_codes_for` reports and never that the second code *differs*: replacing the
      door's `_new_code(await queries.open_codes_for(phone))` with `_new_code(set())` left
      the suite green.
      The obvious replacement would have been barely better — with ten thousand codes two
      random draws collide once in ten thousand runs — so the source of digits is scripted
      inside `app.api.router` and the collision made certain. Paired with the control that
      a code live on **another** number is no collision, or the door would exhaust its
      hundred draws on a busy gateway.
      🔴 **The handoff's reachability question is answered yes, by measurement.**
      `POST /verifications` refuses only a blocked number and a ladder that can prove
      nothing; the vendors' per-number window (4.12) is evaluated when a rung is walked,
      not when a verification is opened. The guard is not hollow for want of the state.
- [x] 4.10a Answer an exhausted-by-a-lowered-ceiling verification with the word that is true
      Found by 4.10 and fixed here, because a test task must not carry an implementation.
      The attempt ceiling is a **setting**: lowering `verification_max_attempts` while
      verifications are open leaves rows pending with more attempts spent than the limit
      now allows, and `check_verification`'s explaining branch answered `expired` for them
      — inside their own deadline, which is the one thing that had not happened. It now
      asks the database whether the deadline has passed (the row's times were written by
      SQLite's clock; comparing them against this process's is the two-clock mistake every
      conditional update in that module avoids) and answers `no_attempts_left` otherwise.
      **A row both out of time and out of attempts is called `expired`** — the deadline is
      the older word and the one the application was told at creation, so it is the one
      the person can see the truth of on their own screen. A choice, guarded as one, and
      the owner may overturn it.
- [x] 4.12 Test: a second request for the same number inside the vendor's per-number window is refused by us with a wait reason, and no vendor call is placed
      Both halves, and the second one could not be asked until 22.09.2026: until the call
      rung existed, "no vendor call is placed" passed against a gateway that had no way to
      place one. Four guards in `tests/test_the_call_rung_is_reachable.py`, driving real
      HTTP through the real registry, rule and placement and counting `ucaller.init_call`
      itself — the refusal naming the wait, no rung recorded and no verification left
      hanging, the window holding the **whole ladder** rather than the call rung alone
      (a second request selecting Telegram is refused before either vendor is contacted),
      and the positive control that a request after the window is called. **Eleven
      mutations bite**, in `bite-window-from-the-door.sh`.
      ⚠️ **Found while doing this: the requirement's backing note named `bite-limits.sh`,
      and no such file has ever existed here** — not in the working tree, not in any
      commit reachable from any ref. The enforcement's seven named mutations were never
      saved as a script and cannot be re-run. The note has been corrected to say so; whether
      that script gets written is the owner's call, and it is not blocking.
- [x] 4.13 Test: a repeat inside the free window uses `initRepeat` and keeps the same code; a retried vendor call carrying the same idempotency key does not place a second call
      🔴 **The first half may have no subject. Measured 22.09.2026: `initRepeat` over GET
      answered `405`,** where the same GET form worked for `getService`, `initCall`,
      `getInfo` and `getBalance` in the same series. Two readings and the measurement does
      not separate them. **Both have since been tested, and the answer is
      settled: the method is unavailable to this account.** POST with `{"uid":…}` and
      `Content-Type: application/json` — the reference's own form — answered `405` too;
      and on 22.09.2026 at 08:01 a fresh authorisation was raised on the test number,
      left for sixty-five seconds, and then `getInfo` and `initRepeat` were called **in
      one command, back to back**: the vendor reported `repeatable: true` and
      `repeat_times: 2`, and refused `405` in the same breath. So it is not the window,
      not the HTTP method, and not the allowance — the vendor codes those `11` and `12`
      and returned neither, ever. Why is invisible from outside: tariff, a cabinet
      setting, or a mechanism being retired. Captures: `uc-1.3-getInfo-window-open.json`
      beside `uc-1.3-initRepeat-405.json`. ⚠️ **The first half of this task is therefore void rather than unwritten, and
      striking it is the owner's to do** — a refusal is recorded by the owner before
      archiving, not by the session that found it. The spec has been brought in line
      meanwhile: the free repeat is written as unavailable, the operative path is a new
      paid verification with a changed identifier, and the gateway is forbidden to call
      `initRepeat` while it answers `405` or to present a repeat as free. Nothing is
      blocked by this — the safe path was already the one the requirement mandated for
      want of a sample. The only avenue left is the vendor's cabinet or support, which is
      the owner's too. Detail in `captures/ucaller-samples-1.3.md`.
      The second half — idempotency via `unique` — is untouched by this: `unique` has
      never been passed in any capture.
      🟢 **The second half is now the whole of this task**, and it is buildable: `unique`
      is a UUID v4 we generate and send, and nothing about it depends on the vendor's
      repeat.
      ⚠️ **And `getInfo` is not stable for one `ucaller_id`:** the same authorisation read
      minutes later came back `repeatable: false` with **no `repeat_times` field at all**
      (`captures/uc-1.3-getInfo-unreachable-later.json` beside the first). A reader that
      treats `repeat_times` as present because `repeatable` once was `true` breaks on an
      ordinary expiry rather than on a vendor fault.
      🔴 **Struck by the owner 22.09.2026 — the first half, and the task closes with it.** The
      free repeat is unavailable to this account and that is separated by probe rather than
      supposed; the spec already mandates the safe path, so nothing was ever blocked by it. The
      only avenue left is the vendor's cabinet or support, which is the owner's. A row in the
      waiting registry carries it with a probe that re-asks `initRepeat`: if a tariff, a cabinet
      setting or support ever opens the method, it comes back on its own rather than being
      remembered.
      **The second half is built and bitten**, and it is now the whole of the task: the
      idempotency key is derived from the attempt row's id, survives a restart and has the
      vendor's UUID v4 shape — three guards in `tests/test_ucaller_adapter.py`.
      ⚠️ **What is deliberately not built is a reader for `exists`.** The vendor sets it only
      when `unique` was passed, `unique` has been passed in no capture, so the field has never
      been observed — and the external-contract gate forbids behaviour on an unobserved field.
      It is also unreachable today: nothing retries `initCall`, and nothing calls a carrier
      twice for one rung row, so a guard on it would be green and empty. Both facts are in the
      spec, and the sample arrives for free with the first paid probe (task 1.2).
- [x] 4.14 Test: a vendor authentication failure or an insufficient balance alerts the operator and reroutes nothing over the modem
      `tests/test_vendor_failure_spares_the_modem.py`, five mutations in
      `bite-modem.sh`. 🔴 **The handoff's premise was wrong and measuring it is what
      caught it.** It read "the behaviour already holds, only a guard is missing".
      It does not hold in the shape that sentence implies: driven directly,
      `ladder.walk` **does** carry a verification over an `sms_out` rung after the
      vendor refused us — measured before a line of the test was written. What
      actually holds is narrower and is what the requirement names: **automatic
      failover is absent.** The rungs walked are exactly `rule.route_for`'s answer,
      the gateway appends nothing, and the rule in force names no modem rung behind
      the paid ladder. A modem rung behind a paid one is configuration with an
      operator's name on it, and the positive control asserts the gateway carries it
      — without that control, every other assertion here would pass on a modem
      carrier nothing could ever have reached.
      🔴 **The first stand was hollow in the way this change keeps rediscovering:**
      the second paid rung carried, so the ladder stopped there and a mutation
      appending `sms_out` to the walk left all four tests green. The stand now lets
      nothing carry — which is also the real shape of the day the norm is for: a
      rotated token refuses `tg_gateway` and `flash_call` has no adapter yet (1.1).
      The out-of-credit half rides the same walk: running out has no captured error
      string in eleven samples, so it arrives as an `ok: false` the gateway cannot
      place — `unclassified`, loud, advancing as past a decline, and never onto the
      modem.
- [x] 4.14a Implement the withholding of a modem rung that stands behind a rung whose vendor refused **us** — the owner's decision of 20.09.2026, taken on the question 4.14 opened
      Entered as its own task rather than folded into 4.14: 4.14 is a test task, and
      what the measurement under it found was a **behaviour** nobody had specified.
      `ladder._MODEM_ROUTES` and the withholding branch of `ladder.walk`; the rung is
      recorded with the new outcome `withheld` rather than skipped, because a rung that
      vanishes from the row list is a verification whose failure has no reason on any
      screen. No second alert: the refusal already woke the operator with its vendor
      named.
      🔴 **The norm is narrow on purpose, and the positive control is what holds it
      there.** It turns on who the vendor refused and nothing else — a decline of the
      *subscriber* still falls through to the modem the rule names, because that is a
      statement about one person rather than about this gateway. A mutation widening the
      condition to every advancing outcome turns that control red. `WITHHELD` needs no
      migration: `verification_rungs.outcome` carries no CHECK constraint.
- [x] 4.15 Test: a verification outcome pushed to the application is distinguishable from a message status push, so a verification id cannot be read as a message id
      🔴 **The answer was no, and the code was wrong — see 4.15a.** The body named its kind
      (`"object": "verification"`) and still carried the verification's number in `id`, the
      field the message contract names its own subject in. `failed` and `expired` are words
      both bodies use, so a receiver keyed on `id` and `status` — the whole of the older
      contract — acted on it and marked an unrelated message. The guard reads the message
      contract off a **real** message push rather than off a remembered description of it,
      because the description is what rots. Five mutations bite, including one that moves the
      message contract underneath the guard, and one that gives the verification body a
      `message_id` carrying the same number — which body-to-body comparison alone cannot see.
- [x] 4.15a Implement the distinction: the verification push carries its subject in
      `verification_id` and no `id` at all
      Not a second field beside `id` — `id` is gone from the body. A verification number
      sitting in `id` is readable as a message identifier whatever else the body says, and the
      requirement forbids exactly that. Measured on a file-backed database: message 1 and
      verification 1 collide from the first row of each table, so the two spaces overlap at
      once rather than eventually. The push has never reached a customer — the verification
      door is not on `master` — so no live receiver is owed a migration.
- [x] 4.16 Implement the routing rule as a typed `settings` entry per 2.3, with МегаФон as its only initial entry and its value an **ordered list** — `[tg_gateway, flash_call]` — as data, not as a branch, and with no `app_id` in the rule
      Built 20.09.2026 as the typed setting `operator_routes` in
      `app/verification/rule.py`. Two entries name no operator — `*` for an
      operator with no entry and `?` for one that could not be resolved — and
      `refuse` is a way of declining rather than a way out. Matching is NFKC +
      strip + `casefold`, in Python and never in SQL. Eight mutations bite.
- [x] 4.17 Implement the verification endpoints, the code store and the uCaller adapter against the samples captured in 1.3
      The endpoints and the code store landed with the doors; what this task still owed on
      22.09.2026 was the uCaller half, and it is built in two pieces against the samples of
      1.3 rather than against the reference alone.
      **The wire** — `app/verification/ucaller.py`, below the credential it already held.
      `initCall`, `getInfo`, `getBalance`, both envelope shapes, the vendor's error codes
      split by *who the refusal is about*, and the idempotency key. 40 guards in
      `tests/test_ucaller_adapter.py`, 14 mutations in `bite-ucaller-adapter.sh`, no
      survivors.
      **The rung** — `app/verification/flash_carrier.py`, plus `ladder.UNRESOLVED`, a probe,
      an entry in `placement.carriers_for` and `PLACED_HERE`, and the instruction the person
      is given. 20 guards in `tests/test_flash_call_carrier.py`, 8 in
      `tests/test_the_call_rung_is_reachable.py`, 18 mutations in `bite-flash-call.sh`.
      🔴 **`initRepeat` is absent from `VENDOR_METHODS` as a value a test reads**, not as a
      habit: the spec forbids calling a method that answered `405` with the repeat window
      open, and a list the exclusion is readable from is the difference between a decision
      and an omission.
      🔴 **The door was minting `0000`.** Four digits, and outside uCaller's stated range of
      0001–9999 — so one verification in ten thousand could not have used this rung at all
      and would have advanced to another one silently, which is the failure this whole
      change exists to remove. Fixed at the producer (`_new_code` redraws) rather than at
      the rung, because a guard at the rung makes a rung unavailable for a bug of ours.
      ⚠️ **Reachability was asked before it could be answered the way 4.56 answered it.**
      `tests/test_the_call_rung_is_reachable.py` drives real HTTP through the real registry,
      rule and placement, including the crossing — a МегаФон subscriber the Gateway declines
      is called instead, two vendor identifiers against one code. Four of its eight guards
      are red under mutations 15–18, which are the four ways the rung could have shipped
      looking finished.
      ⚠️ **What is not built is the outcome that arrives after the ladder's bound: 4.17e.**
- [x] 4.17e Learn the outcome of a call the vendor had not decided within the ladder's bound
      Split out of 4.17 on 22.09.2026 and closed the same day. The vendor takes up to a
      minute to set `call_status`; the ladder waits ten seconds because a person is in
      front of a synchronous request — so `unresolved` is this rung's ordinary ending, and
      until this existed it was permanent: the subscriber the vendor could not reach
      watched the verification expire rather than being told the call failed.
      `flash_carrier.resolve_outstanding`, run from `announce_verification_outcomes` — the
      one pass that already sees every way a verification can end and already asks a
      vendor. **First in that pass, before expiry**, because an ending learned in the same
      interval the window ran out in would otherwise be reported as "expired", which is the
      one thing that did not happen.
      🔴 **The money is settled whether or not anybody is still waiting.** A verification
      that expired while the vendor was thinking still owes its rung a `cost`: the weekly
      reconciliation (5.4) compares what was recorded against what the balance fell by, and
      a charge with no row is exactly the disagreement it exists to find. What is *not*
      overwritten is the ending such a verification already had.
      ⚠️ **The give-up is an age and it lives in the query**, not a story told about the
      rung: past the verification's own lifetime the answer can change nothing a person
      sees, so the rung stops being chased and keeps saying `unresolved` — truthful, and
      one request per sweep cheaper for ever against a vendor that rate-limits per IP.
      9 guards in `tests/test_the_call_outcome_that_arrives_late.py`, 11 mutations in
      `bite-late-call-outcome.sh`, no survivors. Two of them found real holes first: the
      sweep's balance reading was watched by nobody, and the age bound was asserted only
      through SQL nothing drove.
- [x] 4.17a Implement the Telegram Gateway adapter against the samples captured in 1.6 — `checkSendAbility`, `sendVerificationMessage` carrying our own `code` and a `ttl` taken from the verification's remaining lifetime, `revokeVerificationMessage`, and the signed callback. `checkVerificationStatus` is deliberately not used: the attempt counter stays here
      Built 20.09.2026 in `app/verification/tg_gateway.py` (the three vendor calls, the
      tolerant parser, and `callback_verifies`) and `app/verification/tg_callback.py`
      (the door, mounted at `POST /verifications/tg-callback` with no application token,
      because the vendor holds none). 45 tests across
      `tests/test_tg_gateway_adapter.py`, `tests/test_tg_callback.py` and
      `tests/test_route_probes.py`; sixteen load-bearing guards checked by mutation.
      ⚠️ **Implemented is not reachable.** `check_send_ability` and
      `send_verification_message` have **no production caller** — the ladder that drives
      them is 4.16 and the route chooser, and neither exists yet. Everything downstream
      of a message the vendor already took is live; nothing yet sends one.
- [x] 4.17b Implement the `sms_out` rung — the carrier, the message it creates, and the sender honouring what the ladder chose
      Split out of 4.17 on 21.09.2026 because the rest of 4.17 is the **uCaller** adapter
      and is blocked on 1.1, while this needs no account, no balance and no vendor: the
      modem is ours. It had been read as blocked for a week on that bundling alone.
      `app/verification/sms_carrier.py` composes from the application's template, creates
      the message with `verification_id` set, records the routing, and queues it. A
      missing template is `INCAPABLE` rather than `DECLINED`: a decline is a statement
      about the subscriber, and a rung that appears to decline everybody is a rung taken
      out of the rule for the wrong reason.
      🔴 **`placement.PLACED_HERE` was wrong and the ladder already knew it.** The comment
      there said the modem sender picks its own work up and a ladder placing it would
      place it twice — a mechanism nothing had built. Meanwhile `ladder._MODEM_ROUTES`
      and the withholding rule of 20.09.2026 are a branch about the modem rung standing
      **inside** a ladder, and under that reading they were unreachable. The modem is now
      placed like every other rung this gateway acts on.
      🔴 **The hazard 4.1 named is closed, and not where 4.1 expected.** The sender asks
      the rule afresh and refuses anything whose **first** rung is not `sms_out`, so a
      verification the ladder placed on the modem *behind* a paid rung would have been
      refused — naming `tg_gateway` in the reason, on a message the ladder had already
      decided. The ownership is read from the **database**, not from the queued item: the
      restart resume path builds its items out of `messages` rows alone, so a fact
      carried in the queue would be dropped by the one path that re-sends, and the
      symptom would be a code refused on its retry.
- [x] 4.17c **Owner: whether a consumer may choose `sms_out`, given that offering it
      retires `sms_in`.** Registering the probe is four lines and was written and
      withdrawn on 21.09.2026, because measuring it showed a collision nothing had
      named: `_sms_in_probe` and an `sms_out` probe hold on exactly the same thing,
      `modem.link_in_service`, and `sms_in` is dropped whenever anything earlier in the
      order proved itself. The shipped order names `sms_out` second and `sms_in` last,
      so `sms_out` proving is `sms_in` **never being offered again** — and `sms_in` is
      the whole subject of the sibling change `verify-by-inbound-contact`. Two more
      collide and neither is settled: the offer is not filtered by the routing rule, so
      the rung would be offered for the one operator the rule diverts away from it; and
      an application with no template would be offered a rung that cannot compose its
      code (4.47). Until this is answered `sms_out` is reachable only as a **ladder
      continuation** — a rule naming it behind a rung that can be chosen — which is what
      backs 4.27 today.
      🟢 **Answered «можно» by the owner, 21.09.2026, and the two collisions are settled
      rather than accepted.**
      **`sms_in` is not retired.** It was only ever going to be because both probes were
      written on `link_in_service`, which is the *conjunction* of two ports. They are two
      directions and now two properties on the manager: `can_transmit` (the command port)
      for `sms_out`, `can_receive` (the URC port) for `sms_in`. The state that keeps
      `sms_in` alive is a sender port gone with the reader alive — exactly the state in
      which asking the person to text us is the right offer rather than the dear one.
      ⚠️ Both properties were unguarded when first written: every probe test runs against
      a fake modem, and wiring each to the *other* port left the whole suite green. Held
      now by `tests/test_link_visibility.py` on the real manager.
      🔴 **The rule is part of the precondition, and it is read in the probe.** An
      operator the rule diverts away from the modem is not offered the modem: the answer
      would be honoured — a rung the rule does not name is carried alone, the owner's
      other decision of the same day — and the code would go out over the route that
      operator has been rejecting, reached through the **offer** rather than through the
      ladder. In the probe rather than at the door because `offer` has three call sites
      and a rule read at each is a census; a probe is asked once, about this number.
      The operator is read from the cache and never looked up: the application's answer
      does not wait for enrichment, and a number with no row takes the `?` entry, which
      is what that entry is for. Nine mutations bite, none survive.
      **What this does not do is 4.47** — the template refusal at accept, which only
      becomes answerable now that the rung can be chosen.
- [x] 4.17d Declare uCaller's credential in `settings` and assemble its bearer — the half of 4.17 the reference alone settles, so that the owner's key has somewhere to go before any sample exists
      Split out of 4.17 on 22.09.2026 for the same reason 4.17b was: the rest of 4.17 is
      a parser and waits on samples (1.3), while *how the vendor is authenticated* is
      answered by the reference and by nothing else. The owner had the key in his hands
      and no row to put it in.
      Reference read by layers and captured verbatim —
      `captures/ucaller-reference-2026-09-22.md`, which supersedes the 08.09.2026
      reading. `ucaller_key` (secret) and `ucaller_service_id` in `app/settings_store.py`;
      `app/verification/ucaller.py` joins them into
      `Authorization: Bearer <key>.<service_id>` or returns nothing at all.
      🔴 **Two rows rather than the joined bearer, and that is a failure mode rather than
      a preference.** The settings page says "задано" about any row that is not blank, so
      a bearer with a missing or doubled dot is indistinguishable from a working one
      there and announces itself as the vendor's `401` on the first *paid* call. Two rows
      are each pasted verbatim, and a missing half reads as "не задано".
      Six guards in `tests/test_ucaller_credentials.py`, eight mutations in
      `bite-ucaller.sh`, no survivors: the dot dropped, the halves swapped, one half
      accepted as a whole credential, the paste left unstripped, the reader taking the
      key twice, the secret declared not secret, the row shipped with a value, and the
      second half never declared. The page was rendered in both locales — the secret is a
      `password` field with no `value` attribute, the service id a plain field showing
      its value.
      ⚠️ **Declared is not called.** The settings page reads the rows; the vendor is
      called by nothing until 4.17 lands the adapter, and `flash_call` has no probe
      registered and is therefore never offered. Said out loud in the module and in the
      spec rather than left to be discovered.
- [x] 4.18 Implement the per-operator count of refusals, reachable from the admin console — the rule outlives the outage that justified it, and nothing else will say so
      Built 20.09.2026 as `app/verification/refusals.py` plus the table
      `route_refusals`: a row per refusal, not a running total, because the
      question is also "how many **since this entry came into force**" and a
      total cannot be asked that afterwards. At seventy a month a row each costs
      nothing. **In the database, not in the process** — the rule is reviewed on a
      scale of months and this gateway is deployed on a scale of days.
      Grouped on the folded operator name in Python: the two spellings of МегаФон
      counted apart make the rule look half as expensive as it is, and this is the
      one direction that matters. Shown at `/admin/stats` under the same period
      control as the other counters — the counters page, not a new surface.
      ⚠️ **Counted is not produced.** The only caller is `ladder.walk`, which has
      no production caller of its own. The producer of the measured seventy a
      month is the send-path refusal, task 4.6, and it calls `record` the same way.
- [x] 4.18a Implement the way to observe recovery — the requirement carried a SHALL
      and no task at all until 20.09.2026, and the owner chose the alert over the
      probe send: the probe puts a real message in front of a real person.
      `refusals.review_step` reconciles what is in force and reports an entry that
      has outlived `operator_route_review_days` (30), once per period, naming what
      it has cost per application. Hourly from `main.py` as the non-essential
      `routing-review` loop. Reconciled on the tick rather than by a save hook: a
      rule can change by paths that never pass through the console, and a record
      kept only by the console dates those to never.
      🔴 **This is the first thing on this branch that executes in production.**
      It reads the rule and writes its own table; after thirty days it raises one
      alert per operator entry.
- [x] 4.19 Update `docs/` with the two paid rungs: what each costs, how to change the rule **and its order**, how to top up each of the two balances, how to tell from a verification which rung carried it and what it cost, which application is entitled to spend, and what to do when МегаФон recovers
      `docs/verification-rungs.md`, new, in Russian and linked from both halves of the
      README. Russian because its reader is whoever keeps the gateway — the person who
      tops up a balance and edits the rule — and the console they do it in defaults to
      Russian; the English-only documents in `docs/` are for integrators.
      🔴 **The first draft stated a vendor's promise as our measurement.** It said a send
      by the `request_id` of a paid ability check is free, which is what the adapter is
      built on — and `captures/README.md` records the opposite: on 20.09.2026 the send
      answered the *same* `request_cost` as the check, an echo of the request's price, and
      whether a second charge was taken is not visible in the samples at all. Caught by
      reading the captures rather than the code, which is where an assertion about a vendor
      has to be checked. The document now marks it as unmeasured, and a guard holds it
      marked.
      The prose is not guarded and deliberately so — a guard over wording fails on every
      honest edit and is proof-read away. What is guarded is every identifier and number
      the document states as fact: the ten settings it names still exist, it still names
      them, the seven defaults it prints are the shipped ones, the rule it quotes is the
      rule that ships (compared as parsed data, so reformatting is free and changing the
      meaning is not), and `?` is still explained as "the lookup did not answer" rather
      than by the reading it replaced on 20.09.2026.
      Six mutations bite, four of them by these guards alone.
      Proofread through `ru-check` against the full corpus; twenty findings applied. Two
      were **not** taken, and both refusals are decisions rather than oversights: the
      proposed fix for the balance measurement said the send's answer carried no balance
      at all, and the captures say otherwise — the field is there with `0`, in all three
      captured sends, which is a stronger and fully measured way to make the same point,
      and that is what the document now says. And the non-breaking-space rules (R30, R44,
      R68) are declined by repository convention: `README.md` and `captures/README.md`
      hold zero of them, and one file carrying invisible characters is an inconsistency
      rather than typography.
      🔴 The heaviest finding was one no guard could have caught: **`счёт` meant both
      "the vendor's account" and "the refusal counter"** in a document whose first section
      is about money. The counter is now `счётчик отказов` throughout.
- [x] 4.20 Test: a verification belonging to one application cannot be read, checked or exhausted by another — by id, with a valid token
      Held already — `get_verification` and every conditional update in
      `check_verification` are scoped by `app_id` — and bitten on both: unscoping either
      reddens. The guard here drives all three verbs from a **valid** token of another
      application and spends more than the limit's worth of wrong codes at it, because
      exhausting is the quiet verb: a stranger need read nothing and can still burn a
      person's five attempts at a barrier they are standing at. Paired with the positive
      control that the owner's own three calls answer, without which the negative passes
      on a door that refuses everybody.
- [x] 4.21 Test: a blocked number is refused a verification, and a call that fails to connect does not advance that number's permanent-failure count
      **The first half is built and bites** (21.09.2026,
      `tests/test_verification_api.py`). It was not, despite a test named for it: the
      guard asserted the 422 and the word `blacklist` and nothing about "without opening
      anything". 🔴 Measured, not suspected — moving the blacklist check to *after*
      `create_verification`, so a blocked number is refused having had a row opened, a
      live code generated and every probe spent, left the **whole suite** green. The
      quiet half is the one that mattered: an open verification on a blacklisted number
      is a live code in the store for a number the gateway has decided not to write to,
      and `open_codes_for` counts it against every later request for that number. Both
      halves are asserted now, with a positive control on the same door.
      **The second half closed 22.09.2026**, once there was a call to fail.
      `tests/test_a_failed_call_is_not_a_bad_number.py`: `record_permanent_fail` has one
      caller in the application — the modem's delivery-report path — and both of the call
      rung's failing endings are **driven** against a live database rather than read,
      because an absence reads as satisfied in code that never runs the path. The carrier's
      not-connected branch and `resolve_outstanding`, which is the ending a later change
      forgets: by the time it runs it is already failing the verification and recording the
      cost, which is exactly the shape "and mark the number bad" gets added to.
      Mutations inverted to match — they write in what must not be there —
      `bite-call-is-not-a-bad-number.sh`, six bites.
      ⚠️ Two neighbours left standing and named rather than quietly built: the
      requirement's **normalisation** scenario has no guard at this door (the validator is
      the send's own and `tests/test_phone.py` covers the function, but nothing drives an
      unnormalised number through `POST /verifications`); and the blacklist is checked at
      `POST /verifications` and **not** at `POST /verifications/{id}/route`, so a number
      blocked inside an open verification's window still reaches the paid ladder. Neither
      is 4.21's text.
- [x] 4.22 Test: the code appears in no API response, no alert and no log line, and stops being readable once the verification is terminal
      The response half is enumerated **from the router**, not from a list kept in the
      test: a census of surfaces is never complete and goes stale in silence, and the next
      door added to this capability is exactly the one a list would miss.
      The log and alert halves are driven over a path where the code genuinely travelled
      to the vendor and the rung then failed loudly — a guard on a path the code never
      reached would be the hollow shape this branch has already paid for three times.
      ⚠️ `caplog` is levelled on the gateway's own loggers, not on the root: root at DEBUG
      turns on asyncio's task reprs, and a coroutine repr carries its arguments — the code
      among them. That is the harness printing the secret, not the gateway.
      The destruction half covers all three terminal endings in one run. The rung-failure
      ending was the one the inherited guards missed, though it is where every walked
      ladder arrives when nothing carried the code.
      🔴 A field-shaped guard cannot hold this requirement: `reason` is free text and it is
      not ours. That is 4.22a.
- [x] 4.22a Keep a vendor's words from carrying the code out to the application
      Found by 4.22 and given its own number for the same reason 4.10a has one.
      🔴 **Measured 21.09.2026: a `reason` carrying the code reached
      `GET /verifications/{id}` and the console's expanded row with the whole suite
      green.** Every guard on this requirement watched the *fields*, and a field of type
      `str` says nothing about what is inside it. `reason` is filled from a vendor's error
      string and from an exception's message, and neither is ours to write — so the
      requirement cannot be held by writing careful strings.
      `_without_the_code` in `app/db/queries.py` takes the verification's own code out of
      any free text about to be stored against it, at the three writes that accept such
      text. Placed at the **write** because the readers are many — the poll, the console,
      an alert quoting a reason — and a census of readers is never complete, while there is
      exactly one place the text becomes stored. Replaced visibly (`****`) rather than
      removed: a reason that silently loses a word reads as a vendor that said less than it
      did.
      ⚠️ The samples captured from the live Gateway show no code echo today. That is
      precisely why the guard is not written against them: it would be held up by somebody
      else's habit.
      ⚠️ `record_verification_rung` has no caller reaching it with a reason today —
      `ladder.walk` writes that row before it has anything to say. Guarded by calling the
      border directly, or an unreachable scrub with no guard on it gets deleted as dead.
- [x] 4.23 Test: a verification whose vendor-reported code differs from the requested one fails with that reason rather than matching digits the vendor never dialled
      Failed rather than adopted — the branch this change chose of the two the requirement
      allows, because adopting means rewriting a live verification's code from a vendor's
      word and the code is the one value here that is never written twice. The operator is
      woken, because from the outside this is indistinguishable from every subscriber
      suddenly typing the wrong code and every instance of it has been paid for.
      🔴 **Both places the vendor states a code are read**, and that is not belt and
      braces: `initCall` answers a `code` and `getInfo` answers one of its own, and a check
      at one end only is a check the other end walks past. Mutations 5 and 6 of
      `bite-flash-call.sh` take one end each.
- [x] 4.24 Test: a stored routing rule that cannot be parsed alerts and does not route as an empty rule; an entry naming an unknown route is refused at save time; an operator name with surrounding whitespace still matches
- [x] 4.25 Test: the refusal alert fires on stock settings (`notify_send_errors` off) and is deduplicated per operator and route
      🔴 **The handoff sent the previous session at the wrong alert.** It named
      `dedup_extra="absent:{route}"` in `ladder._attempt`, which belongs to a
      different requirement — a route nothing is configured to carry. This task's
      own scenario says "a **message is refused for want of a usable route**", and
      no such refusal existed anywhere in the code: `rule.route_for` has no caller
      in the sending path, and `ladder.walk`'s rule-refusal branch wrote no log
      line and raised no alert. So 4.18 and 4.25 turned out to be one mechanism
      that was missing, not a guard on one that was there.
      The guard drives the **real** `notify` over a fake notifier rather than
      patching `notify` itself: the toggle lives inside `notify`, and patching it
      would step over the half of the task that says "on stock settings".
- [x] 4.26 Test: the spend ceiling refuses a paid verification with its own reason, places no vendor call, and is not reported to the application as a vendor failure
      `gates.ceiling_gate` in `app/verification/gates.py`, counted over the rungs of
      both paid routes in rolling windows. The test asserts on the carrier not being
      called rather than on the outcome, and on no rung row existing: a refusal of ours
      inside the vendors' count would be our refusal reported as their failure.
- [x] 4.27 Test: a verification carried by the modem whose message fails or expires fails the verification, and that message raises no message-status push
      🔴 **The previous handoff called this "live and blocked by nothing" and it was
      neither — the same unmeasured word, one day later.** It had no message to own:
      `enqueue` had four call sites (the API, the admin console twice, the restart
      resume) and not one of them belonged to a verification, `placement.carriers_for`
      built one carrier and it was `tg_gateway`, and no row in this schema had ever
      carried a verification's code. The requirement says "the message it **creates**",
      so the producer is inside the task rather than beside it: 4.17b below.
      Built on the door rather than on the writers. `spawn_delivery_dispatch` has eight
      call sites in the sender and the norm is "no message-status push for a
      verification's message"; a census of eight stales the day a ninth is added, and
      `dispatch_delivery` is the one place all eight pass through and already reads the
      row the decision is made from.
      Both halves are guarded and both bite. `sent` and `delivered` leave the
      verification open — a rule that ended it on any status would end every
      modem-carried verification the moment its code went out — and `fail_verification`
      moves a `pending` row only, so a late `expired` cannot take a login away from
      somebody who already confirmed. The announcement rides the existing sweep rather
      than being pushed from here: one announcer sees every way a verification ends, so
      a writer added later cannot be a writer that forgot (the rule 4.28 counts).
- [x] 4.28 Test: the expiry sweep expires an untouched verification and notifies once; the writer-enumeration test covers verification state writers
      The sweep half was already held and bites four ways (the sweep not called, the sweep
      taking rows that have not expired, the announcer's claim made unconditional, the
      announcer fed open rows).
      🔴 **The second half did not exist.** What stood there was a *rule* — no writer marks its
      own row announced — applied to a regular expression over the file's text, and it was
      blind three ways and noisy a fourth. Blind: a write with its fields in another order, a
      write with the status bound as a parameter, and an f-string, which is not a string
      constant at all — and the expiry sweep itself is an f-string, so the guard was silent
      about the one writer this task names. Measured: two new terminal writers, each marking
      its own row announced, left the whole suite green. Noisy: the 500-character window
      around a match reached into the next function, so an unrelated writer added below a
      genuine one raised a false alarm — a guard that cries wolf is proof-read away.
      The census is now taken off the syntax tree, holds each writer by name and by the
      statuses it writes, and the rule is applied per writer rather than per text window.
      Five mutations bite and a sixth — a non-terminal neighbour marking rows announced — is
      correctly silent, which the old guard was not.
- [x] 4.29 Test: two concurrent checks confirm at most once and consume at most one attempt
      🔴 **The second half was unasserted.** Confirming at most once was guarded;
      "consumes at most one attempt" was not, and bumping the attempt count inside the
      already-confirmed branch — leaving the answer word alone — left the suite green.
      That branch is reached by a person double-tapping Confirm with the **right** code,
      which is the ordinary way to reach it, and an attempt spent there taxes a person for
      the gateway's own race. Paired with the control that a wrong code still costs
      exactly one, or an implementation that never counts would satisfy it.
- [x] 4.30 Implement verification retention and the destruction of a terminal verification's code
      The destruction half was built and genuinely held: all five terminal writers null the
      code, and dropping it from any one of them reddens. What was missing was the question
      asked of the *next* writer — so the rule now stands on 4.28's census, per statement
      rather than per function, and `check_verification`'s two endings are counted
      separately. Measured: a new terminal writer, added and dutifully registered in the
      census after it failed, left the whole suite green.
      🔴 **The retention half had two holes and both were invisible.** `prune_verifications`
      could be deleted from `announce_verification_outcomes` outright with the suite green —
      the query was guarded and its placement was not, which is exactly how a retention rule
      becomes a comment. And the prune removed the verification while **leaving its rungs
      standing**: `verification_rungs` has no foreign key and no retention of its own, so
      what survived was the vendor's reference for a message placed to a subscriber, kept
      for the life of the database and reachable by no screen, since every reader of the
      table goes through a live `verification_id`.
      Ten mutations bite. One survived at first and was the fixture rather than the
      predicate: an open verification *past* the window had no rung in the control, so
      dropping `status != 'pending'` from the rung deletion — the mirror of the guard one
      table up — changed nothing observable. The range is now bitten on both sides.
- [x] 4.31 Make a single verification visible in the admin console beside the messages for the same number — every rung attempted, each rung's vendor outcome, whether it was confirmed, recorded cost and whether it was refunded. The counters answer "how much", and a support call is always about one person
      Built 20.09.2026 in the expanded row of `/admin/messages`, under the
      conversation — the owner's choice of placement on 20.09.2026, and the
      literal reading of "beside the messages for the same number": a support
      call arrives with a person's number, not with a verification id.
      `verifications_for_phone` **lists its columns instead of starring them**,
      and that is the guarantee rather than a style — `SELECT *` hands a live
      code to a template, on the one screen that renders a subscriber's number
      beside their conversation (task 4.22).
      Five mutations bite. One started green and was understood: starring the
      columns leaks nothing today because the template never prints `v.code` —
      the same shape as 4.51, and answered the same way, with a guard on the row
      the query produces directly.
      ⚠️ **One assertion here is a tripwire rather than a guard**: since 4.54 a
      refund zeroes the recorded cost, so there is no gross figure anywhere for a
      screen to print, and the test that forbids it cannot go red against today's
      code. It is kept for the day somebody adds one back.

### The ladder

- [x] 4.32 Test: the order of the rungs comes from the rule, not from the code — rewriting an entry from `[tg_gateway, flash_call]` to `[flash_call, tg_gateway]` while the service is running reverses which rung is tried first, with no restart
      The driver takes the order as data and never decides it; the test
      rewrites the entry mid-run and watches the order follow.
- [x] 4.33 Test: a `checkSendAbility` that declines costs nothing, advances to `flash_call`, and records the decline against the `tg_gateway` rung
- [x] 4.34 Test: a `checkSendAbility` that confirms is followed by **exactly one** `sendVerificationMessage` carrying that `request_id`, no call is placed, and the confirmed check is never abandoned
      With 4.35: the confirmed check is recorded with its `request_id` and cost
      **before** the send, and the send is made exactly once.
- [x] 4.35 Test: the same `request_id` is never sent twice — the second send is not attempted, because the vendor answers it with an error rather than a second message
- [x] 4.36 Test: a `checkSendAbility` that does not answer within the bound advances to `flash_call` **and** is counted as possibly-charged spend attributable to no verification. **This test fails on any implementation that treats a timeout as a decline**, which is the natural way to write it and the way that hides money
- [x] 4.37 Test: the spend ceiling and the application's entitlement are evaluated **before** any rung is contacted — a refusal by either makes no ability check at all. Assert on the vendor client not being called, not on the outcome
      Both gates now exist and are passed in by `gates.for_paid_ladder(app_id, phone)`,
      which assembles all three — entitlement, ceiling, per-number limits — in one
      place, so that a door added later cannot be a door that forgot one. Three
      mutations guard the assembly by dropping each gate in turn.
      ⚠️ **Assembled is not reached.** `for_paid_ladder` has no production caller: the
      door that walks the paid ladder belongs to `verify-by-inbound-contact` and does
      not exist yet. The same caveat as 4.17a, and for the same reason.
- [x] 4.38 Test: one acceptance bound covers the whole ladder, not each rung — a slow first rung does not double the time the application waits, and the response still names a method rather than pending
      Closed 21.09.2026 with the door (4.56). The bound is the new setting
      `verification_ladder_bound`, and ten seconds is a ceiling rather than an
      expectation: the Gateway answers in 178–285 ms over the wired path (1.7) and times
      out at **fifteen** on the failed-over one (1.12), which is the one case where this
      number decides anything.
      🔴 **The load-bearing half was the unguarded one, and it is not in `ladder.walk`.**
      There is no `wait_for` there and there must not be: cancelling a carrier between a
      confirmed ability check and the record of its `request_id` would leave a fee nobody
      can attribute. What `walk` does is hand each rung what is left of the one bound, and
      every carrier must put that on its own vendor call — so the whole guarantee rested on
      two lines in `tg_carrier`, and **both vendor methods carry a default** (5 s on the
      check, 10 s on the send). A carrier that omitted the bound would not fail; it would
      quietly take fifteen seconds against a bound of one. Measured: no test anywhere read
      back the `timeout` its fake vendor recorded — checked with a positive control on the
      same grep, because an empty search is not a finding. Guarded now with a bound
      narrower than either default, plus the control that a wider bound follows.
      ⚠️ **And the first version of the verify measurement asked the wrong question** — "the
      second rung is reached anyway". A rung that consumes the whole bound leaves the next
      one nothing, and dividing the bound per rung is precisely what this task forbids. The
      claim that belongs there is that the ladder **stops**, records `unanswered` (possibly
      charged, never a decline) and leaves the verification in flight; the continuation is
      a separate case, driven with a delay inside the bound.
- [x] 4.39 Test: a message the Gateway accepted and then did not deliver within its `ttl` fails the verification with that reason, places **no** call, and records the refund. This is the open question 2.6 pinned as the default until the owner decides otherwise
      Already held by `app/verification/tg_callback.py`; what was missing was a
      guard that no call follows, and it exists now that a ladder could place one.
- [x] 4.40 Test: the `ttl` handed to the vendor is the verification's remaining lifetime, not a constant of the adapter's

### The Gateway's own outcomes

- [x] 4.41 Test: `delivered` and `read` leave the verification open and unconfirmed; only a correct code at `/check` confirms it
      The two existing assertions said `pending` and stopped there, which an implementation
      that confirms nothing at all satisfies. **Open** means more than **not confirmed**: it
      means the code can still do its work, so one verification is carried the whole way —
      delivered, read, then confirmed by its own code at the check door — with the negative
      half beside it, that a delivered message does not make a wrong code right. Four
      mutations bite: `delivered` confirming, `read` closing, the check door confirming any
      code, and the check door confirming none.
- [x] 4.42 Test: a verification carried by `tg_gateway` that becomes confirmed, expired or out of attempts revokes its outstanding message at the vendor
      Hung on `announce_verification_outcomes` — the one pass that sees all three
      endings, so a writer added later cannot be a writer that forgot.
- [x] 4.43 Test: a callback whose signature does not verify changes no state and is counted; so is a correctly signed one whose timestamp is outside the tolerance; a correctly signed and timely one updates the recorded delivery outcome
      All three branches had named green tests, and the count was genuinely asserted — the
      predicted hole was not there. **Two others were, and both were found by biting.**
      🔴 The replay guard asserted only the verification's own row, not the rung: a callback
      refused on its timestamp could still write the rung's delivery outcome and the whole
      suite stayed green. "Changes no state" is the whole of the requirement and the rung is
      state; the edit that reaches it ("record what the vendor said, just do not act on it")
      is a plausible one in its own right.
      🔴 The tolerance window was guarded in one direction only. Narrowing `abs(now - sent_at)`
      to `now - sent_at` left the suite green — and a window with no far edge is a window a
      captured callback stays valid in for ever, because the timestamp is signed and cannot be
      moved back inside a bound that does not exist.
      Seven mutations bite, and the zero-tolerance control fails loudly rather than silently.
      ⚠️ **Named, not taken:** both rejection kinds are counted under one key, so a run of
      clock skew reads as a run of bad signatures. The module's own docstring says the kinds
      are counted apart because they mean different things, and here they are not. The
      requirement does not demand the split. **Owner's.**
- [x] 4.44 Test: the attempt counter is this gateway's — a wrong code on a `tg_gateway` verification consumes one of our five and calls no vendor endpoint to decide it

### Entitlement, template, credentials

- [x] 4.45 Test: an application whose entitlement is off is refused a paid verification with a reason naming the entitlement, no vendor is contacted, nothing goes over the modem instead, and the refusal is not reported as a vendor failure
      A schema change rather than a setting: `apps.may_spend`, read per call so the
      switch needs no restart, operated at `POST /admin/apps/entitlement`. Being active
      stays the stronger switch — a deactivated application does not spend whatever its
      entitlement says. "Nothing over the modem instead" is guarded by counting the
      `messages` rows after the refusal, not by reading the reason string.
- [x] 4.46 Test: a newly issued token is refused a paid verification — the entitlement defaults to off, and this is the positive control for 4.45
      And the half a schema change gets wrong silently: a second test builds `apps` in
      its pre-change shape, populates it, then migrates, and asserts the row that
      predates the column comes out switched off. A default that reached only new rows
      would leave the guarantee empty on exactly the installations that have the defect.
- [x] 4.47 Test: an application with no template is refused **at accept** for a `sms_out`-routed verification, and is **not** refused for a paid-rung one, because neither paid rung carries text of ours
      🔴 **Re-measured 21.09.2026, and the blocker is not the one the handoff of that
      morning named.** That one said the task is unreachable because `sms_out` has no
      probe, so a verification routed to it does not exist. The scenario's words are
      "for a number whose operator **is routed** `sms_out`" — routed by the *rule*, which
      the accept door can read without any offer, so that reading was too narrow.
      The real blocker is the owner's decision of 21.09.2026 that **a rung the rule does
      not name is still carried, alone**: a consumer that picks `tg_gateway` for a number
      the rule routes `[sms_out]` is honoured, and the Telegram rung carries the code with
      no text of ours. So the rule naming `sms_out` does **not** mean this verification
      needs a template, and refusing at accept would refuse a request the gateway can in
      fact fulfil — which is the same requirement's other half ("SHALL NOT accept a
      request it already knows it cannot fulfil" cuts both ways).
      It becomes answerable the moment `sms_out` can be **chosen** (4.17c): then "every
      rung this verification can reach needs our words" is a question with an answer.
      🟢 **Built 21.09.2026, once 4.17c made the rung choosable.** The property lives in
      `app/verification/routes.py` beside `_CARRIES` — `needs_our_words` and the
      conjunction `carries_a_code_without_our_words` — and the door asks it of **the
      offers that are left**, never of the rule. The requirement's own words were
      narrowed in the spec to match, deliberately and with the reason recorded there:
      keyed on the rule it would refuse requests the gateway can fulfil.
      Three positive controls, because the refusal follows the rung rather than the
      application: the same estate with a template, the same estate with the paid rung
      available, and the inbound rungs. Seven mutations bite. One survived first — the
      `carries` half of the conjunction, unreachable through the door because every rung
      the registry can offer today carries a code — and it is held directly on the
      vocabulary, against the three messenger rungs that carry nothing.
- [x] 4.48 Test: a template with no code placeholder, with two, or with an unknown one is refused at save time
      Built 20.09.2026 as `app/verification/template.py` behind the typed setting
      `verification_templates` — a **setting**, not a schema: the requirement says
      "per application, in the manner `delivery-dispatch` already configures a
      dispatch route per application", and a column in `apps` would pay with a
      migration for what `settings` already does. Not carried by `delivery_dispatch`
      itself, which demands a `webhook_url` on every entry.
      Two norms beyond the three asked for, both recorded in the spec: one
      application named twice is refused (order of the list would decide, silently),
      and an unreadable setting is never read as an absence of templates.
      Composing uses `replace`, never a formatter: a template is operator-supplied
      text, and `{0}` in a formatter reaches into the arguments.
      Nine mutations bite. Two started green and were understood rather than
      rewritten: the blank-template branch is shadowed by the placeholder count
      (the guard now asserts the **reason**, which is the only thing that branch
      produces), and save-time normalising is shadowed by `parse` stripping on read
      (the guard now asserts the **stored** form, which is what the page re-reads).
- [x] 4.49 Test: a vendor credential written to `.env` for a key that already has a row in `settings` is not used, and the value in `settings` stays in force
      Precedence held and is now asserted at the `Authorization` header that leaves for the
      vendor rather than at `store.tg_gateway_token`: what the requirement forbids is the
      environment's value reaching the vendor, and an attribute agreeing with the row while
      something downstream re-read the environment would satisfy the weaker claim. Paired
      with the control that a key with no row *is* seeded from the environment, without
      which a seeder that ignored it entirely would pass.
      The blank row is its own guard, because blank is the state every estate ships in: the
      first start writes it, so from the second start `.env` has already lost even on a
      gateway nobody configured — the estates least likely to notice a decision made for
      them.
      🔴 **There are two environment surfaces and the obvious census sees only one.**
      "Never in the environment" is a claim about every line in `app/`, so the readers are
      enumerated off the syntax tree — and that census reports a clean bill while
      `app/config.py` reads `.env` on every start through `BaseSettings(env_file=".env")`,
      with no `os.environ` anywhere for a census to find. A credential declared there is the
      defect in its purest form: read from `.env` at every start, absent from the settings
      page, unchangeable without a restart. Both surfaces are now asserted, the second as a
      whitelist of one — `admin_password` is the console's own door and is in `.env` on
      purpose, so that a bad settings write cannot lock an operator out of the page they
      would fix it from.
      Seven mutations bite.
- [x] 4.50 Test: a rung whose credential is absent is not attempted, alerts on stock settings, and the ladder advances past it — the one place where a configuration gap costs money rather than traffic, and therefore the one that must be loud
      Built for the case of a route nothing is configured to carry: not attempted,
      alerted on stock settings (`notify_routing_errors` defaults on), ladder advances.
      The credential-shaped half closed 21.09.2026 with the door — 🔴 **but by a different
      mechanism than the obvious reading of this task, and the obvious reading is not
      reachable.** A blank token does not produce a carrier that fails at the vendor and it
      does not produce an absent carrier the ladder walks into either: the registry
      **re-proves the offer on selection**, the Gateway probe holds on the token, and the
      door refuses the selection as `route_not_offered` having placed nothing. So the door's
      half is the re-proof, guarded as such; `carriers_for` leaving a tokenless rung out of
      the map is guarded directly, because nothing at the door can reach it; and the
      absent-carrier path itself stays guarded one layer down, where `flash_call` reaches it
      for real on every declined subscriber. Three mechanisms, three guards, and naming which
      one closes this task mattered — a guard written against the wrong one would have been
      green and empty.
- [x] 4.51 Test: the settings page reports each vendor credential as configured or not and renders neither value
      Already held; the task was the guard. `tests/test_vendor_credentials.py`
      reads the page in **both** locales — the console's default is Russian, and a
      guard written against the English wording alone would pass while the Russian
      page said nothing. Four mutations bite. One of them started green and was kept
      after being understood: the view may hand a secret's value to the template and
      the page still leaks nothing, because the markup ignores it for a password
      field — so the whole guarantee rested on one line of markup. There is now a
      guard on the row the view produces as well. **Half empty:** uCaller has no
      credential to report (task 1.1), so what is guarded is one vendor of two.

### Money across two vendors

- [x] 4.52 Test: the spend ceiling counts both rungs together — verifications that advance from the first rung to the second reach it even though neither rung reaches it alone
      With its control: five on each rung does **not** reach a ceiling of eleven, so it
      is the count that refuses and not the mixing of two routes. Every attempt counts,
      including the free ones — an ability check that never answered may have been
      confirmed and billed without our learning its `request_id`, which is the spend
      most likely to be invisible.
- [x] 4.53 Test: the balance floor is held against each vendor separately, and the alert names which vendor it is about
      `app/verification/balance.py`. 🔴 The floor is never polled: `remaining_balance`
      is the account's balance only in the answer to a **confirming** ability check,
      which is the billed call, so the floor is held against what arrives with ordinary
      traffic. The test drives the carrier through a check reporting 2.5 and a send
      reporting 9999 and asserts the floor fires on the check's number — a gateway that
      believed the send would announce that a draining account had refilled itself.
      A rung with no floor configured is reported as unwatched rather than read as fine.
      ⚠️ The uCaller floor ships at zero: that rung has no account (1.1) and no observed
      cost, so any number would be a guess dressed as a setting.
- [x] 4.54 Test: a request the vendor reports as refunded lowers the recorded spend for that verification to nothing, rather than keeping the charge with a note beside it
      `record_rung_delivery` zeroes the cost on an affirmative refund; `refunded` keeps
      the fact and the vendor's own words stay in `reason`. A settled refund is not
      recharged by a later write, and that rule sits at the write rather than in a note.
      🔴 Backed by no observation: the refund path cannot be reached by a probe, so the
      tests drive the recording directly and claim nothing about having seen one.
      The two-state `refunded` column is untouched — the three-state column is the debt
      of `verify-by-inbound-contact`, which owns the table.
- [x] 4.55 Test: the per-number limits are applied to the ladder as a whole, not to the `flash_call` rung alone — a second request inside the window is refused before the Gateway is asked, because the Gateway publishes no limits and silence is not their absence
      The window is rolling rather than a calendar day, and the count is taken
      over the rung attempts of both paid routes.
- [x] 4.56 🔴 **The `tg_gateway` rung can be selected and nothing places it — a route offered that then quietly fails, which is the one thing this capability's own norm forbids by name.** Found 21.09.2026 while writing the contract, by asking what a consumer would actually get for each route the door offers. `_tg_gateway_probe` holds on a non-blank token alone, so the rung is offered on any estate whose operator has entered `tg_gateway_token`; `POST /verifications/{id}/route` accepts it, records the rung as `selected`, and then handles only `call_in` (shorten the window) and `sms_in` (hand back the code). **`ladder.walk` — and through it `tg_carrier`, which is the half that actually sends — has no caller anywhere in `app/`**, only in tests. The person is told to expect a Telegram message, no message is sent, and five minutes later the verification expires with a null reason. ⚠️ **Latent rather than live:** the verification doors are not on `master`, and the token ships blank, so nothing today reaches it — but it is reachable by a settings edit and not by a deployment, which makes it a defect rather than an unbuilt feature. The proper fix is the door that walks the ladder (4.38 and 4.17, both blocked); the cheap one is to stop offering a rung nothing can place, which is what the registry already does for every other unbuilt route and would cost one line. **Which of the two is the owner's call**, because the cheap one makes the Gateway token look inert to an operator who has just entered it. Named in `docs/verification-api.md` meanwhile, because a contract silent about it reads as a promise. 🔴 **DECIDED by the owner 21.09.2026: the proper cure, not the cheap one** — build the door that walks the ladder, so a selected `tg_gateway` actually sends. ⚠️ **The parenthetical above says 4.17 blocks it, and that is now in doubt:** `ladder.walk` takes `rungs`, `gates`, `carriers` and `bound` from its caller, and the tests already drive it with `rungs=(TG_GATEWAY,)` and a `carriers` dict holding only the Gateway. A door assembled with the Gateway carrier alone would therefore land without uCaller, with the second rung skipped loudly under 4.50's norm. **Measured from call sites only, not from the door's requirements — re-check that first**, because the whole shape of this work depends on it
      🟢 **CLOSED 21.09.2026. The doubt is settled: 4.17 does not block.** Re-measured from
      the door's requirements rather than its call sites — all four arguments `walk` demands
      were assembled from what `app/` already held (`rule.route_for`,
      `gates.for_paid_ladder`, `tg_carrier.carrier`, and one new setting) and the walk was
      driven both ways. Confirming: carried, recorded with the vendor's reference and cost.
      Declining: `flash_call` skipped loudly and the verification failed naming both rungs.
      uCaller is only the second rung's **carrier**, and its absence is the already-built,
      already-guarded `absent` path.
      The door is `app/verification/placement.py` plus `_walk_the_ladder` in
      `app/api/router.py`. Two owner decisions shaped it, both taken 21.09.2026 after the
      measurement raised them: the ladder settles **inside** `/route` and the answer names
      the rung that carried; and a rung the rule does not name for that operator is carried
      **alone**, honouring the consumer's pick.
      🔴 **The measurement found three defects the handoff had not seen, and one of them
      would have blocked every Gateway selection.** They are 4.56a, 4.56b and 4.56c below.

- [x] 4.56a 🔴 **The door's own `selected` row is money, and it refuses the selection that wrote it.** Found 21.09.2026 by measurement, not by reading: `paid_attempts_since` and `paid_attempts_for_number` count **every** `verification_rungs` row on a paid route whatever its outcome — deliberately, because an ability check that never answered may have been charged without our learning its `request_id`. So the `selected` row `POST /route` wrote for its own bookkeeping already counted as a paid attempt **before this session**, meaning selecting `tg_gateway` spent one unit of the spend ceiling and one of the subscriber's allowance while placing nothing. With the door walking the ladder it would have been worse in two ways: two rows per attempt, halving both ceilings for the one rung that actually spends; and, since that row is a paid attempt aged zero seconds against a `verification_min_gap_seconds` of fifteen, the per-number gate would have refused **every** Gateway selection with `too_soon` — while looking exactly like a gate doing its job. Fixed by writing the row only for the rungs nothing is placed for; the ladder writes its own, before the carrier is called, which is the ordering the money depends on
- [x] 4.56b **The consumer's claim silently won over the rung that carried.** `ladder.walk` marked the carrying rung with `select_route`, which writes only where `route IS NULL` — correct for a walk nobody claimed first, and wrong for a door that must claim before spending. The claim would have stood and the verification would have named a rung that declined it: the defect this capability forbids by hand, and one already guarded a layer down by `test_the_verification_names_the_rung_that_carried_it_not_the_first_tried`, arriving by the door. Fixed with `queries.set_carrying_route` — the one sanctioned move of a verification from one route to another, refusing to move one that has stopped being open
- [x] 4.56c **A gate's refusal left the verification pending with a route claimed and nothing placed.** `ladder.walk` returns a gate refusal without failing the verification, and rightly: there was no attempt, and a rung row would file a refusal of ours under what the vendors did. But the caller claimed the route before walking, so the ending is the caller's debt. Placed in `placement.place` rather than in the HTTP handler, so that a second door cannot be a door that forgot — the same reason `gates.for_paid_ladder` exists
- [x] 4.57 **Nothing supplies `callback_url`, so the vendor is never told where to report.** Found 21.09.2026 while assembling the carrier. `tg_carrier.carrier` takes `callback_url` and `sender_username`, both defaulting to blank, and **no caller anywhere in `app/` supplies either** — there is no setting holding this gateway's own public address (the census of `Spec(` finds `voxlink_url` and `alert_relay_base` and nothing else). The consequence is the shape of 4.56 in a different place: `POST /verifications/tg-callback` is built, signed-callback verification is built and guarded (4.43), the revocation sweep is built (4.42) — and if the vendor takes its callback address per request, none of it can ever fire in production, so a message that is accepted and then not delivered inside its `ttl` reports itself to nobody and 4.39's mechanism is unreachable. ⚠️ **What is measured is our side only:** whether the Gateway also accepts an account-side callback URL at `gateway.telegram.org` is **not established**, and no capture speaks to it — the external-contract gate forbids asserting the vendor has no such setting from our code's silence. So the work is two-part: read the vendor's own reference or the account page for where a callback address may live, and then either a setting holding our public base URL or a recorded finding that the account holds it. `sender_username` rides along: it is the only lever on what the subscriber actually sees (task 1.11) and has never been tried 🟢 **Answered 21.09.2026, and the answer was the awkward one: the address is ours to send, every time.** The vendor's reference was read by layers and so was the cabinet. `core.telegram.org/gateway/api`: `callback_url` is a parameter of `sendVerificationMessage` ("An HTTPS URL where you want to receive delivery reports related to the sent message, 0-256 bytes"), and all three prose mentions under *Report delivery* are phrased around the request — "When you include a `callback_url` parameter in your request", "All reports submitted to your `callback_url`, **if you provided one**". The `<meta>` layer holds six tags and none of them speaks to it. `gateway.telegram.org`, both layers: zero occurrences of `callback` or `webhook` in the raw HTML and zero in `/js/gateway.js`, the bundle that carries the cabinet's own behaviour — and its API-settings form enumerates what it submits, `{account_id, ip_list}`, so that enumeration is exhaustive by construction rather than by reading. Positive control on the same file and grep: `ip_list` five times, plus `revokeToken`, `getLogHistory`, `saveApiSettings`. ⚠️ **What stays unread is the cabinet behind the login** — I hold no account — so the negative is about those two layers and says so. Built: setting `tg_gateway_callback_base` (new `callbackbase` type — HTTPS and the vendor's 256-byte bound checked at save time, trailing slash normalised away), the address assembled by `tg_callback.url_for` from `tg_callback.PATH`, which is the same name the router registers the door under, and supplied at `placement.carriers_for`. Blank ships and stays legitimate: the rung carries, and the loss — no delivery report, no `expired` ending, no refund record — is said out loud once per assembly. `sender_username` rides along as `tg_gateway_sender_username`; what the reference actually says about it is in 1.11. Norm and backing: 'A callback nobody is told about never arrives'
- [x] 4.57a **The parameter every caller forgot had a default, and that is the whole defect class.** `tg_carrier.carrier` took `callback_url: str = ""`, so the one production caller omitting it was indistinguishable from one deciding it — and no test could tell either, because every assertion in the suite read what the carrier *returned* rather than what it *handed on*. The default is gone: the address is keyword-required, blank is a legitimate answer but it has to be given, and seven call sites were made to say it. `sender_username` keeps its default deliberately — absent, the vendor sends under its own name, which is visible and breaks nothing; absent, `callback_url` switches off a whole mechanism silently. ⚠️ **The suite stayed green throughout the defect's life**, which is the reason the new guard reads back what reaches the adapter and checks the door's path against the live route table rather than against the source

- [x] 4.58 The blacklist is asked on the **boundary of the paid ladder**, not only at the door that opens a verification
      The owner's decision of 22.09.2026, and the hole it closes is money. `POST /verifications`
      refuses a blocked number before opening anything and that is guarded — but a number can
      be blocked **while a verification is already open**, by a delivery report crossing
      `blacklist_threshold` on another message or by an operator's hand, and the selection door
      never asked again. The window is the verification's own deadline, five minutes wide, and
      inside it the ladder placed a **paid call** to somebody this gateway had decided not to
      write to at all.
      🔴 **Put in `gates.for_paid_ladder` rather than in `select_verification_route`, and that
      is the whole of the design.** The invariant belongs on the boundary where state changes
      irreversibly — the moment before anything is contacted — and not on a census of the doors
      that reach it; a census is never complete and goes stale in silence, while the gate list
      exists precisely so that a door added later cannot be a door that forgot one. First in
      the order, ahead of the entitlement: a blocked number is not a matter of degree, it is a
      decision already taken not to contact this person at any price for any application.
      Four guards in `tests/test_the_call_rung_is_reachable.py` — the call rung, the cheap rung
      (a confirming `checkSendAbility` is billed, so that one spends too), the positive control
      that an unblocked number is still called, and **a guard on the invariant itself**, which
      assembles the real gate list and requires that *something* in it refuses without naming
      which. `bite-blocked-reaches-no-vendor.sh`, four mutations.
      ⚠️ **The fourth is the one that earns the invariant guard**, and it taught something the
      first draft of this note had wrong: moving the check out to the door reddens **two**
      tests, not one. The invariant guard, because the gate list no longer carries it — and the
      door-level guard too, because a door-level refusal leaves the verification **open**,
      where the gate ends it: the route was claimed before the walk, so `placement.place` fails
      it with the reason. The move is not an equivalent rearrangement; it also changes what the
      person is left with, which is a verification hanging with nothing behind it.

- [x] 4.59 The number is normalised **before the operator is read**, and that is guarded at this door
      The requirement argued for it all along and nothing asked. The validator was there —
      `VerificationCreateRequest.phone` runs the same `validate_and_normalize` the send's
      schema runs — and `tests/test_phone.py` guards the function; what stood unasked is the
      consequence: **the operator table is keyed on the normalised number.** An unnormalised
      one resolves to no operator, takes the rule's unknown-operator entry, and for a МегаФон
      subscriber that entry is the modem — the route this whole change exists to route away
      from. The request succeeds, the number is perfectly valid, and the code goes out over the
      route that has been failing.
      Driven through the real door in the national spelling rather than asserted on the
      validator's presence, with the control that both spellings are offered the same ladder.
      `bite-normalised-before-the-operator.sh`, three mutations: the validator removed here,
      the validator reduced to an existence check that returns its input unchanged, and the
      conversion broken at the shared source. **The second is the point** — it is what a
      validator decays into, and "the validator is visible in the code" would have passed it.

- [x] 4.60 Eleven bites are named in the spec as the basis of a norm and **were never written**
      Found by the circle of 22.09.2026 and then measured rather than eyeballed: `bite-carrier.sh`,
      `bite-code.py`, `bite-credentials.sh`, `bite-ladder.sh`, `bite-lookup.sh`, `bite-modem.sh`,
      `bite-refusals.sh`, `bite-rule.sh`, `bite-template.sh`, `bite-verif-view.sh` and
      `bite-withhold.sh` exist in no commit reachable from any ref — checked one name at a time,
      with `bite-limits.sh` as the positive control so an empty answer could not be a search that
      never ran. This is the `bite-limits.sh` lesson eleven more times: **a reference to a bite is
      a claim about the code like any other.** The spec is corrected already — every such sentence
      now says the mutations were *reasoned*, not run — so what remains here is the work, not the
      honesty: write them, or strike the reasoning and let the named `tests/…` file stand alone.
      Three of the eight requirements written after the 11.09 circle rest on one of these.
      **В работе с 22.09.2026. `bite-code.py` написан и прогнан — 21 мутация, выживших нет**,
      против `tests/test_the_code_and_who_may_spend_it.py`; это самый крупный из
      одиннадцати и единственный, на который ссылались ЧЕТЫРЕ требования сразу. Он нашёл
      две настоящие дыры, а не подтвердил готовое:
      🔴 подтверждающий апдейт по `app_id` был не охранён — через дверь предъявляется
      только НЕВЕРНЫЙ код, поэтому `code = ?` держит апдейт независимо от владения, а
      собственное чтение двери отвечает 404 раньше матчера: два фильтра перед тем самым,
      который проверяли. Матчер теперь спрашивается напрямую, чужим `app_id` и ВЕРНЫМ
      кодом, с контролем от владельца;
      🔴 концовка ПОДМЕТАНИЯ не охранялась: `code = NULL` из `expire_due_verifications`
      снимался молча. Спрятал её счёт по ПИСАТЕЛЯМ вместо концовок — `check_verification`
      держит две из них, поэтому «все три» покрывали подтверждённую и исчерпавшую, а
      подметённую нет. Это концовка человека, которому так и не позвонили, — самая частая
      из четырёх и та, за которой никто не возвращается.
      **`bite-ladder.sh` (девять) и `bite-carrier.sh` (восемь) написаны и прогнаны
      22.09.2026** — все семнадцать красные. Две мутации пришлось перенаправить, и оба
      урока общие:
      ⚠️ мутировать ЗНАЧЕНИЕ константы исхода (`REFUSED = "declined"`) бесполезно — сторож
      сравнивает исход с той же константой, и мутация вырождается в тождество на данных
      самого теста. Различает отказ вендора от отказа абонента карта `_OUTCOME` носителя,
      туда мутация и переехала;
      ⚠️ скрипт, гонявший только «свой» файл тестов, объявил выжившей мутацию «понёс и
      упал — лестница едет дальше», хотя сторож на неё есть — в СОСЕДНЕМ файле. Оба
      скрипта теперь гоняют оба файла: свойство лежит поперёк границы.
      **`bite-modem.sh` (пять) и `bite-withhold.sh` (шесть) написаны и прогнаны
      22.09.2026** — все одиннадцать красные. ⚠️ Контроль `bite-modem.sh` пришлось
      перецелить: «снять словарь отказов абонента» не делает отказ отказом НАМ — он
      проваливается в `unclassified`, который модем не удерживает. Различает не
      отсутствие ветви, а её исход, поэтому мутация теперь возвращает `REFUSED` всему.
      **`bite-lookup.sh` (два), `bite-credentials.sh` (четыре) и `bite-verif-view.sh`
      (пять) написаны и прогнаны 22.09.2026** — все одиннадцать красные, перенаправлять
      не пришлось ничего.
      **Закрыто 22.09.2026: все одиннадцать написаны и прогнаны, 83 мутации, выживших
      нет.** Последние три — `bite-rule.sh` (восемь), `bite-template.sh` (девять),
      `bite-refusals.sh` (тринадцать). Ни одной фразы «скрипт никогда не был написан» в
      спеке не осталось; каждое основание теперь называет прогон.
      🔴 **Итог, который дороже самих скриптов: укус — это не подтверждение, а поиск.**
      Одиннадцать скриптов дали две настоящие дыры (обе в `bite-code.py`: подтверждающий
      апдейт без владельца и неохраняемая концовка подметания) и четыре мутации,
      покрасневшие только со второго прицеливания — тождество на константе исхода, узкий
      файл тестов вместо обоих, «снятая ветвь» вместо изменённого исхода, и календарный
      день, расширявший все три окна вместо одного. Восемь скриптов легли с первого
      захода: значит сторожа под ними были настоящими, а не только названными.
      ⚠️ Три ловушки якорей, каждая оплачена: отступ в четыре пробела там, где ожидались
      восемь (`template._entry`); одинарная кавычка внутри якоря, которую bash не
      переживает без `'"'"'` (обошли, заменив хвост выражения на `or`); и мутация,
      оставляющая ДВА `WHERE` подряд — синтаксическая ошибка краснит всё и выглядит как
      сильная находка.
      Набор 1317 зелёных при тех же шести унаследованных падениях.

- [x] 4.61 🔴 The ladder's gates are asked by the rungs of the walk, not by the door it came through
      **This is the finding both critics reached independently, and it makes the capability
      unusable on the day it ships.** `placement.place` hands `gates.for_paid_ladder` to every
      walk, and `PLACED_HERE` includes `sms_out`; three of those four gates are about money.
      `may_spend` ships `0` for every application (`migrate.py`) and the shipped rule sends every
      operator it does not name to `["sms_out"]` alone — so on stock settings a modem verification
      is refused `422` with "does not hold the entitlement to spend on a paid route", having spent
      nothing and having had nothing to spend. Two more doors into the same hole: a busy *paid*
      hour silences *free* modem sends through `ceiling_gate`, and one paid attempt on the number
      eight seconds ago refuses a free one through `per_number_gate`. Fix is local — the walk's
      rungs are already computed on the line above the gate list. **Bite must include the mutation
      that only the new guard catches:** the suite is green on this today because the door test
      switches `may_spend` on for the whole file and the modem test never reaches the door.
      **Built 22.09.2026.** `for_paid_ladder` takes `rungs` with no default; `place` reads the
      ladder once and hands the same list to both. `bite-free-walk-asks-no-money.sh`, five
      mutations, no survivors. Two of them are why this guard is not a restatement of a
      neighbour — deciding on the *first* rung, and assembling the list from the rung the
      consumer named — and a rule naming a free rung ahead of a paid one is what they catch.
      ⚠️ The fifth survived its first run and the predicate was **not** the thing to change:
      on a ladder of one rung that mutation is the identity. The hole was real, and a
      door-level test for the mixed ladder is what closed it. Suite 1303 green on the same
      six inherited failures.

- [x] 4.62 🔴 The number's paid limits are decided and taken in one act
      Read-then-act: `ladder.walk` runs every gate, and only afterwards writes the row recording
      this attempt. Two verifications for one number — which this capability **explicitly
      permits** — selecting a paid rung together both read an empty history, both pass, and both
      reach a vendor inside the fifteen-second gap. The route claim does not close it: `select_route`
      is keyed on `id`, and these are two ids. Cost is not the second call, it is the vendor
      holding the number for ten hours.
      ⚠️ **The obvious remedy is wrong and the spec already says why:** writing the `attempting`
      row before the gate makes it a paid attempt aged zero seconds against a minimum gap of
      fifteen, so it refuses the very selection that wrote it. The shape has to be the one this
      capability already uses for confirming a code — a single conditional operation that decides
      and records together.
      **Built 22.09.2026.** The limits left the gate list entirely: `queries.claim_paid_rung`
      is one `INSERT … SELECT … WHERE` carrying all three of them as clauses, and `ladder.walk`
      writes every paid rung through it — so the enforcement sits on the boundary where the
      money moves rather than on a list a door has to remember to assemble, and the guard hands
      `walk` an **empty** gate list on purpose. The refusal's *reason* is still read afterwards,
      from the same history, because naming which of the three refused is for whoever reads the
      answer and never for the decision.
      🔴 **The named trap has a second floor nobody named.** A ladder claims its second paid
      rung while the first one's row is zero seconds old, so a claim counting its own walk
      refuses the ladder the right to advance at all — and every neighbouring guard stays green,
      because they all walk a ladder of one rung that carries. The claim therefore excludes this
      verification's own rungs, and a test for the mixed ladder is what holds it.
      `bite-limits-in-one-act.sh`, five mutations, no survivors; the one that matters is the
      decision and the record split into **two statements with the same conditions** — a test
      asserting merely that a limit exists stays green on it.
      ⚠️ Three older bite scripts had anchors into the code this moved, and **two of them were
      already stale before this task** — `bite-window-from-the-door.sh` #1 and
      `bite-blocked-reaches-no-vendor.sh` #1 both anchored on the two-argument
      `for_paid_ladder` that 4.61 had already replaced, so they had been printing "якорь не
      нашёлся" rather than a verdict. All three re-pointed and re-run: 11, 7 and 4 red
      respectively. `bite-limits.sh` #5 is now surgical — it shortens the *day* window to
      seconds-since-midnight instead of widening all three — and kills only the rolling-window
      test, where before it killed three positive controls with it.
      Suite 1310 green on the same six inherited failures.

- [x] 4.63 A carrier holds the ladder's bound as a deadline, not as a duration
      `tg_carrier` hands the same `seconds_left` to `checkSendAbility` and again to
      `sendVerificationMessage`; `flash_carrier`, under the same norm, takes a deadline at entry
      and spends what is left. One rung can therefore spend the ladder's whole budget twice: the
      door answers at about eighteen seconds against a promise of ten, and the next rung is never
      tried because the walk finds the bound gone. The old wording — "each carrier applies it to
      its own vendor calls" — is satisfied by exactly the wrong implementation, which is why it
      has been rewritten. Fix is four lines, copied from the carrier that already does it right.
      **Built 22.09.2026**, and it was four lines. `bite-bound-is-a-deadline.sh`, four
      mutations, no survivors. The guard carries a positive control because "the second call
      got less" is satisfied by flooring everything at `0.1`, which breaks the rung outright —
      a one-inequality guard would have been a hole facing the other way. Suite 1305 green.

- [x] 4.64 The gateway's own number is normalised, or refused, when it is saved
      `Spec("gateway_msisdn", "str", …)` has no validator, and the value goes out to applications
      as **data** in `RouteOffer.number` — the field exists precisely so a consumer can build a
      `tel:` on it without reading our prose. A national spelling is how a person ordinarily
      writes it, and every other door in this estate normalises on the way in. The failure is
      mute: the subscriber dials nothing, the window closes, and the verification reports
      `expired`, indistinguishable from a person who never called. The precedent is in this same
      change — `callbackbase` is a validated setting type, added for the identical reason.
      **Built 22.09.2026**, and the precedent held: `gateway_msisdn` is now the setting type
      `msisdn`, normalised and validated in `normalize_raw`/`validate_raw` exactly where
      `callbackbase` is. It reuses `app.phone.validate_and_normalize` against
      `store.phone_region` — the same call the public send door makes on a subscriber's
      number, which is literally what the norm asks for. Blank still saves: blank is the
      shipped state of an estate with no number, and refusing it would make that estate
      unsavable. No new setting key, so the census guard
      `test_spec_has_all_soft_keys` is untouched.
      🔴 **The instructive mutation is the fifth, and it refuted my own prediction.** Moving
      the check to the *use* (normalising inside `routes._number_for`) was expected to leave
      the door test green and only the setting tests red. It left the door test RED too: the
      field gets normalised while the sentence beside it is still composed from the same raw
      value, so the door-side fix produces the one thing this requirement forbids by name — a
      field that disagrees with its sentence. Checking at the save is not merely earlier, it
      is the only place the two can agree.
      `bite-the-number-normalised-when-saved.sh`, five mutations, no survivors.
      Suite 1315 green on the same six inherited failures.

- [x] 4.65 "Nobody is watching this vendor's balance" is answerable without an event, and said as loudly as the floor
      Both unwatched states in `balance.observe` exit through `logger.warning`; the floor they
      belong to wakes the operator through `notify`. Worse, `observe` runs only when a balance has
      arrived — that is, only once the rung is already carrying — so the rung nobody has used yet,
      which is the case the norm was written about, says nothing at all. **Owner's call which
      channel**: a row beside the rung in the console, a check at startup, or `notify`.
      **Решение владельца 22.09.2026: проверка на старте И `notify`. Построено в тот же
      день.** `balance.report_unwatched_rungs` ждётся в lifespan `app/main.py` прежде, чем
      что-либо можно верифицировать, и обе «не следит никто» ветви `observe` теперь будят
      оператора вместо лога. Рунг без учётных данных из доклада исключён: он не
      предлагается вовсе и не тратит ничего, а доклад о нём на каждом старте учит
      игнорировать канал — тот же довод, которым отчёт об отказах исключает `*` и `?`.
      🔴 Стартовая половина охраняется **через AST**, а не грепом: `assert "<имя>" in
      source` зеленеет от строки импорта, а вызов после `yield` — это проверка на
      выключении. Сторож требует `await` этого имени внутри `lifespan` и ДО `yield`.
      `bite-nobody-is-watching.sh`, семь мутаций, выживших нет.

- [x] 4.66 What a credential rotation costs is stated — and the owner decides whether it is softened
      A rotation takes effect with no restart, so messages already bought keep reporting, signed
      with the key just replaced; every one is rejected. The callback is the **only** path a
      refund ever takes, so a rotation silently drops the refunds for messages in flight and
      leaves recorded spend above money actually spent — the one direction this ledger is written
      elsewhere to forbid. The norm now states the cost. 🔴 **Owner's decision** whether the
      previous credential is honoured for a grace period no shorter than the message window
      (which weakens the signature check, deliberately), or the loss is only made visible. The
      cheap half is separable and already named by the spec as unmet: clock skew and bad
      signatures are counted under one key, so a rotation looks exactly like an attack.
      **Решение владельца 22.09.2026: потерю сделать ВИДИМОЙ, не смягчать.** Прежний ключ
      не честится ни секунды — проверка подписи не ослаблена ничем. Взята и дешёвая
      половина: `tg_gateway.callback_refusal` отвечает, КОТОРАЯ половина отказала (`stale`
      или `signature`), счётчик считает их порознь, и подписный отказ поднимает один
      дедуплицированный алерт, называющий оба прочтения и несущий число рунгов, ещё
      ждущих отчёта (`queries.rungs_awaiting_report`), — ровно те сообщения, чьи возвраты
      ротация роняет.
      🔴 **Две из восьми мутаций нашли дыры в сторожах, написанных в тот же час.** Порядок
      двух проверок не был утверждён ничем: при проверке подписи ПЕРВОЙ всё, что вне окна
      и вдобавок плохо подписано, считается проблемой учётных данных — то есть всякий, кто
      дотягивается до этой публичной двери, получает кредитный алерт как инструмент,
      послав просроченный мусор. Окно — это ровно то, что уже сделало такой трафик
      безвредным. И число в алерте утверждалось только как «число»: понадобился стенд с
      уже отчитавшимся рунгом и с рунгом, который никогда не покупали, чтобы утвердить,
      что ни тот, ни другой в риск не засчитываются.
      `bite-rotation-is-not-an-attack.sh`, восемь мутаций, выживших нет.

## 5. Verify against the real thing

- [ ] 5.1 Run one verification end to end to `+79851600019` on the production host: the call arrives, the digits are read, `/check` confirms, and the outcome reaches the application. The modem route cannot reach that number at all today, so this is the only proof the change works
- [ ] 5.2 Confirm a non-МегаФон verification still arrives as an SMS, unchanged, on the same code path — **to a number the owner has released for probes, not to a customer**. This host carries live customer traffic, and a verification sent to prove a code path still reaches a real person's phone
- [ ] 5.3 Confirm the new refusal fires on a message the owner originates to a МегаФон number, and that the count in 4.18 registers it. **Owner's call whether to also wait for `gmp_app`'s next real message** — as originally written, the first witness of the new behaviour is a customer's message rather than a probe
- [ ] 5.4 Watch the first week's spend against the costs recorded in 1.4 and 1.8 — **both balances**, and with refunds subtracted. A week whose recorded spend and whose two `remaining_balance` readings disagree is either an unattributed possibly-charged check or a refund that was not reflected, and both have counters to look at
- [ ] 5.5 Run one verification end to end over the **Gateway rung** on the production host, to a number reachable in Telegram that the owner has released for probes: the message arrives, the code is ours, `/check` confirms, the signed callback is accepted, and the outcome reaches the application. Until this runs, the cheap rung is proved only off the production host
- [ ] 5.6 Watch one verification **cross the rungs** in production — a МегаФон number the Gateway declines, followed by a call — and confirm the two rungs are recorded as two attempts of one verification, with two vendor identifiers and one code. This is the only proof that the ladder is a ladder rather than two routes that happen to be configured together
- [ ] 5.7 Confirm on stock settings that an unconfigured rung is loud: with the Gateway credential absent, a paid verification alerts and completes by call. **This is the failure mode that costs money quietly**, and the only one in the change where a configuration gap does

## 6. Findings of the conformance sweep, 22.09.2026

Шесть чекеров прочитали двадцать требований, утверждавших «код это делает» (шестнадцать
`[backed]` и четыре без аннотации вовсе): **256 backed, 14 contradicted, 4 unbacked**.
Злой проход по выжившим убил одну находку и сузил две; ложных убийств нет.
Вердикты — `sweep-2026-09-22-*.md` рядом с этим файлом.

Убито: «исключение собственного хода из лимитов противоречит счёту по рунгам» — исключение
написано SHALL'ом той же дельты (`spec.md:1276`), и два платных рунга идут к РАЗНЫМ
вендорам, так что ни один не видит двух авторизаций.

- [x] 6.1 🔴 The owning application reads its own verification code out of `GET /sms/{id}`
      Воспроизведено сквозным прогоном: `select` → `GET /sms/1` отдал
      `'SokolParking: 3164 is your code'` → `POST /check` вернул `confirmed`. На рунге
      `sms_out` код живёт в `messages.text` (`sms_carrier.py:79-81`), а дверь сообщения
      отдаёт `text` владельцу (`router.py:72-80`). Требование «The code never appears
      outside the matcher» этим нарушено, и нарушено в пользу того, кто код заказал:
      приложение закрывает верификацию само, не дождавшись человека. Сторож
      `tests/test_the_code_and_who_may_spend_it.py:484` двери не видит — он перечисляет
      пути по префиксу `startswith("/verifications")` и ищет поле `code`, а течёт `text`.
      Лечится кодом: не отдавать `text` сообщения, несущего `verification_id`, и
      перечислять двери по моделям, а не по префиксу пути.
      **Сделано 22.09.2026.** Граница — в `queries.get_message`, единственном месте, где
      строка `messages` уходит владеющему приложению: `AND verification_id IS NULL`, и
      дверь отвечает 404. Не вычищенным текстом: код обнуляется на каждом терминальном
      окончании, а цифры в `text` живут вечно, так что вычистка перестала бы чистить ровно
      тогда, когда верификация кончилась; и этот id приложению никогда не выдавался —
      вебхук на сообщение верификации не шлётся с задачи 4.27. Перечисление в
      `tests/test_the_code_and_who_may_spend_it.py:470` расширено с префикса `/verifications`
      на ВСЕ модели роутера; добавлены два сторожа — дверь на сообщении с `verification_id`
      и положительный контроль на обычном. Укус: `bite-code.py` вырос до **21** мутации
      (№20 открывает дверь всем сообщениям, №21 закрывает всем), все красные, выживших нет.
      ⚠️ Спека должна догнать: `specs/phone-verification/spec.md:1017` говорит «seven of
      `bite-code.py`'s mutations» — теперь девять. Правка отложена в общий заход 6.11–6.14,
      потому что любая правка `specs/` снимает отметку круга.

- [x] 6.2 An unreadable routing rule leaves a verification offered, recorded and unplaced
      Воспроизведено: нечитаемый `operator_routes` → `POST /verifications/{id}/route`
      отвечает `500`, верификация остаётся `pending` с `route='tg_gateway'` и пустым
      `rungs` — то есть ровно тем состоянием, которое SHALL 1217 запрещает первой фразой.
      `placement.py:137` зовёт `rule.route_for` без `except UnreadableRule`, тогда как
      оба других читателя правила её ловят (`manager.py:695`, `probes.py:157`).
      Лечится кодом.
      **Сделано 22.09.2026.** `placement.place` ловит `UnreadableRule` и отвечает отказом
      ТЕМ ЖЕ каналом, каким отвечает отказ гейта: `Walk(refused_by="the routing rule")`,
      422 у двери и концовка на верификации — потребителю это одно и то же событие
      (ничего не поставлено, ничего не списано, и вендор ни при чём).
      🔴 Прочитать нечитаемое как ПУСТОЕ правило и «нести рунг в одиночку» — не лечение, и
      отвергается теми же словами, что у двух других читателей: пустым правило отправляет
      трафик отведённого оператора обратно на маршрут, который его отвергает, а здесь этот
      маршрут платный. «Несётся в одиночку» — норма про рунг, которого правило НЕ НАЗЫВАЕТ,
      а нечитаемое не сказало ни этого, ни чего-либо ещё.
      Два сторожа в `tests/test_the_door_that_walks_the_ladder.py` (отказ + положительный
      контроль «читаемое правило всё ещё ходит»), новый укус
      `bite-the-rule-at-the-selection.sh` — три мутации, все красные: дефект как найден,
      «прочитано как пустое» и контроль «отказано всегда». ⚠️ Мутация №1 сперва была
      написана снятием `try` и покраснела СИНТАКСИСОМ — красное от нечитаемого файла не
      укус, а поломка; переписана на подмену класса исключения. Набор: 1317 зелёных.

- [x] 6.3 `seed_from_env` writes settings past the typed validation that the doors rely on
      Корень предыдущей задачи и ещё одной: `settings_store.py:658-675` пишет значения из
      окружения сырыми, не зовя ни `normalize_raw`, ни `validate_raw`. Тем же прогоном
      `GATEWAY_MSISDN="8 (926) 123-45-67"` доехал до приложения в `RouteOffer.number`, а
      `OPERATOR_ROUTES="{not a list"` лёг в `settings` и стал предусловием 6.2.
      Норма «нормализован или отказан в момент сохранения» держится у одной двери и не
      держится у второй — притом что аннотация требования утверждает, что «вторая дверь
      не может забыть». Лечится кодом.
      **Сделано 22.09.2026.** `seed_from_env` гонит каждое значение через ту же пару, что
      и `set_many`: `normalize_raw` → `validate_raw`. Непрошедшее **не пишется вовсе** —
      ключ остаётся с shipped-умолчанием, и следующий старт пожалуется снова; строка с
      умолчанием, записанная вместо отказанного значения, заглушила бы жалобу навсегда.
      Значение в строке лога показывается, только если настройка не секрет: сообщение
      валидатора цитирует отказанное, а токен, отказанный по форме, положил бы себя в лог
      шлюза, который нарочно держит учётные данные вне окружения.
      🔴 Фикс завёл зависимость: `msisdn` нормализуется ПРОТИВ `phone_region`, а регион
      лежит в списке спека НИЖЕ номера. Обходом списка по порядку казахский номер
      нормализовался бы против российского региона на том самом старте, который просил
      Казахстан, — молча. Поэтому ключи, которые читают сами нормализаторы, идут первыми
      (`_READ_BY_THE_NORMALISERS`), а принятое значение кладётся в кэш по ходу, как это
      делает `set_many`. Сторож на это есть (мутация 8), и он тихий без неё.
      Шесть сторожей в `tests/test_the_gateways_own_number_is_normalised_when_saved.py`,
      укус `bite-the-number-normalised-when-saved.sh` вырос с пяти мутаций до **восьми**
      (6 — дефект как найден, 7 — контроль «не сеет ничего», 8 — снятый порядок), все
      красные. Набор: 1315 зелёных.
      ⚠️ Спека должна догнать: аннотация требования говорит «turns five red» — теперь
      восемь. Правка отложена в общий заход 6.11–6.14.

- [x] 6.4 The verification door blocks on refreshing a stale operator row
      Замер: протухшая, но присутствующая строка (`МТС`, −400 дней при TTL 7 дней)
      держит `POST /verifications` 3.01 секунды. `router.py:182` зовёт `record_operator`
      безусловно, а `lookup/operator.py:35-40` пропускает только свежую строку и уходит в
      `voxlink.lookup`; бюджетом оказывается `voxlink_timeout`, а не `operator_lookup_bound`.
      Против «Nothing SHALL be delayed … or stale» и «The bound SHALL be spent only where
      the cache holds no operator at all». В отправителе (`manager.py:605-608`) сделано
      правильно — дверь отстала от него. Лечится кодом.
      **Сделано 22.09.2026.** Решение переехало из `ModemManager._operator_for` в
      `app.lookup.operator.resolve_within_bound`, и дверь зовёт ЕГО: протухшая строка
      берётся как есть, `operator_lookup_bound` тратится только там, где оператора нет
      вовсе, и ничего не падает ни от истечения бюджета, ни от исключения. Метод
      отправителя остался — на нём стоит шов, которым рулят его собственные тесты, — но
      стал делегатом: два вызывающих, обязанных решать одинаково, это одна функция, либо
      одна функция и копия, которая отстаёт.
      ⚠️ Шов переехал вместе с функцией: десять тестов `test_send_path_operator_lookup.py`
      правили `manager_mod.record_operator`, теперь правят `operator_mod.record_operator`
      — иначе подмена целит в имя, которого никто не читает. Три из них покраснели сразу,
      то есть шов был живой, а не декоративный.
      Три новых сторожа (протухшее не обновляется; бюджет тратится на неизвестного;
      положительный контроль «оператор всё-таки записан до ответа»), укус `bite-lookup.sh`
      вырос с двух мутаций до **пяти**. Набор: 1320 зелёных.

- [x] 6.5 A paid ability check can be confirmed, charged and then abandoned unsent
      Сужено злым проходом: сценарий воспроизведён (плата `0.01` записана,
      `sendVerificationMessage` не вызван), но три из четырёх заявленных триггеров
      недостижимы — истечение отрезано порогом `TTL_MIN=30 s` (`tg_carrier.py:91-98`),
      «отмены» в коде нет вовсе, подтверждение чужим рунгом закрыто запросами. Остаётся
      исчерпание попыток через `/check` внутри ~250-мс окна вендора, наносимое владельцем
      токена самому себе. Норма (`outbound-routing/spec.md:461-463`) исключения не знает.
      Лечится спекой (назвать исключение) или кодом (повторная отправка тем же
      `request_id` бесплатна и делает плату возвратной).
      **Решено 22.09.2026: лечится СПЕКОЙ, и правка уходит в общий заход 6.11–6.14.**
      Кодовый вариант не годится ни в одной из двух форм. Отправить «всё равно» нечего:
      к этому моменту верификация окончена, а код обнулён на терминальном окончании, —
      значит пришлось бы либо воскрешать код, либо слать человеку сообщение о
      верификации, которая уже провалена. Повторный вызов с тем же `request_id` запрещён
      тем же требованием абзацем ниже: вендор отвечает на него ошибкой, а не вторым
      сообщением. Остаётся назвать исключение: верификация, кончившаяся между
      подтверждённой проверкой способности и отправкой, — законное основание не
      отправлять; плата записана честно (`cost` и `vendor_ref` на строке рунга), вред
      наносит себе владелец токена, и человек не теряет ничего.
      **Исполнено 22.09.2026 в общем заходе по спеке:** исключение названо в
      `outbound-routing/spec.md` прямо под SHALL'ом, с обоими доводами (код обнулён на
      терминальном окончании; повторный `request_id` запрещён абзацем выше) и с замером
      достижимой ветви.

- [x] 6.6 The status-writer census counts function names, not status writes
      Прогнано поверх копии `queries.py` со вторым `UPDATE … status='rejected'` внутри
      существующей `set_message_delivered` и без своего `spawn_delivery_dispatch`:
      `census: GREEN`, `call-site guard: GREEN`. `tests/test_delivery_hooks.py:60` сверяет
      `set(KNOWN_STATUS_WRITERS)` — только ИМЕНА; объявленный статус не читает никто.
      Требование говорит «every code path», сторож считает функции. Живого дефекта
      сегодня нет, дыра — в сторожe. Верификационная половина
      (`test_verification_outcome_reaches_the_app.py:245-259`) сделана строже и ту же
      мутацию роняет. Лечится кодом теста по её образцу.
      **Сделано 22.09.2026.** `KNOWN_STATUS_WRITERS` стал картой «имя → МНОЖЕСТВО
      записываемых статусов», а перепись разбирает половину `SET` отдельно от `WHERE`:
      два писателя выбирают строки по статусу, в котором те УЖЕ находятся, и условие —
      противоположность записи. Связанный `?` пишется как `?`, а не угадывается.
      Укус новый — `bite-status-writers.sh`, три мутации. Порядок был обратный обычному:
      укус написан ДО правки и показал дыру живьём — мутация 1 (второй `UPDATE ... SET
      status = 'rejected'` внутри `set_message_delivered`) прошла **7 passed**, то есть
      сторож был зелен на нарушении. После правки все три красные, включая контроль
      «новый писатель отдельной функцией» — без него правка выглядела бы как перепись,
      которая вообще ничего не проверяет. Набор: 1320 зелёных.

- [x] 6.7 A bare `expired` puts two different facts in one console line
      `tg_callback.py:146-148` пишет `outcome='expired'` голым словом, а заметку про
      возврат кладёт в `reason`. Воспроизведено обычной последовательностью:
      `v.status='expired'`, `v.reason='expired'` и `r.outcome='expired'` встают в одну
      строку консоли (`admin/templates/messages.html:171`) из двух разных фактов —
      вендорского истечения сообщения и нашего собственного окна (`queries.py:1644`).
      Половина «act on» при этом держится: ни одна ветка не сравнивает
      `verification_rungs.outcome` с `'expired'`, возврат живёт отдельной колонкой.
      Лечится кодом (`delivery_expired` / `window_expired`) либо спекой.
      **Сделано 22.09.2026 — КОДОМ, и спека тут права безоговорочно:**
      `spec.md:426` запрещает записывать и действовать на голый `expired` прямым текстом,
      «every reading of that word SHALL name which of the two fields it came from».
      Исход рунга из вендорского поля доставки пишется как `delivery_expired`
      (`_outcome_word` в `tg_callback.py`; остальные слова вендора идут своими),
      собственное окно пишет `reason='window_expired'`, а СТАТУС верификации остаётся
      `expired` — это слово принадлежит её полю (`spec.md:246`).
      ⚠️ Побочно закрыт дрейф контракта: `docs/verification-api.md` утверждал «`expired`
      arrives with no reason», а код всегда писал туда слово. Теперь абзац говорит
      правду. Сторожа у этого утверждения не было — ни один тест
      `test_verification_contract_doc.py` его не читал.
      Три сторожа, новый укус `bite-expiry-names-its-field.sh` — три мутации, все
      красные, включая контроль «переименовано всё подряд» (он теряет `delivered`,
      `read` и `revoked`, то есть чинит имя ценой факта). Набор: 1323 зелёных.

- [x] 6.8 A paid rung records no operator, so «routed without a known operator» is uncountable
      `routed_operator` пишет единственное место (`queries.py:1866`) и только с трёх
      модемных путей (`manager.py:721,749`, `sms_carrier.py:85`); `verification_rungs` и
      `verifications` оператора не держат вовсе, а `tg_carrier`/`flash_carrier` строк в
      `messages` не создают. Требование `outbound-routing/spec.md:289-349` велит записывать
      случай, «so that the case is countable rather than invisible» — на платных рунгах он
      невидим. Лечится кодом.
      **Сделано 22.09.2026.** `verifications.routed_operator` — аддитивная колонка
      (миграция `_add_column_if_missing`, откат = выкатить старый код: до этой правки её
      не читает никто), пишется ОДИН раз на ходку из `ladder.walk` и ДО отказов: случай,
      выпадающий из счёта ровно тогда, когда его отказали, — та же невидимость.
      На верификации, а не на каждом рунге: это один факт на ходку — лестница есть ответ
      правила для оператора ЭТОГО абонента, и все её рунги поехали за одного и того же.
      🔴 Неизвестный пишется СЛОВОМ `?`, а не NULL-ом: NULL не отличает «поехало ни за
      кого» от «строка старше колонки», и число, по которому пересматривают правило, тихо
      включило бы всю историю. Слово — то же, что у правила (`rule.UNKNOWN`), и написано
      символом, которого не может быть в имени сети; равенство двух написаний держит
      отдельный сторож, иначе они разойдутся молча.
      Превращение `None` → `?` стоит на ГРАНИЦЕ записи, а не у вызывающего: вызывающий,
      который обязан помнить, — вызывающий, который забудет, и записал бы он NULL.
      Четыре сторожа, новый укус `bite-routed-operator-is-countable.sh` — четыре мутации,
      все красные. Набор: 1327 зелёных.

- [x] 6.9 A fee that bought nothing is recorded but not readable beside the spend
      Исход `unanswered` на рунге записывается, но «the count is readable beside the
      attributed spend» не исполняется: во всём `app/` единственный агрегат
      (`queries.py:429`) не про деньги, `SUM(cost)` нет нигде. Лечится кодом.
      **Сделано 22.09.2026 вместе с 6.10 — это три сценария одного требования.**
      `queries.verification_spend(period)` даёт по платному маршруту четыре числа, и их
      четыре потому, что любое складывание теряет чей-то вопрос: `attempts`, `spend`
      (суммы вендоров; возврат уже обнулил свою строку в `record_rung_delivery`, так что
      вычитать никому не надо), `refunded` (видимо рядом со спендом, который уже
      уменьшен: молча усохшее число нечем проверить) и 🔴 `possibly_charged` — СЧЁТ, а не
      сумма: у платы, чей `request_id` до нас не доехал, числа нет вовсе. Сложенная со
      спендом, она была бы догадкой; выброшенная — балансом, уезжающим без причины.

- [x] 6.10 A month's spend and a per-application spend are not answerable
      Данные записаны (`verification_rungs.cost`, `verifications.app_id`), а запроса или
      отчёта, дающего ответ, нет ни в `queries.py`, ни в админке. Два SHALL'а требования
      «What verifications cost is visible before the bill is» этим не исполнены.
      Лечится кодом.
      **Сделано 22.09.2026.** `verification_spend_by_app(period)` отвечает «кто потратил»
      из `verifications.app_id`; обе таблицы выведены на `/admin/stats` — там же, где
      период и остальные счётчики, потому что «читаемо» это ЭКРАН, а не запрос.
      Приложения, не потратившие ничего, отсутствуют, а не стоят нулём: «какие вообще
      есть приложения» — вопрос другой страницы. Бесплатные рунги в отчёт не попадают:
      строка нулей под модемом приглашает спросить, у какого он вендора.
      «Месяц» здесь — катящиеся 30 дней, и страница так и подписана: `app/periods.py`
      объясняет, почему календарный якорь проигрывает на умолчании.
      ⚠️ Укус поймал дыру в МОЁМ сторожe: страница рисует `3.50` дважды (по маршруту и по
      приложению), поэтому проверка по числу оставалась зелёной с ОТКЛЮЧЁННОЙ таблицей
      маршрутов. Сторож переписан на предложения пустого состояния — единственные строки,
      уникальные для каждой таблицы.
      Девять сторожей (`tests/test_what_verifications_cost_is_answerable.py`), новый укус
      `bite-what-verifications-cost.sh` — пять мутаций, все красные. Набор: 1336 зелёных.

- [x] 6.11 Five annotations claim «nothing in production calls this yet», and production does
      Аннотация — такое же утверждение о коде, как SHALL, и эти пять устарели вслед за
      появлением `placement.place`. Поимённо: `outbound-routing/spec.md:607`
      («the gate has no production caller» — а он `router.py:274,304` → `placement.py:168`
      → `gates.py:188`, роутер смонтирован `main.py:131`); блок 728-815 («Counted is not
      produced» — ложно обеими половинами: `ladder.walk` зовётся из `placement.py:162`, а
      у `refusals.record` второй вызыватель `manager.py:751`); `spec.md:181-262`
      («Nothing in production reads the bearer yet … `flash_call` has no probe registered» —
      `probes.py:78`, `router.py:94`, `placement.py:122-128`, `ucaller.py:369-489`, и сама
      заявка это кусает в `bite-flash-call.sh:116`); там же («Still unbacked: every
      rung-skipping clause below» — код есть: `ladder.py:281-291`, `:77`,
      `settings_store.py:79`, `ladder.py:265-267`, `:308-313`);
      `phone-verification/spec.md`, требование 1215+ («The second rung is `flash_call` and
      nothing carries it, task 4.17, blocked on 1.1» — обе задачи закрыты, `tasks.md:8` и
      `:555`, а докстринг `placement.py:88-92` говорит обратное аннотации).
      🔴 Последняя опаснее прочих: на установке с ключом uCaller отклонённый Gateway-ом
      абонент получает платный звонок, а спека обещает громкий пропуск. Лечится спекой.
      **Сделано 22.09.2026 в общем заходе по спеке.** Все пять переписаны фактом, а не
      снятием: гейт достижим через `placement`, `ladder.walk` и `refusals.record` имеют
      боевых вызывателей, бирер читают проба и сборка носителей, рунг-пропускающие
      клаузы обоснованы кодом (неподкреплённым осталось ЧИСЛО, а не путь), и последняя —
      `flash_call` несётся, а не пропускается громко.
      🔴 Урок записан в самих аннотациях: «в продакшне этого никто не зовёт» —
      утверждение САМОУСТАРЕВАЮЩЕЕ: его опровергает любая следующая проводка, и ничто об
      этом не краснеет. Поэтому пять правок — не опечатки, а класс.

- [x] 6.12 The verification capability describes three doors and the contract carries four
      Требование 11-121 говорит, что шлюз отвечает МЕТОДОМ, а `POST /verifications`
      возвращает список предложений и не ставит ничего: метод называется только в
      `POST /verifications/{id}/route`. Противоречие настоящее, и неправа СПЕКА —
      требование строк 1215+ той же дельты существует только при отдельной двери выбора
      («offered, selected, recorded», «walked before the selection is answered»), а
      контракт `docs/verification-api.md:17-30` несёт четыре двери. Устарели вступительный
      абзац требования, два его сценария и перечень владения `spec.md:26-29`.
      Лечится спекой.
      **Сделано 22.09.2026 в общем заходе по спеке.** Вступительный абзац переписан на
      двухшаговую дверь (создание отдаёт id и предложенные рунги; метод выбирается на
      `POST /verifications/{id}/route`, и та дверь отвечает, что из выбора вышло), два
      сценария переписаны под неё, а перечень владения дополнен четвёртой дверью — она
      требовалась другим требованием ТОЙ ЖЕ дельты, несётся контрактом и смонтирована в
      роутере, а в перечне её не было: список дверей — такое же утверждение о коде.

- [x] 6.13 The annotation promises seven mutations that do not exist
      `outbound-routing/spec.md:181-262` обещает «seven mutations» за средовую половину
      учётных данных. Укуса, гоняющего `tests/test_credentials_do_not_live_in_the_environment.py`,
      нет ни в одном из 27 `bite-*.sh`, ни в `bite-code.py`, ни в 414 коммитах истории.
      Тот же дефект заявка уже ловила на `phone-verification/spec.md:623` — это второй
      случай, а не первый. Лечится написанным укусом либо снятым числом.
      **Сделано 22.09.2026 — укус НАПИСАН, число оставлено правдой.**
      `bite-credentials-not-in-the-environment.sh`, ровно семь мутаций, все красные, и
      разложены по ДВУМ поверхностям окружения, потому что ломаются они по-разному:
      `os.environ` в `app/` (старшинство строки над переменной, пустая строка, контроль
      «не сеется ничего», сеятель перестал читать окружение — после этого перепись
      «ровно один читатель» проходит впустую, и её вторая половина именно это ловит, и
      два написания второго читателя: `os.environ` и `from os import getenv`) и
      `BaseSettings(env_file=".env")` в `app/config.py`, где чтение делает pydantic и ни
      одного `os.environ` для переписи нет вовсе. Правки спеки не потребовалось.

- [x] 6.14 The annotation promises five mutations of the dispatch shape that nobody runs
      Сужено: по адресу 764-893 находка убита («seven red» и «mutation 9» сходятся —
      `bite-nobody-is-watching.sh:51-103`, `bite-flash-call.sh:87`), но она настоящая по
      адресу `phone-verification/spec.md:752`: пять мутаций формы рассылки не гоняет
      никто, а `bite-late-call-outcome.sh` — про поздний исход звонка, не про это.
      Лечится написанным укусом либо снятым числом.
      **Сделано 22.09.2026 — укус НАПИСАН, число оставлено правдой.**
      `bite-the-push-is-not-a-message.sh`, ровно пять мутаций, все красные, и пятая —
      та самая, которую обещала аннотация: контракт СООБЩЕНИЯ уезжает под сторожем
      (`id` → `message_id`), и сторож обязан сказать «контракт переехал, перечитай этот
      тест», а не зазеленеть на сравнении, потерявшем смысл. Остальные четыре: предмет
      снова в `id`; предмет в `message_id` (поля, которого у сообщения нет вовсе, —
      сравнение двух тел его поймать не может); номер в двух полях сразу; тело перестало
      называть свой род. Правки спеки не потребовалось.

## 7. Найдено живой пробой на проде 22.09.2026

- [x] 7.1 🔴 **Сторож открытых верификаций убивает звонковый рунг, потому что строит
      реестр без учётных данных uCaller.** `ModemManager._verification_registry`
      (`app/modem/manager.py:1727`) зовёт `build_probes(...)` c `tg_token=…`, но **без
      `ucaller_bearer`**, а у него умолчание `""` (`app/verification/probes.py:53`).
      Дверь тот же реестр строит правильно — `api/router.py:94` передаёт
      `ucaller.configured_bearer() or ""`. Следствие не косметическое: реестр этой петли
      питает сторож из `manager.py:1708-1726`, который перепроверяет рунг у ОТКРЫТОЙ
      верификации и заваливает её, когда рунг перестал предлагаться. Для `flash_call` он
      перестал предлагаться ВСЕГДА, поэтому любая верификация на звонковом рунге умирает
      на первом тике сторожа — примерно через минуту, когда звонок уже размещён и
      оплачен, а телефон абонента ещё звонит. Приложение читает
      `the flash_call route lost the precondition it was offered on`.
      **Замерено живьём:** боевой журнал 22.09.2026 22:06:30 и 22:07:30 MSK печатает
      `Route flash_call: precondition does not hold (no uCaller credential is held)`,
      тогда как `ucaller_key` (32 знака) и `ucaller_service_id` лежат в `settings` с
      21:01 MSK, а дверь в 22:05:56 рунг предлагала. Пробы `5.1`, `5.6` и `5.7` до
      починки не гонять: каждая стоит денег и падает не по своей причине.
      Чинится одной строкой, но чинится ВМЕСТЕ с укусом: мутация, снимающая
      `ucaller_bearer` у этой сборки, обязана краснеть.

      **Починено 22.09.2026 вечером.** `_verification_registry` передаёт
      `ucaller_bearer=ucaller.configured_bearer() or ""`, и вдобавок у `build_probes`
      снято УМОЛЧАНИЕ у обоих учётных параметров (`tg_token`, `ucaller_bearer`): сборщик,
      забывший один, теперь падает на СИГНАТУРЕ, а не на рунге. Поведенческий запрет
      покрывает только две сборки, которые существуют сегодня, — а перепись сборок
      устаревает молча.
      Укус прогнан обеими мутациями на исходно зелёном наборе: (1) `ucaller_bearer=""`
      в манагере → краснеют `test_the_ladder_built_by_the_modem_manager_carries_the_configured_credential`
      и `test_a_call_verification_survives_the_sweep_while_the_credential_is_held`;
      (2) возврат умолчаний в `build_probes` → краснеет
      `test_a_ladder_built_without_the_credentials_fails_on_the_signature`. Набор:
      **1365 зелёных** при тех же шести унаследованных падениях.
      Пробы `5.1`, `5.6`, `5.7` разблокированы кодом — но см. `7.2` перед `5.1`.

- [ ] 7.2 🟡 **Сторож перепроверяет предусловие РАЗМЕЩЕНИЯ там, где размещение уже
      произошло и оплачено.** Вскрыто починкой `7.1`: та вернула сторожу верное чтение
      учётных данных, но не тронула вопрос, который под ней лежал. Норма
      (`verify-by-inbound-contact`, «A verification whose route stops working ends with a
      named reason») написана про `call_in` и вся её аргументация — про него: входящий
      звонок ТРЕБУЕТ живого предусловия весь пятиминутный окно, потому что звонок ещё
      только придёт. Сформулирована она обобщённо — «любой рунг, потерявший предусловие», —
      и это обобщение бьёт по исходящим рунгам, где всё наоборот: выбор маршрута И ЕСТЬ
      размещение, оно платное и уже случилось. Человек уже услышал звонок или прочитал код;
      снятие `ucaller_key` или `tg_gateway_token` в этот момент ничего не отменяет задним
      числом, а сторож завалит верификацию с формулировкой «маршрут потерял предусловие».
      Владелец, правящий учётные данные на `/admin/`, убивает этим все открытые платные
      верификации — и деньги уже потрачены.
      Дешёвое чтение: предусловие `call_in` — про БУДУЩЕЕ событие, предусловие
      `flash_call`/`tg_gateway`/`sms_out` — про размещение, которого больше не будет.
      Значит сторож обязан перепроверять только рунги первого рода.
      **Это правка ПОВЕДЕНИЯ и она про деньги — полоса C, решение владельца, не полоса B.**
      Отдельной заявкой либо разделом здесь; чинить попутно нельзя.

## Хендофф

ветка: worktree-tg-gateway-rung
имя: Q·телеграм-рунг

# Хендофф — рунг `tg_gateway`: коды подтверждения в Telegram

> ## 🔴 23.09.2026, утро — ЗДЕСЬ И СЕЙЧАС: владелец сказал ВЫКАТЫВАТЬ. Полоса **Ops**
>
> Полоса `B` (находка 7.1) закрыта вчера, ветка чистая. Владелец 23.09 сказал дословно
> «выкатывать». Это вторая полоса в сессии и потому новая сессия.
>
> ### Что катим
>
> Голова ветки `40765c8`, `deploy-remote/master` стоит на `4de450a` — **0 позади, 7
> впереди**, то есть чистый fast-forward, мержить нечего. Содержательно едет ровно
> починка 7.1 (`878745f`) плюс документация; миграций НЕТ, схема не меняется.
>
> Путь фиксирован скиллом **`ship-sms-gate`**, он читается первым и целиком. Откат тот же,
> что вчера: `git push -f deploy-remote 4de450a:master`.
>
> ### 🟡 Что НЕ является поломкой, хотя выглядит ею в алертах
>
> 23.09 в 09:19 MSK владелец прислал скриншот двух алертов — `Routing refused` и
> `Send failed` про `sp_app` и МЕГАФОН. Это **не дефект и не следствие вчерашнего выката**:
> правило `мегафон → [tg_gateway, flash_call]` работает как задумано, а путь отправки
> обычного текста берёт ПЕРВЫЙ названный маршрут и только его (`manager.py:681`), и ни один
> из двух не носит произвольный текст. Замер с боевой базы 23.09: `route_refusals` = **10**
> строк (sp_app 9, gmp_app 1), все с оператором МЕГАФОН, с 22.09 14:44 UTC по 23.09 06:21
> UTC — около 15 в сутки. Отдельно проверено: всплеск `expired` 22.09 (27 штук) лежит
> ЦЕЛИКОМ в 12:00–14:25 UTC, то есть ДО выката, и к нему отношения не имеет.
>
> Решение по этому — отдельное и за владельцем (см. блок ниже, «Что делать с МегаФоном»);
> выкату оно не мешает и его не ждёт.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `/Users/deralsem/dev/sms-gate/venv/bin/python`;
> - набор **1365 зелёных** при шести унаследованных падениях; `openspec --strict` 8/8;
> - задачи 116/129; голова `40765c8`, дерево чистое;
> - прод несёт живой клиентский трафик; пуш и есть рестарт сервиса;
> - 🔴 правила проекта — в `/Users/deralsem/dev/sms-gate/AGENTS.md`: он в `.gitignore` и в
>   ворктри НЕВИДИМ;
> - 🔴 время в боевой базе — **UTC**, коробка — MSK; сверяй `date -u`.
>
> ### После выката — что разблокируется
>
> Пробы `5.1`, `5.6`, `5.7` (звонковый рунг) становятся годными: дефект 7.1 уезжает с этим
> выкатом. Они платные и гоняются ТОЛЬКО владельцем и ТОЛЬКО на `+79851600019`; скрипты —
> `~/.claude/tmp/verif-open.sh`, `verif-route.sh <id> <рунг>`, `verif-check.sh <id> <код>`.

> ## 🟢 22.09.2026, поздний вечер — ЗДЕСЬ И СЕЙЧАС: находка 7.1 ПОЧИНЕНА, платные пробы разблокированы. Дальше — человек и деньги
>
> Полоса **B** пройдена и закоммичена (`878745f`). Ветка не выкачена: правка живёт только
> в ворктри и в `worktree-tg-gateway-rung`.
>
> ### Что починено
>
> `ModemManager._verification_registry` (`manager.py:1732`) теперь передаёт
> `ucaller_bearer=ucaller.configured_bearer() or ""` — ровно то, что дверь делала с самого
> начала. Сторож открытых верификаций больше не читает живой credential как отсутствующий,
> и верификация на `flash_call` не умирает через минуту после оплаченного звонка.
>
> Вторая половина — **радиус во времени**: у `build_probes` снято УМОЛЧАНИЕ у обоих учётных
> параметров (`tg_token`, `ucaller_bearer`). Сборщик, забывший один, падает теперь на
> СИГНАТУРЕ. Поведенческий сторож покрывает ровно те две сборки, что существуют сегодня, —
> а перепись сборок устаревает молча, и именно так эта дыра и прожила до боя.
>
> ### Чем это укушено (мутации на исходно зелёном наборе)
>
> - `ucaller_bearer=""` в манагере → краснеют
>   `test_the_ladder_built_by_the_modem_manager_carries_the_configured_credential` и
>   `test_a_call_verification_survives_the_sweep_while_the_credential_is_held`;
> - возврат умолчаний в `build_probes` → краснеет
>   `test_a_ladder_built_without_the_credentials_fails_on_the_signature`.
>
> Красный до правки был увиден с той же формулировкой, что печатал боевой журнал:
> `the flash_call route lost the precondition it was offered on`.
>
> ### 🟡 Находка 7.2 — записана и НЕ починена, это полоса C
>
> Починка 7.1 вернула сторожу верное чтение, но под ней лежит вопрос, которого она не
> трогала: **сторож перепроверяет предусловие РАЗМЕЩЕНИЯ там, где размещение уже произошло
> и оплачено.** Норма написана про `call_in`, где звонок ещё только придёт и предусловие
> обязано держаться всё окно; сформулирована обобщённо — и это обобщение бьёт по исходящим
> рунгам, где выбор маршрута И ЕСТЬ размещение. Владелец, правящий учётные данные на
> `/admin/` при открытой платной верификации, убивает её задним числом. Разбор — `tasks.md`,
> задача `7.2`. Это правка поведения и про деньги: полоса **C**, решение владельца.
>
> ### Что это разблокирует
>
> Пробы `5.1`, `5.6`, `5.7` (звонковый рунг) кодом разблокированы — **но только на ветке**.
> На проде стоит `4de450a`, где дефект живой: гнать `5.1` на боевом хосте ДО выката этой
> ветки по-прежнему значит заплатить за звонок и получить отказ не по своей причине.
> Порядок: выкат (полоса `Ops`, скилл `ship-sms-gate`) → потом пробы.
>
> Недостающая половина пробы `5.5` не тронута: подписанного колбэка от Telegram так и
> нет, это задача `1.6` и вопрос к вендорской документации, а не к нашему коду.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `/Users/deralsem/dev/sms-gate/venv/bin/python`;
> - набор: **1365 зелёных** при тех же шести унаследованных падениях
>   (`test_alert_send_sh` ×4, `test_cds_attribution` ×2 — не наши);
> - `openspec validate --changes --strict` зелёный, 8 из 8;
> - задачи 116/129 (7.1 закрыта, 7.2 заведена);
> - голова ветки `878745f`, дерево чистое; прод несёт `4de450a`;
> - 🔴 правила проекта лежат в `AGENTS.md`, он в `.gitignore` и в ворктри НЕВИДИМ — читай
>   `/Users/deralsem/dev/sms-gate/AGENTS.md`.

> ## 🔴 22.09.2026, 22:10 MSK — ЗДЕСЬ И СЕЙЧАС: рунг Telegram ПРОВЕРЕН ЖИВЬЁМ, и та же проба вскрыла дефект звонкового. Дальше полоса **B**, новой сессией
>
> Выкат позади (блок ниже). Владелец завёл на `/admin/` учётные данные обоих вендоров,
> `tg_gateway_callback_base` и право тратить, после чего сессия подготовила команды, а
> владелец исполнил живые пробы своими руками. Деньги потрачены: **0.01** у Telegram.
>
> ### Что доказано живьём — верификация `id=2`, `+79851600019`
>
> Дверь → правило (оператор распознан как `МегаФон`, записан в `routed_operator`) →
> лестница → рунг `tg_gateway` принял. `vendor_ref = 209314189688851`, `outcome = carried`,
> `cost = 0.01`, `reason = the ability check confirmed and was charged`. Баланс Gateway
> после списания — **99.98** при поле `tg_gateway_balance_floor` = 10.0. Человек прочитал
> код в Telegram, `POST /check` ответил `confirmed`, `attempts = 0`, `notified = 1` —
> исход доехал до приложения.
>
> 🟡 **Проба 5.5 сошлась на четырёх половинах из пяти.** Не хватает пятой — подписанного
> колбэка: за четыре минуты после подтверждения в журнале **ноль** записей о
> `/verifications/tg-callback`. Это же недостающая половина задачи `1.6`. Дверь колбэка
> проверена снаружи независимо: `POST` на публичный адрес отвечает нашим собственным
> `{"detail":"callback refused"}`, то есть путь edge → туннель → приложение живой, и
> молчит именно вендор. Ждать ли отчёт о доставке после подтверждения кода — вопрос к
> вендорской документации, а не к нашему коду.
>
> ### 🔴 Находка 7.1 — звонковый рунг сломан, и проба 5.1 стоила бы денег впустую
>
> Полный разбор — в `tasks.md`, раздел 7. Коротко: `_verification_registry`
> (`manager.py:1727`) строит реестр **без `ucaller_bearer`**, дверь (`api/router.py:94`) —
> с ним. Сторож открытых верификаций (`manager.py:1708-1726`) перепроверяет рунг и валит
> верификацию, когда рунг перестал предлагаться, — а `flash_call` в этой сборке не
> предлагается никогда. Значит верификация на звонке умирает на первом тике, через минуту,
> когда звонок уже оплачен. **В боевом журнале это видно дважды**, 22:06:30 и 22:07:30, при
> живых учётных данных в `settings` с 21:01.
>
> Мы разминулись с этим случайно: выбрали Telegram. Пробы `5.1`, `5.6`, `5.7` до починки
> НЕ гонять — каждая платная и упадёт не по своей причине.
>
> ### Почему новая сессия
>
> Починка — правка в одну строку, но с укусом (мутация, снимающая `ucaller_bearer`, обязана
> краснеть), то есть полоса **B**, а вторая полоса в сессии, кроме `A` и `D`, открывается
> новой. Эта сессия шла полосой `Ops` и стоит 271k контекста.
>
> ### Состояние прода на эту минуту
>
> - выкачен `4de450a`, сервис поднят 17:25:28 MSK, рестартов с тех пор не было;
> - `settings`: `tg_gateway_token` (46 зн.), `ucaller_key` (32 зн.), `ucaller_service_id`
>   = 747277, `tg_gateway_callback_base` = `https://sms.deralsem.ru`,
>   `tg_gateway_sender_username` ПУСТ намеренно (своего верифицированного канала нет —
>   отправитель вендорский), `verification_templates` ПУСТ (для пробы 5.2 понадобится);
> - право тратить: `signage.mprz.ru`, `gmp_app`, `turbo_route_bot`, `mprz_bot`, `sp_app`,
>   `test` — шесть из восьми. Из них дверью пользовался только `test`;
> - потолки `verification_paid_per_hour` = 100 и `..._per_day` = 300 — это СЧЁТ вызовов,
>   не рубли, и выставлены по прокси-трафику (строка отложки `20260920-01`);
> - `route_refusals` пуст: МегаФон-трафика после выката ещё не было, первая живая строка
>   отказа — наблюдение задач 5.2/5.3 и строка отложки `20260920-02`.
>
> ### Скрипты проб лежат готовыми
>
> `~/.claude/tmp/verif-open.sh` (открыть — бесплатно), `verif-route.sh <id> <рунг>`
> (ВЫБРАТЬ — платно), `verif-check.sh <id> <код>`. Токен приложения `test` они берут из
> боевой базы по ssh сами и нигде не печатают. ⚠️ Каталог `~/.claude/tmp` вне git —
> переживут ли они уборку, не обещано.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `/Users/deralsem/dev/sms-gate/venv/bin/python`;
> - набор: 1359 зелёных при шести унаследованных падениях; `openspec --strict` 8/8;
> - задачи 115/128 — раздел 7 добавил находку 7.1;
> - ствол подтянут: локальный `master` = `62020d3`, код ствола совпадает с боевым.

> ## 🔴 22.09.2026, 17:25 MSK — ЗДЕСЬ И СЕЙЧАС: ВЫКАЧЕНО В ПРОД. Дальше только человек у железа
>
> Полоса **Ops** пройдена. `4de450a` (мерж ствола в ветку) уехал fast-forward'ом в
> `deploy-remote:master` поверх `40ddbfb`, `post-receive` сделал `checkout -f`, сервис
> рестартован **17:25:28 MSK**, старт чистый: подняты все петли, включая новые
> `Verification loop` и `Routing-rule review loop`, модем переоткрыт за 0 с.
>
> ### Что стоит на коробке ПОСЛЕ выката
>
> - **Миграция отработала**: созданы `verifications`, `verification_rungs`,
>   `route_refusals`, `route_rule_entries`, `inbound_calls`; добавлены
>   `messages.routed_route`, `messages.routed_operator`, `messages.verification_id`,
>   `apps.may_spend`. Прогнана заранее на точной копии боевой СХЕМЫ — второй прогон чист,
>   данные целы;
> - **правило в силе со штатным содержимым**: `мегафон → [tg_gateway, flash_call]`,
>   `* → [sms_out]`, `? → [sms_out]`; `route_rule_entries` синхронизированы в 14:25:29 UTC;
> - настроек стало **57** (было 29). Учётные данные обоих вендоров **пусты**
>   (`tg_gateway_token`, `ucaller_key`, `ucaller_service_id`), `verification_templates`
>   пуст, `may_spend` = 0 у всех восьми приложений;
> - `/admin/stats` отвечает 401 (дверь есть, нужен вход), `/admin/` тоже; 500 нет нигде.
>
> ### 🔴 Что это значит для МегаФона ПРЯМО СЕЙЧАС
>
> Платная лестница не может разместить ничего: ни учётных данных, ни права тратить. Значит
> вся МегаФон-отправка обычного текста уходит в **отказ** — это задачи 5.2 и 5.3, и это
> ровно то наблюдение, которого они ждут. Замер до выката: за 14 дней 178 сообщений
> МегаФону от четырёх приложений (sp_app 116, gmp_app 49, mprz_bot 12, turbo_route_bot 2),
> из них **38 всё-таки доставились модемом** — вот столько доставок отказ съест. Владелец
> сказал «катим как есть», зная это.
>
> `route_refusals` на момент записи **пуст**: МегаФон-трафика после рестарта ещё не было.
> Первая строка там и есть живое наблюдение 5.2/5.3 — и строка отложки
> `sms-gate-ec2f9e87/20260920-02` («отказ МегаФону живьём не видел никто — ветка не на
> master») с этого момента достижима: ветка на master.
>
> ### Откат — один, и он дешёвый
>
> Выкатить старый код: `git push -f deploy-remote 40ddbfb:master`. Новых колонок он не
> читает, дропать нечего. Бэкап базы снят ДО выката:
> `~/sms-gate-backups/sms.db.pre-route-sends-by-operator-20260922-171948`
> (`integrity_check ok`, 2471 сообщение), путь продублирован в `LATEST`.
>
> ### 🔴 Ловушка, оплаченная этим выкатом: время в базе — UTC, коробка — MSK
>
> `messages.created_at` пишется `CURRENT_TIMESTAMP`, а это **UTC**, тогда как `date` на
> коробке показывает MSK. Я прочитал `14:14` как MSK и объявил владельцу «трафика нет три
> часа» — на деле это было `17:14 MSK`, одиннадцать минут назад. В момент пуша в `sent`
> висели **2473 и 2474**, созданные за две минуты до рестарта. Они уже были отданы модему
> (`sent` = отправлено, ждёт отчёта), так что рестарт их не отменил, но правило памяти
> «`pending` и `sent` обязаны быть нулём» я объявил выполненным, когда оно выполнено не
> было. Разница в три часа — ровно смещение MSK; сверяй `date -u`, а не `date`.
>
> ### Что осталось — те же 12 задач, ни одной сессии не по зубам
>
> `1.2`, `1.4`, `1.6`, `1.12`, `3.2a` и весь раздел **5** (`5.1`–`5.7`). Порядок живых проб
> и что из них НЕ проба — в блоке ниже, он не устарел. До первой живой пробы владельцу
> нужно завести на `/admin/` учётные данные вендоров, шаблон для `sp_app` и `may_spend`
> тому приложению, которым будет пробовать.
>
> ### Ствол отстал, и это надо подтянуть
>
> Локальный `master` (в основном чекауте, `a5089bd`) теперь **на 132 коммита позади**
> деплой-таргета: приземлить его `--ff-only` я не стал — в том дереве живёт сестринская
> сессия с незакоммиченными `.claude/waiting/*`, и один из этих файлов правит и моя ветка.
> `land.sh` у проекта нет вовсе. Подтянуть стволом, когда то дерево освободится.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `/Users/deralsem/dev/sms-gate/venv/bin/python`;
> - набор: **1359 зелёных** при тех же шести унаследованных падениях;
>   `openspec validate --changes --strict` зелёный (8 из 8);
> - прод несёт живой клиентский трафик, пробы — только на `+79851600019` и только владельцем.

> ## 🔴 22.09.2026, вечер — ЗДЕСЬ И СЕЙЧАС: владелец сказал ВЫКАТЫВАТЬ. Полоса **Ops**
>
> Предыдущая линия закрыла раздел 6 целиком и остановилась на границе полос: выкат — это
> `Ops`, вторая полоса, а вторая полоса, кроме `A` и `D`, открывается новой сессией.
> Расщеплено по контекст-метру на 443k.
>
> **Состояние ветки:** задачи 115/127, набор **1359 зелёных при шести унаследованных
> падениях** (`test_alert_send_sh` ×4, `test_cds_attribution` ×2 — не наши),
> `openspec validate --changes --strict` зелёный, дерево чистое, голова `76d8979`,
> отметка круга стоит по текущей редакции спеки (`726103d6…`).
>
> ### 🔴 ПЕРВЫЙ ШАГ — прочитать `~/.claude/skills/derflow/_ship.md`
>
> Там Ops-гейт, приземление ветки, `land.sh` и деплой-таргет. Полоса без движка —
> угадывание, и здесь оно оплачивается чужими деньгами и чужим трафиком.
>
> **Деплой-таргет — `master` через ремоут `deploy-remote`** (память
> `deploy-target-is-master-not-main`; ремоут `deploy` мёртв, `main` не деплоится).
>
> ### Что именно везём
>
> - 12 коммитов от `531493c` до `76d8979`: весь раздел 6 (четырнадцать находок свипа);
> - **миграция аддитивная и ровно одна** — `verifications.routed_operator TEXT`
>   (`_add_column_if_missing`). Ни одна колонка не дропается, ни один тип не меняется;
>   **откат = выкатить старый код**, он новой колонки не читает;
> - поведенческие изменения, заметные снаружи: `GET /sms/{id}` отвечает **404** на
>   сообщение, несущее верификацию (раньше отдавал его текст с кодом внутри);
>   `POST /verifications/{id}/route` на нечитаемом правиле отвечает **422**, а не 500;
>   `reason` истёкшей верификации теперь `window_expired`, исход рунга —
>   `delivery_expired`; `docs/verification-api.md` поправлен под оба;
> - новая страница счётчиков: `/admin/stats` несёт траты по рунгам и по приложениям.
>
> ### 🔴 Прод несёт ЖИВОЙ КЛИЕНТСКИЙ ТРАФИК
>
> Память `sms-gate-prod-carries-real-customer-traffic`. Любая тестовая отправка пишет
> настоящему человеку; пробы — только на номер, выпущенный владельцем (`+79851600019`).
> Каждая проба платного рунга **стоит денег** и исполняется ВЛАДЕЛЬЦЕМ, не сессией.
>
> ### Порядок живых проб: пункты НЕ по одному — три из них дают друг друга
>
> 1. **1.2 → 1.4.** Один живой `initCall` на `+79851600019` отвечает на оба: звонит ли
>    аппарат и совпадают ли последние четыре цифры с переданным `code` (1.2), и что
>    реально списано — читается из захвата `getInfo` того же вызова (1.4). ⚠️ `balance`
>    у `getInfo` — состояние ДО списания этой операции.
> 2. **5.5 → 1.6 → 5.6.** Первая живая верификация через рунг Telegram на проде порождает
>    подписанный колбэк — его захват и есть недостающая половина 1.6 (`sms.deralsem.ru`
>    публичен и доезжает сюда через `wg-burns`, ловить есть куда). Только ПОСЛЕ 5.5 имеет
>    смысл 5.6 — переход по рунгам: МегаФон, отклонённый Gateway-ом, затем звонок, и обе
>    строки рунгов принадлежат ОДНОЙ верификации с одним кодом.
> 3. **5.1** — сквозная на звонковом рунге; **5.7** — на стоковых настройках: рунг без
>    учётных данных обязан кричать и завершиться звонком (единственное место заявки, где
>    дыра в конфигурации стоит денег молча).
> 4. **Наблюдение, а не проба: 5.2, 5.3, 5.4.** 5.2 — не-МегаФон по-прежнему уезжает SMS
>    (только на пробный номер!); 5.3 — отказ срабатывает на собственном сообщении
>    владельца к МегаФону, и владелец решает, ждать ли живого сообщения `gmp_app`;
>    5.4 — неделя трат против ОБОИХ балансов, и читается она теперь прямо со страницы
>    `/admin/stats` (её построили задачами 6.9 и 6.10: `possibly_charged` — счёт, а не
>    сумма; расхождение баланса и спенда ищется этими двумя числами).
>
> ### Не пробы вовсе — не искать их в проде
>
> - **3.2a** — акт ВЛАДЕЛЬЦА: отдать `docs/verification-api.md` в `sp_app`. Документ
>   написан 21.09.2026, передача — его условие от 18.09;
> - **1.12** — дефект ЧУЖОЙ заявки `backup-uplink`: на резервном аплинке Telegram не
>   доезжает (замер 18.09), и чинится это маршрутом, а не здесь. Эта заявка обязана была
>   лишь перестать предполагать обратное — и перестала.
>
> ### Чего делать НЕЛЬЗЯ
>
> - жать `openspec archive` — `--yes` законен только при нуле незакрытых задач, а их 12;
> - править `specs/` — снимется отметка круга, а второго круга у заявки нет;
> - гасить строки реестра (`ack`, `taken`, `done`) — только по прямой просьбе владельца.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `/Users/deralsem/dev/sms-gate/venv/bin/python`;
> - хендоффов на ветке ДВА, этот — `openspec/changes/route-sends-by-operator/HANDOFF.md`;
> - прямой ssh до `derserver` есть, read-only замеры снимаются сессией, `sudo` — владельцу
>   (память `ssh-to-derserver-is-direct`).

> ## 🔴 22.09.2026, вечер — ЗДЕСЬ И СЕЙЧАС: РАЗДЕЛ 6 ЗАКРЫТ ЦЕЛИКОМ. Сессией больше не берётся ничего
>
> **Задачи 115/127.** Все четырнадцать находок свипа (6.1–6.14) отработаны. Набор: **1336
> зелёных** при тех же шести унаследованных падениях (`test_alert_send_sh` ×4,
> `test_cds_attribution` ×2 — не наши). `openspec validate --changes --strict` зелёный.
> Дерево чистое, 11 коммитов от `531493c` до `58167aa`.
>
> ### 🟢 Отметка круга ПОСТАВЛЕНА по новой редакции спеки
>
> Правки `specs/` шли ОДНИМ заходом (6.5, 6.11, 6.12 плюс догон аннотаций под весь
> кодовый раздел), сразу после него — `openspec-critique-record.sh`. Хеш `726103d6…`.
> Второго круга не будет и не нужно: каждая правка — приговор проверенной находки, новой
> территории не добавлялось.
>
> ### Что теперь стоит в коде (для того, кто придёт менять)
>
> - **граница секрета — в `queries.get_message`** (`verification_id IS NULL`, дверь
>   отвечает 404): рунг `sms_out` складывает код в `messages.text`, и `GET /sms/{id}`
>   отдавал его владеющему приложению;
> - **`seed_from_env` валидирует**, непрошедшее НЕ пишет (ключ остаётся с умолчанием, и
>   следующий старт жалуется снова); ключи, которые читают нормализаторы (`phone_region`),
>   сеются первыми;
> - **`app.lookup.operator.resolve_within_bound`** — ОДНО решение на отправителя и на дверь
>   верификации. Шов подмены резолвера переехал туда же: тесты правят
>   `operator_mod.record_operator`, а не `manager_mod`;
> - **`verifications.routed_operator`** — новая аддитивная колонка (откат = выкатить старый
>   код). Неизвестный оператор пишется словом `?`, не NULL-ом;
> - **`delivery_expired` / `window_expired`** — голого `expired` больше нет нигде;
> - **`/admin/stats` несёт траты**: `verification_spend` и `verification_spend_by_app`,
>   `possibly_charged` — счёт, а не сумма.
>
> ### Укусов теперь 34 `bite-*.sh` плюс `bite-code.py`
>
> Семь новых — `the-rule-at-the-selection`, `status-writers`, `expiry-names-its-field`,
> `routed-operator-is-countable`, `what-verifications-cost`,
> `credentials-not-in-the-environment`, `the-push-is-not-a-message` — и три выросших
> (`bite-code.py` 19→21,
> `bite-the-number-normalised-when-saved.sh` 5→8, `bite-lookup.sh` 2→5).
> 🔴 **Два укуса написаны ДО правки и показали дыру живьём** — 6.6 (перепись шла зелёной
> на втором `UPDATE` внутри известного писателя) и 6.9/6.10 (мой собственный сторож
> страницы был зелен с ОТКЛЮЧЁННОЙ таблицей: `3.50` печатается на странице дважды).
> Это порядок, который стоит повторять.
>
> ### 🔴 Дальше — только человек у железа
>
> Открыто **12 задач**, и все до одной — живая проба или владелец: `1.2`, `1.4`, `1.6`,
> `1.12`, `3.2a` и весь раздел **5** (`5.1`–`5.7`). Прод несёт живой клиентский трафик.
> Жатва (`openspec archive`) до них невозможна: `--yes` законен только при нуле незакрытых.
>
> ### Уроки, оплаченные этим разделом
>
> - **единица счёта сторожа = единица нормы** — память
>   `a-guards-unit-of-counting-must-match-the-norms` (обе инстанции теперь помечены
>   починенными);
> - **«в продакшне этого ещё никто не зовёт» — оговорка с истекающим сроком**: её
>   опровергает любая соседняя правка, и ничто не краснеет. Новая память
>   `nobody-calls-this-yet-expires-silently`. Пять таких аннотаций из шестнадцати находок.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `/Users/deralsem/dev/sms-gate/venv/bin/python`;
> - полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан;
> - деплой-таргет — `master` через `deploy-remote` (память), и это НЕ решение сессии.

> ## 🔴 22.09.2026, поздняя ночь — ЗДЕСЬ И СЕЙЧАС: свип ПРОЙДЕН, четырнадцать задач ждут работы
>
> **Задачи 101/127** — было 101/113, раздел 6 `tasks.md` добавил четырнадцать находок свипа.
> Набор: **1330 зелёных** при тех же шести унаследованных падениях (`test_alert_send_sh` ×4,
> `test_cds_attribution` ×2 — не наши); прогнан после всей работы, код не менялся ни разу.
> `openspec validate --changes --strict` зелёный. Дерево чистое, коммиты `16ba538` и `d125e13`.
>
> ### 🟢 СВИП ЗАКОНЧЕН. Не перезапускать, не переспрашивать разрешение
>
> Шесть чекеров по двадцати требованиям, утверждавшим «код это делает» (шестнадцать
> `[backed]` плюс четыре БЕЗ аннотации вовсе — неаннотированное утверждает об основании
> без оговорок, и это та же мишень): **256 backed · 14 contradicted · 4 unbacked**.
> Ни один воркер не скосил ровно — счёт по уровням здоров.
>
> Два злых прохода по девятнадцати находкам: **выжило 16, убито 1, сужено 2**. Ложных
> убийств нет. Вердикты — восемь файлов `sweep-2026-09-22-*.md` рядом со спекой; читай их
> перед задачей, там доказательства и воспроизведения, а в `tasks.md` только приговор.
>
> Потолок назывался ДО запуска и соблюдён: 6 × $10 + 2 × $10 ≈ $80.
>
> ### Оси 2 и 3 закрыты тоже, веера не потребовали
>
> `check.py` 9 находок → 8. Настоящая была одна: сестринская запись
> `gateway-sim-carries-the-sender-accounts-number` называла `app/routing/login_codes.py`,
> которого нет НИ В ОДНОЙ ветке. Удержание кодов входа существует — это параметр `redact`
> у `_spawn_dispatch` в `app/modem/manager.py`, и только на ЭТОЙ ветке; **на `master` и на
> бою удержания нет, оповещение безусловное**. Починено точечно.
> Противоречий спеки и памяти нет. Остальные 8 находок — артефакты индексатора, не гниль.
>
> ⚠️ **Ловушка, оплаченная тут же:** путь, названный в памяти ЧТОБЫ СКАЗАТЬ «его нет»,
> сторож читает как заявку на существование и краснеет вечно. `check.py` разбирает только
> то, что в обратных кавычках, — с такого пути кавычки надо снимать.
>
> ### ПЕРВЫЙ ШАГ — 6.1, и она одна тяжелее прочих тринадцати
>
> Владеющее приложение забирает СВОЙ ЖЕ код через `GET /sms/{id}` и закрывает верификацию,
> не дождавшись человека. Воспроизведено сквозным прогоном, не вычитано:
> `select 200 {'code': None}` → `GET /sms/1` отдал `'SokolParking: 3164 is your code'` →
> `POST /check` вернул `confirmed`. Это норма «The code never appears outside the matcher»,
> нарушенная в пользу того, кто код заказал.
>
> ### Порядок: код отдельно, спека ОДНИМ заходом
>
> 6.1–6.10 — код и тесты, идут как обычная работа.
> 🔴 **6.11–6.14 правят `spec.md`, а значит снимают отметку круга — хеш покрывает `specs/`.**
> Делай их ОДНИМ заходом и сразу зови
> `~/.claude/hooks/openspec-critique-record.sh route-sends-by-operator "<тот же текст>"`.
> Второго круга не будет; молчать нельзя.
>
> **6.3 — корень двух других.** `seed_from_env` пишет настройки мимо типизованной проверки;
> оттуда и нечитаемое правило 6.2, и ненормализованный `GATEWAY_MSISDN`. Чинить её первой
> из кодовых — иначе 6.2 лечится симптоматически.
>
> ### 🔴 Урок свипа, который дороже его находок
>
> **Единица счёта сторожа обязана совпадать с единицей нормы** — иначе он зелен на
> нарушении и выглядит исправным. В одной этой заявке оплачено ТРИЖДЫ: 4.60 (писатели
> вместо концовок), 6.6 (имена функций вместо записей статуса), 6.1 (префикс пути вместо
> модели). Записано памятью `a-guards-unit-of-counting-must-match-the-norms`.
>
> **Второй: аннотация стареет вслед за кодом, и молча.** Пять из шестнадцати выживших
> находок — аннотации, уверяющие «в продакшне этого ещё никто не вызывает», притом что
> вызывают. «Нет продакшн-вызывателя» — самоустаревающее утверждение: его опровергает
> любая последующая проводка, и ничто об этом не краснеет.
>
> **Третий: разошедшихся чекеров рассуживает чтение спеки ЦЕЛИКОМ.** Два воркера спорили
> об `r.verification_id <> ?`; злой проход убил находку, найдя SHALL той же дельты
> (`spec.md:1276`), которого первый чекер просто не дочитал.
>
> ### Чего свип НЕ разблокировал
>
> Жатва по-прежнему невозможна: **12 задач** живой пробы или владельца — `1.2`, `1.4`,
> `1.6`, `1.12`, `3.2a` и весь раздел **5**. Прод несёт живой клиентский трафик.
> Новые четырнадцать сессией берутся ВСЕ.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `/Users/deralsem/dev/sms-gate/venv/bin/python`;
> - укусов 26 + `bite-code.py`; ⚠️ мутировать `app/` при живых сестринских сессиях нельзя —
>   воркеры свипа вместо прогона проверяли, что якоря резолвятся ровно по разу;
> - полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан.

> ## 🔴 22.09.2026, ночь — ЗДЕСЬ И СЕЙЧАС: владелец сказал «Запускать» — гони СВИП
>
> **Задачи 101/113.** Набор: **1330 зелёных** при тех же шести унаследованных падениях
> (`test_alert_send_sh` ×4, `test_cds_attribution` ×2 — не наши).
> `openspec validate --changes --strict` зелёный. Дерево чистое, 11 коммитов от `51eccee`.
>
> Расщеплено по контекст-метру на 473k: предыдущая линия закрыла круг критики целиком и
> остановилась ПЕРЕД веером, потому что веер — ровно то, чего нельзя начинать на таком
> контексте.
>
> ### 🟢 РАЗРЕШЕНИЕ ВЛАДЕЛЬЦА УЖЕ ЕСТЬ. Спрашивать заново не надо
>
> На вопрос «свип — запускать?» владелец ответил **«Запускать»** 22.09.2026. Это разрешение
> на фанаут, и оно уже дано; переспрашивать — значит платить ходом за то, что решено.
>
> ### 🔴 ПОТОЛОК: мой прежний был занижен вдвое, канон поправил
>
> Я назвал «4 воркера × $5 ≈ $20». **Это неверно дважды.** Канон `derflow/SKILL.md`
> (замер по 918 воркерам в 152 веерах) говорит: среднее $5, девятый дециль **$10**, и
> **тяжёлое задание считается по $10**. Чтение спеки в 2390 строк против 7238 строк кода —
> тяжёлое. И единица веера не файл: `_conformance-sweep.md` кладёт по чекеру на SHALL.
>
> **Триаж уже проведён, чтобы ты не платил за него ходами:**
>
> | | число |
> |---|---|
> | SHALL всего | **302** — по чекеру на каждый было бы ≈ $3000, это ловушка, а не план |
> | требований | **32** |
> | из них `[backed]` | **20** ← вот настоящая мишень |
> | `[partly backed]` | 9 — они сами признают своё состояние |
> | `[unbacked]` | 5 — тоже признают |
> | без аннотации | 1 — `delivery-dispatch` / «Every status writer notifies» |
>
> Мишень свипа — **двадцать `[backed]`**: именно они утверждают «код это делает», а
> утверждение об основании — такое же утверждение о коде, как всякое другое. Это буквальный
> урок задачи 4.60, купленный одиннадцатью призрачными укусами.
>
> **Называю потолок до запуска: `6` воркеров × `$10` ≈ `$60`** (по 3–4 требования на воркера,
> сгруппированных по капабилити), **плюс злой проход по выжившим `2` × `$10` ≈ `$20`** —
> **итого ≈ $80**. Форма — твоя; потолок назови вслух СВОЙ, если поменяешь, но назови ДО
> запуска, а не постфактум.
>
> ### Как гнать — обязательное, не пожелания
>
> - справочник — `~/.claude/skills/_conformance-sweep.md`; здесь работает **исключение
>   Lane C-drain**: ось 1 идёт против ДЕЛЬТЫ заявки, вопрос «реализует ли код то, что эта
>   дельта утверждает», и отсутствие `normative` baseline блокером НЕ является;
> - 🔴 **обязателен опровергающий проход**, и в задание каждому воркеру кладётся дословно:
>   «пустой ответ ценнее выдуманной находки» и «не убивай подгонкой: ложное убийство хуже
>   ложной находки»;
> - 🔴 **счёт по уровням: косит ровно — сломан.** Воркер, у которого всё `contradicted` или
>   всё `backed`, подозреваемый, а не источник;
> - вердикт каждого воркера — **ФАЙЛОМ рядом со спекой** (`sweep-2026-09-2X-<что>.md`),
>   наверх строка. Многостадийная процедура стартует, только если промежуток переживает
>   сессию; умершая на середине стадия врёт «не сделана»;
> - находка НЕ остаётся отчётом: каждая перезаходит задачей A/B/C через derflow;
> - оси 2 и 3 (спека↔память, память↔код) дешёвые и веера не требуют — `check.py` их уже
>   частично несёт: 9 находок, все про гигиену памяти.
>
> ### Чего свип НЕ разблокирует
>
> Жатва невозможна независимо от свипа: открыты **12 задач**, и все до одной — живая проба
> или владелец. `1.2`, `1.4`, `1.6`, `1.12`, `3.2a` и весь раздел **5** (`5.1`–`5.7`).
> Прод несёт живой клиентский трафик, сессией они не берутся. Свип — последнее, что делается
> СЕССИЕЙ; дальше заявка ждёт человека у железа.
>
> ### Что закрыла предыдущая линия (все семь находок круга)
>
> - ✅ **4.61, 4.63** — построены позапрошлой линией;
> - ✅ **4.62** — лимиты номера решаются и берутся ОДНИМ оператором. `per_number_gate` снят;
>   `queries.claim_paid_rung` — условный `INSERT … SELECT … WHERE`, через него `ladder.walk`
>   пишет каждый платный рунг. Сторож нарочно передаёт `walk` ПУСТУЮ связку гейтов.
>   🔴 У названной ловушки был второй этаж: лестница клеймит второй платный рунг, когда строке
>   первого ноль секунд от роду, — счёт исключает свою же ходку (`r.verification_id <> ?`);
> - ✅ **4.64** — `gateway_msisdn` стал типом настройки `msisdn`. 🔴 Пятая мутация опровергла
>   мой прогноз: перенос проверки на ИСПОЛЬЗОВАНИЕ не озеленяет дверной тест, потому что поле
>   нормализуется, а предложение рядом собирается из того же сырого значения;
> - ✅ **4.60** — все одиннадцать укусов написаны и прогнаны, **83 мутации, выживших нет**;
> - ✅ **4.65** — проверка на старте + `notify` (решение владельца 22.09);
> - ✅ **4.66** — потеря сделана видимой, не смягчена (решение владельца 22.09).
>
> ### 🔴 Что эта ветка узнала про УКУСЫ — дороже самих скриптов
>
> **Укус — это не подтверждение, а ПОИСК.** Четыре настоящие дыры за линию:
>
> 1. подтверждающий апдейт `check_verification` не проверял владельца — через дверь
>    предъявляется только НЕВЕРНЫЙ код, `code = ?` держит апдейт, а чтение двери отвечает 404
>    раньше матчера: **два фильтра перед тем самым, который проверяли**;
> 2. концовка ПОДМЕТАНИЯ не охранялась — счёт по ПИСАТЕЛЯМ вместо концовок спрятал её:
>    `check_verification` держит две из четырёх, поэтому «все три» покрывали не то;
> 3. порядок проверок колбэка не был утверждён ничем — при подписи ПЕРВОЙ всякий, кто
>    дотягивается до публичной двери, поднимает кредитный алерт просроченным мусором;
> 4. число «в полёте» утверждалось только как «число» — нужен был стенд с отчитавшимся и с
>    некупленным рунгом.
>
> **Мутации, покрасневшие лишь со второго прицеливания, и почему — читай перед своим первым
> укусом:**
> - переименование ЗНАЧЕНИЯ константы исхода — тождество на данных теста: сторож сравнивает
>   с той же константой. Мутировать надо место, которое РАЗЛИЧАЕТ (карту `_OUTCOME`);
> - узкий файл тестов объявляет выжившим сторожа, который просто не запускался: свойство
>   лежало поперёк границы двух файлов — гоняй оба;
> - снятая ветвь ≠ изменённый исход: убрать словарь отказов абонента не делает отказ отказом
>   НАМ, он проваливается в `unclassified`;
> - календарный день, вставленный в ОБЩИЙ шаблон, расширяет все три окна вместо одного и
>   убивает положительные контроли заодно с целью — цель одна, мутация одна.
>
> ⚠️ **Три ловушки якорей, каждая оплачена:** отступ четыре пробела там, где ожидались восемь
> (`template._entry`); одинарная кавычка внутри якоря, которую bash не переживает — обошли,
> заменив хвост выражения на `or ", ".join(`; и мутация, оставляющая ДВА `WHERE` подряд —
> синтаксическая ошибка краснит ВСЁ и выглядит как сильная находка.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`;
> - **укусов 26**, все с трапом, без `| head`. `bite-code.py` — единственный на Python:
>   девятнадцать мутаций с многострочными якорями, таблица читается там, где цепочка
>   одинарных кавычек не читается;
> - 🔴 отметка круга обновляется на КАЖДОЙ правке `spec.md` — хеш покрывает `specs/`. Правишь
>   спеку — зови `~/.claude/hooks/openspec-critique-record.sh route-sends-by-operator "<тот же
>   текст>"`, а не молчи. Круг снят и отмечен, **второго не будет**;
> - гейтов теперь **три** (`blacklist`, `entitlement`, `ceiling`): лимит номера ушёл из списка
>   на границу записи рунга. `gates.for_paid_ladder` трёхаргументная;
> - `check.py` — 9 находок, все про гигиену памяти. Девятая пришла В ХОДЕ прошлой линии от
>   СЕСТРИНСКОЙ: `gateway-sim-carries-the-sender-accounts-number.md` (строка индекса 123 знака
>   при пределе 120, путь `app/routing/login_codes.py` не существует). Не трогали: чужая
>   память, та сессия могла ещё писать. Если она уже молчит — почини по канону памяти;
> - ⚠️ прод крутит код от 03.09.2026, где раздела `Verification` нет вовсе; на `master` тоже.
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан, ты
> в нём. Ветка стоит на `worktree-verify-by-inbound-contact`, на `master` этого нет.

> ## 🔴 22.09.2026, вечер — ЗДЕСЬ И СЕЙЧАС: круг критики закрыт ЦЕЛИКОМ, дальше свип и владелец
>
> **Задачи 101/113.** Набор: **1330 зелёных** при тех же шести унаследованных падениях
> (`test_alert_send_sh` ×4, `test_cds_attribution` ×2 — не наши).
> `openspec validate --changes --strict` зелёный.
>
> Восемь коммитов этой сессии: `2b62de9` 4.62 · `df43ec1` 4.64 · `dde342e` `c1817e9` `83c12b9`
> `3fdd217` `c90d8c6` — 4.60 по частям · `cf4577c` механика · `364059d` 4.65 и 4.66.
>
> ### Все семь находок круга построены. Открытых задач из круга НЕТ
>
> - ✅ **4.61, 4.63** — построены прошлой сессией;
> - ✅ **4.62** — лимиты номера решаются и берутся ОДНИМ оператором. `per_number_gate` снят;
>   `queries.claim_paid_rung` — условный `INSERT … SELECT … WHERE` со всеми тремя лимитами
>   клаузами, через него `ladder.walk` пишет каждый платный рунг. Сторож нарочно передаёт
>   `walk` ПУСТУЮ связку гейтов: инвариант на границе, а не в списке, который дверь обязана
>   не забыть собрать. 🔴 У названной ловушки был второй этаж: лестница клеймит второй платный
>   рунг, когда строке первого ноль секунд от роду, — счёт исключает свою же ходку;
> - ✅ **4.64** — `gateway_msisdn` стал типом настройки `msisdn`;
> - ✅ **4.60** — все одиннадцать укусов написаны и прогнаны, **83 мутации, выживших нет**;
> - ✅ **4.65** — проверка на старте + `notify` (решение владельца);
> - ✅ **4.66** — потеря сделана видимой, не смягчена (решение владельца): `stale` и
>   `signature` считаются порознь, подписный отказ несёт число рунгов в полёте.
>
> ### 🔴 ПЕРВЫЙ ШАГ — свип «код против спеки», и он ПОСЛЕДНЕЕ, что делается сессией
>
> Жатва невозможна: открыты **12 задач**, и все до одной — живая проба или владелец.
> `1.2`, `1.4`, `1.6`, `1.12`, `3.2a` и весь раздел **5** (`5.1`–`5.7`). Ни одна сессией
> не берётся: прод несёт живой клиентский трафик.
>
> Свип — веер, потолок называется ДО запуска: спека 2390 строк, 4 капабилити, 32 требования,
> 140 сценариев → **4 воркера × $5 ≈ $20**, плюс злой проход по выжившим. Обязателен
> опровергающий проход, и в задание кладётся «не убивай подгонкой: ложное убийство хуже
> ложной находки». Справочник — `~/.claude/skills/_conformance-sweep.md`.
>
> ### Что эта сессия узнала про УКУСЫ — дороже самих скриптов
>
> 🔴 **Укус — это не подтверждение, а поиск.** Одиннадцать скриптов 4.60 дали **две
> настоящие дыры** (обе в `bite-code.py`), и ещё **две** нашлись в сторожах 4.66, написанных
> в тот же час. Восемь скриптов легли с первого захода — значит сторожа под ними были
> настоящими, а не только названными. Это и есть ответ на вопрос задачи.
>
> **Найденные дыры, поимённо:**
> 1. подтверждающий апдейт `check_verification` не проверял владельца — через дверь
>    предъявляется только НЕВЕРНЫЙ код, `code = ?` держит апдейт, а чтение двери отвечает 404
>    раньше матчера: **два фильтра перед тем самым, который проверяли**;
> 2. концовка ПОДМЕТАНИЯ не охранялась вовсе — счёт по ПИСАТЕЛЯМ вместо концовок спрятал её:
>    `check_verification` держит две из четырёх, поэтому «все три» покрывали не то;
> 3. порядок проверок колбэка не был утверждён ничем — при подписи ПЕРВОЙ всякий, кто
>    дотягивается до публичной двери, получает кредитный алерт как инструмент;
> 4. число в алерте утверждалось только как «число» — нужен был стенд с отчитавшимся и с
>    некупленным рунгом.
>
> **Мутации, покрасневшие лишь со второго прицеливания, и почему:**
> - переименование ЗНАЧЕНИЯ константы исхода — тождество на данных теста: сторож сравнивает с
>   той же константой. Мутировать надо место, которое РАЗЛИЧАЕТ (карту `_OUTCOME`);
> - узкий файл тестов объявляет выжившим сторожа, который просто не запускался: свойство
>   лежало поперёк границы двух файлов;
> - снятая ветвь ≠ изменённый исход: убрать словарь отказов абонента не делает отказ отказом
>   НАМ, он проваливается в `unclassified`;
> - календарный день, вставленный в ОБЩИЙ шаблон, расширяет все три окна вместо одного и
>   убивает положительные контроли заодно с целью — мутация должна целиться в одно окно.
>
> ⚠️ **Три ловушки якорей, каждая оплачена:** отступ четыре пробела там, где ожидались восемь;
> одинарная кавычка внутри якоря, которую bash не переживает (обошли, заменив хвост выражения
> на `or ", ".join(`); и мутация, оставляющая ДВА `WHERE` подряд — синтаксическая ошибка
> краснит всё и выглядит как сильная находка.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`;
> - **укусов теперь 26**. Все с трапом, без `| head`. `bite-code.py` — единственный на Python:
>   девятнадцать мутаций с многострочными якорями, таблица читается там, где цепочка
>   одинарных кавычек не читается;
> - 🔴 отметка круга обновлялась на каждой правке `spec.md` — это норма, а не поломка: хеш
>   покрывает `specs/`. Правишь спеку — обновляй отметку тем же текстом, а не молча;
> - сигнатура `gates.for_paid_ladder` трёхаргументная, гейтов теперь **три** (лимит номера из
>   списка ушёл на границу записи рунга);
> - `check.py` — 9 находок, все про гигиену памяти. Девятая появилась В ХОДЕ сессии от
>   СЕСТРИНСКОЙ линии: `gateway-sim-carries-the-sender-accounts-number.md` (строка индекса 123
>   знака, путь `app/routing/login_codes.py` не существует). Не трогал: чужая память, чужая
>   сессия могла ещё писать;
> - ⚠️ прод крутит код от 03.09.2026, где раздела `Verification` нет вовсе; на `master` его
>   тоже нет.
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан, ты
> в нём. Ветка стоит на `worktree-verify-by-inbound-contact`, на `master` этого нет.
> **Круг снят и отмечен — второго не будет.** Дальше только свип и жатва.

> ## 🔴 22.09.2026, день — ЗДЕСЬ И СЕЙЧАС: круг критики ПРОЙДЕН, две его находки построены
>
> **Задачи 96/113** (было 94/106: круг добавил семь). Набор: **1305 зелёных** при тех же
> шести унаследованных падениях (`test_alert_send_sh` ×4, `test_cds_attribution` ×2 — не
> наши). `openspec validate --changes --strict` зелёный. `check.py` — те же 8 находок, все
> про гигиену памяти, ни одной про заявку.
>
> Три коммита: `f04f49a` круг · `b7b5cb7` 4.61 · и 4.63 следом.
>
> ### Круг закрыт — и отметка стоит. Второго не будет
>
> `.critique` у заявки теперь ЕСТЬ. Премисса, стоявшая в `proposal.md` («потолок в один
> круг исчерпан 11.09»), была ложной и исправлена прямо в нём: тот круг шёл по редакции,
> которой больше нет — с тех пор заявка взяла 66 сценариев, восемь требований, 1561 строку
> спеки поверх 7238 строк кода. Круг прошёл 22.09 парой `system-architect` + `gap-finder`,
> потолок назван до запуска (2 воркера ≈ $10), вход отдан механикой как установленные факты.
>
> ⚠️ **Отметка обновлялась дважды ПОСЛЕ круга** — оба раза потому, что в `spec.md`
> добавлялась аннотация `[backed]` к уже прокритикованной норме. Ни одна НОРМА после круга
> не менялась, и это записано в самой отметке. Будешь строить 4.60–4.66 — аннотации снова
> состарят отметку; обновляй её с тем же текстом, а не молча.
>
> **Сырые вердикты обоих воркеров лежат целиком** рядом со спекой:
> `critique-2026-09-22-system-architect.md` и `critique-2026-09-22-gap-finder.md`. Там
> подробности, которых нет в задачах.
>
> ### Семь находок, ни одна не отвергнута — и это не повод им верить
>
> Каждая проверена по коду мной, а не принята на слово. Построены две:
>
> - ✅ **4.61 — денежные гейты стояли перед БЕСПЛАТНОЙ лестницей.** Единственная, до
>   которой оба воркера дошли независимо, и единственная, которая делала капабилити
>   неработоспособной в день выката: `may_spend` отгружается нулём, штатное правило шлёт
>   всех неназванных на `["sms_out"]` в одиночку, и модемная отправка получала `422 «не
>   имеет права тратить на платный маршрут»`. `bite-free-walk-asks-no-money.sh`, 5 мутаций;
> - ✅ **4.63 — потолок лестницы был длительностью, а не дедлайном.** `tg_carrier` выдавал
>   весь остаток обоим вызовам вендора; `flash_carrier` под той же нормой делал правильно.
>   Норма переписана так, чтобы неверная реализация ей не удовлетворяла.
>   `bite-bound-is-a-deadline.sh`, 4 мутации.
>
> ### 🔴 ПЕРВЫЙ ШАГ — 4.62, и у неё есть НАЗВАННАЯ ловушка
>
> Гонка на per-number лимитах: `ladder.walk` гоняет все гейты и только потом пишет строку
> попытки. Две верификации на один номер — что спека прямо разрешает — проходят обе и бьют
> вендора внутри зазора в 15 секунд. Бронь маршрута не закрывает: `select_route` ключуется
> на `id`, а это два разных `id`. Цена не второй звонок, а **блокировка номера у вендора на
> десять часов**.
>
> 🔴 **Очевидное лекарство неверно, и спека это уже разобрала.** Записать строку `attempting`
> до гейта — значит сделать её платной попыткой возрастом ноль секунд против зазора в
> пятнадцать: она откажет той самой выборке, которая её и записала. Форма обязана быть той,
> которую заявка уже применяет к подтверждению кода — **одна условная операция, которая и
> решает, и записывает**. Норма в спеке уже написана в этой форме, сценарий есть.
>
> ### Что ещё открыто из круга
>
> - **4.60 — одиннадцать укусов названы основанием норм и не заводились НИ В ОДНОМ коммите**
>   ни на одном рефе (проверено поимённо, с положительным контролем `bite-limits.sh`). Спека
>   уже честна: каждая такая фраза теперь говорит, что мутации *разобраны*, а не прогнаны.
>   Осталась работа: написать их либо снять разбор, оставив названный `tests/…`. Три из
>   восьми требований, написанных после 11.09, стоят на одном из этих имён;
> - **4.64 — `gateway_msisdn` уходит наружу ДАННЫМИ без проверки формы.** Мелкая: у `Spec`
>   есть типизированный механизм (`region`, `callbackbase`), и `callbackbase` заведён в этой
>   же заявке ровно с доводом «иначе отказ приходит через часы после сохранения»;
> - 🔴 **4.65 и 4.66 — решение ВЛАДЕЛЬЦА, сессией не строятся.** 4.65: каким каналом
>   объявлять «за балансом вендора не следит никто» (строка в консоли, проверка на старте,
>   или `notify`). 4.66: honorить ли прежний токен окном не короче срока жизни сообщения —
>   это сознательное ослабление проверки подписи. У 4.66 есть отделимая дешёвая половина,
>   которую спека сама называет неисполненной: перекос часов и битая подпись считаются одним
>   ключом, поэтому ротация выглядит в точности как атака.
>
> 🔴 **Четыре ловушки, каждая куплена этой сессией.**
>
> 1. 🔴 **Цепочка `&&` обрывается на пустом `grep`, и следующая команда просто не исполняется.**
>    Правка импорта не отработала, а вывод я прочитал как успех — потому что «✓» не
>    напечаталось, а я этого не заметил. Канон про пустой вывод поиска надо читать шире: он
>    не только не находка, он ещё и **не шаг**;
> 2. **zsh не бьёт раскрытие переменной на слова.** Цикл «по одному имени» отработал ОДИН
>    раз по всей пачке из одиннадцати и напечатал один вердикт на всех. Читай построчно
>    (`while IFS= read -r`), а не `for x in $VAR`;
> 3. 🔴 **Мутация может выродиться в ТОЖДЕСТВО на данных самого теста.** Пятая мутация
>    4.61 выжила не потому, что предикат слаб: на лестнице из одного рунга `[route]`
>    буквально равно `rungs`. Переписывать предикат было бы ошибкой — дыра была настоящая,
>    и закрыл её недостающий тест на смешанную лестницу;
> 4. **Находка критика и ЛЕКАРСТВО критика — два разных утверждения.** У `gap-finder` по
>    гонке находка верна, а лекарство спека уже отвергла явным доводом. Проверять надо оба.
>
> ⚠️ **Мелочь, стоившая трёх промахов:** якорь для точечной замены, перекрывающий перенос
> строки, почти всегда не совпадёт — переносы в спеке расставлены не так, как их написал бы
> ты. Бери короткий якорь в одну строку и проверяй `count == 1`.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`;
> - укусов теперь **тринадцать**, добавились `bite-free-walk-asks-no-money.sh` (5) и
>   `bite-bound-is-a-deadline.sh` (4). Все с трапом, **без `| head`**;
> - 🔴 сторож-перепись `tests/test_settings_store.py::test_spec_has_all_soft_keys` держит
>   точное множество ключей. Этой сессией новых настроек НЕ заведено — но **4.64 их
>   заведёт**, если решишь менять тип `gateway_msisdn`;
> - сигнатура `gates.for_paid_ladder` теперь **трёхаргументная** и умолчания для `rungs` не
>   имеет — это намеренно: параметр, который каждый вызывающий обязан решить сам, права на
>   умолчание не имеет. Новый вызывающий упадёт на сигнатуре, а не тихо;
> - ⚠️ прод крутит код от 03.09.2026, где раздела `Verification` нет вовсе; на `master` его
>   тоже нет.
>
> ### Что ждёт владельца и не двигается сессией
>
> Живая проба или прод: **1.2, 1.6** (колбэк), весь раздел **5**. Его же: **3.2a**, **1.4**
> (нужен ПЛАТНЫЙ звонок), **1.8** (возврат — наблюдение), **1.12** (чужая заявка), и теперь
> **4.65**, **4.66**.
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан, ты
> в нём. Ветка стоит на `worktree-verify-by-inbound-contact`, на `master` этого нет.
> Круг снят и отмечен — **второго не будет**: дальше механика, свип «код против спеки» и
> жатва, а она невозможна, пока открыты 4.60, 4.62, 4.64, 4.65, 4.66.

> ## 🔴 22.09.2026, поздняя ночь — ЗДЕСЬ И СЕЙЧАС: решения владельца взяты и исполнены,
> следующий шаг — КРУГ КРИТИКИ
>
> **Задачи 94/106.** Набор: **1297 зелёных** при тех же шести унаследованных падениях
> (`test_alert_send_sh` ×4, `test_cds_attribution` ×2 — не наши).
> `openspec validate --changes --strict` зелёный.
>
> Шесть коммитов: `d0ed85c` снятия · `83c5f4f` bite-limits · `d0c8ce8` чёрный список на
> границе · `46d1aff` нормализация · `afa2268` номер данными и рекомендуемый опрос.
>
> ### 🔴 ПЕРВЫЙ ШАГ — круг критики, и премисса у него НЕ та, что была записана
>
> В `proposal.md` написано, что круг прошёл 11.09.2026 и потолок в один круг исчерпан.
> Это правда — но про редакцию, которой больше нет: заявка распарковалась 18.09
> (лестница), получила дверь 21.09, рунг звонка 22.09. **Файла `.critique` у заявки нет
> вовсе**, то есть механически круг не заблокирован, а гейт `openspec-critique-gate.sh`
> держит правило дословно: «слой закрыт, когда проход по ИТОГОВОЙ редакции не породил
> правок; "спека была свежей на момент запуска" выполнением не является».
>
> **Владелец решил 22.09.2026: прогнать круг по итоговой редакции.** Один, узкий, парой
> `system-architect` + `gap-finder`. Потолок назван ДО запуска: **2 воркера × $5 ≈ $10**.
> Мишень — нормы, написанные ПОСЛЕ 11.09, и исполняющий их код: лестница, дверь, рунг
> звонка, четыре сегодняшних постройки. ДО круга — механика (`check.py`,
> `grep -c '^#### Scenario:'`), её вывод идёт критику входом как установленные факты.
> Отметку ставить СРАЗУ после сведения: `hooks/openspec-critique-record.sh <id>`.
>
> Дальше: свип «код против спеки» (критик его НЕ заменяет — он текст против текста),
> затем жатва.
>
> ### Что решил владелец и что из этого построено
>
> Тринадцать решений, все взяты 22.09.2026. Снятия оформлены им, сессия записала.
>
> **Снято целиком** (тела в `proposal.md`, раздел «Struck by the owner» — измерение и есть
> то, что делает отказ пересматриваемым): **1.10** размер баланса Gateway · **1.11** что
> видит абонент на Gateway-рунге · **2.6** эскалация недоставленного в звонок — НЕ
> эскалируем · **2.8** замер достижимости в телеграме — ОТКАЗАН, это раскрытие ПД.
>
> **Закрыто половинами:** 1.8 (возврат), 4.13 (initRepeat), 4.1 (отвергнутое поведение).
>
> **Построено четыре вещи, каждая со своим укусом:**
>
> - **4.58 чёрный список на ГРАНИЦЕ платной лестницы.** Окно шириной в TTL — пять минут:
>   номер, заблокированный при уже открытой верификации, доходил до платного звонка.
>   Поставлено в `gates.for_paid_ladder`, а не в дверь;
> - **4.59 нормализация до чтения оператора** — основанием было «валидатор виден в коде»;
> - **3.4 `RouteOffer.number`** — адрес данными рядом с английским предложением;
> - **`bite-limits.sh`** — семь мутаций денежного механизма, которых не кусал никто.
>
> **Три строки в отложке:** `20260922-01` initRepeat (probe: none, и это ИЗМЕРЕНО) ·
> `20260922-02` возврат (ssh к боевой базе) · `20260922-03` `exists` (греп по захватам).
>
> 🔴 **Четыре ловушки, каждая куплена этой сессией. Ни одна не выводится глазами.**
>
> 1. **Ссылка нормы на укус — такое же утверждение о коде, как всякое другое.**
>    `bite-limits.sh` не существовал НИКОГДА, а норма ссылалась на него как на основание;
> 2. **«Виден в коде» основанием не является** — оно не сторожит удаление строки. Ровно
>    так стояла нормализация. И вырождается валидатор не в отсутствие, а в проверку
>    существования, возвращающую вход как есть: это вторая мутация её укуса;
> 3. 🔴 **Сторож «с двери» не отличает инвариант на границе от переписи дверей.** Нужен
>    отдельный сторож, собирающий настоящую связку гейтов и требующий, чтобы отказал ХОТЬ
>    КТО-ТО, не называя кто. И его мутация поправила меня самого: перенос проверки в дверь
>    краснит ДВА теста, а не один — дверной отказ оставляет верификацию ОТКРЫТОЙ, а гейт
>    её заканчивает. Перенос не эквивалентная перестановка;
> 4. **Аддитивность поля сторожится против МОДЕЛИ, а не через дверь.** Дверь всегда
>    передаёт поле, поэтому любой HTTP-сторож зелен независимо от умолчания, и обещание
>    back-compat сломалось бы при полностью зелёном наборе.
>
> ⚠️ **Мелочь, стоившая правки дважды:** скрипт, вырезающий задачи из `tasks.md` по
> «строкам до следующей `- [`», съел вместе с блоком 2.8 ЗАГОЛОВОК раздела 3. Проверяй
> `grep -n '^## '` до и после любой такой вырезки. И в zsh `--include=*.json` без кавычек
> съедается глобом — проба падает, не начав искать.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`;
> - укусы (одиннадцать скриптов): `bite-limits.sh` (7),
>   `bite-blocked-reaches-no-vendor.sh` (4), `bite-normalised-before-the-operator.sh` (3),
>   `bite-the-number-as-data.sh` (4), `bite-window-from-the-door.sh` (11),
>   `bite-call-is-not-a-bad-number.sh` (6), `bite-rule-repointed-after-placement.sh` (4),
>   `bite-ucaller-adapter.sh` (14), `bite-flash-call.sh` (18),
>   `bite-late-call-outcome.sh` (11), `bite-ucaller.sh` (8). Все с трапом, **без `| head`**;
> - 🔴 сторож-перепись `tests/test_settings_store.py::test_spec_has_all_soft_keys` держит
>   точное множество ключей. Этой сессией новых настроек НЕ заведено;
> - ⚠️ прод крутит код от 03.09.2026, где раздела `Verification` нет вовсе; на `master`
>   его тоже нет.
>
> ### Что ждёт владельца и не двигается сессией
>
> Живая проба или прод: **1.2, 1.6** (колбэк), весь раздел **5**. Его же: **3.2a**
> (передать контракт разработчику), **1.4** (что реально списывают — нужен ПЛАТНЫЙ
> звонок), **1.8** (возврат — наблюдение), **1.12** (это `backup-uplink`, не эта заявка).
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан,
> ты в нём. Ветка стоит на `worktree-verify-by-inbound-contact`, на `master` этого нет.

> ## 🔴 22.09.2026, ночь — ЗДЕСЬ И СЕЙЧАС: очередь сессии ПУСТА, дальше ходит владелец
>
> **4.12 и 4.21 закрыты, у 4.1 закрыто всё, что вообще достижимо.** Задачи **87/108**.
> Набор прогнан этой сессией: **1287 зелёных при тех же шести унаследованных падениях**
> (`test_alert_send_sh` ×4, `test_cds_attribution` ×2 — не наши).
> `openspec validate --changes --strict` зелёный, `check.py` — те же 8 находок.
>
> Три коммита, каждый со своим укусом и без выживших:
> `d0aede6` окно по номеру с двери (11 мутаций) · `766b922` недозвон и чёрный список
> (6) · `431bb2d` правило, перенацеленное после размещения (4).
>
> ### 🔴 ПЕРВЫЙ ШАГ — его нет. Всё оставшееся ждёт владельца
>
> Это главное, что несёт хендофф. **Из 22 незакрытых задач ни одна не строится
> сессией.** Перебрано поимённо, а не на глаз:
>
> - **живая проба или прод:** 1.2, 1.6 (колбэк), 5.1–5.7 — боевой хост везёт живой
>   трафик клиентов, и «проверочная» отправка пишет живому человеку;
> - **решение владельца:** 2.6, 2.8, 3.3, 3.4, 3.2a, 1.10, 1.11;
> - **снятие задачи владельцем:** первая половина **4.13** (`initRepeat` недоступен
>   аккаунту, разделено пробой) и первая половина **4.1** (см. ниже) — отказ оформляет
>   человек до архивации, не сессия;
> - **чужая заявка:** 1.12 — это `backup-uplink`, не эта;
> - **замер, который нельзя купить:** 1.4 (нужен ПЛАТНЫЙ звонок: во всех восьми сэмплах
>   `cost: 0.00` на бесплатных тестовых номерах вендора, и «баланс до списания» на нуле
>   неотличим от «после») и 1.8 (возврат наступает только у абонента, подтверждённого
>   достижимым и затем не достигнутого, — это не проба, а наблюдение).
>
> ### Что закрыто этой сессией
>
> - **4.12** — вендорское окно по номеру, увиденное **с двери**. Механизм стоял с 20.09;
>   не существовало сторожа, у которого вторая половина задачи («вендорский вызов не
>   поставлен») вообще имела бы предмет: до 22.09 звонок не мог поставить никто.
>   Четыре сторожа в `tests/test_the_call_rung_is_reachable.py`, считается сам
>   `ucaller.init_call`. Окно держит **всю лестницу**: второй запрос, выбирающий
>   телеграм, отказан до контакта с обоими вендорами;
> - **4.21**, вторая половина — недозвон не растит счётчик постоянных отказов.
>   Сторож на **отсутствие**, поэтому оба исхода прогоняются по живой базе, а мутации
>   **инвертированы**: они вписывают то, чего быть не должно;
> - **4.1** — построено единственное состояние, которое её первую половину достигает.
>
> 🔴 **Три ловушки, каждая куплена этой сессией.**
>
> 1. **`bite-limits.sh`, на который ссылалась норма про per-number лимиты, НЕ СУЩЕСТВУЕТ
>    и не существовал никогда** — ни в дереве, ни в одном коммите, достижимом из любого
>    рефа. Семь мутаций механизма никогда не сохранялись скриптом. Норма приведена в
>    соответствие: сказано, что прогонялось, и что написать тот скрипт — несделанная
>    работа, а не потерянная. Урок общий: **ссылка на укус — такое же утверждение о
>    коде, как любое другое, и проверяется так же;**
> 2. **Первая половина 4.1 на размещении недостижима, а во ВРЕМЕНИ — достижима, и ответ
>    там обратный.** Лестница читает правило, когда размещает; отправитель — когда
>    отправляет; между чтениями очередь, бэкофф и путь возобновления. Оператора уводят
>    на платные рунги ровно в этом окне. Отправитель везёт (решение владельца 21.09,
>    4.17b) — значит, поведение, которого просит текст 4.1, отвергнуто поимённо, и
>    задача неисполнима не из-за несделанной работы;
> 3. **Мутация, которая краснит ТОЛЬКО новый сторож, — вот что даёт ему право на
>    существование.** В `bite-rule-repointed-after-placement.sh` четвёртая мутация сужает
>    оговорку до «правило всё ещё где-то называет модем»: сторож 4.17b остаётся зелёным.
>    Без такой мутации новый сторож был бы пересказом соседнего.
>
> ### 🔴 Что названо и НЕ построено — три соседа, решение по ним владельца
>
> 1. **Чёрный список не проверяется на `POST /verifications/{id}/route`.** Проверка
>    стоит только на открытии. Номер, заблокированный внутри окна уже открытой
>    верификации (TTL, пять минут), доходит до платной лестницы — платный звонок на
>    номер, который шлюз решил не трогать. Радиус узкий, цена денежная;
> 2. **Нормализация у двери верификаций не обоснована.** Валидатор тот же, что у
>    отправки, и `tests/test_phone.py` держит функцию — но ненормализованный номер никто
>    не прогоняет через `POST /verifications` и не проверяет, что оператор искался по
>    нормализованному. Это та половина нормы, из-за которой номер уходит маршрутом по
>    умолчанию — для МегаФона тем самым, который не работает;
> 3. **`Placed.exists` разбирается адаптером и не читается НИКЕМ.** Вторая половина 4.13
>    (идемпотентность через `unique`) построена: ключ выводится из id строки попытки,
>    переживает рестарт, имеет форму UUID v4 — три сторожа. Но `exists: true` означает,
>    что вендор вернул существующую авторизацию вместо новой, и записать её свежей
>    попыткой значит дважды посчитать против обоих потолков. **Не построено намеренно:**
>    `unique` не посылался ни в одном сэмпле, значит `exists` никогда не наблюдалось, а
>    внешне-контрактный гейт запрещает поведение на ненаблюдённом поле. Нужен сэмпл —
>    то есть платная проба, то есть владелец.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`;
> - укусы: `bite-window-from-the-door.sh` (11), `bite-call-is-not-a-bad-number.sh` (6),
>   `bite-rule-repointed-after-placement.sh` (4), `bite-ucaller-adapter.sh` (14),
>   `bite-flash-call.sh` (18), `bite-late-call-outcome.sh` (11), `bite-ucaller.sh` (8).
>   Все берут `mktemp -d` и восстанавливают трапом — **без `| head`**;
> - 🔴 сторож-перепись `tests/test_settings_store.py::test_spec_has_all_soft_keys` держит
>   точное множество ключей. Добавил `Spec(` — допиши туда же. Этой сессией новых
>   настроек НЕ заведено;
> - ⚠️ **прод крутит код от 03.09.2026, где раздела `Verification` нет вовсе**, и на
>   `master` его тоже нет. Ветка на 88 коммитов впереди;
> - **круг критики** снимается ОДИН раз и это решение владельца; ответа пока нет.
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан,
> ты в нём. Ветка стоит на `worktree-verify-by-inbound-contact`, на `master` этого нет.

> ## 🔴 22.09.2026, вечер — ЗДЕСЬ И СЕЙЧАС: рунг `flash_call` построен целиком и достижим
>
> **4.17 закрыта, и вместе с ней 4.17e, 4.8, 4.9, 4.23.** Задачи **85/108**. Набор прогнан
> этой сессией: **1275 зелёных при тех же шести унаследованных падениях**
> (`test_alert_send_sh` ×4, `test_cds_attribution` ×2 — не наши).
> `openspec validate --changes --strict` зелёный, `check.py` — те же 8 находок, ни одна
> не про эту работу.
>
> Три коммита, каждый со своим укусом и без выживших:
> `d01bf21` адаптер · `6a2dea8` носитель и регистрация · `9a1c516` подметание 4.17e.
>
> ### Что теперь есть живьём
>
> - `app/verification/ucaller.py` — проволочный слой под кредиталом: `initCall`, `getInfo`,
>   `getBalance`, **оба конверта**, коды ошибок вендора, разведённые по тому, **о ком**
>   отказ, и ключ идемпотентности, **выводимый** из id строки попытки;
> - `app/verification/flash_carrier.py` — носитель плюс `resolve_outstanding` (4.17e);
> - `ladder.UNRESOLVED` + `_TAKEN_AND_PENDING` — своя ветка в `walk`;
> - регистрация: проба в `probes.build_probes`, запись в `placement.carriers_for` и
>   `PLACED_HERE`, инструкция человеку в `routes._INSTRUCTIONS`, `ucaller_bearer` в
>   `_registry` двери.
>
> 🔴 **Четыре ловушки, каждая куплена этой сессией. Ни одна не выводится из кода глазами.**
>
> 1. **`_TAKEN_AND_PENDING` проверяется РАНЬШЕ `_ADVANCING`.** Поэтому членство
>    `UNRESOLVED` в `_ADVANCING` — недостижимое условие, а не сторожимое место: мутация
>    его не кусается, и это находка укуса, а не его пробел. Решает ветка, а не таблица;
> 2. **`unresolved` — ОБЫЧНАЯ концовка этого рунга, а не экзотика.** Вендор думает до
>    минуты, лестница ждёт десять секунд, и это не сходится по построению. Всё, что
>    доезжает позже, читает подметание — и только пока рунг моложе
>    `verification_ttl_seconds`;
> 3. **Дверь чеканила `0000`** — четыре цифры вне вендорского диапазона 0001–9999. Чинено
>    у производителя (`_new_code` перерисовывает), а не у рунга: сторож у рунга делает
>    рунг недоступным из-за нашего же бага;
> 4. 🔴 **Укус нельзя пускать через `| head`.** SIGPIPE убивает скрипт до `restore`, и
>    мутация остаётся в рабочем дереве. Случилось со мной; поэтому у всех трёх укусов
>    теперь `trap 'restore; rm -rf "$SCRATCH"' EXIT`, а у старого `bite-ucaller.sh` ещё и
>    чинён скрэтчпад: он носил путь давно умершей сессии.
>
> ### 🔴 ПЕРВЫЙ ШАГ — 4.12, и он впервые проверяем целиком
>
> «Второй запрос по тому же номеру внутри вендорского окна отказан НАМИ с причиной-паузой,
> **и вендорский вызов не поставлен**». Вторая половина до сегодня была непроверяема: не
> существовало вызова, который мог бы быть поставлен. Теперь он есть —
> `tests/test_the_call_rung_is_reachable.py` показывает форму: живой HTTP через реестр,
> правило и placement, а `ucaller.init_call` подменён и **считается**.
>
> Механизм стоит: `app/verification/limits.py` + `gates.for_paid_ladder`, гейты бегут
> внутри `walk` ДО первого рунга. Чего нет — сторожа, который смотрит на это с двери.
>
> За 4.12 идут **4.21** (заблокированный номер; недозвон не растит счётчик постоянных
> отказов) и половина **4.1**. Вторая половина 4.1 недостижима по построению.
>
> ### Что ждёт ВЛАДЕЛЬЦА и не двигается сессией
>
> - 🔴 **4.13, первая половина — снять.** `initRepeat` недоступен аккаунту: разделено
>   пробой 22.09, `405` в ту же секунду, когда вендор сам сказал `repeatable: true`.
>   Спека приведена в соответствие и ничем не блокирована; остался только кабинет или
>   поддержка вендора. **Задачу снимает владелец, не сессия.** Вторая половина
>   (идемпотентность через `unique`) построена и покусана;
> - **1.2** — платный звонок на `+79851600019`: звонит ли аппарат и совпадают ли
>   последние четыре цифры. Тестовый номер не звонит никому;
> - **1.4** (что реально списывают), **3.4**, **2.6**, **2.8**, весь раздел **5** — его же;
> - **круг критики** снимается ОДИН раз и это решение владельца; ответа пока нет.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`;
> - укусы: `bash openspec/changes/route-sends-by-operator/bite-ucaller-adapter.sh` (14),
>   `bite-flash-call.sh` (18), `bite-late-call-outcome.sh` (11), `bite-ucaller.sh` (8).
>   Все берут `mktemp -d` и восстанавливают трапом — **без `| head`**;
> - 🔴 **сторож-перепись, о который спотыкается ЛЮБАЯ новая настройка:**
>   `tests/test_settings_store.py::test_spec_has_all_soft_keys` держит точное множество
>   ключей. Добавил `Spec(` — допиши его туда же. Этой сессией новых настроек НЕ заведено
>   (граница ожидания `-1` взята лестничная, отказ от погони — возраст рунга);
> - ⚠️ **прод крутит код от 03.09.2026, где раздела `Verification` нет вовсе**, и на
>   `master` его тоже нет. Ветка на 85 коммитов впереди. Вставлять ключ в боевую консоль
>   некуда и рано.
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан,
> ты в нём. Ветка стоит на `worktree-verify-by-inbound-contact`, на `master` этого нет.

> ## 🔴 22.09.2026 — ЗДЕСЬ И СЕЙЧАС: сэмплы взяты, гейт открыт, следующий шаг — адаптер 4.17
>
> **1.3 закрыта, бесплатно и обоими исходами.** Задачи **80/107**. Внешне-контрактный гейт
> по uCaller удовлетворён с двух сторон — референс прочитан по слоям и захвачен, живые
> сэмплы сняты. `openspec validate --strict` зелёный.
>
> ⚠️ **Набор этой сессией не прогонялся после коммита 1.3** — правки были только в
> `openspec/`, кода не трогали. Последний прогон: **1197 зелёных, 6 унаследованных
> падений**. Перепроверь своим.
>
> ### 🔴 ПЕРВЫЙ ШАГ — 4.17, адаптер uCaller. Всё, что ему нужно, лежит в заявке
>
> `captures/ucaller-reference-2026-09-22.md` (референс) и `captures/ucaller-samples-1.3.md`
> (разбор живых ответов) плюс восемь файлов `captures/uc-1.3-*.json`. Кредитал уже есть:
> `app/verification/ucaller.py` собирает бирер из двух настроек (4.17d).
>
> 🔴 **Три ловушки, каждая куплена сэмплом. Ни одна не выводится из референса.**
>
> 1. **`status: false` — НЕ конверт ошибки.** Недозвон приезжает как
>    `{"status":false,"ucaller_id":…,"phone":"7900***0002","code":"1234"}` — без `error`,
>    без числового кода, зато с выданным id и нашим кодом строкой **под тем же ключом
>    `code`**, которым конверт ошибки несёт свой номер. Наблюдалось дважды, форма
>    устойчива. Различитель — **наличие `error`**, и он уже нормой в спеке. Парсер обязан
>    читать обе формы: документированную (`{"status":false,"error":…,"code":405}` — тоже
>    снята живьём) и эту;
> 2. **`status: false` не значит «ничего не создано».** `ucaller_id` выдан, живой, по нему
>    отвечает `getInfo`. Выбросишь ответ — потеряешь авторизацию, которая на реальном
>    номере стоит денег;
> 3. **состав `getInfo` для одного `uid` во времени НЕ постоянен.** Тот же объект спустя
>    минуты: `repeatable` `true`→`false`, а `repeat_times` **исчезло из ответа**. Читатель,
>    взявший `repeat_times` по факту `repeatable:true`, падает на штатном истечении окна.
>    Оба чтения лежат рядом файлами.
>
> ### 🔴 Решение владельца, которое ждёт: снять первую половину 4.13
>
> **`initRepeat` этому аккаунту недоступен, и это разделено пробой, а не предположено.**
> Свежая авторизация, пауза 65 с, затем `getInfo` и `initRepeat` **одной командой подряд**:
> вендор сам сказал `repeatable: true` и `repeat_times: 2` — и в ту же секунду отказал
> `405`. Не окно, не HTTP-метод (POST формой из референса даёт то же), не исчерпание: под
> истёкшее окно у вендора код `11`, под лимит — `12`, ни одного не пришло ни разу.
>
> Спека уже приведена в соответствие и **ничем не блокирована**: рабочий путь — новая
> платная верификация со сменой идентификатора, звать `initRepeat` запрещено, выдавать
> повтор за бесплатный запрещено. Вторая половина 4.13 (идемпотентность через `unique`)
> этим не затронута и строится.
>
> Задачу снимает **владелец**, не сессия. Единственный оставшийся ход по существу —
> кабинет uCaller или поддержка вендора, и это тоже его.
>
> ### Что замерено и стоит денег
>
> - счёт **1000,00 ₽**, тариф `uni` («Единый»); `getBalance` отдаёт `rub_balance` и, судя
>   по неизменившемуся счёту, бесплатно — в отличие от Telegram Gateway;
> - **ни одного списания не видел никто.** `cost: 0.00` — это тестовая авторизация. Прайс
>   0,80 ₽ (1.4) не подтверждён, и на нулевой стоимости `getInfo.balance` (баланс ДО
>   списания) и `rub_balance` (остаток) неразличимы;
> - **`call_status: -1` не наблюдался ни разу** — оба исхода приехали уже решёнными.
>   Граница ожидания `-1` по-прежнему стоит только на референсе;
> - `phone_info` пуст всегда — как источник оператора не годится, да и не нужен: voxlink;
> - `unique` не передавался ни разу, идемпотентность живьём не проверялась.
>
> ### Что осталось владельцу и бою
>
> **1.2 — платная и его:** звонит ли живой аппарат и совпадают ли последние четыре цифры.
> Тестовый номер не звонит никому. За ней 1.4 (что реально списывают) и весь раздел 5.
> 3.4, 2.6, 2.8 — прямо его. Половина 4.1 недостижима по построению. 1.12 долга кодом не
> имеет: шов `tg_reachability` стоит, фикс принадлежит `carry-telegram-on-any-uplink`.
>
> ### Ключ живёт у владельца, и на бой он не поедет ещё долго
>
> ⚠️ **Прод (`sms-gate` → `home.deralsem.ru:30022`, `/opt/sms-gate`) крутит код от
> 03.09.2026, где раздела `Verification` нет вовсе** — ни `ucaller_key`, ни
> `tg_gateway_token`. Это не отставание прода: на `master` того же нет, вся верификация
> живёт на фиче-ветках. Ветка на **82 коммита** впереди `master`.
>
> Значит вставлять ключ в боевую консоль **некуда и рано**, а сэмплы брались из терминала
> владельца короткими `curl`. Тот же приём годится для всего остального бесплатного.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`; скрипт вне репозитория — с
>   `PYTHONPATH=.`;
> - укус группы 4.17d — `bash openspec/changes/route-sends-by-operator/bite-ucaller.sh`,
>   восемь мутаций, выживших нет;
> - 🔴 **сторож-перепись, о который спотыкается ЛЮБАЯ новая настройка:**
>   `tests/test_settings_store.py::test_spec_has_all_soft_keys` держит точное множество
>   ключей. Добавил `Spec(` — допиши его туда же, иначе красноту легко принять за
>   унаследованное падение.
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан,
> ты в нём. Ветка стоит на `worktree-verify-by-inbound-contact`, на `master` этого нет.

> ## Закрыто 22.09.2026, утро — место под ключ построено (4.17d)
>
> **4.17d приземлена** (коммит в этой ветке). Задачи **79/107**, набор **1197 зелёных при
> тех же шести унаследованных падениях** — прогнан этой сессией, не переписан из хендоффа.
> `openspec validate --strict` зелёный, `check.py` — 8 прежних находок, ни одна не про эту
> работу.
>
> ### 🔴 ПЕРВЫЙ ШАГ — не код. Владелец вставляет две строки в настройки админки
>
> Референс uCaller прочитан по слоям и захвачен дословно —
> `captures/ucaller-reference-2026-09-22.md`. Ответ: **две записи, а не одна.**
>
> - `ucaller_key` — секретный ключ сервиса, из кабинета, раздел **Мои сервисы**;
> - `ucaller_service_id` — идентификатор сервиса оттуда же.
>
> Страница `/admin/settings`, раздел Verification. 🔴 **Ключ не просить в чат.** Пока обе
> строки пусты, `flash_call` не предлагается — это верное поведение, а не поломка.
>
> ### Что откроется СРАЗУ после вставки — и это бесплатно
>
> 🟢 **1.3 больше не ждёт 1.2 и не стоит денег.** Референс публикует тестовые номера:
> `79000000001` всегда успех, `79000000002` всегда «не дозвонились», и «все тестовые
> авторизации не будут тарифицироваться». Значит обе формы `initCall`/`getInfo`, включая
> `call_status: 1` и `call_status: 0`, снимаются с живого API за ноль — и за ними идёт
> **4.17** (адаптер), а за ним **4.8, 4.9, 4.12, 4.13, 4.23** и вторая половина **4.21**.
>
> ⚠️ Тестовый сэмпл не показывает *заполненный*: `phone_info` может быть пустым, у
> бесплатной авторизации `cost` предположительно 0, и парсер, видевший только тестовые
> ответы, ни разу не видел списания. Снять оба и подписать, который какой.
>
> **1.2 остаётся платной и остаётся владельца:** тестовый номер не звонит никому, а 1.2
> спрашивает ровно про живой звонок на `+79851600019` и совпадение последних четырёх цифр.
> Не ставить без его «давай» в тот момент.
>
> ### Две находки референса, каждая записана в свою задачу
>
> - **1.4:** `getInfo.balance` — это баланс **до списания** этой операции, то есть выше
>   текущего ровно на `cost`; пол, держимый против него, срабатывает на одну верификацию
>   позже. А `getBalance` отдаёт остаток (`rub_balance`) и, судя по отсутствию поля `cost`
>   в его документированном ответе, бесплатно — это вывод из отсутствия, не утверждение,
>   и решается одним звонком по живому аккаунту;
> - `checkPhone` отдаёт оператора за 0,04 ₽ — **не нужен**, оператор уже резолвится через
>   voxlink. Записан, чтобы это было решением, а не открытием.
>
> ### Почему записи ДВЕ, а не одна — это режим отказа, а не вкусовщина
>
> Вендор берёт одну и ту же пару тремя равноправными способами (query, JSON, заголовок),
> а кабинет отдаёт два значения по отдельности. Бирер `<key>.<service_id>` — производная
> форма. Склеенное значение положило бы точку в руки человека, а страница настроек говорит
> «задано» про любую непустую строку: бирер с потерянной или удвоенной точкой от рабочего
> там **неотличим** и объявляется вендорским `401` на первом ПЛАТНОМ звонке. Чтение от
> 08.09.2026 («один bearer, несущий и ключ, и service id») было верно про заголовок и
> неверно про то, что хранить; спека исправлена, старое чтение названо вытесненным.
>
> ### Что НЕ трогать, и это замерено, а не прочитано
>
> - **1.12 долга кодом не имеет.** Шов `tg_reachability` в `_tg_gateway_probe` уже стоит,
>   а сам фикс принадлежит `carry-telegram-on-any-uplink` (0/24). Проверено чтением пробы,
>   не хендоффа;
> - 4.8/4.9/4.12/4.13/4.23 и половина 4.21 — это ТЕСТЫ поведения адаптера, которого нет;
>   гнать их до 4.17 нечем;
> - половина 4.1 недостижима по построению; 3.4 и 2.6/2.8 — прямо владельца; раздел 5 —
>   бой; круг критики снимается ОДИН раз и решение владельца, ответа пока нет;
> - ⚠️ **внешне-контрактный гейт по uCaller теперь УДОВЛЕТВОРЁН референсом** — формально
>   его достаточно для парсера. Задача 1.3 требует строже («сэмпл в одном звонке»), и это
>   решение заявки, а сэмпл теперь бесплатен: не переигрывай его молча.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`; скрипт вне репозитория — с
>   `PYTHONPATH=.`;
> - укус этой группы — `bite-ucaller.sh`, **в заявке**, а не в скрэтчпаде: восемь мутаций,
>   выживших нет. Прогоняется `bash openspec/changes/route-sends-by-operator/bite-ucaller.sh`;
> - 🔴 **сторож-перепись, о который спотыкается ЛЮБАЯ новая настройка:**
>   `tests/test_settings_store.py::test_spec_has_all_soft_keys` держит точное множество
>   ключей. Добавил `Spec(` — допиши его туда же, иначе набор краснеет одной строкой,
>   которую легко принять за унаследованное падение.
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан,
> ты в нём. Ветка стоит на `worktree-verify-by-inbound-contact`, на `master` этого нет.

> ## Закрыто 22.09.2026, утро — 1.1 снят владельцем, ключ ждал места
>
> **Ничего не построено этой передачей.** Предыдущая сессия уперлась в потолок контекста и
> расщепилась по канону. Задачи **77/106**, набор **1191 зелёный** при тех же шести
> унаследованных падениях (прогнан 21.09, цифра не моя — перепроверь своим прогоном).
>
> ### 🔴 ПЕРВЫЙ ШАГ — место под ключ uCaller, и оно начинается с ВЕНДОРСКОГО РЕФЕРЕНСА
>
> Владелец 22.09.2026 пополнил счёт uCaller картой, аккаунт есть, **1.1 закрыта**. Он
> держит API-ключ в руках и ждёт, куда его сохранить. Сохранить некуда: записи в
> `settings` под uCaller не существует (`Spec(` даёт `tg_gateway_token` и ни одного
> соседа).
>
> ⚠️ **Порядок обязателен и он не тот, что просится.** Спека говорит «один bearer,
> несущий и ключ, и service id» — это ЧТЕНИЕ референса от 08.09.2026, а не захваченный
> сэмпл. Один это фактически параметр или два, и как именно вендор их принимает, —
> вопрос к референсу, и внешне-контрактный гейт `_gates.md` запрещает объявлять запись
> раньше ответа: консоль будет держать форму, которой вендор не берёт, и обнаружится это
> первым живым звонком.
>
> 1. прочитать референс uCaller ПО СЛОЯМ (урок этой заявки: реклама MAX жила в `<meta>`,
>    и два прохода её потеряли) — как передаётся авторизация в `initCall`/`getInfo`;
> 2. объявить запись(и) в `settings`, секретные, по образцу `tg_gateway_token` — 2.3.
>    Сторож `tests/test_vendor_credentials.py` перечисляет секреты по ФОРМЕ ключа
>    (`_token`, `_key`, `_secret`, `_password`), так что правильно названная запись
>    накроется им сама;
> 3. сказать владельцу одну строку: открыть настройки админки и вставить значение туда.
>    🔴 **Ключ не просить в чат** — транскрипт сессии это не то место, где живут секреты,
>    и `.env` тоже не оно (`seed_from_env` со второго старта уже проигран);
> 4. дальше 1.2/1.3 — но **1.2 кладёт ЖИВОЙ звонок на пробный номер владельца и стоит
>    денег**: не ставить без его «давай» в тот момент.
>
> После этого открывается весь остаток раздела 4: **4.17** (адаптер uCaller — по сэмплам
> из 1.3, не по референсу), **4.8, 4.9, 4.12, 4.13, 4.23** и вторая половина **4.21**.
>
> ### Что НЕ трогать
>
> - половина 4.1 недостижима по построению — разбор в задаче, состояние не собирается;
> - круг критики: 77 из 106, остаток почти весь владельца либо боя. Снимается ОДИН раз,
>   и решение владельца, а не счёт. Он в курсе, ответа пока нет.
>
> ### Состояние на входе
>
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`; скрипт вне репозитория — с
>   `PYTHONPATH=.`;
> - `openspec validate route-sends-by-operator --strict` зелёный; задачи **77/106**;
> - `check.py` даёт 8 находок, все прежние и ни одна не про эту работу;
> - 🔴 **урок прошлой сессии, стоивший двух выживших мутаций:** двойник, отставший от
>   продукта, — это ЛОЖНАЯ зелень. Добавил свойство продукту — переведи его двойников тем
>   же коммитом и поставь хотя бы один сторож на НАСТОЯЩИЙ объект.
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан,
> ты в нём. Ветка стоит на `worktree-verify-by-inbound-contact`, на `master` этого нет.

> ## Закрыто 21.09.2026, ночь — модемный рунг стал настоящим (4.17c/4.47)
>
> **4.17c и 4.47 ПРИЗЕМЛЕНЫ** (коммиты `6d76e77`, `a727b72`). Задачи **77/106**, набор
> **1191 зелёный** при тех же шести унаследованных падениях.
>
> ### 🔴 ПЕРВЫЙ ШАГ — у владельца, и он один: **1.1**
>
> Владелец 21.09 сказал, что пополнит картой и готов сохранить токен. Блокирующая часть
> 1.1 — **аккаунт uCaller и деньги на нём**; токену пока некуда лечь, и это не упущение:
> настройки под него в коде нет, она приезжает с адаптером (4.17), секретной строкой в
> `settings`. В `.env` класть нельзя — `seed_from_env` копирует переменную только в ключ
> без строки, то есть со второго старта `.env` уже проигран. Формат строки не выдумывать:
> референс говорит «один bearer, несущий и ключ, и service id», парсер пишется по
> захваченному сэмплу (1.3).
>
> За 1.1 стоят **4.17, 4.8, 4.9, 4.12, 4.13, 4.23 и вторая половина 4.21**. Это весь
> остаток раздела 4, кроме половины 4.1, которая недостижима по построению (разбор в
> задаче; проба `sms_out` теперь ещё и отказывает оператору, от которого уводит правило,
> так что состояние по-прежнему не собирается).
>
> ⚠️ **1.2 кладёт ЖИВОЙ звонок на пробный номер владельца и стоит денег.** Не ставить без
> его «давай» в тот момент.
>
> ### Круг критики — решение владельца, а не счёт
>
> 77 из 106, и остаток почти весь принадлежит владельцу (1.x, 2.x, 3.x) либо бою
> (раздел 5). То есть счёт дальше сам по себе почти не двинется, а слой снимается ОДИН
> раз. Стоит ли тратить его сейчас — вопрос владельцу, не механический.
>
> ### Что закрыто этой сессией
>
> - **4.17c** — владелец ответил «можно». Оба столкновения решены, а не приняты:
>   `sms_in` не списан (пробы разведены на `can_transmit`/`can_receive` — две стороны,
>   а не конъюнкция `link_in_service`), и правило маршрутизации стало частью предусловия
>   рунга, читаемого В ПРОБЕ, чтобы модем не предлагали оператору, от которого правило
>   уводит;
> - **4.47** — отказ по шаблону на приёме, с ключом на ОСТАВШИХСЯ рунгах. Требование в
>   спеке сужено сознательно: «если оператор маршрутизирован в sms_out» отказывало бы
>   выполнимым запросам.
>
> ### 🔴 Урок дня — двойник, отставший от продукта, это ЛОЖНАЯ зелень
>
> Дважды за сессию мутация выживала не потому, что сторож слаб, а потому, что его вообще
> некому было исполнить: все пробы ходят по фальшивому модему, и `can_transmit`,
> развязанный на порт приёмника, не заметил никто. То же было бы с самим рунгом: у
> двойников не было новых свойств, и проба тихо падала в `AttributeError`, который
> реестр читает как «предусловие не прочиталось» — рунг просто не предлагался, и тесты
> были зелёные.
>
> **Правило:** добавил свойство продукту — перечисли его двойников и переведи их в том
> же коммите; и хотя бы один сторож поставь на НАСТОЯЩИЙ объект.
>
> ### Укусы этой группы
>
> `bite-417c.py` (9 мутаций) и `bite-447.py` (7) — в скрэтчпаде сессии, умрут вместе с
> ней. Выживших нет. Трое выжили в первых прогонах, все три — на недостижимых через
> дверь ветвях, и на каждую поставлен прямой сторож.
>
> ### Состояние на входе
>
> - **набор: 1191 зелёный, 6 падений — ровно унаследованные**; прогнан этой сессией;
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`; скрипт вне репозитория — с
>   `PYTHONPATH=.`;
> - `openspec validate route-sends-by-operator --strict` зелёный; задачи **77/106**;
> - `check.py` даёт 8 находок, все прежние и ни одна не про эту работу.
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан,
> ты в нём. Ветка стоит на `worktree-verify-by-inbound-contact`, на `master` этого нет.

> ## Закрыто 21.09.2026, вечер — модем научился возить код (4.17b/4.27/4.21½)
>
> **4.17b, 4.27 и первая половина 4.21 ПРИЗЕМЛЕНЫ** (коммиты `180533f`, `1057b36`).
> Задачи **75/106**, набор **1181 зелёный**
> при тех же шести унаследованных падениях.
>
> ### 🔴 ПЕРВЫЙ ШАГ — вопрос ВЛАДЕЛЬЦУ, задача 4.17c, и он не пишется кодом
>
> Кода, который можно двинуть своими руками, в разделе 4 больше нет: 4.17 и
> 4.8/4.9/4.12/4.13/4.21/4.23 заперты 1.1 (аккаунт uCaller), 4.47 заперт 4.17c, раздел 5
> требует боевого хоста, круг критики положен ОДИН раз и 75 из 106 всё ещё рано.
>
> **4.17c: можно ли консьюмеру ВЫБРАТЬ `sms_out` — если предложить его значит списать
> `sms_in`?** Регистрация пробы — четыре строки, они были написаны и отозваны в тот же
> час, потому что замер показал столкновение, которого никто не называл:
>
> - `_sms_in_probe` и проба `sms_out` держатся на одном и том же
>   `modem.link_in_service`, а `sms_in` отбрасывается, как только доказался кто-то
>   раньше по порядку. Порядок шипится `call_in,sms_out,flash_call,tg_gateway,sms_in` —
>   значит доказавшийся `sms_out` это `sms_in`, которого не предложат **никогда**, а
>   `sms_in` весь предмет соседней заявки `verify-by-inbound-contact`;
> - офер **не фильтруется правилом маршрутизации**: рунг предлагался бы и тому
>   единственному оператору, от которого правило как раз уводит;
> - приложению без шаблона предложили бы рунг, который не сможет составить его код (4.47).
>
> ⚠️ **Проверь это сам, как и всякое «заперто»** — вчерашний урок повторился буквально, и
> сегодня уже на моём собственном предшественнике.
>
> ### Замер «а что ещё живое» — и он нашёл дефект, а не работу
>
> Собственное «незапертого кода больше нет» проверено сборкой. Результат:
>
> - **4.21, первая половина — сделана**, и по дороге вскрылся пустой сторож. Тест звался
>   `test_a_blocked_number_is_refused_without_opening_anything` и читал ровно 422 и слово
>   `blacklist`. Мутация — перенести проверку чёрного списка ПОСЛЕ `create_verification`,
>   то есть отказывать номеру, которому уже открыли строку, сгенерировали живой код и
>   потратили все пробы — оставила **весь набор** зелёным. Теперь читаются обе половины
>   плюс положительный контроль; та же мутация красит новый сторож. Вторая половина 4.21
>   про ЗВОНОК и принадлежит 1.1, задача не отмечена;
> - **4.47 заперт не тем, что называл утренний хендофф.** Сценарий говорит «оператор
>   МАРШРУТИЗИРОВАН правилом» — это дверь знает без офера. Настоящий запор — решение
>   владельца от 21.09 «рунг, не названный правилом, возится в одиночку»: отказ на приёме
>   отказал бы выполнимому запросу. Отвечаемо после 4.17c;
> - **4.1, оставшаяся половина, недостижима ПО ПОСТРОЕНИЮ** — разбор в задаче;
> - **3.4** — прямо «Owner's call»; 4.8/4.9/4.12/4.13/4.17/4.23 — 1.1; раздел 5 — бой.
>
> ### Что закрыто этой сессией
>
> - **4.17b** — рунга `sms_out` не существовало, и это выяснилось при попытке сделать
>   4.27. Четыре отдельных отсутствия: `carriers_for` собирал один носитель;
>   `build_probes` — три пробы без `sms_out`; у `enqueue` четыре места вызова и ни одного
>   от верификации; значит ни одна строка схемы никогда не везла код. Носитель был
>   подшит к 4.17 вместе с адаптером uCaller — и эта связка неверна для его половины:
>   модем наше железо, ни аккаунта, ни баланса, ни вендора;
> - **4.27** — сторож на ДВЕРИ (`dispatch_delivery`), а не переписью восьми мест вызова
>   `spawn_delivery_dispatch`.
>
> ### 🔴 Главный урок дня — «ничем не блокировано» было сказано, а не замерено. Опять
>
> Вчерашний хендофф (мой предшественник) написал про 4.27 «стоит `unbacked`, носитель её
> есть, и ничем она не блокирована» и сам же приписал: проверь. Носителя не было. Мера,
> которой это ловится, одна и та же второй день подряд: **«заблокировано» и «носитель
> есть» — утверждения о ТРЕБОВАНИЯХ, и отвечает на них сборка, а не чтение.**
>
> ### 🔴 Второй урок — зелёные всю неделю сторожа стояли над механизмом без ВХОДА
>
> Шаблон, его валидация на сохранении, счётчик отказов, правило удержания — всё
> построено и охраняемо ПРОТИВ рунга, который не мог возить. Ни один из этих сторожей не
> неверен; каждый спрашивал механизм, чей вход никогда не приезжал. Это вчерашний урок
> про «сторож читает ВОЗВРАЩЁННОЕ» в его второй форме: **сторож слеп и к тому, что до
> слоя вообще не доходит.**
>
> ### Что решено мной и записано в спеку — владелец может отменить
>
> - **модем размещается гейтом, как всякий рунг, на котором гейт действует.** Комментарий
>   в `placement` утверждал обратное — что модемный отправитель сам подбирает свою работу
>   — и описывал механизм, которого никто не построил. Лестница уже была другим чтением:
>   `_MODEM_ROUTES` и правило удержания от 20.09 — ветвь про модемный рунг ВНУТРИ
>   лестницы, при старом чтении недостижимая;
> - **отправитель не перерешает маршрут, выбранный лестницей, и узнаёт об этом из БАЗЫ.**
>   Не из элемента очереди: путь восстановления после рестарта собирает элементы из строк
>   `messages`, и факт, живущий в очереди, потерял бы ровно тот путь, который пересылает;
> - **нет шаблона — `INCAPABLE`, а не `DECLINED`.** Отказ рунга это утверждение об
>   абоненте, и рунг, отказывающий всем, снимут из правила не за то.
>
> ### Укус этой группы
>
> `bite-427.py` — в скрэтчпаде сессии, умрёт вместе с ней. **16 мутаций, выживших нет.**
> Одна выжила в первом прогоне — `PLACED_HERE` без `SMS_OUT`, ветвь на сегодня
> недостижимая (рунг нельзя выбрать); на неё поставлен прямой сторож, объявляющий свою
> слабость вслух.
>
> ### Verify-гейт этой группы
>
> Контур — `:memory:` с настоящими миграциями, настоящим стором, настоящей сборкой
> `placement.carriers_for` и настоящим `_refuse_what_the_rule_routes_elsewhere`; подменён
> ровно модем (один метод `enqueue`) и сетевая доставка обоих вебхуков. 🔴 **Боевого
> прогона нет и быть не должно:** шлюз несёт живой трафик клиентов.
>
> ### Состояние на входе
>
> - **набор: 1181 зелёный, 6 падений — ровно унаследованные** (`test_alert_send_sh` ×4,
>   `test_cds_attribution` ×2). Прогнан этой сессией, цифра своя;
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`. ⚠️ Скрипт вне репозитория
>   запускай с `PYTHONPATH=.`;
> - `openspec validate route-sends-by-operator --strict` зелёный; задачи **75/106**,
>   счёт машинный (`openspec list`);
> - `check.py` даёт 8 находок, все прежние и ни одна не про эту работу;
> - круг критики по-прежнему НЕ снят и по-прежнему рано: 75 из 106.
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан,
> ты в нём. Ветка стоит на `worktree-verify-by-inbound-contact`, на `master` этого нет.

> ## Закрыто 21.09.2026 — вендору теперь говорят, куда отчитываться (4.57/4.57a)
>
> **4.57 и 4.57a ПРИЗЕМЛЕНЫ** (коммит `5da3980`). Задачи **73/104**, набор **1165 зелёных**
> при тех же шести унаследованных падениях.
>
> ### 🔴 ПЕРВЫЙ ШАГ — 4.27, и он живой вопреки тому, что говорил прошлый хендофф
>
> «Раздел 4 исчерпан, кроме 4.17, 4.47 и 4.57» было **неверно**. 4.27 — верификация,
> которую вёз модем, берёт исход своего сообщения — стоит `unbacked`, носитель её есть
> (модемный отправитель, 4.6a), и ничем она не блокирована. Требование в спеке называется
> «A verification carried by the modem takes that message's outcome» и несёт два сценария:
>
> 1. сообщение с кодом `failed`/`expired` → верификация падает с той же причиной, и
>    приложение узнаёт об этом **под id верификации**;
> 2. смена статуса у сообщения, принадлежащего верификации, **не** шлёт message-статус
>    пушем — иначе приложение, спросившее верификацию, получает сырой id сообщения.
>
> Словарь отказов модема — `app/modem/errors.py:19-38`, на него спека и ссылается.
>
> ⚠️ **Проверь это утверждение сам, как и всякое «блокировано»:** я мерил его чтением
> `[unbacked · …]` и сценариев, а не сборкой. Тот же урок, что и вчера, повторился
> буквально: «исчерпан» было сказано, а не замерено.
>
> Рядом стоят 4.1 (вторая половина — `sms_out`-маршрутизированная верификация не
> подхватывается отправителем; ждёт 4.17) и 4.8/4.9/4.12/4.13/4.21/4.23 — все они про
> uCaller и заперты 1.1.
>
> ### Что закрыто этой сессией
>
> - **4.57** — вендорский референс прочитан ПО СЛОЯМ, и ответ оказался обязывающим:
>   Gateway берёт `callback_url` **на каждый запрос**, своего места под адрес у кабинета
>   нет. Разбор с цитатами и положительными контролями — в `proposal.md`, глава «And one
>   that was still open…». Построено: настройка `tg_gateway_callback_base` (новый тип
>   `callbackbase` — https и вендорские 256 байт проверяются на сохранении), сборка
>   `tg_callback.url_for` над `tg_callback.PATH` (тем же именем роутер регистрирует дверь,
>   путь написан ОДИН раз), подача в `placement.carriers_for`, плюс
>   `tg_gateway_sender_username`;
> - **4.57a** — у `callback_url` было умолчание `""`, и его взял единственный боевой
>   вызывающий. Умолчание снято, семь мест вызова переведены.
>
> ### 🔴 Главный урок дня — отрицательный вывод о странице обязан называть СЛОЙ
>
> Вчерашний урок про `<meta>` у MAX применён, и он окупился дважды. Референс вендора
> читался грепом по СЫРОМУ html (слой `<meta>` — шесть тегов, ни один не про коллбэк), а
> кабинет — ещё и по своему JS-бандлу: форма настроек API перечисляет, что отправляет,
> `{account_id, ip_list}`, и это перечисление **исчерпывающе по построению**, а не по
> чтению. Положительный контроль на том же файле и том же грепе: `ip_list` пять раз.
>
> **Что осталось непрочитанным — названо:** кабинет за логином. Аккаунта отсюда нет, и
> вывод сформулирован как «ни референс, ни два публичных слоя кабинета адреса не держат».
>
> ### 🔴 Второй урок — сторож, который читает ВОЗВРАЩЁННОЕ, слеп к ПЕРЕДАННОМУ
>
> Дефект 4.57 прожил всю жизнь на зелёном наборе, и причина одна: каждое утверждение про
> носитель читало то, что он ВЕРНУЛ. Ни одно не читало, что он ПЕРЕДАЛ вендору. Механизм,
> весь вход которого приезжает снаружи, для такого набора невидим.
>
> **Правило:** у слоя, отдающего наружу, сторож ставится на САМУ ПЕРЕДАЧУ. И проверять
> путь надо по ЖИВОЙ таблице маршрутов (`application.routes`), а не по исходнику: сборщик
> со своей копией пути зелен против грепа и неверен против приложения.
>
> ### ⚠️ Ловушка, которую принесло то же чтение, и она НЕ про коллбэк
>
> Единственное, что настройки API в кабинете держат, — **`ip_list`**, список адресов, с
> которых можно ходить с токеном. Сегодня пуст. Заполнивший обязан положить туда
> **исходящий** адрес этого хоста — а он уже известен тем, что не тот, каким кажется
> (память `gateway-egress-is-not-the-address-it-looks-like`). Список с «нашим» адресом
> отказал бы каждой верификации, и отказ читался бы как проблема с ключом.
>
> ### 1.11 сдвинута, не закрыта
>
> `sender_username` — это имя **канала**, верифицированного и принадлежащего тому же
> аккаунту, что и токен (цитата в задаче). То есть единственный рычаг на то, что видит
> абонент, стоит не настройки, а канала: **ход владельца**. Настройка есть и доезжает до
> вендора. Что вендор ответит каналу, условию не отвечающему, — не замерено, и мерить
> нечем: всякая проба платная и уходит живому человеку. Вопрос про язык текста не тронут.
>
> ### Что решено мной и записано в спеку — владелец может отменить
>
> - **пустой `tg_gateway_callback_base` — законное состояние, а не отказ рунга.** Рунг
>   возит, человек получает код; теряются отчёт о доставке, окончание «истекло» и запись
>   возврата. Сказано вслух `logger.warning` один раз на сборку носителя, не на отправку.
>   Альтернатива — не предлагать рунг вовсе, как при пустом токене, — отвергнута:
>   выключать работающий платный маршрут из-за дыры в отчётности несоразмерно;
> - **настройка вендор-специфична, а не общая** (`tg_gateway_callback_base`, не
>   `public_base_url`). У uCaller носителя ещё нет (4.17), его требования к адресу
>   неизвестны, и общее имя было бы догадкой про вендора, которого нет;
> - **база плюс путь от кода, а не полный URL настройкой.** Путь наш, и опечатка в нём
>   давала бы вендора, отчитывающегося в 404, — молча.
>
> ### Укус этой группы
>
> `bite-report.py` — в скрэтчпаде сессии, умрёт вместе с ней. **11 мутаций, переживших
> нет**, все перечислены поимённо в сообщении коммита `5da3980`.
>
> ### Verify-гейт этой группы
>
> Контур — `:memory:` с настоящими миграциями, настоящий
> стор, настоящая сборка `placement.carriers_for`; подменены ровно два метода адаптера
> Gateway, и они читают обратно `callback_url` и `sender_username`. Путь двери сверен с
> ЖИВОЙ таблицей маршрутов FastAPI. 🔴 **Боевого прогона нет и быть не должно:** шлюз
> несёт живой трафик клиентов, а отчёт вендора нельзя вызвать иначе как платным
> сообщением живому человеку.
>
> ### Состояние на входе
>
> - **набор: 1165 зелёных, 6 падений — ровно унаследованные** (`test_alert_send_sh` ×4,
>   `test_cds_attribution` ×2). Прогнан этой сессией, цифра своя;
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`. ⚠️ Скрипт вне репозитория
>   запускай с `PYTHONPATH=.`;
> - `openspec validate route-sends-by-operator --strict` зелёный; задачи **73/104**,
>   счёт машинный (`openspec list --json`);
> - `check.py` даёт 7 находок, все прежние и ни одна не про эту работу;
> - в корне репозитория по-прежнему лежит пустой неотслеживаемый каталог `captures-1.7` —
>   не наш и не нужен;
> - круг критики по-прежнему НЕ снят и по-прежнему рано: 73 из 104.
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md`, `_parallel.md` — ворктри срезан,
> ты в нём. Ветка стоит на `worktree-verify-by-inbound-contact`, на `master` этого нет.

> ## Закрыто 21.09.2026 — дверь, которая ходит по лестнице (4.56/4.38/4.50)
>
> **Дверь, которая ходит по лестнице, ПРИЗЕМЛЕНА** (коммит `fbee656`): 4.56, 4.38 и
> 4.50 закрыты, плюс три реализации 4.56a/b/c, заведённые своими номерами. Задачи
> **71/103**, набор **1158 зелёных** при тех же шести унаследованных падениях.
>
> ### 🔴 ПЕРВЫЙ ШАГ — 4.57, и он начинается с ВЕНДОРСКОГО РЕФЕРЕНСА, не с кода
>
> Единственная незаблокированная работа в заявке. `tg_carrier.carrier` принимает
> `callback_url`, **никто в `app/` его не подаёт**, и настройки под свой публичный адрес нет
> вовсе (перепись `Spec(` даёт `voxlink_url` и `alert_relay_base` — и всё). Дверь коллбэка,
> проверка подписи (4.43) и отзыв сообщения (4.42) построены и охраняемы — и если вендор
> берёт адрес на запрос, ни одно из них в бою не выстрелит, то есть 4.39 недостижима.
>
> ⚠️ **Порядок обязателен, и он не тот, что просится.** Замерена только НАША сторона.
> Есть ли у Telegram Gateway адрес коллбэка на стороне кабинета (`gateway.telegram.org`) —
> **не установлено**, ни один сэмпл в `captures/` об этом не говорит, и внешне-контрактный
> гейт `_gates.md` запрещает выводить «у вендора такого нет» из молчания нашего кода. Значит:
>
> 1. прочитать вендорский референс либо страницу кабинета — где у Gateway живёт адрес
>    коллбэка. 🔴 **И читать по СЛОЯМ:** урок этой заявки от 21.09.2026 — реклама MAX жила в
>    `<meta>`, и два прохода её потеряли. Отрицательный вывод о странице обязан называть слой;
> 2. только потом решить: настройка под публичный базовый URL, или записанная находка, что
>    адрес держит кабинет и подавать нечего;
> 3. `sender_username` едет тем же грузом — это единственный рычаг на то, что абонент ВИДИТ
>    (задача 1.11), и он **не пробовался ни разу**.
>
> ### Остальное в разделе 4 — НЕ код этой сессии
>
> - **4.17** — адаптер uCaller, блокирован 1.1: аккаунт и баланс это владелец. Проверено
>   заново и по-прежнему верно;
> - **4.47** — отказ «нет шаблона» на приёме для `sms_out`-маршрутизированной
>   верификации. ⚠️ **Недостижим, и это надо знать до первой строки теста:** у `sms_out`
>   нет ПРОБЫ (`probes.build_probes` даёт три — `call_in`, `sms_in`, `tg_gateway`), значит
>   реестр его никогда не предлагает, значит верификации, маршрутизированной в `sms_out`,
>   через эти двери не существует. Половина-валидация (4.48) сделана. Прежде чем писать
>   сторож, ответь, чем `sms_out` доказывает себя — иначе сторож будет зелёным и пустым;

> **Ближайшая живая работа — это раздел 5 либо круг критики,** и оба имеют условия. Раздел
> 5 заперт носителем (боевой прогон на хосте с живым трафиком). Круг положен и не проводился,
> потому что слой снимается ОДИН раз по счёту — сейчас 71 из 103, и это всё ещё рано.
>
> ### Что решено мной и записано в спеку — владелец может отменить
>
> - **`refuse` в записи правила НЕ блокирует рунг, который консьюмер выбрал руками.**
>   Следствие решения владельца «чтить выбор консьюмера»: `refuse` не называет
>   продолжения, а продолжение — всё, чем правило участвует. Недостижимо сегодня, ни одна
>   поставляемая запись не отказывает;
> - **инструкция рунга `tg_gateway`** написана мной («Open Telegram on the number being
>   verified…»). Спека требовала сказать человеку, что делать, и рунг шипился с ПУСТОЙ
>   строкой; текст — мой, не владельцев.
>
> ### 🔴 Главный урок дня — «блокировано» было замером по местам вызова
>
> Скобка «4.38 и 4.17, both blocked» стояла в задаче неделю и была неверна. Она родилась
> из чтения того, КТО зовёт `ladder.walk`, а вопрос был другой: что ТРЕБУЕТ дверь. Как
> только все четыре аргумента `walk` были собраны из живого `app/` и обход прогнан, ответ
> оказался «ничем не блокировано» — и это была первая за неделю строка заявки, которую
> можно было двинуть своими руками.
>
> **Правило, которое стоит унести:** «заблокировано» — это утверждение о ТРЕБОВАНИЯХ, а
> перепись вызывающих отвечает на другой вопрос. Спрашивать надо «что этой работе нужно и
> чего из этого нет», а не «кто это сегодня зовёт»: у ненаписанной двери вызывающих нет по
> определению, и из этого не следует ничего.
>
> ### 🔴 Второй урок — три дефекта нашёл ЗАМЕР, и ни одного не было в плане
>
> Хендофф описывал дверь четырьмя аргументами и был прав про них. Всё остальное принесла
> сборка, и первый из трёх заблокировал бы КАЖДЫЙ выбор Gateway, выглядя при этом как
> исправно работающий гейт:
>
> - **строка `selected`, которую пишет дверь, — это деньги.** Оба счётчика трат считают
>   всякую строку рунга на платном маршруте, каким бы ни был исход (нарочно: проверка,
>   которая не ответила, могла быть оплачена без нашего `request_id`). Значит выбор
>   `tg_gateway` тратил единицу потолка и единицу лимита абонента ДО этой сессии. С
>   обходом это платная попытка возрастом 0 с против зазора 15 с — и `too_soon` на всё;
> - **захват консьюмера победил бы рунг, который повёз** — `walk` помечал носителя через
>   `select_route`, а тот пишет только где `route IS NULL`;
> - **отказ гейта оставлял верификацию pending с захваченным маршрутом и ничем
>   размещённым** — то же 4.56, одной дверью глубже.
>
> **Правило:** вопрос, который их вскрыл, — «что СТАНЕТ с этим числом, когда дверь заработает».
> Не «верен ли механизм», а «что он посчитает, когда рядом появится второй писатель».
>
> ### 🔴 Третий урок — несущая половина 4.38 лежала не там, где задача
>
> «Один потолок на всю лестницу» держит НЕ `ladder.walk`. `wait_for` в нём нет и быть не
> должно: отмена носителя между подтверждённой проверкой и записью `request_id` оставила бы
> плату, которую некому приписать. Потолок передаётся вниз остатком, и каждый носитель
> обязан положить его на свой вендорский вызов — а у обоих методов вендора есть
> **умолчание** (5 с и 10 с). Носитель, забывший потолок, не упал бы: он молча взял бы 15 с
> при потолке 1 с. Замер: ни один тест не читал обратно `timeout`, записанный его же
> подставным вендором.
>
> **Правило:** у параметра с умолчанием «передан ли он» — отдельное утверждение, и мерить
> его надо величиной, которая от умолчания ОТЛИЧАЕТСЯ. Потолок шире умолчания не доказывает
> ничего.
>
> ### ⚠️ Дважды замер спрашивал не о том, и оба раза виноват был замер
>
> В verify-контуре: «второй рунг всё равно пройден» при потолке, съеденном первым рунгом
> целиком. Но делить потолок по рунгу — ровно то, что 4.38 запрещает; правильное утверждение
> в том, что лестница ВСТАЛА, записала `unanswered` (возможно, оплачено — не отказ) и
> оставила верификацию в полёте. И второй раз: тот же замер при вендоре, который ПОВЁЗ, —
> продолжение бывает только за отказом нести.
>
> **Правило:** красный замер на зелёном наборе — сперва подозревай ЗАМЕР, и спрашивай не
> «почему код не делает», а «требует ли норма того, чего я потребовал».
>
> ### Что стоило крови и повторится
>
> - **Заглушка, игнорирующая `timeout`, меряет другой путь исполнения.** Первая редакция
>   verify-контура спала мимо потолка и показала 1.41 с при потолке 1.0 — и это выглядело
>   как дефект потолка. Проба обязана повторять боевой вызов ФОРМОЙ, а не только данными;
> - **сторож, зелёный на первом прогоне, обязан быть покусан ОСОБО.** Передача потолка
>   вендору держалась — и не охранялась ничем; сторож написан после зелёного прогона и
>   проверен двумя мутациями;
> - **перевёрнутый сторож лучше удалённого.** Сторож контракта требовал предупреждения
>   «ничего не размещает»; предупреждение стало ложным. Удалить значило потерять связь
>   документа с кодом — он читает её теперь с другой стороны, по AST: рунг размещён ровно
>   тогда, когда что-то в `app/` вне самой лестницы зовёт `ladder.walk`;
> - **пустой вывод грепа проверен положительным контролем на ТОМ ЖЕ паттерне.** «Никто не
>   утверждает про `timeout`» — вывод о коде только после того, как тот же паттерн показал,
>   что `request_id` и `ttl` читаются обратно, а `token` тоже нет.
>
> ### Укус этой группы
>
> `bite-door.py` — в скрэтчпаде сессии, умрёт вместе с ней. **20 мутаций, переживших нет**;
> все перечислены поимённо в сообщении коммита `fbee656`. Написан на Python, а не на шелле,
> нарочно: скрипт, упавший на кавычках, оставляет файл мутированным, и `restore` до него не
> доходит — здесь восстановление в `finally`.
>
> ⚠️ **Одна мутация пережила первую редакцию, и это была настоящая дыра:** причину в
> ОТВЕТЕ не утверждал никто — утверждалась только строка в БД.
>
> ### Verify-гейт этой группы
>
> Файловая БД с настоящими миграциями, живой стор, настоящий роутер, настоящий `walk` с
> настоящими гейтами; подменены ровно два метода адаптера Gateway и названы. **41
> утверждение спровоцировано, ни одного падающего**, состояние перечитано из ФАЙЛА после
> переоткрытия связи. 🔴 **Боевого прогона нет и быть не должно:** шлюз несёт живой
> трафик клиентов, а подтверждающий `checkSendAbility` — платный вызов, за которым живому
> человеку уходит сообщение.
>
> ### ⚠️ Три хода владельца остаются открытыми и этой работой не закрыты
>
> Счёт uCaller (1.1), отдача контракта разработчику `sp_app` (3.2a) и поле под номер в
> `RouteOffer` (3.4). Подробности — ниже, в главе «Что осталось открытым»; сюда не
> переписаны нарочно, два списка расходятся молча. Строка реестра
> `sms-gate-ec2f9e87/20260921-01` сторожит их и ждёт квитанции ВЛАДЕЛЬЦА.
>
> ### 2.9 закрыта отказом 21.09.2026 — что она принесла
>
> Разбор целиком, с цитатами и датами редакций, — в `proposal.md`, глава
> «MAX advertises the Gateway shape and sells no product behind it, 21.09.2026».
> Коротко:
>
> - **владелец прочитал страницу верно, и рекламы там нет.** Формулировки
>   «уведомления по номеру телефона», «кодов подтверждения», «альтернатива SMS»,
>   «2FA в мессенджере» живут в `<meta name="description">` и
>   `<meta name="keywords">` `business.max.ru`. Видимая страница продаёт четыре
>   вещи: чат-боты, мини-приложения, каналы, Цифровой ID — и `selectionservices`
>   называет те же четыре исчерпывающим списком;
> - **стена первая, техническая:** ни один метод API не адресует номер. В
>   `dev.max.ru/docs-api` есть `chatId` и `user_id` и ноль вхождений `phone`;
>   всякий телефон в том справочнике едет **внутрь**, кнопкой `request_contact`.
>   Запись 12.09.2026 поправки не требовала — ей не хватало ссылки;
> - 🔴 **стена вторая, и она крепче:** *Требования*, «Редакция от 16.12.25», п. 1.5
>   запрещает Приложению использовать *«API либо иную техническую интеграцию … для
>   … отправки **Авторизационных сообщений**»* — а *Правила* («Редакция от
>   11.06.26») определяют их ровно как наш трафик: одноразовые коды для
>   аутентификации или верификации на сторонних ресурсах. Исключение одно —
>   *«Договором с Компанией»*, и оговорка закрывает обход по имени:
>   ***«вне зависимости от наличия технической возможности»***;
> - **вопрос про ИП закрыт вендором, а не пересказом.** Пересказанное «с августа
>   2025 только российские ЮЛ» страницам не соответствует: подключение и сноска ¹
>   *Правил* допускают юрлиц, ИП и самозанятых (Цифровой ID — только ЮЛ и ИП);
>   не проходят верификацию физлица и нерезиденты. Записано как опровергнутое.
>
> ### 🔴 Главный урок дня — страница говорит не только видимым текстом
>
> **Реклама, ради которой заводилась задача, жила в `<head>`, и оба первых
> прохода её потеряли.** `WebFetch` вернул «не упоминается», а мой собственный
> съёмщик текста срезал теги вместе с `<meta>` — и это был бы ровно тот отказ, что
> звучит убедительно и при этом неверен: «владелец что-то перепутал». Нашлась она
> грепом по СЫРОМУ html.
>
> **Правило, которое стоит унести:** прежде чем объявлять, что страница чего-то не
> говорит, спроси, по какому её слою ты искал. У сайта их три — видимый текст,
> `<head>` и полезная нагрузка скриптов, — и маркетинг живёт во втором чаще, чем
> кажется. Отрицательный вывод о странице обязан называть слой.
>
> ⚠️ **Парный положительный контроль спас второй вывод.** «`phone` не встречается
> в справочнике API» — это пустой вывод поиска, и сам по себе он не находка:
> проверено `chatId` (34) и `user_id` (8) по тому же файлу, и только после этого
> ноль стал фактом о странице, а не о грепе.
>
> ⚠️ **Оба процитированных документа меняются молча по собственным условиям** —
> *Требования* говорят это в 6.1: редакция вступает в силу публикацией, без
> уведомления. Приговор пришпилен датами редакций; перечитать дёшево, и это то,
> что надо сделать раньше любого действия на его основании.
>
> ### Две находки, которые принадлежат СОСЕДУ, а не этой заявке
>
> Записаны в `proposal.md` и намеренно не тронуты руками с этой ветки:
>
> - у MAX **есть** примитив верификации, и он ровно той формы, по которой названа
>   соседняя заявка `verify-by-inbound-contact`: кнопка `request_contact` возвращает
>   `attachments[].type: "contact"` с телом `{vcf_info, max_info, hash}`, где
>   `hash == HMAC-SHA256(access_token, vcf_info)`, а `vcf_info` — VCARD с
>   `TEL;TYPE=cell:79990000000`, то есть номер **без** `+`, как и у uCaller.
>   Инициировать его мы не можем: человек должен сам открыть бота;
> - пользовательское соглашение `legal.max.ru/ps` запрещает *«использовать без
>   специального на то разрешения Компании автоматизированные скрипты (программы,
>   боты, краулеры) … для взаимодействия с Сервисом и его функциональностью»*.
>   Заявка `reach-people-in-messengers` записывала, что **ни одна** процитированная
>   норма не РАЗРЕШАЕТ автоматический юзер-аккаунт; теперь есть норма, которая его
>   **запрещает** без разрешения. Это к тому же юристу, что и строка реестра
>   `sms-gate-ec2f9e87/20260913-01`.
>
> ### 🔴 Даты в этом хендоффе уехали вперёд — исправлено 21.09.2026
>
> Три сессии подряд работали **в один день, 21.09.2026**, а подписались 21-м,
> 22-м и 23-м. Git не врёт: от `b2d7ea4` и до `e2bdbc3` включительно всё датировано
> `2026-09-21`. Главы ниже переписывать не стал — это история, и переписывать её
> задним числом дороже, чем знать про сдвиг. **Но заголовки «закрыто 22.09» и
> «закрыто 23.09» читать как 21.09,** а новые записи ставить по `date`, а не по
> предыдущей строке хендоффа: именно так сдвиг и накопился — каждая сессия брала
> дату у соседа сверху и прибавляла день.
>
> ### Главный урок дня — документ рос из кода, а не наоборот
>
> 🔴 **Первая редакция контракта уже врала, и поймал её не читатель, а
> сторож.** Таблица полей `GET /verifications/{id}` была написана глазами по
> ответу — и потеряла `created_at` и `confirmed_at`. Сторож, сверяющий таблицу с
> `VerificationStatusResponse.model_fields`, покраснел на первом же прогоне. Это и
> есть разница между документом, вычитанным человеком, и документом, привязанным
> к коду: вычитка проверяет, что написанное верно, и ничего не говорит про то,
> чего не написали.
>
> **Правило, которое стоит унести:** у документа, отдаваемого наружу, сторож
> ставится в ОБЕ стороны. «Всё, что документ называет, существует» ловит
> переименование; «всё, что существует, документ называет» ловит пропуск — и
> вторая сторона нашла дефект в тот же день, когда была написана.
>
> ### Вторая находка — вопрос «а что консьюмер РЕАЛЬНО получит» вскрыл дыру
>
> 🔴 **4.56: рунг `tg_gateway` можно выбрать, и его никто не отправляет.**
> Найдено не ревью кода, а построчным написанием контракта: на каждом маршруте
> из таблицы задавался вопрос «что увидит человек». `_tg_gateway_probe` держится
> на непустом токене, дверь `/route` принимает выбор, пишет рунг `selected` — и
> дальше обрабатывает только `call_in` и `sms_in`. У `ladder.walk`, а через него
> у `tg_carrier`, **боевого вызывающего нет ни одного** — только тесты. Человеку
> сказали «ждите сообщение в Telegram», сообщения нет, через пять минут истечение
> с пустой причиной. Ровно то, что норма этой capability запрещает поимённо:
> «A route SHALL NOT be offered and then quietly fail».
>
> ⚠️ **Латентно, не боево:** двери верификации не на `master`, токен шипуется
> пустым. Но достижимо правкой НАСТРОЙКИ, а не выкаткой, — и это делает её
> дефектом, а не непостроенной фичей.
>
> ### Третья находка — контракту не хватает поля, и это не перевод
>
> 🔴 **3.4: номер, который абонент должен набрать или написать, доезжает до
> приложения только внутри английской фразы.** `RouteOffer` — это
> `{route, instruction}`, а `instruction` собирается в `routes._instruction`
> подстановкой `gateway_msisdn` в английский шаблон. Шлюз его не переводит:
> `docs/i18n.md` про админку и только про неё, gettext в `app/verification/` нет
> нигде. У приложения с русским экраном два выхода, и оба плохи: показать
> английский или переписать своими словами — и тогда цифры брать неоткуда, кроме
> регулярки по нашей прозе. **Лечение — поле, а не перевод.** Решает владелец:
> вещество контракта он settled 18.09.2026 четырьмя пунктами, а это пятый.
>
> ### Что решено мной в этой группе — владелец может отменить
>
> - **Контракт написан по-английски**, как `docs/delivery-webhook.md` — второй
>   документ в `docs/`, называющий себя integration contract, и ближайший аналог.
>   Русский `verification-rungs.md` адресован тому, кто содержит шлюз; этот —
>   разработчику снаружи. Русская половина добавляется механически, если владелец
>   захочет;
> - **Цифр в контракте нет вообще, и правило поставлено на ФОРМУ номера**, а не
>   на те две строки, что были в старом черновике: следующая заглушка будет
>   другими цифрами, а сторож со вчерашним списком пропустит завтрашнюю. Сторож
>   краснеет на любом пробеге из пяти и более цифр;
> - **3.2a оставлена НЕзакрытой.** Документ написан, отдача — акт владельца
>   (его условие 18.09.2026). Ставить `- [x]` и оговаривать остаток прозой
>   запрещено движком: недоделанное считалось бы сделанным.
>
> ### Verify-гейт этой группы
>
> Контур — набор на файловой БД с настоящими миграциями. Каждое утверждение
> контракта о словаре **прогоняется**, а не читается с комментария: пять исходов
> `/check` спровоцированы по-настоящему (в том числе `no_attempts_left`, который
> отдаётся не тем вызовом, что тратит последнюю попытку, а СЛЕДУЮЩИМ), три метода
> подтверждения получены тремя разными путями, тело пуша снято с живого
> `push_verification` подменой транспорта. **Боевого прогона нет и быть не должно:**
> шлюз несёт живой трафик клиентов.
>
> ### Укус этой группы
>
> `bite.py` — в скрэтчпаде сессии, умрёт вместе с ней. **25 мутаций, переживших
> нет**; половина сыграна по КОДУ, а не по документу — иначе сторож охранял бы
> только собственную прозу. Перечислены поимённо в сообщении коммита.
>
> ⚠️ **Два пережили в первой редакции, и оба были диагнозом.** Первый — дефект
> самого скрипта: двухфайловая мутация «добавить маршрут» игралась двумя шагами,
> и первый шаг законно не кусался. Второй — настоящая слабость предиката:
> «выдуманный маршрут» узнавался по суффиксу (`_in`, `_out`, `_call`…), и
> `sms_relay` прошёл насквозь. Лечение — то самое правило `_gates.md`: писать
> предикат ОТ ПРОТИВНОГО. Теперь читается ПЕРВАЯ КОЛОНКА таблицы и требуется
> равенство с `ALL_ROUTES` — всё, что стоит в колонке маршрутов, обязано быть
> маршрутом, и наоборот.
>
> ### Что закрыто 21.09.2026 (третья группа дня) — контракт для `sp_app`
>
> **3.1, 3.2 плюс половина 3.2a.** Задачи 64/99, набор **1142 зелёных** при тех же
> шести унаследованных падениях. Знаменатель вырос на два: заведены 3.4 и 4.56.
> Подробности каждой — в `tasks.md` под своими номерами.
>
> **3.1 закрылась сверкой, как и предсказывал прошлый хендофф.** Все четыре
> вещества уже были в коде: `/verifications` множественное на всех четырёх
> дверях, `verification_ttl_seconds` = 300 с, пуш несёт `verification_id` и НИ
> ОДНОГО `id` (4.15a), `routes.ALL_ROUTES` держит восемь имён плоско. Работой
> оказалось не решение, а то, что сверка попутно вскрыла — 3.4.
>
> ### Что закрыто 22.09.2026 — хранение, окружение и документация
>
> **4.30, 4.49, 4.19.** Задачи 62/97, набор 1125 зелёных при тех же шести
> унаследованных падениях. Коммиты `645b14d` и `59345c6`. Подробности каждой — в
> `tasks.md` под своими номерами, уроки — выше.
>
> ### Что закрыто 21.09.2026 — группа коллбэка и того, что узнаёт приложение
>
> **4.41, 4.43, 4.15, 4.28 плюс 4.15a.** Задачи 59/97, набор 1107 зелёных при тех
> же шести унаследованных падениях. Коммит `56ace54`. Подробности каждой — в
> `tasks.md` под своими номерами, уроки — выше.
>
> ### 🔴 БОЕВОЕ ПОВЕДЕНИЕ ИЗМЕНЕНО ДВАЖДЫ — до этой пары ветка не трогала бой
>
> **1. Обычный текст абоненту МегаФона не уходит** (4.6a). Шипованное правило
> ведёт этого оператора в `[tg_gateway, flash_call]`, ни у одного рунга нет поля
> под слова. Правило в силе умолчанием — строки в `settings` нет, настраивать
> нечего. По августу это ~111 сообщений в месяц, 63 из них от `gmp_app`, который
> шлёт ссылки. Отказ громкий: `failed` с причиной, пуш приложению, алерт
> событием `routing` (шипуется ВКЛ) и строка в счёте отказов. Задеты и две
> ручные двери — ответ на алерт в Telegram и отправка из админки.
>
> **2. `POST /sms/send` больше не ждёт лукап оператора** (4.4a). Раньше дверь
> ждала `record_operator` до `create_message` — до пяти секунд на номер, который
> никому раньше не писали, прямо в HTTP-ответе. Теперь лукап спавнится, а ждёт
> **отправитель**, под своей настройкой `operator_lookup_bound` (5 с) и только
> там, где оператора нет вовсе.
>
> ⚠️ **Второе — не оптимизация, а условие первого.** Если бы никто не ждал,
> первое в жизни сообщение абоненту МегаФона маршрутизировалось бы по пустому
> кэшу: запись `?`, а она шипуется на модем — и текст ушёл бы по маршруту,
> который этот оператор отвергает. Ровно то, что 4.6 запрещает, и ровно на том
> сообщении, ради которого она заведена.
>
> 🔴 **Поэтому `?` теперь значит «лукап НЕ ОТВЕТИЛ», а не «ещё не спрашивали».**
> Это важно читать до любой правки рядом: запись `?` перестала быть «новый
> номер» и стала «номер, которого не смогли разрешить».
>
> ### Что закрыто 21.09.2026 — группа хранилища кода и авторизации
>
> **4.7, 4.10, 4.11, 4.20, 4.22, 4.29 плюс 4.10a и 4.22a.** Задачи 54/96, набор
> 1102 зелёных при тех же шести унаследованных падениях. Коммит `105c48c`.
>
> 🔴 **Три задачи были уже зелёными, и две из трёх не охраняли ничего.** Подробности
> в «здесь и сейчас» наверху — это главный урок дня и он переносится на следующую
> группу целиком.
>
> Две реализации заведены своими номерами:
>
> - **4.10a** — потолок попыток это НАСТРОЙКА, и понижение
>   `verification_max_attempts` при открытых верификациях оставляет строки pending
>   с числом попыток выше нового потолка. Таким строкам ветка объяснения отвечала
>   `expired` — внутри собственного срока, то есть ровно то, чего не случилось.
>   Теперь срок спрашивается у БАЗЫ: времена строки писали часы SQLite, а сравнивать
>   их с часами процесса — та самая ошибка двух часов, которой избегает каждый
>   условный апдейт в модуле;
> - **4.22a** — 🔴 **сторож на ПОЛЯ не держит это требование.** `reason` — свободный
>   текст, и он НЕ наш: заполняется словами вендора и текстом исключения. Замер:
>   причина с кодом доехала до `GET /verifications/{id}` и до развёрнутой строки
>   консоли при полностью зелёном наборе. `_without_the_code` стоит на ГРАНИЦЕ
>   ЗАПИСИ — читателей много, перепись читателей не бывает полной, а место, где
>   текст становится хранимым, ровно одно.
>
> ### Что стоило крови в этой группе и повторится
>
> - 🔴 **Сторож на «два кода различаются» почти бесполезен в лоб.** На десяти тысячах
>   кодов два случайных совпадают раз в десять тысяч прогонов: удалённый механизм
>   зеленеет в 9999 случаях. Источник цифр подменён ВНУТРИ `app.api.router`
>   (не атрибут модуля `secrets` — это подмена для всех), и столкновение сделано
>   неизбежным;
> - ⚠️ **`caplog.set_level(logging.DEBUG)` включает asyncio, а репр корутины несёт
>   её аргументы — код в их числе.** Сторож на утечку в лог краснел на том, что
>   секрет печатал САМ СТЕНД. Уровень ставится на логгеры `app`, не на корень;
> - ⚠️ **Две мутации сперва пережили, и обе оказались диагнозом, а не дырой.** Одна
>   была ТОЖДЕСТВЕННОЙ перестановкой ветвей (`if not X: A else B` — то же самое),
>   вторая указала на свёртку без живого вызывающего. Первый вопрос при пережившей
>   мутации — «а мутация ли это вообще»;
> - ⚠️ **Свёртка без живого вызывающего охраняется вызовом ГРАНИЦЫ напрямую.**
>   `record_verification_rung` никто не зовёт с причиной: `ladder.walk` пишет строку
>   до того, как ему есть что сказать. Недостижимая свёртка без сторожа — ровно та
>   форма, которую потом стирают как мёртвый код.
>
> ### Укус этой группы
>
> `bite-code.py` (20 мутаций, переживших нет) — в скрэтчпаде сессии, умрёт вместе с
> ней. Мутации перечислены поимённо в сообщении коммита `105c48c`.
>
> ### Что решено мной и записано в спеку — владелец может отменить
>
> **Назначенный маршрут — ПЕРВЫЙ в записи, и только он.** Запись
> `[tg_gateway, sms_out]` текст на модем не роняет, а отказывает. Требование
> запрещает рерутинг той же фразой, что и попытку, но под него подходят обе
> трактовки; живые записи их не различают, так что решение сегодня бесплатно.
> Владелец **подтвердил** его 20.09.2026. Сторож —
> `test_the_modem_named_behind_a_paid_rung_does_not_pick_the_item_up`.
>
> 🔴 РОДСТВЕННО, но НЕ ТО ЖЕ, что открытый вопрос «чтить ли настроенную лестницу
> `[платный, sms_out]` при отказе НАМ»: тот про верификацию и отказ вендора,
> этот про обычный текст и способность маршрута. Один другого не закрывает.
>
> ### Что стоило крови в этой паре и повторится
>
> - 🔴 **Набор впервые в жизни пошёл в НАСТОЯЩУЮ сеть.** `record_operator`
>   ждался только у двери, которую тесты обходят; как только его позвал
>   отправитель, каждый send неразрешённого номера стал HTTP-запросом. Медленно
>   там, где voxlink недостижим (24 с → 75 с), и **недетерминированно** там, где
>   достижим: существующий тест покраснел об чужую базу. Лечение —
>   `conftest._no_real_operator_lookup`;
> - ⚠️ **подмена атрибута на модуле — это подмена ДЛЯ ВСЕХ.** Первая редакция
>   ставила `AsyncClient` на сам объект `httpx` и утащила транспорт
>   Gateway-адаптера: девять красных. Правильно — заменить имя `httpx` ВНУТРИ
>   `app.lookup.voxlink`, шимом с двумя полями, которые модуль читает;
> - ⚠️ **пережившая мутация бывает права.** «Строка с NULL-оператором считается
>   присутствием» осталась зелёной, потому что NULL и так отсутствие: свёртка
>   `.strip() or None` держит ПУСТУЮ строку, а её не покрывал ни один тест.
>   Сегодня такую строку не пишет никто — и свёртка нужна ровно для писателя,
>   который ещё не написан, иначе её сотрут как мёртвую;
> - ⚠️ **две пережившие мутации в 4.6a вскрыли, что объявление `_CARRIES` на
>   пути отправки ничего не решало** — его гасил фильтр `assigned == SMS_OUT`
>   выше по ходу, и объявление определяло только формулировку причины.
>   Объявление, которого никто не читает, гниёт. Сторож ставится там, где
>   объявление живёт, а не через путь, который его подавляет.
>
> ### Укусы этой сессии
>
> `bite-send-refusal.sh` (13 мутаций), `bite-lookup.sh` (10). Обе — в скрэтчпаде
> сессии, умрут вместе с ней; мутации перечислены поимённо в сообщениях коммитов
> `440389b` и `1f10d01`.
>
> ### Verify-гейт
>
> Живой `sender_loop`, файловая БД, настоящие миграции и стор; обеих строк
> `number_operators` заранее НЕТ — оператора разрешает сам отправитель. МегаФон:
> `failed`, попыток 0, `routed_route=tg_gateway`, строка в `route_refusals`. МТС:
> `sent`, одна попытка, `routed_route=sms_out`. Удержанных id не утекло.
> **Боевого прогона нет и быть не должно:** шлюз несёт живой трафик клиентов.
>
> ### Что закрыто ночью 20.09.2026 — 4.14 и 4.14a
>
> **4.14** — сторож на «отказ вендора будит оператора и не сваливается на модем».
> 🔴 Посылка прошлого хендоффа («поведение уже держится») **опровергнута
> замером** до первой строки теста: `ladder.walk` проносит верификацию модемом,
> если правило называет `sms_out` за платным рунгом. Держится другое, узкое —
> автофейловера нет: пройденные рунги в точности равны ответу `rule.route_for`.
>
> **4.14a** — решение владельца по вопросу, который 4.14 открыла: отказ вендора
> НАМ не пускает лестницу на модем. Норма на границе (`ladder._MODEM_ROUTES` и
> ветка удержания в `walk`), рунг записывается новым исходом `withheld`, второго
> алерта нет. Норма различает ТОЛЬКО того, кому вендор отказал: отказ абоненту
> по-прежнему проваливается на модем, который называет правило.
>
> 🔴 **Первый стенд 4.14 был полым в третий раз на этой заявке:** второй платный
> рунг НЁС верификацию, лестница на нём останавливалась, и мутация, дописывающая
> `sms_out` в хвост обхода, оставляла все четыре теста зелёными. Лекарство —
> стенд обязан доводить обход ДО КОНЦА, чтобы охраняемое место было достижимо.
>
> Укусы: `bite-modem.sh` (5 мутаций), `bite-withhold.sh` (6). Обе ветки в
> скрэтчпаде той сессии и умерли с ней; мутации перечислены поимённо в
> сообщениях коммитов `8e5f0bc` и `6c4f33f`.
>

> ### Что закрыто в группе владельца — и чем проверено
>
> Пять задач вечера плюс 4.14. На момент закрытия группы БЕЗ 4.14 было **38/91**
> и **1048 зелёных**; с ним — **39/91** и **1052**. Падений 6, ровно
> унаследованные (`test_alert_send_sh` ×4, `test_cds_attribution` ×2).
>
> - **4.51** — сторож на секрет вендора в консоли. Поведение уже держалось;
>   сторож написан по ФОРМЕ имени (`_token`, `_key`, `_secret`, `_password`), а
>   не по списку сегодняшних ключей: утечка приезжает НОВОЙ настройкой без
>   `is_secret`, и перечисление молчит ровно в этот день. Ключ uCaller накроется
>   сам. Страница читается в ОБОИХ языках — первая редакция покраснела на том,
>   что умолчание консоли русское;
> - **4.48** — шаблон кода как типизированная настройка `verification_templates`.
>   Не схема: требование говорит «in the manner `delivery-dispatch` configures a
>   dispatch route per application». Умолчание ПУСТОЕ. Сверх трёх отказов задачи
>   добавлены два, оба записаны в спеку: одно приложение дважды и нечитаемая
>   настройка. Сборка текста — `replace`, не форматтер;
> - **4.18 + 4.25 + 4.18a** — счёт отказов, алерт и отчёт о непересмотренном
>   правиле. Подробности ниже, это самая большая часть;
> - **4.31** — верификация с рунгами под перепиской номера, размещение выбрал
>   владелец.
>
> 🔴 **Хендофф дня ошибся в 4.25, и ошибка стоила бы сторожа не на том алерте.**
> Он называл `dedup_extra="absent:{route}"` в `ladder._attempt`. Но это другое
> требование — «маршрут, который некому нести». Сценарий 4.25 говорит буквально
> «a **message** is refused for want of a usable route», и такого отказа в коде
> не было вовсе: `rule.route_for` не вызывается из пути отправки, а ветка
> `rule.refuses` в `ladder.walk` не писала ни лога, ни алерта. 4.18 и 4.25
> оказались ОДНИМ отсутствующим механизмом.
>
> ⚠️ **Счёт есть, производителя почти нет.** Единственный вызывающий
> `refusals.record` — `ladder.walk`, у которого своего боевого вызывающего нет.
> Производитель тех самых семидесяти отказов в месяц — отказ на пути отправки,
> **задача 4.6**, и он не заблокирован ничем: путь отправки живой. Но он меняет
> БОЕВОЕ поведение (МегаФону перестанут уходить обычные тексты), и в выбранную
> владельцем группу не входил. Решение — владельца.
>
> 🔴 **`routing-review` в `main.py` — ПЕРВОЕ на этой ветке, что исполняется в
> бою.** Остальное по-прежнему недостижимо. Он читает правило, пишет свою
> таблицу `route_rule_entries` и через `operator_route_review_days` (30) даёт
> один алерт на запись правила, раз в период. Записи `*` и `?` исключены нормой.
>
> ### Что стоило крови и повторится
>
> - **Секция встала ЗЕЛЁНОЙ и невидимой:** блок приписался после
>   `{% endblock %}`. Набор молчал. Рендер читай тест-клиентом всегда;
> - **положительный контроль бывает полым:** `f"#{vid}"` совпадает внутри
>   `#1f2937`, то есть проходил бы на странице вовсе без верификаций. Якорь
>   должен быть различающим — `id="verification-{id}"`;
> - **`pybabel` подставляет догадки:** дал «Повторить» для «Refused» и «Статус»
>   для «Started». Фаззи в рантайме ИГНОРИРУЕТСЯ — снимать все;
> - **скрипт укуса, упавший на синтаксисе шелла, оставляет файл мутированным** —
>   `restore` до него не доходит. Потерян час на «тест внезапно красный».
>   Одинарная кавычка внутри одинарных кавычек в `mut` не экранируется;
> - **две мутации подряд оставались зелёными по одной причине:** второй фильтр
>   ниже по ходу (шаблон игнорирует значение секрета / `parse` сам стрипает).
>   Лекарство каждый раз одно — утверждать про величину, которую строка кормит
>   НАПРЯМУЮ, и это уже дважды вскрыло, что гарантия держится на одной строке
>   вёрстки.
>
> ### Укусы живут в скрэтчпаде и умрут с сессией
>
> `bite-credentials.sh` (4 мутации), `bite-template.sh` (9),
> `bite-refusals.sh` (13), `bite-verif-view.sh` (5), `bite-modem.sh` (5),
> `bite-withhold.sh` (6), `bite-send-refusal.sh` (13), `bite-lookup.sh` (10). В
> репозитории каталога `scripts/` нет. Все 65 мутаций перечислены поимённо в
> сообщениях коммитов 4dbb5e3, a926222, 3667c63, d8e4ea0, 8e5f0bc, 6c4f33f,
> 440389b, 1f10d01 — понадобится повторить, восстанавливать по ним.
>
> ### Что осталось открытым и почему — поимённо
>
> - **4.41, 4.43, 4.15, 4.28** — ЗАКРЫТЫ 21.09.2026 вместе с 4.15a;
> - **4.30, 4.49, 4.19** — ЗАКРЫТЫ 22.09.2026. С ними раздел 4 исчерпан: всё
>   оставшееся в нём ждёт либо uCaller (1.1, владелец), либо дверь (4.17);
> - **4.38, 4.50, 4.56** — ЗАКРЫТЫ 21.09.2026 вместе с 4.56a, 4.56b и 4.56c. С ними
>   раздел 4 исчерпан, кроме 4.17 (владелец), 4.47 (недостижим — у `sms_out` нет пробы) и
>   нового 4.57 (`callback_url`);
> - **4.4** — не ждать лукапа и записать отсутствие оператора: половина двери;
> - **4.47** — отказ «нет шаблона» происходит НА ПРИЁМЕ. Половина-валидация (4.48)
>   сделана; сам отказ НЕДОСТИЖИМ, пока у `sms_out` нет пробы — см. «здесь и сейчас»;
> - **4.17** — адаптер uCaller. Блокирован 1.1: **аккаунт и баланс — владелец.**
>   Пока его нет, рунг `flash_call` в лестнице есть, а носителя у него нет — и
>   это ровно тот путь, который проверяет 4.50. По той же причине
>   `flash_call_balance_floor` шипается нулём и половина 4.51 пуста;
> - **4.4 и 4.5** — ЗАКРЫТЫ вместе с 4.4a. Столкновение с 4.6 разрешено решением
>   владельца: ждёт отправитель, не дверь;
> - **4.1** — верификация, маршрутизированная в `sms_out`, НЕ подхватывается
>   модемным отправителем после 4.6a, потому что отправитель спрашивает правило,
>   а не выбор лестницы. Недостижимо сегодня (носителя нет, это 4.17), но когда
>   4.17 приземлится — это живой дефект, и 4.1 обязана его ловить. Записано в
>   задачу;
> - **4.6** — ЗАКРЫТ этой сессией вместе с 4.6a и 4.2.
>
> ### Долг, который нельзя закрыть с этой ветки (не изменилось)
>
> **`verification_rungs.refunded` умеет два состояния, а вендор имеет три.**
> Правильно — трёхзначная колонка, но таблицу завела `verify-by-inbound-contact`,
> и тянуться в неё отсюда значит разводить конфликт руками. **Чинить там, когда
> та ветка приземлится.**
>
> ### Что висит на рунге и НЕ является кодом
>
> - 🔴 **НОВОЕ 20.09.2026 — чтить ли настроенную лестницу `[платный, sms_out]`
>   при отказе НАМ.** Отказ вендора нам (токен, деньги) — общешлюзовый: он
>   откажет КАЖДОЙ верификации, пока его не починят, и это довод остановиться.
>   Но оператор, у которого модем работает, настроил такую лестницу нарочно, и
>   это довод чтить. Обе стороны сегодня отгружают ОДИН И ТОТ ЖЕ код: правило в
>   силе такой лестницы не называет. Вопрос записан в спеку рядом с backing-нотой
>   требования «A route that cannot be used fails loudly»; **решает владелец;**
> - 🔴 **НОВОЕ 20.09.2026, поздняя ночь — прочтение «назначенный маршрут ПЕРВЫЙ в
>   записи», принятое мной и записанное в спеку.** Требование запрещает рерутинг
>   той же фразой, что и попытку, но под него подходят обе трактовки. Живые
>   записи их не различают, так что решение сегодня бесплатно; владелец может
>   отменить. Подробности и цена — в «здесь и сейчас» наверху. НЕ то же, что
>   вопрос строкой выше: тот про верификацию и отказ вендора, этот про обычный
>   текст и способность маршрута;
> - 🔴 **НОВОЕ 20.09.2026, поздняя ночь — как мирить 4.4 с 4.6.** Три развилки
>   названы в «здесь и сейчас»; **решает владелец,** потому что третья из них
>   (`?` по умолчанию `refuse`) — это монетка с чьим-то логином, а первые две
>   по-разному определяют, что вообще значит `?`;
> - **1.8, возврат платы — наблюдение, а не работа.** Два честных исхода: ждать
>   боевого случая или закрыть названным отказом. **Решает владелец;**
> - **1.11 — что абонент ВИДИТ.** Пришло от «Verification Codes» текстом *"Your
>   code is NNNN"*: ни бренда, ни русского. Единственный рычаг —
>   `sender_username`, верифицированный канал; **не пробовался.** Всегда ли текст
>   английский — НЕ установлено;
> - **1.12 — рунг не переживает падение на резервный аплинк** (таймаут 15 с на
>   `wwan0`, замер 18.09). Починка — заявка `carry-telegram-on-any-uplink`; здесь
>   оставлен шов `tg_reachability` в `build_probes`;
> - **2.6 — владелец:** эскалирует ли принятое-но-не-доставленное в звонок.
>   Умолчание спеки — НЕ эскалирует; так сделана дверь коллбэка и так теперь
>   охраняется (4.39). До ответа не менять;
> - **2.8 — владелец:** разрешение замерить долю наших номеров, достижимых в
>   Telegram. Цена известна: 0.01 за подтверждение.
>
> ### Что адаптер знает такого, чего нет в документации (не изменилось)
>
> Всё из живых сэмплов 18.09 и 20.09, разбор — `captures/README.md`: номер
> возвращается БЕЗ `+`; поля приходят не все и не всегда; `ok: false` приезжает
> на HTTP 200; `is_refunded` отсутствует в десятом сэмпле подряд. Подпись
> коллбэка — `HMAC_SHA256(timestamp + "\n" + body)` ключом `SHA256(token)`, hex;
> **живого коллбэка не видел никто (задача 1.6).**
>
> 🔴 **`remaining_balance` — баланс счёта ТОЛЬКО в ответе на `checkSendAbility`.**
> Баланс нельзя прочитать даром: правдивое чтение даёт только подтверждающая, то
> есть платная, проверка. Это связывает 4.14 и 4.53.
>
> 🔴 **Слово `expired` живёт в ДВУХ полях и значит разное:** `delivery_status`
> (за ним деньги — возврат висит на истечении ДОСТАВКИ) и `verification_status`
> (закрытое окно сверки кода). Голое `expired` без имени поля читать нельзя.
>
> ### Круг критики ещё НЕ снят
>
> Заявка трогает деньги, круг положен (`_lane-c.md`). Не проводился: слой
> закрывается **по счёту** и снимается один раз, а заявка собрана на 46 из 94 —
> по-прежнему рано. Перед архивацией: механика → ОДИН круг (`system-architect` +
> `gap-finder`) → сведение → механика →
> `hooks/openspec-critique-record.sh route-sends-by-operator`.
>
> ### Состояние на входе
>
> - **набор: 1158 зелёных, 6 падений — ровно унаследованные** (`test_alert_send_sh` ×4,
>   `test_cds_attribution` ×2). Прогнан этой сессией, цифра своя;
> - venv в ворктри НЕТ, зови `../../../venv/bin/python`. ⚠️ Скрипт вне репозитория
>   запускай с `PYTHONPATH=.` — иначе `app` не импортируется;
> - `openspec validate route-sends-by-operator --strict` зелёный; задачи **71/103**,
>   счёт машинный (`openspec list --json`). Знаменатель рос по одному на каждую
>   заведённую реализацию под тестовой задачей: 4.18a, 4.14a, 4.6a, 4.4a, 4.10a,
>   4.22a, 4.15a;
> - `check.py` даёт 7 находок, все прежние и ни одна не про эту работу;
> - в корне репозитория лежит пустой неотслеживаемый каталог `captures-1.7` —
>   не наш и не нужен.
>
> ### Порядок работы
>
> Полоса **C**, движок `_lane-c.md`, гейты `_gates.md` (внешне-контрактный по
> трём вызовам закрыт сэмплами), `_parallel.md` — ворктри срезан, ты в нём.
>
> ⚠️ **Скрипт укуса живёт в скрэтчпаде сессии и умрёт вместе с ней** — в
> репозитории каталога `scripts/` нет. 37 мутаций перечислены поимённо в
> сообщениях четырёх коммитов; понадобится повторить — восстанавливать по ним.
>
> 🔴 Ветка стоит на `worktree-verify-by-inbound-contact`, и это НЕ случайность:
> рунг втыкается в лестницу той заявки (`Registry`, `Proof`, `Offer`, таблицы
> `verifications`/`verification_rungs`, двери `/verifications`, `/route`,
> `/check`). На `master` этого ещё НЕТ. Приземление — забота `_ship.md` и не
> этой сессии.
>
> ⚠️ Репозиторий работается параллельно, сессия к сестринским слепа. `git stash`
> не трогать вовсе — стеш общий на репозиторий.

05.11.2026, владелец: работа над шлюзом остановлена, задача отложена до пересмотра 05.12.2026. Ничего не закрыто — состояние на момент паузы сохранено.

28.11, прод (только чтение): flash_call_balance_floor=200 выставлен (1.4a); потолки 100/час и 300/сутки без изменений (1.4b); tg_gateway живьём доставляет (delivered 8, read 11, carried 24); operator_routes МегаФон=[flash_call, tg_gateway]; за 14 дней 3 отказа маршрута на пути /send (gmp_app 2, turbo_route_bot 1); с 01.11 sp_app: 270 верификаций и 160 sms, gmp_app: 57 и 106. Хвост 1.12 — SG-54.

28.11, закрытие по слову владельца: требования заявки влиты в доки (новые outbound-routing doc-16 и phone-verification doc-17; поправки в outbound-send, delivery-dispatch). Аннотации с уликами из дельт в доки не переносились — они в git. Исправлено по коду после поздних задач: исключение tg_user в лестнице, два плейсхолдера и пара приложение+ступень у шаблонов. Нереализованное помечено в доках. Сверка не построчная: нормы, не тронутые поздними коммитами, приняты по прежним аннотациям и зелёному набору (1693 passed). Фикстуры вендоров перенесены в tests/fixtures/route-sends/; bite-скрипты, HANDOFF и свипы — только в git (родитель этого коммита, openspec/changes/route-sends-by-operator/). Открытые пункты tasks.md на момент закрытия: 1.2, 1.4, 1.6, 1.12 (SG-54), 3.2a (SG-6.1), 5.1–5.7, 7.2 (по git сделан коммитом d168f95, галочка не стояла).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Ждёт тебя: потолки платных рунгов 100/час и 300/сутки стоят по умолчанию (1.4b) — настройка твоя; SG-6.1 открыта (приложения должны перейти на дверь верификации).

НЕ проверено отдельной пробой: 5.2–5.4 и 5.7 из tasks.md заявки; дословный образец коллбэка Telegram Gateway не снят (1.6); цена звонка по getInfo не сверена с прайсом (1.4).

Сделано: маршрутизация по оператору и лестница верификации в проде с 22.09; на проде 28.11 flash_call и tg_gateway доставляют. Требования описаны в доках, каталог заявки удалён, фикстуры в tests/.

Найдено: повторный запрос по номеру с открытой проверкой открывает вторую, а не возвращает первую (требование было помечено unbacked и остаётся таким); хвост 1.12 — SG-54.
<!-- SECTION:FINAL_SUMMARY:END -->
