-- The reconciliation database. load.py rebuilds it from the files in data/raw on every run.
-- Money is stored in cents, as whole numbers: 0.10 + 0.20 is exactly 0.30, so an exact match is exact.

-- ---------- Reference data ----------
CREATE TABLE securities (
    isin        TEXT PRIMARY KEY CHECK (length(isin) = 12),
    ticker      TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    asset_class TEXT NOT NULL,
    currency    TEXT NOT NULL CHECK (currency IN ('USD', 'EUR', 'HKD')),
    market      TEXT NOT NULL CHECK (market IN ('US', 'EU', 'HK')),
    source_file TEXT NOT NULL                -- which file each row came from (the audit trail)
);

CREATE TABLE accounts (
    account_id    TEXT PRIMARY KEY,
    fund_name     TEXT NOT NULL,
    custodian     TEXT NOT NULL,
    base_currency TEXT NOT NULL CHECK (base_currency IN ('USD', 'EUR', 'HKD')),
    source_file   TEXT NOT NULL
);

CREATE TABLE fx_rates (
    date     TEXT NOT NULL,
    currency TEXT NOT NULL CHECK (currency IN ('USD', 'EUR', 'HKD')),
    usd_rate REAL NOT NULL CHECK (usd_rate > 0),          -- USD for one unit of the currency
    source_file TEXT NOT NULL,
    PRIMARY KEY (date, currency)
);

CREATE TABLE prices (
    date  TEXT NOT NULL,
    isin  TEXT NOT NULL REFERENCES securities (isin),
    close REAL NOT NULL CHECK (close > 0),
    source_file TEXT NOT NULL,
    PRIMARY KEY (date, isin)
);

-- What both sides agreed at the close of 30 September
CREATE TABLE opening_holdings (
    account_id TEXT    NOT NULL REFERENCES accounts (account_id),
    isin       TEXT    NOT NULL REFERENCES securities (isin),
    quantity   INTEGER NOT NULL CHECK (quantity > 0),
    source_file TEXT   NOT NULL,
    PRIMARY KEY (account_id, isin)
);

CREATE TABLE opening_cash (
    account_id    TEXT    NOT NULL REFERENCES accounts (account_id),
    currency      TEXT    NOT NULL CHECK (currency IN ('USD', 'EUR', 'HKD')),
    balance_cents INTEGER NOT NULL,
    source_file   TEXT    NOT NULL,
    PRIMARY KEY (account_id, currency)
);

-- ---------- The two sides, in one layout (load.py renames the custodian's columns) ----------
CREATE TABLE books (
    record_id     TEXT    PRIMARY KEY,
    business_date TEXT    NOT NULL,                      -- the day it was booked
    account_id    TEXT    NOT NULL REFERENCES accounts (account_id),
    txn_type      TEXT    NOT NULL CHECK (txn_type IN ('BUY', 'SELL', 'DIV', 'SPLIT', 'FEE', 'FX', 'SUB', 'RED', 'TRANSFER')),
    reference     TEXT,                                  -- the fund's own reference
    security_id   TEXT,                                  -- an ISIN, or sometimes a ticker
    quantity      INTEGER,                               -- shares: + received, - delivered
    price         REAL,                                  -- trade price, or the rate of an FX deal
    currency      TEXT    NOT NULL CHECK (currency IN ('USD', 'EUR', 'HKD')),
    amount_cents  INTEGER NOT NULL,                      -- cash: + in, - out
    trade_date    TEXT,
    settle_date   TEXT    NOT NULL,                      -- when it is due to settle
    tax_rate      REAL    CHECK (tax_rate BETWEEN 0 AND 1),
    source_file   TEXT    NOT NULL,
    -- the direction of the shares and of the cash must fit the type
    CHECK (txn_type NOT IN ('BUY', 'SPLIT', 'TRANSFER') OR quantity > 0),
    CHECK (txn_type <> 'SELL' OR quantity < 0),
    CHECK (txn_type NOT IN ('BUY', 'FEE', 'RED') OR amount_cents < 0),
    CHECK (txn_type NOT IN ('SELL', 'DIV', 'SUB') OR amount_cents > 0),
    CHECK (txn_type NOT IN ('SPLIT', 'TRANSFER') OR amount_cents = 0)
);

CREATE TABLE custodian (
    record_id     TEXT    PRIMARY KEY,
    business_date TEXT    NOT NULL,                      -- the day it settled at the custodian
    account_id    TEXT    NOT NULL REFERENCES accounts (account_id),
    txn_type      TEXT    NOT NULL CHECK (txn_type IN ('BUY', 'SELL', 'DIV', 'SPLIT', 'FEE', 'FX', 'SUB', 'RED', 'TRANSFER')),
    reference     TEXT,                                  -- the fund's reference, echoed back (client_ref in the file)
    security_id   TEXT    REFERENCES securities (isin),  -- always an ISIN (isin in the file)
    quantity      INTEGER,
    price         REAL,
    currency      TEXT    NOT NULL CHECK (currency IN ('USD', 'EUR', 'HKD')),
    amount_cents  INTEGER NOT NULL,
    trade_date    TEXT,
    settle_date   TEXT    NOT NULL,                      -- when it was due to settle
    tax_rate      REAL    CHECK (tax_rate BETWEEN 0 AND 1),
    source_file   TEXT    NOT NULL,
    CHECK (txn_type NOT IN ('BUY', 'SPLIT', 'TRANSFER') OR quantity > 0),
    CHECK (txn_type <> 'SELL' OR quantity < 0),
    CHECK (txn_type NOT IN ('BUY', 'FEE', 'RED') OR amount_cents < 0),
    CHECK (txn_type NOT IN ('SELL', 'DIV', 'SUB') OR amount_cents > 0),
    CHECK (txn_type NOT IN ('SPLIT', 'TRANSFER') OR amount_cents = 0)
);

-- The custodian's daily list of trades past their settlement date that have not settled yet
CREATE TABLE pending (
    record_id     TEXT    PRIMARY KEY,
    business_date TEXT    NOT NULL,
    account_id    TEXT    NOT NULL REFERENCES accounts (account_id),
    reference     TEXT    NOT NULL,
    security_id   TEXT    NOT NULL REFERENCES securities (isin),
    quantity      INTEGER NOT NULL,
    currency      TEXT    NOT NULL CHECK (currency IN ('USD', 'EUR', 'HKD')),
    amount_cents  INTEGER NOT NULL,
    settle_date   TEXT    NOT NULL,
    status        TEXT    NOT NULL CHECK (status = 'PENDING'),
    reason        TEXT    NOT NULL CHECK (reason IN ('CLAC', 'CMON')),   -- the other side has no shares / no cash
    source_file   TEXT    NOT NULL,
    CHECK (settle_date <= business_date)                 -- it is pending only once it is due
);

-- The custodian's end-of-day statements
CREATE TABLE holdings (
    business_date TEXT    NOT NULL,
    account_id    TEXT    NOT NULL REFERENCES accounts (account_id),
    isin          TEXT    NOT NULL REFERENCES securities (isin),
    quantity      INTEGER NOT NULL,
    source_file   TEXT    NOT NULL,
    PRIMARY KEY (business_date, account_id, isin)
);

CREATE TABLE cash_balances (
    business_date TEXT    NOT NULL,
    account_id    TEXT    NOT NULL REFERENCES accounts (account_id),
    currency      TEXT    NOT NULL CHECK (currency IN ('USD', 'EUR', 'HKD')),
    balance_cents INTEGER NOT NULL,
    source_file   TEXT    NOT NULL,
    PRIMARY KEY (business_date, account_id, currency)
);

-- ---------- Completeness: one row per file, what was in it and what reached the database ----------
CREATE TABLE load_log (
    file            TEXT    PRIMARY KEY,
    table_name      TEXT    NOT NULL,
    rows_in_file    INTEGER NOT NULL,
    rows_loaded     INTEGER NOT NULL,
    shares_in_file  INTEGER NOT NULL,
    shares_loaded   INTEGER NOT NULL,
    cents_in_file   INTEGER NOT NULL,
    cents_loaded    INTEGER NOT NULL,
    ties            INTEGER NOT NULL CHECK (ties IN (0, 1)),   -- 1 = all three numbers agree
    loaded_at       TEXT    NOT NULL
);