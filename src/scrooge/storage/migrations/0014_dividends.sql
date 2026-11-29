CREATE TABLE dividends (
    instrument_id INTEGER NOT NULL REFERENCES instruments (id),
    date          TEXT    NOT NULL CHECK (date IS date(date)),
    amount        TEXT    NOT NULL,
    PRIMARY KEY (instrument_id, date)
) STRICT;
