// Пульт: поля вкладки «Раздражение» у пункта «практика» (Н57д) — «до» и «после» 0–10, только DOM.
// Тексты и правила — marks-model.js; значения живут в форме вкладки (before, after).
import { el } from "./dom.js";
import { IRRITATION } from "./irritation-model.js";
import { canSave } from "./marks-model.js";

// Целое из поля; пусто — null, не целое — NaN (canSave не пустит, пустым не считается).
function score(raw) {
	const text = String(raw ?? "").trim();
	if (text === "") return null;
	return /^-?\d+$/.test(text) ? Number(text) : Number.NaN;
}

// Поле 0–10 с подписью; ввод кладёт число в form[name].
export function scoreInput(label, value, onValue) {
	const wrap = el("label", "irr-field");
	const input = el("input", "irr-score");
	input.type = "number";
	input.min = "0";
	input.max = String(IRRITATION.max);
	input.step = "1";
	if (Number.isInteger(value)) input.value = String(value);
	const update = () => onValue(score(input.value));
	input.addEventListener("input", update);
	input.addEventListener("change", update);
	wrap.append(el("span", "", label), input);
	return { wrap, input };
}

// Подсказка краёв шкалы.
export function irritationHint() {
	return el("p", "hint", `Раздражение: 0 — ${IRRITATION.low} · ${IRRITATION.max} — ${IRRITATION.high}`);
}

// Узел полей: form — форма вкладки irritation, save — кнопка «Сохранить».
export function irritationFields(form, save) {
	const box = el("div", "irr");
	box.append(irritationHint());
	for (const [name, label] of [["before", "до"], ["after", "после"]]) {
		const { wrap } = scoreInput(label, form[name], (value) => {
			form[name] = value;
			save.disabled = !canSave("irritation", form);
		});
		box.append(wrap);
	}
	return box;
}
