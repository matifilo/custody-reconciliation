-- Phase 5: the proofs. On every day, every difference between the books and the custodian must be explained.
-- Each view adds up, per day and position, everything that should cancel out; a row is a difference that
-- nothing explains. controls.py runs this after classify.py; both views must be empty on every day.
DROP VIEW IF EXISTS position_gaps;
DROP VIEW IF EXISTS cash_gaps;

-- Shares: books position - custodian holding - shares on the break list = 0
CREATE VIEW position_gaps AS
SELECT day, account_id, isin, SUM(shares) AS unexplained
FROM (
    SELECT cal.day, o.account_id, o.isin, o.quantity AS shares                  -- + the agreed opening position
    FROM calendar AS cal, opening_holdings AS o
    UNION ALL
    SELECT cal.day, b.account_id, COALESCE(s.isin, b.security_id), b.quantity   -- + what the books say has settled
    FROM calendar AS cal
    JOIN books AS b ON b.business_date <= cal.day AND b.settle_date <= cal.day
    LEFT JOIN securities AS s ON s.ticker = b.security_id
    WHERE b.quantity IS NOT NULL
    UNION ALL
    SELECT business_date, account_id, isin, -quantity                           -- - what the custodian holds
    FROM holdings
    UNION ALL
    SELECT business_date, account_id, isin, -qty_diff                           -- - what the break list explains
    FROM break_days
    WHERE isin IS NOT NULL
)
GROUP BY day, account_id, isin
HAVING SUM(shares) <> 0;

-- Cash: books cash - custodian cash - cash on the break list - rounding accepted inside the tolerance = 0
CREATE VIEW cash_gaps AS
SELECT day, account_id, currency, SUM(cents) AS unexplained
FROM (
    SELECT cal.day, o.account_id, o.currency, o.balance_cents AS cents          -- + the agreed opening cash
    FROM calendar AS cal, opening_cash AS o
    UNION ALL
    SELECT cal.day, b.account_id, b.currency, b.amount_cents                    -- + what the books say has settled
    FROM calendar AS cal
    JOIN books AS b ON b.business_date <= cal.day AND b.settle_date <= cal.day
    UNION ALL
    SELECT business_date, account_id, currency, -balance_cents                  -- - the custodian's cash balance
    FROM cash_balances
    UNION ALL
    SELECT business_date, account_id, currency, -amount_diff_cents              -- - what the break list explains
    FROM break_days
    UNION ALL
    SELECT cal.day, b.account_id, b.currency, -b.amount_cents                   -- - accepted rounding: the books'
    FROM calendar AS cal                                                        --   side of every match so far...
    JOIN matched AS m ON m.matched_on <= cal.day
    JOIN books AS b ON b.record_id = m.record_id
    UNION ALL
    SELECT cal.day, c.account_id, c.currency, c.amount_cents                    --   ...minus the custodian's side
    FROM calendar AS cal
    JOIN matched AS m ON m.matched_on <= cal.day
    JOIN custodian AS c ON c.record_id = m.record_id
)
GROUP BY day, account_id, currency
HAVING SUM(cents) <> 0;
