// Строка «вечер не закрыт» в шапке пульта (П17, Д.5). Отдельный файл: нужен document до загрузки
// header-pane.js. Данные вымышленные.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const nodes = {};

function fakeNode(id) {
	return {
		id,
		textContent: "",
		hidden: false,
		disabled: false,
		value: "",
		listeners: {},
		classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
		addEventListener(name, handler) {
			(this.listeners[name] ??= []).push(handler);
		},
		contains: () => false,
		focus() {},
	};
}

globalThis.document = {
	getElementById: (id) => (nodes[id] ??= fakeNode(id)),
	activeElement: null,
	body: fakeNode("body"),
	createElement: () => fakeNode("created"),
};

const { renderHeader } = await import("../../src/ai_coach/web/static/header-pane.js");

const SYNC = { finished_at: "2026-11-10T17:13:45", status: "ok", running: false, error: null };
const header = (extra) => ({
	weight: null,
	sync: SYNC,
	metrics: { readiness: 72, sleep_h: 7, hrv: 48, rhr: 52 },
	...extra,
});
const line = () => document.getElementById("evening-line");

test("renderHeader: вечер не закрыт — строка с текстом и видна", () => {
	renderHeader(header({ evening_open: true }), () => {});
	assert.equal(line().textContent, "вечер не закрыт");
	assert.equal(line().hidden, false);
});

test("renderHeader: вечер закрыт — строка пустая и скрыта", () => {
	renderHeader(header({ evening_open: false }), () => {});
	assert.equal(line().textContent, "");
	assert.equal(line().hidden, true);
});

test("renderHeader: после открытого вечера закрытый прячет строку снова", () => {
	renderHeader(header({ evening_open: true }), () => {});
	renderHeader(header({ evening_open: false }), () => {});
	assert.equal(line().hidden, true);
});

test("renderHeader: ключа нет — строка скрыта, пустой полосы нет", () => {
	renderHeader(header({}), () => {});
	assert.equal(line().textContent, "");
	assert.equal(line().hidden, true);
});

test("index.html: evening-line — красная строка шапки, скрытая по умолчанию", () => {
	const html = readFileSync(new URL("../../src/ai_coach/web/static/index.html", import.meta.url), "utf8");
	const tag = html.match(/<div[^>]*id="evening-line"[^>]*>/)?.[0] ?? "";
	assert.match(tag, /class="[^"]*\bsub\b[^"]*\bbad\b[^"]*"/);
	assert.match(tag, /\bhidden\b/);
});
