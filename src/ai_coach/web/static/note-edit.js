// Заметка пункта тренера под строкой: тап — поле с «Сохранить» и «Отмена» (П14 Р2);
// без заметки — «+ заметка». У повтора и встречи — только текст.
import { el } from "./dom.js";
import { postEvent } from "./event-form.js";
import { noteText } from "./pult-model.js";
import { MAX_NOTE, notePayload } from "./scale-model.js";

// Открытые поля правки: id пункта → набранный текст. Перерисовка дня открывает поле заново с этим
// текстом; таймер обновления ждёт, пока поле открыто.
const editing = new Map();

// Пункт ушёл со страницы (другой день) — поля нет, таймер не держим.
export const noteBusy = () => editing.size > 0 && document.querySelector(".note textarea") !== null;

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
		field.value = editing.get(row.id) ?? text;
		editing.set(row.id, field.value);
		field.addEventListener("input", () => editing.set(row.id, field.value));
		field.rows = 3;
		field.maxLength = MAX_NOTE;
		const save = el("button", "", "Сохранить");
		const cancel = el("button", "", "Отмена");
		const error = el("p", "error");
		error.hidden = true;
		const box = el("div", "note");
		box.append(field, save, cancel, error);
		const close = () => {
			editing.delete(row.id);
			box.replaceWith(shown);
		};
		cancel.addEventListener("click", close);
		field.addEventListener("keydown", (event) => {
			if (event.key === "Escape") close();
		});
		save.addEventListener("click", async () => {
			if (field.value.trim() === text.trim()) {
				close(); // без изменений — запроса нет
				return;
			}
			save.disabled = true;
			const reply = await postEvent(notePayload(row, field.value));
			save.disabled = false;
			error.textContent = reply.text;
			error.hidden = reply.text === "";
			if (!reply.ok) return;
			editing.delete(row.id);
			reload();
		});
		shown.replaceWith(box);
		field.focus();
	};
	shown.addEventListener("click", open);
	shown.addEventListener("keydown", (event) => {
		if (event.key !== "Enter" && event.key !== " ") return;
		event.preventDefault();
		open();
	});
	item.append(shown);
	if (editing.has(row.id)) open();
}
