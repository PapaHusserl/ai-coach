# 233. Пульт: iOS зумит поля на iPad и в альбоме
status: done
priority: low
updated: 2026-12-07

Поля «Пульта» получают 16 px только под `@media (max-width: 520px)` (`src/ai_coach/web/static/pult.css:975,
994–998`); на iPad и в альбоме — 14 px, iOS увеличивает страницу при фокусе. Нужно то же, что в Джарвисе Ш33:
`@media (pointer: coarse) { input, select, textarea { font-size: max(16px, 1em) !important; } }` без условия
ширины. Источник — Джарвис, docs/plan-sh33.md, ОВ 5 (решение Влада 2026-12-03).

## Закрыто

Шаг П18, 2026-12-07 — [plan-p18.md](../plan-p18.md).
