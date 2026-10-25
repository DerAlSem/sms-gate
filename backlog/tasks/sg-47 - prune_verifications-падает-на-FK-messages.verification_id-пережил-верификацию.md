---
id: SG-47
title: 'prune_verifications падает на FK: messages.verification_id пережил верификацию'
status: Done
assignee:
  - '@master'
created_date: '2026-10-25T17:22:00Z'
updated_date: '2026-10-25T17:56:00Z'
labels: []
dependencies: []
modified_files:
  - app/db/queries.py
ordinal: 47000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Прод с 25.10.2026 16:54 МСК: каждый sweep верификаций падает с sqlite3.IntegrityError FOREIGN KEY constraint failed в queries.prune_verifications (третий DELETE — FROM verifications). Корень: колонка messages.verification_id (FK на verifications(id), миграция 180533f, выкат 21.09) при включённом PRAGMA foreign_keys=ON блокирует удаление верификации, пока жива строка messages. У messages ретеншена нет — живут вечно. Prune (645b14d) писался до этой колонки и про неё не знает. На проде подтверждено: retention 30 дней, держит ровно одна строка — верификация 2026-09-25 13:53:35 UTC (порог перешагнут 25.10 16:53 МСК, первый упавший sweep 16:54:30). Экспирация и анонсы успевают до прунинга — приложения ответы получают; ломается только удаление старых верификаций + ERROR в журнале каждую минуту.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Prune верификации старше ретеншена, несущей связанное сообщение (messages.verification_id), завершается без исключения: верификация и её рунги удалены
- [x] #2 Строка messages жива: verification_id обнулён, остальные поля не тронуты
- [x] #3 Сообщения без связи и верификации моложе ретеншена не затрагиваются
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-10-25T17:56:00Z

---

Выкат: merge 12a6675 (e539c89 + deploy-линия) отправлен в deploy-remote/master 25.10 20:48 МСК, post-receive раскатал и рестартовал. Smoke: первый же sweep 20:49:29 — Pruned 2 finished verification(s) (застрявшая 25.09 13:53 UTC + накопившаяся за окно падений), за два тика ноль «Verification sweep failed» и ноль ERROR, служба active. База до выката: sqlite3 .backup → ~/sms-gate-db-bak-sg47. Откат при нужде: force-push f61945d в deploy-remote/master.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
ЖДЁТ ТЕБЯ: выкат на прод (код в app/db/queries.py) и рестарт sms-gate.service — только с твоего подтверждения; после рестарта первый же sweep в течение минуты удалит застрявшую верификацию, и «Verification sweep failed» уйдёт из журнала. Проверка: journalctl -u sms-gate -f и отсутствие ошибки через 2 минуты.
СДЕЛАНО: корень — messages.verification_id (FK, миграция 180533f от 21.09) при PRAGMA foreign_keys=ON блокирует DELETE FROM verifications; у messages ретеншена нет, prune (645b14d) про колонку не знал. Порог перешагнула одна верификация 25.09 13:53 UTC — с 25.10 16:54 МСК sweep падал каждую минуту (205 раз), экспирация и анонсы при этом работали (prune — последний шаг прохода). Правка: prune открепляет ссылку (UPDATE messages SET verification_id = NULL тем же предикатом), сообщение живёт, докстринг исправлен. Тест-гард с контрольной строкой; мутационно проверен — без правки падает тем же IntegrityError; вся сюита 1561 passed. Дока: doc-11 verification-retention (область была неспецирована).
НАЙДЕНО: inbound_calls.verification_id остаётся висячим после прунинга (FK нет, sweep не роняет) — тот же класс «половины записи», что рунги до 21.09; не чинил, вне инцидента.
<!-- SECTION:FINAL_SUMMARY:END -->
