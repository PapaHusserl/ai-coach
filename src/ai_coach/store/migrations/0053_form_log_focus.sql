-- П15: ответ формы с тройкой шкал фокуса - запись журнала фокуса; старые строки - NULL.
ALTER TABLE form_log ADD COLUMN focus_id INTEGER REFERENCES focus_log (id);
