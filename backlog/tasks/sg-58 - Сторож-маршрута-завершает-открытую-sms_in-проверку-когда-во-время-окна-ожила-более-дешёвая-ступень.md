---
id: SG-58
title: >-
  Сторож маршрута завершает открытую sms_in-проверку, когда во время окна ожила
  более дешёвая ступень
status: Done
assignee:
  - '@task/sms-in-sweep'
created_date: '2026-11-28T12:30:02Z'
updated_date: '2026-11-28T13:13:27Z'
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
- [x] #1 Открытая sms_in-проверка не завершается, пока приём SMS жив и задан номер шлюза, даже если ожила более дешёвая ступень
- [x] #2 Она по-прежнему завершается с названной причиной, когда приём SMS пропал
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Тест: при живом приёме и передающем порте открытая sms_in не завершается; при пропавшем приёме или пустом номере завершается. 2. Registry.holds(route, phone) спрашивает только эту ступень, сторож зовёт его. 3. doc-17: снять «Known gap», добавить сценарий.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Ждёт тебя: выкат — по твоему слову.

Сделано: сторож спрашивает только предусловие выбранной ступени (Registry.holds), а не предложение целиком; открытая sms_in-проверка переживает возврат более дешёвой ступени и по-прежнему завершается с причиной без приёма или без номера шлюза. 1636 passed, тест с живым передающим портом сперва краснел.

Найдено: ничего сверх задачи. Поведение на живом модеме не проверено.
<!-- SECTION:FINAL_SUMMARY:END -->
