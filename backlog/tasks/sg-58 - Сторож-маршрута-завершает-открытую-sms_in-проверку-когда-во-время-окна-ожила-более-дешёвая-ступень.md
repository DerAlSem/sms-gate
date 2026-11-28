---
id: SG-58
title: >-
  Сторож маршрута завершает открытую sms_in-проверку, когда во время окна ожила
  более дешёвая ступень
status: To Do
assignee: []
created_date: '2026-11-28T12:30:02Z'
labels: []
dependencies: []
priority: medium
type: bug
ordinal: 58000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Найдено при вырезе голоса (SG-57), дефект был и до него. _end_verifications_whose_route_died перепроверяет ступень через Registry.offer(phone) без without, а offer выбрасывает sms_in, если раньше него в очереди доказала себя любая ступень. sms_in и выбрать можно только когда дешевле нечего, поэтому стоит модему снова начать передавать (или появиться ключу uCaller/Telegram) — открытая проверка завершается с причиной «the sms_in route lost the precondition», хотя приём SMS жив и абонент ещё набирает код.

Воспроизведение: открыть sms_in при can_transmit=False, вернуть can_transmit=True, прогнать verification_step. Тест test_a_verification_whose_route_still_holds_is_left_alone держит передающий порт лежащим именно из-за этого — снять оговорку вместе с правкой.

Вне критериев SG-57 (там «sms_in работает как прежде»), поэтому не чинилось.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Открытая sms_in-проверка не завершается, пока приём SMS жив и задан номер шлюза, даже если ожила более дешёвая ступень
- [ ] #2 Она по-прежнему завершается с названной причиной, когда приём SMS пропал
<!-- AC:END -->
