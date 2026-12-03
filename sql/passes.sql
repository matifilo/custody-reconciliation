-- The matching passes, run in this order every business day. Each pass returns pairs that agree
-- (books record, custodian record); match.py marks them matched, so the next pass only sees what is
-- still open. A line starting with "-- pass:" begins a pass and names it.

-- pass: exact
-- Same fund, same reference, same currency, and every detail equal: the security, the shares, and the cash
-- to the cent. A JOIN pairs every books record with every custodian record that fits, so two copies of one
-- trade in the books would both pair with the custodian's one record. ROW_NUMBER keeps one partner each:
-- the earliest books record for each custodian record, and the other way round.
SELECT books_record, custodian_record
FROM (
    SELECT b.record_id AS books_record,
           c.record_id AS custodian_record,
           ROW_NUMBER() OVER (PARTITION BY c.record_id ORDER BY b.record_id) AS nth_books,
           ROW_NUMBER() OVER (PARTITION BY b.record_id ORDER BY c.record_id) AS nth_custodian
    FROM books_open AS b
    JOIN custodian_open AS c
      ON  c.account_id   = b.account_id
      AND c.reference    = b.reference
      AND c.currency     = b.currency
      AND c.security_id IS b.security_id      -- IS: two empty values count as equal (cash records have no security)
      AND c.quantity    IS b.quantity
      AND c.amount_cents = b.amount_cents
)
WHERE nth_books = 1 AND nth_custodian = 1;


-- pass: tolerance
-- The same, but the cash may differ by up to the tolerance of its currency (rounding).
SELECT books_record, custodian_record
FROM (
    SELECT b.record_id AS books_record,
           c.record_id AS custodian_record,
           ROW_NUMBER() OVER (PARTITION BY c.record_id ORDER BY b.record_id) AS nth_books,
           ROW_NUMBER() OVER (PARTITION BY b.record_id ORDER BY c.record_id) AS nth_custodian
    FROM books_open AS b
    JOIN custodian_open AS c
      ON  c.account_id   = b.account_id
      AND c.reference    = b.reference
      AND c.currency     = b.currency
      AND c.security_id IS b.security_id
      AND c.quantity    IS b.quantity
    JOIN tolerance AS t ON t.currency = b.currency
    WHERE ABS(c.amount_cents - b.amount_cents) <= t.cents
)
WHERE nth_books = 1 AND nth_custodian = 1;

-- pass: mapped
-- The books show a ticker where the custodian shows an ISIN: translate it through the securities master.
SELECT books_record, custodian_record
FROM (
    SELECT b.record_id AS books_record,
           c.record_id AS custodian_record,
           ROW_NUMBER() OVER (PARTITION BY c.record_id ORDER BY b.record_id) AS nth_books,
           ROW_NUMBER() OVER (PARTITION BY b.record_id ORDER BY c.record_id) AS nth_custodian
    FROM books_open AS b
    JOIN securities AS s ON s.ticker = b.security_id
    JOIN custodian_open AS c
      ON  c.account_id  = b.account_id
      AND c.reference   = b.reference
      AND c.currency    = b.currency
      AND c.security_id = s.isin
      AND c.quantity   IS b.quantity
    JOIN tolerance AS t ON t.currency = b.currency
    WHERE ABS(c.amount_cents - b.amount_cents) <= t.cents
)
WHERE nth_books = 1 AND nth_custodian = 1;

-- pass: aggregate
-- One trade in the books, settled by the custodian in several deliveries under the same reference:
-- the deliveries together must add up to the books record (shares exactly, cash within the tolerance).
-- If the trade sits twice in the books, only the earliest copy takes the deliveries; the other stays open.
-- DENSE_RANK gives every row of the same books record the same number, so all its deliveries stay together.
SELECT books_record, custodian_record
FROM (
    SELECT b.record_id AS books_record,
           c.record_id AS custodian_record,
           DENSE_RANK() OVER (PARTITION BY g.account_id, g.reference, g.currency ORDER BY b.record_id) AS nth_books
    FROM books_open AS b
    JOIN (SELECT account_id, reference, currency, security_id,
                 SUM(quantity) AS quantity, SUM(amount_cents) AS amount_cents
          FROM custodian_open
          WHERE reference IS NOT NULL
          GROUP BY account_id, reference, currency, security_id
          HAVING COUNT(*) > 1) AS g
      ON  g.account_id  = b.account_id
      AND g.reference   = b.reference
      AND g.currency    = b.currency
      AND g.security_id = b.security_id
    JOIN custodian_open AS c
      ON  c.account_id = g.account_id
      AND c.reference  = g.reference
      AND c.currency   = g.currency
    JOIN tolerance AS t ON t.currency = b.currency
    WHERE g.quantity = b.quantity
      AND ABS(g.amount_cents - b.amount_cents) <= t.cents
)
WHERE nth_books = 1;

-- pass: no_reference
-- Dividends, splits and fees: the custodian started them, so they carry no shared reference. Pair them on
-- what they are instead: same fund, type, security, currency and date, the same shares, cash within tolerance.
SELECT books_record, custodian_record
FROM (
    SELECT b.record_id AS books_record,
           c.record_id AS custodian_record,
           ROW_NUMBER() OVER (PARTITION BY c.record_id ORDER BY b.record_id) AS nth_books,
           ROW_NUMBER() OVER (PARTITION BY b.record_id ORDER BY c.record_id) AS nth_custodian
    FROM books_open AS b
    JOIN custodian_open AS c
      ON  c.reference IS NULL
      AND c.account_id   = b.account_id
      AND c.txn_type     = b.txn_type
      AND c.security_id IS b.security_id
      AND c.currency     = b.currency
      AND c.settle_date  = b.settle_date
      AND c.quantity    IS b.quantity
    JOIN tolerance AS t ON t.currency = b.currency
    WHERE ABS(c.amount_cents - b.amount_cents) <= t.cents
)
WHERE nth_books = 1 AND nth_custodian = 1;