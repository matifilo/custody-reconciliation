-- Phase 4: give every break an identity, a type, an age and a status.
-- classify.py runs this after match.py, once it has loaded the checked resolutions into `resolutions`.
DROP TABLE IF EXISTS break_register;
DROP TABLE IF EXISTS break_days;
DROP TABLE IF EXISTS calendar;

-- The business days, numbered 1, 2, 3 ..., so an age in business days is a subtraction
CREATE TABLE calendar AS
SELECT day, ROW_NUMBER() OVER (ORDER BY day) AS n
FROM (SELECT DISTINCT business_date AS day FROM cash_balances);

-- One row per break per day it is on the break list
CREATE TABLE break_days (
    business_date     TEXT    NOT NULL,
    break_id          TEXT    NOT NULL,   -- its books record, or its custodian record if it has no books record
    account_id        TEXT    NOT NULL,
    isin              TEXT,               -- empty for cash: FX, fees, investors' money
    currency          TEXT    NOT NULL,
    side              TEXT    NOT NULL CHECK (side IN ('books', 'custodian', 'both')),
    break_type        TEXT    NOT NULL,
    qty_diff          INTEGER NOT NULL,   -- shares, books minus custodian
    amount_diff_cents INTEGER NOT NULL,   -- cash in the record's currency, books minus custodian
    value_usd         REAL,               -- the size in USD: the cash difference, or the shares at that day's price
    age_days          INTEGER,            -- business days since it was first seen: 0 on its first day
    age_bucket        TEXT,
    status            TEXT,
    books_record      TEXT,
    custodian_record  TEXT,
    PRIMARY KEY (break_id, business_date)   -- each break is on each day's list once
);

INSERT INTO break_days (business_date, break_id, account_id, isin, currency, side, break_type,
                        qty_diff, amount_diff_cents, books_record, custodian_record)
SELECT k.business_date,
       COALESCE(k.books_record, k.custodian_record),
       k.account_id,
       COALESCE(c.security_id, s.isin, b.security_id),        -- the books may show a ticker
       COALESCE(b.currency, c.currency),
       CASE WHEN b.record_id IS NULL THEN 'custodian' WHEN c.record_id IS NULL THEN 'books' ELSE 'both' END,
       CASE
           -- Both sides are there, but they disagree on a detail
           WHEN b.record_id IS NOT NULL AND c.record_id IS NOT NULL THEN
               CASE WHEN b.quantity IS NOT c.quantity THEN 'QUANTITY'
                    WHEN b.txn_type = 'FX' THEN 'FX'
                    WHEN b.txn_type = 'DIV' AND b.tax_rate <> c.tax_rate THEN 'TAX'
                    ELSE 'AMOUNT' END
           -- Only in the books: is the custodian reporting it as pending, or has its twin already matched?
           WHEN c.record_id IS NULL THEN
               CASE WHEN EXISTS (SELECT 1 FROM pending AS p
                                 WHERE p.business_date = k.business_date
                                   AND p.account_id = b.account_id AND p.reference = b.reference)
                        THEN 'TIMING'
                    WHEN EXISTS (SELECT 1 FROM books AS twin JOIN matched AS m ON m.record_id = twin.record_id
                                 WHERE twin.account_id = b.account_id AND twin.reference = b.reference
                                   AND twin.record_id <> b.record_id AND m.matched_on <= k.business_date)
                        THEN 'DUPLICATE'
                    ELSE 'MISSING' END
           -- Only at the custodian: what kind of record is it?
           WHEN c.txn_type IN ('DIV', 'SPLIT') THEN 'CORP_ACTION'
           WHEN c.txn_type = 'FEE' THEN 'FEE'
           ELSE 'MISSING'
       END,
       COALESCE(b.quantity, 0) - COALESCE(c.quantity, 0),
       COALESCE(b.amount_cents, 0) - COALESCE(c.amount_cents, 0),
       b.record_id,
       c.record_id
FROM breaks AS k
LEFT JOIN books      AS b ON b.record_id = k.books_record
LEFT JOIN custodian  AS c ON c.record_id = k.custodian_record
LEFT JOIN securities AS s ON s.ticker = b.security_id;

-- Size in USD, so breaks in three currencies can be ranked: the cash difference if there is one,
-- otherwise the shares at that day's closing price (a split or a share transfer moves no cash)
UPDATE break_days SET value_usd = ROUND(
    CASE WHEN amount_diff_cents <> 0 THEN ABS(amount_diff_cents) / 100.0
         ELSE ABS(qty_diff) * (SELECT close FROM prices AS p
                               WHERE p.date = break_days.business_date AND p.isin = break_days.isin)
    END
    * (SELECT usd_rate FROM fx_rates AS fx WHERE fx.date = break_days.business_date AND fx.currency = break_days.currency),
    2);

-- Age in business days, and the age bucket
UPDATE break_days SET age_days =
      (SELECT n FROM calendar WHERE day = break_days.business_date)
    - (SELECT n FROM calendar WHERE day = (SELECT MIN(f.business_date) FROM break_days AS f
                                           WHERE f.break_id = break_days.break_id));
UPDATE break_days SET age_bucket = CASE WHEN age_days <= 1 THEN '0-1'
                                        WHEN age_days <= 5 THEN '2-5'
                                        ELSE '>5' END;

-- Status on each day: what people logged in data/resolutions.csv (checked by classify.py)
UPDATE break_days SET status = CASE
    WHEN EXISTS (SELECT 1 FROM resolutions AS r WHERE r.break_id = break_days.break_id
                   AND r.action = 'resolve' AND r.on_date <= break_days.business_date) THEN 'resolved'
    WHEN EXISTS (SELECT 1 FROM resolutions AS r WHERE r.break_id = break_days.break_id
                   AND r.action = 'investigate' AND r.on_date <= break_days.business_date) THEN 'investigating'
    ELSE 'open' END;

-- One row per break: its first and last day on the list, and how it ended
CREATE TABLE break_register AS
WITH ranked AS (
    SELECT d.*,
           ROW_NUMBER() OVER (PARTITION BY break_id ORDER BY business_date)      AS nth_day,
           ROW_NUMBER() OVER (PARTITION BY break_id ORDER BY business_date DESC) AS nth_from_last
    FROM break_days AS d
), ends AS (
    SELECT f.break_id, f.account_id, f.isin, f.currency, l.break_type, l.side,   -- the type as of its latest day
           f.business_date AS first_seen,
           l.business_date AS last_seen,
           l.age_days, l.qty_diff, l.amount_diff_cents, l.value_usd, l.side AS last_side,
           (SELECT MIN(day) FROM calendar WHERE day > l.business_date) AS cleared_on,   -- empty: still listed
           (SELECT MIN(on_date) FROM resolutions AS r WHERE r.break_id = f.break_id AND r.action = 'resolve')
               AS closed_on,
           f.books_record, f.custodian_record
    FROM ranked AS f
    JOIN ranked AS l ON l.break_id = f.break_id AND l.nth_from_last = 1
    WHERE f.nth_day = 1
)
SELECT break_id, account_id, isin, currency, break_type, side, first_seen, last_seen, age_days,
       qty_diff, amount_diff_cents, value_usd,
       CASE WHEN cleared_on IS NOT NULL OR closed_on IS NOT NULL THEN 'resolved'
            WHEN EXISTS (SELECT 1 FROM resolutions AS r WHERE r.break_id = ends.break_id) THEN 'investigating'
            ELSE 'open' END AS status,
       COALESCE(cleared_on, closed_on) AS resolved_on,
       CASE WHEN cleared_on IS NOT NULL AND last_side = 'books' THEN 'Cleared: settled at the custodian'
            WHEN cleared_on IS NOT NULL THEN 'Cleared: booked in the books'
            ELSE (SELECT note FROM resolutions AS r WHERE r.break_id = ends.break_id AND r.action = 'resolve')
       END AS resolution_reason,
       (SELECT prepared_by || ', approved by ' || approved_by FROM resolutions AS r
        WHERE r.break_id = ends.break_id AND r.action = 'resolve') AS resolved_by,
       books_record, custodian_record
FROM ends;