// Пульт: экран теста реакции на весь экран (зовётся в браузере). Логика пробы — pvt-model.js.

import { el } from "./dom.js";
import { postJson } from "./post.js";
import { answerKey, deviceOf, isOver, opensTest, pauseMs, trialText, trialValue } from "./pvt-model.js";

const STIMULUS = "●●●  ЖМИ  ●●●";
const READY = "Касание или клавиша — старт. Жмите, как только появится ●●● ЖМИ ●●●. 3 минуты.";
const RETRY = "Касание или клавиша — отправить ещё раз.";
const AGAIN = "Новый тест — кнопкой «Реакция 3 мин».";

let screen = null;
let text = null;
let settings = null;
let run = null; // идущий тест: {device, startedAt, trials, phase, shownAt, timer}
let stage = "idle"; // idle — ждём старта; run — тест; saving — POST; unsent — не записан; done — записан
let unsent = null; // тело POST, которое не дошло: касание шлёт его ещё раз
let loads = 0; // номер последнего GET настроек: ответ старого не применяется

function say(line, stimulus = false) {
	text.textContent = line;
	text.classList.toggle("go", stimulus);
}

function stop() {
	if (run) clearTimeout(run.timer);
	run = null;
}

// Начало теста считает сервер (POST минус 3 мин): часы телефона могут быть в другом поясе.
async function send(payload) {
	stage = "saving";
	say("Записываю…");
	const result = await postJson("/api/pvt", payload);
	if (screen.hidden) return;
	let summary = null;
	try {
		if (result.ok) summary = JSON.parse(result.body).summary;
	} catch {
		summary = null;
	}
	if (summary) {
		stage = "done";
		unsent = null;
		say(`${summary} — записано. ${AGAIN}`);
		return;
	}
	stage = "unsent";
	unsent = payload;
	say(`${result.ok ? "Ответ пульта не разобран" : result.text}. ${RETRY}`);
}

function finish() {
	const payload = { trials: run.trials, device: run.device };
	stop();
	send(payload);
}

function feedback(value) {
	run.trials.push(value);
	run.phase = "feedback";
	say(trialText(value));
	const done = () => isOver(settings, run.startedAt, performance.now()) || run.trials.length >= settings.max_trials;
	run.timer = setTimeout(() => (done() ? finish() : trial()), settings.feedback_ms);
}

function trial() {
	run.phase = "wait";
	say("");
	run.timer = setTimeout(() => {
		run.phase = "shown";
		say(STIMULUS, true);
		run.shownAt = performance.now();
		run.timer = setTimeout(() => feedback(trialValue(settings, run.shownAt, null)), settings.no_response_ms);
	}, pauseMs(settings, Math.random()));
}

// Нажатие: в ожидании — старт; в паузе — фальстарт; на стимуле — время реакции; не записан — повтор POST.
function press(event) {
	if (stage === "unsent") send(unsent);
	if (stage === "idle" && settings) {
		stage = "run";
		run = { device: deviceOf(event), startedAt: performance.now(), trials: [] };
		trial();
		return;
	}
	if (stage !== "run" || run.phase === "feedback") return;
	clearTimeout(run.timer);
	feedback(run.phase === "wait" ? null : trialValue(settings, run.shownAt, event.timeStamp));
}

function abort() {
	if (stage !== "run") return;
	stop();
	stage = "idle";
	say(`Прервано, не записано. ${READY}`);
}

function close() {
	stop();
	stage = "idle";
	screen.hidden = true;
	document.body.classList.remove("pvt-on");
	if (opensTest(location.search)) history.replaceState(null, "", location.pathname); // перезагрузка не откроет снова
}

async function open() {
	stop();
	stage = "idle";
	unsent = null;
	document.activeElement?.blur(); // кнопка за экраном не ловит пробел
	screen.hidden = false;
	document.body.classList.add("pvt-on");
	settings = null;
	say("Загружаю…");
	const mine = ++loads;
	try {
		const response = await fetch("/api/pvt");
		if (!response.ok) throw new Error(await response.text());
		const body = await response.json();
		if (mine !== loads || screen.hidden) return;
		settings = body;
		say(READY);
	} catch (error) {
		if (mine === loads && !screen.hidden) say(`Не удалось загрузить: ${error.message}`);
	}
}

function build() {
	screen = el("div", "pvt");
	screen.hidden = true;
	screen.setAttribute("role", "dialog");
	screen.setAttribute("aria-modal", "true");
	screen.setAttribute("aria-label", "Тест реакции");
	const cross = el("button", "pvt-x", "×");
	cross.type = "button";
	cross.tabIndex = -1; // фокус не уходит на крестик: пробел не закроет тест
	cross.setAttribute("aria-label", "Закрыть тест");
	cross.addEventListener("pointerdown", (event) => event.stopPropagation());
	cross.addEventListener("click", close);
	text = el("p", "pvt-t");
	text.setAttribute("aria-live", "polite");
	screen.append(cross, text);
	screen.addEventListener("pointerdown", (event) => {
		event.preventDefault();
		if (event.isPrimary && event.button === 0) press(event); // правая кнопка, второй палец — мимо
	});
	screen.addEventListener("contextmenu", (event) => event.preventDefault());
	document.body.append(screen);
}

// Пока экран теста открыт, пульт не перезагружает день по таймеру.
export const pvtBusy = () => Boolean(screen && !screen.hidden);

// Клавиши ловятся до обработчиков строк плана (capture): Tab не уводит фокус за экран.
function onKey(event) {
	if (screen.hidden) return;
	if (event.key === "Escape") {
		if (stage === "run") abort();
		else close();
		return;
	}
	if (event.key === "Tab") event.preventDefault();
	if (event.repeat || !answerKey(event)) return;
	event.preventDefault();
	event.stopPropagation();
	press(event);
}

export function setupPvt() {
	build();
	document.getElementById("pvt-btn").addEventListener("click", open);
	document.addEventListener("keydown", onKey, true);
	document.addEventListener("visibilitychange", () => {
		if (document.hidden) abort();
	});
	if (opensTest(location.search)) open();
}
