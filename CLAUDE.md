
<!-- BACKLOG.MD GUIDELINES START -->
<!-- backlog.md-instructions-version: 2.0.0 -->
## Backlog.md

This project uses Backlog.md for tasks (plans, acceptance criteria, Q&A), drafts, milestones, docs and project decisions.

- `backlog agent-instructions` — Start here for Backlog work.
- `backlog <command> --help` — Commands and options (record changes via CLI only).
<!-- BACKLOG.MD GUIDELINES END -->

## sms-gate

Задачи этого репо ведутся через docflow; openspec выведен из обращения
25.09.2026. Как устроено — `backlog/docs/capabilities/`; строки отложки
`.claude/waiting` переехали задачами в колонку Backlog.

Каталога `openspec/` больше нет: последняя заявка (SG-4, мессенджеры) снята
владельцем 28.11.2026. Захват контракта Telegram, на который опирается
ступень `tg_user`, — в `tests/fixtures/tg-user/`.

Стек, гочи и выкат — `AGENTS.md` (FastAPI + SQLite + AT-модем, systemd на
одном хосте); выкат только через скилл `ship-sms-gate`.

**Репозиторий работается параллельно:** живые ворктри в `.claude/worktrees/`
(мессенджеры, телеграм-рунг, обратный код) — ворктри до
первой правки.

**Автономно нельзя:** push в `deploy-remote` — это выкат на боевой хост с
живым трафиком; любые действия на ВДС — только по слову владельца.
