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
