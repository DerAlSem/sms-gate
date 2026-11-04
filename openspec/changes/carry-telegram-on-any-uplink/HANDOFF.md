ветка: worktree-carry-tg-uplink
имя: Q·катим-SG-2

# SG-2 carry-telegram-on-any-uplink — выкат и закрытие

Слово владельца «катим все» получено 09.10 в сессии-родителе. Всё состояние и история
доказательств — в задаче Backlog.md: `backlog task view SG-2` (замок сейчас держит
родительская сессия `carry-tg-uplink` — перехвати: `bl-lock.sh drop SG-2` затем
`bl-lock.sh take SG-2 <твоё-имя>`).

## Что уже сделано и доказано продом

- Релея на edge (mprz.ru) несёт ОБЕ клаузы, выкачена и reload прошла 09.10:
  Bot → 401 от вендора; `/gatewayapi/` → HTTP 200 с конвертом `{"ok":false,...}`
  (статус у Gateway API — не контракт). Откат: `~/tg-relay.bak` на mprz.
- Дом: `alert_relay_base=http://10.67.67.1` вписан в админку; в `/opt/sms-gate/.env`
  все три ALERT_*-ключа. Тестовый алерт дошёл владельцу.
- 1.1–1.4, 2.4, 6.3 — закрыты, записи в задаче. Сюит: 1584 passed (venv в ворктри,
  см. память sms-gate-local-test-run). Ревью диффа пройдено.

## Что делать (порядок)

1. **Приземлить ветку** в master по канону `_ship.md` (параллельный репо: мастер в
   главном дереве мог уйти вперёд — мержь аккуратно, конфликтов с живыми ворктри
   по этим файлам не ожидается).
2. **Выкат** — только скиллом `ship-sms-gate` (полёт целиком: предполёт, dry-run
   миграций — миграций БД в ветке нет, только код и юниты, бэкап, промоушен по SHA,
   смоук).
3. **После выката на derserver**: создать `/etc/relay-probe.env` со строкой
   `RELAY_ADDR=http://10.67.67.1` (chmod 600), затем
   `systemctl enable --now relay-probe.timer` (юниты ставит install-units.sh;
   env-файл в юните опциональный — без него скрипт откажется сам, exit 2).
   Проверить: `systemctl start relay-probe` → exit 0 (401 от вендора).
4. **Смоук кодовой части**: сервис поднялся, Telegram poll loop жив (журнал
   sms-gate), алерт-цепочка не тронута (тест уже прошёл).
5. **Закрыть задачу по docflow**: дока capability `backlog/docs/capabilities/outbound-reachability.md`
   (требования из `specs/outbound-reachability/spec.md` как ставшие истиной; отклонение
   tg_gateway.BASE_URL — обязательство route-sends-by-operator по исправленному 1.12),
   затем `bl-done.sh SG-2` с final-summary. Коммит: задача+дока+код вместе.
6. **Жатва ворктри**: `rm -rf venv` (не в git), `git worktree remove … && git branch -d …`
   из главного дерева после приземления.

Опасности: push в deploy-remote — это сам выкат (слово владельца есть, выше); mprz
руками не трогать — конфиг там уже выкачен; `~/tg-relay.new` в /tmp на mprz можно убрать.
