// Пульт: план дня, DOM (в браузере). Чистые функции — pult-model.js, здесь реэкспорт для тестов (tests/web).

import { compactRender } from "./compact-pane.js";
import { watchHeight } from "./height-report.js";
import { el } from "./dom.js";
import { isPast, mountMarks, setupMarks, unmountMarks } from "./marks.js";
import {
	barLabel,
	barPercent,
	dayRows,
	formatClock,
	formatDate,
	hasWindow,
	isCompact,
	itemProgress,
	nextRow,
	openedId,
	part,
	rowStatus,
	shiftDay,
} from "./pult-model.js";

import { habitsBlock } from "./habits-pane.js";
import { formsBusy, setFormsChanged } from "./forms-pane.js";
import { headerBusy, renderHeader } from "./header-pane.js";
import { meetingBusy, mountMeeting } from "./meeting-pane.js";
import { noteBusy, mountNote } from "./note-edit.js";
import { mountSurvey, surveyBusy } from "./survey-edit.js";
import { pantryBusy } from "./pantry-pane.js";
import { pvtBusy, setupPvt } from "./pvt-pane.js";
import { renderScale, scaleBusy } from "./scale-pane.js";
import { refreshPanels, setupTabs } from "./tabs.js";
import { loadTodo, todoBusy } from "./todo-pane.js";
import { loadWeather } from "./weather-line.js";

export * from "./pult-model.js";
export * from "./week-model.js";
const REFRESH_MS = 60000;
const compact = typeof location !== "undefined" && isCompact(location.search);

function rowText(row) {
	const time = row.all_day ? "весь день" : formatClock(row.start_at);
	const draft = row.status === "draft" ? " (черновик)" : "";
	return [time, `${row.title || "Встреча"}${draft}`];
}

function progressNode(progress) {
	const box = el("div", "prog");
	const bar = el("div", "bar");
	const fill = el("i");
	fill.style.width = `${progress.percent}%`;
	const marker = el("b");
	marker.style.left = `${progress.percent}%`;
	bar.append(fill, marker);
	const label = el("div", "pl");
	label.append(
		el("span", "", `прошло ${part(progress.elapsedMin)}`),
		el("span", "", `${progress.percent}%`),
		el("span", "", `осталось ${part(progress.leftMin)} · до ${progress.until}`),
	);
	box.append(bar, label);
	return box;
}

// Строка раскрывает окно кликом и с клавиатуры (Enter, пробел).
function makeTappable(head, toggle, expanded) {
	head.tabIndex = 0;
	head.setAttribute("role", "button");
	head.setAttribute("aria-expanded", String(expanded));
	head.addEventListener("click", toggle);
	head.addEventListener("keydown", (event) => {
		if (event.key !== "Enter" && event.key !== " ") return;
		event.preventDefault();
		toggle();
	});
}

function rowClasses(row, now, open) {
	const flags = {
		allday: row.all_day,
		muted: row.muted,
		past: isPast(row, now),
		current: row.current,
		due: row.due,
		tap: hasWindow(row),
		open,
	};
	return ["agi", ...Object.keys(flags).filter((name) => flags[name])].join(" ");
}

// choice — что раскрыл пользователь (см. openedId); lastView — по нему перерисовка без запроса.
let choice = null;
let meetChoice = null; // id раскрытой встречи: свой выбор, id пунктов и встреч могут совпасть
let lastView = null;
let reloadDay = () => {};

function rowNode(row, view, next, openId) {
	const meeting = row.source === "meeting";
	const open = meeting ? row.id === meetChoice : hasWindow(row) && row.id === openId;
	const item = el("li", rowClasses(row, view.now, open));
	const [time, title] = rowText(row);
	const head = el("div", "agh");
	const status = rowStatus(row, view.now, row === next);
	head.append(el("span", "tm", time), el("span", "ttl", title), el("span", `st ${status.tone}`.trim(), status.text));
	if (hasWindow(row)) {
		makeTappable(head, () => {
			if (meeting) meetChoice = open ? null : row.id;
			else choice = open ? false : row.id;
			render(lastView);
		}, open);
	}
	item.append(head);
	mountNote(item, row, reloadDay);
	mountSurvey(item, row, view.forms ?? [], reloadDay);
	const progress = row.current ? itemProgress(row, view.now) : null;
	if (progress) item.append(progressNode(progress));
	if (open && meeting) {
		mountMeeting(item, row, {
			reload: reloadDay,
			close: () => {
				meetChoice = null;
			},
		});
	} else if (open) mountMarks(item, row, view);
	return item;
}

// Клик по блоку шкалы раскрывает пункт тренера так же, как клик по строке (без окна — ничего).
function openRow(id, source = "item") {
	const row = dayRows(lastView).find((r) => r.source === source && r.id === id);
	if (!row || !hasWindow(row)) return;
	if (source === "meeting") meetChoice = id;
	else choice = id;
	render(lastView);
}

function render(view) {
	lastView = view;
	document.getElementById("date").textContent = formatDate(view.date);
	document.getElementById("now").textContent = formatClock(view.now);
	document.getElementById("fill").style.width = `${barPercent(view.elapsed_min, view.left_min)}%`;
	document.getElementById("bar-label").textContent = barLabel(view.elapsed_min, view.left_min);
	const rows = dayRows(view);
	document.getElementById("empty").hidden = rows.length > 0 || compact;
	if (compact) return renderCompact(rows, view);
	const next = nextRow(rows, view);
	const openId = openedId(choice, rows);
	if (openId === null) unmountMarks();
	document.getElementById("rows").replaceChildren(...rows.map((row) => rowNode(row, view, next, openId)));
}

// Компактный вид (П24, ?view=now) — compact-pane.js; выбор раскрытого живёт здесь, его меняет rowNode.
let compactKey = "";
function renderCompact(rows, view) {
	const makeRow = (row, next, openId) => rowNode(row, view, next, openId);
	const state = compactRender(rows, view, { choice, key: compactKey }, makeRow);
	choice = state.choice;
	compactKey = state.key;
}

// Шкала, привычки, погода и туду — только в полном виде (в компактном скрыты, П24).
function renderPanels(view, load) {
	refreshPanels(view.date, view.now.slice(0, 10));
	renderScale(view, load, openRow);
	renderHabits(view, load);
	loadWeather(view.date);
	loadTodo(load, view.forms);
}

// Карточка «Привычки»: будущий день — без кнопок (Р6), пусто — карточки нет.
function renderHabits(view, reload) {
	const card = document.getElementById("habits-card");
	const ahead = view.date > view.now.slice(0, 10);
	const block = habitsBlock(view.habits, view.date, ahead ? null : { reload });
	card.replaceChildren(...(block ? [block] : []));
	card.hidden = !block;
}

// Таймер не перерисовывает список, пока в окне пункта идёт ввод (прототип :513).
function typing() {
	if ([scaleBusy, formsBusy, headerBusy, pantryBusy, todoBusy, meetingBusy, pvtBusy, noteBusy, surveyBusy].some((busy) => busy())) return true;
	const active = document.activeElement;
	return Boolean(active?.closest(".pane, #habits-card")) && ["INPUT", "TEXTAREA"].includes(active.tagName);
}

if (typeof document !== "undefined") {
	let day = null;
	if (compact) document.body.dataset.view = "now";
	// Высота компактного вида — главной Джарвиса (рамка с другого источника, Р22 Джарвиса).
	if (compact && window.parent !== window) watchHeight(document.body, (m) => window.parent.postMessage(m, "*"), ResizeObserver);
	const load = async () => {
		const query = day ? `?date=${day}` : "";
		const message = document.getElementById("error");
		try {
			const response = await fetch(`/api/day${query}`);
			if (!response.ok) throw new Error(await response.text());
			const view = await response.json();
			message.hidden = true;
			render(view);
			renderHeader(view.header, load);
			if (!compact) renderPanels(view, load);
			document.body.dataset.day = view.date;
			document.body.dataset.today = view.now.slice(0, 10);
		} catch (error) {
			message.textContent = `Не удалось загрузить: ${error.message}`;
			message.hidden = false;
		}
	};
	const move = (delta) => {
		const shown = document.body.dataset.day ?? day;
		if (!shown) return;
		day = shiftDay(shown, delta);
		choice = null;
		meetChoice = null;
		load();
	};
	reloadDay = () => load();
	setFormsChanged(load);
	setupMarks(load);
	setupTabs();
	setupPvt();
	document.getElementById("prev").addEventListener("click", () => move(-1));
	document.getElementById("next").addEventListener("click", () => move(1));
	load();
	setInterval(() => {
		if (!typing()) load();
	}, REFRESH_MS);
}
