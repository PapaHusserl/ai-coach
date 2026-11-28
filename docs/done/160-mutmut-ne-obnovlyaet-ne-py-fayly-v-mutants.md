# 160. mutmut не обновляет не-py файлы в mutants/
status: done
priority: low
updated: 2026-11-28

`mutants/src/` держит старые копии не-Python файлов (`web/static/*.js` от 14.11): чистый прогон mutmut падает на
`tests/test_skills_help.py::test_pult_marks_scale_poles_match_wellbeing_topic` (9 ≠ 10), читающем
`marks-model.js`. Обход — `rsync -a --exclude='*.py' src/ mutants/src/` перед прогоном. Идея — шаг в
`make mutate` или `also_copy`. Находка — Н38 партия 1, 2026-11-21.

## Закрыто

Шаг Г3, 2026-11-28 — [plan-g3.md](../plan-g3.md).
