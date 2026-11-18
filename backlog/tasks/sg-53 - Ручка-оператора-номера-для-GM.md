---
id: SG-53
title: Ручка оператора номера для GM+
status: Done
assignee:
  - '@task/operator-lookup-endpoint'
created_date: '2026-11-18T09:07:00Z'
updated_date: '2026-11-18T09:12:00Z'
labels: []
dependencies: []
ordinal: 53000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
GM+ (задача GM-743) при отправке ссылки на оплату должна заранее предупредить кассира, что на МегаФон текст не уходит: /sms/send на МегаФон идёт в flash_call, а он не несёт произвольный текст (SG-6.1, SG-52). Оператор известен шлюзу из кэша number_operators (voxlink, учитывает MNP); своего запроса и кэша у GM+ не будет (решение владельца 18.11.2026). Наружу ручки по номеру нет. Не подпадает под отложку до 05.12.2026: владелец просил сделать оперативно.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 GET /numbers/{phone}/operator под bearer-токеном приложения отдаёт оператора из кэша number_operators и признак sms_text, посчитанный по правилу маршрута шлюза, без имён операторов в коде
- [x] #2 Ответ не ждёт voxlink: нет кэша или оператор в строке пуст — known=false, оператор null, и запускается фоновый поиск, чтобы следующий запрос получил ответ
- [x] #3 Номер не +7 (валидный иностранный) — known=false, не ошибка; нераспознаваемая строка — 422
- [x] #4 Неверный токен — 401, без заголовка — 403, как у остальных ручек
- [x] #5 Тесты: кэш есть / кэша нет / оператор пуст / не +7 / МегаФон (sms_text=false)
- [x] #6 Контракт для GM+ записан в docs/contracts/operator-lookup.md; дока capability обновлена
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Ручка читает кэш и не ждёт voxlink; фон — _spawn_lookup. 2. sms_text = sms_out in route_for(оператор), без имён операторов. 3. Тесты tests/test_number_operator_door.py. 4. Контракт docs/contracts/operator-lookup.md, дока doc-12.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Решение: без ожидания voxlink; первый запрос по новому номеру честно отвечает known=false и запускает поиск, GM+ спрашивает при открытии диалога. Признак для GM+ — sms_text по правилу, а не megafon по имени: правило не знает имён и меняется конфигом. Полный набор 1693 passed (pytest, sqlite in-memory, TestClient на голом роутере).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
**Ждёт тебя:** выкат на боевой хост (ручка новая, миграций нет) — только по твоему слову; контракт одной строкой передать сессии gmb_v2 для GM-743. **Сделано:** GET /numbers/{phone}/operator — из кэша number_operators, не ждёт voxlink, нет ответа → known=false + фоновый поиск; sms_text считается по правилу маршрута (МегаФон → false); не +7 → known=false; мусор → 422; токен как у других ручек. Тесты tests/test_number_operator_door.py (10), полный набор 1693 passed локально. Контракт docs/contracts/operator-lookup.md, дока doc-12. **Найдено:** без заголовка Authorization шлюз отвечает 403, а не 401 (HTTPBearer) — в контракте записано как есть; code-review отдельно не гонялся, дифф ~60 строк. Против живого voxlink и на ВДС не проверялось.
<!-- SECTION:FINAL_SUMMARY:END -->
