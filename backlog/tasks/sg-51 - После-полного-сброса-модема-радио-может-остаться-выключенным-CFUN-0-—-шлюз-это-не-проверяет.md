---
id: SG-51
title: >-
  После полного сброса модема радио может остаться выключенным (CFUN 0) — шлюз
  это не проверяет
status: To Do
assignee: []
created_date: '2026-11-05T11:48:00Z'
labels:
  - modem
dependencies: []
ordinal: 51000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
05.11.2026 (SG-27): после AT+CFUN=1,1 модем дважды загрузился с +CFUN: 0 (радио выключено, CEREG 0,0, No Service) и сидел так, пока AT+CFUN=1 не включил его; наблюдалось при ims_enable=0 и 1. Шлюз вышел бы сам мягким восстановлением (CFUN=4→1, at_commands.py:727), но это через тревогу сторожа, а не явной проверкой. Проверить: ставит ли код CFUN=1 после reset (at_commands.py:741), читает ли здоровье AT+CFUN?; если нет — читать CFUN в health_snapshot и включать радио. Причину CFUN 0 при загрузке не знаем. Улики: заметки SG-27 за 05.11.
<!-- SECTION:DESCRIPTION:END -->
