// Компактный вид пульта для главной Джарвиса (П24, ?view=now): «Сейчас» и «Дальше», DOM. Модель — pult-model.js.

import { el } from "./dom.js";
import { unmountMarks } from "./marks.js";
import { compactPick, DAY_DONE, NOW_NONE } from "./pult-model.js";

// state — {choice, key} от прошлой отрисовки; makeRow(row, next, openId) — строка пункта, как в полном виде.
// Возвращает новый {choice, key}.
export function compactRender(rows, view, state, makeRow) {
	const { current, next, openId, choice, key } = compactPick(rows, view, state.choice, state.key);
	if (openId === null) unmountMarks();
	const nodes = [el("li", "cap", "Сейчас")];
	nodes.push(current ? makeRow(current, next, openId) : el("li", "empty", NOW_NONE));
	if (next) nodes.push(el("li", "cap", "Дальше"), makeRow(next, next, openId));
	else if (!current) nodes.push(el("li", "empty", DAY_DONE));
	document.getElementById("rows").replaceChildren(...nodes);
	return { choice, key };
}
