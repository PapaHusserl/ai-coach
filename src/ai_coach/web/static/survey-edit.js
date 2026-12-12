// Форма пункта тренера под строкой (П16г, Р14–Р17): «форма: <название>» или «+ форма»; тап — ряд
// форм с «Сохранить» и «Отмена»; у повтора — строка, что смена во все дни.
import { el } from "./dom.js";
import { postEvent } from "./event-form.js";
import { REPEAT_NOTE, surveyEditChoices, surveyEditable, surveyLabel, surveyPayload, surveyValue } from "./scale-model.js";

// Открытые ряды: id пункта → выбранное значение; перерисовка дня открывает ряд заново.
const editing = new Map();
// Ключ — пункт и его начало: у повтора id один на все дни, ряд не переезжает на другой день.
const keyOf = (row) => `${row.id}@${row.start_at}`;

export const surveyBusy = () => editing.size > 0 && document.querySelector(".survey-edit") !== null;

export function mountSurvey(item, row, forms, reload) {
	if (!surveyEditable(row)) return;
	const shown = el("div", row.survey ? "note tap-note" : "note tap-note add", surveyLabel(row, forms));
	shown.tabIndex = 0;
	shown.setAttribute("role", "button");
	const current = surveyValue(row);
	const key = keyOf(row);
	const open = (focus) => {
		if (!editing.has(key)) editing.set(key, current);
		const chips = el("div", "chips");
		const paint = () => {
			for (const button of chips.children) {
				button.setAttribute("aria-pressed", String(button.dataset.value === editing.get(key)));
			}
		};
		for (const choice of surveyEditChoices(row.kind, forms)) {
			const button = el("button", "", choice.label);
			button.type = "button";
			button.dataset.value = choice.value;
			button.addEventListener("click", () => {
				editing.set(key, choice.value);
				paint();
			});
			chips.append(button);
		}
		paint();
		const save = el("button", "", "Сохранить");
		const cancel = el("button", "", "Отмена");
		const error = el("p", "error");
		error.hidden = true;
		const box = el("div", "note survey-edit");
		box.append(chips);
		if (row.repeat != null) box.append(el("p", "hint", REPEAT_NOTE));
		box.append(save, cancel, error);
		const close = () => {
			editing.delete(key);
			box.replaceWith(shown);
		};
		cancel.addEventListener("click", close);
		box.addEventListener("keydown", (event) => {
			if (event.key === "Escape") close();
		});
		save.addEventListener("click", async () => {
			const value = editing.get(key);
			if (value === current) {
				close(); // без изменений — запроса нет
				return;
			}
			save.disabled = true;
			const reply = await postEvent(surveyPayload(row, value));
			save.disabled = false;
			error.textContent = reply.text;
			error.hidden = reply.text === "";
			if (!reply.ok) return;
			editing.delete(key);
			reload();
		});
		shown.replaceWith(box);
		if (focus) save.focus(); // при перерисовке фокус не отнимаем у заметки
	};
	shown.addEventListener("click", () => open(true));
	shown.addEventListener("keydown", (event) => {
		if (event.key !== "Enter" && event.key !== " ") return;
		event.preventDefault();
		open(true);
	});
	item.append(shown);
	if (editing.has(key)) open(false);
}
