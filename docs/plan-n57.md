# Н57. Раздражение, волна 2: практика на якоре, циклический вздох, до/после

BACKLOG 142, 143, 144. Волна 1 — [plan-n53.md](plan-n53.md).

## Суть

- Старая привычка «Практика стресса» заменяется новой: 1–2 минуты дыхания на якоре «после обеда», со связью на
  конкретную практику справочника (BACKLOG 142).
- В справочнике — новая практика «циклический вздох»; у 4-7-8 «когда применять» остаётся только «перед сном»; для
  этого появляется команда `coach practice edit` (BACKLOG 143).
- При отметке практики — две цифры раздражения 0–10, до и после: у пункта «практика» в пульте и при отметке
  привычки (пульт и `coach habit done`); в недельном обзоре — средняя разница (BACKLOG 144).

## Как сейчас (проверено 2026-12-13)

- Связи привычка → практика нет: у `habit` только `name`, `unit`, `status`
  (`src/ai_coach/store/migrations/0017_practices_habits.sql:17-24`, `0046_habit_draft.sql:4-5`); `practice_id` есть
  только у событий календаря (`0019_coach_events.sql:21`, живость проверяет `agenda/draft.py:80-86`).
- Правки практик нет: `store/practices.py` — `add`, `list`, `get`; `cli/practices.py` — `add`, `list`, `show`.
  Запрет правки стоит в двух тестах: `tests/test_cli_practice.py:172-178` и `tests/test_skills_practices.py:93-96`
  (оба проверяют, что в allow нет строк `practice edit` и `practice delete`). Справка говорит «правки и удаления
  команд нет» (`.claude/agents/coach-help/habits.md`, раздел «Практики»).
- Пункт «практика» в пульте: отметки `done`, `feel`, `slip` (`src/ai_coach/web/marks.py:22`, зеркало —
  `web/static/marks-model.js:12`); `feel` — самочувствие 1–5 в `wellbeing_log`, шкалы 0–10 нет нигде.
- Отметка привычки: `habit_log` — `done` и `amount` (`0017:28-36`); пульт — `web/habits.py:47-74`,
  `static/habits-pane.js`; CLI — `cli/habits.py:98-108`; тренеру — `get_habit_log` (`mcp_server/habits.py:49-53`).
- Недельный обзор: `review/service.py:108-151` (`_week`), раздражительность — только вечерняя 1–5 (`:144`); текст
  роли — `.claude/agents/coach-week.md`.
- Тренер и пауза: `.claude/agents/coach-wellbeing/irritation.md`, раздел «Пауза» — зачёт паузы идёт в «привычку
  практики из `habits_today`».
- Запас текстов до лимита (`tests/text_limits.py`, запас 200 Б): `coach-week.md` — около 240 Б сверх запаса,
  `coach-wellbeing/irritation.md` — около 280 Б, `coach-evening/SKILL.md` — на пороге, `pult-marks.md` — около
  790 Б, `habits.md` — свободно.
- `uv run coach report list` — открытых отчётов нет.

## Решения

Влад, 2026-12-13.

- Р1. Якорь новой привычки — «после обеда»; практика 1–2 мин.
- Р2. 4-7-8: «когда применять» → только «перед сном» — новой командой `coach practice edit` (снять запрет правки
  в `tests/test_cli_practice.py`), id не меняется.
- Р3. Циклический вздох — новая практика в справочнике (BACKLOG 143).
- Р4. Раздражение 0–10 до и после — в обоих местах: у пункта «практика» в пульте (`web/marks.py`, сейчас `feel`) и
  при отметке привычки (пульт и `coach habit done`); в недельном обзоре — средняя разница (BACKLOG 144).
- Р5. Новая привычка со связью на практику (циклический вздох); старая «Практика стресса» (habit id 2) — удаляется
  пометкой, история остаётся. Связи привычка → практика сейчас нет (миграция `0017_practices_habits.sql`).

## Простые шаги

Раскладка 2026-12-13. Каждый шаг — отдельный коммит. Ворота перед коммитом: `taskpolicy -b make check` фоном, читать
текст лога; `make personal` красный до шага (BACKLOG 251) — у остальных целей зелёный, у `personal` — не больше
находок, чем до шага. Числа в тестах выдуманные, с пометкой «числа выдуманные». Строки Влада в
`.claude/settings.json` в коммиты шагов не идут. Номера миграций — следующие свободные на момент шага (сейчас
последняя — `0053`).

1. **Н57а** Команда `coach practice edit <id или название>`: правит название, вид, минуты, «когда применять», шаги —
   что передано; флаги снятия у необязательных полей; образец — `habit_edit` (`cli/habits.py:120-135`) и `edit_row`
   (`store/sport_nutrition.py:42-51`). Оба теста-запрета перестают запрещать `practice edit` в allow (запрет
   `practice delete` и маски `practice:*` остаётся) и не требуют этой строки. Справка: `coach-help/habits.md`,
   раздел «Практики» — вместо «правки нет» описание `coach practice edit`; описание `get_practices` в
   `mcp_server/server.py:303-307` — файлы: `src/ai_coach/store/practices.py`, `src/ai_coach/cli/practices.py`,
   `src/ai_coach/mcp_server/server.py`, `tests/test_cli_practice.py`, `tests/test_skills_practices.py`,
   `.claude/agents/coach-help/habits.md`, `tests/test_skills_help.py` — проверка: `uv run pytest
   tests/test_cli_practice.py tests/test_skills_practices.py tests/test_mcp_practices.py tests/test_skills_help.py`
   → зелёный; после правки id практики прежний, имя занятой живой практики — отказ с кодом 1 — после: нет
2. **Н57б** Связь привычка → практика: миграция — у `habit` колонка `practice_id` (без внешнего ключа, как
   `coach_events.practice_id`; живость практики проверяет код); `coach habit add --practice <id или название>`,
   `coach habit edit --practice … | --clear-practice`; `coach habit list` показывает практику; `habits_on` и
   `get_habits` отдают `practice_id` и имя практики (сводка `habits_today`, `get_pult_day`, `/api/day`). Справка:
   `coach-help/habits.md`, раздел «Привычки» — флаг `--practice` и что даёт связь — файлы:
   `src/ai_coach/store/migrations/0054_habit_practice.sql`, `src/ai_coach/store/habits.py`,
   `src/ai_coach/cli/habits.py`, `src/ai_coach/mcp_server/habits.py`, `mcp_server/pult.py`, `mcp_server/snapshot.py`,
   `mcp_server/server.py`, `tests/test_store_migration_0054.py`, `tests/test_cli_habit.py`,
   `tests/test_mcp_habits.py`, `tests/test_mcp_habits_today.py`, `tests/test_mcp_pult.py`, `tests/test_web_habits.py`,
   `.claude/agents/coach-help/habits.md` — проверка: `uv run pytest tests/test_store_migration_0054.py
   tests/test_cli_habit.py tests/test_mcp_habits.py tests/test_mcp_habits_today.py tests/test_mcp_pult.py
   tests/test_web_habits.py tests/test_web_day.py tests/test_skills_help.py` → зелёный; несуществующая практика —
   отказ, привычки без связи работают как раньше — после: нет (по порядку коммитов — после 1)
3. **Н57в** Замер «до и после» в хранилище и CLI: миграция — таблица `irritation_log` (`date`, `logged_at`,
   `before_score`, `after_score` 0–10, `habit_id` или `event_id` — ровно одно, `practice_id`); новый модуль
   `store/irritation.py` (записать с заменой, снять, список за период); `coach habit done <привычка> [число]
   --before <0–10> --after <0–10>` — только у привычки со связью на практику, пара целиком; повторная отметка
   заменяет замер, `coach habit undo` и `--no` снимают его; `coach habit list` показывает пару; `get_habit_log`
   отдаёт `before` и `after`. Справка: `coach-help/habits.md` — флаги `--before`, `--after`, шкала 0–10 — файлы:
   `src/ai_coach/store/migrations/0055_irritation_log.sql`, `src/ai_coach/store/irritation.py`,
   `src/ai_coach/store/habits.py`, `src/ai_coach/cli/habits.py`, `src/ai_coach/mcp_server/habits.py`,
   `mcp_server/server.py`, `tests/test_store_migration_0055.py`, `tests/test_store_irritation.py`,
   `tests/test_cli_habit.py`, `tests/test_mcp_habits.py`, `.claude/agents/coach-help/habits.md` — проверка:
   `uv run pytest tests/test_store_migration_0055.py tests/test_store_irritation.py tests/test_cli_habit.py
   tests/test_cli_habit_after_midnight.py tests/test_mcp_habits.py tests/test_skills_help.py` → зелёный; границы
   −1 / 0 / 10 / 11, одна цифра без второй, привычка без практики — отдельными тестами — после: 2; ждёт ответа на
   развилку 3
4. **Н57г** Пульт, сервер: `POST /api/mark` — отметка `irritation` у пункта вида `practice` (`before`, `after`
   0–10, `practice_id` — из пункта; повтор заменяет замер пункта за день); `POST /api/habit`, действие `mark` —
   необязательные `before`, `after` по правилам шага 3, `unmark` снимает замер; `/api/day` — замер в отметках
   пункта (`marks_for_day`) и у привычки (`habits.active`); красным пункт без замера не становится (`due` не
   меняется). Справка: видимого нет — текст справки правится в шаге 5; `tests/test_skills_help.py` остаётся
   зелёным — файлы: `src/ai_coach/web/marks.py`, `src/ai_coach/web/habits.py`, `src/ai_coach/web/day_marks.py`,
   `src/ai_coach/store/irritation.py`, `src/ai_coach/store/habits.py`, `tests/test_web_marks.py`,
   `tests/test_web_habits.py`, `tests/test_web_day.py` — проверка: `uv run pytest tests/test_web_marks.py
   tests/test_web_habits.py tests/test_web_day.py tests/test_web_server.py tests/test_mcp_pult.py` → зелёный;
   `irritation` у пункта другого вида — отказ «У этого пункта нет такой отметки.» — после: 3; ждёт ответа на
   развилку 1
5. **Н57д** Пульт, экран: у пункта «практика» — ввод двух цифр 0–10 и строка ответа в пункте; в карточке «Привычки»
   у привычки со связью — имя практики и два поля «до / после», записанное видно после перезагрузки дня. Новый
   ввод — отдельным файлом (`marks.js` у предела сложности qlty), образец — `static/who5-fields.js` и
   `habits-pane.js`. Справка: `coach-help/pult-marks.md` (вкладка у практики) и `coach-help/habits.md` (блок
   «В пульте») — файлы: `src/ai_coach/web/static/irritation-fields.js` (новый), `static/marks-model.js`,
   `static/marks.js`, `static/habits-pane.js`, `static/pult.css`, `tests/web/marks.test.mjs`,
   `tests/web/habits.test.mjs`, `.claude/agents/coach-help/pult-marks.md`, `.claude/agents/coach-help/habits.md`,
   `tests/test_skills_help.py` — проверка: `make player-test` → все тесты прошли; `uv run pytest
   tests/test_skills_help.py` → зелёный; `make smells` → 0; руками: `uv run coach web` на копии базы, замер у
   практики и у привычки виден после перезагрузки — после: 4; ждёт ответов на «Открытые вопросы» 3, 4
6. **Н57е** Недельный обзор: в неделе `get_weekly_review` — `irritation_delta` (среднее «после − до» по замерам
   недели из обоих мест, `null` — замеров нет) и `irritation_pairs` (число замеров); в `delta` между неделями не
   входят. Роль: `coach-week.md` — поля и строка вывода; запас файла мал — сначала вынос части п. 3 в боковой файл
   `coach-week/`. Справка: `coach-help/workload.md` (недельный обзор) — одна строка о средней разнице — файлы:
   `src/ai_coach/review/service.py`, `src/ai_coach/mcp_server/review.py`, `mcp_server/server.py`,
   `.claude/agents/coach-week.md`, `.claude/agents/coach-week/<новый боковой>.md` (строку allow `cat` для него
   добавляет Влад, см. «Вне репо»), `.claude/agents/coach-help/workload.md` (запас сверх 200 Б — около 250 Б),
   `tests/test_review_service.py`, `tests/test_mcp_weekly_review.py`, `tests/test_skills_week.py`,
   `tests/test_skills_help.py` — проверка: `uv run pytest tests/test_review_service.py
   tests/test_mcp_weekly_review.py tests/test_skills_week.py tests/test_skills_text.py tests/test_skills_help.py` →
   зелёный; неделя без замеров — `null` и 0, незаконченная неделя считает только прошедшие дни — после: 3; ждёт
   ответа на «Открытые вопросы» 6
7. **Н57ж** Тренер: `coach-wellbeing/irritation.md` — привычка на якоре (о пропусках не напоминать, ориентир около
   десяти недель), циклический вздох как первая дыхательная, 4-7-8 только ко сну, «Зачёт» паузы — по развилке 2,
   до/после при отметке привычки со слов (`coach habit done … --before … --after …`); вечерний скил — вопрос о
   привычке с практикой; запас обоих файлов мал — сначала вынос. Справка: `coach-help/habits.md` — фраза, которой
   отметить привычку с цифрами; `coach-help/wellbeing.md` — шкала 0–10 рядом со шкалами 1–5 — файлы:
   `.claude/agents/coach-wellbeing/irritation.md`, `.claude/skills/coach-evening/SKILL.md` (и его боковой файл),
   `.claude/agents/coach/pult.md`, `.claude/agents/coach-help/habits.md`, `.claude/agents/coach-help/wellbeing.md`,
   `tests/test_skills_evening.py`, `tests/test_skills_practices.py`, `tests/test_skills_help.py` — проверка:
   `uv run pytest tests/test_skills_evening.py tests/test_skills_practices.py tests/test_skills_text.py
   tests/test_skills_help.py tests/test_docs_personal.py` → зелёный; запас каждого тронутого файла — не меньше
   200 Б — после: 3, 6; ждёт ответов на развилку 2 и «Открытые вопросы» 5
8. **Н57з** Данные и приёмка (живая база — только по «да» Влада, команды из «Тестовых сценариев», Ж): правка 4-7-8,
   новая практика, новая привычка со связью, удаление старой привычки пометкой; приёмка Влада в пульте на ноутбуке и
   телефоне и в CLI; `make check` целиком; закрытие — «Итог», карточки 142, 143, 144 в `docs/done/`, ✅ в ROADMAP,
   строка `docs/pipeline.md`, `docs/handoff.md`. Справка: сверка `coach-help/habits.md` и `pult-marks.md` с тем,
   что принято на живой базе (имена практики и привычки — без личных значений) — файлы: `docs/plan-n57.md`,
   `docs/done/142-….md`, `143-….md`, `144-….md`, `docs/BACKLOG.md`, `docs/ROADMAP.md`, `docs/pipeline.md`,
   `docs/handoff.md` — проверка: `uv run coach practice list` и `uv run coach habit list` → у 4-7-8 «когда: перед
   сном» и прежний id, циклический вздох есть, новая привычка с практикой есть, старой нет; `make check` → все цели,
   кроме `personal`, зелёные — после: 1–7; ждёт ответов на «Открытые вопросы» 1, 2

## Развилки Владу

1. Пункт «практика» в пульте — куда встают две цифры. Вариант 1: новая вкладка рядом с «Сделал», «Самочувствие»,
   «Срыв» — самочувствие 1–5 остаётся. Вариант 2: вместо вкладки «Самочувствие» — у практики оно больше не
   пишется. Рекомендация: вариант 1 — прежние записи и привычный ввод не теряются.
2. Пауза после удаления старой привычки (сейчас «отходил» засчитывается в неё). Вариант 1: пауза в новую привычку
   не идёт — привычка только про вздох после обеда; пункт «Зачёт» из роли убирается, замер паузы — только у пункта
   «практика» в пульте. Вариант 2: пауза засчитывается в новую привычку, как раньше. Рекомендация: вариант 1 —
   иначе доля выполнения новой привычки смешивает два разных действия.
3. Цифры при отметке привычки. Вариант 1: необязательны — можно отметить «да» без цифр; если цифры есть, то обе.
   Вариант 2: без двух цифр «да» у привычки с практикой не принимается. Рекомендация: вариант 1 — отметка не должна
   становиться дороже, пропуск цифр не ломает привычку.

Ответы Влада 2026-12-13: развилка 1 — вариант 1 (новая вкладка); 2 — вариант 1 (зачёт паузы убрать);
3 — вариант 1 (необязательны, парой). Р6–Р8.

Ответы Влада 2026-12-14 (Н57д): открытый вопрос 3 — черновик (вкладка «Раздражение», поля «до» / «после», края
0 — «спокоен», 10 — «всё бесит», ответ «раздражение N → M»); 4 — «Имя · практика · да / нет / —», поля «до» /
«после», шаги не показывать; замер у пункта «практика» сам ставит «Сделал» (Р9).

## Открытые вопросы

Видимые тексты — решает Влад; в скобках черновик раскладчика, не решение.

1. Практика в справочнике: название («Циклический вздох»), минуты — поле целое, 1 или 2 (2), «когда применять»
   («после обеда; раздражение днём»), шаги («два вдоха носом подряд, длинный выдох ртом; повторять 1–2 минуты»).
2. Новая привычка: название («Вздох после обеда»), с числом минут или только да / нет (только да / нет).
3. Пульт, пункт «практика»: название вкладки («Раздражение»), подписи полей («до», «после»), подписи краёв шкалы
   (0 — «спокоен», 10 — «всё бесит»), строка ответа в пункте («раздражение 6 → 3», числа выдуманные).
4. Пульт, карточка «Привычки»: как показать практику в строке («Имя · практика · да / нет / —»), подписи двух
   полей («до», «после»), показывать ли шаги практики.
5. Тренер: фраза вопроса при отметке привычки со слов («Раздражение по шкале 0–10 до и после?») и задаётся ли она
   каждый раз или только когда Влад сам назвал цифры.
6. Недельный обзор: строка вывода («Практика: раздражение в среднем −N за M замеров»), с какого числа замеров
   делать вывод, а не «данных мало», и что считать «пользы нет за 4 недели» — порог разницы и фраза о смене
   практики.

## Решено раскладчиком

- Замеры — отдельная таблица `irritation_log`, а не колонки `wellbeing_log`: шкала 0–10 не смешивается с
  самочувствием 1–5, одна таблица на оба места — обзор считает одним запросом.
- Имена колонок `before_score`, `after_score`: `before` и `after` — слова SQL.
- Замер — один на привычку и день и один на пункт и день; повтор заменяет (как `habit_log` и `done_log`).
- Две цифры при отметке привычки принимаются только у привычки со связью на практику; у остальных привычек — отказ.
- `practice_id` у привычки — без внешнего ключа, как у событий календаря; `propose_habit` связи не задаёт — она
  ставится `coach habit add / edit --practice`.
- `coach practice edit` правит все поля практики, не только «когда применять»; `practice delete` не появляется.
- Тесты-запреты строку allow `practice edit` не запрещают и не требуют: нужна ли она тренеру — «Вне репо».
- `irritation_delta` и `irritation_pairs` в `delta` недель не входят; в обзоре оба места считаются вместе.
- Пункт «практика» без замера красным не становится; у пунктов «отдых» замера нет (Р4 называет только практику).
- Данные на живой базе (правка 4-7-8, новая практика и привычка, удаление старой) — командами CLI в шаге 8, не
  миграцией: миграция не знает id живой базы, а тексты решает Влад.
- Пульт: сервер и экран — разные шаги (проверяются разными командами), как в Н56.

## Вне репо

- Влад добавляет в `.claude/settings.json` строку `Bash(cat .claude/agents/coach-week/<новый боковой>.md)` — к
  шагу 6 (имя файла — из коммита шага).
- По желанию Влада: `Bash(uv run coach practice edit:*)` — если править справочник должен и тренер; без строки
  правит только Влад.
- Вынос из `coach-evening/SKILL.md` в шаге 7, если появится новый боковой файл, — такая же строка `cat`.

## Тестовые сценарии

Числа выдуманные.

- А. Правка практики: практика «дыхание» с признаком «стресс; перед сном» → `coach practice edit` с новым
  признаком → `practice show` показывает новый признак, id прежний; новое имя, занятое другой живой практикой, —
  отказ; без единого флага — «нечего менять»; `--minutes 0` — отказ.
- Б. Связь: привычка с `--practice` на живую практику — в `habit list` и `get_habits` видна практика; практика с
  несуществующим id — отказ; `--clear-practice` снимает связь; база до миграции с отметками привычек — после
  миграции отметки на месте, `practice_id` пуст.
- В. Замер в CLI: `coach habit done <привычка> --before 6 --after 3` → отметка «да» и замер за день; повтор с
  `--before 5 --after 5` заменяет; `habit undo` убирает и отметку, и замер; `--before 6` без `--after` — отказ;
  11 и −1 — отказ; привычка без практики с цифрами — отказ; до 04:00 замер пишется за вчера, как отметка.
- Г. Пульт, сервер: `POST /api/mark` с `irritation` у пункта «практика» — замер записан с `practice_id` пункта; у
  пункта «задача» — отказ; пункт ещё не начался — отказ; `POST /api/habit` `mark` с двумя цифрами — замер, `unmark`
  — замера нет; будущий день — отказ.
- Д. Пульт, экран: у практики поле ввода двух цифр, после записи — строка ответа в пункте; у привычки с практикой
  — имя практики и два поля, записанные цифры стоят в полях после перезагрузки; привычка без практики — как
  раньше; будущий день — без полей.
- Е. Обзор: неделя с замерами 6 → 3 и 4 → 4 — `irritation_delta` −1.5, `irritation_pairs` 2; неделя без замеров —
  `null` и 0; замер привычки и замер пункта в один день — два замера; текущая неделя — `partial`, считает
  прошедшие дни.
- Ж. Живая база (шаг 8, по «да» Влада, тексты — по ответам на вопросы 1, 2): `uv run coach practice edit 1
  --trigger "перед сном"`; `uv run coach practice add "<название>" --kind breathing --minutes <N> --trigger "…"
  --steps "…"`; `uv run coach habit add "<название>" --practice <id новой практики>`; `uv run coach habit delete 2`;
  затем `practice list`, `habit list`, отметка новой привычки с цифрами в пульте и в CLI, `get_weekly_review` —
  поля есть. Значения замеров в документ не пишутся — только «принято».

## Риски

- Тексты пульта и тренера (вопросы 3–6) не решены — шаги 5, 6, 7 без ответов Влада не начинать; шаги 1, 2 от
  ответов не зависят.
- Запас текстов: `coach-week.md`, `irritation.md`, `coach-evening/SKILL.md` — правка начинается с выноса (правило
  AGENTS.md о запасе 200 Б); новый боковой файл требует строки allow от Влада, до неё тренер файл не прочтёт.
- `marks.js` у предела сложности qlty (`smells` — 0): новый ввод — отдельным файлом, иначе красный `make smells`.
- Зеркало видов отметок Python ↔ JS (`web/marks.py:19-26` и `marks-model.js`) тестом не держится (не найдено
  поиском по `tests/`): между шагами 4 и 5 сервер знает отметку, экран — нет; это не ошибка, но шаг 5 сверяет
  руками.
- Номер миграции: параллельная сессия (П21) может занять `0054` — брать следующий свободный и поправить имена
  тестов.
- `make personal` красный до шага (BACKLOG 251): ворота шага — «не хуже, чем было»; чинить — не этот шаг.
- Один и тот же вздох, отмеченный и пунктом плана, и привычкой, даст два замера в обзоре — принято, в справке
  сказать «замеров», не «дней».
- Стенд на копии базы (шаг 5): Г4 не сделан — на копии не трогать запись в Календарь и туду.
- Удаление старой привычки (шаг 8) до правки роли (шаг 7) оставит «Зачёт» паузы без привычки — порядок 7 → 8
  обязателен.
- Мутации (`make mutate`, около часа на шаг) — по правилам AGENTS.md; `timeout` — ручным прогоном.
