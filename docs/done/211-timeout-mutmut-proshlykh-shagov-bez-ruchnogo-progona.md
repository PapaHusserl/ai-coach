# 211. timeout mutmut прошлых шагов без ручного прогона
status: done
priority: medium
updated: 2026-12-05

Г3 П3 (docs/plan-g3.md, «Побочные находки» п. 6): статус timeout у mutmut скрывает выживших — пять timeout
`forms.py` оказались дырами в тестах. Под сомнением timeout прошлых шагов, принятые без ручного прогона в
`mutants/` (plan-p7.md, plan-n49.md).

## Закрыто

Шаг Г5, 2026-12-05 — [plan-g5.md](../plan-g5.md).
