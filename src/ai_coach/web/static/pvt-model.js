// Пульт: тест реакции — чистые функции без DOM (тесты — tests/web/pvt.test.mjs).
// Числа теста приходят в settings из GET /api/pvt (ai_coach.pvt), здесь не дублируются.

// Пауза до стимула, r из [0, 1): целое от isi_min_ms до isi_max_ms включительно.
export function pauseMs(settings, r) {
	const span = settings.isi_max_ms - settings.isi_min_ms + 1;
	return settings.isi_min_ms + Math.floor(r * span);
}

// Итог пробы: нажатие до стимула или быстрее порога — null (фальстарт); нет нажатия — no_response_ms.
export function trialValue(settings, shownAt, pressedAt) {
	if (pressedAt === null) return settings.no_response_ms;
	const rt = Math.min(Math.round(pressedAt - shownAt), settings.no_response_ms); // таймер мог опоздать
	return rt < settings.false_start_ms ? null : rt;
}

export const trialText = (value) => (value === null ? "Рано" : `${value} мс`);

// Прошло duration_s от начала: новая проба не начинается.
export const isOver = (settings, startedAt, now) => now - startedAt >= settings.duration_s * 1000;

// Касание — phone; клавиша, мышь, перо — browser.
export function deviceOf(event) {
	return event.type === "touchstart" || event.pointerType === "touch" ? "phone" : "browser";
}

// Клавиша-ответ: символ (пробел, буква, цифра) или Enter без Cmd, Ctrl, Alt; F5, стрелки, Shift — не ответ.
export function answerKey(event) {
	if (event.metaKey || event.ctrlKey || event.altKey) return false;
	return event.key.length === 1 || event.key === "Enter";
}

export const opensTest = (search) => new URLSearchParams(search).get("pvt") === "1";
