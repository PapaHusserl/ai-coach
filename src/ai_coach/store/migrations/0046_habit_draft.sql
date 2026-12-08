-- Привычка черновиком от тренера (Н56): status active (по умолчанию), draft - предложена тренером, rejected -
-- отклонена (вместе с deleted_at, имя свободно). Очередь решений знает kind = 'habit'; SQLite не умеет менять
-- CHECK, поэтому decision_log пересоздаётся (как 0043), строки переносятся как есть.
ALTER TABLE habit ADD COLUMN status TEXT NOT NULL DEFAULT 'active'
    CHECK (status IN ('active', 'draft', 'rejected'));

CREATE TABLE decision_log_new (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL CHECK (length(trim(text)) > 0),
    kind TEXT NOT NULL DEFAULT 'text' CHECK (kind IN ('text', 'workout', 'phase', 'habit')),
    ref_id INTEGER,
    target_date TEXT,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'yes', 'no', 'dropped')),
    decided_at TEXT,
    result TEXT CHECK (result IS NULL OR (result IN ('kept', 'missed') AND status = 'yes')),
    result_at TEXT,
    CHECK ((kind = 'text') = (ref_id IS NULL))
);
INSERT INTO decision_log_new
    (id, text, kind, ref_id, target_date, created_at, status, decided_at, result, result_at)
    SELECT id, text, kind, ref_id, target_date, created_at, status, decided_at, result, result_at
    FROM decision_log;
DROP TABLE decision_log;
ALTER TABLE decision_log_new RENAME TO decision_log;
CREATE UNIQUE INDEX decision_log_object ON decision_log (kind, ref_id) WHERE ref_id IS NOT NULL;
CREATE INDEX decision_log_status ON decision_log (status);
