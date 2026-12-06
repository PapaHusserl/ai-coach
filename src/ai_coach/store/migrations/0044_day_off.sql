-- Отпуск: периоды дней без работы (даты включительно). План дня в будни такого периода не ставит инбокс
-- и фокус. Периоды не пересекаются - держит store/day_off.py; снятие - удаление строки.
CREATE TABLE day_off (
    id INTEGER PRIMARY KEY,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (start_date <= end_date)
);
CREATE INDEX day_off_end ON day_off (end_date);
