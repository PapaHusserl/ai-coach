// Пульт: экран теста реакции на весь экран (зовётся в браузере). Логика пробы — pvt-model.js.

import { el } from "./dom.js";
import { postJson } from "./post.js";
import { deviceOf, isOver, localStamp, opensTest, pauseMs, trialText, trialValue, wellbeingDay } from "./pvt-model.js";

const STIMULUS = "●●●  ЖМИ  ●●●";
const READY = "Касание или клавиша — старт. Жмите, как только появится ●●● ЖМИ ●●●. 3 минуты.";

let screen = null;
let text = null;
let settings = null;
let run = null; // идущий тест: {device, startedAt, started_at, trials, phase, shownAt, timer}
let saving = false; // идёт POST итога: нажатия не начинают новый тест
let loads = 0; // номер последнего GET настроек: ответ старого не применяется
const MODIFIERS = ["Shift", "Control", "Alt", "Meta", "Tab", "CapsLock"];

function say(line, stimulus = false) {
	text.textContent = line;
	text.classList.toggle("go", stimulus);
}

function stop() {
	if (run) clearTimeout(run.timer);
	run = null;
}

async function finish() {
	const payload = { trials: run.trials, device: run.device, started_at: run.started_at };
	stop();
	saving = true;
	say("Записываю…");
	const result = await postJson("/api/pvt", payload);
	saving = false;
	if (screen.hidden) return;
	say(result.ok ? `${JSON.parse(result.body).summary} — записано.` : result.text);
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
		requestAnimationFrame((frameAt) => {
			if (run?.phase === "shown") run.shownAt = frameAt; // от кадра, где стимул нарисован
		});
		run.timer = setTimeout(() => feedback(trialValue(settings, run.shownAt, null)), settings.no_response_ms);
	}, pauseMs(settings, Math.random()));
}

// Нажатие: первое — старт; в паузе — фальстарт; на стимуле — время реакции; на показе итога — мимо.
function press(event) {
	if (!settings || saving) return;
	if (!run) {
		const now = new Date();
		run = { device: deviceOf(event), startedAt: performance.now(), started_at: localStamp(now), trials: [] };
		trial();
		return;
	}
	if (run.phase === "feedback") return;
	clearTimeout(run.timer);
	feedback(run.phase === "wait" ? null : trialValue(settings, run.shownAt, event.timeStamp));
}

function abort() {
	if (!run) return;
	stop();
	say("Прервано, не записано.");
}

function close() {
	stop();
	screen.hidden = true;
	document.body.classList.remove("pvt-on");
}

async function open() {
	stop();
	document.activeElement?.blur(); // кнопка за экраном не ловит пробел
	screen.hidden = false;
	document.body.classList.add("pvt-on");
	settings = null;
	say("Загружаю…");
	const mine = ++loads;
	try {
		const response = await fetch(`/api/pvt?date=${wellbeingDay(new Date())}`);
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
	screen.setAttribute("aria-label", "Тест реакции");
	const cross = el("button", "pvt-x", "×");
	cross.type = "button";
	cross.setAttribute("aria-label", "Закрыть тест");
	cross.addEventListener("pointerdown", (event) => event.stopPropagation());
	cross.addEventListener("click", close);
	text = el("p", "pvt-t");
	text.setAttribute("aria-live", "polite");
	screen.append(cross, text);
	screen.addEventListener("pointerdown", (event) => {
		event.preventDefault();
		press(event);
	});
	document.body.append(screen);
}

// Пока экран теста открыт, пульт не перезагружает день по таймеру.
export const pvtBusy = () => Boolean(screen && !screen.hidden);

export function setupPvt() {
	build();
	document.getElementById("pvt-btn").addEventListener("click", open);
	document.addEventListener("keydown", (event) => {
		if (screen.hidden || event.repeat) return;
		if (event.key === "Escape") {
			if (run) abort();
			else close();
			return;
		}
		if (event.target.closest?.(".pvt-x")) return;
		if (event.metaKey || event.ctrlKey || event.altKey || MODIFIERS.includes(event.key)) return;
		event.preventDefault();
		press(event);
	});
	document.addEventListener("visibilitychange", () => {
		if (document.hidden) abort();
	});
	if (opensTest(location.search)) open();
}
