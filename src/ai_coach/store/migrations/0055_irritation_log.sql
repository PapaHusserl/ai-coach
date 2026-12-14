-- Н57в: раздражение 0-10 до и после практики - у привычки (habit_id) или у пункта календаря
-- (event_id), ровно одно из двух; practice_id - практика, к которой относится замер. Один замер
-- на привычку или пункт за день: повтор заменяет.
CREATE TABLE irritation_log (
    id INTEGER PRIMARY KEY,
    date TEXT NOT NULL,
    logged_at TEXT NOT NULL,
    before_score INTEGER NOT NULL CHECK (before_score BETWEEN 0 AND 10),
    after_score INTEGER NOT NULL CHECK (after_score BETWEEN 0 AND 10),
    habit_id INTEGER,
    event_id INTEGER,
    practice_id INTEGER,
    CHECK ((habit_id IS NULL) <> (event_id IS NULL))
);
CREATE UNIQUE INDEX irritation_log_habit_day ON irritation_log (date, habit_id)
    WHERE habit_id IS NOT NULL;
CREATE UNIQUE INDEX irritation_log_event_day ON irritation_log (date, event_id)
    WHERE event_id IS NOT NULL;
