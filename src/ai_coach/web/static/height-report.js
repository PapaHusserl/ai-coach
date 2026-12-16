// Компактный вид (?view=now) сообщает главной Джарвиса свою высоту: рамка там с другого источника
// и сама высоту не знает (Джарвис, docs/plan-sh31.md «124 — правка по приёмке», Р22).

export const HEIGHT_TYPE = "pult-height";

// root — элемент, чью высоту меряем; post(message) — отправка родителю; Observer — ResizeObserver.
// Шлёт высоту сразу и при каждом её изменении (одну и ту же — один раз).
export function watchHeight(root, post, Observer) {
	let last = -1;
	const send = () => {
		const height = Math.ceil(root.scrollHeight);
		if (height === last) return;
		last = height;
		post({ type: HEIGHT_TYPE, height });
	};
	send();
	new Observer(send).observe(root);
}
