---
id: SG-2
title: carry-telegram-on-any-uplink
status: Done
assignee:
  - '@task/close-migrated'
created_date: '2026-09-25T11:58:00Z'
updated_date: '2026-11-28T10:44:41Z'
due_date: '2026-12-05'
labels:
  - migrated
dependencies: []
references:
  - openspec/changes/carry-telegram-on-any-uplink
ordinal: 2000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Why

The carrier behind the backup uplink drops Telegram and nothing else. Measured on
2026-09-18 by real address bound to `wwan0`: `api.telegram.org` (149.154.166.110) and
`gatewayapi.telegram.org` (149.154.167.99) both time out at fifteen seconds, while
`cloudflare.com` answers in 0.34 s, `www.google.com` in 0.44 s and `api.ucaller.ru` in
0.17 s over that same interface. The interface carries traffic. One vendor does not arrive.

Half of the answer already exists and is not written down anywhere. A relay on the far end
of the tunnel — `deploy/nginx/edge-alert-relay.conf`, bound to the tunnel address, admitting
only the house — forwards Bot API calls out over a machine that can reach Telegram. It is
deployed and it works: from the house, `http://<tunnel-far-end>/bot<invalid>/getMe` answers
**401 in 0.21 s**, and the 401 comes from Telegram itself. The far end is reachable over the
backup uplink too — **404 in 0.28 s** over `wwan0` — so the path survives the outage it
exists for.

What is missing is that the relay covers only the callers that happen to know about it, and
no requirement says they must. Three callers do not:

- `app/telegram_poll.py` has `https://api.telegram.org` compiled into `_API`. The operator's
  replies — the channel through which an SMS is sent by hand — stop being received during a
  wired outage.
- `gatewayapi.telegram.org` is not proxied by the relay at all. That is the `tg_gateway` rung
  of `route-sends-by-operator`, whose task 1.12 is presently written as an assumption this
  change has to remove.
- `deploy/reachability/reachability-check.sh` posts to `api.telegram.org` directly, so the
  check that exists to detect an outage from outside the failure domain is itself carried by
  the path the outage removes.

And the relay is a path whose ordinary exercise cannot be taken on trust. The home router
intercepts DNS: `gatewayapi.telegram.org` resolves to `198.18.13.246` on the wired link, an
address belonging to the router's own proxy. So on the wired link the direct route answers,
through a substitution this repository does not control, and the relay can be dead for months
without a symptom — until the day the wire drops, which is the day it is needed. This project
has been bitten by exactly that shape twice, and `reach-the-gateway-on-any-uplink` was written
against it.

## What Changes

- **Every Telegram call the gateway makes goes through the relay first**, with the direct
  route as fallback — the ordering `app/alerting.py` already implements and which becomes
  normative rather than incidental. The callers that bypass it are brought in.
- **The relay carries the Gateway API as well as the Bot API.** They are separate hostnames
  with separate credentials, and the relay admits each explicitly rather than becoming a
  general forwarder.
- **The relay is exercised on a schedule, by real address**, so its death is discovered by a
  probe and not by an outage. A name resolved at the house cannot be part of that probe.
- **An alert is not silently dropped when it cannot be addressed.** `sms-gate-alert` answers
  `no alert credentials` and exits zero — observed three times on 19–20 August 2026, each
  time losing the alert it was given. Missing credentials are a fault of the gateway's
  configuration, and a fault that hides alerts must be reported as loudly as the alerts it
  ate.

## Non-goals

- **No route for Telegram's ranges into the tunnel, and no masquerade on the far end.** That
  was the shape this change started as. It was withdrawn on evidence: the far end does not
  masquerade the tunnel subnet (from the far end, `src 10.66.66.2` completes TLS to Telegram
  in 0.13 s while `src 10.67.67.1` times out at 12 s), so it would need a new NAT rule opening
  the whole subnet outward, where the relay already achieves the same thing for one protocol,
  for one caller, with `access_log off` and an allow-list, in a file this repository versions.
- **The tunnel's `AllowedIPs` stays as narrow as it is.** `reach-the-gateway-on-any-uplink`
  task 1.8 set it to the far end alone, deliberately: a wider one would send the uplink
  watchdog's own probes through the tunnel and make failover a decision about the tunnel
  rather than about the wire. This change does not touch it.
- **Nothing here fixes the carrier.** Telegram remains unreachable over `wwan0` directly, and
  the direct route remains the fallback it is today.

## Capabilities

### New Capabilities

- `outbound-reachability`: the gateway reaching the services it depends on, over whichever
  uplink is carrying traffic — which route is tried in what order, which vendors the relay
  admits, how the relay is proved alive, and what happens to a message that no route could
  carry.

## Impact

- `app/telegram_poll.py` — takes its base from configuration instead of a constant.
- `app/alerting.py` — its route ordering becomes specified; no behavioural change expected.
- `deploy/nginx/edge-alert-relay.conf` — a second vendor hostname.
- `deploy/reachability/reachability-check.sh` — goes through the relay.
- `deploy/alert-send.sh` — missing credentials stop being a silent exit.
- `openspec/changes/route-sends-by-operator/tasks.md` task 1.12 — its assumption is removed
  rather than carried; the rung becomes uplink-independent.

## Depends on

- The tunnel from `reach-the-gateway-on-any-uplink`, which is deployed and whose watchdog is
  running. That change is not yet archived, so `inbound-reachability` is not in the live spec;
  this change adds a capability of its own rather than modifying one that does not exist yet.
<!-- SECTION:DESCRIPTION:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
# Tasks

## 1. Establish what is true before changing anything

- [ ] 1.1 Read the Telegram Gateway API reference for **where the credential travels** —
      path or header — and record the answer here with the reference's own wording. The
      relay clause and the `access_log` argument both depend on it, and the captures in
      `route-sends-by-operator/captures/` are responses: they do not show the request. ⚠️ Not
      to be inferred from the Bot API's shape
- [ ] 1.2 Establish whether the relay is actually in use on the production host: whether
      `ALERT_RELAY_BASE` is set in `/opt/sms-gate/.env` and whether `alert_relay_base` is set
      in the gateway's own settings. **Needs the owner's `sudo`** — the file is `0600 smsgate`.
      A working relay and a used relay are different claims, and only the first is measured
      (401 from Telegram in 0.21 s through the tunnel, 2026-09-18)
- [ ] 1.3 Identify what raised the three `no alert credentials` alerts of 19–20 August 2026
      (`cf-ddns` text, no matching systemd unit found) and whether it runs as a user that can
      read the env file. The answer decides whether 5.1 is the whole fix or half of it
- [ ] 1.4 Read the far end's firewall for which ports the tunnel address admits, and confirm
      the path-prefix decision in `design.md` is the cheap one. Needs `sudo` on the far end;
      note that `10.67.67.1:8080` already listens, so the "22, 80 and 443 only" comment in
      `deploy/nginx/edge-alert-relay.conf` may be stale

## 2. The relay carries the Gateway API

- [ ] 2.1 Add the Gateway API to `deploy/nginx/edge-alert-relay.conf` under a path prefix the
      relay strips, leaving `location /` and every existing caller untouched
- [ ] 2.2 Carry the `allow`/`deny` and `access_log off` decisions onto the new clause, with
      the reason written from 1.1 rather than copied from the Bot API's
- [ ] 2.3 Update the file's header comment: it says the relay forwards "Bot API calls", which
      stops being the whole truth here, and its "ports 22, 80 and 443" line is the one 1.4 may
      contradict
- [ ] 2.4 **Owner-run:** deploy the relay change on the far end and reload nginx. Short lines,
      no `&&`. Verify from the house that `/` still answers 401 from Telegram and that the new
      prefix reaches the Gateway API

## 3. No caller holds a vendor address of its own

- [ ] 3.1 Failing test first: `app/telegram_poll.py` calls the configured base, not
      `api.telegram.org`. Today `_API` is a module constant, so the test pins the behaviour
      that does not exist yet
- [ ] 3.2 Make `telegram_poll` take its base from the same setting `alerting` reads, direct
      route as fallback, and keep `getUpdates` long-poll semantics intact through the relay —
      the relay's `proxy_read_timeout` must outlast the poll timeout or long polling becomes a
      502 every cycle
- [ ] 3.3 Failing test first, then fix: `deploy/reachability/reachability-check.sh` goes
      through the relay. ⚠️ This is the check that watches from outside the failure domain;
      confirm it still fails when the gateway is genuinely unreachable, or it becomes a check
      that only proves the relay
- [ ] 3.4 Test that pins `app/alerting.py`'s existing order — relay first, direct as fallback
      — so the ordering stops being incidental. No behaviour change expected
- [ ] 3.5 Sweep for any remaining literal vendor address in `app/` and `deploy/`, and either
      route it or record why it stays direct

## 4. The relay is proved before it is needed

- [ ] 4.1 A scheduled probe from the house that calls the relay with a deliberately invalid
      token and requires an answer **from the vendor** (401) rather than from the relay's
      nginx (502). No name is resolved at the house; no message is sent
- [ ] 4.2 Failure raises an operator alert, once per outage, through the ordinary alert path
- [ ] 4.3 Test the probe against both shapes: vendor-answered 401 passes, nginx-produced 502
      fails. A probe that cannot tell them apart is the failure this requirement exists for

## 5. A fault in the alerting is not reported as a delivered alert

- [ ] 5.1 Failing test first: `deploy/alert-send.sh` exits non-zero when it has no token or no
      chat, instead of logging the alert text and exiting zero
- [ ] 5.2 The units that call it treat that exit as a failure the operator can see, by the
      `OnFailure=` pattern already used in `deploy/sms-gate.service`
- [ ] 5.3 Confirm the spool is untouched by this path: missing credentials mean nobody to
      deliver to, so the alert is not held — the bounded spool exists for the other case

## 6. Verification

- [ ] 6.1 Full test suite green. ⚠️ Memory records the suite as red from two causes, one of
      them a missing venv in worktrees — establish the baseline **before** the first edit, or
      a pre-existing failure will be read as this change's
- [ ] 6.2 Conformance sweep: each SHALL in `specs/outbound-reachability/spec.md` against the
      code that implements it, before archiving
- [ ] 6.3 Prove the relay path end to end on the backup uplink **without dropping the wire** —
      bind the probe to `wwan0` and reach the far end by address (measured reachable:
      404 in 0.28 s to `178.250.157.233` over `wwan0`, 2026-09-18). Production carries live
      customer traffic; the wire is not a test instrument

## 7. Neighbouring change

- [ ] 7.1 Rewrite task 1.12 of `route-sends-by-operator`: its premise "the gateway's own
      Telegram alerting is dead in the same window" is contradicted by the working relay, and
      the `tg_gateway` rung stops being unavailable during a wired outage once 2.x lands. ⚠️
      That task is another change's obligation not to assume — correct it, do not delete it
- [ ] 7.2 Supersede the project memory `telegram-is-blocked-on-the-backup-uplink`: what the
      carrier blocks is still true, that the gateway has no way around it is not. Supersede,
      do not erase — the lesson is the correction

Сессия 09.10 (ворктри carry-tg-uplink, ветка worktree-carry-tg-uplink).

1.1 ОТВЕТЕН из справочника вендора (core.telegram.org/gateway/api, раздел Authorization, дословно): токен передаётся каждым запросом одним из двух способов — "in the HTTP header: `Authorization: Bearer <token>`" или "as the `access_token` parameter". В пути — никогда. Следствия внесены в конфиг релеи: access_log off обоснован тем, что параметр — часть пути (вызов, законно несущий креденшл в URL, обязан не найти его на диске), Authorization проходит через proxy_pass нетронутым (ничего не задаём — и комментируем почему).

6.1 базлайн до первой правки: 1557 passed (venv в ворктри, ~26 с). После изменений: 1580 passed (+23 теста). Сюит зелёный.

Закрыто в этой сессии: 2.1–2.3 (конфиг релеи: /gatewayapi/ с обрезкой префикса, allow/deny и access_log перенесены с обоснованием из 1.1, шапка переписана; proxy_read_timeout Bot-клауза поднят 20с→45с против 30с long-poll), 3.1–3.2 (telegram_poll берёт базы из alert_relay_base: релея первая, прямая — фолбэк; _API-константа удалена; 7 тестов), 3.3 (reachability-check notify: те же два маршрута, релея из ALERT_RELAY_BASE/энвайронмента; 6 тестов, включая «мёртвый шлюз валит проверку при живой релее»), 3.4 (порядок alerting уже закреплён тестами test_alerting.py:334,344 — поведение не менялось), 3.5 (свип: оставшиеся литералы — только указанные фолбэки и документация; tg_gateway.BASE_URL — обязательство соседней заявки по исправленному 1.12), 4.1–4.3 (deploy/relay-probe/: пробник с таймером 5 мин, 401-от-вендора проходит / 502-от-nginx и любой другой ответ и отсутствие ответа валят, имя в RELAY_ADDR отказом exit 2, алерт раз за окно через sms-gate-alert; 8 тестов; install-units.sh расширен), 5.1+5.3 (alert-send.sh: нет токена/чата = exit 2, текст остаётся в журнале, спул не тронут; тесты), 5.2 (вызыватели: wwan-backup alert() и wg-tunnel-check notify() различают rc=2 "не отправлено и не держится" от rc=1 "держится", propagate в exit юнита (watchdog/test-alert); notify-telegram.sh при rc=2 валит sms-gate-notify@, при rc=1 — exit 0; тест: test_wg_tunnel_check.sh + обёртка в сюит, test_notify_telegram.sh дополнен, test_wwan_backup.sh дополнен — на macOS не гоняется, нет flock, проверено вручную матрицей rc 2/1/0), 6.2 (свип соответствия спеке — все SHALL закрыты, отклонение одно, см. ниже), 7.1 (1.12 у route-sends-by-operator дополнен датированной коррекцией: алертинг не мёртв в окне, ступень перестаёт быть структурно недоступной, обязанство обвязки рунга передана этой заявке, маршрут-в-туннель отозван по замеру).

6.2 отклонение (единственное): app/verification/tg_gateway.py держит BASE_URL константой — по плану SG-2 (Impact без tg_gateway.py, 7.1) обвязка рунга к релее — обязательство route-sends-by-operator (исправленный 1.12). До её выката константа остаётся.

7.2: памяти telegram-is-blocked-on-the-backup-uplink в каталоге памяти НЕТ (перечень: ims-admission…, sms-gate-local-test-run) — вытеснять нечего; истина записана в репо (спека outbound-reachability, доки SG-2, wwan-backup/README).

Ждёт владельца: 1.2 (sudo на доме: ALERT_RELAY_BASE в /opt/sms-gate/.env и в settings), 1.3 (кто поднял три алерта 19–20.08, cf-ddns — журналы), 1.4 (sudo на edge: порты туннельного адреса; строка про 22/80/443 в шапке конфига релеи ждёт этого ответа), 2.4 (выкат конфига релеи на edge + reload + проверка с дома: / отвечает 401, /gatewayapi/ доходит), 6.3 (проба через wwan0 до far end по адресу, без сброса провода). Топология-факт для 2.4/3.3: reachability-check ходит С EDGE, прямая у него работает через собственный туннель edge; релея с edge не пускает сам себя (allow 10.10.10.3) — развивать ли allow на edge, не решаю: спека говорит "только шлюз".

Ревью диффа (/code-review master..HEAD, фон): 8 находок. Применены 6: --fail в обоих шелл-send_via (HTTP-ошибка = ответ, а не доставка: 502 от nginx релеи теперь уходит на фолбэк, строка спула не может быть «доставлена» и удалена по 4xx вендора), relay-probe различает rc=2 отправителя и несёт его в свой exit, REMIND_EVERY=0 больше не делит на ноль (guard и в reachability-check), cmd_up_supervised протаскивает ALERT_RC=2 (⚠️ на macOS не прогнать — flock; по чтению, обёртки нет), env-файл пробника опционален в юните (первый выкат без него даёт именованный отказ скрипта, а не анонимную ошибку systemd). Опровергнута 1 замером: curl без схемы сам трактует адрес как http (F6). Отказана по существу 1: копия маршрутов в reachability-check — граница машин (edge, там нет sms-gate-alert и его спула), граница названа в коде. Сюит после ревью-раунда: 1584 passed.

2.4 ЗАКРЫТ 09.10, продом. Конфиг выкачен на edge (mprz.ru): прочитал боевой файл по ssh, собрал дельту под реальные адреса туннеля (10.67.67.1/10.67.67.3), scp в /tmp/tg-relay.new, владелец перенёс в sites-available и reload (бэкап ~/tg-relay.bak на mprz). Доказательства с дома (derserver): Bot-клауза /bot…/getMe → 401 от вендора; Gateway-клауза POST /gatewayapi/checkSendAbility → HTTP 200 с конвертом вендора. ⚠️ Новые вендор-факты, добытые этой проверкой: (1) статус у Gateway API — не контракт, ошибки едут телом с ok:false при HTTP 200 — наш адаптер так и читает; (2) без Authorization вендор отвечает ACCESS_TOKEN_REQUIRED (не INVALID) — семейство ошибок шире, чем FATAL_ERRORS. Голый curl -X POST без тела даёт 411 от nginx релеи — артефакт пробы, не поломка клаузы. Дверь для будущего: захваченная форма ответа без токена позволяет добавить вторую проверку в relay-probe (200 + конверт ACCESS_TOKEN_REQUIRED), когда захочется; записано, не сделано.

1.2 ЗАКРЫТ 09.10, владельцем на проде. Ответ на вопрос «работающая релея и используемая — разные претензии»: /opt/sms-gate/.env на доме уже нёс ALERT_RELAY_BASE=http://10.67.67.1 (скриптовые отправители — sms-gate-alert, обе watchdog — релею использовали), а alert_relay_base в настройках приложения был пуст (алертинг приложения ходил напрямую). Владелец вписал http://10.67.67.1 в админке (Alerting → Backup relay for alerts); до этого в поле по ошибке стояло слово «Alerting» — убрано. Обе стороны теперь на одном адресе; в .env менять нечего.

1.3 ЗАКРЫТ 09.10, журналами. Три «no alert credentials» 19–20.08 поднял юнит cf-ddns на доме (Cloudflare-DDNS для home.deralsem.ru, алерт «не обновляет больше 6 ч», раз в ~6 ч): «нет юнита» из старого поиска устарело — юнит есть, User= пустой, т.е. root. Сегодня /opt/sms-gate/.env несёт все три ключа (ALERT_BOT_TOKEN, ALERT_CHAT_ID, ALERT_RELAY_BASE), root читать может — нынешняя проводка здорова, потери были состоянием env на тот момент. Вывод для 5.1: фикс целый, повторение станет видимым (exit 2 + failed unit).

1.4 ЗАКРЫТ 09.10. Подозрение подтвердилось: фильтр туннельного адреса — UFW на edge, и набор шире заявленного: 22/80/443 глобально + 7000/tcp + 51821/udp (wg-burns) + 3006 on wg-burns + 8080/tcp явно для 10.67.67.0/24 («admin edge via wg-burns»). Строка «22, 80 и 443» в шапке конфига релеи была устаревшей — переписана в репо (коммит): выбор префикса пути стоит на честном основании «не требует правки файрвола, который репо не версионирует», а не на ложном «другие порты дропаются». Промежуток решения верен и подтверждён выкатом. Тестовый алерт sms-gate-alert дошёл владельцу — цепочка скрипт→релея→вендор→чат доказана живьём.

6.3 ЗАКРЫТ 09.10, продом без сброса провода: curl --interface wwan0 на публичный адрес edge → HTTP 200 за 0.208 с. Путь до релеи жив в окне отказа провода (замер задачи ждал 404 за 0.28 с — сегодня публичный nginx отвечает 200, суть та же: ответ от edge дошёл за доли секунды). Этим закрыты все владелец-шаги заявки: 1.1–1.4, 2.4, 6.3. Осталось выкатить кодовую часть (ship-sms-gate: poll-лупа через релею, exit-коды алертинга, таймер relay-probe + /etc/relay-probe.env с RELAY_ADDR=http://10.67.67.1), затем дока capability outbound-reachability и закрытие задачи.

05.11.2026, владелец: работа над шлюзом остановлена, задача отложена до пересмотра 05.12.2026. Ничего не закрыто — состояние на момент паузы сохранено.

28.11: задача была выкачена и закрыта 09.10 коммитом 5c7333c, который не попал ни в одну ветку master; найден git fsck, сохранён веткой rescue/sg-2-closure. Ниже перенесены его записи.
Выкат 09.10: мерж ствола 241aeeb (голосовой маршрут) без конфликтов; сюит 1644 passed, openspec strict 8/8, миграций нет. Бэкап pre-sg2-20261009-192825 сверен (integrity ok, 2892=2892), очередь пуста. Квитанция Opus на 32bf679 — ВЕРДИКТ: ПУСКАТЬ (проверил дифф сам: вызыватели alert-send без set -e, таймауты 30<40<45, фолбэк на любую ошибку включая 502; оговорка — глянуть systemctl --failed, глянуто: пусто). Пуш 32bf679 fast-forward'ом, рестарт 19:31:07 MSK, NRestarts=0. Смоук: /admin/stats 401, ошибок в журнале нет. Poll-луп не входил и до выката — telegram_replies_enabled=false, канал оператора выключен настройкой (SG-2 оживёт в нём при включении). Грабель выката: root-owned манифест /usr/local/sbin/sms-gate-install-units не содержит relay-probe-строк (граница задумана: манифест вне деплой-дерева, обновляется руками) — юниты relay-probe ставятся владельцем вручную вместе с /etc/relay-probe.env; sms-gate-alert/wwan-backup/wg-tunnel-check обновились хуком, notify-telegram.sh исполняется из деплой-дерева и обновился checkout'ом.

Post-deploy 09.10, владельцем на проде: root-owned манифест /usr/local/sbin/sms-gate-install-units обновлён из деплой-дерева (единственная дельта была — блок relay-probe), юниты установлены, /etc/relay-probe.env создан (RELAY_ADDR=http://10.67.67.1, 600), ручной запуск relay-probe → ExecMainStatus=0 (401 от вендора через релею), таймер включён. Первый плановый тик 19:47:30 MSK прошёл exit 0 (service inactive, не failed), интервал 5 мин. Заявка полностью наprod: все разделы 1–7 закрыты, выкат и смоук позади.

28.11, прод (только чтение): relay-probe.timer enabled, последний запуск 28.11 13:43 MSK Result=success, ExecMainStatus=0.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Ждёт тебя: ничего по самой задаче.

Сделано: выкат 32bf679 на прод 09.10 — poll Telegram через реле с прямым фолбэком, ненулевой exit алертинга без креденшлов, пробник реле раз в 5 минут (на хосте поставлен владельцем 09.10, первый плановый тик exit 0). Дока outbound-reachability восстановлена (doc-13; прежний номер doc-11 с тех пор занят). Проверено 28.11: 1693 теста passed на master 03f9ee6; состояние пробника на хосте на 28.11 не перечитано.

Найдено: tg_gateway по-прежнему ходит мимо реле — SG-54. Новые юниты не доезжают пушем: манифест root-owned вне деплой-дерева.
<!-- SECTION:FINAL_SUMMARY:END -->
