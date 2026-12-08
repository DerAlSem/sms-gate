---
id: SG-61
title: nginx на edge не падает целиком, когда не разрешается имя Telegram
status: Done
assignee:
  - '@worktree-nginx-tg-resolve'
created_date: '2026-12-08T04:50:54Z'
updated_date: '2026-12-08T06:21:14Z'
labels: []
dependencies: []
type: bug
ordinal: 61000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
08.12.2026 06:03 МСК unattended-upgrade перезапустил nginx одновременно с systemd-resolved: имя api.telegram.org в proxy_pass релея не разрешилось, nginx -t упал, юнит остался failed до ручного старта в 07:45. Лежали все сайты хоста (gmplus.ru, demo, mprz.ru и др.), а не только релей. Конфиг релея живёт в deploy/nginx/edge-alert-relay.conf (копия с подставными адресами, на сервер ставится руками).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 nginx -t и старт nginx проходят, когда имена Telegram не разрешаются
- [x] #2 Релей разрешает имена Telegram во время запроса; пути и параметры доходят до вендора так же, как раньше, префикс /gatewayapi/ срезается
- [x] #3 Юнит nginx после неудачного старта (включая падение ExecStartPre) поднимается сам и не исчерпывает лимит запусков
- [x] #4 Описана по факту сшивка: релей на edge в доке capability
- [x] #5 Конфиг и drop-in применены владельцем на сервере, релей с дома отвечает
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Релей: resolver 127.0.0.53 + имя в переменной; для /gatewayapi/ префикс срезает rewrite ... break
2. Drop-in nginx.service.d/restart.conf: Restart=on-failure, RestartSec, StartLimitIntervalSec=0
3. Проверка в контейнере Ubuntu с systemd: старый и новый конфиг против заглушки вендора, неразрешимые имена, перезапуск после сбоя ExecStartPre
4. Применяет владелец
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
08.12 МСК. Проверено в локальном контейнере Ubuntu 26.04 с systemd, nginx 1.28.3 как на сервере, без сети: старый конфиг при неразрешимом имени даёт [emerg] и failed, новый стартует; запросы к заглушке вендора у старого и нового идентичны (11 путей, POST с Authorization, 403 чужому); без drop-in юнит после падения ExecStartPre остаётся failed, с drop-in перезапускается (7+ раз) и поднимается сам после починки; systemctl stop остаётся остановленным.
Сервер: боевой tg-relay отличается от репо адресами и комментариями; других имён в proxy_pass на хосте нет; v4 и v6 до обоих вендоров отвечают.
Сторожа 08.12 сработали: reachability-check на mprz (06:05) и relay-probe дома (06:09), ошибок отправки в журналах нет, спул пуст. Сторожа самого gmplus.ru не найдено.
Готовые для сервера файлы: ~/.claude/tmp/sg61/ (tg-relay.new с боевыми адресами, restart.conf, upload.sh). Ждёт владельца: AC5.

Ревью (low): предложен ipv6=off; отклонено — с mprz оба вендора по v6 отвечают (3/3), старый конфиг тоже брал оба семейства. Без push: ветка worktree-nginx-tg-resolve.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Ждёт тебя: проверить чат алертов (08.12 06:05 и 06:09 МСК) и решить, нужен ли сторож gmplus.ru с домашнего сервера. НЕ проверено: старт nginx на mprz при мёртвом резолвере — проверен только в локальном контейнере.
Сделано: релей разрешает имена Telegram при запросе; drop-in restart.conf перезапускает nginx после сбоя. Применено на mprz 08.12 09:20 МСК; из дома Bot API отвечает 401 вендора, /gatewayapi/ — ACCESS_TOKEN_REQUIRED.
Найдено: оба сторожа отказ увидели, но gmplus.ru в их сообщениях не назван.
<!-- SECTION:FINAL_SUMMARY:END -->
