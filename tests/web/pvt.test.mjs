import test from "node:test";
import assert from "node:assert/strict";

const MODEL = "../../src/ai_coach/web/static/pvt-model.js";

// Числа выдуманные.
const S = {
	duration_s: 60,
	isi_min_ms: 2000,
	isi_max_ms: 10000,
	false_start_ms: 100,
	lapse_ms: 500,
	no_response_ms: 3000,
	feedback_ms: 400,
};

test("pauseMs: r=0 — нижняя граница", async () => {
	const { pauseMs } = await import(MODEL);
	assert.equal(pauseMs(S, 0), S.isi_min_ms);
});

test("pauseMs: r почти 1 — верхняя граница включительно", async () => {
	const { pauseMs } = await import(MODEL);
	assert.equal(pauseMs(S, 0.9999999), S.isi_max_ms);
});

test("pauseMs: любое r — целое внутри диапазона", async () => {
	const { pauseMs } = await import(MODEL);
	for (const r of [0.001, 0.123, 0.5, 0.777, 0.999]) {
		const p = pauseMs(S, r);
		assert.ok(Number.isInteger(p), `r=${r}: ${p}`);
		assert.ok(p >= S.isi_min_ms && p <= S.isi_max_ms, `r=${r}: ${p}`);
	}
});

test("pauseMs: r растёт — пауза не убывает", async () => {
	const { pauseMs } = await import(MODEL);
	assert.ok(pauseMs(S, 0.25) < pauseMs(S, 0.75));
});

test("trialValue: нажатие раньше стимула — фальстарт", async () => {
	const { trialValue } = await import(MODEL);
	assert.equal(trialValue(S, 5000, 4900), null);
});

test("trialValue: нажатие в тот же миг, что стимул — фальстарт", async () => {
	const { trialValue } = await import(MODEL);
	assert.equal(trialValue(S, 5000, 5000), null);
});

test("trialValue: быстрее порога на 1 мс — фальстарт", async () => {
	const { trialValue } = await import(MODEL);
	assert.equal(trialValue(S, 5000, 5000 + S.false_start_ms - 1), null);
});

test("trialValue: ровно false_start_ms — не фальстарт, время равно порогу", async () => {
	const { trialValue } = await import(MODEL);
	assert.equal(trialValue(S, 5000, 5000 + S.false_start_ms), S.false_start_ms);
});

test("trialValue: обычное время реакции", async () => {
	const { trialValue } = await import(MODEL);
	assert.equal(trialValue(S, 5000, 5250), 250);
});

test("trialValue: дробное время округляется вниз от .4", async () => {
	const { trialValue } = await import(MODEL);
	assert.equal(trialValue(S, 5000, 5250.4), 250);
});

test("trialValue: дробное время округляется вверх от .6", async () => {
	const { trialValue } = await import(MODEL);
	assert.equal(trialValue(S, 5000, 5250.6), 251);
});

test("trialValue: опоздавший таймер — не больше no_response_ms", async () => {
	const { trialValue } = await import(MODEL);
	assert.equal(trialValue(S, 5000, 5000 + S.no_response_ms + 3), S.no_response_ms);
	assert.equal(trialValue(S, 5000, 5000 + S.no_response_ms - 1), S.no_response_ms - 1);
});

test("trialValue: нет нажатия — no_response_ms", async () => {
	const { trialValue } = await import(MODEL);
	assert.equal(trialValue(S, 5000, null), S.no_response_ms);
});

test("trialText: null — «Рано»", async () => {
	const { trialText } = await import(MODEL);
	assert.equal(trialText(null), "Рано");
});

test("trialText: число — «N мс»", async () => {
	const { trialText } = await import(MODEL);
	assert.equal(trialText(250), "250 мс");
});

test("isOver: сразу после старта — нет", async () => {
	const { isOver } = await import(MODEL);
	assert.equal(isOver(S, 10000, 10000), false);
});

test("isOver: за 1 мс до duration_s — нет", async () => {
	const { isOver } = await import(MODEL);
	assert.equal(isOver(S, 10000, 10000 + S.duration_s * 1000 - 1), false);
});

test("isOver: ровно duration_s — да", async () => {
	const { isOver } = await import(MODEL);
	assert.equal(isOver(S, 10000, 10000 + S.duration_s * 1000), true);
});

test("isOver: позже duration_s — да", async () => {
	const { isOver } = await import(MODEL);
	assert.equal(isOver(S, 10000, 10000 + S.duration_s * 1000 + 5000), true);
});

test("deviceOf: pointerType touch — phone", async () => {
	const { deviceOf } = await import(MODEL);
	assert.equal(deviceOf({ type: "pointerdown", pointerType: "touch" }), "phone");
});

test("deviceOf: событие touchstart — phone", async () => {
	const { deviceOf } = await import(MODEL);
	assert.equal(deviceOf({ type: "touchstart" }), "phone");
});

test("deviceOf: pointerType mouse — browser", async () => {
	const { deviceOf } = await import(MODEL);
	assert.equal(deviceOf({ type: "pointerdown", pointerType: "mouse" }), "browser");
});

test("deviceOf: pointerType pen — browser", async () => {
	const { deviceOf } = await import(MODEL);
	assert.equal(deviceOf({ type: "pointerdown", pointerType: "pen" }), "browser");
});

test("deviceOf: keydown — browser", async () => {
	const { deviceOf } = await import(MODEL);
	assert.equal(deviceOf({ type: "keydown", key: " " }), "browser");
});

test("localStamp: ведущие нули во всех полях", async () => {
	const { localStamp } = await import(MODEL);
	assert.equal(localStamp(new Date(2026, 0, 5, 3, 4, 9)), "2026-01-05T03:04:09");
});

test("localStamp: двузначные поля без искажений", async () => {
	const { localStamp } = await import(MODEL);
	assert.equal(localStamp(new Date(2026, 11, 31, 23, 59, 58)), "2026-12-31T23:59:58");
});

test("wellbeingDay: полночь — вчера", async () => {
	const { wellbeingDay } = await import(MODEL);
	assert.equal(wellbeingDay(new Date(2026, 10, 9, 0, 0, 0)), "2026-11-08");
});

test("wellbeingDay: 03:59 — вчера", async () => {
	const { wellbeingDay } = await import(MODEL);
	assert.equal(wellbeingDay(new Date(2026, 10, 9, 3, 59, 59)), "2026-11-08");
});

test("wellbeingDay: ровно 04:00 — сегодня", async () => {
	const { wellbeingDay } = await import(MODEL);
	assert.equal(wellbeingDay(new Date(2026, 10, 9, 4, 0, 0)), "2026-11-09");
});

test("wellbeingDay: днём — сегодня", async () => {
	const { wellbeingDay } = await import(MODEL);
	assert.equal(wellbeingDay(new Date(2026, 10, 9, 15, 30, 0)), "2026-11-09");
});

test("wellbeingDay: ночью первого числа — последний день прошлого месяца", async () => {
	const { wellbeingDay } = await import(MODEL);
	assert.equal(wellbeingDay(new Date(2026, 11, 1, 0, 30, 0)), "2026-11-30");
});

test("opensTest: ?pvt=1 — да", async () => {
	const { opensTest } = await import(MODEL);
	assert.equal(opensTest("?pvt=1"), true);
});

test("opensTest: ?pvt=0 — нет", async () => {
	const { opensTest } = await import(MODEL);
	assert.equal(opensTest("?pvt=0"), false);
});

test("opensTest: пустой адрес — нет", async () => {
	const { opensTest } = await import(MODEL);
	assert.equal(opensTest(""), false);
});

test("opensTest: другой параметр — нет", async () => {
	const { opensTest } = await import(MODEL);
	assert.equal(opensTest("?tab=plan"), false);
});

test("opensTest: pvt=1 среди других параметров — да", async () => {
	const { opensTest } = await import(MODEL);
	assert.equal(opensTest("?tab=plan&pvt=1"), true);
});

test("opensTest: pvt=10 — нет", async () => {
	const { opensTest } = await import(MODEL);
	assert.equal(opensTest("?pvt=10"), false);
});
