-- Recurring payments a person dismissed as not recurring: keyed on the recurrence's first
-- transaction id (`Recurrence.id`). No foreign key to `transactions` on purpose (like
-- `overrides`): uncommitting or re-importing a statement preserves the dismissal.
CREATE TABLE dismissed_recurrences (
    id           TEXT    PRIMARY KEY,
    owner_id     INTEGER NOT NULL REFERENCES owners (id),
    account      TEXT    NOT NULL,
    name         TEXT    NOT NULL,
    every        TEXT    NOT NULL CHECK (every IN ('monthly', 'yearly')),
    dismissed_at TEXT    NOT NULL
) STRICT;
