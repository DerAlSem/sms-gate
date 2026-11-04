---
id: SG-48
title: 'tg_user alerts: account name instead of digits, honest cause'
status: Done
assignee:
  - '@master'
created_date: '2026-11-04T09:43:00Z'
updated_date: '2026-11-04T09:55:00Z'
labels: []
dependencies: []
priority: high
ordinal: 48000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Мотив — инцидент 04.11.2026: три часа DNS-деградации ушли владельцу как «Telegram refused the account 8788987307 … until the account is restored» (читается как бан), хотя это был наш DNS (TimeoutError) и наш лок SQLite-сессии (OperationalError: database is locked). Аккаунт показан цифрами, имя не показано.

Находки Dx (где живёт):
- app/verification/tg_user_carrier.py:231-232 — _alert зовётся на любом Outcome.UNAVAILABLE; текст один на всё: «Telegram refused the account … until the account is restored» (:311-329), ours=True — только про наш лимит messenger_limits.
- app/routing/tg_user.py:282-320 — классификатор уже различает: connect/resolve failures → UNAVAILABLE «{step} failed before anything was sent» (наша сторона/сеть), вендорские — через tg_errors (named). Т.е. разница ЕСТЬ в outcome/reason, её нет в тексте алерта.
- Юзернейма аккаунта в конфиге нет: аккаунт = телефон, файл {phone}.session (app/config.py, tg_session_dir). Username (@gmplus_support) знает только Telethon.
- Свежий пример вендор-отказа для сверки текста: 2026-11-03 PrivacyPremiumRequired → indeterminate.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Алерт о вендорном отказе (named из tg_errors) отличим от сетевого текстом: «Telegram отказал/ограничил аккаунт …»
- [x] #2 Аккаунт в алертах назван по имени (@username) с fallback на номер, когда имя неизвестно; имя не требует сети в момент аварии (кэш из get_me при коннекте)
- [x] #3 Дока capability verification-tg-user (doc-8) отражает оба текста и именование аккаунта
- [x] #4 Алерт о недоступности рунга (UNAVAILABLE: connect/resolve failed, в т.ч. локальные ошибки вроде database is locked) не обвиняет Telegram: формулировка вида «нет связи с Telegram / аккаунт не удалось спросить», коды идут рунгом ниже
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
author: zcode
created: 2026-11-04T09:55:00Z

---

Реализация 04.11: refused_by_vendor на Attempt (ставит tg_errors.outcome_for, единственное место где факт знаем); кэш @username в TelegramUserRoute из get_me при коннекте, account_display без сети; _alert — три текста (limit/vendor/unreachable), dedup на сыром аккаунте; дока doc-8 — новое требование про честную причину и именование. Тесты: outcomes +2, wrapper +2, rung +3. Прогон весь: 1568 passed.

---
<!-- COMMENTS:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Ждёт тебя: выкат на прод (пуш по SHA в deploy-remote/master, как обычно). Сделано: три честных текста алерта tg_user — наш лимит / вендор / недоступность; имя аккаунта @username из кэша get_me с fallback на номер; refused_by_vendor на Attempt (tg_errors ставит, доктрина «не матчить по reason»); дока doc-8 — требование о честной причине и именовании. Тесты +7, весь прогон 1568 passed. Найдено: других мест с текстом «Telegram refused the account» в app/ нет.
<!-- SECTION:FINAL_SUMMARY:END -->
