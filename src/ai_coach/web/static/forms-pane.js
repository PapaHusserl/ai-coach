// Пульт: блок «Формы» во вкладке «Состояние» — список своих форм и «Снять» (П16е, зовётся в браузере).

import { el } from "./dom.js";
import { archivePayload, CONFIRM_TEXT, EMPTY_TEXT, fieldsLine, sortForms } from "./forms-model.js";
import { postJson } from "./post.js";
import { toast } from "./toast.js";

const GONE_TEXT = "Такой активной формы нет";
let confirming = 0;
let seq = 0;
let changed = () => {};

// Таймер пульта не перерисовывает блок, пока открыто «Снять?».
export function formsBusy() {
	return confirming > 0;
}

// Что перезагрузить после снятия: выбор форм под пунктами берётся из дня.
export function setFormsChanged(fn) {
	changed = fn;
}

function confirmRow(item, form, onArchived) {
	const row = el("div", "form-confirm");
	confirming += 1;
	const close = () => {
		confirming -= 1;
		delete item.dataset.confirm;
		row.remove();
	};
	const yes = el("button", "", "Да, снять");
	const no = el("button", "", "Отмена");
	yes.type = "button";
	no.type = "button";
	no.addEventListener("click", close);
	yes.addEventListener("click", async () => {
		yes.disabled = true;
		const result = await postJson("/api/form", archivePayload(form.name));
		const gone = !result.ok && result.text === GONE_TEXT;
		if (!result.ok && !gone) {
			yes.disabled = false;
			toast(result.text);
			return;
		}
		toast(gone ? result.text : "Снято");
		seq += 1;
		close();
		onArchived(item);
		changed();
	});
	row.append(el("span", "", CONFIRM_TEXT), yes, no);
	return row;
}

function formItem(form, onArchived) {
	const item = el("li", "form-item");
	const remove = el("button", "form-remove", "Снять");
	remove.type = "button";
	remove.addEventListener("click", () => {
		if (item.dataset.confirm) return;
		item.dataset.confirm = "1";
		item.append(confirmRow(item, form, onArchived));
	});
	const head = el("div", "form-head");
	head.append(el("span", "form-title", form.title), remove);
	item.append(head, el("div", "form-fields", fieldsLine(form.fields)));
	return item;
}

function render(box, forms) {
	confirming = 0;
	if (forms.length === 0) {
		box.replaceChildren(el("p", "empty", EMPTY_TEXT));
		return;
	}
	const list = el("ul", "form-list");
	const onArchived = (item) => {
		item.remove();
		if (list.children.length === 0) box.replaceChildren(el("p", "empty", EMPTY_TEXT));
	};
	list.append(...sortForms(forms).map((form) => formItem(form, onArchived)));
	box.replaceChildren(list);
}

export async function mountForms(box) {
	const mine = ++seq;
	try {
		const response = await fetch("/api/forms");
		if (!response.ok) throw new Error((await response.text()).trim() || `код ${response.status}`);
		const forms = (await response.json()).forms;
		if (mine === seq) render(box, forms);
	} catch (error) {
		if (mine !== seq) return;
		confirming = 0;
		box.replaceChildren(el("p", "error", `Не удалось загрузить: ${error.message}`));
	}
}
