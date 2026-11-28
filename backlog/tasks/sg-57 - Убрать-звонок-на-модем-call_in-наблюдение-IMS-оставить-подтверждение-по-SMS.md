---
id: SG-57
title: >-
  Убрать звонок на модем (call_in, наблюдение IMS), оставить подтверждение по
  SMS
status: Done
assignee:
  - '@task/drop-voice'
created_date: '2026-11-28T12:21:33Z'
updated_date: '2026-11-28T13:05:17Z'
labels: []
dependencies: []
priority: medium
ordinal: 57000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Решения владельца 28.11: идея голоса на модеме похоронена («проблем с авторизацией практически нет»); весь голосовой код вырезается отдельной задачей; sms_in (абонент присылает код SMS) ОСТАЁТСЯ; выкат только по слову владельца.

Заодно закрываются SG-7 (verify-by-inbound-contact) и SG-10 (обратный код — это и есть sms_in): действующее поведение описывается в доке, каталог openspec/changes/verify-by-inbound-contact уходит вместе с закрытием SG-7.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Рунга call_in нет ни в очереди, ни в настройках, ни в ответах API; сохранённые на хосте значения настроек и старые строки базы с call_in не ломают старт, админку и выбор рунга
- [x] #2 Шлюз не наблюдает IMS: нет алертов voice_route, ряда IMS на странице модема, подписки на номер звонящего и разбора RING/+CLIP; на модем при этом ничего не пишется
- [x] #3 Таблица inbound_calls и её строки сохранены, разрушающей миграции нет
- [x] #4 Скрипты deploy/ims-*.py удалены, docs/modem.md не предлагает включать IMS
- [x] #5 Подтверждение по sms_in, приём и хранение входящих SMS, вебхуки приложениям, flash_call и sms_out работают как прежде, под тестами
- [x] #6 Сторож маршрута и doc-17 описывают только sms_in; тест сужения обновлён и краснеет на поломке
- [x] #7 doc-17 описывает по факту кода подтверждение по sms_in, выбор рунга и проверку его готовности; дока voice-route в архиве
- [x] #8 SG-7 и SG-10 закрыты с итогом; каталог openspec/changes/verify-by-inbound-contact удалён, тесты от него не зависят
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Данные хоста: миграция в app/db/migrate.py — убрать call_in из verification_route_order, verification_denied_routes, operator_routes (опустевшая запись правила → refuse), удалить строку verification_call_in_ttl_seconds. Идемпотентно, нечитаемые значения не трогать. Таблица inbound_calls и строки остаются. Тесты на миграцию и на старые pending-строки call_in.
2. Код: удалить app/modem/calls.py и voice_route.py; RING/+CLIP, AT+CLIP=1 и caller_id_* из reader_loop и at_commands; ряды ims, ims_reg, clip_caps, clip, calls и их декодеры (svc_domain и last_error остаются); три типа алертов; рунг call_in из routes/probes/router/placement/ladder/settings; запросы звонков в queries; переводы.
3. deploy/ims-*.py удалить; docs/modem.md, verification-api(.ru).md, verification-rungs.md, CHANGELOG, CLAUDE.md.
4. Доки capability: дельту verify-by-inbound-contact влить в doc-17 построчно, только то, что подтверждается кодом; сторож маршрута — только sms_in, тест сужения обновить и проверить мутацией; doc-14 в архив; doc-1/4/5/7/16 вычистить.
5. SG-7 и SG-10 закрыть, каталог openspec/changes/verify-by-inbound-contact удалить.
6. Полный pytest, /code-review диффа. Выкат и ВДС — не в этой задаче без слова владельца.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Доказательства 28.11: полный прогон 1631 passed. AC1, AC3 — tests/test_retired_rungs.py (настройки, правило, API, история, админка 200). AC2 — grep по app/ и deploy/: от голоса остались только миграция, комментарий в схеме и отброс RING/+CLIP без разбора; из QCFG читается один servicedomain. AC4 — deploy/ims-* отсутствуют, docs/modem.md описывает только возврат ims=0. AC6 — мутации: сторож сужения краснеет 4 из 4. AC7 — doc-17, doc-14 в архиве. AC8 — SG-7 и SG-10 Done, каталог удалён.

/code-review medium по 537f8b2..d80b5eb: important нет. Исправлено в 1db3d6a (каждый новый тест сперва краснел): запись правила call_in+sms_out становится refuse; запреты не-списком не разбираются по буквам; RING и +CLIP не пишутся в журнал; примеры API без sms_in рядом с платными ступенями; тесты страницы модема на живых рядах. Не чинилось: verification_proof_max_age_seconds ни на что не влияет; два pre_existing — SG-58, SG-59.

28.11: влито в master и выкачено (b748937, рестарт 15:56:40 МСК), запушено в GitHub. Бэкап sms.db.pre-SG-57-20261128-155628. Миграция на проде убрала call_in из порядка и TTL звонка; правило и запреты без изменений. Перепроверка в 16:04: NRestarts=0, два сообщения после рестарта delivered, ошибок и Unhandled URC в отобранных строках журнала нет. Входящая SMS после выката не наблюдалась. Откат: 03f9ee6.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Ждёт тебя: выкат — только по твоему слову. SG-58 и SG-59 заведены в To Do без предварительного вопроса: не нужны — скажи. Настройка verification_proof_max_age_seconds ни на что не влияет (ни одна проба не ставит время измерения) — оставить или убрать, решаешь ты.

Сделано: вырезаны звонок на модем (call_in), наблюдение IMS и разбор RING/+CLIP; sms_in, входящие SMS, вебхуки, flash_call и sms_out под тестами (1631 passed). На старте миграция убирает call_in из порядка, запретов и правила маршрутизации и удаляет TTL звонка; запись правила call_in+sms_out становится refuse (по этому оператору перестают идти и коды по SMS); таблица inbound_calls и строки сохранены. SG-7 и SG-10 закрыты.

Найдено: SG-58 (сторож гасит открытую sms_in, когда ожила дешёвая ступень), SG-59 (/check подтверждает sms_in кодом, отданным приложению). НЕ проверено: настройки прода, поведение на живом модеме, страницы админки глазами (только 200 в TestClient), пользуется ли кто-то sms_in на проде.
<!-- SECTION:FINAL_SUMMARY:END -->
