// Правка заметки под пунктом (П14 Р2): на подмене DOM. Данные вымышленные.
import test from "node:test";
import assert from "node:assert/strict";

function fakeNode(tag) {
	return {
		tag,
		className: "",
		textContent: "",
		value: "",
		hidden: false,
		disabled: false,
		children: [],
		parent: null,
		listeners: {},
		setAttribute() {},
		addEventListener(name, handler) {
			(this.listeners[name] ??= []).push(handler);
		},
		fire(name, event = {}) {
			return Promise.all((this.listeners[name] ?? []).map((handler) => handler(event)));
		},
		append(...nodes) {
			for (const node of nodes) {
				node.parent = this;
				this.children.push(node);
			}
		},
		replaceWith(node) {
			const at = this.parent.children.indexOf(this);
			this.parent.children[at] = node;
			node.parent = this.parent;
			this.parent = null;
		},
		focus() {},
	};
}

globalThis.document = { createElement: fakeNode, querySelector: () => null };
const calls = [];
globalThis.fetch = async (url, init) => {
	calls.push({ url, body: JSON.parse(init.body) });
	return { ok: true, json: async () => ({}) };
};

const { mountNote } = await import("../../src/ai_coach/web/static/note-edit.js");

const row = (id) => ({ id, source: "item", repeat: null, note: "старая" });

test("mountNote: «Сохранить» без изменений запроса не шлёт", async () => {
	calls.length = 0;
	const item = fakeNode("li");
	mountNote(item, row(101), () => {});
	await item.children[0].fire("click");
	const [field, save] = item.children[0].children;
	field.value = "  старая ";
	await save.fire("click");
	assert.deepEqual(calls, []);
});

test("mountNote: «Сохранить» с новым текстом шлёт note", async () => {
	calls.length = 0;
	const item = fakeNode("li");
	mountNote(item, row(102), () => {});
	await item.children[0].fire("click");
	const [field, save] = item.children[0].children;
	field.value = "новая";
	await save.fire("click");
	assert.deepEqual(calls.map((call) => call.body), [{ action: "note", id: 102, note: "новая" }]);
});

test("mountNote: набранный текст переживает повторный mountNote того же id", async () => {
	const first = fakeNode("li");
	mountNote(first, row(103), () => {});
	await first.children[0].fire("click");
	const [field] = first.children[0].children;
	field.value = "недописанная";
	await field.fire("input");
	const second = fakeNode("li");
	mountNote(second, row(103), () => {});
	assert.equal(second.children[0].children[0].value, "недописанная");
});

test("mountNote: «Отмена» забывает набранный текст", async () => {
	const first = fakeNode("li");
	mountNote(first, row(104), () => {});
	await first.children[0].fire("click");
	const [field, , cancel] = first.children[0].children;
	field.value = "лишнее";
	await field.fire("input");
	await cancel.fire("click");
	const second = fakeNode("li");
	mountNote(second, row(104), () => {});
	assert.equal(second.children[0].textContent, "старая");
});
