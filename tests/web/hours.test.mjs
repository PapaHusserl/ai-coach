// Строка «записано: …» окна вечернего чек-ина (П10, BACKLOG 95). Данные вымышленные.
import test from "node:test";
import assert from "node:assert/strict";

const { hoursLine, hoursPayload } = await import("../../src/ai_coach/web/static/hours-model.js");

test("hoursLine: три вида часов — работа, хобби, отдых", () => {
	assert.equal(hoursLine({ work: 6, hobby: 1.5, rest: 2 }), "записано: работа 6 ч · хобби 1.5 ч · отдых 2 ч");
});

test("hoursLine: один вид — только он", () => {
	assert.equal(hoursLine({ rest: 2 }), "записано: отдых 2 ч");
});

test("hoursLine: порядок — работа, хобби, отдых, как бы ни лежали ключи", () => {
	assert.equal(hoursLine({ hobby: 1, work: 6 }), "записано: работа 6 ч · хобби 1 ч");
});

test("hoursLine: ноль часов — записанное значение, строка есть", () => {
	assert.equal(hoursLine({ work: 0 }), "записано: работа 0 ч");
});

test("hoursLine: пусто, null и undefined — пустая строка", () => {
	assert.equal(hoursLine({}), "");
	assert.equal(hoursLine(null), "");
	assert.equal(hoursLine(undefined), "");
});

// hoursPayload(day, form): тело POST /api/hours из черновика анкеты; пусто — null. Числа вымышленные.
const DAY = "2026-11-08";

test("hoursPayload: все поля пусты — null", () => {
	assert.equal(hoursPayload(DAY, {}), null);
	assert.equal(hoursPayload(DAY, { work: "", hobby: "  ", rest: null }), null);
	assert.equal(hoursPayload(DAY, { work: "abc" }), null);
});

test("hoursPayload: запятая и точка дают одно число", () => {
	assert.deepEqual(hoursPayload(DAY, { work: "6,5" }), { date: DAY, work: 6.5 });
	assert.deepEqual(hoursPayload(DAY, { work: "6.5" }), { date: DAY, work: 6.5 });
});

test("hoursPayload: заполнено одно поле — в теле только оно и дата", () => {
	assert.deepEqual(hoursPayload(DAY, { work: "", hobby: "1.5", rest: "" }), { date: DAY, hobby: 1.5 });
});

test("hoursPayload: ноль — записанное значение, а не пусто", () => {
	assert.deepEqual(hoursPayload(DAY, { rest: "0" }), { date: DAY, rest: 0 });
	assert.deepEqual(hoursPayload(DAY, { rest: 0 }), { date: DAY, rest: 0 });
});

test("hoursPayload: три поля — три числа", () => {
	const form = { work: "6", hobby: "1,5", rest: "2" };
	assert.deepEqual(hoursPayload(DAY, form), { date: DAY, work: 6, hobby: 1.5, rest: 2 });
});

test("hoursPayload: чужие поля формы (шкалы, текст) в тело не попадают", () => {
	const body = hoursPayload(DAY, { work: "6", mood: 3, text: "устал", flow: 1 });
	assert.deepEqual(body, { date: DAY, work: 6 });
});
