# Н56. Привычка черновиком, отметка в пульте, дальнее напоминание

BACKLOG 130, 131, 242.

## Суть

- Тренер предлагает привычку черновиком (по образцу `propose_phase`): черновик + пункт очереди решений;
  принимает или отклоняет Влад — `coach decide done` и кнопками в пульте.
- В пульте — блок «Привычки»: отметка за день (да / нет / число) и черновики с «принять / отклонить».
- Черновик события без повтора — до 366 дней вперёд (проверка эффекта через недели и месяцы); повторы и план
  дня остаются в 14 днях.

## Как сейчас

- Привычка заводится только CLI `coach habit add`; у MCP — `get_habits`, `get_habit_log`; у таблицы `habit`
  нет статуса (миграция 0017).
- Очередь решений: `decisions.track(kind, ref_id, …)`, `coach decide done` знает `phase` и `workout`.
- Пульт привычек не показывает; `get_pult_day` их отдаёт (`mcp_server/pult.py`).
- `AHEAD_DAYS = 14` (`agenda/draft.py`) — для всех черновиков событий и плана дня (`agenda/day_plan.py`);
  причина лимита в документах не записана.

## Решения

- Р1. Привычку тренера принимает Влад двумя путями: `coach decide done <id>` (`--no` — отклонить) и кнопками
  «принять / отклонить» в пульте (Влад, 2026-12-08).
- Р2. Дальнее напоминание — разовое событие-черновик до 366 дней вперёд через `create_draft_event`; повторы и
  план дня — 14 дней, как было; в календарь — `coach event write` (Влад, 2026-12-08).
- Р3. BACKLOG 242 (отметка привычки в пульте) входит в Н56 — блок привычек нужен для кнопок Р1 (Влад,
  2026-12-08).
- Р4. Шаг сложный — раскладка `kaban-raskladchik` на простые шаги, коммит на каждый (Влад, 2026-12-08).
- Р5. Блок «Привычки» — вкладка «План», под «Планом дня» (Влад, 2026-12-08).
- Р6. Тексты карточки короткие: строка «Имя · да / нет / —[ · число единица]»; кнопки «да», «нет», «снять»
  (только при отметке); у привычки с единицей — поле числа с подписью единицы и кнопкой «да»; подзаголовок
  «Предлагает тренер:», кнопки «принять», «отклонить»; на будущем дне — строки текстом без кнопок; нет ни
  привычек, ни черновиков — карточки нет (Влад, 2026-12-08).

## Критерии готовности

1. MCP `propose_habit(name, unit?, reason?)` — привычка со статусом «черновик» и пункт очереди решений
   `kind=habit`; имя занято живой или черновой привычкой — ошибка.
2. Черновик не виден как живая привычка: нет в `coach habit list`, `habits_on`, сводке, отметке
   `coach habit done`; виден в `get_habits` с пометкой черновика и в очереди решений.
3. `coach decide done <id>` — привычка живая; `--no` — отклонена (не видна, имя свободно); `--drop` — как
   у фазы, нельзя.
4. Пульт: блок «Привычки» на выбранный день — живые с отметкой да / нет / число (с единицей), снять отметку;
   черновики с «принять / отклонить»; пункт очереди закрывается так же, как через `decide`.
5. `create_draft_event` без `repeat` принимает день начала до 366 дней вперёд; с `repeat` и `create_day_plan`
   — 14 дней, текст ошибки называет свой предел.
6. Тренер и справка: `coach.md`, `coach-help/habits.md`, `pult-marks.md` (или новый боковой файл),
   `calendar.md`, `decisions.md`; новое имя в `EXPECTED_TOOLS`; `tests/test_skills_help.py` зелёный.
7. Личные значения — нигде в репо; числа в тестах выдуманные.

## Простые шаги

Раскладка 2026-12-08. Каждый шаг — отдельный коммит; перед коммитом ворота `make check` → `check: OK` (фоном,
читать текст лога) и `git status` чист. Личных значений нет ни в одном шаге: числа в тестах выдуманные, с пометкой
(критерий 7 — у всех шагов, держит `make personal`). Строки Влада в `.claude/settings.json` в коммиты шагов не идут.

1. Н56.1 Схема: миграция `0046` — у `habit` колонка `status` (`active` по умолчанию, `draft`, `rejected`); таблица
   `decision_log` пересобрана с `kind = 'habit'` (образец пересборки — `0043_intake_med.sql`); `list_habits`,
   `get_habit`, `habits_on` отдают только `active` — файлы: `src/ai_coach/store/migrations/0046_habit_draft.sql`,
   `src/ai_coach/store/habits.py`, `tests/test_store_migration_0046.py`, `tests/test_cli_habit.py`,
   `tests/test_mcp_habits_today.py` — критерии: 2 (часть) — проверка: `uv run pytest tests/test_store_migration_0046.py
   tests/test_cli_habit.py tests/test_mcp_habits_today.py tests/test_mcp_pult.py tests/test_store_decisions.py` →
   зелёный; строка-черновик, вставленная в тесте, не видна в `coach habit list`, `habit done`, `habits_today`,
   `get_pult_day` — после: нет
2. Н56.2 MCP: инструмент `propose_habit(name, unit?, reason?)` по образцу `propose_phase`
   (`mcp_server/tools.py:474`) — привычка `draft` и `track(conn, "habit", …)` одной транзакцией, занятое имя —
   `ToolError`; `get_habits` — живые и черновики с полем `status`; `KINDS` решений, `stale_open` и `SETTLED` знают
   `habit`; текст инструкций сервера — файлы: `src/ai_coach/mcp_server/habits.py`, `mcp_server/server.py`,
   `mcp_server/decisions.py`, `src/ai_coach/decisions.py`, `store/decisions.py`, `store/habits.py`,
   `tests/test_mcp_habits.py`, `tests/test_mcp_no_push.py` (`EXPECTED_TOOLS`), `tests/test_mcp_decisions.py`,
   `tests/test_decisions.py` — критерии: 1, 2 — проверка: `uv run pytest tests/test_mcp_habits.py
   tests/test_mcp_no_push.py tests/test_mcp_decisions.py tests/test_decisions.py tests/test_store_decisions.py` →
   зелёный — после: 1
3. Н56.3 CLI: `coach decide done <id>` для `kind = habit` — без флага привычка `active`, `--no` — `rejected` и
   `deleted_at` (имя свободно), `--drop` — отказ, как у фазы (`cli/decide.py:93`) — файлы:
   `src/ai_coach/cli/decide.py`, `src/ai_coach/store/habits.py`, `tests/test_cli_decide.py` — критерии: 3 —
   проверка: `uv run pytest tests/test_cli_decide.py tests/test_cli_habit.py` → зелёный; после `--no` то же имя
   снова проходит `propose_habit` и `coach habit add` — после: 2
4. Н56.4 Пульт, сервер: в `/api/day` ключ `habits` (живые с отметкой дня и черновики), `POST /api/habit` —
   отметить да / нет / число, снять отметку, принять и отклонить черновик (через функции шага 3 и
   `decisions.settle`); образец — `web/intake.py` — файлы: `src/ai_coach/web/habits.py` (новый), `web/day.py`,
   `web/server.py`, `tests/test_web_habits.py` (новый), `tests/test_web_day.py`, `tests/test_web_server.py` —
   критерии: 4 (сервер) — проверка: `uv run pytest tests/test_web_habits.py tests/test_web_day.py
   tests/test_web_server.py` → зелёный; пункт очереди после «принять» в пульте — `yes`, после «отклонить» — `no` —
   после: 3
5. Н56.5 Пульт, экран: карточка «Привычки» — живые с кнопками да / нет, полем числа с единицей, снятием отметки;
   черновики с «принять / отклонить»; образец — `intake-pane.js` и `tests/web/marks-intake.test.mjs` — файлы:
   `src/ai_coach/web/static/habits-pane.js` (новый), `static/index.html`, `static/pult.js`, `static/pult.css`,
   `tests/web/habits.test.mjs` (новый) — критерии: 4 (экран) — проверка: `make player-test` → все тесты прошли;
   руками: `uv run coach web` на копии базы, отметка и «принять» видны после перезагрузки дня — после: 4
6. Н56.6 Лимит событий: в `validate_draft` для события без `repeat` день начала до 366 дней вперёд (новая
   константа рядом с `AHEAD_DAYS`), с `repeat` — 14; тексты ошибок называют свой предел, у `create_day_plan` —
   свой (`agenda/day_plan.py:150`); описание инструмента (`mcp_server/server.py:502`) и строка роли
   (`coach-agenda.md:9`) — файлы: `src/ai_coach/agenda/draft.py`, `agenda/day_plan.py`, `mcp_server/server.py`,
   `.claude/agents/coach-agenda.md`, `tests/test_agenda_service.py`, `tests/test_agenda_day_plan.py`,
   `tests/test_mcp_agenda.py` — критерии: 5 — проверка: `uv run pytest tests/test_agenda_service.py
   tests/test_agenda_day_plan.py tests/test_mcp_agenda.py tests/test_skills_agenda.py tests/test_cli_agenda.py` →
   зелёный; границы 366 / 367 и 14 / 15 дней — отдельными тестами — после: нет (ставится после 5 по порядку
   коммитов)
7. Н56.7 Тренер и справка: `coach.md` — `mcp__ai-coach__propose_habit` в `tools` и когда предлагать привычку;
   `coach-help/habits.md` — черновик, принятие, блок «Привычки» пульта; `pult-marks.md` — одна строка-ссылка на
   него; `calendar.md` — дальнее напоминание и `coach event list --to`; `decisions.md` — вид `habit` — файлы:
   `.claude/agents/coach.md`, `.claude/agents/coach-help/habits.md`, `pult-marks.md`, `calendar.md`,
   `decisions.md`, `tests/test_skills_help.py`, `tests/test_mcp_habits.py` — критерии: 6 — проверка:
   `uv run pytest tests/test_skills_help.py tests/test_skills_text.py tests/test_skills_decisions.py
   tests/test_skills_agenda.py tests/test_docs_personal.py` → зелёный; запас каждого тронутого файла до лимита
   не меньше 200 Б — после: 2, 5, 6

Н56.7 сделан: справка `habits.md` (карточка пульта), `pult-marks.md`, `calendar.md` (366 дней), `decisions.md`
(вид `habit`), строка «Что можно» в `coach.md`; 6 тестов в `tests/test_skills_help.py`; ворота `check: OK`.

Приёмка: ручную проверку Н56.5 Влад заменил автотестом (2026-12-08) — сквозной
`test_habit_scenario_survives_day_reload` (`tests/test_web_server.py`): живой сервер, отметка с числом, «принять»
черновика, перечитанный день, отметка принятой, пункт очереди `yes`; ворота `check: OK`.

### Развилки Владу

1. Где в пульте блок «Привычки»: (а) карточка на вкладке «План» под «Планом дня»; (б) карточка на вкладке
   «Состояние». Рекомендация — (а): BACKLOG 242 просит отметку «рядом с чек-ином», а чек-ины живут в плане дня.
   Нужна до шага Н56.5. Решено: (а) — Р5.

### Решено раскладчиком

- Статусы привычки — `active`, `draft`, `rejected`; отклонение ставит и `deleted_at`: имя освобождает уже
  существующий индекс `habit_name_alive` (`0017_practices_habits.sql:25`), он же не даёт занять имя черновика.
- Фильтр `status = 'active'` — в `store/habits.py`, не в общих `list_rows` / `get_row`
  (`store/sport_nutrition.py:12`, `:33`): ими пользуются протоколы и добавки.
- `decision_log.kind` закрыт `CHECK` (`0032_decision_log.sql:7`) — без пересборки таблицы `kind = 'habit'` не
  вставить; индексы `decision_log_object` и `decision_log_status` пересоздать в той же миграции.
- `get_habits` помечает черновик полем `status`; `habits_today` сводки и `get_pult_day` остаются только с живыми.
- Принятие в пульте и в CLI — одни функции хранилища; пункт очереди в пульте закрывает `decisions.settle`
  (`src/ai_coach/decisions.py:93`), в CLI — `close_decision`: статус и время одинаковые.
- Отметка в пульте — за выбранный день, сегодня и прошлые; будущий день — строки текстом, как у добавок
  (`web/intake.py:28`). Число — только у привычки с единицей, как в CLI (`cli/habits.py:42`).
- Черновики привычек в блоке пульта видны на любом выбранном дне: у черновика нет даты.
- Справка без нового файла: текст о блоке пульта — в `coach-help/habits.md` (запас большой), allow-строка не
  нужна. `pult-marks.md`, `calendar.md`, `coach-agenda.md` — запас до лимита меньше килобайта: правка короткая,
  запас после неё проверить (AGENTS.md, правило 200 Б).
- `coach event list` по умолчанию остаётся «до 14 дней вперёд»; дальний черновик виден с `--to` и в `get_agenda`
  (период до 92 дней), id тренер называет из ответа `create_draft_event`.
- Перенос разового события (`agenda/service.py:126` зовёт `validate_draft`) получает тот же предел 366 дней —
  следствие одной проверки, отдельной ветки нет.
- Записанное дальнее событие синк не снимает: `vanished` смотрит только события с днём начала в окне
  (`sync/coach_calendar.py:52`).
- Не проверено: какие тесты сверяют текст «до 14 вперёд» в `coach-agenda.md` и описании инструмента — сессия
  ищет grep в шаге Н56.6; точные имена тестовых файлов хранилища привычек — в репо есть `tests/test_cli_habit.py`,
  `tests/test_mcp_habits.py`, отдельного `test_store_habits.py` нет.

## Тестовые сценарии

По критериям 1–7, после раскладки — по простым шагам.

- Н56.1: `tests/test_store_migration_0046.py` (статус привычки, `kind='habit'`, перенос строк и индексов
  `decision_log`), черновик не виден в `coach habit list`, `habit done`, `habits_today`, `get_pult_day`; имя черновика
  занято для `habit add`. Отступление: код шага написан параллельно с тестами, красноту доеба проверила на HEAD
  в отдельном дереве (18 из 25 красные, 7 — регрессионные). Ворота `check: OK`; мутации `list_habits`, `get_habit`, `habits_on` — 43
  убиты, 5 выжили: регистр букв в тексте SQL (`habits_on` 3, 4, 6, 7, 9), эквивалентны — SQLite к регистру
  ключевых слов и имён не чувствителен.
- Коммит Н56.1: 13c980c.
- Н56.2: `tests/test_mcp_habits.py` (черновик и пункт одной транзакцией, занятое и пустое имя, причина в тексте
  пункта, ключи `get_habits`), `EXPECTED_TOOLS`, сверка очереди для `habit` (`test_decisions.py`,
  `test_mcp_decisions.py`). Правка теста доебы: `get_decisions` очередь не сверяет (ни для одного вида) — тест
  сначала зовёт сводку. В шаг взяты `coach.md` (tools, правило) и строка `coach-help/habits.md`: без них красные
  тесты справки (AGENTS.md). Убрана `list_habits` — без вызовов (vulture). Ворота `check: OK`; мутации — 16
  выживших добиты одним кругом доебы; осталось 3: ключи `UNIT`/`STATUS` (SQLite к регистру имён не чувствителен)
  и «XX» вокруг текста ошибки (тест ищет подстроку) — эквивалентны. Регистр SQL в `stale_open` — эквивалентен.
  Первый повтор мутаций умер молча (соседняя сессия, BACKLOG 244) — перезапуск.
- Коммит Н56.2: 6719831.
- Н56.3: `tests/test_cli_decide.py` — принять (active, пункт yes, видна в `habit list`), `--no` (rejected,
  `deleted_at`, пункт no, имя свободно для `habit add` и `propose_habit`), `--drop` — отказ без изменений, сбой
  закрытия пункта — откат; красные 6 из 7 (1 регрессионный). Код: `store/habits.py` `settle_draft`, ветка `habit`
  в `cli/decide.py`. Ворота `check: OK`; мутации `decide_done` — все убиты; `settle_draft` — 2 выживших (не
  черновик, текст ошибки) добиты одним кругом доебы, осталось 5 — регистр SQL, эквивалентны.
- Коммит Н56.3: 12dcbdb.
- Н56.4: `tests/test_web_habits.py` (вид блока, mark / unmark / accept / reject, отказы с точным текстом, метки
  времени), ключ `habits` в `test_web_day.py`, маршрут в `test_web_server.py`; красные 71 из 71. Код:
  `web/habits.py` (`habits_view`, `save_habit`), ключ в `day_view`, маршрут `/api/habit`. Решено без вопроса:
  форма запроса `{habit_id, action, date?, done?, amount?}`, ответ `{action}`; `unmark` без отметки — не ошибка.
  Мутации — 34 выживших (тексты отказов, метки времени) добиты одним кругом доебы, осталось 3 — регистр SQL,
  эквивалентны.
- Коммит Н56.4: 2e3a674.
- Н56.5: `tests/web/habits.test.mjs` (строки, кнопки да / нет / снять, поле числа с единицей, черновики, будущий
  день, тела запросов, отказы); красные 24 из 24. Код: `habits-pane.js` (`habitRows`, `habitsBlock`, `postHabit`),
  карточка `#habits-card` в `index.html`, `renderHabits` в `pult.js` (таймер не перерисовывает, пока идёт ввод
  числа), стили в `pult.css`. Решено без вопроса: у черновика с единицей — «Имя · единица». Ворота `check: OK`;
  мутаций нет — код только JS.
- Коммит Н56.5: fe74aeb.
- Н56.6: 12 новых тестов (границы 366 / 367 разового, 14 / 15 повтора, перенос 366 / 367, тексты ошибок,
  описание инструмента и `coach-agenda.md`), 3 старых поправлены по дате или тексту; `test_mcp_agenda.py`
  «слишком далеко» — 367 дней вместо 15. Код: `ONCE_AHEAD_DAYS = 366` в `agenda/draft.py`, предел по `repeat`;
  у `create_day_plan` текст «План дня — …». Решено без вопроса: тексты ошибок называют свой предел. Ворота
  `check: OK`; мутации `validate_draft` — 176 убито, выживших нет.
- Коммит Н56.6: c7a8b5b.

## Вне репо

- Allow-строки `Bash(uv run coach …)` шагу не нужны: новых команд CLI нет, `coach decide` уже разрешён
  (`.claude/settings.json:40`, `Bash(uv run coach decide:*)`); `coach event write` Влад выполняет сам. Новых
  файлов справки нет — строк `Bash(cat …)` тоже не нужно.
- После шага — перезапуск сессии `тренер`.

## Итог

Закрыты: BACKLOG 130, 131, 242. Коммиты 13c980c, 6719831, 12dcbdb, 2e3a674, fe74aeb, c7a8b5b, 0d1fcff,
7554f97.

Стоимость (`metrics.py`, 2026-12-08 08:23–14:53 UTC): 15.09 $ — сессия 10.15, кабан-доеба (8 запусков) 2.82,
кабан-раскладчик 2.13; работа сессии 194 мин.

Проблемы:

- Ручную проверку пульта (Н56.5) Влад на приёмке заменил автотестом: сквозной сценарий на живом сервере
  написан на готовом коде, красным его не видели.
- Доеба в 5 хэнд-бэках из 11 писал через Bash, хотя сообщал только Edit/Write; хуки 3 раза отказали доебе.

Решено без вопроса: формы запроса и ответа `/api/habit`, «Имя · единица» у черновика, тексты ошибок со своим
пределом — записи подшагов выше.
