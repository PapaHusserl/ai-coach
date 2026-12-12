// Пульт: шкала дня — чистые функции без DOM (тесты — tests/web/scale.test.mjs).

const DAY_MIN = 1440;
const EMPTY_FRAME = { start: 480, end: 1320 }; // пустой день: 08:00–22:00 (Р13)
const MARGIN = 60; // рамка бара ± 1 ч (Р1)
const NEW_MIN = 30; // новый пункт — всегда 30 минут (Р5)
const MIN_SPAN = 5;

// "2026-11-09T09:00:00" -> минуты от эпохи (по часам записи, без пояса)
const stamp = (iso) => Date.parse(`${iso.slice(0, 19)}Z`) / 60000;
const dayStamp = (day) => Date.parse(`${day}T00:00:00Z`) / 60000;
const isoAt = (minutes) => new Date(minutes * 60000).toISOString().slice(0, 19);

// Рамка шкалы: пункты и встречи (без all_day) ± 1 ч, в пределах суток; пустой день — 08:00–22:00.
export function frameOf(view) {
	const base = dayStamp(view.date);
	const rows = [...view.items, ...view.meetings].filter((row) => !row.all_day);
	if (rows.length === 0) return { ...EMPTY_FRAME };
	const start = Math.min(...rows.map((row) => stamp(row.start_at))) - base - MARGIN;
	const end = Math.max(...rows.map((row) => stamp(row.end_at))) - base + MARGIN;
	return { start: Math.max(start, 0), end: Math.min(end, DAY_MIN) };
}

// Минута рамки под x пикселей полосы шириной width; за краем — край рамки.
export function minuteAt(x, width, frame) {
	const inside = Math.min(Math.max(x, 0), width);
	return frame.start + ((frame.end - frame.start) * inside) / width;
}

export const snap = (min, step) => Math.round(min / step) * step;

// Положение блока в процентах рамки.
export function blockBox(row, frame) {
	const length = frame.end - frame.start;
	const begin = stamp(row.start_at);
	const from = begin - dayStamp(row.start_at.slice(0, 10)) - frame.start;
	return { left: (100 * from) / length, width: (100 * (stamp(row.end_at) - begin)) / length };
}

// Новые времена блока после сдвига на deltaMin минут: move — оба конца, resize — только конец (≥ 5 мин);
// всё внутри суток начала строки.
export function dragOutcome(mode, row, deltaMin) {
	const begin = stamp(row.start_at);
	const end = stamp(row.end_at);
	const dayStart = dayStamp(row.start_at.slice(0, 10));
	const dayEnd = dayStart + DAY_MIN; // границы суток строки: за них блок не уходит
	if (mode === "move") {
		const shift = Math.min(Math.max(deltaMin, dayStart - begin), Math.max(dayEnd - end, 0));
		return { start_at: isoAt(begin + shift), end_at: isoAt(end + shift) };
	}
	return { start_at: row.start_at, end_at: isoAt(Math.min(Math.max(end + deltaMin, begin + MIN_SPAN), Math.max(dayEnd, end))) };
}

// Новый пункт по клику: 30 минут от снапа, конец не позже 24:00; frame.end не ограничивает.
export function newSpan(min, frame) {
	void frame;
	const start = Math.min(snap(min, 5), DAY_MIN - NEW_MIN);
	return { start, end: start + NEW_MIN };
}

// Виды нового пункта (Р5 = 1): значение, подпись кнопки, слово по умолчанию в названии.
export const KINDS = [
	{ value: "task", label: "задача", word: "Задача" },
	{ value: "focus", label: "фокус", word: "Фокус" },
	{ value: "rest", label: "отдых", word: "Прогулка / отдых" },
	{ value: "meal", label: "еда", word: "Перекус" },
	{ value: "checkin", label: "чек-ин", word: "Чек-ин" },
];
// Опросники чек-ина (значения — SURVEYS в agenda/draft.py), подписи кнопок.
export const SURVEYS = [
	{ value: "evening", label: "вечер" },
	{ value: "feel", label: "самочувствие" },
	{ value: "focus", label: "фокус" },
	{ value: "none", label: "напоминание" },
	{ value: "who5", label: "WHO-5" },
];

// Кнопки опросников: готовые, затем формы дня [{name, title}] в порядке входа.
const formButtons = (forms) => forms.map((form) => ({ value: `form:${form.name}`, label: form.title }));
export const surveyChoices = (forms) => [...SURVEYS, ...formButtons(forms)];
// Ряд форм у задачи, фокуса, отдыха и еды (П16б Р7–Р9): «без формы» первой, затем формы дня; форм нет — ряда нет.
const withoutForm = (forms) => [{ value: "", label: "без формы" }, ...formButtons(forms)];
export const formChoices = (forms) => (forms.length ? withoutForm(forms) : []);
// Виден ли ряд форм: не у чек-ина (у него ряд опросников) и только когда формы есть (Р9, Р10).
export const formRowVisible = (kind, forms) => kind !== "checkin" && forms.length > 0;
export const CATEGORIES = ["work", "personal", "hobby"]; // только у задачи, по умолчанию work

export const COOKING = "Готовка"; // пункт еды без окна (COOKING в web/marks.py)
export const MAX_NOTE = 500; // предел заметки, знаков (П14 Р1; MAX_NOTE в agenda/draft.py)

// Тело POST create: пустое название — слово вида; category только у задачи; survey у чек-ина всегда,
// у остальных — form из ряда форм, только «form:<имя>» (П16б); заметка — только непустая.
export function createPayload({ kind, category, survey, form = "", title, note = "", start_at, end_at }) {
	const word = KINDS.find((item) => item.value === kind).word;
	const text = note.trim();
	const body = { action: "create", kind, title: title.trim() || word, start_at, end_at, ...(text && { note: text }) };
	if (kind === "checkin") return { ...body, survey };
	// «Готовка» окна не имеет (COOKING в web/marks.py) — форма ей не уходит.
	const cooking = kind === "meal" && body.title === COOKING;
	const withForm = form.startsWith("form:") && !cooking ? { ...body, survey: form } : body;
	return kind === "task" ? { ...withForm, category } : withForm;
}

// Тело POST правки заметки (П14 Р2); у повтора и не у пункта тренера правки нет — null.
export function notePayload(row, text) {
	if (row.source !== "item" || row.repeat != null) return null;
	return { action: "note", id: row.id, note: text.trim() };
}

// Смена формы у пункта тренера (П16г, Р12): только задача, фокус, отдых, еда, чек-ин; «Готовке» нет.
// Повтор разрешён (П16 Р1). "" — «без формы» → null.
export const surveyEditable = (row) =>
	row.source === "item" && KINDS.some((item) => item.value === row.kind) && !(row.kind === "meal" && row.title === COOKING);
export function surveyPayload(row, survey) {
	if (!surveyEditable(row)) return null;
	return { action: "survey", id: row.id, survey: survey || null };
}

// Подпись контрола под пунктом (Р14, Р17): опросник, форма дня, снятая форма или «+ форма».
export function surveyLabel(row, forms) {
	const survey = row.survey || null;
	if (survey?.startsWith("form:")) {
		const name = survey.slice(5);
		const live = forms.find((form) => form.name === name);
		return live ? `форма: ${live.title}` : `форма: ${row.form?.title ?? name} (снята)`;
	}
	if (row.kind === "checkin") return `опросник: ${SURVEYS.find((s) => s.value === (survey ?? "evening"))?.label ?? survey}`;
	return "+ форма";
}

// Ряд смены (Р13): у чек-ина — опросники и формы, у остальных — «без формы» и формы дня.
export const surveyEditChoices = (kind, forms) =>
	kind === "checkin" ? surveyChoices(forms) : withoutForm(forms);
// Нажатая кнопка ряда: у чек-ина NULL — вечерняя анкета.
export const surveyValue = (row) => row.survey || (row.kind === "checkin" ? "evening" : "");
export const REPEAT_NOTE = "повтор: форма сменится во все дни"; // Р16

// Повтор тренера не двигается (Н23 Р5 = 1); встреча — если сервер отдал editable (Р11 = 1).
export const locked = (row) => (row.source === "item" ? row.repeat != null : !row.editable);

const BACK_MIN = 20; // окно шкалы на телефоне: 20 мин назад (П18 Р4)
const AHEAD_MIN = 180; // и 3 ч вперёд

// Видимая часть шкалы на сенсорном экране: от now − 20 мин до now + 3 ч; ширина окна постоянна —
// у конца рамки окно упирается в конец, у начала — в начало; nowMin === null (не сегодня) — от начала.
export function viewWindow(nowMin, frame) {
	const width = BACK_MIN + AHEAD_MIN;
	const wanted = nowMin === null ? frame.start : Math.min(nowMin - BACK_MIN, frame.end - width);
	const from = Math.max(frame.start, wanted);
	return { from, to: Math.min(frame.end, from + width) };
}

// Минута «сейчас» от полуночи по view.now сервера ("YYYY-MM-DDTHH:MM…"), если это день view.date; иначе null.
export function nowMinuteOf(now, day) {
	if (typeof now !== "string" || now.slice(0, 10) !== day) return null;
	return Math.floor(stamp(now) - stamp(`${day}T00:00`));
}

// Левый край подсказки, %: над блоком, но вся подсказка шириной tipPx внутри полосы trackPx.
export function tipLeft(boxLeft, tipPx, trackPx) {
	return Math.max(0, Math.min(boxLeft, 100 - (100 * tipPx) / trackPx));
}

// Зона правого края блока под длительность, px: палец — до 24 и до половины блока, мышь — 12 и треть.
export const edgeZone = (widthPx, touch) => (touch ? Math.min(24, widthPx / 2) : Math.min(12, widthPx / 3));

// Сдвиг прокрутки, px, при котором минута minute — у левого края полосы шириной trackPx; обратная minuteAt.
export function scrollFor(minute, frame, trackPx) {
	return ((minute - frame.start) * trackPx) / (frame.end - frame.start);
}

// Линия «сейчас» в процентах рамки; вне рамки или не сегодня (null) — null.
export function nowLeft(nowMin, frame) {
	if (nowMin === null || nowMin < frame.start || nowMin > frame.end) return null;
	return (100 * (nowMin - frame.start)) / (frame.end - frame.start);
}
