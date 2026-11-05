---
id: SG-52
title: 'Контракт входа GM+: только sms_out и flash_call, Telegram закрыт приложению'
status: In Progress
assignee:
  - '@task/gmp-login-contract'
created_date: '2026-11-05T12:37:00Z'
updated_date: '2026-11-05T12:38:00Z'
labels:
  - contract
dependencies: []
priority: high
ordinal: 52000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Решение владельца 05.11.2026 (родитель GM-560.12 в gmb_v2). Шлюз несёт код GM+ только по sms_out и flash_call; tg_user и tg_gateway закрываются приложению настройкой verification_denied_routes. Код настройки по умолчанию ничего не закрывает, поэтому выкат кода безопасен; включение — шаг владельца вместе с переносом TG-сессии.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 verification_denied_routes пуста по умолчанию и ничего не меняет
- [x] #2 Закрытая приложению ступень не предлагается в POST /verifications и не выбирается (route_not_offered)
- [x] #3 Лестница не спускается к закрытой ступени по правилу оператора; выбранная остаётся
- [x] #4 Контракт docs/contracts/gmp-verification.md ревизии 2: правило выбора, подсказки, предусловия
<!-- AC:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Ждёт владельца: (1) выкат кода (ship-sms-gate) — безопасен, настройка пуста; (2) ОДНИМ действием вместе: verification_denied_routes={"gmp_app":["tg_user","tg_gateway"]} в админке + перенос TG-сессии в GM+. НЕ проверено: живой прогон на хосте; flash_call на хосте (баланс uCaller, may_spend gmp_app) — по коду и задачам SG-42/43 звонки ходили в бою, но актуальный счёт не читал. Сделано: app/verification/app_routes.py, проводка в реестр предложения и в обход лестницы, тесты (1683 зелёные), контракт ревизии 2, дока doc-8.
<!-- SECTION:FINAL_SUMMARY:END -->
