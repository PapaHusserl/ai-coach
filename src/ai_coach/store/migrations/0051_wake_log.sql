-- П21г: время подъёма, строка на календарный день (от него напоминания о тесте реакции).
CREATE TABLE wake_log (
    date TEXT PRIMARY KEY,
    woke_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
