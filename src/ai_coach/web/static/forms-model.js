// Пульт: блок «Формы» во вкладке «Состояние» — чистая модель (П16е, Р22–Р24).

export const EMPTY_TEXT = "Форм пока нет";
export const CONFIRM_TEXT = "Снять? События и ответы с этой формой останутся";

const TYPE_WORDS = {
	number: "число",
	scale: "шкала",
	yesno: "да/нет",
	choice: "выбор",
	multi: "несколько из списка",
};

// Номер своей формы my<N>: при равной секунде создания новее тот, у кого номер больше.
function number(form) {
	return Number(String(form.name).slice(2)) || 0;
}

export function sortForms(forms) {
	return [...forms].sort(
		(a, b) => String(b.created_at).localeCompare(String(a.created_at)) || number(b) - number(a),
	);
}

function fieldWord(field) {
	const word = TYPE_WORDS[field.type] ?? field.type;
	return field.type === "number" && field.unit ? `${word}, ${field.unit}` : word;
}

export function fieldsLine(fields) {
	return fields.map((field) => `${field.label} — ${fieldWord(field)}`).join("; ");
}

export function archivePayload(name) {
	return { action: "archive", name };
}
