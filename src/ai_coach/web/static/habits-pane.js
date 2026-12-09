// Пульт: карточка «Привычки» вкладки «План» (Н56.5, Р5, Р6), только DOM. Тесты — tests/web/habits.test.mjs.
import { el } from "./dom.js";
import { postJson } from "./post.js";
import { toast } from "./toast.js";

// POST /api/habit: записано — reload() перечитывает день, иначе текст отказа во всплывашке.
export async function postHabit(body, reload) {
	const result = await postJson("/api/habit", body);
	if (result.ok) await reload();
	else toast(result.text);
}

const mark = (done) => (done === null || done === undefined ? "—" : done ? "да" : "нет");

// Строки живых: «Имя · да / нет / —[ · число единица]», число без «.0».
export function habitRows(habits) {
	return habits.active.map((habit) => {
		const parts = [habit.name, mark(habit.done)];
		if (habit.done && habit.amount !== null && habit.amount !== undefined) {
			parts.push(`${Number(habit.amount)} ${habit.unit ?? ""}`.trim());
		}
		return { habit, text: parts.join(" · ") };
	});
}

function action(text, onClick, picked = null) {
	const node = el("button", picked ? "link picked" : "link", text);
	node.type = "button";
	if (picked !== null) node.setAttribute("aria-pressed", String(picked));
	node.addEventListener("click", onClick);
	return node;
}

function activeRow(habit, text, day, send) {
	const row = el("div", "habit-row");
	row.append(el("span", "habit-name", text));
	if (!send) return row;
	const base = { habit_id: habit.id, action: "mark", date: day };
	const done = habit.done === null || habit.done === undefined ? null : Number(habit.done); // П23, Р3
	const acts = el("div", "habit-act");
	if (habit.unit) {
		const input = el("input", "habit-amount");
		input.type = "number";
		input.step = "any";
		input.min = "0";
		if (done === 1 && habit.amount !== null && habit.amount !== undefined) input.value = String(Number(habit.amount));
		acts.append(input, el("span", "habit-unit", habit.unit));
		acts.append(
			action("да", () => {
				const body = { ...base, done: 1 };
				if (String(input.value).trim() !== "") body.amount = Number(input.value);
				send(body);
			}, done === 1),
		);
	} else acts.append(action("да", () => send({ ...base, done: 1 }), done === 1));
	acts.append(action("нет", () => send({ ...base, done: 0 }), done === 0));
	if (done !== null) {
		acts.append(action("снять", () => send({ habit_id: habit.id, action: "unmark", date: day })));
	}
	row.append(acts);
	return row;
}

// Карточка: живые и черновики тренера; handlers {reload} или null (будущий день — строки текстом).
// Нет ни живых, ни черновиков — null.
export function habitsBlock(habits, day, handlers) {
	if (!habits.active.length && !habits.drafts.length) return null;
	const send = handlers ? (body) => postHabit(body, handlers.reload) : null;
	const block = el("div", "habits");
	block.append(el("h2", "", "Привычки"));
	for (const { habit, text } of habitRows(habits)) block.append(activeRow(habit, text, day, send));
	if (habits.drafts.length) {
		block.append(el("p", "bar-label", "Предлагает тренер:"));
		for (const draft of habits.drafts) {
			const row = el("div", "habit-row");
			row.append(el("span", "habit-name", draft.unit ? `${draft.name} · ${draft.unit}` : draft.name));
			if (send) {
				const acts = el("div", "habit-act");
				acts.append(
					action("принять", () => send({ habit_id: draft.id, action: "accept" })),
					action("отклонить", () => send({ habit_id: draft.id, action: "reject" })),
				);
				row.append(acts);
			}
			block.append(row);
		}
	}
	return block;
}
