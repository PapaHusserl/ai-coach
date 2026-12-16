import test from "node:test";
import assert from "node:assert/strict";
import { HEIGHT_TYPE, watchHeight } from "../../src/ai_coach/web/static/height-report.js";

function fakeObserver() {
	const seen = { callback: null, target: null };
	class Observer {
		constructor(callback) {
			seen.callback = callback;
		}
		observe(target) {
			seen.target = target;
		}
	}
	return { Observer, seen };
}

test("watchHeight: высота уходит сразу, тип pult-height, дробная — вверх", () => {
	const root = { scrollHeight: 259.2 };
	const sent = [];
	const { Observer, seen } = fakeObserver();
	watchHeight(root, (m) => sent.push(m), Observer);
	assert.equal(HEIGHT_TYPE, "pult-height");
	assert.deepEqual(sent, [{ type: "pult-height", height: 260 }]);
	assert.equal(seen.target, root);
});

test("watchHeight: изменение высоты — новое сообщение, та же высота — нет", () => {
	const root = { scrollHeight: 300 };
	const sent = [];
	const { Observer, seen } = fakeObserver();
	watchHeight(root, (m) => sent.push(m), Observer);
	seen.callback();
	root.scrollHeight = 420;
	seen.callback();
	assert.deepEqual(
		sent.map((m) => m.height),
		[300, 420],
	);
});
