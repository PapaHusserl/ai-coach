import test from "node:test";
import assert from "node:assert/strict";

const MODEL = "../../src/ai_coach/web/static/scale-model.js";
const DAY = "2026-11-09";

const at = (hhmm) => `${DAY}T${hhmm}:00`;
const row = (start, end, extra) => ({ id: 1, start_at: at(start), end_at: at(end), all_day: false, repeat: null, ...extra });
const view = (items, meetings = []) => ({ date: DAY, items, meetings });

test("frameOf: рамка бара ± 1 ч", async () => {
	const { frameOf } = await import(MODEL);
	const frame = frameOf(view([row("09:00", "10:00"), row("12:00", "13:00")]));
	assert.deepEqual([frame.start, frame.end], [8 * 60, 14 * 60]);
});

test("frameOf: встреча раньше и позже пунктов растягивает рамку", async () => {
	const { frameOf } = await import(MODEL);
	const frame = frameOf(view([row("09:00", "10:00")], [row("08:00", "08:30"), row("15:00", "16:00")]));
	assert.deepEqual([frame.start, frame.end], [7 * 60, 17 * 60]);
});

test("frameOf: пункт на весь день рамку не двигает", async () => {
	const { frameOf } = await import(MODEL);
	const allDay = row("00:00", "23:59", { all_day: true });
	const frame = frameOf(view([row("09:00", "10:00"), allDay]));
	assert.deepEqual([frame.start, frame.end], [8 * 60, 11 * 60]);
});

test("frameOf: рамка не выходит за сутки", async () => {
	const { frameOf } = await import(MODEL);
	const frame = frameOf(view([row("00:30", "23:30")]));
	assert.deepEqual([frame.start, frame.end], [0, 24 * 60]);
});

test("minuteAt: начало, середина и конец полосы", async () => {
	const { minuteAt } = await import(MODEL);
	const frame = { start: 480, end: 840 };
	assert.equal(minuteAt(0, 360, frame), 480);
	assert.equal(minuteAt(180, 360, frame), 660);
	assert.equal(minuteAt(360, 360, frame), 840);
});

test("minuteAt: за краем полосы — край рамки", async () => {
	const { minuteAt } = await import(MODEL);
	const frame = { start: 480, end: 840 };
	assert.equal(minuteAt(-20, 360, frame), 480);
	assert.equal(minuteAt(400, 360, frame), 840);
});

test("snap: к ближайшим 5 минутам", async () => {
	const { snap } = await import(MODEL);
	assert.equal(snap(542, 5), 540);
	assert.equal(snap(543, 5), 545);
	assert.equal(snap(545, 5), 545);
});

test("blockBox: left и width в процентах рамки", async () => {
	const { blockBox } = await import(MODEL);
	const frame = { start: 480, end: 840 }; // 08:00–14:00, 360 мин
	const box = blockBox(row("09:00", "10:30"), frame);
	assert.equal(box.left, 100 * 60 / 360);
	assert.equal(box.width, 100 * 90 / 360);
});

test("dragOutcome move: сдвиг, длительность та же", async () => {
	const { dragOutcome } = await import(MODEL);
	const out = dragOutcome("move", row("09:00", "10:00"), 30);
	assert.deepEqual(out, { start_at: at("09:30"), end_at: at("10:30") });
});

test("dragOutcome move: сдвиг назад", async () => {
	const { dragOutcome } = await import(MODEL);
	const out = dragOutcome("move", row("09:00", "10:00"), -45);
	assert.deepEqual(out, { start_at: at("08:15"), end_at: at("09:15") });
});

test("dragOutcome resize: начало на месте, конец сдвинут", async () => {
	const { dragOutcome } = await import(MODEL);
	const out = dragOutcome("resize", row("09:00", "10:00"), 25);
	assert.deepEqual(out, { start_at: at("09:00"), end_at: at("10:25") });
});

test("dragOutcome resize: длительность не меньше 5 минут", async () => {
	const { dragOutcome } = await import(MODEL);
	const out = dragOutcome("resize", row("09:00", "10:00"), -120);
	assert.deepEqual(out, { start_at: at("09:00"), end_at: at("09:05") });
});

test("newSpan: 30 минут от снапа клика", async () => {
	const { newSpan } = await import(MODEL);
	const span = newSpan(542, { start: 480, end: 840 });
	assert.deepEqual([span.start, span.end], [540, 570]);
});

test("frameOf: пустой день — 08:00–22:00", async () => {
	const { frameOf } = await import(MODEL);
	const frame = frameOf(view([]));
	assert.deepEqual([frame.start, frame.end], [480, 1320]);
});

test("frameOf: день только с all_day — 08:00–22:00", async () => {
	const { frameOf } = await import(MODEL);
	const frame = frameOf(view([row("00:00", "23:59", { all_day: true })]));
	assert.deepEqual([frame.start, frame.end], [480, 1320]);
});

test("newSpan: клик в 23:50 у конца суток — 23:30–24:00", async () => {
	const { newSpan } = await import(MODEL);
	const span = newSpan(1430, { start: 1080, end: 1440 });
	assert.deepEqual([span.start, span.end], [1410, 1440]);
});

test("newSpan: клик ровно в 24:00 — 23:30–24:00", async () => {
	const { newSpan } = await import(MODEL);
	const span = newSpan(1440, { start: 1080, end: 1440 });
	assert.deepEqual([span.start, span.end], [1410, 1440]);
});

test("newSpan: frame.end не ограничивает конец", async () => {
	const { newSpan } = await import(MODEL);
	const span = newSpan(830, { start: 480, end: 840 });
	assert.deepEqual([span.start, span.end], [830, 860]);
});

test("dragOutcome move: конец ровно в 24:00 — полночь следующего дня", async () => {
	const { dragOutcome } = await import(MODEL);
	const out = dragOutcome("move", row("22:00", "23:00"), 60);
	assert.deepEqual(out, { start_at: at("23:00"), end_at: "2026-11-10T00:00:00" });
});

test("dragOutcome move: вниз за 00:00 — начало 00:00 этого дня, длительность та же", async () => {
	const { dragOutcome } = await import(MODEL);
	const out = dragOutcome("move", row("00:30", "01:30"), -120);
	assert.deepEqual(out, { start_at: at("00:00"), end_at: at("01:00") });
});

test("dragOutcome move: вверх за 24:00 — конец ровно 24:00 этого дня, длительность та же", async () => {
	const { dragOutcome } = await import(MODEL);
	const out = dragOutcome("move", row("22:00", "23:00"), 180);
	assert.deepEqual(out, { start_at: at("23:00"), end_at: "2026-11-10T00:00:00" });
});

test("dragOutcome resize: за 24:00 — конец 24:00 этого дня", async () => {
	const { dragOutcome } = await import(MODEL);
	const out = dragOutcome("resize", row("22:00", "23:00"), 180);
	assert.deepEqual(out, { start_at: at("22:00"), end_at: "2026-11-10T00:00:00" });
});

const OVERNIGHT = { id: 1, start_at: at("23:00"), end_at: "2026-11-10T01:00:00", all_day: false, repeat: null };

test("dragOutcome move: событие через полночь вперёд не двигается", async () => {
	const { dragOutcome } = await import(MODEL);
	const out = dragOutcome("move", OVERNIGHT, 5);
	assert.deepEqual(out, { start_at: at("23:00"), end_at: "2026-11-10T01:00:00" });
});

test("dragOutcome resize: конец через полночь не обрезается до 24:00", async () => {
	const { dragOutcome } = await import(MODEL);
	const out = dragOutcome("resize", OVERNIGHT, 5);
	assert.deepEqual(out, { start_at: at("23:00"), end_at: "2026-11-10T01:00:00" });
});

const SPAN = { start_at: at("10:00"), end_at: at("10:30") };

test("KINDS: порядок, подписи и слова видов", async () => {
	const { KINDS } = await import(MODEL);
	assert.deepEqual(KINDS, [
		{ value: "task", label: "задача", word: "Задача" },
		{ value: "focus", label: "фокус", word: "Фокус" },
		{ value: "rest", label: "отдых", word: "Прогулка / отдых" },
		{ value: "meal", label: "еда", word: "Перекус" },
		{ value: "checkin", label: "чек-ин", word: "Чек-ин" },
	]);
});

test("SURVEYS: значения опросников и подписи кнопок", async () => {
	const { SURVEYS } = await import(MODEL);
	assert.deepEqual(SURVEYS.map((item) => item.value), ["evening", "feel", "focus", "none", "who5"]);
	assert.ok(SURVEYS.every((item) => typeof item.label === "string" && item.label !== ""));
});

test("createPayload: у чек-ина survey, у задачи нет", async () => {
	const { createPayload } = await import(MODEL);
	const body = createPayload({ kind: "checkin", survey: "feel", title: "Оценка", ...SPAN });
	assert.deepEqual(body, { action: "create", kind: "checkin", survey: "feel", title: "Оценка", ...SPAN });
	const task = createPayload({ kind: "task", category: "work", survey: "feel", title: "x", ...SPAN });
	assert.equal("survey" in task, false);
});

test("SURVEYS: кнопка WHO-5 подписана «WHO-5»", async () => {
	const { SURVEYS } = await import(MODEL);
	assert.equal(SURVEYS.find((item) => item.value === "who5").label, "WHO-5");
});

test("surveyChoices: без форм — пять готовых опросников", async () => {
	const { SURVEYS, surveyChoices } = await import(MODEL);
	assert.deepEqual(surveyChoices([]), SURVEYS);
});

test("surveyChoices: форма — шестая кнопка с названием и значением form:<имя>", async () => {
	const { SURVEYS, surveyChoices } = await import(MODEL);
	const choices = surveyChoices([{ name: "temp", title: "Температура" }]);
	assert.equal(choices.length, SURVEYS.length + 1);
	assert.deepEqual(choices.slice(0, SURVEYS.length), SURVEYS);
	assert.deepEqual(choices.at(-1), { value: "form:temp", label: "Температура" });
});

test("surveyChoices: две формы идут по порядку после готовых", async () => {
	const { surveyChoices } = await import(MODEL);
	const choices = surveyChoices([
		{ name: "temp", title: "Температура" },
		{ name: "rpe", title: "Тяжесть" },
	]);
	assert.deepEqual(choices.slice(-2).map((item) => item.value), ["form:temp", "form:rpe"]);
});

test("createPayload: у чек-ина с формой survey — form:<имя>", async () => {
	const { createPayload } = await import(MODEL);
	const body = createPayload({ kind: "checkin", survey: "form:temp", title: "Замер", ...SPAN });
	assert.equal(body.survey, "form:temp");
});

test("createPayload: у задачи с form:<имя> survey уходит, category остаётся", async () => {
	const { createPayload } = await import(MODEL);
	const task = createPayload({ kind: "task", category: "work", form: "form:temp", title: "x", ...SPAN });
	assert.equal(task.survey, "form:temp");
	assert.equal("form" in task, false);
	assert.equal(task.category, "work");
});

test("createPayload: у фокуса, отдыха и еды с form:<имя> survey уходит", async () => {
	const { createPayload } = await import(MODEL);
	for (const kind of ["focus", "rest", "meal"]) {
		const body = createPayload({ kind, category: "work", form: "form:temp", title: "x", ...SPAN });
		assert.equal(body.survey, "form:temp", kind);
	}
});

test("createPayload: у не-чек-ина с пустым form или не form:… поля survey нет", async () => {
	const { createPayload } = await import(MODEL);
	for (const kind of ["task", "focus", "rest", "meal"]) {
		for (const form of ["", "evening", undefined]) {
			const body = createPayload({ kind, category: "work", form, title: "x", ...SPAN });
			assert.equal("survey" in body, false, `${kind} ${form}`);
		}
	}
});

test("createPayload: survey у не-чек-ина игнорируется, даже form:x", async () => {
	const { createPayload } = await import(MODEL);
	for (const kind of ["task", "focus", "rest", "meal"]) {
		const body = createPayload({ kind, category: "work", survey: "form:x", title: "x", ...SPAN });
		assert.equal("survey" in body, false, kind);
	}
});

test("createPayload: у чек-ина form игнорируется, survey как раньше", async () => {
	const { createPayload } = await import(MODEL);
	const body = createPayload({ kind: "checkin", survey: "feel", form: "form:temp", title: "x", ...SPAN });
	assert.equal(body.survey, "feel");
	assert.equal("form" in body, false);
});

test("formRowVisible: чек-ин — нет, пустой список — нет, четыре вида с формами — да", async () => {
	const { formRowVisible } = await import(MODEL);
	const forms = [{ name: "temp", title: "Температура" }];
	assert.equal(formRowVisible("checkin", forms), false);
	for (const kind of ["task", "focus", "rest", "meal"]) {
		assert.equal(formRowVisible(kind, []), false, kind);
		assert.equal(formRowVisible(kind, forms), true, kind);
	}
});

test("COOKING: слово «Готовка»", async () => {
	const { COOKING } = await import(MODEL);
	assert.equal(COOKING, "Готовка");
});

test("createPayload: у еды «Готовка» (и с пробелами) форма не уходит", async () => {
	const { createPayload } = await import(MODEL);
	for (const title of ["Готовка", "  Готовка "]) {
		const body = createPayload({ kind: "meal", form: "form:x", title, ...SPAN });
		assert.equal("survey" in body, false, title);
	}
});

test("createPayload: у еды «Перекус» форма уходит", async () => {
	const { createPayload } = await import(MODEL);
	assert.equal(createPayload({ kind: "meal", form: "form:x", title: "Перекус", ...SPAN }).survey, "form:x");
});

test("createPayload: у задачи «Готовка» форма уходит", async () => {
	const { createPayload } = await import(MODEL);
	const body = createPayload({ kind: "task", category: "work", form: "form:x", title: "Готовка", ...SPAN });
	assert.equal(body.survey, "form:x");
});

test("createPayload: готовый опросник у не-чек-ина не уходит", async () => {
	const { createPayload } = await import(MODEL);
	for (const kind of ["task", "focus", "rest", "meal"]) {
		for (const survey of ["evening", "feel", "who5"]) {
			const body = createPayload({ kind, category: "work", survey, title: "x", ...SPAN });
			assert.equal("survey" in body, false, `${kind} ${survey}`);
		}
	}
});

test("formChoices: пустой список форм — пустой ряд", async () => {
	const { formChoices } = await import(MODEL);
	assert.deepEqual(formChoices([]), []);
});

test("formChoices: первая кнопка «без формы» с пустым значением, затем формы по порядку", async () => {
	const { formChoices } = await import(MODEL);
	const choices = formChoices([
		{ name: "temp", title: "Температура" },
		{ name: "rpe", title: "Тяжесть" },
	]);
	assert.deepEqual(choices, [
		{ value: "", label: "без формы" },
		{ value: "form:temp", label: "Температура" },
		{ value: "form:rpe", label: "Тяжесть" },
	]);
});

test("createPayload: чек-ин без названия — «Чек-ин»", async () => {
	const { createPayload } = await import(MODEL);
	assert.equal(createPayload({ kind: "checkin", survey: "none", title: "", ...SPAN }).title, "Чек-ин");
});

test("createPayload: заметка уходит в теле как note", async () => {
	const { createPayload } = await import(MODEL);
	const body = createPayload({ kind: "task", category: "work", title: "x", note: "взять ключи", ...SPAN });
	assert.equal(body.note, "взять ключи");
});

test("createPayload: пустая заметка и пробелы — без note", async () => {
	const { createPayload } = await import(MODEL);
	assert.equal("note" in createPayload({ kind: "task", category: "work", title: "x", note: "", ...SPAN }), false);
	assert.equal("note" in createPayload({ kind: "task", category: "work", title: "x", note: "   ", ...SPAN }), false);
});

test("notePayload: тело {action: note, id, note} с обрезанным текстом", async () => {
	const { notePayload } = await import(MODEL);
	const body = notePayload({ id: 7, source: "item", repeat: null }, "  взять ключи ");
	assert.deepEqual(body, { action: "note", id: 7, note: "взять ключи" });
});

test("notePayload: пустой текст — note пустая строка (заметка убрана)", async () => {
	const { notePayload } = await import(MODEL);
	assert.deepEqual(notePayload({ id: 7, source: "item", repeat: null }, "  "), { action: "note", id: 7, note: "" });
});

test("notePayload: у повтора правки нет", async () => {
	const { notePayload } = await import(MODEL);
	assert.equal(notePayload({ id: 7, source: "item", repeat: "daily" }, "x"), null);
});

test("notePayload: у встречи (не item) правки нет", async () => {
	const { notePayload } = await import(MODEL);
	assert.equal(notePayload({ id: 7, source: "meeting", repeat: null }, "x"), null);
});

test("CATEGORIES: порядок категорий задачи", async () => {
	const { CATEGORIES } = await import(MODEL);
	assert.deepEqual(CATEGORIES, ["work", "personal", "hobby"]);
});

test("createPayload: задача с названием и категорией", async () => {
	const { createPayload } = await import(MODEL);
	const body = createPayload({ kind: "task", category: "hobby", title: "Письмо", ...SPAN });
	assert.deepEqual(body, { action: "create", kind: "task", category: "hobby", title: "Письмо", ...SPAN });
});

test("createPayload: пустое название — слово вида", async () => {
	const { createPayload } = await import(MODEL);
	const words = { task: "Задача", focus: "Фокус", rest: "Прогулка / отдых", meal: "Перекус" };
	for (const [kind, word] of Object.entries(words)) {
		assert.equal(createPayload({ kind, category: "work", title: "", ...SPAN }).title, word);
	}
});

test("createPayload: название из пробелов — слово вида", async () => {
	const { createPayload } = await import(MODEL);
	assert.equal(createPayload({ kind: "focus", title: "   ", ...SPAN }).title, "Фокус");
});

test("createPayload: category только у задачи", async () => {
	const { createPayload } = await import(MODEL);
	assert.equal(createPayload({ kind: "task", category: "work", title: "", ...SPAN }).category, "work");
	for (const kind of ["focus", "rest", "meal"]) {
		const body = createPayload({ kind, category: "work", title: "x", ...SPAN });
		assert.equal("category" in body, false);
		assert.deepEqual(body, { action: "create", kind, title: "x", ...SPAN });
	}
});

test("locked: пункт с повтором заперт, обычный пункт нет", async () => {
	const { locked } = await import(MODEL);
	assert.equal(locked(row("09:00", "10:00", { repeat: "weekly" })), true);
	assert.equal(locked(row("09:00", "10:00", { source: "item" })), false);
});

test("locked: встреча с editable не заперта (Р11 = 1)", async () => {
	const { locked } = await import(MODEL);
	assert.equal(locked(row("09:00", "10:00", { source: "meeting", editable: true })), false);
});

test("locked: встреча с editable false заперта", async () => {
	const { locked } = await import(MODEL);
	assert.equal(locked(row("09:00", "10:00", { source: "meeting", editable: false })), true);
});

test("locked: повторяющаяся встреча, editable, не заперта (Р8 = 1)", async () => {
	const { locked } = await import(MODEL);
	assert.equal(locked(row("09:00", "10:00", { source: "meeting", editable: true, recurring: true })), false);
});

test("locked: пункт с повтором заперт и при editable", async () => {
	const { locked } = await import(MODEL);
	assert.equal(locked(row("09:00", "10:00", { source: "item", repeat: "weekly", editable: true })), true);
});

// П18: окно шкалы на телефоне и линия «сейчас»; минуты — от полуночи, как frame (числа выдуманные).
const DAY_FRAME = { start: 480, end: 1320 };

test("viewWindow: от «сейчас» − 20 мин до «сейчас» + 3 ч", async () => {
	const { viewWindow } = await import(MODEL);
	assert.deepEqual(viewWindow(600, DAY_FRAME), { from: 580, to: 780 });
});

test("viewWindow: начало обрезается началом рамки", async () => {
	const { viewWindow } = await import(MODEL);
	assert.equal(viewWindow(490, DAY_FRAME).from, 480);
});

test("viewWindow: у конца рамки окно упирается в конец той же ширины", async () => {
	const { viewWindow } = await import(MODEL);
	assert.deepEqual(viewWindow(1300, DAY_FRAME), { from: 1120, to: 1320 });
});

test("viewWindow: «сейчас» после конца рамки — последние 200 мин рамки", async () => {
	const { viewWindow } = await import(MODEL);
	assert.deepEqual(viewWindow(1400, DAY_FRAME), { from: 1120, to: 1320 });
});

test("nowMinuteOf: минута по view.now своего дня, чужой день — null", async () => {
	const { nowMinuteOf } = await import(MODEL);
	assert.equal(nowMinuteOf("2026-01-05T14:07:00", "2026-01-05"), 847);
	assert.equal(nowMinuteOf("2026-01-05T14:07:00", "2026-01-06"), null);
	assert.equal(nowMinuteOf(undefined, "2026-01-05"), null);
});

test("nowMinuteOf: секунды и смещение пояса в строке минуты не меняют", async () => {
	const { nowMinuteOf } = await import(MODEL);
	assert.equal(nowMinuteOf("2026-01-05T14:07:59", "2026-01-05"), 847);
	assert.equal(nowMinuteOf("2026-01-05T14:07:30+05:00", "2026-01-05"), 847);
});

test("tipLeft: подсказка внутри полосы по своей ширине", async () => {
	const { tipLeft } = await import(MODEL);
	assert.equal(tipLeft(30, 100, 400), 30);
	assert.equal(tipLeft(-5, 100, 400), 0);
	assert.equal(tipLeft(90, 100, 400), 75);
	assert.equal(tipLeft(60, 200, 400), 50);
});

test("edgeZone: сенсорный до 24 px, не больше половины блока", async () => {
	const { edgeZone } = await import(MODEL);
	assert.equal(edgeZone(100, true), 24);
	assert.equal(edgeZone(28, true), 14);
	assert.equal(edgeZone(10, true), 5);
});

test("edgeZone: ПК 12 px, не больше трети блока", async () => {
	const { edgeZone } = await import(MODEL);
	assert.equal(edgeZone(100, false), 12);
	assert.equal(edgeZone(21, false), 7);
});

test("edgeZone: блок 28 px на сенсорном шире края ПК", async () => {
	const { edgeZone } = await import(MODEL);
	assert.ok(edgeZone(28, true) > edgeZone(28, false));
	assert.ok(edgeZone(28, true) > 12);
});

test("scrollFor: обратная к minuteAt", async () => {
	const { scrollFor, minuteAt } = await import(MODEL);
	const frame = { start: 480, end: 840 };
	assert.equal(scrollFor(480, frame, 360), 0);
	assert.equal(scrollFor(660, frame, 360), 180);
	assert.equal(scrollFor(minuteAt(90, 360, frame), frame, 360), 90);
});

test("scrollFor: с другой рамкой та же минута", async () => {
	const { scrollFor, minuteAt } = await import(MODEL);
	const before = { start: 480, end: 840 };
	const after = { start: 420, end: 960 };
	const minute = minuteAt(120, 360, before);
	const px = scrollFor(minute, after, 540);
	assert.equal(minuteAt(px, 540, after), minute);
});

test("viewWindow: не сегодня — от начала рамки той же ширины", async () => {
	const { viewWindow } = await import(MODEL);
	assert.deepEqual(viewWindow(null, DAY_FRAME), { from: 480, to: 680 });
});

test("nowLeft: процент рамки", async () => {
	const { nowLeft } = await import(MODEL);
	assert.equal(nowLeft(900, { start: 480, end: 1320 }), 50);
});

test("nowLeft: не сегодня — null", async () => {
	const { nowLeft } = await import(MODEL);
	assert.equal(nowLeft(null, DAY_FRAME), null);
});

test("nowLeft: вне рамки — null", async () => {
	const { nowLeft } = await import(MODEL);
	assert.equal(nowLeft(400, DAY_FRAME), null);
	assert.equal(nowLeft(1400, DAY_FRAME), null);
});

const ITEM = { id: 7, source: "item", repeat: null, kind: "task", title: "Разбор", survey: null };
const FORMS = [{ name: "temp", title: "Температура" }, { name: "rpe", title: "Тяжесть" }];

test("surveyPayload: тело {action: survey, id, survey}", async () => {
	const { surveyPayload } = await import(MODEL);
	assert.deepEqual(surveyPayload(ITEM, "form:temp"), { action: "survey", id: 7, survey: "form:temp" });
});

test("surveyPayload: пустая строка («без формы») — survey null", async () => {
	const { surveyPayload } = await import(MODEL);
	assert.deepEqual(surveyPayload(ITEM, ""), { action: "survey", id: 7, survey: null });
});

test("surveyPayload: не пункт тренера — null", async () => {
	const { surveyPayload } = await import(MODEL);
	assert.equal(surveyPayload({ ...ITEM, source: "meeting" }, "form:temp"), null);
});

test("surveyPayload: тренировка, практика, сон — null", async () => {
	const { surveyPayload } = await import(MODEL);
	for (const kind of ["workout", "practice", "sleep"]) {
		assert.equal(surveyPayload({ ...ITEM, kind }, "form:temp"), null, kind);
	}
});

test("surveyPayload: еда «Готовка» — null, «Перекус» — тело", async () => {
	const { surveyPayload } = await import(MODEL);
	assert.equal(surveyPayload({ ...ITEM, kind: "meal", title: "Готовка" }, "form:temp"), null);
	assert.equal(surveyPayload({ ...ITEM, kind: "meal", title: "Перекус" }, "form:temp").survey, "form:temp");
});

test("surveyPayload: повтор разрешён", async () => {
	const { surveyPayload } = await import(MODEL);
	assert.deepEqual(surveyPayload({ ...ITEM, repeat: "daily" }, "form:temp"), {
		action: "survey",
		id: 7,
		survey: "form:temp",
	});
});

test("surveyPayload: чек-ин с готовым опросником", async () => {
	const { surveyPayload } = await import(MODEL);
	assert.equal(surveyPayload({ ...ITEM, kind: "checkin" }, "who5").survey, "who5");
});

test("surveyLabel: чек-ин с готовым опросником — «опросник: <название>»", async () => {
	const { surveyLabel } = await import(MODEL);
	assert.equal(surveyLabel({ ...ITEM, kind: "checkin", survey: "feel" }, FORMS), "опросник: самочувствие");
});

test("surveyLabel: у чек-ина survey null — вечер", async () => {
	const { surveyLabel } = await import(MODEL);
	assert.equal(surveyLabel({ ...ITEM, kind: "checkin", survey: null }, FORMS), "опросник: вечер");
});

test("surveyLabel: форма дня — «форма: <название>»", async () => {
	const { surveyLabel } = await import(MODEL);
	assert.equal(surveyLabel({ ...ITEM, survey: "form:temp" }, FORMS), "форма: Температура");
});

test("surveyLabel: у чек-ина с формой дня — «форма: <название>»", async () => {
	const { surveyLabel } = await import(MODEL);
	assert.equal(surveyLabel({ ...ITEM, kind: "checkin", survey: "form:rpe" }, FORMS), "форма: Тяжесть");
});

test("surveyLabel: снятая форма — «форма: <название> (снята)» по row.form", async () => {
	const { surveyLabel } = await import(MODEL);
	const row = { ...ITEM, survey: "form:old", form: { name: "old", title: "Старая" } };
	assert.equal(surveyLabel(row, FORMS), "форма: Старая (снята)");
});

test("surveyLabel: снятая форма без row.form — имя формы", async () => {
	const { surveyLabel } = await import(MODEL);
	assert.equal(surveyLabel({ ...ITEM, survey: "form:old" }, FORMS), "форма: old (снята)");
});

test("surveyLabel: без формы — «+ форма» (null и пустая строка)", async () => {
	const { surveyLabel } = await import(MODEL);
	assert.equal(surveyLabel(ITEM, FORMS), "+ форма");
	assert.equal(surveyLabel({ ...ITEM, survey: "" }, FORMS), "+ форма");
});

test("surveyEditChoices: у задачи — «без формы» и формы дня", async () => {
	const { surveyEditChoices } = await import(MODEL);
	assert.deepEqual(surveyEditChoices("task", FORMS), [
		{ value: "", label: "без формы" },
		{ value: "form:temp", label: "Температура" },
		{ value: "form:rpe", label: "Тяжесть" },
	]);
});

test("surveyEditChoices: пустой список форм — только «без формы»", async () => {
	const { surveyEditChoices } = await import(MODEL);
	assert.deepEqual(surveyEditChoices("meal", []), [{ value: "", label: "без формы" }]);
});

test("surveyEditChoices: у чек-ина — то же, что surveyChoices", async () => {
	const { surveyEditChoices, surveyChoices } = await import(MODEL);
	assert.deepEqual(surveyEditChoices("checkin", FORMS), surveyChoices(FORMS));
	assert.deepEqual(surveyEditChoices("checkin", []), surveyChoices([]));
});

test("surveyValue: чек-ин — survey, null даёт evening", async () => {
	const { surveyValue } = await import(MODEL);
	assert.equal(surveyValue({ kind: "checkin", survey: "who5" }), "who5");
	assert.equal(surveyValue({ kind: "checkin", survey: null }), "evening");
});

test("surveyValue: не чек-ин — survey, null даёт пустую строку", async () => {
	const { surveyValue } = await import(MODEL);
	assert.equal(surveyValue({ kind: "task", survey: "form:temp" }), "form:temp");
	assert.equal(surveyValue({ kind: "task", survey: null }), "");
});

test("surveyValue: пустая строка как null", async () => {
	const { surveyValue } = await import(MODEL);
	assert.equal(surveyValue({ kind: "checkin", survey: "" }), "evening");
	assert.equal(surveyValue({ kind: "task", survey: "" }), "");
});

test("surveyEditable: пункт тренера из KINDS — да, у повтора тоже", async () => {
	const { surveyEditable, KINDS } = await import(MODEL);
	for (const { value } of KINDS) assert.equal(surveyEditable({ ...ITEM, kind: value, title: "x" }), true, value);
	assert.equal(surveyEditable({ ...ITEM, repeat: "daily" }), true);
});

test("surveyEditable: не item, вид вне KINDS, еда «Готовка» — нет", async () => {
	const { surveyEditable } = await import(MODEL);
	assert.equal(surveyEditable({ ...ITEM, source: "meeting" }), false);
	for (const kind of ["workout", "practice", "sleep"]) assert.equal(surveyEditable({ ...ITEM, kind }), false, kind);
	assert.equal(surveyEditable({ ...ITEM, kind: "meal", title: "Готовка" }), false);
	assert.equal(surveyEditable({ ...ITEM, kind: "meal", title: "Перекус" }), true);
});

test("surveyPayload: null ровно когда не surveyEditable", async () => {
	const { surveyPayload, surveyEditable } = await import(MODEL);
	const rows = [
		ITEM,
		{ ...ITEM, source: "meeting" },
		{ ...ITEM, kind: "sleep" },
		{ ...ITEM, kind: "meal", title: "Готовка" },
		{ ...ITEM, kind: "meal", title: "Перекус" },
	];
	for (const r of rows) assert.equal(surveyPayload(r, "form:temp") === null, !surveyEditable(r));
});

test("REPEAT_NOTE: строка Р16", async () => {
	const { REPEAT_NOTE } = await import(MODEL);
	assert.equal(REPEAT_NOTE, "повтор: форма сменится во все дни");
});
