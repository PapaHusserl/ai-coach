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

// --- Конструктор (П16ж, Р25–Р27): черновик, первая причина «нельзя создать», тело запроса. ---

// Пределы — как у тренера (agenda/forms.py); равенство держит tests/test_web_forms_limits.py.
export const FORM_LIMITS = {
	title: 24,
	label: 40,
	pole: 24,
	unit: 8,
	option: 24,
	fields: 8,
	optionsMin: 2,
	optionsMax: 6,
	multiMax: 8,
};
export const FIELD_TYPES = ["number", "scale", "yesno", "choice", "multi"];
export const TYPE_LABELS = TYPE_WORDS;
const L = FORM_LIMITS;

export function newField() {
	return { type: "number", label: "", required: false, unit: "", min: "", max: "", low: "", high: "", options: ["", ""] };
}

// Пробелы по краям — как str.strip() Python (у JS trim() другой набор: \x1c–\x1f, \x85, \ufeff).
const SPACE = "[\\t\\n\\v\\f\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]";
const EDGES = new RegExp(`^${SPACE}+|${SPACE}+$`, "g");
const clean = (text) => String(text ?? "").replace(EDGES, "");
// Длина — в знаках, как len() в Python (эмодзи — один знак, не два).
const size = (text) => [...clean(text)].length;
const fits = (text, limit) => size(text) >= 1 && size(text) <= limit;

export function optionsMost(type) {
	return type === "multi" ? L.multiMax : L.optionsMax;
}

function optionsProblem(field) {
	const most = optionsMost(field.type);
	const options = field.options ?? [];
	if (options.length < L.optionsMin || options.length > most) return `вариантов от ${L.optionsMin} до ${most}`;
	if (!options.every((option) => fits(option, L.option))) return `вариант — от 1 до ${L.option} знаков`;
	if (new Set(options.map(clean)).size < options.length) return "варианты не должны повторяться";
	return null;
}

// Граница из input: пусто — нет границы, иначе число (NaN — не число).
function bound(text) {
	return clean(text) === "" ? null : Number(clean(text));
}

function numberProblem(field) {
	const low = bound(field.min);
	const high = bound(field.max);
	if ([low, high].some((value) => value !== null && !Number.isFinite(value))) return "границы — числа";
	if (low !== null && high !== null && low > high) return "нижняя граница больше верхней";
	if (clean(field.unit) !== "" && !fits(field.unit, L.unit)) return `единица — от 1 до ${L.unit} знаков`;
	return null;
}

function fieldProblem(field) {
	if (!fits(field.label, L.label)) return `подпись — от 1 до ${L.label} знаков`;
	if (field.type === "scale" && !(fits(field.low, L.pole) && fits(field.high, L.pole))) {
		return `у шкалы оба полюса — от 1 до ${L.pole} знаков`;
	}
	if (field.type === "choice" || field.type === "multi") return optionsProblem(field);
	return field.type === "number" ? numberProblem(field) : null;
}

// Первая причина словами сервера (form_edit.py) или null — черновик годен.
export function draftProblem(draft) {
	if (!fits(draft.title, L.title)) return `Название формы — от 1 до ${L.title} знаков.`;
	const fields = draft.fields ?? [];
	if (fields.length < 1 || fields.length > L.fields) return `В форме от 1 до ${L.fields} полей.`;
	for (const [index, field] of fields.entries()) {
		const problem = fieldProblem(field);
		if (problem) return `Поле ${index + 1}: ${problem}.`;
	}
	return null;
}

function fieldPayload(field) {
	const out = { type: field.type, label: clean(field.label), required: Boolean(field.required) };
	if (field.type === "scale") Object.assign(out, { low: clean(field.low), high: clean(field.high) });
	if (field.type === "choice" || field.type === "multi") out.options = field.options.map(clean);
	if (field.type === "number") {
		if (clean(field.unit) !== "") out.unit = clean(field.unit);
		if (bound(field.min) !== null) out.min = bound(field.min);
		if (bound(field.max) !== null) out.max = bound(field.max);
	}
	return out;
}

export function createPayload(draft) {
	return { action: "create", title: clean(draft.title), fields: draft.fields.map(fieldPayload) };
}
