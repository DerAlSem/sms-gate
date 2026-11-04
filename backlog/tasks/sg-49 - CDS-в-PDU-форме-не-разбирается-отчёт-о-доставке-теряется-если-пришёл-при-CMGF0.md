---
id: SG-49
title: >-
  +CDS в PDU-форме не разбирается: отчёт о доставке теряется, если пришёл при
  CMGF=0
status: Done
assignee:
  - '@worktree-cds-pdu-report'
created_date: '2026-11-04T18:20:00Z'
updated_date: '2026-11-04T18:25:00Z'
labels:
  - bug
dependencies: []
priority: high
ordinal: 49000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
04.11.2026 в проде ERROR app.modem.manager: Could not parse a +CDS line: '+CDS: 25'. Это отчёт о доставке в PDU-режиме: +CDS: <длина>, PDU отдельной следующей строкой. CMGF — глобальная настройка модема; отправка/чтение SMS переключают её в 0 (at_commands.py send_sms_pdu, read_sms, list_all_sms), порт URC слушается отдельно, поэтому отчёт, пришедший в окне CMGF=0, выходит в PDU-форме. parse_cds знает только текстовую форму (parser.py _CDS_PATTERN); строка пишется в реестр как unparsable, следующая строка с PDU-hex падает в 'Unhandled URC'. Итог: отчёт о доставке по сообщению потерян. НЕ проверено на проде: что в реестре лежит именно такая запись и что следом PDU.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Reader loop склеивает '+CDS: <len>' и следующую строку с PDU-hex в одно событие; PDU-строка не уходит в 'Unhandled URC'
- [x] #2 Декодер SMS-STATUS-REPORT достаёт из PDU mr, получателя, scts, dt и st; получается тот же DeliveryReport, что у текстовой формы
- [x] #3 PDU-отчёт проходит ту же атрибуцию и запись в реестр, что текстовый (тест end-to-end по образцу tests/test_cds_attribution.py)
- [x] #4 Если после '+CDS: <len>' PDU не пришёл или не разбирается — запись unparsable и ERROR сохраняются, чтение не зависает
- [x] #5 Тест с реальным образцом PDU-отчёта (сняты с модема EP06 или по спецификации 3GPP TS 23.040, источник указан в тесте)
<!-- AC:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Ждёт тебя: выкат (ship-sms-gate) — по твоему слову. НЕ проверено: на проде запись unparsable с '+CDS: 25' и PDU следом; образец PDU собран вручную по 3GPP TS 23.040 (захвата с EP06 нет), длина в заголовке не сверяется — прошивки расходятся в том, считают ли SMSC-префикс. Сделано: decode_status_report (pdu.py), parse_cds_pdu (parser.py), склейка двух строк в reader_loop с ожиданием 5 с, сброс в unparsable+ERROR при потере PDU/втором заголовке/обрыве линка; посторонний URC между строками не теряет отчёт; дока outbound-send; 1581 тест зелёный. Найдено: три декодера SCTS (pdu, parser, новый) — не сведены.
<!-- SECTION:FINAL_SUMMARY:END -->
