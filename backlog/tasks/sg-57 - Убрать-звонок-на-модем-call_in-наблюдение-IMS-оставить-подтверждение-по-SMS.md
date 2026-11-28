---
id: SG-57
title: >-
  Убрать звонок на модем (call_in, наблюдение IMS), оставить подтверждение по
  SMS
status: In Progress
assignee:
  - '@task/drop-voice'
created_date: '2026-11-28T12:21:33Z'
updated_date: '2026-11-28T12:24:17Z'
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
- [ ] #1 Рунга call_in нет ни в очереди, ни в настройках, ни в ответах API; сохранённые на хосте значения настроек и старые строки базы с call_in не ломают старт, админку и выбор рунга
- [ ] #2 Шлюз не наблюдает IMS: нет алертов voice_route, ряда IMS на странице модема, подписки на номер звонящего и разбора RING/+CLIP; на модем при этом ничего не пишется
- [ ] #3 Таблица inbound_calls и её строки сохранены, разрушающей миграции нет
- [ ] #4 Скрипты deploy/ims-*.py удалены, docs/modem.md не предлагает включать IMS
- [ ] #5 Подтверждение по sms_in, приём и хранение входящих SMS, вебхуки приложениям, flash_call и sms_out работают как прежде, под тестами
- [ ] #6 Сторож маршрута и doc-17 описывают только sms_in; тест сужения обновлён и краснеет на поломке
- [ ] #7 doc-17 описывает по факту кода подтверждение по sms_in, выбор рунга и проверку его готовности; дока voice-route в архиве
- [ ] #8 SG-7 и SG-10 закрыты с итогом; каталог openspec/changes/verify-by-inbound-contact удалён, тесты от него не зависят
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
