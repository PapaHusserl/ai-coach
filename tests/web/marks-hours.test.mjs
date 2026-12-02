// Кнопка «Сохранить часы» анкеты вечера (П17, Г.6). Отдельный файл: нужен document до загрузки marks.js
// (см. marks-forms.test.mjs). Данные вымышленные: день 2026-11-08.
import test from "node:test";
import assert from "node:assert/strict";

class FakeNode {
	constructor(tag) {
		this.tag = tag;
		this.textContent = "";
		this.className = "";
		this.value = "";
		this.hidden = false;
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
		for (const handler of this.listeners[name] ?? []) handler();
	}
	click() {
		this.fire("click");
	}
}

globalThis.document = { createElement: (tag) => new FakeNode(tag), body: new FakeNode("body") };
globalThis.setTimeout = () => 0;
globalThis.clearTimeout = () => {};

const { mountMarks, unmountMarks, setupMarks } = await import("../../src/ai_coach/web/static/marks.js");

const DAY = "2026-11-08";
const marks = { ratings: [], feel: [], slips: [], food: [], done: null };

const walk = (node) => [node, ...node.children.flatMap(walk)];
const settle = () => new Promise((resolve) => setImmediate(resolve));
const hoursButton = (item) => walk(item).find((n) => n.tag === "button" && n.textContent === "Сохранить часы");
const saveButton = (item) => walk(item).find((n) => n.className === "save");
const hourInputs = (item) => walk(item).filter((n) => n.tag === "input" && n.type === "number");
const pressed = (item) => walk(item).filter((n) => n.attrs["aria-pressed"] === "true").length;
const toastNode = () => globalThis.document.body.children.find((n) => n.className === "toast");
const errorNode = (item) => walk(item).find((n) => n.className === "error");

function type(input, value) {
	input.value = value;
	input.fire("input");
}

// Открыть анкету вечера; reloads считает вызовы «перечитать день»; reply — ответ POST /api/hours.
function open(id, { hours, reply } = {}, log = [], reloads = []) {
	globalThis.fetch = async (url, init) => {
		if (String(url).startsWith("/api/screen")) return { ok: false, status: 404, text: async () => "" };
		log.push({ url, body: JSON.parse(init.body) });
		const answer = reply ?? { ok: true, status: 200, text: "{}" };
		return { ok: answer.ok, status: answer.status, text: async () => answer.text };
	};
	setupMarks(async () => {
		reloads.push(1);
	});
	const item = new FakeNode("li");
	const row = {
		id,
		kind: "checkin",
		survey: null,
		start_at: `${DAY}T08:00:00`,
		end_at: `${DAY}T09:00:00`,
		due: false,
		marks,
		form: null,
		hours,
	};
	mountMarks(item, row, { date: DAY, now: `${DAY}T08:30:00` });
	return { item, row };
}

test("часы: кнопка «Сохранить часы» есть и выключена, пока все три поля пусты", () => {
	const { item } = open(101);
	unmountMarks();
	assert.equal(hourInputs(item).length, 3);
	assert.equal(hoursButton(item).disabled, true);
});

test("часы: после ввода в любое из трёх полей кнопка включается", () => {
	for (const [index, id] of [[0, 102], [1, 103], [2, 104]]) {
		const { item } = open(id);
		type(hourInputs(item)[index], "1.5");
		unmountMarks();
		assert.equal(hoursButton(item).disabled, false, `поле ${index}`);
	}
});

test("часы: очистка единственного заполненного поля снова выключает кнопку", () => {
	const { item } = open(105);
	type(hourInputs(item)[0], "6");
	type(hourInputs(item)[0], "");
	unmountMarks();
	assert.equal(hoursButton(item).disabled, true);
});

test("часы: шкалы кнопке не нужны — «Сохранить» анкеты выключена, «Сохранить часы» включена", () => {
	const { item } = open(106);
	type(hourInputs(item)[0], "6");
	unmountMarks();
	assert.equal(saveButton(item).disabled, true);
	assert.equal(hoursButton(item).disabled, false);
});

test("часы: клик шлёт один POST /api/hours с датой и заполненным полем, без /api/mark", async () => {
	const log = [];
	const { item } = open(107, {}, log);
	type(hourInputs(item)[0], "6,5");
	hoursButton(item).click();
	await settle();
	unmountMarks();
	assert.equal(log.length, 1);
	assert.ok(log[0].url.endsWith("/api/hours"));
	assert.deepEqual(log[0].body, { date: DAY, work: 6.5 });
});

test("часы: после записи всплывает «Записано», поля пустые, день перечитан", async () => {
	const reloads = [];
	const { item } = open(108, {}, [], reloads);
	type(hourInputs(item)[0], "6");
	type(hourInputs(item)[2], "2");
	if (toastNode()) toastNode().textContent = "";
	hoursButton(item).click();
	await settle();
	unmountMarks();
	assert.equal(toastNode().textContent, "Записано");
	assert.deepEqual(hourInputs(item).map((n) => n.value), ["", "", ""]);
	assert.equal(reloads.length, 1);
});

test("часы: после записи выбранные шкалы и текст черновика на месте, «Сохранить» как была", async () => {
	const { item } = open(109);
	const scale = walk(item).find((n) => n.className === "qs");
	scale.children[2].click();
	const text = walk(item).find((n) => n.tag === "textarea");
	text.value = "устал";
	text.fire("input");
	const before = { pressed: pressed(item), disabled: saveButton(item).disabled };
	type(hourInputs(item)[1], "1");
	hoursButton(item).click();
	await settle();
	unmountMarks();
	assert.equal(before.pressed > 0, true);
	assert.equal(pressed(item), before.pressed);
	assert.equal(text.value, "устал");
	assert.equal(saveButton(item).disabled, before.disabled);
});

test("часы: после перерисовки дня строка «записано: работа 6.5 ч» обновлена, поля пустые", async () => {
	const { item } = open(110);
	type(hourInputs(item)[0], "6.5");
	hoursButton(item).click();
	await settle();
	unmountMarks();
	const again = open(110, { hours: { work: 6.5 } });
	unmountMarks();
	const texts = walk(again.item).map((n) => n.textContent);
	assert.ok(texts.includes("записано: работа 6.5 ч"));
	assert.deepEqual(hourInputs(again.item).map((n) => n.value), ["", "", ""]);
});

test("часы: отказ 400 — текст пульта в красной строке анкеты дословно, поля не стёрты", async () => {
	const refusal = "Часы (work) должны быть числом от 0 до 24.";
	const reloads = [];
	const { item } = open(111, { reply: { ok: false, status: 400, text: refusal } }, [], reloads);
	type(hourInputs(item)[0], "25");
	hoursButton(item).click();
	await settle();
	unmountMarks();
	assert.equal(errorNode(item).textContent, refusal);
	assert.equal(errorNode(item).hidden, false);
	assert.equal(hourInputs(item)[0].value, "25");
	assert.equal(reloads.length, 0);
});
