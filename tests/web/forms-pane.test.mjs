// Блок «Формы» во вкладке «Состояние» (П16е, Р22–Р24). Данные вымышленные.
// Контракт для кода (имена экспортов):
//   forms-model.js: sortForms(forms) -> новые сверху по created_at (новый массив);
//     fieldsLine(fields) -> «подпись — тип; …» (число с единицей: «Вес — число, кг»);
//     archivePayload(name) -> {action: "archive", name}; EMPTY_TEXT = «Форм пока нет»;
//     CONFIRM_TEXT = «Снять? События и ответы с этой формой останутся».
//   forms-pane.js: mountForms(box) — async, грузит GET /api/forms и рисует в box; у формы кнопка «Снять»
//     (button, textContent «Снять»); подтверждение — элемент с CONFIRM_TEXT и кнопки «Да, снять», «Отмена»;
//     POST /api/form через postJson; отказ — toast; ошибка загрузки — элемент className "error"
//     с текстом «Не удалось загрузить: …».
import test from "node:test";
import assert from "node:assert/strict";

function fakeNode(tag) {
	return {
		tag,
		className: "",
		textContent: "",
		hidden: false,
		disabled: false,
		value: "",
		type: "",
		children: [],
		parent: null,
		listeners: {},
		dataset: {},
		classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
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
			if (this.parent) this.parent.children = this.parent.children.filter((node) => node !== this);
			this.parent = null;
		},
		focus() {},
	};
}

globalThis.document = {
	getElementById: () => fakeNode("div"),
	activeElement: null,
	body: fakeNode("body"),
	createElement: (tag) => Object.assign(fakeNode(tag), { created: true }),
	createElementNS: (_ns, tag) => Object.assign(fakeNode(tag), { created: true }),
};

// В странице — узел, чья верхушка цепочки родителей не создана через document (тестовый box или body).
const model = await import("../../src/ai_coach/web/static/forms-model.js");
const { mountForms } = await import("../../src/ai_coach/web/static/forms-pane.js");

const WEIGHT = { key: "f1", type: "number", label: "Вес", unit: "кг" };
const MOOD = { key: "f2", type: "scale", label: "Настроение" };
const SLEPT = { key: "f3", type: "yesno", label: "Выспался" };
const KIND = { key: "f4", type: "choice", label: "Тип", options: ["а", "б"] };
const TAGS = { key: "f5", type: "multi", label: "Что болит", options: ["спина", "шея"] };

const OLD = { name: "my1", title: "Старая", fields: [WEIGHT], created_at: "2026-12-01T10:00:00" };
const NEW = { name: "my2", title: "Новая", fields: [MOOD, SLEPT], created_at: "2026-12-10T10:00:00" };

test("sortForms: новые сверху по created_at", () => {
	assert.deepEqual(model.sortForms([OLD, NEW]).map((f) => f.name), ["my2", "my1"]);
});

test("sortForms: исходный массив не меняется", () => {
	const source = [OLD, NEW];
	model.sortForms(source);
	assert.deepEqual(source.map((f) => f.name), ["my1", "my2"]);
});

test("fieldsLine: число с единицей — «Вес — число, кг»", () => {
	assert.equal(model.fieldsLine([WEIGHT]), "Вес — число, кг");
});

test("fieldsLine: число без единицы — просто «число»", () => {
	assert.equal(model.fieldsLine([{ key: "f1", type: "number", label: "Шаги" }]), "Шаги — число");
});

test("fieldsLine: типы словами, поля через «; »", () => {
	assert.equal(
		model.fieldsLine([MOOD, SLEPT, KIND, TAGS]),
		"Настроение — шкала; Выспался — да/нет; Тип — выбор; Что болит — несколько из списка",
	);
});

test("archivePayload: снятие формы по имени", () => {
	assert.deepEqual(model.archivePayload("my7"), { action: "archive", name: "my7" });
});

test("тексты: пустой список и подтверждение", () => {
	assert.equal(model.EMPTY_TEXT, "Форм пока нет");
	assert.equal(model.CONFIRM_TEXT, "Снять? События и ответы с этой формой останутся");
});

// --- панель ---

const all = (node) => node.children.flatMap((child) => [child, ...all(child)]);
const turn = () => new Promise((resolve) => setTimeout(resolve, 0));
const texts = (box) => all(box).map((node) => node.textContent);
const button = (box, text) => all(box).find((node) => node.tag === "button" && node.textContent === text);
const click = async (node) => {
	await node.listeners.click[0]({ preventDefault() {} });
	await turn();
	await turn();
};
const toastText = () => globalThis.document.body.children.find((n) => n.className === "toast")?.textContent;

function serve({ forms = [OLD, NEW], list = true, archive = { ok: true, status: 200, text: "{}" } } = {}) {
	globalThis.calls = [];
	globalThis.fetch = async (url, init) => {
		globalThis.calls.push({ url, init });
		if (init?.method === "POST") {
			return { ok: archive.ok, status: archive.status, text: async () => archive.text, json: async () => ({}) };
		}
		if (!list) return { ok: false, status: 500, text: async () => "сбой сервера" };
		return { ok: true, status: 200, json: async () => ({ forms }), text: async () => "" };
	};
}

async function open(options) {
	serve(options);
	const box = fakeNode("div");
	await mountForms(box);
	await turn();
	return box;
}

// кнопка «Снять» у формы с названием title: ближайший общий предок кнопки и названия
const removeFor = (box, title) => {
	const owner = all(box).find((n) => n.tag === "li" && texts(n).includes(title));
	return button(owner, "Снять");
};

test("панель: грузит GET /api/forms, формы новые сверху, у каждой строка полей", async () => {
	const box = await open();
	assert.equal(globalThis.calls[0].url, "/api/forms");
	const t = texts(box);
	assert.ok(t.indexOf("Новая") < t.indexOf("Старая"));
	assert.ok(t.includes("Настроение — шкала; Выспался — да/нет"));
	assert.ok(t.includes("Вес — число, кг"));
});

test("панель: форм нет — «Форм пока нет»", async () => {
	const box = await open({ forms: [] });
	assert.ok(texts(box).includes("Форм пока нет"));
});

test("панель: подтверждения до нажатия нет", async () => {
	const box = await open();
	assert.ok(!texts(box).includes(model.CONFIRM_TEXT));
	assert.equal(button(box, "Да, снять"), undefined);
});

test("«Снять»: показывает подтверждение и «Да, снять» / «Отмена», POST не ушёл", async () => {
	const box = await open();
	await click(removeFor(box, "Старая"));
	assert.ok(texts(box).includes(model.CONFIRM_TEXT));
	assert.ok(button(box, "Да, снять"));
	assert.ok(button(box, "Отмена"));
	assert.equal(globalThis.calls.filter((c) => c.init?.method === "POST").length, 0);
});

test("«Отмена»: подтверждение исчезает, форма на месте", async () => {
	const box = await open();
	await click(removeFor(box, "Старая"));
	await click(button(box, "Отмена"));
	assert.ok(!texts(box).includes(model.CONFIRM_TEXT));
	assert.equal(button(box, "Да, снять"), undefined);
	assert.ok(texts(box).includes("Старая"));
	assert.equal(globalThis.calls.filter((c) => c.init?.method === "POST").length, 0);
});

test("«Да, снять»: POST /api/form {action: archive, name}, форма уходит из списка, другая остаётся", async () => {
	const box = await open();
	await click(removeFor(box, "Старая"));
	await click(button(box, "Да, снять"));
	const posts = globalThis.calls.filter((c) => c.init?.method === "POST");
	assert.equal(posts.length, 1);
	assert.equal(posts[0].url, "/api/form");
	assert.deepEqual(JSON.parse(posts[0].init.body), { action: "archive", name: "my1" });
	assert.ok(!texts(box).includes("Старая"));
	assert.ok(texts(box).includes("Новая"));
});

test("отказ сервера: текст сервера тостом, форма остаётся", async () => {
	const box = await open({ archive: { ok: false, status: 409, text: "форму уже сняли" } });
	await click(removeFor(box, "Старая"));
	await click(button(box, "Да, снять"));
	assert.equal(toastText(), "форму уже сняли");
	assert.ok(texts(box).includes("Старая"));
});

test("ошибка загрузки: строка ошибки в блоке", async () => {
	const box = await open({ list: false });
	const error = all(box).find((n) => n.className === "error");
	assert.equal(error.textContent, "Не удалось загрузить: сбой сервера");
});

// --- правки по ревью: занятость, повторное нажатие, «нет такой формы», отклик, устаревший GET ---

const { formsBusy, setFormsChanged } = await import("../../src/ai_coach/web/static/forms-pane.js");

const GONE = { ok: false, status: 409, text: "Такой активной формы нет" };

test("formsBusy: false до нажатия, true при открытом подтверждении", async () => {
	const box = await open();
	assert.equal(formsBusy(), false);
	await click(removeFor(box, "Старая"));
	assert.equal(formsBusy(), true);
});

test("formsBusy: false после «Отмена»", async () => {
	const box = await open();
	await click(removeFor(box, "Старая"));
	await click(button(box, "Отмена"));
	assert.equal(formsBusy(), false);
});

test("formsBusy: false после успешного снятия", async () => {
	const box = await open();
	await click(removeFor(box, "Старая"));
	await click(button(box, "Да, снять"));
	assert.equal(formsBusy(), false);
});

test("mountForms с тем же списком: подтверждение на месте, formsBusy true", async () => {
	const box = await open();
	await click(removeFor(box, "Старая"));
	await mountForms(box);
	assert.ok(texts(box).includes(model.CONFIRM_TEXT));
	assert.equal(formsBusy(), true);
});

test("mountForms с изменённым списком: перерисовка, подтверждения нет, formsBusy false", async () => {
	const box = await open();
	await click(removeFor(box, "Старая"));
	serve({ forms: [NEW] });
	await mountForms(box);
	assert.ok(!texts(box).includes(model.CONFIRM_TEXT));
	assert.ok(!texts(box).includes("Старая"));
	assert.equal(formsBusy(), false);
});

test("formsBusy: false, если блок лежит в скрытой панели", async () => {
	const box = await open();
	const panel = { hidden: true };
	box.closest = (selector) => (selector === "[data-panel]" ? panel : null);
	await click(removeFor(box, "Старая"));
	assert.ok(texts(box).includes(model.CONFIRM_TEXT));
	assert.equal(formsBusy(), false);
	panel.hidden = false;
	assert.equal(formsBusy(), true);
});

// POST ждёт: finish(response) отдаёт его ответ; GET отвечает сразу списком forms().
function servePostDeferred(forms) {
	let finish;
	globalThis.fetch = async (_url, init) => {
		if (init?.method === "POST") return new Promise((resolve) => (finish = resolve));
		return { ok: true, status: 200, json: async () => ({ forms: forms() }), text: async () => "" };
	};
	return (response) => finish(response);
}

test("пока идёт POST «Да, снять», «Отмена» и «Да, снять» disabled", async () => {
	const finish = servePostDeferred(() => [OLD, NEW]);
	const box = fakeNode("div");
	await mountForms(box);
	await click(removeFor(box, "Старая"));
	const yes = button(box, "Да, снять");
	const no = button(box, "Отмена");
	const pending = yes.listeners.click[0]({ preventDefault() {} });
	await turn();
	assert.equal(yes.disabled, true);
	assert.equal(no.disabled, true);
	finish({ ok: true, status: 200, text: async () => "{}", json: async () => ({}) });
	await pending;
});

test("после отказа (не «нет такой формы») обе кнопки снова доступны", async () => {
	const finish = servePostDeferred(() => [OLD, NEW]);
	const box = fakeNode("div");
	await mountForms(box);
	await click(removeFor(box, "Старая"));
	const yes = button(box, "Да, снять");
	const no = button(box, "Отмена");
	const pending = yes.listeners.click[0]({ preventDefault() {} });
	await turn();
	finish({ ok: false, status: 500, text: async () => "сбой", json: async () => ({}) });
	await pending;
	assert.equal(yes.disabled, false);
	assert.equal(no.disabled, false);
});

test("POST снятия в полёте, блок перерисован новым списком: он не заменяется на «Форм пока нет»", async () => {
	let current = [OLD];
	const finish = servePostDeferred(() => current);
	const box = fakeNode("div");
	await mountForms(box);
	await click(removeFor(box, "Старая"));
	const pending = button(box, "Да, снять").listeners.click[0]({ preventDefault() {} });
	await turn();
	current = [NEW];
	await mountForms(box);
	finish({ ok: true, status: 200, text: async () => "{}", json: async () => ({}) });
	await pending;
	await turn();
	assert.ok(texts(box).includes("Новая"));
	assert.ok(!texts(box).includes("Форм пока нет"));
});

test("POST снятия в полёте и перерисовка новым списком: следующее «Снять» снова даёт formsBusy true", async () => {
	let current = [OLD];
	const finish = servePostDeferred(() => current);
	const box = fakeNode("div");
	await mountForms(box);
	await click(removeFor(box, "Старая"));
	const pending = button(box, "Да, снять").listeners.click[0]({ preventDefault() {} });
	await turn();
	current = [NEW];
	await mountForms(box);
	finish({ ok: true, status: 200, text: async () => "{}", json: async () => ({}) });
	await pending;
	await turn();
	await click(removeFor(box, "Новая"));
	assert.equal(formsBusy(), true);
});

test("«Снять» дважды у одной формы — одно подтверждение", async () => {
	const box = await open();
	const remove = removeFor(box, "Старая");
	await click(remove);
	await click(remove);
	assert.equal(all(box).filter((n) => n.textContent === model.CONFIRM_TEXT).length, 1);
	assert.equal(all(box).filter((n) => n.textContent === "Да, снять").length, 1);
});

test("«Такой активной формы нет»: форма уходит из списка, тост с этим текстом", async () => {
	const box = await open({ archive: GONE });
	await click(removeFor(box, "Старая"));
	await click(button(box, "Да, снять"));
	assert.equal(toastText(), "Такой активной формы нет");
	assert.ok(!texts(box).includes("Старая"));
	assert.ok(texts(box).includes("Новая"));
});

test("setFormsChanged: после успешного снятия вызов один раз", async () => {
	let n = 0;
	const box = await open();
	setFormsChanged(() => (n += 1));
	await click(removeFor(box, "Старая"));
	await click(button(box, "Да, снять"));
	setFormsChanged(() => {});
	assert.equal(n, 1);
});

test("setFormsChanged: после «Такой активной формы нет» вызов один раз", async () => {
	let n = 0;
	const box = await open({ archive: GONE });
	setFormsChanged(() => (n += 1));
	await click(removeFor(box, "Старая"));
	await click(button(box, "Да, снять"));
	setFormsChanged(() => {});
	assert.equal(n, 1);
});

test("setFormsChanged: при отмене не вызывается", async () => {
	let n = 0;
	const box = await open();
	setFormsChanged(() => (n += 1));
	await click(removeFor(box, "Старая"));
	await click(button(box, "Отмена"));
	setFormsChanged(() => {});
	assert.equal(n, 0);
});

test("setFormsChanged: при другом отказе не вызывается", async () => {
	let n = 0;
	const box = await open({ archive: { ok: false, status: 500, text: "сбой" } });
	setFormsChanged(() => (n += 1));
	await click(removeFor(box, "Старая"));
	await click(button(box, "Да, снять"));
	setFormsChanged(() => {});
	assert.equal(n, 0);
});

// GET-ы ждут своей очереди: release(i, forms) отдаёт ответ i-го GET; POST отвечает сразу.
function serveDeferred() {
	const gets = [];
	globalThis.fetch = async (_url, init) => {
		if (init?.method === "POST") return { ok: true, status: 200, text: async () => "{}", json: async () => ({}) };
		return new Promise((resolve) => gets.push(resolve));
	};
	return (i, forms) => gets[i]({ ok: true, status: 200, json: async () => ({ forms }), text: async () => "" });
}

test("устаревший GET: первый ответ позже второго — рисуется второй", async () => {
	const release = serveDeferred();
	const box = fakeNode("div");
	const first = mountForms(box);
	const second = mountForms(box);
	release(1, [NEW]);
	await second;
	release(0, [OLD]);
	await first;
	assert.ok(texts(box).includes("Новая"));
	assert.ok(!texts(box).includes("Старая"));
});

test("GET, начатый до снятия и завершившийся после, список не перерисовывает", async () => {
	const release = serveDeferred();
	const box = fakeNode("div");
	const initial = mountForms(box);
	release(0, [OLD, NEW]);
	await initial;
	const stale = mountForms(box);
	await click(removeFor(box, "Старая"));
	await click(button(box, "Да, снять"));
	release(1, [OLD, NEW]);
	await stale;
	assert.ok(!texts(box).includes("Старая"));
	assert.ok(texts(box).includes("Новая"));
});

test("sortForms: при равном created_at порядок обратный входному", () => {
	const a = { name: "my4", created_at: "2026-12-10T10:00:00" };
	const b = { name: "my5", created_at: "2026-12-10T10:00:00" };
	assert.deepEqual(model.sortForms([a, b]).map((f) => f.name), ["my5", "my4"]);
});

test("sortForms: при равном created_at больший номер my<N> выше числом, не строкой", () => {
	const a = { name: "my9", created_at: "2026-12-10T10:00:00" };
	const b = { name: "my10", created_at: "2026-12-10T10:00:00" };
	assert.deepEqual(model.sortForms([a, b]).map((f) => f.name), ["my10", "my9"]);
	assert.deepEqual(model.sortForms([b, a]).map((f) => f.name), ["my10", "my9"]);
});

test("панель: «Форм пока нет» — с классом empty", async () => {
	const box = await open({ forms: [] });
	const empty = all(box).find((n) => n.textContent === "Форм пока нет");
	assert.equal(empty.className, "empty");
});

// --- П16ж: модель конструктора (чистые функции forms-model.js). Числа выдуманные. ---

const draftField = (over = {}) => ({ ...model.newField(), label: "Вес", ...over });
const draftOf = (fields, title = "Дневник") => ({ title, fields });
const problemOf = (over, title) => model.draftProblem(draftOf([draftField(over)], title));
const rep = (n) => "я".repeat(n);

test("FORM_LIMITS: пределы конструктора", () => {
	assert.deepEqual(model.FORM_LIMITS, {
		title: 24, label: 40, pole: 24, unit: 8, option: 24, fields: 8, optionsMin: 2, optionsMax: 6, multiMax: 8,
	});
});

test("FIELD_TYPES: пять типов по порядку", () => {
	assert.deepEqual(model.FIELD_TYPES, ["number", "scale", "yesno", "choice", "multi"]);
});

test("newField: число, без обязательности, пустые строки и два пустых варианта", () => {
	assert.deepEqual(model.newField(), {
		type: "number", label: "", required: false, unit: "", min: "", max: "", low: "", high: "", options: ["", ""],
	});
});

test("newField: каждый вызов — новый объект, варианты не общие", () => {
	const a = model.newField();
	const b = model.newField();
	a.options.push("х");
	assert.notEqual(a, b);
	assert.deepEqual(b.options, ["", ""]);
});

test("draftProblem: годный черновик — null", () => {
	assert.equal(model.draftProblem(draftOf([draftField()])), null);
});

test("draftProblem: пустое название", () => {
	assert.equal(problemOf({}, ""), "Название формы — от 1 до 24 знаков.");
});

test("draftProblem: название из пробелов — пустое", () => {
	assert.equal(problemOf({}, "   "), "Название формы — от 1 до 24 знаков.");
});

test("draftProblem: название ровно 24 знака — годится", () => {
	assert.equal(problemOf({}, rep(24)), null);
});

test("draftProblem: название 25 знаков — отказ", () => {
	assert.equal(problemOf({}, rep(25)), "Название формы — от 1 до 24 знаков.");
});

test("draftProblem: название считается после trim", () => {
	assert.equal(problemOf({}, `  ${rep(24)} `), null);
});

test("draftProblem: полей нет — «В форме от 1 до 8 полей.»", () => {
	assert.equal(model.draftProblem(draftOf([])), "В форме от 1 до 8 полей.");
});

test("draftProblem: 8 полей — годится", () => {
	assert.equal(model.draftProblem(draftOf(Array.from({ length: 8 }, () => draftField()))), null);
});

test("draftProblem: 9 полей — отказ", () => {
	assert.equal(model.draftProblem(draftOf(Array.from({ length: 9 }, () => draftField()))), "В форме от 1 до 8 полей.");
});

test("draftProblem: название проверяется раньше числа полей", () => {
	assert.equal(model.draftProblem(draftOf([], "")), "Название формы — от 1 до 24 знаков.");
});

test("draftProblem: пустая подпись — «Поле 1: подпись — от 1 до 40 знаков.»", () => {
	assert.equal(problemOf({ label: "" }), "Поле 1: подпись — от 1 до 40 знаков.");
});

test("draftProblem: подпись из пробелов — пустая", () => {
	assert.equal(problemOf({ label: "   " }), "Поле 1: подпись — от 1 до 40 знаков.");
});

test("draftProblem: подпись 40 знаков годится, 41 — отказ", () => {
	assert.equal(problemOf({ label: rep(40) }), null);
	assert.equal(problemOf({ label: rep(41) }), "Поле 1: подпись — от 1 до 40 знаков.");
});

test("draftProblem: номер поля — порядковый, с единицы", () => {
	const draft = draftOf([draftField(), draftField({ label: "" })]);
	assert.equal(model.draftProblem(draft), "Поле 2: подпись — от 1 до 40 знаков.");
});

test("draftProblem: из нескольких причин — первая, по порядку полей", () => {
	const draft = draftOf([draftField({ label: "" }), draftField({ label: rep(41) })]);
	assert.equal(model.draftProblem(draft), "Поле 1: подпись — от 1 до 40 знаков.");
});

test("draftProblem: подпись проверяется раньше свойств типа", () => {
	assert.equal(problemOf({ type: "scale", label: "" }), "Поле 1: подпись — от 1 до 40 знаков.");
});

test("draftProblem: шкала — оба полюса нужны", () => {
	const text = "Поле 1: у шкалы оба полюса — от 1 до 24 знаков.";
	assert.equal(problemOf({ type: "scale", low: "", high: "много" }), text);
	assert.equal(problemOf({ type: "scale", low: "мало", high: "" }), text);
	assert.equal(problemOf({ type: "scale", low: "  ", high: "много" }), text);
});

test("draftProblem: полюс 24 знака годится, 25 — отказ у любого", () => {
	const text = "Поле 1: у шкалы оба полюса — от 1 до 24 знаков.";
	assert.equal(problemOf({ type: "scale", low: rep(24), high: rep(24) }), null);
	assert.equal(problemOf({ type: "scale", low: rep(25), high: "а" }), text);
	assert.equal(problemOf({ type: "scale", low: "а", high: rep(25) }), text);
});

test("draftProblem: да/нет — без свойств, годится", () => {
	assert.equal(problemOf({ type: "yesno" }), null);
});

test("draftProblem: выбор — вариантов от 2 до 6", () => {
	const text = "Поле 1: вариантов от 2 до 6.";
	const options = (n) => Array.from({ length: n }, (_, i) => `в${i}`);
	assert.equal(problemOf({ type: "choice", options: options(1) }), text);
	assert.equal(problemOf({ type: "choice", options: options(2) }), null);
	assert.equal(problemOf({ type: "choice", options: options(6) }), null);
	assert.equal(problemOf({ type: "choice", options: options(7) }), text);
});

test("draftProblem: список — вариантов от 2 до 8", () => {
	const text = "Поле 1: вариантов от 2 до 8.";
	const options = (n) => Array.from({ length: n }, (_, i) => `в${i}`);
	assert.equal(problemOf({ type: "multi", options: options(1) }), text);
	assert.equal(problemOf({ type: "multi", options: options(2) }), null);
	assert.equal(problemOf({ type: "multi", options: options(7) }), null);
	assert.equal(problemOf({ type: "multi", options: options(8) }), null);
	assert.equal(problemOf({ type: "multi", options: options(9) }), text);
});

test("draftProblem: число вариантов проверяется раньше их текста", () => {
	assert.equal(problemOf({ type: "choice", options: [""] }), "Поле 1: вариантов от 2 до 6.");
});

test("draftProblem: пустой вариант", () => {
	const text = "Поле 1: вариант — от 1 до 24 знаков.";
	assert.equal(problemOf({ type: "choice", options: ["а", ""] }), text);
	assert.equal(problemOf({ type: "multi", options: ["   ", "б"] }), text);
});

test("draftProblem: вариант 24 знака годится, 25 — отказ", () => {
	const text = "Поле 1: вариант — от 1 до 24 знаков.";
	assert.equal(problemOf({ type: "choice", options: [rep(24), "б"] }), null);
	assert.equal(problemOf({ type: "choice", options: ["а", rep(25)] }), text);
});

test("draftProblem: повтор вариантов — отказ", () => {
	const text = "Поле 1: варианты не должны повторяться.";
	assert.equal(problemOf({ type: "choice", options: ["а", "б", "а"] }), text);
	assert.equal(problemOf({ type: "multi", options: ["а", "б"].concat("б") }), text);
});

test("draftProblem: повтор считается после trim", () => {
	assert.equal(problemOf({ type: "choice", options: ["а", " а "] }), "Поле 1: варианты не должны повторяться.");
});

test("draftProblem: пустые единица и границы — норма", () => {
	assert.equal(problemOf({ unit: "", min: "", max: "" }), null);
	assert.equal(problemOf({ unit: "   " }), null);
});

test("draftProblem: граница не число — «границы — числа»", () => {
	const text = "Поле 1: границы — числа.";
	assert.equal(problemOf({ min: "abc" }), text);
	assert.equal(problemOf({ max: "x1" }), text);
	assert.equal(problemOf({ min: "1", max: "два" }), text);
});

test("draftProblem: числовые границы годятся, отрицательные и дробные тоже", () => {
	assert.equal(problemOf({ min: "1", max: "2" }), null);
	assert.equal(problemOf({ min: "-5", max: "-1.5" }), null);
	assert.equal(problemOf({ min: "3" }), null);
	assert.equal(problemOf({ max: "3" }), null);
});

test("draftProblem: границы равны — годится", () => {
	assert.equal(problemOf({ min: "4", max: "4" }), null);
});

test("draftProblem: нижняя больше верхней — отказ", () => {
	assert.equal(problemOf({ min: "5", max: "3" }), "Поле 1: нижняя граница больше верхней.");
});

test("draftProblem: границы сравниваются числами, не строками", () => {
	assert.equal(problemOf({ min: "9", max: "10" }), null);
	assert.equal(problemOf({ min: "10", max: "9" }), "Поле 1: нижняя граница больше верхней.");
});

test("draftProblem: единица 8 знаков годится, 9 — отказ", () => {
	assert.equal(problemOf({ unit: rep(8) }), null);
	assert.equal(problemOf({ unit: rep(9) }), "Поле 1: единица — от 1 до 8 знаков.");
});

test("draftProblem: у числа сначала границы, потом их порядок, потом единица", () => {
	assert.equal(problemOf({ min: "abc", max: "1", unit: rep(9) }), "Поле 1: границы — числа.");
	assert.equal(problemOf({ min: "5", max: "3", unit: rep(9) }), "Поле 1: нижняя граница больше верхней.");
});

test("draftProblem: свойства чужого типа после смены типа не мешают", () => {
	const junk = { unit: rep(9), min: "abc", max: "5", low: "", high: "", options: [""] };
	assert.equal(problemOf({ ...junk, type: "yesno" }), null);
	assert.equal(problemOf({ ...junk, type: "scale", low: "а", high: "б" }), null);
	assert.equal(problemOf({ ...junk, type: "choice", options: ["а", "б"] }), null);
	assert.equal(problemOf({ ...junk, type: "multi", options: ["а", "б"] }), null);
});

test("draftProblem: число с мусорными вариантами и полюсами после смены типа годится", () => {
	assert.equal(problemOf({ type: "number", low: "", high: "", options: [""] }), null);
});

test("createPayload: число — тип, подпись, обязательность, без пустых свойств, без key", () => {
	assert.deepEqual(model.createPayload(draftOf([draftField()])), {
		action: "create",
		title: "Дневник",
		fields: [{ type: "number", label: "Вес", required: false }],
	});
});

test("createPayload: название обрезается trim", () => {
	assert.equal(model.createPayload(draftOf([draftField()], "  Дневник  ")).title, "Дневник");
});

test("createPayload: число с единицей и границами — границы числами", () => {
	const payload = model.createPayload(draftOf([draftField({ unit: "кг", min: "40", max: "120.5", required: true })]));
	assert.deepEqual(payload.fields, [{ type: "number", label: "Вес", required: true, unit: "кг", min: 40, max: 120.5 }]);
});

test("createPayload: граница «0» — число 0, не пропуск", () => {
	const [field] = model.createPayload(draftOf([draftField({ min: "0" })])).fields;
	assert.equal(field.min, 0);
	assert.equal("max" in field, false);
});

test("createPayload: шкала — только полюса", () => {
	const field = draftField({ type: "scale", low: "плохо", high: "хорошо", unit: "кг", min: "1", options: ["а", "б"] });
	assert.deepEqual(model.createPayload(draftOf([field])).fields, [
		{ type: "scale", label: "Вес", required: false, low: "плохо", high: "хорошо" },
	]);
});

test("createPayload: да/нет — без свойств типа", () => {
	const field = draftField({ type: "yesno", unit: "кг", low: "а", options: ["а", "б"] });
	assert.deepEqual(model.createPayload(draftOf([field])).fields, [{ type: "yesno", label: "Вес", required: false }]);
});

test("createPayload: выбор и список — варианты, без чужих свойств", () => {
	const extra = { unit: "кг", min: "1", low: "а", high: "б", options: ["а", "б", "в"] };
	assert.deepEqual(model.createPayload(draftOf([draftField({ ...extra, type: "choice" })])).fields, [
		{ type: "choice", label: "Вес", required: false, options: ["а", "б", "в"] },
	]);
	assert.deepEqual(model.createPayload(draftOf([draftField({ ...extra, type: "multi" })])).fields, [
		{ type: "multi", label: "Вес", required: false, options: ["а", "б", "в"] },
	]);
});

test("createPayload: поля идут в порядке добавления", () => {
	const fields = [draftField({ label: "Первое" }), draftField({ label: "Второе", type: "yesno" })];
	assert.deepEqual(model.createPayload(draftOf(fields)).fields.map((f) => f.label), ["Первое", "Второе"]);
});

test("createPayload: ключа key у полей нет", () => {
	const fields = model.createPayload(draftOf([draftField(), draftField({ type: "yesno" })])).fields;
	assert.ok(fields.every((f) => !("key" in f)));
});

// --- П16ж: блок «Формы» — «Новая форма» и конструктор. Контракт для кода (в дополнение к form-builder.js):
//   «Новая форма» — button над списком (и при пустом списке); нажатие открывает конструктор в box;
//   onCancel конструктора закрывает его и возвращает список; onCreated перезагружает список и зовёт changed().

const builderBusy = async () => (await import("../../src/ai_coach/web/static/form-builder.js")).builderBusy();

const inputs = (box) => all(box).filter((n) => n.tag === "input");
const textInputs = (box) => inputs(box).filter((n) => n.type !== "checkbox" && n.type !== "number");
const typeIn = async (node, value) => {
	node.value = value;
	for (const name of ["input", "change"]) for (const handler of node.listeners[name] ?? []) await handler({ target: node });
	await turn();
};
const hasBuilder = (box) => button(box, "Создать") !== undefined;

// fetch: GET отдаёт текущий список, POST create добавляет форму; ответ POST задаёт post.
function serveCreate(post = { ok: true, status: 200, text: "{}" }) {
	const state = { forms: [OLD], gets: 0, posts: [] };
	globalThis.fetch = async (url, init) => {
		if (init?.method === "POST") {
			state.posts.push(JSON.parse(init.body));
			if (post.ok) state.forms = [NEW, ...state.forms];
			return { ok: post.ok, status: post.status, text: async () => post.text, json: async () => ({}) };
		}
		state.gets += 1;
		return { ok: true, status: 200, json: async () => ({ forms: state.forms }), text: async () => "" };
	};
	return state;
}

async function fillAndCreate(box) {
	const [title, label] = textInputs(box);
	await typeIn(title, "Новый опрос");
	await typeIn(label, "Усталость");
	await click(button(box, "Создать"));
}

test("«Новая форма»: кнопка есть над списком", async () => {
	const box = await open();
	const all_ = all(box);
	const list = all_.find((n) => n.className === "form-list");
	assert.ok(button(box, "Новая форма"));
	assert.ok(box.children.indexOf(button(box, "Новая форма")) < box.children.indexOf(list));
});

test("«Новая форма»: есть и при пустом списке", async () => {
	const box = await open({ forms: [] });
	assert.ok(button(box, "Новая форма"));
});

test("«Новая форма»: конструктор не открыт до нажатия", async () => {
	const box = await open();
	assert.equal(hasBuilder(box), false);
	assert.equal(await builderBusy(), false);
});

test("«Новая форма»: открывает конструктор — «Создать» и «Отмена», formsBusy true", async () => {
	const box = await open();
	await click(button(box, "Новая форма"));
	assert.equal(hasBuilder(box), true);
	assert.ok(button(box, "Отмена"));
	assert.equal(formsBusy(), true);
	await click(button(box, "Отмена"));
});

test("конструктор: «Отмена» закрывает его, список на месте, formsBusy false", async () => {
	const box = await open();
	await click(button(box, "Новая форма"));
	await click(button(box, "Отмена"));
	assert.equal(hasBuilder(box), false);
	assert.ok(texts(box).includes("Старая"));
	assert.equal(formsBusy(), false);
});

test("конструктор: успех — закрыт, список перезагружен с новой формой, changed() один раз", async () => {
	const state = serveCreate();
	const box = fakeNode("div");
	await mountForms(box);
	let n = 0;
	setFormsChanged(() => (n += 1));
	await click(button(box, "Новая форма"));
	const before = state.gets;
	await fillAndCreate(box);
	setFormsChanged(() => {});
	assert.equal(state.posts.length, 1);
	assert.equal(state.gets, before + 1);
	assert.equal(hasBuilder(box), false);
	assert.ok(texts(box).includes("Новая"));
	assert.equal(n, 1);
	assert.equal(formsBusy(), false);
});

test("конструктор: отказ сервера — открыт, список не перезагружен, changed() не зовётся", async () => {
	const state = serveCreate({ ok: false, status: 409, text: "Такое название уже занято" });
	const box = fakeNode("div");
	await mountForms(box);
	let n = 0;
	setFormsChanged(() => (n += 1));
	await click(button(box, "Новая форма"));
	const before = state.gets;
	await fillAndCreate(box);
	setFormsChanged(() => {});
	assert.equal(hasBuilder(box), true);
	assert.equal(state.gets, before);
	assert.equal(n, 0);
	assert.equal(formsBusy(), true);
	await click(button(box, "Отмена"));
});

const builderRoot = (box) => all(box).find((n) => n.className === "form-builder");

// Конструктор открыт и в нём введено название; возвращает узел корня и input названия.
async function openDraft(box) {
	await click(button(box, "Новая форма"));
	const root = builderRoot(box);
	await typeIn(textInputs(box)[0], "Черновик");
	return root;
}

function assertDraftAlive(box, root) {
	assert.equal(builderRoot(box), root);
	assert.equal(textInputs(box)[0].value, "Черновик");
	assert.equal(hasBuilder(box), true);
}

test("блок перерисован другим списком: открытый конструктор с черновиком на месте", async () => {
	const box = await open();
	const root = await openDraft(box);
	serve({ forms: [NEW] });
	await mountForms(box);
	assertDraftAlive(box, root);
	assert.equal(await builderBusy(), true);
	assert.equal(formsBusy(), true);
	assert.ok(texts(box).includes("Новая"));
	assert.ok(!texts(box).includes("Старая"));
	await click(button(box, "Отмена"));
});

test("снятие другой формы при открытом конструкторе: черновик на месте, список обновлён", async () => {
	const box = await open();
	const root = await openDraft(box);
	await click(removeFor(box, "Старая"));
	serve({ forms: [NEW] });
	setFormsChanged(() => mountForms(box));
	await click(button(box, "Да, снять"));
	setFormsChanged(() => {});
	assertDraftAlive(box, root);
	assert.equal(await builderBusy(), true);
	assert.equal(formsBusy(), true);
	assert.ok(!texts(box).includes("Старая"));
	await click(button(box, "Отмена"));
});

test("ошибка GET при открытом конструкторе: кнопка, слот с черновиком и строка ошибки", async () => {
	const box = await open();
	const root = await openDraft(box);
	serve({ list: false });
	await mountForms(box);
	assertDraftAlive(box, root);
	assert.equal(await builderBusy(), true);
	assert.equal(formsBusy(), true);
	assert.equal(box.children.length, 3);
	assert.equal(box.children[2].className, "error");
	assert.equal(box.children[2].textContent, "Не удалось загрузить: сбой сервера");
	assert.equal(box.children[0].textContent, "Новая форма");
	await click(button(box, "Отмена"));
});

test("ошибка GET без открытого конструктора: одна строка ошибки, как раньше", async () => {
	const box = await open();
	serve({ list: false });
	await mountForms(box);
	assert.equal(box.children.length, 1);
	assert.equal(box.children[0].className, "error");
});

test("после «Отмена» и новой перерисовки «Новая форма» снова открывает пустой конструктор", async () => {
	const box = await open();
	await openDraft(box);
	await click(button(box, "Отмена"));
	serve({ forms: [NEW] });
	await mountForms(box);
	await click(button(box, "Новая форма"));
	assert.equal(hasBuilder(box), true);
	assert.equal(textInputs(box)[0].value, "");
	await click(button(box, "Отмена"));
});

test("другой box получает свою кнопку «Новая форма»", async () => {
	const first = await open();
	const second = await open();
	assert.notEqual(button(second, "Новая форма"), button(first, "Новая форма"));
	await click(button(second, "Новая форма"));
	assert.equal(hasBuilder(second), true);
	await click(button(second, "Отмена"));
});

test("конструктор отсоединён от страницы: builderBusy false", async () => {
	const box = await open();
	await click(button(box, "Новая форма"));
	all(box).find((n) => n.className === "form-builder").remove();
	assert.equal(await builderBusy(), false);
});

// --- П16ж, правки по ревью: длина в знаках (code points), эмодзи ---

const emoji = (n) => "😀".repeat(n);

test("draftProblem: название из 24 эмодзи годится, из 25 — отказ", () => {
	assert.equal(problemOf({}, emoji(24)), null);
	assert.equal(problemOf({}, emoji(25)), "Название формы — от 1 до 24 знаков.");
});

test("draftProblem: подпись из 40 эмодзи годится, из 41 — отказ", () => {
	assert.equal(problemOf({ label: emoji(40) }), null);
	assert.equal(problemOf({ label: emoji(41) }), "Поле 1: подпись — от 1 до 40 знаков.");
});

test("draftProblem: полюс, вариант и единица считаются в знаках, не в кодовых единицах", () => {
	assert.equal(problemOf({ type: "scale", low: emoji(24), high: emoji(24) }), null);
	assert.equal(problemOf({ type: "choice", options: [emoji(24), "б"] }), null);
	assert.equal(problemOf({ unit: emoji(8) }), null);
});

test("createPayload: названия и подписи из эмодзи не режутся", () => {
	const payload = model.createPayload(draftOf([draftField({ label: emoji(40) })], emoji(24)));
	assert.equal(payload.title, emoji(24));
	assert.equal(payload.fields[0].label, emoji(40));
});

// --- П16ж, правки по аудиту: края режутся как str.strip() Python ---

test("draftProblem: название из одних \\x1c — пустое (у strip() Python это пробел)", () => {
	assert.equal(problemOf({}, "\x1c\x1c"), "Название формы — от 1 до 24 знаков.");
});

test("draftProblem: \\x1f и \\x85 по краям названия — пробелы", () => {
	assert.equal(problemOf({}, "\x1f\x85"), "Название формы — от 1 до 24 знаков.");
	assert.equal(problemOf({}, `\x1c${rep(24)}\x85`), null);
});

test("draftProblem: подпись из одних \\x1d — пустая", () => {
	assert.equal(problemOf({ label: "\x1d" }), "Поле 1: подпись — от 1 до 40 знаков.");
});

test("draftProblem: варианты «а» и «а\\x1c» — повтор", () => {
	assert.equal(problemOf({ type: "choice", options: ["а", "а\x1c"] }), "Поле 1: варианты не должны повторяться.");
});

test("draftProblem: \\ufeff — не пробел: название из него годится", () => {
	assert.equal(problemOf({}, "﻿"), null);
});

test("createPayload: название режется как strip() Python, \\ufeff остаётся", () => {
	assert.equal(model.createPayload(draftOf([draftField()], "\x1c Дневник\x85")).title, "Дневник");
	assert.equal(model.createPayload(draftOf([draftField()], "﻿")).title, "﻿");
});
