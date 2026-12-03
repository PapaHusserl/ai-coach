# 138. UNBALANCED выше коридора — не повод облегчать план
status: done
priority: low
updated: 2026-12-03

Garmin ставит UNBALANCED и при HRV выше коридора; код стороны не различает, хотя `list_hrv_corridor`
(`store/garmin_data.py:76`) отдаёт обе границы. Серия «выше» не должна облегчать план. Находка папы
в docs/plan-n33.md, «Побочные находки» п. 1.

## Закрыто

Шаг Н54, 2026-12-03 — [plan-n54.md](../plan-n54.md).
