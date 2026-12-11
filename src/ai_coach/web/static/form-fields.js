// Пульт: поля формы тренера под пунктом (число, шкала, да/нет, выбор, несколько из списка), только DOM
// (зовётся в браузере). Правила и строки — form-model.js; ответы живут в form.values вкладки.
import { el } from "./dom.js";
import { formCanSave } from "./form-model.js";
import { FIELDS } from "./marks-model.js";
import { scaleRow } from "./marks-fields.js";

const YES_NO = [
	{ label: "Да", value: true, cls: "y" },
	{ label: "Нет", value: false, cls: "n" },
];

// Ряд кнопок: labels — подписи, pressed(index) — нажата ли, toggle(index) — клик. Строка: подпись и ряд.
function optionRow(field, labels, pressed, toggle, line, changed, classes = []) {
	const buttons = [];
	const mark = () => {
		for (const [index, button] of buttons.entries()) button.setAttribute("aria-pressed", String(pressed(index)));
	};
	for (const [index, label] of labels.entries()) {
		const button = el("button", classes[index] ?? "", label);
		button.type = "button";
		button.addEventListener("click", () => {
			toggle(index);
			mark();
			changed();
		});
		buttons.push(button);
		line.append(button);
	}
	mark();
	const wrap = el("div", "sr");
	wrap.append(el("span", "", field.label), line);
	return wrap;
}

// Выбор одного значения; повторный клик снимает выбор.
function choiceRow(field, form, choices, line, changed) {
	const values = form.values;
	const labels = choices.map((choice) => choice.label);
	const pressed = (index) => choices[index].value === values[field.key];
	const toggle = (index) => {
		values[field.key] = pressed(index) ? null : choices[index].value;
	};
	return optionRow(field, labels, pressed, toggle, line, changed, choices.map((choice) => choice.cls));
}

// «Несколько из списка»: нажатие добавляет вариант в список (порядок — как в options), повторное — убирает.
function multiRow(field, form, changed) {
	const chosen = () => (Array.isArray(form.values[field.key]) ? form.values[field.key] : []);
	const pressed = (index) => chosen().includes(field.options[index]);
	const toggle = (index) => {
		const option = field.options[index];
		const now = chosen();
		form.values[field.key] = now.includes(option)
			? now.filter((item) => item !== option)
			: field.options.filter((item) => item === option || now.includes(item));
	};
	return optionRow(field, field.options, pressed, toggle, el("div", "fch"), changed);
}

// Строка числа: поле ввода и единица; значение — строка до отправки (запятая допустима).
function numberRow(field, form, changed) {
	const wrap = el("div", "sr");
	const line = el("div", "fnum");
	const input = el("input");
	input.type = "text";
	input.inputMode = "decimal";
	input.value = form.values[field.key] ?? "";
	input.addEventListener("input", () => {
		form.values[field.key] = input.value;
		changed();
	});
	line.append(input);
	if (field.unit) line.append(el("span", "h", field.unit));
	wrap.append(el("span", "", field.label), line);
	return wrap;
}

// Узел полей формы: fields — поля определения, form — черновик вкладки {values, text}, save — кнопка.
export function formFields(fields, form, save) {
	form.values ??= {};
	const box = el("div", "ff");
	const changed = () => {
		save.disabled = !formCanSave(fields, form.values);
	};
	for (const field of fields) {
		const optional = field.required === false;
		if (field.type === "number") box.append(numberRow(field, form, changed));
		else if (field.type === "yesno") box.append(choiceRow(field, form, YES_NO, el("div", "yn"), changed));
		else if (field.type === "choice") {
			const choices = field.options.map((option) => ({ label: option, value: option }));
			box.append(choiceRow(field, form, choices, el("div", "fch"), changed));
		} else if (field.type === "multi") box.append(multiRow(field, form, changed));
		else if (field.type !== "scale") box.append(el("div", "sr", "Обновите страницу: новое поле формы."));
		else {
			// готовая шкала — без своих полюсов (своя шкала формы до П15 с тем же ключом — со своими)
			const ready = Object.hasOwn(FIELDS, field.key) && field.low === undefined;
			const poles = ready ? { ...FIELDS[field.key], label: field.label } : field;
			box.append(scaleRow(poles, optional, form.values, field.key, changed));
		}
	}
	return box;
}
