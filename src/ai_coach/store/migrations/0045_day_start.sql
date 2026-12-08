-- Старт дня: время первого за день синка Garmin в тренере (Н55). От него плывёт план дня до ужина;
-- строка на день одна, повторный синк её не меняет.
CREATE TABLE day_start (
    date TEXT PRIMARY KEY,
    started_at TEXT NOT NULL
);
