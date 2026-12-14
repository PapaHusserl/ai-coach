// Пульт: модель окна отметок — чистые функции и таблицы, без DOM (тесты — tests/web/marks.test.mjs).
// Полюса шкал — слова из coach-help/wellbeing.md (тест в tests/test_skills_help.py держит расхождение).
// Окно тренировки (шаги, факт, зоны) — training-model.js.

import { formRows, lastFormLine } from "./form-model.js";
import { irritationLine, irritationRows, pairReady } from "./irritation-model.js";

export * from "./irritation-model.js";
export * from "./training-model.js";

const TABS = {
	"task": ["rating", "feel", "slip"],
	"focus": ["rating", "feel", "slip"],
	"practice": ["done", "feel", "slip", "irritation"],
	"rest": ["done", "feel", "slip"],
	"training": ["done", "feel", "slip"],
	"meal": ["food", "feel", "slip"],
};
// Вкладка чек-ина — по опроснику события (зеркало SURVEY_MARKS в web/survey.py, сверяет тест).
const SURVEY_TABS = {
	evening: ["checkin"],
	feel: ["feel"],
	focus: ["rating"],
	none: ["done"],
	who5: ["who5"],
};
// Пять утверждений WHO-5 и подписи ответов 0–5 по порядку — дословно из coach-help/who5.md (сверяет тест).
// Тексты — © ВОЗ, CC BY-NC-SA 3.0 IGO (WHO-UCN-MSD-MHE-2024.01); перевод ВОЗ, вариант 1999 г.
export const WHO5_ITEMS = [
	"Я чувствую себя бодрой(-ым) и в хорошем настроении.",
	"Я чувствую себя спокойной(-ым) и раскованной(-ым).",
	"Я чувствую себя активной(-ым) и энергичной(-ым).",
	"Я просыпаюсь и чувствую себя свежей(-им) и отдохнувшей(-им).",
	"Каждый день со мной происходят вещи, представляющие для меня интерес.",
];
export const WHO5_LABELS = [
	"никогда",
	"некоторое время",
	"менее половины времени",
	"более половины времени",
	"большую часть времени",
	"всё время",
];
export const WHO5_NAMES = ["q1", "q2", "q3", "q4", "q5"];
export const TAB_LABELS = {
	food: "Что съел",
	rating: "Оценка",
	feel: "Самочувствие",
	slip: "Срыв",
	done: "Сделал",
	checkin: "Чек-ин",
	who5: "WHO-5",
	irritation: "Раздражение",
};
export const FIELDS = {
	focus: { label: "Фокус", low: "рассеян", high: "полностью собран" },
	fatigue: { label: "Усталость", low: "свеж", high: "выжат" },
	effort: { label: "Усилие", low: "легко взялся", high: "через силу" },
	score: { label: "Самочувствие", low: "плохо", high: "отлично" },
	mood: { label: "Настроение", low: "плохое", high: "отличное" },
	stress: { label: "Стресс", low: "нет", high: "сильный" },
	irritability: { label: "Раздражительность", low: "спокоен", high: "всё бесит" },
	thoughts: { label: "Мысли о работе вечером", low: "не думал", high: "всё время" },
	hindrance: { label: "Помехи", low: "почти не было", high: "весь день" },
	valuable: { label: "Ценность сделанного", low: "почти ничего", high: "всё ценное" },
};
export const TAB_FIELDS = {
	rating: ["focus", "fatigue", "effort"],
	feel: ["score"],
	checkin: ["score", "mood", "stress", "fatigue", "irritability", "thoughts", "hindrance", "valuable"],
};
// Обязательные шкалы вкладки; остальные из TAB_FIELDS — по желанию (повторный клик снимает).
export const REQUIRED = {
	rating: ["focus", "fatigue", "effort"],
	feel: ["score"],
	checkin: ["score", "mood", "stress", "irritability"],
};
export const HOURS = { work: "Работа, ч", hobby: "Хобби, ч", rest: "Отдых, ч" };
export const FLOW_CHOICES = [
	{ label: "Да", flow: 1 },
	{ label: "Нет", flow: 0 },
];
export const DONE_CHOICES = [
	{ label: "Сделал", done: 1 },
	{ label: "Пропустил", done: 0 },
	{ label: "Снять отметку", done: null },
];
// Ошибки про пункт сервер пишет текстом; остальные — протокольные (Р10).
const ITEM_ERRORS = [
	"Пункт ещё не начался",
	"Пункта в этот день нет",
	"У этого пункта пока нет окна",
	"Текст не может быть пустым",
	"Часы (",
	"WHO-5 за день уже",
	"Ответ формы не принят",
];

// Вкладки окна пункта по его типу (у чек-ина — по опроснику, нет — вечерний); пусто — окна нет.
// Форма (survey = form:<имя>) — вкладка form: у чек-ина и сна единственная, у остальных последняя.
export function tabsFor(kind, survey = null) {
	const own = (kind === "checkin" ? SURVEY_TABS[survey ?? "evening"] : TABS[kind]) ?? [];
	return survey?.startsWith("form:") ? [...own, "form"] : own;
}

// Подпись вкладки: у тренировки «Сделал» называется «Итог» (над ним шаги или факт); у формы — её название, берёт marks.js.
export function tabLabel(kind, tab) {
	return kind === "training" && tab === "done" ? "Итог" : TAB_LABELS[tab];
}

// Прошёл ли пункт: конец не позже now (ISO-строки одного формата).
export function isPast(row, now) {
	return row.end_at <= now;
}

export function isFuture(row, now) {
	return row.start_at > now;
}

const FACT_WORDS = { done: "✓ по плану", different: "выполнено иначе" };

// Краткая отметка в строке пункта: последняя оценка, «сделал / пропустил» и факт Garmin тренировки
// (без отметки «сделал»); без них — последнее самочувствие; затем последний ответ формы пункта form.
export function markSummary(marks, fact = null, form = null) {
	const parts = [];
	const last = marks.ratings.at(-1);
	if (last) parts.push(`${last.focus}/${last.fatigue}/${last.effort}`);
	if (marks.food.length) parts.push("съел");
	if (marks.done) parts.push(marks.done.done === 1 ? "сделал" : "пропустил");
	else if (fact && FACT_WORDS[fact.kind]) parts.push(FACT_WORDS[fact.kind]);
	const feel = marks.feel?.at(-1);
	if (parts.length === 0 && feel) parts.push(`самочувствие ${feel.score}`);
	const irr = marks.irritation && irritationLine(marks.irritation);
	return [...parts, irr, lastFormLine(marks, form)].filter(Boolean).join(" · ");
}

// Что записано у пункта еды: тексты записей через запятую; нет записей — "".
export function foodSummary(meal) {
	return meal.food.map((r) => r.text).join(", ");
}

const NUTRIENTS = ["kcal", "protein_g", "fat_g", "carbs_g"];

// Итоги варианта блюда: сумма строк состава по ккал, белку, жирам, углеводам.
export function offerTotals(offer) {
	const sum = (key) => offer.items.reduce((total, item) => total + item[key], 0);
	return Object.fromEntries(NUTRIENTS.map((key) => [key, sum(key)]));
}

const round1 = (value) => Math.round(value * 10) / 10;

// Строки таблицы варианта: состав (Что · Сколько · Ккал · Б · Ж · У) и подвал — «Итого» и, если цель дня
// есть, «Останется на день» (ккал, белок, жиры, углеводы за вычетом варианта).
export function offerRows(offer, remaining) {
	const rows = offer.items.map((i) => [i.what, i.qty, i.kcal, i.protein_g, i.fat_g, i.carbs_g].map(String));
	const total = offerTotals(offer);
	const foot = [["Итого", "", ...NUTRIENTS.map((key) => String(round1(total[key])))]];
	if (remaining) {
		const left = NUTRIENTS.map((key) => String(round1(remaining[key] - total[key])));
		foot.push(["Останется на день", "", ...left]);
	}
	return { rows, foot };
}

// Остаток дня для окна еды; meal.remaining null — цели нет (профиль не заполнен).
export function remainingText(meal) {
	const left = meal.remaining;
	if (!left) return "Цель на день не задана.";
	const [kcal, protein, fat, carbs] = [left.kcal, left.protein_g, left.fat_g, left.carbs_g].map(Math.round);
	const head = kcal < 0 ? `Перебор ${-kcal} ккал` : `Осталось на день ${kcal} ккал`;
	const parts = [head, `белок ${protein} г`, `жир ${fat} г`, `углеводы ${carbs} г`];
	if (left.pending_count > 0) parts.push(`без КБЖУ: ${left.pending_count}`);
	return parts.join(" · ");
}

// «Самочувствие 4, настроение 3, стресс 2, усталость 4, раздражительность 2»: пустые не выводятся.
const FEEL_HEAD_WORDS = [
	["mood", "настроение"],
	["stress", "стресс"],
	["fatigue", "усталость"],
	["irritability", "раздражительность"],
];

function feelHead(r) {
	const given = FEEL_HEAD_WORDS.filter(([key]) => r[key] != null);
	return [`Самочувствие ${r.score}`, ...given.map(([key, word]) => `${word} ${r[key]}`)].join(", ");
}

// Все отметки пункта по времени: {time: "HH:MM", tab, text}.
export function historyRows(marks, form = null, oldForms = {}) {
	const withText = (head, text) => (text ? `${head} — ${text}` : head);
	const rows = [
		...marks.ratings.map((r) => ({
			at: r.logged_at,
			tab: "rating",
			text: withText(`Оценка ${r.focus}/${r.fatigue}/${r.effort}`, r.text),
		})),
		...marks.feel.map((r) => ({
			at: r.logged_at,
			tab: "feel",
			text: withText(feelHead(r), r.text),
		})),
		...marks.slips.map((r) => ({ at: r.logged_at, tab: "slip", text: withText("Срыв", r.text) })),
		...marks.food.map((r) => ({ at: r.logged_at, tab: "food", text: `Съел — ${r.text}` })),
		...formRows(marks, form, withText, oldForms),
		...irritationRows(marks),
	];
	if (marks.done) {
		const word = marks.done.done === 1 ? "Сделал" : "Пропустил";
		rows.push({ at: marks.done.logged_at, tab: "done", text: word });
	}
	rows.sort((a, b) => a.at.localeCompare(b.at));
	return rows.map((r) => ({ time: r.at.slice(11, 16), tab: r.tab, text: r.text }));
}

const SAVE_CHECKS = {
	food: (form) => (form.text ?? "").trim() !== "",
	who5: (form) => WHO5_NAMES.every((name) => Number.isInteger(form[name])),
	irritation: pairReady,
};

// Можно ли сохранять вкладку: у шкал выбраны все значения, у еды — непустой текст.
export function canSave(tab, form) {
	const own = SAVE_CHECKS[tab];
	if (own) return own(form);
	return (REQUIRED[tab] ?? []).every((name) => Number.isInteger(form[name]));
}

// Часы из поля ввода: "6,5" -> 6.5; пусто или не число -> null.
export function hoursValue(raw) {
	const text = String(raw ?? "").trim().replace(",", ".");
	const value = text === "" ? Number.NaN : Number(text);
	return Number.isFinite(value) ? value : null;
}

const SCREEN_MISSING = {
	config: "экран: не настроен",
	silent: "экран: ActivityWatch не отвечает",
	empty: "экран: за день пусто",
};

function hoursText(value) {
	return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

// Строка над часами чек-ина: «экран: работа 4.2 ч · хобби 0.8 ч» (браузер — если больше нуля) или причина.
export function screenHint(view) {
	if (view.missing) return SCREEN_MISSING[view.missing];
	const parts = [`работа ${hoursText(view.work)} ч`, `хобби ${hoursText(view.hobby)} ч`];
	if (view.browser > 0) parts.push(`браузер ${hoursText(view.browser)} ч`);
	return `экран: ${parts.join(" · ")}`;
}

// Что кнопка «подставить» кладёт в поля: работа и хобби с одним знаком, «Отдых» не трогает.
export function screenFill(view) {
	return { work: Math.round(view.work * 10) / 10, hobby: Math.round(view.hobby * 10) / 10 };
}

// Часы и погружение чек-ина: пустые поля не уходят.
function checkinFields(form) {
	const fields = {};
	for (const name of Object.keys(HOURS)) {
		const hours = hoursValue(form[name]);
		if (hours !== null) fields[name] = hours;
	}
	if (form.flow === 0 || form.flow === 1) fields.flow = form.flow;
	return fields;
}

// Тело POST /api/mark: числа — числами, пустые поля не уходят.
export function buildPayload(tab, form) {
	const payload = { event_id: form.event_id, date: form.date, mark: tab };
	if (tab === "food" && Number.isInteger(form.offer_id)) return { ...payload, offer_id: form.offer_id };
	if (tab === "irritation") return { ...payload, before: Number(form.before), after: Number(form.after) };
	if (tab === "who5") {
		for (const name of WHO5_NAMES) payload[name] = Number(form[name]);
	}
	for (const name of TAB_FIELDS[tab] ?? []) {
		if (REQUIRED[tab].includes(name) || Number.isInteger(form[name])) payload[name] = Number(form[name]);
	}
	if (tab === "checkin") Object.assign(payload, checkinFields(form));
	if (tab === "done") payload.done = form.done === null ? null : Number(form.done);
	const text = (form.text ?? "").trim();
	if (text) payload.text = text;
	return payload;
}

// Строка замера WHO-5 дня: «WHO-5: 72».
export function who5Line(view) {
	return `WHO-5: ${view.score}`;
}

// Строка вкладки WHO-5, когда замер дня уже есть: «WHO-5 за день: 72».
export function who5DayLine(view) {
	return `WHO-5 за день: ${view.score}`;
}

// Что показать при ошибке: про пункт — текст сервера, остальное — «ошибка пульта (код N)».
export function errorText(status, text) {
	if (status === 400 && ITEM_ERRORS.some((start) => text.startsWith(start))) return text;
	return `Не сохранилось, ошибка пульта (код ${status}).`;
}
