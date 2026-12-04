-- User-supplied manual cost basis overrides per held position (account + instrument).
-- Used when FIFO trade lots cannot determine cost (opening holdings before imported history,
-- typed positions, unpriced in-kind transfers) or when the user supplies a corrected basis.
CREATE TABLE position_costs (
    account_id    INTEGER NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
    instrument_id INTEGER NOT NULL REFERENCES instruments (id),
    cost_nano     INTEGER NOT NULL,
    currency      TEXT    NOT NULL REFERENCES currencies (code),
    date          TEXT    CHECK (date IS NULL OR date IS date(date)),
    note          TEXT    NOT NULL DEFAULT '',
    updated_at    TEXT    NOT NULL,
    PRIMARY KEY (account_id, instrument_id)
) STRICT;
