// Пульт: окно отметок пункта, только DOM (зовётся в браузере). Таблицы и чистые функции — marks-model.js,
// их тесты — tests/web/marks.test.mjs; здесь они же реэкспортируются.
import {
	DONE_CHOICES,
	TAB_FIELDS,
	buildPayload,
	canSave,
	errorText,
	foodSummary,
	historyRows,
	isFuture,
	isPast,
	markSummary,
	remainingText,
	tabLabel,
	tabsFor,
	who5DayLine,
	who5Line,
} from "./marks-model.js";
import { el } from "./dom.js";
import { formFields } from "./form-fields.js";
import { formCanSave, formPayload, withFormTab } from "./form-model.js";
import { flowField, hoursFields, scale } from "./marks-fields.js";
import { fillMedsBox, intakeNodes, postIntake } from "./intake-pane.js";
import { irritationFields } from "./irritation-fields.js";
import { offersBlock } from "./offers-pane.js";
import { pantryLines } from "./pantry-lines.js";
import { toast } from "./toast.js";
import { fillTraining } from "./training-pane.js";
import { who5Fields } from "./who5-fields.js";

export * from "./marks-model.js";
export { pantryLines };

const state = { id: null, day: null, tab: null, future: false, dayAhead: false, past: false, forms: {}, reload: null, meal: null, offer: 0, pantry: [], training: null, who5: null, meds: null, hours: null, form: null, survey: null, busy: false };
// Красная строка ошибки стоит в форме над «Сохранить» и переезжает вместе с ней.
const errorLine = typeof document === "undefined" ? null : el("p", "error");
// Узел окна один на страницу: переезжает под раскрытую строку и переживает перерисовку списка (Р1 = 2).
const ui = {};
// Черновики формы по «день:id пункта» до перезагрузки страницы (Р17 = 1); у каждого — формы по вкладкам, текст в form.text.
const drafts = {};

function paneNode() {
	if (!ui.pane) {
		ui.pane = el("div", "pane");
		ui.sub = el("p", "bar-label");
		ui.tabs = el("div", "tabs");
		ui.tabs.setAttribute("role", "tablist");
		ui.form = el("div", "blk");
		ui.history = el("ul", "history");
		ui.pane.append(ui.sub, ui.tabs, ui.form, ui.history);
	}
	return ui.pane;
}

export function setupMarks(reload) {
	state.reload = reload;
}

function showError(text) {
	errorLine.textContent = text;
	errorLine.hidden = text === "";
}

// Пока запись уходит и список перезагружается, второй клик не создаёт вторую запись.
async function guarded(action) {
	if (state.busy) return;
	state.busy = true;
	try {
		await action();
	} finally {
		state.busy = false;
	}
}

const send = (tab, text, extra = {}) => guarded(() => sendNow(tab, text, extra));

async function sendNow(tab, text, extra) {
	showError("");
	const forms = state.forms;
	const form = { ...forms[tab], ...extra, event_id: state.id, date: state.day, text };
	const body = JSON.stringify(tab === "form" ? formPayload(state.form.fields, form) : buildPayload(tab, form));
	let status = 0;
	let reply = "";
	try {
		const response = await fetch("/api/mark", {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body,
		});
		status = response.status;
		reply = await response.text();
		if (response.ok) {
			const lines = pantryLines(JSON.parse(reply));
			if (lines.length) state.pantry = lines;
			forms[tab] = {};
			await state.reload();
			buildForm();
			toast("Записано");
			return;
		}
	} catch (error) {
		console.error("POST /api/mark не удался", error);
	}
	console.error("POST /api/mark", status, reply);
	showError(errorText(status, reply));
}

// Остаток дня и «Записано ✓» у еды: меняется только текст узлов, форма ввода не пересобирается.
function fillMeal() {
	const eaten = foodSummary(state.meal);
	ui.saved.textContent = `Записано ✓ ${eaten}`;
	ui.saved.hidden = eaten === "";
	ui.pantry.replaceChildren(...state.pantry.map((line) => el("p", "bar-label", line)));
	ui.intake.replaceChildren(...intakeNodes(state.meal, intakeToggle())); // отметки нет только у будущего дня (Р12)
	ui.left.textContent = remainingText(state.meal);
	fillOffers();
}

// Варианты блюд и подвал «Итого»: живут по минутам вместе с остатком, textarea не трогается.
function fillOffers() {
	const count = state.meal.offers.length;
	state.offer = Math.min(state.offer, Math.max(count - 1, 0));
	const take = state.future ? null : takeOffer; // у будущего пункта «Съел» нет (Р36)
	ui.offers.replaceChildren(...offersBlock(state.meal, state.offer, pickOffer, take));
	if (!ui.save) return;
	ui.save.textContent = saveLabel(true, state.meal.offers);
	ui.text.placeholder = count ? "или напиши, что съел на самом деле" : "напиши, что съел";
}

// Узел окна тренировки (шаги или факт); минутный load перерисовывает его в mountMarks.
function trainingNode() {
	ui.train = el("div", "fact");
	fillTraining(ui.train, state.training, state.past);
	return ui.train;
}

function pickOffer(index) {
	state.offer = index;
	fillOffers();
}

function takeOffer(offer) {
	send("food", "", { offer_id: offer.id });
}

// Клик по строке «Добавки к приёму»: отметка или снятие (taken 1 | 0) за день окна, список перезагружается.
const toggleIntake = (item, taken) => guarded(() => postIntake(item, taken, state.day, state.reload));
const intakeToggle = () => (state.dayAhead ? null : toggleIntake);

// Курсы рутины (П19): узел живёт через load(), перерисовывается в mountMarks; будущий день — без отметки.
function fillMeds() {
	fillMedsBox(ui.meds, state.meds, intakeToggle());
}

function medsNode() {
	ui.meds = el("div");
	fillMeds();
	return ui.meds;
}

// Кнопки «Сделал» / «Пропустил»: клик сразу отправляет.
function doneChoices() {
	const line = el("div", "choices");
	for (const choice of DONE_CHOICES) {
		const button = el("button", "", choice.label);
		button.type = "button";
		button.addEventListener("click", () => {
			state.forms.done = { done: choice.done };
			send("done", "");
		});
		line.append(button);
	}
	return line;
}

function saveLabel(food, offers) {
	if (!food) return "Сохранить";
	return offers.length ? "Записать своё" : "Записать";
}

// Верх окна еды: «Записано ✓», остаток дня, варианты блюд.
function mealHead(box) {
	ui.saved = el("p", "saved");
	ui.intake = el("div");
	ui.pantry = el("div");
	ui.left = el("p", "bar-label");
	ui.offers = el("div");
	fillMeal();
	box.append(ui.intake, ui.saved, ui.pantry, ui.left, ui.offers);
}

// После записи часов кнопкой «Сохранить часы»: перечитать день и пересобрать форму.
async function afterHours() {
	await state.reload();
	buildForm();
}

// Поля вкладки tab (шкалы, WHO-5, форма тренера, часы и погружение чек-ина); save — кнопка «Сохранить».
// Поля вкладки сверх шкал TAB_FIELDS.
const EXTRA_FIELDS = {
	who5: (form, save) => [who5Fields(form, save)],
	irritation: (form, save) => [irritationFields(form, save)],
	form: (form, save) => [formFields(state.form.fields, form, save)],
	checkin: (form) => [hoursFields(form, state.day, state.hours, afterHours, showError), flowField(form)],
};

function tabFields(tab, save) {
	const form = state.forms[tab];
	const nodes = (TAB_FIELDS[tab] ?? []).map((name) => scale(tab, form, name, save));
	return [...nodes, ...(EXTRA_FIELDS[tab]?.(form, save) ?? [])];
}

// Заполнено ли всё нужное для «Сохранить» на вкладке tab.
function tabReady(tab) {
	const form = state.forms[tab];
	return tab === "form" ? formCanSave(state.form.fields, form.values) : canSave(tab, form);
}

function buildForm() {
	const box = ui.form;
	box.replaceChildren();
	ui.saved = null;
	ui.intake = null;
	ui.pantry = null;
	ui.left = null;
	ui.offers = null;
	ui.save = null;
	ui.text = null;
	ui.train = null;
	ui.meds = null;
	const tab = state.tab;
	state.forms[tab] ??= {};
	if (tab === "done") box.append(medsNode()); // без курсов узел пуст
	if (state.future) {
		box.append(el("p", "hint", "Ещё не началось."));
		if (tab === "food") mealHead(box); // остаток и варианты без «Съел» и без поля «своё» (Р36)
		if (tab === "done" && state.training) box.append(trainingNode()); // шаги плана без кнопок (Р24)
		return;
	}
	if (tab === "done") {
		if (state.training) box.append(trainingNode());
		box.append(errorLine, doneChoices());
		return;
	}
	if (tab === "who5" && state.who5) {
		box.append(el("p", "saved", who5DayLine(state.who5))); // замер за день один (Р11)
		return;
	}
	const food = tab === "food";
	const save = el("button", "save", saveLabel(food, []));
	save.type = "button";
	const text = el("textarea", "text");
	text.rows = 2;
	text.value = state.forms[tab].text ?? "";
	text.addEventListener("input", () => {
		state.forms[tab].text = text.value;
		if (food) save.disabled = !canSave(tab, state.forms[tab]);
	});
	if (food) {
		ui.save = save;
		ui.text = text;
		mealHead(box);
	}
	// у «Раздражения» текста нет: замер - только две цифры
	box.append(...tabFields(tab, save), ...(tab === "irritation" ? [] : [text]), errorLine, save);
	save.disabled = !tabReady(tab);
	save.addEventListener("click", () => send(tab, text.value));
}

function buildTabs(kind, survey) {
	const tabs = ui.tabs;
	tabs.replaceChildren();
	for (const tab of withFormTab(tabsFor(kind, survey), state.form)) {
		const button = el("button", "tab", tab === "form" ? state.form.title : tabLabel(kind, tab));
		button.type = "button";
		button.setAttribute("role", "tab");
		button.setAttribute("aria-selected", String(tab === state.tab));
		button.addEventListener("click", () => {
			state.tab = tab;
			showError("");
			buildTabs(kind, survey);
			buildForm();
		});
		tabs.append(button);
	}
}

function buildHistory(row) {
	const summary = [markSummary(row.marks, row.training?.fact, row.form), row.who5 ? who5Line(row.who5) : ""];
	ui.sub.textContent = row.due ? "не отмечено" : summary.filter(Boolean).join(" · ");
	ui.sub.classList.toggle("bad", Boolean(row.due));
	ui.history.replaceChildren();
	for (const entry of historyRows(row.marks, row.form, row.old_forms)) ui.history.append(el("li", "", `${entry.time} · ${entry.text}`));
	if (row.who5) ui.history.append(el("li", "", `${row.who5.logged_at.slice(11, 16)} · ${who5Line(row.who5)}`));
}

function startPane(row, view) {
	state.id = row.id;
	state.day = view.date;
	state.tab = withFormTab(tabsFor(row.kind, row.survey), row.form)[0];
	state.future = isFuture(row, view.now);
	state.forms = drafts[`${view.date}:${row.id}`] ??= {};
	state.offer = 0;
	state.pantry = [];
	showError("");
	buildTabs(row.kind, row.survey);
	buildForm();
}

// Раскрыть окно пункта row под строкой item; view — ответ /api/day. Тот же пункт того же дня после load():
// узел переезжает в новую строку, обновляются история и подпись, форма ввода не трогается.
export function mountMarks(item, row, view) {
	const pane = paneNode();
	state.meal = row.meal ?? null;
	state.training = row.training ?? null;
	state.who5 = row.who5 ?? null;
	state.meds = row.meds;
	state.hours = row.hours;
	state.form = row.form ?? null;
	state.past = isPast(row, view.now);
	state.dayAhead = view.date > view.now.slice(0, 10);
	// Сменили форму под пунктом (П16г) — вкладки и поля окна строятся заново.
	const resurveyed = state.survey !== (row.survey ?? null);
	state.survey = row.survey ?? null;
	if (state.id !== row.id || state.day !== view.date || resurveyed) startPane(row, view);
	const future = isFuture(row, view.now);
	if (future !== state.future) {
		state.future = future;
		buildForm();
	}
	if (ui.left) fillMeal();
	fillMeds();
	if (ui.train && state.training) fillTraining(ui.train, state.training, state.past); // факт мог прийти после coach sync
	buildHistory(row);
	item.append(pane);
}

// Свернуть окно: узел уходит из списка, черновик остаётся (Р17).
export function unmountMarks() {
	ui.pane?.remove();
	state.id = null;
}
