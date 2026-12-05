# Н30. Замер решений: исполнение по времени решения, сверка очереди, виды пунктов

BACKLOG 77, 78, 79. Находки папы Н29 — [plan-n29.md](plan-n29.md), «Развилки и риски», «Побочные находки».

## Суть

- 77: в `get_decisions` — счёт исполнения событий календаря тренера по части дня, когда событие легло в календарь
  (`coach_events.written_at`), против отметок «сделал / пропустил» (`done_log`).
- 78: открытый пункт очереди, чей объект уже не черновик, закрывается сам при чтении очереди.
- 79: `stats` очереди делится и по видам пунктов (`text`, `workout`, `phase`).

## Прочитано

- `src/ai_coach/decisions.py` (`day_part`, `pending`, `decision_stats`, `track`, `settle`).
- `src/ai_coach/store/decisions.py`, `cli/decide.py`, `mcp_server/decisions.py`, `mcp_server/server.py:331`
  (описание `get_decisions`), `mcp_server/snapshot.py:243` (очередь в сводке), `server.py:573` (`bind`: соединение на
  вызов, коммит — в функции инструмента).
- `store/agenda.py:28` `list_done_events`; миграции `0029_event_marks.sql`, `0032_decision_log.sql`,
  `0028_coach_events_repeat.sql`.
- `plan/service.py:29, :58` (`approve` → `yes`, `cancel` → `no`), `mcp_server/tools.py:420, :470` (`track`,
  `dropped` при отмене черновика тренером).
- Живая база (только счёт): очередь — 5 пунктов, все `workout`, расхождений 0; событий `written` — 375; отметок
  `done_log` — 64 за 22 дня.
- Тексты: `coach-week.md` 5532 из 6144 Б, `coach-decisions.md` 4280 из 6144, `coach-help/decisions.md` 5572 из 8192.

## Решения

- Р1 (Влад, 2026-12-05): 77 — кодом в `get_decisions`, не разовым спайком.
- Р2 (Влад, 2026-12-05): 78 — расхождение закрывается само при чтении очереди.
- решено без вопроса: 79 — ключ `stats_by_kind` рядом с `stats`, те же счётчики; `stats` не меняется (обзор недели
  читает его как есть).
- решено без вопроса: 78 — объект `approved` или `pushed` → `yes`; `cancelled` → `dropped` (кто отменил, не известно);
  фаза `accepted` → `yes`, `rejected` → `no`; `decided_at` — время сверки. Объекта нет (удалён руками) — `dropped`.
- решено без вопроса: 78 — сверка в `pending()` (сводка) и в `coach decide list`; MCP-сводка коммитит сверку сама.
  Вне сводки и списка (`get_decisions`) — только чтение.
- решено без вопроса: 77 — часть дня — по `written_at` (момент «да» событию); счёт — по отметкам `done_log` с датой в
  периоде, у повтора каждая отметка отдельно: `events_stats` = {morning|day|evening: {marked, done, missed}}.
  События без `written_at` (черновики, снятые до записи) не входят.

## Файлы

- `src/ai_coach/store/decisions.py` — `stale_open(conn)`: открытые `workout`/`phase` с объектом не в черновике.
- `src/ai_coach/decisions.py` — `reconcile(conn) -> int`, вызов в `pending()`; `stats_by_kind`.
- `src/ai_coach/store/agenda.py` — в `list_done_events` поле `written_at` (или своя выборка).
- `src/ai_coach/mcp_server/decisions.py` — `stats_by_kind`, `events_stats`.
- `src/ai_coach/mcp_server/snapshot.py` — коммит после `pending()`.
- `src/ai_coach/cli/decide.py` — `list` сверяет перед показом.
- `src/ai_coach/mcp_server/server.py` — описания `get_decisions` и инструкция сервера (сводка закрывает пункты).
- Тексты: `coach-week.md` (строка «Решения»: события по части дня), `coach-help/decisions.md`.
- Справка: `coach-help/decisions.md` — новые ключи и самозакрытие; `tests/test_skills_help.py` зелёный.

## Тестовые сценарии

Числа выдуманные.

1. `reconcile`: пункт `workout` open, тренировка `pushed` → `yes`, `decided_at` задан; `approved` → `yes`.
2. `reconcile`: тренировка `cancelled` → `dropped`; тренировка удалена → `dropped`.
3. `reconcile`: фаза `accepted` → `yes`, `rejected` → `no`; `proposed` и `draft` — пункт не трогается.
4. `reconcile`: пункты `text` не трогаются; уже закрытый пункт не меняется; возвращает число закрытых.
5. `pending()` после сверки не показывает закрытый пункт; сводка `get_morning_snapshot` сохраняет закрытие в базе
   (второе открытие соединения видит `yes`).
6. `coach decide list` — расходящийся пункт не печатается, в базе закрыт.
7. `stats_by_kind`: два `workout` yes и `text` no в разные части дня → счётчики по видам; открытые пропущены;
   `stats` прежний.
8. `events_stats`: событие с `written_at` утром, две отметки (done 1, done 0) → morning marked 2, done 1, missed 1;
   событие без `written_at` не считается; отметка вне периода не считается; `written_at` вечером после полуночи —
   evening.
9. `get_decisions` — ключи `stats`, `stats_by_kind`, `events_stats` есть и при пустом периоде (нули).
10. Тексты: лимиты `coach-week.md`, справки — зелёные; в описании `get_decisions` названы новые ключи.

## Ворота и мутации

- `! make check` (Влад, не фоном — handoff «Открытые вопросы»).
- `make mutate MOD='ai_coach.decisions.x_reconcile* ai_coach.mcp_server.decisions.x_*'`.

## Риски

- Сводка — инструмент чтения — теперь пишет закрытие пункта; инструкция сервера и README правятся, иначе слова
  «пишет только черновики» станут неточными.
- `events_stats` смешивает события разных видов (практика, еда, тренировка) — деление по `kind` не делаем, строки
  есть в `get_done_log`.
- Отметок мало (64 за 22 дня) — обзор держит прежний порог 10 на часть дня.

похоже на сложный: нет.

## Правки по ревью

- `reconcile`: `decided_at` — `pushed_at` тренировки или `accepted_at` фазы, иначе время сверки (часть дня решения
  не сдвигается на утро сводки); тесты `test_reconcile_takes_decided_at_from_*`.
- `get_done_log` не отдаёт `written_at`: замер читает отдельную выборку `store/agenda.py` `done_marks_written`.

## Коммит

Ворота `make check` зелёные (8335 тестов, покрытие 98 %); mutmut по `reconcile`, `events_stats`, `decisions` —
124 мутанта, 123 убиты, выживший `events_stats` № 27 (`+= 1` → `= 1`) убит тестом доебы
`test_events_stats_sums_several_marks_of_same_outcome` (`make mutate-one`, код 1). Сообщение: «Н30: сверка очереди
решений, stats_by_kind, events_stats — docs/plan-n30.md (BACKLOG 77, 78, 79)».

## Итог

- Закрыто: BACKLOG 77, 78, 79 — карточки в `docs/done/`. Коммит кода d79cfb4.
- Стоимость по `metrics.py` (срез 16:26–18:52 UTC): 4,51 $ — сессия 3,60, ревью 0,46, доеба × 2 0,45; время
  работы 19 мин, весь шаг ≈ 2 ч 20 мин, из них ≈ 1 ч 50 мин — mutmut в режиме «долго».
- Размер: 15 файлов, +493 −15. Ворота — `make check` OK, покрытие 98 % (до шага не мерили).
- Решено без вопроса: 4 (см. «Решения»). Окон: 2.
- Приёмка: на живой базе `get_decisions` — `events_stats` учёл все отметки `done_log`, `decide list` без
  расхождений; Влад в сессии `тренер` — «всё хорошо» (2026-12-06).
- Проблемы: `make mutate-one` гоняет тесты из `mutants/` прошлого прогона — новый тест доебы туда пришлось
  скопировать руками; mutmut собирал статистику около часа (2 воркера); первый монитор ловил mutmut ai-dm по
  `pgrep -f "mutmut run"`.

## Справка

- `coach-help/decisions.md` — `stats_by_kind`, `events_stats`, самозакрытие пунктов.
