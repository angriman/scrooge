"""Scrooge database, migration 0016: option contracts as first-class instruments.

Options were previously excluded from `instruments` and holdings derivations. This migration
rebuilds `instruments` to allow `type = 'option'` alongside structured contract metadata
(`underlying`, `expiry`, `strike`, `put_call`, `multiplier`), recreates `committed_closes`
(which reads `instruments`), and records `position_effect` (`''`, `'open'`, `'close'`) on
`trades` so intraday short round-trips order open before close and pre-history option closes
in unprinted exports never invent phantom opposite positions.
"""

from __future__ import annotations

import sqlite3

REBUILDS = True

_TABLE = """
CREATE TABLE new_instruments (
    id           INTEGER PRIMARY KEY,
    symbol       TEXT NOT NULL,
    name         TEXT NOT NULL DEFAULT '',
    type         TEXT NOT NULL CHECK (type IN ('etf', 'stock', 'fund', 'bill', 'bond', 'option')),
    currency     TEXT NOT NULL REFERENCES currencies (code),
    price_symbol TEXT,
    maturity     TEXT CHECK (maturity IS date(maturity)),
    underlying   TEXT,
    expiry       TEXT CHECK (expiry IS date(expiry)),
    strike       TEXT,
    put_call     TEXT CHECK (put_call IN ('call', 'put')),
    multiplier   TEXT,
    UNIQUE (symbol, currency),
    CHECK (
        (type = 'option') = (
            underlying IS NOT NULL
            AND expiry IS NOT NULL
            AND strike IS NOT NULL
            AND put_call IS NOT NULL
            AND multiplier IS NOT NULL
        )
    ),
    CHECK (
        type = 'option' OR (
            underlying IS NULL
            AND expiry IS NULL
            AND strike IS NULL
            AND put_call IS NULL
            AND multiplier IS NULL
        )
    )
) STRICT
"""

_COPY = """
INSERT INTO new_instruments (id, symbol, name, type, currency, price_symbol, maturity)
SELECT id, symbol, name, type, currency, price_symbol, maturity
FROM instruments
"""

_VIEW = """
CREATE VIEW committed_closes AS
SELECT p.instrument_id AS instrument_id, p.date AS date, p.price AS close
FROM positions p
JOIN statement_files f ON f.id = p.statement_file_id
JOIN instruments i ON i.id = p.instrument_id
WHERE p.source = 'statement' AND p.price IS NOT NULL AND i.type <> 'bill'
  AND f.committed_at IS NOT NULL
"""


def migrate(conn: sqlite3.Connection) -> None:
    conn.execute("DROP VIEW committed_closes")
    conn.execute(_TABLE)
    conn.execute(_COPY)
    conn.execute("DROP TABLE instruments")
    conn.execute("ALTER TABLE new_instruments RENAME TO instruments")
    conn.execute(_VIEW)
    conn.execute(
        "ALTER TABLE trades ADD COLUMN position_effect TEXT NOT NULL DEFAULT '' "
        "CHECK (position_effect IN ('', 'open', 'close'))"
    )
