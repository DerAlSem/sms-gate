---
id: SG-54
title: tg_gateway ходит к вендору мимо реле — на резервном канале рунг мёртв
status: Backlog
assignee: []
created_date: '2026-11-28T10:41:25Z'
due_date: '2026-12-05'
labels:
  - bug
dependencies: []
ordinal: 54000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Хвост SG-2 и SG-6 (пункт 1.12 заявки route-sends-by-operator). app/verification/tg_gateway.py:72 держит BASE_URL = https://gatewayapi.telegram.org константой. На резервном канале этот адрес не отвечает (замер 18.09, таймаут 15 с). Релея на edge клаузу /gatewayapi/ уже несёт и проверена продом 09.10; poll и алерты берут адрес из alert_relay_base.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 На настроенном alert_relay_base запрос рунга tg_gateway идёт сначала через реле, при отказе реле — напрямую
- [ ] #2 Отклонение, названное в доке outbound-reachability, из неё убрано
<!-- AC:END -->
