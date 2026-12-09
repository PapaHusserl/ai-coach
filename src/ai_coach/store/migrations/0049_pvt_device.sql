-- П21а: устройство теста реакции (цифры сравнимы только внутри одного) и связь с приёмом лекарства.
ALTER TABLE pvt_log ADD COLUMN device TEXT NOT NULL DEFAULT 'terminal'
    CHECK (device IN ('terminal', 'phone', 'browser'));
ALTER TABLE pvt_log ADD COLUMN intake_id INTEGER REFERENCES intake_log (id);
CREATE INDEX pvt_log_intake ON pvt_log (intake_id);
