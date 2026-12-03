"""Tests for the engine, each on a tiny made-up month: two days, one fund, one security, a few records.

Run from the project folder:  .venv\\Scripts\\python -m pytest
Each test builds its own database in memory from the real sql/ files, so none needs the generated data.
"""
import sqlite3
from pathlib import Path

import pytest

import classify
import match

ROOT = Path(__file__).parent.parent
DAY1, DAY2 = "2026-10-05", "2026-10-06"
ISIN, TICKER = "US1588139980", "NWAN US"


def record(record_id, day=DAY1, txn="BUY", ref="T1", security=ISIN, shares=100, cents=-100000,
           settle=DAY1, tax=None):
    return (record_id, day, "F1", txn, ref, security, shares, "USD", cents, settle, tax, "test")


def run(books=(), custodian=(), pending=(), holdings=(), resolutions=()):
    """Build the little database, match and classify it, and return it with the rejected resolutions."""
    con = sqlite3.connect(":memory:")
    con.executescript((ROOT / "sql/schema.sql").read_text(encoding="utf-8"))
    con.execute("INSERT INTO accounts VALUES ('F1', 'Test Fund', 'Test Custodian', 'USD', 'test')")
    con.execute("INSERT INTO securities VALUES (?, ?, 'Test Co', 'Equity', 'USD', 'US', 'test')", (ISIN, TICKER))
    for day in (DAY1, DAY2):
        con.execute("INSERT INTO cash_balances VALUES (?, 'F1', 'USD', 0, 'test')", (day,))
        con.execute("INSERT INTO fx_rates VALUES (?, 'USD', 1.0, 'test')", (day,))
        con.execute("INSERT INTO prices VALUES (?, ?, 10.0, 'test')", (day, ISIN))
    columns = ("record_id, business_date, account_id, txn_type, reference, security_id, quantity, currency, "
               "amount_cents, settle_date, tax_rate, source_file")
    con.executemany(f"INSERT INTO books ({columns}) VALUES ({', '.join('?' * 12)})", books)
    con.executemany(f"INSERT INTO custodian ({columns}) VALUES ({', '.join('?' * 12)})", custodian)
    con.executemany("INSERT INTO pending VALUES (?, ?, 'F1', ?, ?, 100, 'USD', -100000, ?, 'PENDING', 'CLAC', 'test')",
                    pending)
    con.executemany("INSERT INTO holdings VALUES (?, 'F1', ?, ?, 'test')", holdings)
    match.reconcile(con)
    rejected = classify.classify(con, list(resolutions))
    return con, rejected


def types(con, day=DAY1):
    return [t for (t,) in con.execute("SELECT break_type FROM break_days WHERE business_date = ? ORDER BY break_id",
                                      (day,))]


def passes(con):
    return dict(con.execute("SELECT record_id, pass FROM matched"))


def test_identical_records_match_exactly():
    con, _ = run(books=[record("B1")], custodian=[record("C1")])
    assert passes(con) == {"B1": "exact", "C1": "exact"}
    assert types(con) == []


@pytest.mark.parametrize("cents_apart, outcome", [(500, "tolerance"), (501, "AMOUNT")])
def test_tolerance_edge_5_00_matches_and_5_01_breaks(cents_apart, outcome):
    con, _ = run(books=[record("B1")], custodian=[record("C1", cents=-100000 - cents_apart)])
    assert outcome in (passes(con).get("B1"), *types(con))


def test_a_duplicate_is_matched_once_and_the_copy_stays_open():
    con, _ = run(books=[record("B1"), record("B2")], custodian=[record("C1")])
    assert passes(con) == {"B1": "exact", "C1": "exact"}
    assert types(con) == ["DUPLICATE"]


def test_a_late_settlement_is_timing_and_clears_itself():
    con, _ = run(books=[record("B1")], custodian=[record("C1", day=DAY2)],
                 pending=[("P1", DAY1, "T1", ISIN, DAY1)])
    assert types(con, DAY1) == ["TIMING"]
    assert con.execute("SELECT resolved_on, resolution_reason FROM break_register").fetchone() == \
        (DAY2, "Cleared: settled at the custodian")


def test_a_trade_the_custodian_never_reported_is_missing():
    con, _ = run(books=[record("B1")])
    assert types(con) == ["MISSING"]


def test_a_ticker_matches_through_the_securities_master():
    con, _ = run(books=[record("B1", security=TICKER)], custodian=[record("C1")])
    assert passes(con)["B1"] == "mapped"


def test_two_deliveries_match_one_trade():
    con, _ = run(books=[record("B1")],
                 custodian=[record("C1", shares=60, cents=-60000), record("C2", shares=40, cents=-40000)])
    assert set(passes(con).values()) == {"aggregate"} and len(passes(con)) == 3


def test_a_tax_difference_is_one_break_with_both_sides():
    con, _ = run(books=[record("B1", txn="DIV", ref="D1", shares=None, cents=8500, tax=0.15)],
                 custodian=[record("C1", txn="DIV", ref=None, shares=None, cents=7000, tax=0.30)])
    assert con.execute("SELECT break_type, side FROM break_register").fetchall() == [("TAX", "both")]


def test_an_unbooked_dividend_is_a_corporate_action():
    con, _ = run(custodian=[record("C1", txn="DIV", ref=None, shares=None, cents=7000, tax=0.15)])
    assert types(con) == ["CORP_ACTION"]


@pytest.mark.parametrize("prepared_by, approved_by, note, reason", [
    ("ana", "bob", "Commission corrected", None),
    ("ana", "ana", "Commission corrected", "the person who prepared it cannot also approve it"),
    ("ana", "", "Commission corrected", "closing a break needs a second person's approval"),
    ("ana", "bob", "", "there is no note"),
])
def test_closing_a_break_needs_a_reason_and_four_eyes(prepared_by, approved_by, note, reason):
    line = {"break_id": "B1", "action": "resolve", "on_date": DAY1, "note": note,
            "prepared_by": prepared_by, "approved_by": approved_by}
    con, rejected = run(books=[record("B1")], custodian=[record("C1", cents=-90000)], resolutions=[line])
    assert [why for _, why in rejected] == ([] if reason is None else [reason])
    status = con.execute("SELECT status FROM break_register").fetchone()[0]
    assert status == ("resolved" if reason is None else "open")


def test_a_second_run_gives_identical_results():
    data = dict(books=[record("B1"), record("B2", ref="T2")], custodian=[record("C1", cents=-100300)])
    con, _ = run(**data)
    first = con.execute("SELECT * FROM break_days ORDER BY break_id, business_date").fetchall()
    match.reconcile(con)
    classify.classify(con, [])
    assert con.execute("SELECT * FROM break_days ORDER BY break_id, business_date").fetchall() == first


def test_the_completeness_control_notices_a_lost_record():
    con, _ = run(books=[record("B1")])
    assert con.execute("SELECT * FROM completeness").fetchone() == (0, 0)
    con.execute("DELETE FROM breaks WHERE business_date = ?", (DAY2,))   # a record falls off the list
    assert con.execute("SELECT * FROM completeness").fetchone() == (1, 0)


def test_the_position_proof_notices_shares_nobody_explains():
    con, _ = run(books=[record("B1")], custodian=[record("C1")], holdings=[(DAY1, ISIN, 100), (DAY2, ISIN, 100)])
    con.executescript((ROOT / "sql/controls.sql").read_text(encoding="utf-8"))
    assert con.execute("SELECT COUNT(*) FROM position_gaps").fetchone()[0] == 0
    con.execute("UPDATE holdings SET quantity = 90 WHERE business_date = ?", (DAY2,))   # 10 shares unexplained
    assert con.execute("SELECT day, unexplained FROM position_gaps").fetchall() == [(DAY2, 10)]

def test_a_duplicate_settled_in_two_deliveries_matches_once():
    # Found in the audit: the aggregate pass used to give both copies the deliveries, and the run stopped
    con, _ = run(books=[record("B1"), record("B2")],
                 custodian=[record("C1", shares=60, cents=-60000), record("C2", shares=40, cents=-40000)])
    assert passes(con) == {"B1": "aggregate", "C1": "aggregate", "C2": "aggregate"}
    assert types(con) == ["DUPLICATE"]


def test_a_break_takes_its_latest_type():
    # Late on day 1 (timing), then the custodian's record arrives with another amount: now it is an amount break
    con, _ = run(books=[record("B1")], custodian=[record("C1", day=DAY2, cents=-100900)],
                 pending=[("P1", DAY1, "T1", ISIN, DAY1)])
    assert types(con, DAY1) == ["TIMING"] and types(con, DAY2) == ["AMOUNT"]
    assert con.execute("SELECT break_type FROM break_register").fetchone()[0] == "AMOUNT"


def test_the_cash_proof_notices_cash_nobody_explains():
    con, _ = run(books=[record("B1")], custodian=[record("C1")], holdings=[(DAY1, ISIN, 100), (DAY2, ISIN, 100)])
    con.execute("INSERT INTO opening_cash VALUES ('F1', 'USD', 0, 'test')")
    con.execute("UPDATE cash_balances SET balance_cents = -100000")   # the custodian paid USD 1,000.00 for B1
    con.executescript((ROOT / "sql/controls.sql").read_text(encoding="utf-8"))
    assert con.execute("SELECT COUNT(*) FROM cash_gaps").fetchone()[0] == 0
    con.execute("UPDATE cash_balances SET balance_cents = -99000 WHERE business_date = ?", (DAY2,))   # USD 10 short
    assert con.execute("SELECT day, unexplained FROM cash_gaps").fetchall() == [(DAY2, -1000)]