-- The engine's own tables and views. match.py runs this file before the first day, so every run starts clean.
DROP VIEW IF EXISTS completeness;
DROP VIEW IF EXISTS break_list;
DROP VIEW IF EXISTS custodian_open;
DROP VIEW IF EXISTS books_open;
DROP TABLE IF EXISTS breaks;
DROP TABLE IF EXISTS matched;
DROP TABLE IF EXISTS tolerance;
DROP TABLE IF EXISTS run;

-- The business day being reconciled. One row; match.py changes it every day.
CREATE TABLE run (day TEXT NOT NULL);

-- How far apart two cash amounts may be and still match, in cents (from config.TOLERANCE)
CREATE TABLE tolerance (
    currency TEXT    PRIMARY KEY,
    cents    INTEGER NOT NULL CHECK (cents >= 0)
);

-- Every record that has been matched, from both sides
CREATE TABLE matched (
    record_id  TEXT PRIMARY KEY,    -- a record can be matched only once: the database refuses a second time
    match_id   TEXT NOT NULL,       -- the books record of the match, the same on both sides
    pass       TEXT NOT NULL,       -- which pass matched it
    matched_on TEXT NOT NULL
);

-- What is still open at the end of each day: one row per day per break
CREATE TABLE breaks (
    business_date    TEXT NOT NULL,
    account_id       TEXT NOT NULL,
    reference        TEXT,
    books_record     TEXT,
    custodian_record TEXT,
    CHECK (books_record IS NOT NULL OR custodian_record IS NOT NULL)
);

-- Books records that are due (booked, and their settlement date has come) and not matched yet
CREATE VIEW books_open AS
SELECT b.*
FROM books AS b, run
WHERE b.business_date <= run.day
  AND b.settle_date <= run.day
  AND b.record_id NOT IN (SELECT record_id FROM matched);

-- Custodian records received so far and not matched yet
CREATE VIEW custodian_open AS
SELECT c.*
FROM custodian AS c, run
WHERE c.business_date <= run.day
  AND c.record_id NOT IN (SELECT record_id FROM matched);

-- The day's breaks: everything still open on either side. A FULL OUTER JOIN keeps the records that have
-- no partner on the other side, from both sides. It puts the two sides of one item on one row when they
-- belong together but disagree on a detail: a trade that shares a reference, or a dividend, split or fee
-- the custodian started, which shares no reference and is paired on what it is (Phase 4).
CREATE VIEW break_list AS
SELECT COALESCE(b.account_id, c.account_id) AS account_id,
       COALESCE(b.reference, c.reference)   AS reference,
       b.record_id                          AS books_record,
       c.record_id                          AS custodian_record
FROM books_open AS b
FULL OUTER JOIN custodian_open AS c
  ON  c.account_id = b.account_id
  AND c.currency   = b.currency
  AND (c.reference = b.reference
       OR (c.reference IS NULL
           AND c.txn_type     = b.txn_type
           AND c.security_id IS b.security_id
           AND c.settle_date  = b.settle_date));

-- The core control: every due record is either matched or on today's break list, never neither.
-- Both numbers must be 0 at the end of every day.
CREATE VIEW completeness AS
SELECT
    (SELECT COUNT(*) FROM books AS b, run WHERE b.business_date <= run.day AND b.settle_date <= run.day)
  - (SELECT COUNT(*) FROM matched WHERE record_id IN (SELECT record_id FROM books))
  - (SELECT COUNT(DISTINCT books_record) FROM breaks, run WHERE breaks.business_date = run.day)
        AS books_lost,
    (SELECT COUNT(*) FROM custodian AS c, run WHERE c.business_date <= run.day)
  - (SELECT COUNT(*) FROM matched WHERE record_id IN (SELECT record_id FROM custodian))
  - (SELECT COUNT(DISTINCT custodian_record) FROM breaks, run WHERE breaks.business_date = run.day)
        AS custodian_lost;