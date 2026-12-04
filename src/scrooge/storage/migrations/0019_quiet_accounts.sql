-- A quiet account: one used now and then, not every month (a second currency, a savings pot).
-- Its statements are not expected month by month, so it is behind only after `months.QUIET`
-- days, and the day every statement is in is not held back by it (`months.monthly`).
ALTER TABLE accounts ADD COLUMN quiet INTEGER NOT NULL DEFAULT 0 CHECK (quiet IN (0, 1));
