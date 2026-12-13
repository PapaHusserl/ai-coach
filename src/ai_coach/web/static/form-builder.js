// Пульт: конструктор своей формы в блоке «Формы» (П16ж, Р25–Р27, зовётся в браузере).

import { el } from "./dom.js";
import { createPayload, draftProblem, FIELD_TYPES, FORM_LIMITS, newField, optionsMost, TYPE_LABELS } from "./forms-model.js";
import { postJson } from "./post.js";
import { toast } from "./toast.js";

let active = null;

// Открыт ли конструктор: таймер пульта не перерисовывает блок, пока он открыт.
export function builderBusy() {
	return Boolean(active?.root.isConnected);
}

// Предела в input нет (maxLength считает эмодзи за два знака): причину покажет строка под «Создать».
function textInput(value, placeholder, onChange) {
	const input = el("input");
	input.type = "text";
	input.value = value;
	input.placeholder = placeholder;
	input.addEventListener("input", () => onChange(input.value));
	return input;
}

function numberInput(value, placeholder, onChange) {
	const input = el("input");
	input.type = "number";
	input.value = value;
	input.placeholder = placeholder;
	// Браузер не разобрал ввод («1,5» в Safari): value пустое — это не «нет границы», а не число.
	input.addEventListener("input", () => onChange(input.validity?.badInput ? "?" : input.value));
	return input;
}

function smallButton(text, onClick) {
	const button = el("button", "", text);
	button.type = "button";
	button.addEventListener("click", onClick);
	return button;
}

function typeRow(state, field) {
	const row = el("div", "chips");
	for (const type of FIELD_TYPES) {
		const button = smallButton(TYPE_LABELS[type], () => {
			field.type = type;
			state.redraw();
		});
		const on = field.type === type;
		button.classList.toggle("on", on);
		button.setAttribute("aria-pressed", String(on));
		row.append(button);
	}
	return row;
}

function optionRows(state, field) {
	const nodes = field.options.map((option, index) => {
		const row = el("div", "builder-option");
		const input = textInput(option, `Вариант ${index + 1}`, (value) => {
			field.options[index] = value;
			state.check();
		});
		const drop = smallButton("✕", () => {
			field.options.splice(index, 1);
			state.redraw();
		});
		row.append(input, drop);
		return row;
	});
	const more = smallButton("+ вариант", () => {
		field.options.push("");
		state.redraw();
	});
	more.hidden = field.options.length >= optionsMost(field.type);
	return [...nodes, more];
}

function ownProps(state, field) {
	const set = (name) => (value) => {
		field[name] = value;
		state.check();
	};
	if (field.type === "number") {
		// Неразобранная граница («?») после перерисовки видна пустой — и считается пустой.
		for (const name of ["min", "max"]) if (field[name] === "?") field[name] = "";
		const row = el("div", "builder-row");
		row.append(
			textInput(field.unit, "единица", set("unit")),
			numberInput(field.min, "от", set("min")),
			numberInput(field.max, "до", set("max")),
		);
		return [row];
	}
	if (field.type === "scale") {
		const row = el("div", "builder-row");
		row.append(
			textInput(field.low, "полюс 1", set("low")),
			textInput(field.high, "полюс 5", set("high")),
		);
		return [row];
	}
	return field.type === "yesno" ? [] : optionRows(state, field);
}

function fieldCard(state, field, index) {
	const card = el("div", "builder-field");
	const head = el("div", "form-head");
	head.append(
		el("span", "form-title", `Поле ${index + 1}`),
		smallButton("✕", () => {
			state.draft.fields.splice(index, 1);
			state.redraw();
		}),
	);
	const label = textInput(field.label, "Подпись", (value) => {
		field.label = value;
		state.check();
	});
	const required = el("input");
	required.type = "checkbox";
	required.checked = field.required;
	required.addEventListener("change", () => {
		field.required = required.checked;
	});
	const wrap = el("label", "builder-check");
	wrap.append(required, el("span", "", "обязательное"));
	card.append(head, typeRow(state, field), label, wrap, ...ownProps(state, field));
	return card;
}

// Рисует конструктор в box; onCreated — форма заведена, onCancel — «Отмена».
export function openBuilder(box, { onCreated, onCancel }) {
	const token = { root: null };
	active = token;
	const draft = { title: "", fields: [newField()] };
	const title = textInput("", "Название формы", (value) => {
		draft.title = value;
		state.check();
	});
	const fields = el("div", "builder-fields");
	const more = smallButton("+ поле", () => {
		draft.fields.push(newField());
		state.redraw();
	});
	const problem = el("p", "builder-problem");
	const create = el("button", "", "Создать");
	create.type = "button";
	let sending = false;
	const close = () => {
		if (active === token) active = null;
	};
	const state = {
		draft,
		check() {
			const text = draftProblem(draft);
			problem.textContent = text ?? "";
			create.disabled = sending || text !== null;
			cancel.disabled = sending;
		},
		redraw() {
			fields.replaceChildren(...draft.fields.map((field, index) => fieldCard(state, field, index)));
			more.hidden = draft.fields.length >= FORM_LIMITS.fields;
			state.check();
		},
	};
	create.addEventListener("click", async () => {
		if (sending || draftProblem(draft) !== null) return;
		sending = true;
		state.check();
		const result = await postJson("/api/form", createPayload(draft));
		sending = false;
		if (!result.ok) {
			state.check();
			toast(result.text);
			return;
		}
		toast("Форма заведена");
		close();
		onCreated();
	});
	const cancel = smallButton("Отмена", () => {
		close();
		onCancel();
	});
	const actions = el("div", "form-head");
	actions.append(create, cancel);
	const root = el("div", "form-builder");
	token.root = root;
	root.append(title, fields, more, problem, actions);
	box.replaceChildren(root);
	state.redraw();
}
