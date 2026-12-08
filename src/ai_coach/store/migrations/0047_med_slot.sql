-- Слот курса (П19): приём пищи (breakfast, snack, dinner) или рутина (morning, evening); NULL - без слота,
-- курс виден у каждого пункта еды, как до П19.
ALTER TABLE med_course ADD COLUMN slot TEXT
    CHECK (slot IS NULL OR slot IN ('breakfast', 'snack', 'dinner', 'morning', 'evening'));
