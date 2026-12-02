"""Phase 5: the daily controls, and the run log, output/run_log.csv (one row per business day).

Run it after classify.py. For every day it checks three things:
  - completeness: every due record is matched or on the break list;
  - positions: books minus custodian, in shares, is exactly what the break list explains;
  - cash: books minus custodian is exactly the break list plus the rounding accepted inside the tolerance.
It writes the run log first, so the evidence stays, then stops with an error if a control failed on any day.

    .venv\\Scripts\\python controls.py
"""
import csv
import sqlite3
from pathlib import Path

DB = Path("data/recon.db")
LOG = Path("output/run_log.csv")
PER_DAY = """
SELECT cal.day,
       (SELECT COUNT(*) FROM books WHERE business_date <= cal.day AND settle_date <= cal.day),
       (SELECT COUNT(*) FROM custodian WHERE business_date <= cal.day),
       (SELECT COUNT(*) FROM matched WHERE matched_on <= cal.day),
       (SELECT COUNT(DISTINCT books_record) + COUNT(DISTINCT custodian_record) FROM breaks
        WHERE business_date = cal.day),
       (SELECT COUNT(DISTINCT match_id) FROM matched WHERE matched_on = cal.day),
       (SELECT COUNT(*) FROM break_days WHERE business_date = cal.day AND status <> 'resolved'),
       (SELECT COUNT(*) FROM break_register WHERE first_seen = cal.day),
       (SELECT COUNT(*) FROM break_register WHERE resolved_on = cal.day),
       (SELECT COUNT(*) FROM position_gaps WHERE day = cal.day),
       (SELECT COUNT(*) FROM cash_gaps WHERE day = cal.day)
FROM calendar AS cal
ORDER BY cal.day
"""
COLUMNS = ["business_date", "books_due", "custodian_received", "matched_today", "breaks_open", "breaks_new",
           "breaks_closed", "completeness_ok", "positions_tie", "cash_ties"]


def run_log(con):
    con.executescript(Path("sql/controls.sql").read_text(encoding="utf-8"))
    rows = []
    for (day, books_due, received, matched, on_list, matched_today, open_, new, closed,
         position_gaps, cash_gaps) in con.execute(PER_DAY):
        yes = lambda ok: "yes" if ok else "no"
        rows.append(dict(zip(COLUMNS, [day, books_due, received, matched_today, open_, new, closed,
                                       yes(books_due + received == matched + on_list),
                                       yes(position_gaps == 0), yes(cash_gaps == 0)])))
    return rows


if __name__ == "__main__":
    con = sqlite3.connect(DB)
    rows = run_log(con)
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Controls for {len(rows)} business days, {rows[0]['business_date']} to {rows[-1]['business_date']}:")
    for column, what in (("completeness_ok", "completeness: every due record matched or on the break list"),
                         ("positions_tie", "positions: books minus custodian = shares on the break list"),
                         ("cash_ties", "cash: books minus custodian = break list + accepted rounding")):
        passed = sum(r[column] == "yes" for r in rows)
        print(f"  {what}: passed on {passed} of {len(rows)} days")
    print(f"Run log: {LOG} ({len(rows)} rows)")
    failed = [(r["business_date"], c) for r in rows for c in COLUMNS[-3:] if r[c] == "no"]
    if failed:
        raise SystemExit(f"Control failed: {failed[0][1]} on {failed[0][0]} ({len(failed)} failures in all)")