"""Phase 3: match the books against the custodian, one business day at a time.

Every day it runs the passes in sql/passes.sql, in order. Each pass pairs records that agree and marks them
matched, so the next pass only sees what is still open. What is left after the last pass is that day's
break list. Run load.py first: match.py keeps load's tables and rebuilds only its own.

    .venv\\Scripts\\python match.py              all the passes
    .venv\\Scripts\\python match.py --passes 1   only the first pass (to see what each pass adds)
"""
import re
import sqlite3
import sys
from pathlib import Path

import config

DB = Path("data/recon.db")
# A line "-- pass: name" starts a pass; its SQL runs until the next such line
PASSES = re.findall(r"^-- pass: (\w+)\n(.*?)(?=^-- pass: |\Z)",
                    Path("sql/passes.sql").read_text(encoding="utf-8"), re.M | re.S)


def reconcile(con, n_passes=len(PASSES)):
    """Match every business day in order, with the first n_passes passes. Returns the days."""
    con.executescript(Path("sql/engine.sql").read_text(encoding="utf-8"))
    con.executemany("INSERT INTO tolerance VALUES (?, ?)",
                    [(ccy, round(amount * 100)) for ccy, amount in config.TOLERANCE.items()])
    days = [d for (d,) in con.execute("SELECT DISTINCT business_date FROM cash_balances ORDER BY 1")]
    for day in days:
        con.execute("DELETE FROM run")
        con.execute("INSERT INTO run VALUES (?)", (day,))
        for name, sql in PASSES[:n_passes]:
            pairs = con.execute(sql).fetchall()
            books_ids = dict.fromkeys(b for b, c in pairs)   # once each: several deliveries can share one record
            con.executemany("INSERT INTO matched VALUES (?, ?, ?, ?)", [(b, b, name, day) for b in books_ids])
            con.executemany("INSERT INTO matched VALUES (?, ?, ?, ?)", [(c, b, name, day) for b, c in pairs])
        con.execute("INSERT INTO breaks SELECT run.day, account_id, reference, books_record, custodian_record "
                    "FROM break_list, run")
        books_lost, custodian_lost = con.execute("SELECT * FROM completeness").fetchone()
        if books_lost or custodian_lost:
            raise SystemExit(f"Control failed on {day}: {books_lost} books and {custodian_lost} custodian "
                             "records are neither matched nor on the break list")
    con.commit()
    return days


if __name__ == "__main__":
    n = int(sys.argv[sys.argv.index("--passes") + 1]) if "--passes" in sys.argv else len(PASSES)
    con = sqlite3.connect(DB)
    days = reconcile(con, n)
    print(f"Reconciled {len(days)} business days, {days[0]} to {days[-1]}, with {n} pass{'es' if n > 1 else ''}")
    for name, _ in PASSES[:n]:
        count = con.execute("SELECT COUNT(DISTINCT match_id) FROM matched WHERE pass = ?", (name,)).fetchone()[0]
        print(f"  {name:<14}{count:>6,} matches")
    both, books_only, custodian_only = con.execute(
        "SELECT SUM(books_record IS NOT NULL AND custodian_record IS NOT NULL), SUM(custodian_record IS NULL), "
        "SUM(books_record IS NULL) FROM breaks WHERE business_date = ?", (days[-1],)).fetchone()
    print(f"Breaks open on {days[-1]}: {both + books_only + custodian_only} "
          f"({books_only} books only, {custodian_only} custodian only, {both} with both sides)")
    print("Control: on every day, every due record was either matched or on the break list.")