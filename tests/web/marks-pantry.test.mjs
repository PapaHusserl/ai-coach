// Срок жизни строк о списанном (П8, Р3 = 1): стоят до закрытия окна. Отдельный файл: нужен document до загрузки
// marks.js, а marks.test.mjs грузит его без DOM.
import test from "node:test";
import assert from "node:assert/strict";

class FakeNode {
	constructor(tag) {
		this.tag = tag;
		this.textContent = "";
		this.children = [];
		this.listeners = {};
		this.classList = { toggle() {}, add() {}, remove() {} };
	}
	append(...nodes) {
		this.children.push(...nodes);
	}
	replaceChildren(...nodes) {
		this.children = nodes;
	}
	remove() {}
	setAttribute() {}
	addEventListener(name, handler) {
		(this.listeners[name] ??= []).push(handler);
	}
	click() {
		for (const handler of this.listeners.click ?? []) handler();
	}
}

globalThis.document = { createElement: (tag) => new FakeNode(tag), body: new FakeNode("body") };
globalThis.setTimeout = () => 0;
globalThis.clearTimeout = () => {};

const { mountMarks, unmountMarks, setupMarks } = await import("../../src/ai_coach/web/static/marks.js");

const DAY = "2026-11-08";
const ITEM = { what: "рис", qty: "150 г", kcal: 1, protein_g: 1, fat_g: 1, carbs_g: 1 };
const PANTRY = { used: ["рис 150 г"], skipped: [], warnings: [] };
const marks = { ratings: [], feel: [], slips: [], food: [], done: null };
const row = {
	id: 1,
	kind: "meal",
	start_at: `${DAY}T08:00:00`,
	end_at: `${DAY}T09:00:00`,
	due: false,
	marks,
	meal: { remaining: null, food: [], intake: [], offers: [{ id: 7, name: "Рис", items: [ITEM] }] },
};
const view = { date: DAY, now: `${DAY}T08:30:00` };

function walk(node) {
	return [node, ...node.children.flatMap(walk)];
}

function find(root, tag, text) {
	const found = walk(root).find((n) => n.tag === tag && n.textContent === text);
	assert.ok(found, `${tag} «${text}» не найден`);
	return found;
}

function paragraphs(root) {
	return walk(root)
		.filter((n) => n.tag === "p")
		.map((n) => n.textContent);
}

const settle = () => new Promise((resolve) => setImmediate(resolve));

// Окно еды открыто, «Съел это» нажато, ответ сервера со строками о списанном.
async function opened(replies) {
	const queue = [...replies];
	globalThis.fetch = async () => ({ ok: true, status: 200, text: async () => JSON.stringify(queue.shift()) });
	setupMarks(async () => {});
	const item = new FakeNode("li");
	mountMarks(item, row, view);
	find(item, "button", "Съел это").click();
	await settle();
	return item;
}

const LINE = "Списано из кладовой: рис 150 г.";

test("после «Съел вариант» строки о списанном стоят в окне", async () => {
	const item = await opened([{ id: 5, pantry: PANTRY }]);
	assert.ok(paragraphs(item).includes(LINE));
	unmountMarks();
});

test("запись «своё» в том же окне строк о списанном не стирает", async () => {
	const item = await opened([{ id: 5, pantry: PANTRY }, { id: 6 }]);
	const text = walk(item).find((n) => n.tag === "textarea");
	text.value = "борщ";
	for (const handler of text.listeners.input) handler();
	find(item, "button", "Записать своё").click();
	await settle();
	assert.ok(walk(item).some((n) => n.textContent === LINE));
	unmountMarks();
});

test("запись «Срыв» в том же окне строк о списанном не стирает", async () => {
	const item = await opened([{ id: 5, pantry: PANTRY }, { id: 6 }]);
	find(item, "button", "Срыв").click();
	const text = walk(item).find((n) => n.tag === "textarea");
	text.value = "печенье";
	for (const handler of text.listeners.input) handler();
	find(item, "button", "Сохранить").click();
	await settle();
	find(item, "button", "Что съел").click();
	assert.ok(walk(item).some((n) => n.textContent === LINE));
	unmountMarks();
});

test("переход на другую вкладку и обратно — строки на месте", async () => {
	const item = await opened([{ id: 5, pantry: PANTRY }]);
	find(item, "button", "Срыв").click();
	find(item, "button", "Что съел").click();
	assert.ok(walk(item).some((n) => n.textContent === LINE));
	unmountMarks();
});

test("второй «Съел вариант» в том же окне заменяет строки прежнего", async () => {
	const second = { used: ["яйцо 2 шт"], skipped: [], warnings: [] };
	const item = await opened([
		{ id: 5, pantry: PANTRY },
		{ id: 6, pantry: second },
	]);
	find(item, "button", "Съел это").click();
	await settle();
	const lines = paragraphs(item);
	assert.ok(lines.includes("Списано из кладовой: яйцо 2 шт."));
	assert.ok(!lines.includes(LINE));
	unmountMarks();
});

test("закрыть и открыть окно — строк нет", async () => {
	await opened([{ id: 5, pantry: PANTRY }]);
	unmountMarks();
	const again = new FakeNode("li");
	mountMarks(again, row, view);
	assert.ok(!walk(again).some((n) => n.textContent === LINE));
	unmountMarks();
});

// П23: один вариант на пункт. Числа выдуманные.
const OFFERS = [
	{ id: 7, name: "Рис", items: [ITEM] },
	{ id: 8, name: "Омлет", items: [ITEM] },
];

function mountedWith(food) {
	setupMarks(async () => {});
	const item = new FakeNode("li");
	const meal = { ...row.meal, food, offers: OFFERS };
	mountMarks(item, { ...row, marks: { ...marks, food }, meal }, view);
	return item;
}

const hasText = (root, text) => walk(root).some((n) => n.textContent === text);
const takeButtons = (root) => walk(root).filter((n) => n.tag === "button" && n.textContent.startsWith("Съел"));
const eaten = (offerId, text = "Омлет: яйца 2 шт") => ({ id: 3, text, kcal: 270, logged_at: `${DAY} 08:30:00`, offer_id: offerId });

test("есть запись варианта 8 — подпись «Съедено: вариант 2», кнопок «Съел» нет", () => {
	const item = mountedWith([eaten(8)]);
	assert.ok(hasText(item, "Съедено: вариант 2"));
	assert.equal(takeButtons(item).length, 0);
	unmountMarks();
});

test("записан вариант 7 — подпись «Съедено: вариант 1»", () => {
	const item = mountedWith([eaten(7, "Рис: рис 150 г")]);
	assert.ok(hasText(item, "Съедено: вариант 1"));
	unmountMarks();
});

test("записанного варианта нет в списке — подпись с именем, кнопок «Съел» нет", () => {
	const item = mountedWith([eaten(99)]);
	assert.ok(walk(item).some((n) => n.textContent.startsWith("Съедено: Омлет")));
	assert.equal(takeButtons(item).length, 0);
	unmountMarks();
});

test("записи нет — кнопки «Съел вариант 1» и «Съел вариант 2» на месте", () => {
	const item = mountedWith([]);
	assert.equal(takeButtons(item).length, 1);
	find(item, "button", "Съел вариант 1");
	assert.ok(!walk(item).some((n) => n.textContent.startsWith("Съедено")));
	unmountMarks();
});

test("запись «своё» без offer_id кнопку «Съел» не убирает", () => {
	const item = mountedWith([eaten(null, "кофе")]);
	find(item, "button", "Съел вариант 1");
	assert.ok(!walk(item).some((n) => n.textContent.startsWith("Съедено")));
	unmountMarks();
});

test("повторный клик «Съел» во время отправки не шлёт второй запрос, кнопка недоступна", async () => {
	const calls = [];
	globalThis.fetch = async (url, init) => {
		calls.push(JSON.parse(init.body));
		return { ok: true, status: 200, text: async () => JSON.stringify({ id: 5 }) };
	};
	const item = mountedWith([]);
	const take = find(item, "button", "Съел вариант 1");
	take.click();
	assert.equal(take.disabled, true);
	take.click();
	await settle();
	assert.equal(calls.length, 1);
	assert.equal(calls[0].offer_id, 7);
	unmountMarks();
});

// Аудит П23. Числа выдуманные.
test("имя записанного варианта с двоеточием не обрезается", () => {
	const item = mountedWith([eaten(99, "Каша: овсяная: овсянка 60 г")]);
	assert.ok(hasText(item, "Съедено: Каша: овсяная"));
	unmountMarks();
});

test("варианты сняты, запись варианта осталась — подпись «Съедено» с именем", () => {
	setupMarks(async () => {});
	const item = new FakeNode("li");
	const food = [eaten(7, "Рис: рис 150 г")];
	mountMarks(item, { ...row, marks: { ...marks, food }, meal: { ...row.meal, food, offers: [] } }, view);
	assert.ok(hasText(item, "Съедено: Рис"));
	unmountMarks();
});

test("отказ сервера — кнопка «Съел» снова доступна", async () => {
	globalThis.fetch = async () => ({ ok: false, status: 400, text: async () => JSON.stringify({ error: "Вариант уже записан." }) });
	const item = mountedWith([]);
	const take = find(item, "button", "Съел вариант 1");
	take.click();
	await settle();
	assert.equal(take.disabled, false);
	unmountMarks();
});
