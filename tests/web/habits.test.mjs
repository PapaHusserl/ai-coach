// Блок «Привычки» вкладки «План» (Н56.5, Р5, Р6). Числа выдуманные. Отдельный файл: нужен document до загрузки модуля.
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
		this.classList = { toggle() {}, add() {}, remove() {} };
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
	click() {
		for (const handler of this.listeners.click ?? []) handler();
	}
}

globalThis.document = { createElement: (tag) => new FakeNode(tag), body: new FakeNode("body") };
globalThis.setTimeout = () => 0;
globalThis.clearTimeout = () => {};

const { habitRows, habitsBlock, postHabit } = await import("../../src/ai_coach/web/static/habits-pane.js");

const DAY = "2026-11-08";
const WALK = { id: 1, name: "Прогулка", unit: null, done: null, amount: null };
const WATER = { id: 2, name: "Вода", unit: "л", done: null, amount: null };
const DRAFT = { id: 5, name: "Растяжка", unit: null };
const texts = (rows) => rows.map((row) => row.text);

function walk(node) {
	return [node, ...node.children.flatMap(walk)];
}

const buttons = (root) => walk(root).filter((n) => n.tag === "button");
const button = (root, text) => buttons(root).find((n) => n.textContent === text);
const settle = () => new Promise((resolve) => setImmediate(resolve));

function fakeFetch(log, response = { ok: true, status: 200, text: async () => "{}" }) {
	globalThis.fetch = async (url, init) => {
		log.push({ url, body: JSON.parse(init.body) });
		return response;
	};
}

// --- habitRows ---

test("habitRows: «Имя · да», «Имя · нет», «Имя · —»", () => {
	const rows = habitRows({
		active: [
			{ ...WALK, done: true },
			{ ...WALK, id: 3, name: "Зарядка", done: false },
			{ ...WALK, id: 4, name: "Чтение" },
		],
		drafts: [],
	});
	assert.deepEqual(texts(rows), ["Прогулка · да", "Зарядка · нет", "Чтение · —"]);
});

test("habitRows: с числом — «Имя · да · 2 л», без «.0»; 1.5 остаётся", () => {
	const rows = habitRows({
		active: [
			{ ...WATER, done: true, amount: 2.0 },
			{ ...WATER, id: 3, name: "Чай", done: true, amount: 1.5 },
		],
		drafts: [],
	});
	assert.deepEqual(texts(rows), ["Вода · да · 2 л", "Чай · да · 1.5 л"]);
});

test("habitRows: нет живых — пусто, черновики строками не идут", () => {
	assert.deepEqual(habitRows({ active: [], drafts: [DRAFT] }), []);
});

// --- habitsBlock ---

test("habitsBlock: нет ни живых, ни черновиков — null", () => {
	assert.equal(habitsBlock({ active: [], drafts: [] }, DAY, { reload: async () => {} }), null);
});

test("habitsBlock: заголовок «Привычки» и текст строки живой", () => {
	const block = habitsBlock({ active: [{ ...WALK, done: true }], drafts: [] }, DAY, { reload: async () => {} });
	const all = walk(block).map((n) => n.textContent);
	assert.ok(all.includes("Привычки"));
	assert.ok(all.includes("Прогулка · да"));
});

test("habitsBlock: у живой без отметки кнопки «да» и «нет», «снять» нет", () => {
	const block = habitsBlock({ active: [WALK], drafts: [] }, DAY, { reload: async () => {} });
	assert.ok(button(block, "да"));
	assert.ok(button(block, "нет"));
	assert.equal(button(block, "снять"), undefined);
});

test("habitsBlock: у живой с отметкой есть «снять»", () => {
	const block = habitsBlock({ active: [{ ...WALK, done: false }], drafts: [] }, DAY, { reload: async () => {} });
	assert.ok(button(block, "снять"));
});

test("habitsBlock: «да» шлёт mark с habit_id, date дня и done 1", async () => {
	const log = [];
	fakeFetch(log);
	const block = habitsBlock({ active: [WALK], drafts: [] }, DAY, { reload: async () => {} });
	button(block, "да").click();
	await settle();
	assert.equal(log.length, 1);
	assert.ok(log[0].url.endsWith("/api/habit"));
	assert.deepEqual({ ...log[0].body, done: Number(log[0].body.done) }, { habit_id: 1, action: "mark", date: DAY, done: 1 });
});

test("habitsBlock: «нет» шлёт mark с done 0", async () => {
	const log = [];
	fakeFetch(log);
	const block = habitsBlock({ active: [WALK], drafts: [] }, DAY, { reload: async () => {} });
	button(block, "нет").click();
	await settle();
	assert.deepEqual({ ...log[0].body, done: Number(log[0].body.done) }, { habit_id: 1, action: "mark", date: DAY, done: 0 });
});

test("habitsBlock: «снять» шлёт unmark с habit_id и date, без done", async () => {
	const log = [];
	fakeFetch(log);
	const block = habitsBlock({ active: [{ ...WALK, done: true }], drafts: [] }, DAY, { reload: async () => {} });
	button(block, "снять").click();
	await settle();
	assert.equal(log.length, 1);
	assert.deepEqual(log[0].body, { habit_id: 1, action: "unmark", date: DAY });
});

test("habitsBlock: у привычки с единицей — поле числа type=number и подпись «л»", () => {
	const block = habitsBlock({ active: [WATER], drafts: [] }, DAY, { reload: async () => {} });
	const input = walk(block).find((n) => n.tag === "input");
	assert.ok(input);
	assert.equal(input.type, "number");
	assert.ok(walk(block).some((n) => n.tag !== "input" && n.textContent.includes("л") && n.textContent.length <= 4));
});

test("habitsBlock: у привычки без единицы поля числа нет", () => {
	const block = habitsBlock({ active: [WALK], drafts: [] }, DAY, { reload: async () => {} });
	assert.equal(walk(block).filter((n) => n.tag === "input").length, 0);
});

// П23: выбранная кнопка выделена (aria-pressed="true" и класс picked). Числа выдуманные.
const shown = (habit) => habitsBlock({ active: [habit], drafts: [] }, DAY, { reload: async () => {} });
const pressed = (node) => node.attrs["aria-pressed"] === "true";
const picked = (node) => node.className.split(" ").includes("picked");

test("habitsBlock: done 1 — выделена «да», «нет» не выделена", () => {
	const block = shown({ ...WALK, done: 1 });
	assert.ok(pressed(button(block, "да")));
	assert.ok(picked(button(block, "да")));
	assert.ok(!pressed(button(block, "нет")));
	assert.ok(!picked(button(block, "нет")));
});

test("habitsBlock: done 0 — выделена «нет», «да» не выделена", () => {
	const block = shown({ ...WALK, done: 0 });
	assert.ok(pressed(button(block, "нет")));
	assert.ok(picked(button(block, "нет")));
	assert.ok(!pressed(button(block, "да")));
	assert.ok(!picked(button(block, "да")));
});

test("habitsBlock: done null — ничего не выделено", () => {
	const block = shown(WALK);
	for (const text of ["да", "нет"]) {
		assert.ok(!pressed(button(block, text)));
		assert.ok(!picked(button(block, text)));
	}
});

test("habitsBlock: amount записан — число в поле, «да» выделена", () => {
	const block = shown({ ...WATER, done: 1, amount: 1.5 });
	const input = walk(block).find((n) => n.tag === "input");
	assert.equal(Number(input.value), 1.5);
	assert.ok(pressed(button(block, "да")));
});

test("habitsBlock: amount без «.0» — поле 2, не «2.0»", () => {
	const block = shown({ ...WATER, done: 1, amount: 2.0 });
	assert.equal(String(walk(block).find((n) => n.tag === "input").value), "2");
});

test("habitsBlock: amount не записан — поле пустое", () => {
	const block = shown({ ...WATER, done: 1, amount: null });
	assert.equal(walk(block).find((n) => n.tag === "input").value, "");
});

test("habitsBlock: без отметки поле пустое", () => {
	const block = shown(WATER);
	assert.equal(walk(block).find((n) => n.tag === "input").value, "");
});

test("habitsBlock: число в поле и «да» — mark с amount числом, done 1", async () => {
	const log = [];
	fakeFetch(log);
	const block = habitsBlock({ active: [WATER], drafts: [] }, DAY, { reload: async () => {} });
	walk(block).find((n) => n.tag === "input").value = "1.5";
	button(block, "да").click();
	await settle();
	assert.equal(log.length, 1);
	assert.equal(log[0].body.amount, 1.5);
	assert.equal(typeof log[0].body.amount, "number");
	assert.deepEqual({ ...log[0].body, done: Number(log[0].body.done) }, { habit_id: 2, action: "mark", date: DAY, done: 1, amount: 1.5 });
});

test("habitsBlock: черновик — подзаголовок «Предлагает тренер:», имя, кнопки «принять», «отклонить»", () => {
	const block = habitsBlock({ active: [], drafts: [DRAFT] }, DAY, { reload: async () => {} });
	const all = walk(block).map((n) => n.textContent);
	assert.ok(all.includes("Предлагает тренер:"));
	assert.ok(all.some((t) => t.includes("Растяжка")));
	assert.ok(button(block, "принять"));
	assert.ok(button(block, "отклонить"));
});

test("habitsBlock: только черновики — блок есть, подзаголовок есть", () => {
	const block = habitsBlock({ active: [], drafts: [DRAFT] }, DAY, { reload: async () => {} });
	assert.notEqual(block, null);
});

test("habitsBlock: без черновиков подзаголовка «Предлагает тренер:» нет", () => {
	const block = habitsBlock({ active: [WALK], drafts: [] }, DAY, { reload: async () => {} });
	assert.ok(!walk(block).some((n) => n.textContent === "Предлагает тренер:"));
});

test("habitsBlock: «принять» шлёт accept с habit_id черновика", async () => {
	const log = [];
	fakeFetch(log);
	const block = habitsBlock({ active: [], drafts: [DRAFT] }, DAY, { reload: async () => {} });
	button(block, "принять").click();
	await settle();
	assert.equal(log.length, 1);
	assert.equal(log[0].body.habit_id, 5);
	assert.equal(log[0].body.action, "accept");
});

test("habitsBlock: «отклонить» шлёт reject с habit_id черновика", async () => {
	const log = [];
	fakeFetch(log);
	const block = habitsBlock({ active: [], drafts: [DRAFT] }, DAY, { reload: async () => {} });
	button(block, "отклонить").click();
	await settle();
	assert.equal(log.length, 1);
	assert.equal(log[0].body.habit_id, 5);
	assert.equal(log[0].body.action, "reject");
});

test("habitsBlock: записано — день перечитан (reload зван)", async () => {
	const log = [];
	const reloads = [];
	fakeFetch(log);
	const block = habitsBlock({ active: [WALK], drafts: [] }, DAY, { reload: async () => reloads.push(1) });
	button(block, "да").click();
	await settle();
	assert.equal(reloads.length, 1);
});

test("habitsBlock: будущий день (handlers null) — строки текстом, кнопок нет", () => {
	const block = habitsBlock({ active: [{ ...WALK, done: true }, WATER], drafts: [] }, DAY, null);
	assert.equal(buttons(block).length, 0);
	assert.equal(walk(block).filter((n) => n.tag === "input").length, 0);
	const all = walk(block).map((n) => n.textContent);
	assert.ok(all.includes("Прогулка · да"));
	assert.ok(all.includes("Вода · —"));
});

test("habitsBlock: будущий день и только черновики — блок есть (Р6: «нет ни живых, ни черновиков» — карточки нет)", () => {
	assert.notEqual(habitsBlock({ active: [], drafts: [DRAFT] }, DAY, null), null);
});

// --- postHabit ---

test("postHabit: шлёт тело в /api/habit; ok — reload зван", async () => {
	const log = [];
	const reloads = [];
	fakeFetch(log);
	await postHabit({ habit_id: 1, action: "unmark", date: DAY }, async () => reloads.push(1));
	assert.ok(log[0].url.endsWith("/api/habit"));
	assert.deepEqual(log[0].body, { habit_id: 1, action: "unmark", date: DAY });
	assert.equal(reloads.length, 1);
});

const toastText = () => globalThis.document.body.children.findLast((n) => n.className === "toast")?.textContent;

test("postHabit: отказ 400 — текст сервера во всплывашке, reload не зван", async () => {
	const reloads = [];
	fakeFetch([], { ok: false, status: 400, text: async () => "Такой привычки нет." });
	await postHabit({ habit_id: 9, action: "accept" }, async () => reloads.push(1));
	assert.equal(toastText(), "Такой привычки нет.");
	assert.deepEqual(reloads, []);
});

test("postHabit: код 500 — «Не сохранилось, ошибка пульта (код 500)»", async () => {
	fakeFetch([], { ok: false, status: 500, text: async () => "boom" });
	await postHabit({ habit_id: 9, action: "accept" }, async () => {});
	assert.equal(toastText(), "Не сохранилось, ошибка пульта (код 500)");
});

// --- Н57д: привычка с практикой — имя практики и поля «до» / «после» (числа выдуманные) ---

const BREATH = { id: 7, name: "Вздох после обеда", unit: null, done: null, amount: null, practice: "Циклический вздох", before: null, after: null };
const inputsOf = (root) => walk(root).filter((n) => n.tag === "input");
const labelsOf = (root) => walk(root).map((n) => n.textContent);
const typeIn = (input, value) => {
	input.value = String(value);
	for (const handler of input.listeners.input ?? []) handler({ target: input });
	for (const handler of input.listeners.change ?? []) handler({ target: input });
};
const withPractice = (extra = {}) => habitsBlock({ active: [{ ...BREATH, ...extra }], drafts: [] }, DAY, { reload: async () => {} });

test("habitRows: с практикой — «Имя · практика · да / нет / —»", () => {
	const rows = habitRows({
		active: [
			{ ...BREATH, done: 1 },
			{ ...BREATH, id: 8, name: "Вечерний вздох", done: 0 },
			{ ...BREATH, id: 9, name: "Дневной вздох" },
		],
		drafts: [],
	});
	assert.deepEqual(texts(rows), [
		"Вздох после обеда · Циклический вздох · да",
		"Вечерний вздох · Циклический вздох · нет",
		"Дневной вздох · Циклический вздох · —",
	]);
});

test("habitRows: practice null — строка прежняя, без лишнего «·»", () => {
	const rows = habitRows({ active: [{ ...WALK, done: true, practice: null }], drafts: [] });
	assert.deepEqual(texts(rows), ["Прогулка · да"]);
});

test("habitsBlock: у привычки с практикой два поля «до» и «после»", () => {
	const block = withPractice();
	assert.equal(inputsOf(block).length, 2);
	assert.ok(labelsOf(block).includes("до"));
	assert.ok(labelsOf(block).includes("после"));
});

test("habitsBlock: у привычки без практики полей «до» и «после» нет", () => {
	const block = habitsBlock({ active: [{ ...WALK, practice: null }], drafts: [] }, DAY, { reload: async () => {} });
	assert.equal(inputsOf(block).length, 0);
	assert.ok(!labelsOf(block).includes("до"));
});

test("habitsBlock: будущий день — у привычки с практикой строка текстом, полей нет", () => {
	const block = habitsBlock({ active: [BREATH], drafts: [] }, DAY, null);
	assert.equal(inputsOf(block).length, 0);
	assert.ok(labelsOf(block).includes("Вздох после обеда · Циклический вздох · —"));
});

test("habitsBlock: «да» с обоими числами — mark с before и after числами", async () => {
	const log = [];
	fakeFetch(log);
	const block = withPractice();
	const [before, after] = inputsOf(block);
	typeIn(before, 6);
	typeIn(after, 3);
	button(block, "да").click();
	await settle();
	assert.equal(log.length, 1);
	assert.ok(log[0].url.endsWith("/api/habit"));
	assert.deepEqual({ ...log[0].body, done: Number(log[0].body.done) }, { habit_id: 7, action: "mark", date: DAY, done: 1, before: 6, after: 3 });
	assert.equal(typeof log[0].body.before, "number");
	assert.equal(typeof log[0].body.after, "number");
});

test("habitsBlock: нули «до» и «после» уходят нулями", async () => {
	const log = [];
	fakeFetch(log);
	const block = withPractice();
	const [before, after] = inputsOf(block);
	typeIn(before, 0);
	typeIn(after, 0);
	button(block, "да").click();
	await settle();
	assert.equal(log[0].body.before, 0);
	assert.equal(log[0].body.after, 0);
});

test("habitsBlock: «да» без цифр — отметка без before и after (развилка 3, вариант 1)", async () => {
	const log = [];
	fakeFetch(log);
	const block = withPractice();
	button(block, "да").click();
	await settle();
	assert.equal(log.length, 1);
	assert.ok(!("before" in log[0].body));
	assert.ok(!("after" in log[0].body));
});

for (const [name, values] of [["только «до»", [6, ""]], ["только «после»", ["", 3]]]) {
	test(`habitsBlock: «да» с одним полем (${name}) не уходит — цифры только парой`, async () => {
		const log = [];
		fakeFetch(log);
		const block = withPractice();
		const fields = inputsOf(block);
		for (const [index, value] of values.entries()) if (value !== "") typeIn(fields[index], value);
		button(block, "да").click();
		await settle();
		assert.equal(log.length, 0);
	});
}

test("habitsBlock: «да» с 11 в поле не уходит", async () => {
	const log = [];
	fakeFetch(log);
	const block = withPractice();
	const [before, after] = inputsOf(block);
	typeIn(before, 11);
	typeIn(after, 3);
	button(block, "да").click();
	await settle();
	assert.equal(log.length, 0);
});

test("habitsBlock: «нет» не шлёт цифры, даже если поля заполнены", async () => {
	const log = [];
	fakeFetch(log);
	const block = withPractice();
	const [before, after] = inputsOf(block);
	typeIn(before, 6);
	typeIn(after, 3);
	button(block, "нет").click();
	await settle();
	assert.equal(log.length, 1);
	assert.ok(!("before" in log[0].body));
	assert.ok(!("after" in log[0].body));
	assert.equal(Number(log[0].body.done), 0);
});

test("habitsBlock: после перезагрузки записанное видно в полях — 6 и 3", () => {
	const block = withPractice({ done: 1, before: 6, after: 3 });
	const [before, after] = inputsOf(block);
	assert.equal(String(before.value), "6");
	assert.equal(String(after.value), "3");
});

test("habitsBlock: записанный ноль показан нулём, не пустым полем", () => {
	const block = withPractice({ done: 1, before: 0, after: 0 });
	const [before, after] = inputsOf(block);
	assert.equal(String(before.value), "0");
	assert.equal(String(after.value), "0");
});

test("habitsBlock: замера нет — поля пустые", () => {
	const [before, after] = inputsOf(withPractice({ done: 1 }));
	assert.equal(before.value, "");
	assert.equal(after.value, "");
});

test("habitsBlock: «снять» у привычки с практикой — unmark без цифр", async () => {
	const log = [];
	fakeFetch(log);
	const block = withPractice({ done: 1, before: 6, after: 3 });
	button(block, "снять").click();
	await settle();
	assert.deepEqual(log[0].body, { habit_id: 7, action: "unmark", date: DAY });
});

test("habitsBlock: шаги практики не показываются", () => {
	const block = withPractice({ practice_steps: "вдох 4, пауза 2", steps: "вдох 4, пауза 2" });
	assert.ok(!labelsOf(block).some((t) => t.includes("вдох 4")));
});

test("habitsBlock: привычка с единицей и практикой — число и «до»/«после» вместе в mark", async () => {
	const log = [];
	fakeFetch(log);
	const block = withPractice({ unit: "мин" });
	const amount = inputsOf(block).find((n) => n.className === "habit-amount");
	const [before, after] = inputsOf(block).filter((n) => n !== amount);
	typeIn(amount, 2);
	typeIn(before, 6);
	typeIn(after, 3);
	button(block, "да").click();
	await settle();
	assert.equal(log[0].body.amount, 2);
	assert.equal(log[0].body.before, 6);
	assert.equal(log[0].body.after, 3);
});

test("habitsBlock: дробное в одном поле при пустом втором — «да» не уходит (не путать с пустым)", async () => {
	const log = [];
	fakeFetch(log);
	const block = withPractice();
	const [before] = inputsOf(block);
	typeIn(before, "5.5");
	button(block, "да").click();
	await settle();
	assert.equal(log.length, 0);
});
