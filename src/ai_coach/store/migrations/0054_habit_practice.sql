-- Н57б: привычка связана с практикой справочника; без внешнего ключа, как coach_events.practice_id -
-- живость практики проверяет код. Старые привычки - NULL.
ALTER TABLE habit ADD COLUMN practice_id INTEGER;
