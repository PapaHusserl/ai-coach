import test from "node:test";
import assert from "node:assert/strict";
import { formCanSave, formLine, formPayload, withFormTab } from "../../src/ai_coach/web/static/form-model.js";

const SCORE = { key: "score", type: "scale", label: "Самочувствие" };
const TEMPERATURE = { key: "temperature", type: "number", label: "Температура", unit: "°C" };
const STOOL = { key: "stool", type: "choice", label: "Стул", options: ["норма", "жидкий"], required: false };
const FEVER = { key: "fever", type: "yesno", label: "Озноб", required: false };
const FIELDS = [SCORE, TEMPERATURE, STOOL];

test("formCanSave: без обязательного поля — нельзя", () => {
	assert.equal(formCanSave(FIELDS, { score: 4 }), false);
	assert.equal(formCanSave(FIELDS, { temperature: "37.2" }), false);
});

test("formCanSave: все обязательные заполнены — можно, необязательный пропущен", () => {
	assert.equal(formCanSave(FIELDS, { score: 4, temperature: "37.2" }), true);
});

test("formCanSave: число не числом — нельзя", () => {
	assert.equal(formCanSave(FIELDS, { score: 4, temperature: "abc" }), false);
	assert.equal(formCanSave(FIELDS, { score: 4, temperature: "" }), false);
});

test("formCanSave: ноль — число, можно", () => {
	assert.equal(formCanSave([TEMPERATURE], { temperature: "0" }), true);
	assert.equal(formCanSave([TEMPERATURE], { temperature: 0 }), true);
});

test("formCanSave: запятая как десятичный разделитель", () => {
	assert.equal(formCanSave([TEMPERATURE], { temperature: "37,2" }), true);
});

test("formCanSave: да/нет — ответ «нет» (false) засчитан как ответ", () => {
	const required = { ...FEVER, required: true };
	assert.equal(formCanSave([required], {}), false);
	assert.equal(formCanSave([required], { fever: false }), true);
});

test("formPayload: числа числами, запятая — точкой, свой event_id, date и mark form", () => {
	const form = { event_id: 5, date: "2026-11-08", values: { score: 4, temperature: "37,2" } };
	assert.deepEqual(formPayload(FIELDS, form), {
		event_id: 5,
		date: "2026-11-08",
		mark: "form",
		values: { score: 4, temperature: 37.2 },
	});
});

test("formPayload: пустые необязательные не уходят, текст обрезан", () => {
	const form = { event_id: 5, date: "2026-11-08", values: { score: 4, temperature: "37", stool: "" }, text: "  кашель " };
	const payload = formPayload(FIELDS, form);
	assert.deepEqual(payload.values, { score: 4, temperature: 37 });
	assert.equal(payload.text, "кашель");
});

test("formPayload: пустой текст не уходит", () => {
	const form = { event_id: 5, date: "2026-11-08", values: { score: 4, temperature: "37" }, text: "  " };
	assert.equal("text" in formPayload(FIELDS, form), false);
});

test("formPayload: выбор — текстом варианта, да/нет — булевым", () => {
	const form = { event_id: 5, date: "2026-11-08", values: { stool: "жидкий", fever: false } };
	assert.deepEqual(formPayload([STOOL, FEVER], form).values, { stool: "жидкий", fever: false });
});

test("formLine: оценка и число с единицей", () => {
	assert.equal(formLine(FIELDS, { score: 4, temperature: 37.2 }), "самочувствие 4 · 37.2 °C");
});

test("formLine: выбор — «подпись: вариант»", () => {
	const line = formLine(FIELDS, { score: 4, temperature: 37.2, stool: "жидкий" });
	assert.equal(line, "самочувствие 4 · 37.2 °C · стул: жидкий");
});

test("formCanSave: необязательное число — пусто можно, «abc» нельзя", () => {
	const optional = { ...TEMPERATURE, required: false };
	assert.equal(formCanSave([optional], { temperature: "" }), true);
	assert.equal(formCanSave([optional], {}), true);
	assert.equal(formCanSave([optional], { temperature: "abc" }), false);
});

test("formLine: ключ со значением null в строку не попадает", () => {
	assert.equal(formLine(FIELDS, { score: 4, temperature: null }), "самочувствие 4");
});

test("formLine: да/нет — «подпись: да» и «подпись: нет»", () => {
	assert.equal(formLine([FEVER], { fever: true }), "озноб: да");
	assert.equal(formLine([FEVER], { fever: false }), "озноб: нет");
});

test("formLine: число без единицы — «подпись N»", () => {
	const pulse = { key: "pulse", type: "number", label: "Пульс" };
	assert.equal(formLine([pulse], { pulse: 62 }), "пульс 62");
});

test("formLine: подпись с заглавными внутри — вся строчными", () => {
	const rpe = { key: "rpe", type: "scale", label: "RPE", low: "легко", high: "тяжело" };
	assert.equal(formLine([rpe], { rpe: 3 }), "rpe 3");
});

test("formLine: пропущенное необязательное поле в строку не попадает", () => {
	assert.equal(formLine(FIELDS, { temperature: 36.6 }), "36.6 °C");
});

const SYMPTOMS = {
	key: "symptoms",
	type: "multi",
	label: "Симптомы",
	options: ["кашель", "насморк", "боль в горле"],
	required: false,
};

test("formLine: несколько из списка — «подпись: а, б»", () => {
	assert.equal(formLine([SYMPTOMS], { symptoms: ["кашель", "боль в горле"] }), "симптомы: кашель, боль в горле");
});

test("formLine: несколько из списка, один вариант — «подпись: а»", () => {
	assert.equal(formLine([SYMPTOMS], { symptoms: ["насморк"] }), "симптомы: насморк");
});

test("formLine: несколько из списка, пустой ответ — «подпись: нет»", () => {
	assert.equal(formLine([SYMPTOMS], { symptoms: [] }), "симптомы: нет");
});

test("formLine: несколько из списка среди других полей — через « · »", () => {
	const line = formLine([SCORE, SYMPTOMS], { score: 4, symptoms: ["кашель", "насморк"] });
	assert.equal(line, "самочувствие 4 · симптомы: кашель, насморк");
});

test("formCanSave: обязательное «несколько из списка» — пустой список нельзя, один вариант можно", () => {
	const required = { ...SYMPTOMS, required: true };
	assert.equal(formCanSave([required], {}), false);
	assert.equal(formCanSave([required], { symptoms: [] }), false);
	assert.equal(formCanSave([required], { symptoms: ["кашель"] }), true);
});

test("formCanSave: необязательное «несколько из списка» — можно без ответа и с пустым списком", () => {
	assert.equal(formCanSave([SYMPTOMS], {}), true);
	assert.equal(formCanSave([SYMPTOMS], { symptoms: [] }), true);
});

test("formPayload: несколько из списка уходит списком вариантов", () => {
	const form = { event_id: 5, date: "2026-11-08", values: { symptoms: ["кашель", "насморк"] } };
	assert.deepEqual(formPayload([SYMPTOMS], form).values, { symptoms: ["кашель", "насморк"] });
});

test("formPayload: тронутое и очищенное «несколько из списка» уходит пустым списком", () => {
	const form = { event_id: 5, date: "2026-11-08", values: { symptoms: [] } };
	assert.deepEqual(formPayload([SYMPTOMS], form).values, { symptoms: [] });
});

test("formPayload: «несколько из списка» без значения уходит пустым списком", () => {
	const form = { event_id: 5, date: "2026-11-08", values: {} };
	assert.deepEqual(formPayload([SYMPTOMS], form).values, { symptoms: [] });
	const undef = { event_id: 5, date: "2026-11-08", values: { symptoms: undefined } };
	assert.deepEqual(formPayload([SYMPTOMS], undef).values, { symptoms: [] });
});

test("formCanSave: обязательное «несколько из списка» без значения — нельзя", () => {
	const required = { ...SYMPTOMS, required: true };
	assert.equal(formCanSave([required], {}), false);
	assert.equal(formCanSave([required], { symptoms: undefined }), false);
});

test("formFields: незнакомый тип поля — строка «Обновите страницу», без кнопок и шкалы", async () => {
	globalThis.document = { createElement: clickable };
	try {
		const { formFields } = await import("../../src/ai_coach/web/static/form-fields.js");
		const field = { key: "mystery", type: "future", label: "Новое", options: ["а", "б"] };
		const box = formFields([field], { values: {} }, { disabled: true });
		assert.ok(texts(box).includes("Обновите страницу: новое поле формы."));
		assert.deepEqual(buttons(box), []);
	} finally {
		delete globalThis.document;
	}
});

test("formPayload: выбор по-прежнему уходит строкой", () => {
	const form = { event_id: 5, date: "2026-11-08", values: { stool: "норма" } };
	assert.deepEqual(formPayload([STOOL], form).values, { stool: "норма" });
});

test("formLine: выбор по-прежнему — «подпись: вариант»", () => {
	assert.equal(formLine([STOOL], { stool: "норма" }), "стул: норма");
});

test("lastFormLine: последний ответ с «несколько из списка» — «подпись: а, б»", async () => {
	const { lastFormLine } = await import("../../src/ai_coach/web/static/form-model.js");
	const form = { title: "Симптомы", fields: [SYMPTOMS] };
	const marks = { forms: [{ values: { symptoms: ["кашель", "насморк"] }, score: null, text: null, logged_at: "x" }] };
	assert.equal(lastFormLine(marks, form), "симптомы: кашель, насморк");
});

test("lastFormLine: пустой ответ необязательного «несколько из списка» — «подпись: нет»", async () => {
	const { lastFormLine } = await import("../../src/ai_coach/web/static/form-model.js");
	const form = { title: "Симптомы", fields: [SYMPTOMS] };
	const marks = { forms: [{ values: { symptoms: [] }, score: null, text: null, logged_at: "x" }] };
	assert.equal(lastFormLine(marks, form), "симптомы: нет");
});

test("formRows: история с «несколько из списка» — «подпись: а, б» в тексте строки", async () => {
	const { formRows } = await import("../../src/ai_coach/web/static/form-model.js");
	const form = { title: "Симптомы", fields: [SYMPTOMS] };
	const marks = { forms: [{ values: { symptoms: ["кашель", "боль в горле"] }, score: null, text: null, logged_at: "t" }] };
	const [row] = formRows(marks, form, (head) => head);
	assert.equal(row.text, "симптомы: кашель, боль в горле");
});

function clickable(tag) {
	const node = {
		tag,
		textContent: "",
		children: [],
		attrs: {},
		listeners: {},
		classList: { toggle() {} },
		append(...nodes) {
			this.children.push(...nodes);
		},
		setAttribute(name, value) {
			this.attrs[name] = value;
		},
		addEventListener(name, handler) {
			this.listeners[name] = handler;
		},
	};
	return node;
}

function buttons(node) {
	return [...(node.tag === "button" ? [node] : []), ...node.children.flatMap(buttons)];
}

test("formFields: поле «несколько из списка» — кнопка на вариант, нажатие переключает, повторное снимает", async () => {
	globalThis.document = { createElement: clickable };
	try {
		const { formFields } = await import("../../src/ai_coach/web/static/form-fields.js");
		const form = { values: {} };
		const save = { disabled: true };
		const box = formFields([{ ...SYMPTOMS, required: true }], form, save);
		const list = buttons(box);
		assert.deepEqual(list.map((button) => button.textContent), SYMPTOMS.options);
		list[0].listeners.click();
		list[2].listeners.click();
		assert.deepEqual([...form.values.symptoms].sort(), ["боль в горле", "кашель"]);
		assert.deepEqual(list.map((button) => button.attrs["aria-pressed"]), ["true", "false", "true"]);
		assert.equal(save.disabled, false);
		list[0].listeners.click();
		assert.deepEqual(form.values.symptoms, ["боль в горле"]);
		assert.deepEqual(list.map((button) => button.attrs["aria-pressed"]), ["false", "false", "true"]);
		list[2].listeners.click();
		assert.equal(save.disabled, true);
	} finally {
		delete globalThis.document;
	}
});

test("formFields: «несколько из списка» не рисуется шкалой", async () => {
	globalThis.document = { createElement: clickable };
	try {
		const { formFields } = await import("../../src/ai_coach/web/static/form-fields.js");
		const all = texts(formFields([SYMPTOMS], { values: {} }, { disabled: true }));
		assert.ok(all.includes("кашель"));
		assert.ok(all.includes("боль в горле"));
		assert.ok(!all.includes("1"));
	} finally {
		delete globalThis.document;
	}
});

test("withFormTab: без определения формы вкладка form уходит", () => {
	assert.deepEqual(withFormTab(["rating", "form"], null), ["rating"]);
});

test("withFormTab: с формой список без изменений", () => {
	assert.deepEqual(withFormTab(["rating", "form"], { title: "Т", fields: [] }), ["rating", "form"]);
});

test("withFormTab: единственная вкладка form без формы — пусто", () => {
	assert.deepEqual(withFormTab(["form"], null), []);
});

function fakeNode(tag) {
	return {
		tag,
		textContent: "",
		children: [],
		classList: { toggle() {} },
		append(...nodes) {
			this.children.push(...nodes);
		},
		setAttribute() {},
		addEventListener() {},
	};
}

function texts(node) {
	return [node.textContent, ...node.children.flatMap(texts)];
}

test("готовая шкала mood без полюсов: полюса из FIELDS, строка ответа — «подпись N»", async () => {
	globalThis.document = { createElement: fakeNode };
	try {
		const { formFields } = await import("../../src/ai_coach/web/static/form-fields.js");
		const { FIELDS: POLES } = await import("../../src/ai_coach/web/static/marks-model.js");
		const field = { key: "mood", type: "scale", label: POLES.mood.label };
		const all = texts(formFields([field], { values: {} }, { disabled: true }));
		assert.ok(all.includes(`${POLES.mood.low} — ${POLES.mood.high}`));
		assert.equal(formLine([field], { mood: 3 }), "настроение 3");
	} finally {
		delete globalThis.document;
	}
});

test("своя шкала с ключом готовой (stress, toString): свои полюса, не FIELDS", async () => {
	globalThis.document = { createElement: fakeNode };
	try {
		const { formFields } = await import("../../src/ai_coach/web/static/form-fields.js");
		const { FIELDS: POLES } = await import("../../src/ai_coach/web/static/marks-model.js");
		for (const key of ["stress", "toString"]) {
			const field = { key, type: "scale", label: "Своя", low: "мало", high: "много" };
			const all = texts(formFields([field], { values: {} }, { disabled: true }));
			assert.ok(all.includes("мало — много"), key);
			if (POLES[key] && Object.hasOwn(POLES, key)) {
				assert.ok(!all.includes(`${POLES[key].low} — ${POLES[key].high}`), key);
			}
		}
	} finally {
		delete globalThis.document;
	}
});

test("score с подписью тренера: шкала — подпись тренера и полюса FIELDS.score, строка ответа — по подписи", async () => {
	globalThis.document = { createElement: fakeNode };
	try {
		const { formFields } = await import("../../src/ai_coach/web/static/form-fields.js");
		const { FIELDS: POLES } = await import("../../src/ai_coach/web/static/marks-model.js");
		const field = { key: "score", type: "scale", label: "Самочувствие утром" };
		const box = formFields([field], { values: {} }, { disabled: true });
		const all = texts(box);
		assert.ok(all.includes("Самочувствие утром"));
		assert.ok(!all.includes(POLES.score.label));
		assert.ok(all.includes(`${POLES.score.low} — ${POLES.score.high}`));
		assert.equal(formLine([field], { score: 4 }), "самочувствие утром 4");
	} finally {
		delete globalThis.document;
	}
});

const OLD_FORM = { name: "rpe", title: "Тяжесть", fields: [{ key: "rpe", type: "number", label: "Нагрузка", unit: "балл" }] };
const NEW_FORM = { name: "temp", title: "Температура", fields: [TEMPERATURE] };
const entryOf = (form, values, at) => ({ form, values, score: null, text: null, logged_at: at });

test("formRows: запись старой формы рисуется полями old_forms, текущей — текущей формой", async () => {
	const { formRows } = await import("../../src/ai_coach/web/static/form-model.js");
	const marks = { forms: [entryOf("rpe", { rpe: 7 }, "a"), entryOf("temp", { temperature: 37.2 }, "b")] };
	const rows = formRows(marks, NEW_FORM, (head) => head, { rpe: OLD_FORM });
	assert.equal(rows[0].text, "7 балл");
	assert.equal(rows[1].text, "37.2 °C");
});

test("formRows: запись старой формы без значений — название старой формы", async () => {
	const { formRows } = await import("../../src/ai_coach/web/static/form-model.js");
	const marks = { forms: [entryOf("rpe", {}, "a")] };
	const [row] = formRows(marks, NEW_FORM, (head) => head, { rpe: OLD_FORM });
	assert.equal(row.text, "Тяжесть");
});

test("formRows: без четвёртого аргумента — запись текущей формы полями текущей", async () => {
	const { formRows } = await import("../../src/ai_coach/web/static/form-model.js");
	const marks = { forms: [entryOf("temp", { temperature: 36.6 }, "a")] };
	const [row] = formRows(marks, NEW_FORM, (head) => head);
	assert.equal(row.text, "36.6 °C");
});

test("formRows: без четвёртого аргумента — запись чужой формы «Форма» без значений", async () => {
	const { formRows } = await import("../../src/ai_coach/web/static/form-model.js");
	const marks = { forms: [entryOf("rpe", { temperature: 36.6 }, "a")] };
	const [row] = formRows(marks, NEW_FORM, (head) => head);
	assert.equal(row.text, "Форма");
});

test("formRows: чужая форма, которой нет в old_forms — «Форма» без значений", async () => {
	const { formRows } = await import("../../src/ai_coach/web/static/form-model.js");
	const marks = { forms: [entryOf("gone", { temperature: 36.6 }, "a")] };
	const [row] = formRows(marks, NEW_FORM, (head) => head, { rpe: OLD_FORM });
	assert.equal(row.text, "Форма");
});

test("lastFormLine: последний ответ старой формы, раньше — текущей — строка текущей", async () => {
	const { lastFormLine } = await import("../../src/ai_coach/web/static/form-model.js");
	const marks = { forms: [entryOf("temp", { temperature: 37.2 }, "a"), entryOf("rpe", { rpe: 7 }, "b")] };
	assert.equal(lastFormLine(marks, NEW_FORM), "37.2 °C");
});

test("lastFormLine: только ответы старой формы — пусто", async () => {
	const { lastFormLine } = await import("../../src/ai_coach/web/static/form-model.js");
	const marks = { forms: [entryOf("rpe", { rpe: 7 }, "a")] };
	assert.equal(lastFormLine(marks, NEW_FORM), "");
});

test("lastFormLine: запись без form засчитывается", async () => {
	const { lastFormLine } = await import("../../src/ai_coach/web/static/form-model.js");
	const marks = { forms: [{ values: { temperature: 36.6 }, score: null, text: null, logged_at: "a" }] };
	assert.equal(lastFormLine(marks, NEW_FORM), "36.6 °C");
});

test("formRows: запись без имени формы при old_forms — текущая форма", async () => {
	const { formRows } = await import("../../src/ai_coach/web/static/form-model.js");
	const marks = { forms: [{ values: { temperature: 36.6 }, score: null, text: null, logged_at: "a" }] };
	const [row] = formRows(marks, NEW_FORM, (head) => head, { rpe: OLD_FORM });
	assert.equal(row.text, "36.6 °C");
});
