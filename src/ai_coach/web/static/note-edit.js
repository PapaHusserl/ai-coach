// Заметка пункта тренера под строкой: тап — поле с «Сохранить» и «Отмена» (П14 Р2);
// без заметки — «+ заметка». У повтора и встречи — только текст.
import { el } from "./dom.js";
import { postEvent } from "./event-form.js";
import { noteText } from "./pult-model.js";
import { MAX_NOTE, notePayload } from "./scale-model.js";

const editing = new Set(); // открытые поля правки: перерисовка дня их не сносит

export const noteBusy = () => [...editing].some((box) => box.isConnected);

export function mountNote(item, row, reload) {
	const text = noteText(row);
	if (notePayload(row, "") === null) {
		if (text) item.append(el("div", "note", text));
		return;
	}
	const shown = el("div", text ? "note tap-note" : "note tap-note add", text || "+ заметка");
	shown.tabIndex = 0;
	shown.setAttribute("role", "button");
	const open = () => {
		const field = el("textarea", "wide");
		field.value = text;
		field.rows = 3;
		field.maxLength = MAX_NOTE;
		const save = el("button", "", "Сохранить");
		const cancel = el("button", "", "Отмена");
		const error = el("p", "error");
		error.hidden = true;
		const box = el("div", "note");
		box.append(field, save, cancel, error);
		const close = () => {
			editing.delete(box);
			box.replaceWith(shown);
		};
		cancel.addEventListener("click", close);
		field.addEventListener("keydown", (event) => {
			if (event.key === "Escape") close();
		});
		save.addEventListener("click", async () => {
			save.disabled = true;
			const reply = await postEvent(notePayload(row, field.value));
			save.disabled = false;
			error.textContent = reply.text;
			error.hidden = reply.text === "";
			if (!reply.ok) return;
			editing.delete(box);
			reload();
		});
		shown.replaceWith(box);
		editing.add(box);
		field.focus();
	};
	shown.addEventListener("click", open);
	shown.addEventListener("keydown", (event) => {
		if (event.key !== "Enter" && event.key !== " ") return;
		event.preventDefault();
		open();
	});
	item.append(shown);
}
