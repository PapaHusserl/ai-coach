// Пульт: модель плана дня — чистые функции без DOM (тесты — tests/web/pult.test.mjs, импорт через pult.js).

import { withFormTab } from "./form-model.js";
import { isFuture, isPast, markSummary, tabsFor } from "./marks-model.js";

const WEEKDAYS = ["вс", "пн", "вт", "ср", "чт", "пт", "сб"];
export const MONTHS = [
	"января", "февраля", "марта", "апреля", "мая", "июня",
	"июля", "августа", "сентября", "октября", "ноября", "декабря",
];

// "2026-11-07T09:05:00" -> "09:05"
export function formatClock(iso) {
	return iso.slice(11, 16);
}

// "2026-11-07" -> "сб, 7 ноября"
export function formatDate(day) {
	const [year, month, date] = day.split("-").map(Number);
	const weekday = new Date(Date.UTC(year, month - 1, date)).getUTCDay();
	return `${WEEKDAYS[weekday]}, ${date} ${MONTHS[month - 1]}`;
}

// Ширина заполненной части бара, 0..100 %.
export function barPercent(elapsedMin, leftMin) {
	const total = elapsedMin + leftMin;
	if (total <= 0) return 0;
	return Math.min(100, Math.max(0, Math.round((elapsedMin / total) * 100)));
}

// "2026-11-07" + 1 -> "2026-11-08"
export function shiftDay(day, delta) {
	const [year, month, date] = day.split("-").map(Number);
	return new Date(Date.UTC(year, month - 1, date + delta)).toISOString().slice(0, 10);
}

// Идёт ли сейчас пункт: current — список {source, id} из /api/day.
export function isCurrent(current, source, id) {
	return current.some((c) => c.source === source && c.id === id);
}

// Строки дня: all_day сверху, остальные по началу; у каждой source, current, muted.
export function dayRows(view) {
	const rows = [
		...view.items.map((row) => ({ ...row, source: "item" })),
		...view.meetings.map((row) => ({ ...row, source: "meeting" })),
	];
	const marked = rows.map((row) => ({
		...row,
		current: isCurrent(view.current, row.source, row.id),
		muted: row.source === "meeting",
	}));
	const order = (a, b) => a.start_at.localeCompare(b.start_at);
	return [...marked.filter((r) => r.all_day).sort(order), ...marked.filter((r) => !r.all_day).sort(order)];
}

export const part = (min) => (min >= 60 ? `${Math.floor(min / 60)} ч ${min % 60} мин` : `${min} мин`);

// Подпись бара: "прошло 1 ч 30 мин / осталось 2 ч 0 мин".
export function barLabel(elapsedMin, leftMin) {
	return `прошло ${part(elapsedMin)} / осталось ${part(leftMin)}`;
}

const KIND_LABELS = {
	task: "задача",
	focus: "фокус",
	practice: "практика",
	rest: "отдых",
	meal: "еда",
	training: "тренировка",
	checkin: "чек-ин",
	sleep: "сон",
};

// Минуты от a до b, ISO-строки одного формата ("2026-11-07T09:05:00").
function minutesBetween(a, b) {
	return Math.round((Date.parse(b) - Date.parse(a)) / 60000);
}

// У пункта есть окно: у встречи — просмотр и правка (Р7 = 1), у пункта тренера — отметки.
export function hasWindow(row) {
	if (row.source === "meeting") return true;
	// У «Готовки» (kind meal без ключа meal) окна нет, Р7.
	const tabs = withFormTab(tabsFor(row.kind, row.survey), row.form);
	return row.source === "item" && tabs.length > 0 && (row.kind !== "meal" || row.meal != null);
}

// Заметка пункта тренера строкой; у встречи, без заметки и у пустой - "" (описание встречи - в её окне).
export function noteText(row) {
	return row.source === "item" && row.note ? row.note : "";
}

// Какой пункт раскрыт: choice — id, выбранный кликом; false — свёрнуто всё; null — раскрыт идущий.
export function openedId(choice, rows) {
	if (choice === false) return null;
	const windowed = rows.filter((row) => row.source !== "meeting" && hasWindow(row)); // окно встречи — свой выбор
	const chosen = windowed.find((row) => row.id === choice);
	return (chosen ?? windowed.find((row) => row.current))?.id ?? null;
}

// Статус прошедшего пункта с окном: красный «не заполнено», зелёная сводка или null.
function pastStatus(row) {
	if (row.due) return { text: "не заполнено", tone: "bad" };
	const summary = markSummary(row.marks, row.training?.fact, row.form);
	return summary ? { text: summary, tone: "good" } : null;
}

// Ближайший будущий пункт с окном — только на сегодняшнем дне (на чужом «через N» нет); без него undefined.
export function nextRow(rows, view) {
	if (view.date !== view.now.slice(0, 10)) return undefined;
	return rows.find((row) => row.source !== "meeting" && hasWindow(row) && !row.all_day && isFuture(row, view.now));
}

// Компактный вид для главной Джарвиса (П24): адрес с ?view=now.
export const NOW_NONE = "Сейчас ничего";
export const DAY_DONE = "На сегодня всё";
export const isCompact = (search) => new URLSearchParams(search).get("view") === "now";

// Компактный вид: идущий пункт тренера с окном и ближайший будущий с окном; нет — null.
export function compactView(rows, view) {
	const current = rows.find((row) => row.source !== "meeting" && row.current && !row.all_day && hasWindow(row)) ?? null;
	return { current, next: nextRow(rows, view) ?? null };
}

// Какой пункт раскрыт в компактном виде: выбор (см. openedId), иначе идущий, без него — ближайший.
export function compactOpenId(choice, current, next) {
	const opened = openedId(choice, [current, next].filter(Boolean));
	return opened ?? (choice === false ? null : (next?.id ?? null));
}

// Компактный вид целиком: смена раскрываемого сам собой пункта (key) сбрасывает выбор — блок открыт весь день;
// новый будущий при идущем выбор не трогает.
export function compactPick(rows, view, choice, prevKey) {
	const { current, next } = compactView(rows, view);
	const key = current ? `now:${current.id}` : `next:${next?.id ?? ""}`;
	const kept = key === prevKey ? choice : null;
	return { current, next, key, choice: kept, openId: compactOpenId(kept, current, next) };
}

// Статус справа в строке (Р4): {text, tone}; tone — live | good | bad | "". isNext — ближайший ли это пункт.
export function rowStatus(row, now, isNext) {
	if (row.current) return { text: "идёт", tone: "live" };
	if (row.source === "meeting") return { text: "", tone: "" };
	// Окна нет, но ответа нет: прошедший чек-ин или сон с потерянной формой всё равно красный.
	if (!hasWindow(row)) return row.due && isPast(row, now) ? { text: "не заполнено", tone: "bad" } : { text: "", tone: "" };
	const known = isPast(row, now)
		? pastStatus(row)
		: isNext && { text: `через ${part(minutesBetween(now, row.start_at))}`, tone: "" };
	return known || { text: KIND_LABELS[row.kind] ?? "", tone: "" };
}

// Бар текущего пункта: {percent, elapsedMin, leftMin, until}; у пункта на весь день бара нет (null).
export function itemProgress(row, now) {
	if (row.all_day) return null;
	const total = minutesBetween(row.start_at, row.end_at);
	const elapsedMin = Math.min(Math.max(minutesBetween(row.start_at, now), 0), total);
	const percent = Math.round((elapsedMin / total) * 100);
	return { percent, elapsedMin, leftMin: total - elapsedMin, until: formatClock(row.end_at) };
}
