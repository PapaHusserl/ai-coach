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
			return true;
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
			this.children = [];
			this.append(...items);
		},
		remove() {
			if (this.parent) this.parent.children = this.parent.children.filter((node) => node !== this);
		},
		focus() {},
	};
}

globalThis.document = {
	getElementById: () => fakeNode("div"),
	activeElement: null,
	body: fakeNode("body"),
	createElement: (tag) => fakeNode(tag),
	createElementNS: (_ns, tag) => fakeNode(tag),
};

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
