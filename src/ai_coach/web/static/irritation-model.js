// Пульт: модель замера раздражения 0–10 до и после практики (Н57д, Р9) — чистые функции, без DOM.
// Тесты — tests/web/marks.test.mjs и marks-irritation.test.mjs (через реэкспорт marks-model.js).

// Края шкалы — слова Влада (plan-n57.md, ответы 2026-12-14).
export const IRRITATION = { low: "спокоен", high: "всё бесит", max: 10 };

const isScore = (value) => Number.isInteger(value) && value >= 0 && value <= IRRITATION.max;

// Оба числа — целые 0–10.
export function pairReady(form) {
	return isScore(form.before) && isScore(form.after);
}

// Строка замера: «раздражение 6 → 3».
export function irritationLine(irr) {
	return `раздражение ${irr.before} → ${irr.after}`;
}

// Строка истории пункта; замера нет — пусто.
export function irritationRows(marks) {
	const irr = marks.irritation;
	return irr ? [{ at: irr.logged_at, tab: "irritation", text: `Раздражение ${irr.before} → ${irr.after}` }] : [];
}
