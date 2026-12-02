// Окно встречи (П22, А): кнопки, причина запертой встречи и узел ошибки. Отдельный файл: нужен document до
// загрузки meeting-pane.js; глобального `error` в node нет — как на странице без элемента. Данные вымышленные.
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
		rows: 0,
		type: "",
		children: [],
		parent: null,
		listeners: {},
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

const { mountMeeting } = await import("../../src/ai_coach/web/static/meeting-pane.js");

const ROW = { id: 7 };
const VIEW = {
	title: "Планёрка",
	note: "",
	start_at: "2026-11-10T10:00:00",
	end_at: "2026-11-10T11:00:00",
	calendar: "Рабочий",
	recurring: false,
	all_day: false,
	editable: true,
	reason: null,
};

const all = (node) => node.children.flatMap((child) => [child, ...all(child)]);
const turn = () => new Promise((resolve) => setTimeout(resolve, 0));
const answer = (body, ok = true, text = "") => {
	globalThis.fetch = async (url, init) => {
		globalThis.calls.push({ url, init });
		return { ok, status: ok ? 200 : 500, json: async () => body, text: async () => text };
	};
};

async function open(view) {
	globalThis.calls = [];
	answer(view);
	const rejections = [];
	const onReject = (reason) => rejections.push(reason);
	process.on("unhandledRejection", onReject);
	const item = fakeNode("li");
	mountMeeting(item, ROW, { reload() {}, close() {} });
	await turn();
	await turn();
	process.off("unhandledRejection", onReject);
	return { box: item.children[0], rejections };
}

const buttons = (box) => all(box).filter((node) => node.tag === "button");
const button = (box, text) => buttons(box).find((node) => node.textContent === text);
const errorNode = (box) => all(box).find((node) => node.className === "error");

test("открытая встреча: в окне четыре кнопки, две скрыты, отказов нет", async () => {
	const { box, rejections } = await open(VIEW);
	assert.deepEqual(
		buttons(box).map((node) => [node.textContent, node.hidden]),
		[
			["Сохранить", false],
			["Удалить", false],
			["точно удалить", true],
			["отмена", true],
		],
	);
	assert.deepEqual(rejections, []);
});

test("запертая встреча: строка причины есть, кнопок нет", async () => {
	const { box } = await open({ ...VIEW, editable: false, reason: "встреча с участниками" });
	assert.ok(all(box).some((node) => node.textContent === "встреча с участниками"));
	assert.equal(buttons(box).length, 0);
});

test("узел ошибки в окне — созданный mountMeeting, не глобальный error", async () => {
	globalThis.error = fakeNode("p");
	try {
		const { box } = await open(VIEW);
		assert.notEqual(box.children.at(-1), globalThis.error);
		assert.equal(box.children.at(-1).className, "error");
	} finally {
		delete globalThis.error;
	}
});

test("«Сохранить» при пустой дате: «Укажи дату и время.», узел виден, POST не ушёл", async () => {
	const { box } = await open(VIEW);
	const date = all(box).find((node) => node.type === "date");
	date.value = "";
	button(box, "Сохранить").listeners.click[0]();
	assert.equal(errorNode(box).textContent, "Укажи дату и время.");
	assert.equal(errorNode(box).hidden, false);
	assert.equal(globalThis.calls.filter((call) => call.init?.method === "POST").length, 0);
});

test("/api/meeting отвечает ошибкой: «Загружаю…» убрано, в узле «Не удалось загрузить»", async () => {
	globalThis.calls = [];
	answer(null, false, "сбой сервера");
	const item = fakeNode("li");
	mountMeeting(item, ROW, { reload() {}, close() {} });
	await turn();
	await turn();
	const box = item.children[0];
	assert.ok(!all(box).some((node) => node.textContent === "Загружаю…"));
	assert.equal(errorNode(box).textContent, "Не удалось загрузить: сбой сервера");
	assert.equal(errorNode(box).hidden, false);
});

test("событие на весь день: полей времени нет, кнопки есть", async () => {
	const { box } = await open({ ...VIEW, all_day: true });
	assert.equal(all(box).filter((node) => node.type === "time").length, 0);
	assert.equal(buttons(box).length, 4);
});
