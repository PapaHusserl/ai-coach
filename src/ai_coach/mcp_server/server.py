"""MCP-сервер (stdio) для Claude Code: читает агрегаты, пишет черновики и КБЖУ еды."""

import inspect
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from ai_coach.agenda.draft import KINDS, MAX_NOTE
from ai_coach.mcp_server import (
    agenda,
    decisions,
    forms,
    habits,
    links,
    meal,
    pult,
    review,
    snapshot,
    tools,
    variety,
    workload,
)
from ai_coach.mcp_server import illness as illness_tool
from ai_coach.mcp_server import overload as overload_tool
from ai_coach.mcp_server import weather as weather_tool
from ai_coach.mcp_server.tools import MAX_CHARS, MAX_ROWS
from ai_coach.nutrition.groups import FOOD_GROUPS, GROUP_MAX_DAYS, GROUP_MIN_DAYS
from ai_coach.store.db import open_db

INSTRUCTIONS = (
    "Данные тренера: агрегаты из базы ai-coach (без сырых ответов Garmin). Даты YYYY-MM-DD. "
    f"Списки — не больше {MAX_ROWS} строк и {MAX_CHARS} символов: ответ {{rows, truncated}}, "
    "truncated=true — что-то отрезано (у рядов по датам остаются самые новые строки). "
    "Записать можно только черновики (create_draft_workout, cancel_draft_workout — только draft, "
    "create_draft_event, create_day_plan, cancel_draft_event — только draft, move_draft_event — "
    "двигает только draft, propose_phase, create_form, archive_form — формы после «да») и "
    "КБЖУ записи еды, "
    "у которой его ещё нет, вместе с группами продуктов (save_food_nutrition), и группы "
    "старым записям без групп (save_food_groups); варианты блюд к пункту еды "
    "(create_meal_offers, cancel_meal_offers). "
    "Отправки на часы нет: утверждает и отправляет пользователь командами coach approve/push. "
    "Для телефона без часов: get_workout_link даёт ссылку на страницу с тренировкой, "
    "покажи её пользователю как есть. "
    "Нагрузка вне тренировок (get_workload): календарь, туду, груминг и экранное время "
    "(часы по категориям) и события Claude Code берутся из базы, их кладёт coach sync или "
    "coach screen; к календарю и ActivityWatch MCP не ходит; названия событий и каталогов "
    "Claude — только get_workload(events=true) на один день, названий приложений и окон нет. "
    "Погода (get_weather): из базы, её кладёт coach sync; MCP к сервису погоды и геолокации "
    "не ходит. "
    "Недельный обзор (get_weekly_review): цифры по неделям Пн-Вс и дельты, без выводов; "
    "в сводке week_review_due - пора проводить обзор, после обзора тренер "
    "отмечает его командой coach review done (CLI, не MCP). "
    "События в календаре тренера (get_agenda): MCP пишет только черновики, в календарь их "
    "кладёт пользователь командой coach event write (CLI, не MCP). "
    "В очередь решений MCP кладёт пункт только вместе с черновиком тренировки и предложением "
    "фазы и привычки и снимает его при отмене черновика; get_morning_snapshot закрывает пункт, "
    "чей объект уже не черновик; отвечает на пункты пользователь через CLI coach decide, approve, "
    "cancel (привычку - и в пульте)."
)

CLAUDE_WORKLOAD = (
    "claude_prompts (реплики пользователя в Claude Code за день 04:00-04:00, без сессий "
    "тренера), claude_prompts_evening (после 19:00), claude_decisions (вопросы-решения "
    "AskUserQuestion), claude_repos (каталогов проектов), claude_switches (переключения "
    "между ними); null - не считалось. "
)

# имя инструмента -> (функция из tools.py, описание для Claude)
TOOLS: dict[str, tuple[Callable[..., Any], str]] = {
    "get_morning_snapshot": (
        snapshot.morning_snapshot,
        "Утренний разбор одним вызовом: метрики, активности, нагрузка, цели, фазы, план, "
        "план/факт, вес, еда за день, продукты дома (до 30 строк), "
        "recipes (имена и КБЖУ на 100 г, до 30), "
        "meal_plan_today (рацион на сегодня уже предложен), "
        "first_run_today (первый запуск тренера за день: синхронизаций за дату не больше одной), "
        "самочувствие за 7 дней (дата, время, оценка, настроение, стресс, текст; до 60), "
        "отклонения, "
        "workload (нагрузка вне тренировок за 7 дней: часы встреч, вечера, туду, груминг), "
        "workload_ahead (календарь на 7 дней вперёд, без названий и счётчиков; overloaded - "
        "день перегружен только по календарю, без тренировок: нет флага - не гарантия), "
        "overload (как get_overload), weather (сигналы погоды, как в get_weather), "
        "jetlag (shift: zones, direction, arrived, day_n, days, until или null; "
        "signals - сдвиг пояса от 3 поясов, день окна адаптации), "
        "sleep (как get_sleep), illness (как get_illness, без days), "
        "who5 (последний WHO-5: score, prev_score, delta, days_since, due - пора проводить, "
        "low_until, signals), "
        "claude (Claude Code за 7 дней: prompts, evening, decisions, repos, switches; без имён), "
        "evening_done_today (чек-ин сделан), "
        "day_part (часть дня сейчас: morning до 12:00, day до 19:00, evening с 19:00 до 04:00; "
        "null - не сегодня; вечером (evening) новых решений на будущее не предлагать, "
        "черновики - «вернусь утром», правило - coach-decisions.md), "
        "decisions_pending (открытые пункты очереди решений: id, kind, ref_id, text, "
        "target_date, created_at; ближайший день первым, без даты в конце; до 10), "
        "decisions_to_check (слова, принятые «да», срок прошёл, исполнение не отмечено: id, "
        "text, target_date, decided_at; до 10), "
        "sport_nutrition_today (питание к тренировкам дня и добавки с пометкой принято; "
        "нет - не отдаётся), "
        "habits_today (привычки на день самочувствия: name, unit, practice_id, practice - имя "
        "живой связанной практики или null, done true - сделано, false - "
        "отмечено «нет», null - не отмечена, amount; нет привычек - rows пуст), "
        "meds_today (курсы на сегодня, taken - приём сегодня отмечен; "
        "training_day/before/after - только в день тренировки; нет - не отдаётся), "
        "catalog (сколько протоколов, добавок, курсов в справочниках; 0 - пусто), "
        "agenda (события тренера в календаре: черновики и записанные, день назад и 7 вперёд). "
        "Весь ответ - до 32768 символов. "
        "date — YYYY-MM-DD (сегодня).",
    ),
    "get_daily_metrics": (
        tools.daily_metrics,
        "Сон, HRV, Body Battery, стресс, readiness по дням.",
    ),
    "get_activities": (tools.activities, "Активности за период."),
    "get_strength_sets": (tools.strength_sets, "Подходы силовой активности."),
    "get_workload": (
        workload.workload,
        "Нагрузка вне тренировок по дням (date_from, date_to - YYYY-MM-DD, до 92 дней): "
        "weekend (сб/вс); work/personal/hobby/rest_hours "
        "(часы встреч календаря) и _evening_hours "
        "(после 19:00); all_day_work (рабочее событие на весь день); счётчики todo_open "
        "(снимок на дату последнего sync), todo_closed (закрыто за день), grooming_done, "
        "grooming_pending (null - не считались); screen_work/hobby/browser/evening_hours - "
        "часы экрана (день 04:00-04:00, вечер 19:00-04:00; null - нет данных экрана; "
        "screen_work_evening_hours - рабочая часть вечера, главнее календарного вечера в "
        "сигнале evening_streak и в total; "
        "в нагрузку идут work и hobby, они главнее календарных, ручные - главнее экрана); "
        "screen_challenge/hindrance_hours - вызов и помехи внутри экранной работы "
        "(null - не размечено); challenge/hindrance_hours - вызов и помехи внутри work_hours "
        "календаря (рабочая встреча без правила - помеха); screen_switches_hour - переключений "
        "между окнами разных классов в час активного экрана (null - не считалось или экрана "
        "меньше часа); screen_stretch_hours - самый длинный рабочий отрезок без паузы от "
        "5 минут, часы. " + CLAUDE_WORKLOAD + "events=true - только на один день "
        "(date_from = date_to): ещё и events с названиями и claude_repos_names (каталоги "
        "Claude Code дня). Пишет coach sync (и coach screen, coach claude).",
    ),
    "get_weather": (
        weather_tool.weather,
        "Погода из базы (date_from, date_to - YYYY-MM-DD, до 92 дней): now - последнее "
        "наблюдение (observed_at, temperature, apparent, code, word, wind м/с, pressure гПа), "
        "всегда последнее, даже вне периода, null - погоды в базе нет; rows - дни периода "
        "(date, code, word, t_max, t_min, precip_prob, fetched_at); history - наблюдения "
        "периода (observed_at, temperature, pressure): одна точка на синк, неравномерно, "
        "не почасовой ряд; hourly - прогноз по часам, шаг 3 ч (time, temperature, pressure), "
        "со вчера на 7,5 суток, от периода не зависит. Не больше 60 дней и 60 наблюдений, "
        "остаются самые новые: truncated у дней, history.truncated у наблюдений; у hourly "
        "первые 60 строк, hourly.truncated; signals - сигналы погоды на сегодня (kind, "
        "value, limit, at - час экстремума, next_day), считаются при чтении, от периода "
        "не зависят, пустой список - сигнала нет. Погода на момент последнего coach sync, "
        "обновить - coach sync.",
    ),
    "get_overload": (
        overload_tool.overload,
        "Общая нагрузка и сигналы перегруза (date - YYYY-MM-DD): total - нагрузка дня одним "
        "числом (тренировки + работа + хобби + вечер/выходные + туду и груминг), days - 7 дней "
        "до date (date, total, ручные часы manual_work/hobby/rest_hours, null - не вводились, "
        "часы экрана screen_work/hobby_hours, null - нет данных), "
        "signals - total_streak, evening_streak (работа после 19:00: экран, без него календарь), "
        "weekend_work, recovery_drop, todo_growth, no_day_off (дней подряд без выходного, "
        "выходной - не больше 0,5 ч работы; сегодня без ручных часов работы не считается) "
        "(kind, value, limit; у recovery_drop value и limit - объекты по readiness/mood/stress); "
        "пустой список - перегруза нет. attention - отдельно от signals, оценивается вчерашний "
        "день: switches_hour, switches_median, base_days, stretch_hours и signals "
        "switching_high (много переключений против своей медианы), long_stretch (рабочий "
        "отрезок без паузы 2 ч и больше). Нет нагрузки тренировок - "
        "TSS считается нулём, причина в load_error. Ручные часы пишет coach feel.",
    ),
    "get_goals": (tools.goals_list, "Цели; status: active / done / cancelled, без него — все."),
    "get_goals_on": (tools.goals_on, "Какие цели были на конец дня."),
    "get_phases": (
        tools.phases_list,
        "Фазы; status: proposed / accepted / rejected, без него — все.",
    ),
    "get_plan": (
        tools.plan,
        "Запланированные тренировки (черновики, утверждённые, отправленные).",
    ),
    "get_plan_actual": (
        tools.plan_actual,
        "Сопоставление плана и факта: done / skipped / extra / different. "
        "За сегодня skipped и different без активности своего вида нет: "
        "план без активности остаётся без строки до следующего дня.",
    ),
    "get_load": (
        tools.load,
        "TSS, CTL, ATL по дням плюс thresholds: {вид: {lthr, source, date}} и warnings "
        "(виды без порога, их TSS 0) (пульс покоя и "
        "пороги по видам берутся из базы, их кладёт coach sync; source: garmin_lt, "
        "garmin_zones, derived — посчитан по бегу или по max HR).",
    ),
    "get_weights": (tools.weights, "Замеры веса."),
    "get_food": (tools.food, "Записи еды (текст и КБЖУ, если посчитаны)."),
    "get_wellbeing": (
        tools.wellbeing,
        "Самочувствие (оценка 1-5, текст, из вечернего чек-ина mood, stress, fatigue (усталость, "
        "5 - выжат), irritability (раздражительность, 5 - всё бесит), work_thoughts "
        "(мысли о работе вечером), hindrance (помехи), valuable (ценность) 1-5 и flow (погружение "
        "0/1) - null, если не спрашивали) по времени; основная оценка дня - последняя запись. "
        "Пишет пользователь командой coach feel. event_id — пункт плана, к которому отметка "
        "(null — записано из CLI).",
    ),
    "get_focus_log": (
        tools.focus_log,
        "Дневные оценки по времени: focus (фокус), fatigue (умственная усталость), effort (трудно "
        "заставить себя), все 1-5, и текст; awake_h - часов от подъёма (null - подъёма нет). "
        "Пишет пользователь командой coach focus. event_id — пункт плана, к которому отметка "
        "(null — записано из CLI).",
    ),
    "get_slip_log": (
        tools.slip_log,
        "Срывы по времени: text - свободный текст эмоций, как записал пользователь; awake_h - "
        "часов от подъёма (null - подъёма нет); stress_garmin - средний стресс Garmin 0-100 за "
        "±15 мин вокруг отметки (null - нет замеров; до coach sync может быть пуст). Пишет "
        "пользователь командой coach slip. event_id — пункт плана, к которому отметка "
        "(null — записано из CLI).",
    ),
    "get_pvt_log": (
        tools.pvt_log,
        "Тесты реакции PVT-B (3 минуты) по времени: median_rt_ms, mean_rt_ms, slow10_ms (среднее "
        "самых медленных 10 % проб) - в мс, speed (среднее 1/RT, 1/с, больше - быстрее), lapses "
        "(провалы, RT > 355 мс), false_starts, trials; null - не было проб с ответом. device - "
        "terminal, phone или browser: цифры сравнимы только внутри одного устройства, между "
        "устройствами не сравнивать; intake_id - приём лекарства, после которого замер (null - "
        "без связи). Пишет пользователь командой coach pvt.",
    ),
    "get_who5": (
        tools.who5_log,
        "Опросник благополучия WHO-5 по времени (date_from, date_to, до 92 дней): q1-q5 - пять "
        "утверждений 0-5 (5 - всё время, 0 - никогда), score - балл 0-100 (сумма × 4), text. "
        "Пишет пользователь командой coach who5; пороги - 28 и ниже красный флаг, 50 и ниже "
        "сниженное благополучие, падение на 10 - значимое.",
    ),
    "get_deviations": (
        tools.deviations,
        "Отклонения за день (плохое самочувствие, настроение, стресс, усталость fatigue и "
        "раздражительность irritability - 4 и выше, readiness, HRV, сон, "
        "ATL - CTL; слова-симптомы в тексте самочувствия и ответах форм - symptoms, без порога; "
        "температура не ниже 37,0 - fever; оценка ниже "
        "своей нормы - wellbeing_below, mood_below, readiness_below (на 10 ниже медианы): "
        "limit - норма; HRV ниже и пульс покоя выше личного коридора - hrv_corridor, "
        "rhr_corridor: limit - граница); строка с ключом day - "
        "вчерашняя вечерняя оценка, пока за сегодня своей нет; пустой "
        "список - всё в норме, пересчёт плана не нужен. date - YYYY-MM-DD.",
    ),
    "get_sleep": (
        tools.sleep,
        "Долг сна на дату (YYYY-MM-DD): norm_h - личная норма (медиана за 90 ночей, null - ночей "
        "меньше 20), norm_nights, last_night_h, debt_7_h / debt_14_h - недосып против нормы за "
        "7 / 14 ночей (минус - выспался; ночи без часов не считаются, nights_7 / nights_14 - "
        "сколько учтено; дневной сон гасит долг), ref_h (7 ч) и ref_debt_7_h / ref_debt_14_h - "
        "тот же долг против 7 ч, а не нормы, считается и без нормы), nap_h "
        "(дневной сон за день), efficiency "
        "(эффективность последней ночи, целые %; null - нет данных), wake_at "
        "(YYYY-MM-DD HH:MM), awake_h (часов от подъёма, только на сегодня), caution_from "
        "(YYYY-MM-DD HH:MM, подъём + 16 ч, может быть следующей датой - после этого момента "
        "тяжёлых решений не планировать), signals - short_night, sleep_debt, sleep_debt_ref "
        "(долг против 7 ч, только при норме ниже 7 ч; план дня не режет) (kind, value, "
        "limit; пустой список - норма).",
    ),
    "get_illness": (
        illness_tool.illness,
        "Сигнал «возможно, заболеваешь» на дату (YYYY-MM-DD): rhr / hrv - пульс покоя и HRV за "
        "ночь; rhr_mean7, hrv_mean7 - среднее за 7 предыдущих дней; rhr_high_from / hrv_low_from - "
        "границы личного коридора (±0,75 SD за 28 дней; null - данных меньше 14 дней); rhr_high, "
        "hrv_low, out_today - день вне коридора (пульс выше или HRV ниже); streak - таких дней "
        "подряд, до 7; baseline_days - дней из 28 с пульсом и HRV; days - 7 дней (date, rhr, "
        "hrv, out); confounders - что могло сдвинуть без болезни (short_night, trained_yesterday, "
        "evening_work, heavy_day); tss_yesterday; sleep_debt - долг сна (риск выше); episode - "
        "фаза болезни по текстам записей и форм (phase ill / rest / return / light / null, severe, "
        "sick_first, sick_last, clean_days, rest_day, rest_step, return_day, until, by_cap, "
        "not_clean - no_record, no_night, corridor, skin_temp, respiration, spo2; covid - у "
        "серии есть отметка COVID, series_day - номер дня серии или null); hrv_streak - "
        "дней плохого статуса HRV подряд; vitals - метрики ночи (skin_temp, respiration, spo2, "
        "границы *_high_from, флаги skin_temp_high, respiration_high, spo2_low; null - не "
        "проверялась); signals - illness_risk (kind, value = streak, limit; пусто - норма), "
        "слабый corridor_out - первый день вне коридора, hrv_streak (статус HRV плохой 2 дня "
        "подряд и дольше), illness_rest (value - день покоя, why - причины незачёта дня) и "
        "illness_return (value - день возврата), у обоих covid; illness_light - лёгкий режим "
        "при COVID. Не диагноз.",
    ),
    "get_profile": (
        tools.profile,
        "Профиль спортсмена на дату (по умолчанию сегодня): пол, возраст, рост, вес, уровень "
        "активности, травмы, инвентарь, расписание, цель по весу и т.д. с источниками (manual / "
        "garmin), age, weight_kg, resting_hr, missing (что не заполнено; goals - нет целей), "
        "nutrition (BMR, TDEE, kcal_target, белки/жиры/углеводы, допущения). "
        "history=true - ещё и все записи по ключам. "
        "Пишет пользователь командой coach profile set.",
    ),
    "get_pantry": (
        tools.pantry,
        "Продукты дома (остаток больше 0): item, qty, unit (g/ml/pcs), updated_at, "
        "expires_on (ближайший срок годности или null), opened (0/1), "
        "peak (пик остатка после последней сверки), "
        "status: have (есть), low (кончается - остаток не больше 25% peak), "
        "unsure (под вопросом - нет записей 7 дней); "
        "to_buy - продукты low и unsure. Меняет пользователь командами coach pantry.",
    ),
    "get_recipes": (
        tools.recipes,
        "Справочник рецептов: id, name, kcal_100, protein_100, fat_100, carbs_100 (на 100 г "
        "готового), yield_g (вес готового или null), items (product, qty, unit). "
        "Меняет пользователь командами coach recipe.",
    ),
    "get_practices": (
        habits.practices,
        "Справочник практик восстановления: id, name, kind (breathing/pause/walk/sleep), "
        "minutes, trigger (когда применять или null), steps (шаги текстом). "
        "Меняет пользователь командами coach practice (add, edit).",
    ),
    "get_habits": (
        habits.habits,
        "Привычки: id, name, unit (единица числа или null), status (active - живая, draft - "
        "предложена тренером, ждёт ответа), practice_id (связанная практика справочника или "
        "null) и practice (её имя; null - связи нет или практика удалена). Меняет пользователь "
        "командами coach habit.",
    ),
    "get_habit_log": (
        habits.habit_log,
        "Отметки привычек за период (date_from, date_to - YYYY-MM-DD, до 92 дней): date, "
        "habit_id, name, unit, done (1 - сделано, 0 - отмечено «нет»), amount (число или null), "
        "logged_at, before и after (раздражение 0-10 до и после практики привычки или null). "
        "Нет строки за день - не спрашивали. Отмечает пользователь командами coach habit "
        "done / undo.",
    ),
    "get_weekly_review": (
        review.weekly,
        "Недельный обзор: последние weeks ISO-недель (Пн-Вс, от 1 до 12, по умолчанию 4), от "
        "старой к новой, последняя - текущая неполная (partial). По неделе: tss, total (общая "
        "нагрузка), work_hours, evening_hours, weekend_work_hours, todo_closed, todo_open, mood, "
        "stress, fatigue, irritability, sleep, readiness (средние, null - данных нет), "
        "rest_hours (среднее ручных часов отдыха по дням с ответом, null - ответов нет), "
        "rest_days (дней с ответом), days_off (дней без работы: не больше 0,5 ч), "
        "days_with_data, irritation_delta (среднее «после - до» по замерам раздражения 0-10, "
        "null - замеров нет), irritation_pairs (число замеров; в delta не входят), delta - разница "
        "с предыдущей неделей (null - нет базы). recovery.factors - личный отклик ночи на "
        "нагрузку за 90 дней, по трём факторам (evening_work, claude_evening, heavy_day): "
        "with / without - число ночей с фактором и без, hrv, rhr, sleep_min - разница "
        "медиан (null - нет данных), enough - в каждой группе не меньше 10 ночей. Наблюдение, "
        "не причина. Выводов нет - их делает тренер.",
    ),
    "get_decisions": (
        decisions.decisions,
        "Журнал решений на будущее за период (date_from, date_to - YYYY-MM-DD, до 92 дней; "
        "строки с created_at или decided_at в периоде): id, kind (text - слова, workout - "
        "черновик тренировки, phase - фаза), ref_id, text, target_date, created_at, status "
        "(open/yes/no/dropped), decided_at, result (kept/missed: у слов - отметка "
        "пользователя, у тренировки - из плана/факта, у фазы null), created_part, "
        "decided_part (morning/day/evening). stats - по решениям с decided_at в периоде, по "
        "части дня решения: yes, no, dropped, kept, missed; stats_by_kind - то же по видам "
        "(text, workout, phase). events_stats - отметки событий календаря с датой в периоде по "
        "части дня записи события в календарь (written_at): marked, done, missed. Выводов нет - "
        "их делает тренер.",
    ),
    "get_food_variety": (
        variety.food_variety,
        "Разнообразие питания: последние weeks ISO-недель (Пн-Вс, от 1 до 12, по умолчанию 4), "
        "от старой к новой, последняя - текущая неполная (partial). По неделе: days_with_data "
        "(дней с записями еды), groups (группа -> в сколько дней была; группы: "
        + ", ".join(f"{key} - {name}" for key, (name, _) in FOOD_GROUPS.items())
        + "), low (ниже порога: group, days, min_days, nutrients; пороги дней в неделю: "
        + ", ".join(f"{k} {v}" for k, v in GROUP_MIN_DAYS.items())
        + "), high (выше планки: group, days, max_days; планка: "
        + ", ".join(f"{k} {v}" for k, v in GROUP_MAX_DAYS.items())
        + "). Записи до шага 24 без групп - при малом days_with_data или нулях это нехватка "
        "данных, а не рациона. Выводов нет - их делает тренер.",
    ),
    "get_nutrient_norms": (
        variety.nutrient_norms,
        "Нормы нутриентов, мужчины: nutrient, norm (МР 2.3.1.0253-21, norm_source), upper "
        "(верхний уровень КТС № 299 для суточной дозы БАД, upper_source), unit, food_typical "
        "(типичное потребление с едой в тех же единицах; food_source; food_confidence: "
        "высокая/средняя/низкая), supplement_max = upper - food_typical, не меньше 0 (сколько "
        "остаётся на все добавки вместе; дозы курсов из get_meds "
        "вычитай сам), note (особые строки; null - нет); "
        "у витамина D ещё norm_iu, upper_iu, supplement_max_iu (МЕ). Цифры брать отсюда, "
        "не из памяти.",
    ),
    "get_agenda": (
        agenda.agenda,
        "События тренера в календаре (date_from, date_to - YYYY-MM-DD, до 92 дней): черновики "
        "(draft) и записанные в календарь (written) с днём начала в периоде; "
        "повторяющийся чек-ин - строкой в каждом своём дне периода (id один, date - день "
        "вхождения): id, kind (" + "/".join(KINDS) + "), title, date, "
        "start_at, end_at, all_day, note, category (для нагрузки или null), survey (опросник "
        "чек-ина, form:<имя> формы или null), alarm_min, repeat, workout_id, practice_id, "
        "status. Записывает в календарь пользователь командой coach event write.",
    ),
    "get_done_log": (
        agenda.done_log,
        "Отметки «сделал / пропустил» пунктов календаря за период (date_from, date_to - "
        "YYYY-MM-DD, до 92 дней): date, event_id, kind, title, done (1 - сделал, 0 - "
        "пропустил), logged_at. Бывают у практики, отдыха, тренировки и чек-ина без анкеты. "
        "Нет строки за день - не отмечено. У тренировки главнее факт get_plan_actual, "
        "отметка - слова пользователя. Отмечает пользователь в пульте.",
    ),
    "get_pult_day": (
        pult.pult_day,
        "День пульта одним вызовом (date - YYYY-MM-DD): items - пункты тренера (id, kind, "
        "title, start_at, end_at, survey, due - красный: конец пункта прошёл, а отметки или "
        "ответа нет, считает код пульта; done - 1 сделал, 0 пропустил, null не отмечено); "
        "журналы дня как у своих инструментов: forms, focus, slips, pvt, food, wellbeing, "
        "supplements, meds_taken; habits (done null - не отмечена; practice_id, practice - "
        "связанная практика или null) и meds (taken - приём есть); wake - подъём дня, "
        "отмеченный coach wake (YYYY-MM-DD HH:MM:SS), или null (нет или ночной, до 04:00). "
        "Остальные разделы, кроме date и now, - {rows, truncated}. Только чтение.",
    ),
    "get_sport_nutrition": (
        tools.sport_nutrition,
        "Протоколы спортивного питания (kind=protocol: name, phase before/during/after, sport или "
        "null, min_duration_min, offset_min, carbs_g, protein_g, fluid_ml, sodium_mg - для "
        "during в час, note) или добавки (kind=supplement: name, dose, unit, schedule, time_note, "
        "note). Меняет пользователь командами coach protocol / coach supplement.",
    ),
    "get_sport_nutrition_for": (
        tools.sport_nutrition_for,
        "Питание к тренировкам дня (без отменённых): по каждой before / during / after, "
        "water_only (короче 75 минут - во время только вода), duration_unknown (длительности "
        "нет - спроси пользователя); supplements: daily всегда, остальные в день тренировки, "
        "taken - добавка за этот день уже принята. date - YYYY-MM-DD.",
    ),
    "get_supplement_log": (
        tools.supplement_log,
        "Журнал приёма добавок за период (date_from, date_to - YYYY-MM-DD, до 92 дней): id, "
        "item_id, name, date, taken_at, dose (null - по норме добавки), unit, note. "
        "kind = med - приёмы курсов (без kind - добавок). Добавки отмечает пользователь "
        "командами coach supplement take / untake, курсы - только в пульте.",
    ),
    "get_meds": (
        tools.meds,
        "Курсы витаминов, минералов, электролитов и безрецептурных средств: name, kind "
        "(vitamin/mineral/electrolyte/otc), dose, unit, schedule, slot (breakfast/snack/dinner - "
        "приём пищи, morning/evening - рутина, null - без слота), time_note, start_date, "
        "end_date (null - бессрочно), note, pvt_after_min (замер реакции через N мин после "
        "приёма; null - не замерять). date - YYYY-MM-DD: только курсы этого дня "
        "(training_day/before/after - только если в этот день есть тренировка); без дат - "
        "все живые курсы, в т.ч. закончившиеся. С date у каждого курса taken - за этот день есть "
        "приём (отмечает пользователь в пульте или coach med take). date_from и date_to вместе "
        "(без date, до 92 дней) - счёт приёма: курсы, положенные в периоде до вчера, с "
        "planned_days, taken_days, missed_days, missed_dates (сегодня не считается). "
        "Меняет пользователь командами coach med.",
    ),
    "get_food_pending": (
        tools.food_pending,
        "Записи еды без КБЖУ за все дни (для /coach-food).",
    ),
    "save_food_nutrition": (
        tools.save_food_nutrition,
        "Записать КБЖУ (kcal, protein_g, fat_g, carbs_g — на всю порцию записи) для записи "
        "еды без КБЖУ по food_id; посчитанные не меняет. groups обязателен: список ключей "
        "групп продуктов записи (" + ", ".join(FOOD_GROUPS) + "); нет групп - пустой список; "
        "неизвестный ключ - отказ.",
    ),
    "get_food_without_groups": (
        variety.food_without_groups,
        "Записи еды с КБЖУ, но без групп продуктов, за период (start, end - YYYY-MM-DD): "
        "id, logged_at, text, kcal; старые первыми. Для дозаписи групп старым записям.",
    ),
    "save_food_groups": (
        variety.save_food_groups,
        "Записать группы продуктов (groups - ключи как в save_food_nutrition, не пустой список) "
        "записи еды, у которой КБЖУ уже есть, а групп нет. КБЖУ не меняет; размеченную запись "
        "не меняет.",
    ),
    "create_meal_offers": (
        meal.create_meal_offers,
        "Варианты блюд к пункту еды (kind meal) event_id за день date для окна еды пульта; "
        "прежние варианты пункта за день заменяются. offers - от 1 до 5: {name, items, groups}; "
        "items - до 12 строк {what, qty, kcal, protein_g, fat_g, carbs_g} на порцию (итоги "
        "считает сервер); groups - ключи групп продуктов (" + ", ".join(FOOD_GROUPS) + "). "
        "Съесть вариант пользователь жмёт в пульте: запись еды получит КБЖУ и группы сразу.",
    ),
    "cancel_meal_offers": (
        meal.cancel_meal_offers,
        "Снять варианты блюд пункта еды event_id за день date; нет вариантов - не ошибка.",
    ),
    "create_draft_workout": (
        tools.create_draft_workout,
        "Записать тренировку плана черновиком (draft). sport: strength / mobility / run / "
        "bike / swim; date - YYYY-MM-DD; name - название; spec - объект, форма зависит от sport. "
        "Необязательно везде: estimated_duration_secs (секунды), у упражнения или шага "
        "title (название по-русски для телефона) и note (заметка). "
        'strength: {"exercises": [{"category": "BENCH_PRESS", "exercise": '
        '"BARBELL_BENCH_PRESS", "sets": 3, "reps": 8, "rest_seconds": 90, "weight_kg": 40, '
        '"title": "Жим лёжа"}]} - category и exercise обязательны, это коды каталога Garmin '
        "(SQUAT / BARBELL_BACK_SQUAT, ROW / BARBELL_ROW и т.п.); упражнение - sets подходов "
        "с отдыхом. У упражнения reps (повторы) или seconds (статика на время: планка, вис), "
        "ровно одно; weight_kg обязателен, для планки 0. "
        'mobility (растяжка): {"steps": [{"exercise": "STRETCH_CAT_COW", "seconds": 40, '
        '"description": "Техника по-русски, коротко", "title": "Кошка-корова"}]} - exercise '
        "обязателен, код STRETCH_* / WARM_UP_* каталога Garmin, description обязателен. "
        'run / bike / swim: {"steps": [{"type": "warmup", "seconds": 600}, {"type": '
        '"interval", "meters": 5000, "pace_sec_per_km": [360, 330], "note": "ровно"}, '
        '{"type": "cooldown", "seconds": 300}]} - type: warmup / interval / recovery / '
        "cooldown / rest; шаг - seconds или meters; pace_sec_per_km - [медленнее, быстрее], "
        "сек на км. Для телефона беговые шаги лучше задавать по времени (seconds). "
        "Кладёт пункт в очередь решений.",
    ),
    "cancel_draft_workout": (
        tools.cancel_draft_workout,
        "Отменить черновик тренировки по id (только draft; утверждённые и отправленные нельзя); "
        "снимает его пункт очереди решений.",
    ),
    "get_workout_link": (
        links.workout_link,
        "Ссылка на страницу-плеер с тренировкой плана по id (для телефона без часов; "
        "отменённые нельзя). time - HH:MM, необязательно, для календаря. "
        "Ответ: поля workout_id, name, date, url, length и картинка с QR-кодом ссылки. "
        "Покажи url пользователю как есть, не сокращай и не меняй; QR - отсканировать "
        "камерой телефона. Для телефона беговые шаги лучше по времени, а не по метрам. "
        "Ссылка длиннее 2000 символов - ошибка: сократи "
        "заметки и названия или раздели тренировку.",
    ),
    "create_draft_event": (
        agenda.create_draft_event,
        "Записать событие календаря черновиком (draft). kind: training / practice / rest / sleep / "
        "checkin / task / focus / meal (focus и meal без категории); title - название; "
        "start_at, end_at - местное время YYYY-MM-DDTHH:MM "
        "(день начала от 30 дней назад до 366 вперёд, с repeat - до 14; не длиннее 24 часов). "
        "category "
        "(work / personal / hobby / rest) - как событие считается в нагрузке: у rest и sleep по "
        "умолчанию rest, у task обязательна, у training / practice / checkin не задаётся. "
        "alarm_min - за сколько минут напомнить; repeat=daily / weekly / biweekly - только у "
        "checkin, не два на одно время суток с пересечением по дням; "
        "workout_id / practice_id - связь с тренировкой плана или практикой; "
        f"note - заметка до {MAX_NOTE} знаков; "
        "all_day - на весь день; survey - у checkin обязателен: evening / feel / focus / none / "
        "who5 или form:<имя> активной формы (get_forms); у остальных видов - только "
        "form:<имя>. Ответ: draft_id. В календарь кладёт "
        "пользователь командой coach event write.",
    ),
    "create_day_plan": (
        agenda.create_day_plan,
        "План дня черновиками (draft) за один вызов. date - день (сегодня: блоки только после "
        "текущего времени). Занято: события календаря и события тренера дня (кроме checkin). "
        "Порядок: тренировка, готовка и завтрак, перекус, отдых, готовка и ужин, инбокс, tasks, "
        "фокус; Инбокс - задача work 20 мин после завтрака и после отдыха, не в сб/вс; за "
        "каждым инбоксом - фокус 60 мин; Перед фокусом, Душ, Утренняя рутина, Вечерняя рутина; "
        "готовка 30 мин вплотную к еде; блоки не пересекаются, "
        "фокуса в сб/вс и после 19:00 нет. tasks - список {title, minutes, category}, только "
        "задачи, названные пользователем; туду не брать "
        "(category по умолчанию work в будни, personal в сб/вс и отпуск); training_at HH:MM - "
        "время тренировки плана дня; day_start, day_end (00:00 - полночь), breakfast_at, snack_at, "
        "dinner_at - HH:MM, переопределяют рамку дня. day_off: не задан - по отпуску из "
        "coach off (vacation в сводке), true - выходной, false - рабочий; будни отпуска - без "
        "инбокса и фокуса, tasks по умолчанию personal, в ответе day_off: true. "
        "Ответ: date, drafts (draft_id, kind, title, "
        "start_at, end_at, category), skipped (что не поставлено и почему), busy. На день уже "
        "есть focus/meal - ничего не создаёт, ответ already_planned с id. В календарь кладёт "
        "пользователь командой coach event write; лишнее - coach event cancel.",
    ),
    "cancel_draft_event": (
        agenda.cancel_draft_event,
        "Отменить черновик события календаря по id (только draft; записанные в календарь нельзя).",
    ),
    "move_draft_event": (
        agenda.move_draft_event,
        "Перенести событие календаря на новое начало start_at (YYYY-MM-DDTHH:MM, длительность та "
        "же). Черновик (draft) двигается сразу. Записанное в календарь (written) не трогает: "
        "ответ command - готовая команда coach event move, покажи её пользователю, выполняет он. "
        "Повторяющееся не двигается: снять и поставить заново.",
    ),
    "propose_phase": (
        tools.propose_phase,
        "Предложить фазу (proposed); принимает пользователь. Кладёт пункт в очередь решений.",
    ),
    "propose_habit": (
        habits.propose_habit,
        "Предложить привычку черновиком (draft) - только после согласия пользователя на название; "
        "unit - единица числа (мл, шагов) или null, reason - зачем, коротко. "
        "Кладёт пункт в очередь решений; принимает пользователь: coach decide done или пульт.",
    ),
    "create_form": (
        forms.create_form,
        "Завести форму для событий календаря - только после «да» пользователя на показанный "
        "состав. name - латиница, цифры, _, с буквы, до 24 знаков, не feel/evening/focus/none/"
        "who5; title - название до 24 знаков; fields - от 1 до 8 полей {key, type, label до 40 "
        "знаков, required (true/false, по умолчанию true), unit, min, max, low, high, options}. "
        "type: number (границы min, max; unit - единица до 8 знаков, только у number), scale "
        "(целое 1-5; обязательны полюса low и high до 24 знаков; ключ score - «Самочувствие», "
        "пишется и в журнал самочувствия, полюсов у него нет; готовые шкалы пульта mood, stress, "
        "irritability, thoughts, hindrance, valuable, fatigue - только вместе с score, в ту же "
        "запись; focus, fatigue, effort - только все три, в журнал фокуса; у готовых шкал "
        "полюсов нет, required только true), yesno, choice (options - от 2 до "
        "6 вариантов, каждый до 24 знаков, выбирается один), multi (options - от 2 до 8 "
        "вариантов, до 24 знаков, отмечается несколько, ответ - список). "
        "Форма не правится: новая или "
        "archive_form. Событие с формой: create_draft_event(survey=form:<name>).",
    ),
    "archive_form": (
        forms.archive_form,
        "Снять форму по имени: новые события с ней не создаются, созданные работают.",
    ),
    "get_forms": (
        forms.forms,
        "Активные формы: name, title, fields (список полей объектом: key, type, label, required, "
        "unit, min, max, low, high, options), created_at.",
    ),
    "get_form_log": (
        forms.form_log,
        "Ответы форм за период (date_from, date_to - YYYY-MM-DD, до 92 дней): id, date, time, "
        "event_id, form, values (ответы по ключам полей), score (оценка самочувствия, если у "
        "формы есть поле score), text. Нет строк - ответов не было. Выводов нет. Отвечает "
        "пользователь в пульте.",
    ),
}


def bind(func: Callable[..., Any], db_path: str | Path | None) -> Callable[..., Any]:
    """Инструмент без параметра conn: базу открывает на один вызов (путь: аргумент,
    $AI_COACH_DB). MCP строит схему аргументов по сигнатуре, а у tool она (*args, **kwargs),
    поэтому __signature__ копируется из func без первого параметра conn."""

    def tool(*args: Any, **kwargs: Any) -> Any:
        conn = open_db(db_path)
        try:
            return func(conn, *args, **kwargs)
        finally:
            conn.close()

    signature = inspect.signature(func)
    tool.__signature__ = signature.replace(  # type: ignore[attr-defined]
        parameters=list(signature.parameters.values())[1:]
    )
    return tool


def build_server(db_path: str | Path | None = None) -> MCPServer:
    server = MCPServer("ai-coach", instructions=INSTRUCTIONS)
    for name, (func, description) in TOOLS.items():
        server.add_tool(bind(func, db_path), name=name, description=description)
    return server


def main() -> None:
    build_server().run("stdio")
