// Вкладка «Раздражение» у пункта «практика» (Н57д, Р9): поля «до» / «после» и окно пункта. Отдельный файл: нужен
// document до загрузки marks.js (см. marks-forms.test.mjs). Числа выдуманные, день 2026-11-08.
import test from "node:test";
import assert from "node:assert/strict";

class FakeNode {
	constructor(tag) {
		this.tag = tag;
		this.textContent = "";
		this.className = "";
		this.value = "";
		this.children = [];
		this.listeners = {};
		this.attrs = {};
		const names = new Set();
		this.classList = {
			toggle: (name, force) => (force ? names.add(name) : names.delete(name)),
			add: (name) => names.add(name),
			remove: (name) => names.delete(name),
			contains: (name) => names.has(name),
		};
	}
	append(...nodes) {
		this.children.push(...nodes);
	}
	replaceChildren(...nodes) {
		this.children = nodes;
	}
	remove() {}
	setAttribute(name, value) {
		this.attrs[name] = String(value);
	}
	addEventListener(name, handler) {
		(this.listeners[name] ??= []).push(handler);
	}
	fire(name) {
		for (const handler of this.listeners[name] ?? []) handler({ target: this });
	}
	click() {
		this.fire("click");
	}
}

globalThis.document = { createElement: (tag) => new FakeNode(tag), body: new FakeNode("body") };
globalThis.setTimeout = () => 0;
globalThis.clearTimeout = () => {};

const STATIC = "../../src/ai_coach/web/static/";
const { mountMarks, unmountMarks, setupMarks } = await import(`${STATIC}marks.js`);

const DAY = "2026-11-08";
const marks = { ratings: [], feel: [], slips: [], food: [], done: null, irritation: null };

const walk = (node) => [node, ...node.children.flatMap(walk)];
const buttons = (root) => walk(root).filter((n) => n.tag === "button");
const inputs = (root) => walk(root).filter((n) => n.tag === "input");
const texts = (root) => walk(root).map((n) => n.textContent);
const settle = () => new Promise((resolve) => setImmediate(resolve));
const tabButton = (item, name) => walk(item).find((n) => n.className === "tab" && n.textContent === name);
const saveButton = (item) => walk(item).find((n) => n.className === "save");

// Ввод в поле: значение и оба события, какое бы ни слушало поле.
function type(input, value) {
	input.value = String(value);
	input.fire("input");
	input.fire("change");
}

// Открыть окно пункта; id у каждого теста свой — черновики живут по «день:id».
function open(id, extra = {}, fetchLog = []) {
	globalThis.fetch = async (url, init) => {
		fetchLog.push({ url, body: JSON.parse(init.body) });
		return { ok: true, status: 200, text: async () => "{}" };
	};
	setupMarks(async () => {});
	const item = new FakeNode("li");
	const row = {
		id,
		kind: "practice",
		survey: null,
		start_at: `${DAY}T08:00:00`,
		end_at: `${DAY}T09:00:00`,
		due: false,
		marks,
		form: null,
		...extra,
	};
	mountMarks(item, row, { date: DAY, now: `${DAY}T08:30:00` });
	return item;
}

const openTab = (id, extra, log) => {
	const item = open(id, extra, log);
	tabButton(item, "Раздражение").click();
	return item;
};

// --- поля irritation-fields.js ---

test("irritationFields: два поля — «до» и «после», подписи краёв «0 — спокоен» и «10 — всё бесит»", async () => {
	const { irritationFields } = await import(`${STATIC}irritation-fields.js`);
	const node = irritationFields({}, { disabled: true });
	assert.equal(inputs(node).length, 2);
	const all = texts(node);
	assert.ok(all.some((t) => t === "до"));
	assert.ok(all.some((t) => t === "после"));
	assert.ok(all.some((t) => t.includes("0 — спокоен")));
	assert.ok(all.some((t) => t.includes("10 — всё бесит")));
});

test("irritationFields: ввод кладёт целые числа в форму; «Сохранить» включается, когда есть оба", async () => {
	const { irritationFields } = await import(`${STATIC}irritation-fields.js`);
	const form = {};
	const save = { disabled: true };
	const [before, after] = inputs(irritationFields(form, save));
	type(before, 6);
	assert.equal(form.before, 6);
	assert.equal(save.disabled, true);
	type(after, 3);
	assert.equal(form.after, 3);
	assert.equal(save.disabled, false);
});

test("irritationFields: 0 — значение, «Сохранить» включается", async () => {
	const { irritationFields } = await import(`${STATIC}irritation-fields.js`);
	const form = {};
	const save = { disabled: true };
	const [before, after] = inputs(irritationFields(form, save));
	type(before, 0);
	type(after, 0);
	assert.deepEqual([form.before, form.after], [0, 0]);
	assert.equal(save.disabled, false);
});

test("irritationFields: 11 и дробное не принимаются — «Сохранить» выключена", async () => {
	const { irritationFields } = await import(`${STATIC}irritation-fields.js`);
	for (const bad of ["11", "-1", "2.5"]) {
		const form = {};
		const save = { disabled: true };
		const [before, after] = inputs(irritationFields(form, save));
		type(before, bad);
		type(after, 3);
		assert.equal(save.disabled, true, bad);
	}
});

test("irritationFields: поля показывают значения формы (черновик переживает смену вкладки)", async () => {
	const { irritationFields } = await import(`${STATIC}irritation-fields.js`);
	const [before, after] = inputs(irritationFields({ before: 6, after: 3 }, { disabled: true }));
	assert.equal(String(before.value), "6");
	assert.equal(String(after.value), "3");
});

// --- окно пункта ---

test("окно практики: вкладка «Раздражение» рядом с «Сделал», «Самочувствие», «Срыв»", () => {
	const item = open(101);
	unmountMarks();
	const names = walk(item).filter((n) => n.className === "tab").map((n) => n.textContent);
	for (const name of ["Сделал", "Самочувствие", "Срыв", "Раздражение"]) assert.ok(names.includes(name), name);
});

test("окно не-практики: вкладки «Раздражение» нет", () => {
	for (const [index, kind] of ["task", "rest"].entries()) {
		const item = open(110 + index, { kind });
		unmountMarks();
		assert.equal(tabButton(item, "Раздражение"), undefined, kind);
	}
});

test("вкладка «Раздражение»: «Сохранить» выключена, пока нет обоих чисел", () => {
	const item = openTab(102);
	unmountMarks();
	assert.equal(saveButton(item).disabled, true);
	const [before, after] = inputs(item);
	type(before, 6);
	assert.equal(saveButton(item).disabled, true);
	type(after, 3);
	assert.equal(saveButton(item).disabled, false);
});

test("вкладка «Раздражение»: «Сохранить» шлёт {mark: irritation, before, after} числами", async () => {
	const log = [];
	const item = openTab(103, {}, log);
	const [before, after] = inputs(item);
	type(before, 6);
	type(after, 3);
	saveButton(item).click();
	await settle();
	unmountMarks();
	assert.equal(log.length, 1);
	assert.ok(log[0].url.endsWith("/api/mark"));
	assert.deepEqual(log[0].body, { event_id: 103, date: DAY, mark: "irritation", before: 6, after: 3 });
});

test("вкладка «Раздражение»: ноль до и после уходит нулями", async () => {
	const log = [];
	const item = openTab(104, {}, log);
	const [before, after] = inputs(item);
	type(before, 0);
	type(after, 0);
	saveButton(item).click();
	await settle();
	unmountMarks();
	assert.equal(log[0].body.before, 0);
	assert.equal(log[0].body.after, 0);
});

test("строка ответа: замер дня виден в пункте — «раздражение 6 → 3»", () => {
	const item = open(105, { marks: { ...marks, irritation: { before: 6, after: 3, logged_at: `${DAY} 08:20:00` } } });
	unmountMarks();
	assert.ok(texts(item).some((t) => t.includes("раздражение 6 → 3")));
});

test("строка ответа: без замера слова «раздражение» нет", () => {
	const item = open(106);
	unmountMarks();
	assert.ok(!texts(item).some((t) => t.includes("раздражение 6")));
	assert.ok(!texts(item).some((t) => t.includes("→")));
});

test("шаги практики в окне не показываются", () => {
	const item = open(107, { steps: "вдох 4, пауза 2, выдох 6", practice: { name: "дыхание", steps: "вдох 4" } });
	unmountMarks();
	assert.ok(!texts(item).some((t) => t.includes("вдох 4")));
});

test("вкладка «Раздражение»: поля текста нет — замер только цифрами", () => {
	const item = openTab(9101);
	assert.equal(walk(item).filter((n) => n.tag === "textarea").length, 0);
});
