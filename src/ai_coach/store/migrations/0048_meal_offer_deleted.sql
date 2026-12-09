-- Варианты блюд не удаляются физически: при замене и отмене ставится deleted_at, запись еды
-- (food_log.offer_id) по-прежнему находит свой вариант.
ALTER TABLE meal_offer ADD COLUMN deleted_at TEXT;
