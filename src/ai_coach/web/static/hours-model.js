// Строка «записано: …» окна вечернего чек-ина: часы, уже записанные за день, и тело кнопки
// «Сохранить часы»; чистые функции.
import { hoursValue } from "./marks-model.js";

const NAMES = [
	["work", "работа"],
	["hobby", "хобби"],
	["rest", "отдых"],
];

// Тело POST /api/hours: дата и заполненные поля черновика form; ничего не заполнено — null.
export function hoursPayload(day, form) {
	const body = { date: day };
	for (const [key] of NAMES) {
		const hours = hoursValue(form[key]);
		if (hours !== null) body[key] = hours;
	}
	return Object.keys(body).length > 1 ? body : null;
}

// hours — {work, hobby, rest} (только записанные); пусто, null или undefined — "".
export function hoursLine(hours) {
	const parts = NAMES.filter(([key]) => hours?.[key] != null).map(([key, name]) => `${name} ${hours[key]} ч`);
	return parts.length ? `записано: ${parts.join(" · ")}` : "";
}
