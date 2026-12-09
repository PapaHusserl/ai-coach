// Пульт: варианты блюд в окне еды, только DOM (зовётся в браузере). Строки таблицы — marks-model.js.
import { el } from "./dom.js";
import { offerRows } from "./marks-model.js";
import { table } from "./training-pane.js";

const HEAD = ["Что", "Сколько", "Ккал", "Б", "Ж", "У"];

// Блок вариантов: вкладки «Вариант N» (если их больше одного), таблица выбранного, «Съел вариант N».
// picked — номер выбранного варианта; onPick(index) — выбрать другой; onTake(offer) — съел (null — кнопки нет).
export function offersBlock(meal, picked, onPick, onTake) {
	const offers = meal.offers;
	if (!offers.length) {
		const done = eatenLabel(meal); // варианты сняты, а записанный остался (аудит П23)
		return done ? [el("p", "eaten", done)] : [];
	}
	const offer = offers[picked];
	const nodes = [];
	if (offers.length > 1) {
		const tabs = el("div", "mtabs");
		for (const [index] of offers.entries()) {
			const button = el("button", "", `Вариант ${index + 1}`);
			button.type = "button";
			button.setAttribute("aria-selected", String(index === picked));
			button.addEventListener("click", () => onPick(index));
			tabs.append(button);
		}
		nodes.push(tabs);
	}
	const { rows, foot } = offerRows(offer, meal.remaining);
	nodes.push(table(HEAD, rows, offer.name, foot));
	const done = eatenLabel(meal);
	if (done) {
		nodes.push(el("p", "eaten", done)); // один вариант на пункт (П23, Р1, Р2)
		return nodes;
	}
	if (!onTake) return nodes; // у будущего пункта «Съел» нет
	const take = el("button", "save", offers.length > 1 ? `Съел вариант ${picked + 1}` : "Съел это");
	take.type = "button";
	take.addEventListener("click", () => {
		take.disabled = true; // второй клик до перерисовки не шлёт запрос
		Promise.resolve(onTake(offer))
			.catch(() => {}) // текст отказа показывает send; здесь только вернуть кнопку
			.finally(() => {
				take.disabled = false; // отказ сервера: кнопка снова доступна, успех перерисует окно
			});
	});
	nodes.push(take);
	return nodes;
}

// Записанный вариант пункта: «Съедено: вариант N» или по имени из записи, если варианта уже нет в списке.
export function eatenLabel(meal) {
	const food = (meal.food ?? []).find((row) => row.offer_id !== null && row.offer_id !== undefined);
	if (!food) return null;
	const index = meal.offers.findIndex((offer) => offer.id === food.offer_id);
	return index >= 0 ? `Съедено: вариант ${index + 1}` : `Съедено: ${food.text.slice(0, food.text.lastIndexOf(": ") >>> 0)}`;
}
