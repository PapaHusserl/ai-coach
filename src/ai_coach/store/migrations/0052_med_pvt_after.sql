-- Метка курса (П21д): замерять реакцию через N минут после приёма; NULL - не замерять.
ALTER TABLE med_course ADD COLUMN pvt_after_min INTEGER
    CHECK (pvt_after_min IS NULL OR pvt_after_min BETWEEN 1 AND 720);
