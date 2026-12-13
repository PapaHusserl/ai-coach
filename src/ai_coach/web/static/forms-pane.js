// Пульт: блок «Формы» во вкладке «Состояние» — список своих форм и «Снять» (П16е, зовётся в браузере).

import { el } from "./dom.js";
import { builderBusy, openBuilder } from "./form-builder.js";
import { archivePayload, CONFIRM_TEXT, EMPTY_TEXT, fieldsLine, sortForms } from "./forms-model.js";
import { postJson } from "./post.js";
import { toast } from "./toast.js";

// Текст отказа сервера (form_edit.py, archive): форму уже сняли в другом месте.
const GONE_TEXT = "Такой активной формы нет";
let seq = 0;
// Текущая отрисовка: блок, открытое подтверждение, снимок списка (без перерисовки, если не изменился).
let shown = { box: null, open: null, snapshot: null };
let changed = () => {};

// Таймер пульта не перерисовывает блок, пока на видимой вкладке открыто «Снять?» или конструктор.
export function formsBusy() {
	if (!shown.open && !builderBusy()) return false;
	return !shown.box?.closest?.("[data-panel]")?.hidden;
}

// Что перезагрузить после снятия: выбор форм под пунктами берётся из дня.
export function setFormsChanged(fn) {
	changed = fn;
}

function confirmRow(view, item, form) {
	const row = el("div", "form-confirm");
	const yes = el("button", "", "Да, снять");
	const no = el("button", "", "Отмена");
	yes.type = "button";
	no.type = "button";
	const close = () => {
		row.remove();
		delete item.dataset.confirm;
		if (view.open === row) view.open = null;
	};
	no.addEventListener("click", close);
	yes.addEventListener("click", async () => {
		yes.disabled = true;
		no.disabled = true;
		const result = await postJson("/api/form", archivePayload(form.name));
		const gone = !result.ok && result.text === GONE_TEXT;
		if (!result.ok && !gone) {
			yes.disabled = false;
			no.disabled = false;
			toast(result.text);
			return;
		}
		toast(gone ? result.text : "Снято");
		seq += 1;
		close();
		if (view === shown) view.remove(item);
		changed();
	});
	row.append(el("span", "", CONFIRM_TEXT), yes, no);
	view.open = row;
	return row;
}

function formItem(view, form) {
	const item = el("li", "form-item");
	const remove = el("button", "form-remove", "Снять");
	remove.type = "button";
	remove.addEventListener("click", () => {
		if (item.dataset.confirm) return;
		item.dataset.confirm = "1";
		item.append(confirmRow(view, item, form));
	});
	const head = el("div", "form-head");
	head.append(el("span", "form-title", form.title), remove);
	item.append(head, el("div", "form-fields", fieldsLine(form.fields)));
	return item;
}

// «Новая форма» над списком: конструктор встаёт в слот между кнопкой и списком (Р26: после «Создать» — список).
function head(box, slot) {
	const button = el("button", "form-new", "Новая форма");
	button.type = "button";
	button.addEventListener("click", () => {
		if (builderBusy()) return;
		button.hidden = true;
		const done = () => {
			button.hidden = false;
			slot.replaceChildren();
		};
		openBuilder(slot, {
			onCancel: done,
			onCreated: async () => {
				done();
				await mountForms(box);
				changed();
			},
		});
	});
	return button;
}

// Кнопка и слот конструктора переживают перерисовку блока: открытый черновик не теряется
// при снятии другой формы, смене дня или ошибке загрузки списка.
let header = { box: null, top: null, slot: null };

function headerOf(box) {
	if (header.box !== box) {
		const slot = el("div", "form-slot");
		header = { box, top: head(box, slot), slot };
	}
	return header;
}

function render(box, forms, snapshot) {
	const view = { box, open: null, snapshot, remove: () => {} };
	shown = view;
	const { top, slot } = headerOf(box);
	const empty = () => box.replaceChildren(top, slot, el("p", "empty", EMPTY_TEXT));
	if (forms.length === 0) {
		empty();
		return;
	}
	const list = el("ul", "form-list");
	view.remove = (item) => {
		item.remove();
		view.snapshot = null;
		if (list.children.length === 0) empty();
	};
	list.append(...sortForms(forms).map((form) => formItem(view, form)));
	box.replaceChildren(top, slot, list);
}

export async function mountForms(box) {
	const mine = ++seq;
	try {
		const response = await fetch("/api/forms");
		if (!response.ok) throw new Error((await response.text()).trim() || `код ${response.status}`);
		const forms = (await response.json()).forms;
		if (mine !== seq) return;
		const snapshot = JSON.stringify(forms);
		if (shown.box === box && shown.snapshot === snapshot) return;
		render(box, forms, snapshot);
	} catch (error) {
		if (mine !== seq) return;
		shown = { box, open: null, snapshot: null };
		const failed = el("p", "error", `Не удалось загрузить: ${error.message}`);
		if (builderBusy() && header.box === box) box.replaceChildren(header.top, header.slot, failed);
		else box.replaceChildren(failed);
	}
}
