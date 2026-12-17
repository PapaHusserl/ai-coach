# 253. get_deviations пуст при низкой готовности и HRV вне коридора
status: done
priority: medium
updated: 2026-12-18

Отчёт тренера 10. В день с низкой готовностью, HRV ниже коридора и пульсом покоя выше коридора `get_deviations`
вернул пустой список, хотя сигналы `corridor_out` и `recovery_drop` были. Нужно: строки readiness и HRV в отклонениях.

## Закрыто

Шаг Н71, 2026-12-18 — [plan-n71.md](../plan-n71.md).
