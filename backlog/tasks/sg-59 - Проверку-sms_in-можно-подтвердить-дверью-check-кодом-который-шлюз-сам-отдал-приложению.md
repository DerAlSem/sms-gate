---
id: SG-59
title: >-
  Проверку sms_in можно подтвердить дверью /check кодом, который шлюз сам отдал
  приложению
status: In Progress
assignee:
  - '@task/proof-age'
created_date: '2026-11-28T12:30:02Z'
updated_date: '2026-11-28T13:01:30Z'
labels: []
dependencies: []
priority: high
type: bug
ordinal: 59000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Найдено при вырезе голоса (SG-57), дефект был и до него. На sms_in выбор ступени возвращает приложению код, чтобы показать абоненту. queries.check_verification не смотрит на route: POST /verifications/{id}/check с этим кодом подтверждает проверку (method=check) без единого события от проверяемого номера. Прогнано 28.11 на :memory: — ответ confirmed.

Риск зависит от приложения: если у него одно поле ввода кода, ведущее в /check, то человек, введший чужой номер, читает код на своём экране и подтверждает чужой номер. Использует ли это кто-то из приложений — не проверено.

Отказывать ли дверью, или считать это ответственностью приложения и описать в контракте — решение владельца (публичный контракт).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Владелец решил: /check на sms_in отказывает или контракт прямо запрещает приложению это делать
- [ ] #2 Решение описано в doc-17 и docs/verification-api.md и, если это отказ, под тестом
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
28.11, взята в работу. EN-контракт уже запрещает: «On sms_in … you never call this door»; RU перечисляет для /check только tg_gateway, flash_call, sms_out. Предложено: дверь отвечает 422 not_checkable, попытка не тратится, статус остаётся pending; ждёт решения владельца (AC 1). Пользуется ли этим приложение на проде — не проверено.
<!-- SECTION:NOTES:END -->
