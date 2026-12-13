// Конструктор форм в пульте (П16ж, Р25–Р27). Данные вымышленные.
// Контракт для кода — form-builder.js:
//   openBuilder(box, {onCreated, onCancel}) рисует в box; builderBusy() — true, пока конструктор открыт.
//   Первый input (текст) — название формы; карточка поля — узел с классом builder-field;
//   в карточке: кнопки типов с подписями «число», «шкала», «да/нет», «выбор», «несколько из списка»
//   (нажатая — класс on), текстовые input по порядку: подпись, затем единица (число) | два полюса (шкала) |
//   варианты (выбор, список); input type=number — «от», «до» у числа; checkbox — «обязательное»;
//   кнопка «✕» в шапке карточки убирает поле; вариант — узел с классом builder-option (input + «✕»).
//   Кнопки «+ поле», «+ вариант» (скрыты — hidden: true или нет в дереве), «Создать», «Отмена».
//   Строка причины — класс builder-problem; текст — draftProblem или пусто.
//   Изменение input/checkbox слушается через addEventListener "input" и/или "change" (тест зовёт оба).
//   «Создать» → postJson("/api/form", createPayload); успех: toast("Форма заведена") и onCreated().
import test from "node:test";
import assert from "node:assert/strict";

function fakeNode(tag) {
	const node = {
		tag,
		className: "",
		textContent: "",
		hidden: false,
		disabled: false,
		checked: false,
		value: "",
		type: "",
		children: [],
		parent: null,
		listeners: {},
		dataset: {},
		get firstChild() {
			return this.children[0] ?? null;
		},
		get isConnected() {
			let top = this;
			while (top.parent) top = top.parent;
			return !top.created;
		},
		setAttribute() {},
		addEventListener(name, handler) {
			(this.listeners[name] ??= []).push(handler);
		},
		append(...items) {
			for (const item of items) {
				if (typeof item === "string") continue;
				item.parent = this;
				this.children.push(item);
			}
		},
		replaceChildren(...items) {
			for (const old of this.children) old.parent = null;
			this.children = [];
			this.append(...items);
		},
		remove() {
			if (this.parent) this.parent.children = this.parent.children.filter((child) => child !== this);
			this.parent = null;
		},
		focus() {},
	};
	const tokens = () => node.className.split(" ").filter(Boolean);
	node.classList = {
		add: (...names) => (node.className = [...new Set([...tokens(), ...names])].join(" ")),
		remove: (...names) => (node.className = tokens().filter((t) => !names.includes(t)).join(" ")),
		toggle: (name, force) => {
			const has = tokens().includes(name);
			const want = force ?? !has;
			if (want && !has) node.classList.add(name);
			if (!want && has) node.classList.remove(name);
			return want;
		},
		contains: (name) => tokens().includes(name),
	};
	return node;
}

globalThis.document = {
	getElementById: () => fakeNode("div"),
	activeElement: null,
	body: fakeNode("body"),
	createElement: (tag) => Object.assign(fakeNode(tag), { created: true }),
	createElementNS: (_ns, tag) => Object.assign(fakeNode(tag), { created: true }),
};

const all = (node) => node.children.flatMap((child) => [child, ...all(child)]);
const turn = () => new Promise((resolve) => setTimeout(resolve, 0));
const has = (node, name) => node.className.split(" ").includes(name);
const button = (root, text) => all(root).find((n) => n.tag === "button" && n.textContent === text);
const toastText = () => globalThis.document.body.children.find((n) => n.className.includes("toast"))?.textContent;
const hidden = (node) => !node || node.hidden === true;
const cards = (box) => all(box).filter((n) => has(n, "builder-field"));
const textInputs = (root) => all(root).filter((n) => n.tag === "input" && n.type !== "checkbox" && n.type !== "number");
const numberInputs = (root) => all(root).filter((n) => n.tag === "input" && n.type === "number");
const checkbox = (root) => all(root).find((n) => n.tag === "input" && n.type === "checkbox");
const optionRows = (card) => all(card).filter((n) => has(n, "builder-option"));
const problem = (box) => all(box).find((n) => has(n, "builder-problem"))?.textContent ?? "";
const titleInput = (box) => textInputs(box)[0];

const fire = async (node, names, event) => {
	for (const name of names) for (const handler of node.listeners[name] ?? []) await handler(event);
	await turn();
};
const typeIn = async (node, value) => {
	node.value = value;
	await fire(node, ["input", "change"], { target: node });
};
const check = async (node, value) => {
	node.checked = value;
	await fire(node, ["input", "change", "click"], { target: node });
};
const click = async (node) => {
	await node.listeners.click[0]({ preventDefault() {} });
	await turn();
	await turn();
};

const { openBuilder, builderBusy } = await import("../../src/ai_coach/web/static/form-builder.js");

function serve({ ok = true, status = 200, text = "{}" } = {}) {
	const posts = [];
	globalThis.fetch = async (url, init) => {
		posts.push({ url, init, body: JSON.parse(init.body) });
		return { ok, status, text: async () => text, json: async () => ({}) };
	};
	return posts;
}

// POST ждёт: finish() завершает его успешным ответом.
function serveDeferred() {
	let finish;
	globalThis.fetch = async () =>
		new Promise((resolve) => {
			finish = () => resolve({ ok: true, status: 200, text: async () => "{}", json: async () => ({}) });
		});
	return () => finish();
}

function start() {
	const calls = { created: 0, cancelled: 0 };
	const box = fakeNode("div");
	openBuilder(box, { onCreated: () => (calls.created += 1), onCancel: () => (calls.cancelled += 1) });
	return { box, calls };
}

// черновик, годный к созданию: название и подпись первого поля
async function fillValid(box, title = "Новый опрос", label = "Усталость") {
	await typeIn(titleInput(box), title);
	await typeIn(textInputs(cards(box)[0])[0], label);
}

test("открытие: название и одна карточка поля, «Создать» и «Отмена»", () => {
	const { box } = start();
	assert.ok(titleInput(box));
	assert.equal(cards(box).length, 1);
	assert.ok(button(box, "Создать"));
	assert.ok(button(box, "Отмена"));
});

test("открытие: пустой черновик — причина названия и «Создать» неактивна", () => {
	const { box } = start();
	assert.equal(problem(box), "Название формы — от 1 до 24 знаков.");
	assert.equal(button(box, "Создать").disabled, true);
});

test("builderBusy: true пока конструктор открыт", () => {
	start();
	assert.equal(builderBusy(), true);
});

test("«Отмена»: onCancel один раз, POST не ушёл", async () => {
	const posts = serve();
	const { box, calls } = start();
	await click(button(box, "Отмена"));
	assert.equal(calls.cancelled, 1);
	assert.equal(calls.created, 0);
	assert.equal(posts.length, 0);
});

test("карточка: пять кнопок типов, по умолчанию нажата «число»", () => {
	const { box } = start();
	const card = cards(box)[0];
	for (const word of ["число", "шкала", "да/нет", "выбор", "несколько из списка"]) {
		assert.ok(button(card, word), word);
	}
	assert.equal(has(button(card, "число"), "on"), true);
	assert.equal(has(button(card, "шкала"), "on"), false);
});

test("карточка числа: подпись и единица, два числовых поля «от» и «до», checkbox, «✕»", () => {
	const { box } = start();
	const card = cards(box)[0];
	assert.equal(textInputs(card).length, 2);
	assert.equal(numberInputs(card).length, 2);
	assert.ok(checkbox(card));
	assert.ok(button(card, "✕"));
	assert.equal(checkbox(card).checked, false);
});

test("смена типа на «шкала»: нажата она, подпись и два полюса, граничных полей нет", async () => {
	const { box } = start();
	await click(button(cards(box)[0], "шкала"));
	const card = cards(box)[0];
	assert.equal(has(button(card, "шкала"), "on"), true);
	assert.equal(has(button(card, "число"), "on"), false);
	assert.equal(textInputs(card).length, 3);
	assert.equal(numberInputs(card).length, 0);
});

test("тип «да/нет»: только подпись, без свойств", async () => {
	const { box } = start();
	await click(button(cards(box)[0], "да/нет"));
	const card = cards(box)[0];
	assert.equal(textInputs(card).length, 1);
	assert.equal(numberInputs(card).length, 0);
	assert.equal(button(card, "+ вариант"), undefined);
});

test("тип «выбор»: подпись и два пустых варианта, «+ вариант»", async () => {
	const { box } = start();
	await click(button(cards(box)[0], "выбор"));
	const card = cards(box)[0];
	assert.equal(optionRows(card).length, 2);
	assert.equal(textInputs(card).length, 3);
	assert.ok(button(card, "+ вариант"));
});

test("«+ вариант» у выбора: на шести вариантах скрыта", async () => {
	const { box } = start();
	await click(button(cards(box)[0], "выбор"));
	for (let i = 0; i < 4; i += 1) await click(button(cards(box)[0], "+ вариант"));
	assert.equal(optionRows(cards(box)[0]).length, 6);
	assert.equal(hidden(button(cards(box)[0], "+ вариант")), true);
});

test("«+ вариант» у выбора: на пяти вариантах виден", async () => {
	const { box } = start();
	await click(button(cards(box)[0], "выбор"));
	for (let i = 0; i < 3; i += 1) await click(button(cards(box)[0], "+ вариант"));
	assert.equal(optionRows(cards(box)[0]).length, 5);
	assert.equal(hidden(button(cards(box)[0], "+ вариант")), false);
});

test("«+ вариант» у списка: виден на семи, скрыт на восьми", async () => {
	const { box } = start();
	await click(button(cards(box)[0], "несколько из списка"));
	for (let i = 0; i < 5; i += 1) await click(button(cards(box)[0], "+ вариант"));
	assert.equal(optionRows(cards(box)[0]).length, 7);
	assert.equal(hidden(button(cards(box)[0], "+ вариант")), false);
	await click(button(cards(box)[0], "+ вариант"));
	assert.equal(optionRows(cards(box)[0]).length, 8);
	assert.equal(hidden(button(cards(box)[0], "+ вариант")), true);
});

test("«✕» у варианта убирает вариант", async () => {
	const { box } = start();
	await click(button(cards(box)[0], "выбор"));
	await click(button(cards(box)[0], "+ вариант"));
	assert.equal(optionRows(cards(box)[0]).length, 3);
	await click(button(optionRows(cards(box)[0])[0], "✕"));
	assert.equal(optionRows(cards(box)[0]).length, 2);
});

test("«+ поле»: добавляет карточку, новая — «число»", async () => {
	const { box } = start();
	await click(button(box, "+ поле"));
	assert.equal(cards(box).length, 2);
	assert.equal(has(button(cards(box)[1], "число"), "on"), true);
});

test("«+ поле»: на восьми полях скрыта, на семи видна", async () => {
	const { box } = start();
	for (let i = 0; i < 6; i += 1) await click(button(box, "+ поле"));
	assert.equal(cards(box).length, 7);
	assert.equal(hidden(button(box, "+ поле")), false);
	await click(button(box, "+ поле"));
	assert.equal(cards(box).length, 8);
	assert.equal(hidden(button(box, "+ поле")), true);
});

test("«✕» у поля убирает карточку, остальные на месте; скрытая «+ поле» возвращается", async () => {
	const { box } = start();
	for (let i = 0; i < 7; i += 1) await click(button(box, "+ поле"));
	await click(button(cards(box)[3], "✕"));
	assert.equal(cards(box).length, 7);
	assert.equal(hidden(button(box, "+ поле")), false);
});

test("причина: пока подпись пуста — её текст; «Создать» неактивна", async () => {
	const { box } = start();
	await typeIn(titleInput(box), "Новый опрос");
	assert.equal(problem(box), "Поле 1: подпись — от 1 до 40 знаков.");
	assert.equal(button(box, "Создать").disabled, true);
});

test("причина: черновик годен — строка пуста, «Создать» активна", async () => {
	const { box } = start();
	await fillValid(box);
	assert.equal(problem(box), "");
	assert.equal(button(box, "Создать").disabled, false);
});

test("причина: у шкалы без полюсов — слова сервера", async () => {
	const { box } = start();
	await fillValid(box);
	await click(button(cards(box)[0], "шкала"));
	assert.equal(problem(box), "Поле 1: у шкалы оба полюса — от 1 до 24 знаков.");
	assert.equal(button(box, "Создать").disabled, true);
});

test("причина: у выбора с пустыми вариантами — слова сервера", async () => {
	const { box } = start();
	await fillValid(box);
	await click(button(cards(box)[0], "выбор"));
	assert.equal(problem(box), "Поле 1: вариант — от 1 до 24 знаков.");
});

test("причина: номер поля в тексте — порядковый", async () => {
	const { box } = start();
	await fillValid(box);
	await click(button(box, "+ поле"));
	assert.equal(problem(box), "Поле 2: подпись — от 1 до 40 знаков.");
});

test("«Создать»: POST /api/form с телом create без ключей", async () => {
	const posts = serve();
	const { box } = start();
	await fillValid(box, "  Новый опрос ", "Усталость");
	await check(checkbox(cards(box)[0]), true);
	await click(button(box, "Создать"));
	assert.equal(posts.length, 1);
	assert.equal(posts[0].url, "/api/form");
	assert.deepEqual(posts[0].body, {
		action: "create",
		title: "Новый опрос",
		fields: [{ type: "number", label: "Усталость", required: true }],
	});
});

test("«Создать»: единица и границы числа уходят числами", async () => {
	const posts = serve();
	const { box } = start();
	await fillValid(box, "Новый опрос", "Вес");
	const card = cards(box)[0];
	await typeIn(textInputs(card)[1], "кг");
	await typeIn(numberInputs(card)[0], "40");
	await typeIn(numberInputs(card)[1], "120");
	await click(button(box, "Создать"));
	assert.deepEqual(posts[0].body.fields, [{ type: "number", label: "Вес", required: false, unit: "кг", min: 40, max: 120 }]);
});

test("смена типа сохраняет подпись и «обязательное», свойства прежнего типа не уходят", async () => {
	const posts = serve();
	const { box } = start();
	await fillValid(box, "Новый опрос", "Вес");
	await check(checkbox(cards(box)[0]), true);
	await typeIn(textInputs(cards(box)[0])[1], "кг");
	await click(button(cards(box)[0], "да/нет"));
	assert.equal(textInputs(cards(box)[0])[0].value, "Вес");
	assert.equal(checkbox(cards(box)[0]).checked, true);
	await click(button(box, "Создать"));
	assert.deepEqual(posts[0].body.fields, [{ type: "yesno", label: "Вес", required: true }]);
});

test("«Создать»: выбор с вариантами, поля в порядке добавления", async () => {
	const posts = serve();
	const { box } = start();
	await fillValid(box, "Новый опрос", "Первое");
	await click(button(box, "+ поле"));
	const second = cards(box)[1];
	await typeIn(textInputs(second)[0], "Второе");
	await click(button(second, "выбор"));
	const [, a, b] = textInputs(cards(box)[1]);
	await typeIn(a, "да");
	await typeIn(b, "нет");
	await click(button(box, "Создать"));
	assert.deepEqual(posts[0].body.fields, [
		{ type: "number", label: "Первое", required: false },
		{ type: "choice", label: "Второе", required: false, options: ["да", "нет"] },
	]);
});

test("успех: тост «Форма заведена», onCreated один раз, onCancel нет, builderBusy false", async () => {
	serve();
	const { box, calls } = start();
	await fillValid(box);
	await click(button(box, "Создать"));
	assert.equal(toastText(), "Форма заведена");
	assert.equal(calls.created, 1);
	assert.equal(calls.cancelled, 0);
	assert.equal(builderBusy(), false);
});

test("на время POST «Создать» неактивна, после успеха onCreated зовётся один раз", async () => {
	const finish = serveDeferred();
	const { box, calls } = start();
	await fillValid(box);
	const create = button(box, "Создать");
	const pending = create.listeners.click[0]({ preventDefault() {} });
	await turn();
	assert.equal(create.disabled, true);
	assert.equal(calls.created, 0);
	finish();
	await pending;
	await turn();
	assert.equal(calls.created, 1);
});

test("отказ сервера: текст тостом, onCreated нет, конструктор открыт", async () => {
	serve({ ok: false, status: 409, text: "Такое название уже занято" });
	const { box, calls } = start();
	await fillValid(box);
	await click(button(box, "Создать"));
	assert.equal(toastText(), "Такое название уже занято");
	assert.equal(calls.created, 0);
	assert.equal(builderBusy(), true);
});

test("отказ сервера: черновик цел, «Создать» снова активна", async () => {
	serve({ ok: false, status: 409, text: "Такое название уже занято" });
	const { box } = start();
	await fillValid(box, "Новый опрос", "Усталость");
	await click(button(box, "Создать"));
	assert.equal(titleInput(box).value, "Новый опрос");
	assert.equal(textInputs(cards(box)[0])[0].value, "Усталость");
	assert.equal(button(box, "Создать").disabled, false);
});

test("после отказа повторное «Создать» отправляет тот же черновик", async () => {
	const posts = serve({ ok: false, status: 409, text: "Такое название уже занято" });
	const { box } = start();
	await fillValid(box);
	await click(button(box, "Создать"));
	await click(button(box, "Создать"));
	assert.equal(posts.length, 2);
	assert.deepEqual(posts[0].body, posts[1].body);
});

test("builderBusy: корень конструктора убран из страницы — false", () => {
	const { box } = start();
	assert.equal(builderBusy(), true);
	box.children[0].remove();
	assert.equal(builderBusy(), false);
});

test("builderBusy: box перерисован чужим содержимым — false", () => {
	const { box } = start();
	box.replaceChildren(fakeNode("p"));
	assert.equal(builderBusy(), false);
});

test("на время POST «Отмена» неактивна, после отказа снова активна", async () => {
	let finish;
	globalThis.fetch = async () =>
		new Promise((resolve) => {
			finish = () => resolve({ ok: false, status: 409, text: async () => "занято", json: async () => ({}) });
		});
	const { box } = start();
	await fillValid(box);
	const pending = button(box, "Создать").listeners.click[0]({ preventDefault() {} });
	await turn();
	assert.equal(button(box, "Отмена").disabled, true);
	finish();
	await pending;
	await turn();
	assert.equal(button(box, "Отмена").disabled, false);
});

test("«Отмена» до отправки активна", () => {
	const { box } = start();
	assert.equal(button(box, "Отмена").disabled, false);
});

test("граница не разобрана браузером (badInput): «границы — числа», «Создать» неактивна", async () => {
	const { box } = start();
	await fillValid(box);
	const low = numberInputs(cards(box)[0])[0];
	low.value = "";
	low.validity = { badInput: true };
	await fire(low, ["input", "change"], { target: low });
	assert.equal(problem(box), "Поле 1: границы — числа.");
	assert.equal(button(box, "Создать").disabled, true);
});

test("граница снова разобрана (badInput false, пусто): причина уходит", async () => {
	const { box } = start();
	await fillValid(box);
	const low = numberInputs(cards(box)[0])[0];
	low.validity = { badInput: true };
	await fire(low, ["input", "change"], { target: low });
	low.validity = { badInput: false };
	low.value = "";
	await fire(low, ["input", "change"], { target: low });
	assert.equal(problem(box), "");
	assert.equal(button(box, "Создать").disabled, false);
});

async function badBound(box) {
	await fillValid(box);
	const low = numberInputs(cards(box)[0])[0];
	low.value = "";
	low.validity = { badInput: true };
	await fire(low, ["input", "change"], { target: low });
	assert.equal(problem(box), "Поле 1: границы — числа.");
}

test("граница с badInput: после «+ поле» перерисовка сбрасывает её, input пуст, причина уходит", async () => {
	const { box } = start();
	await badBound(box);
	await click(button(box, "+ поле"));
	assert.equal(numberInputs(cards(box)[0])[0].value, "");
	assert.notEqual(problem(box), "Поле 1: границы — числа.");
});

test("граница с badInput: после смены типа и возврата — пусто, «Создать» активна", async () => {
	const { box } = start();
	await badBound(box);
	await click(button(cards(box)[0], "шкала"));
	await click(button(cards(box)[0], "число"));
	assert.equal(numberInputs(cards(box)[0])[0].value, "");
	assert.equal(problem(box), "");
	assert.equal(button(box, "Создать").disabled, false);
});

test("граница «до» с badInput: тоже сбрасывается при перерисовке", async () => {
	const { box } = start();
	await fillValid(box);
	const high = numberInputs(cards(box)[0])[1];
	high.validity = { badInput: true };
	await fire(high, ["input", "change"], { target: high });
	assert.equal(problem(box), "Поле 1: границы — числа.");
	await click(button(cards(box)[0], "да/нет"));
	await click(button(cards(box)[0], "число"));
	assert.equal(problem(box), "");
});

test("текстовые input без maxLength — предел показывает строка причины", async () => {
	const { box } = start();
	for (const word of ["число", "шкала", "выбор"]) {
		await click(button(cards(box)[0], word));
		for (const input of [titleInput(box), ...textInputs(cards(box)[0])]) {
			assert.equal(input.maxLength, undefined, word);
		}
	}
});

test("название из 24 эмодзи: причины нет; из 25 — причина названия", async () => {
	const { box } = start();
	await fillValid(box, "😀".repeat(24), "Усталость");
	assert.equal(problem(box), "");
	await typeIn(titleInput(box), "😀".repeat(25));
	assert.equal(problem(box), "Название формы — от 1 до 24 знаков.");
});

test("builderBusy: после «Отмена» false", async () => {
	const { box } = start();
	await click(button(box, "Отмена"));
	assert.equal(builderBusy(), false);
});
