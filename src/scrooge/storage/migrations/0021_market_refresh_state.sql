-- Single-row persisted status of the last market-data refresh attempt across CLI, Docker, and web.
CREATE TABLE market_refresh_state (
    id                INTEGER PRIMARY KEY CHECK (id = 1),
    last_checked_at   TEXT,
    last_succeeded_at TEXT,
    last_error        TEXT,
    last_closes       INTEGER NOT NULL DEFAULT 0,
    last_rates        INTEGER NOT NULL DEFAULT 0,
    last_splits       INTEGER NOT NULL DEFAULT 0,
    last_dividends    INTEGER NOT NULL DEFAULT 0
) STRICT;
