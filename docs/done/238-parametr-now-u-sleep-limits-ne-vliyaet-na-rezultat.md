# 238. Параметр `now` у `sleep_limits` не влияет на результат

status: done
priority: low
updated: 2026-12-17

Побочная находка мамы в П2 Г5 (docs/plan-g5.md, мутант `create_day_plan_135`, принят равносильным): `now` в
`agenda/sleep_limits.py::sleep_limits` уходит только в `sleep_report` и даёт там одно поле `awake_h`, которое
`sleep_limits` не читает. Убрать параметр: сигнатура, вызов в `agenda/day_plan.py::create_day_plan`, 16 вызовов в
`tests/test_agenda_day_plan.py`. Поведение не меняется. После правки — `make mutate` по `sleep_limits` и
`create_day_plan`: номера мутантов сдвинутся, равносильные по этим функциям сверить заново.

## Закрыто

Шаг Н70, 2026-12-17 — [plan-n70.md](../plan-n70.md).
