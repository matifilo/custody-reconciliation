"""Phase 4: give every break a type, an age and a status, and apply what people logged about them.

Run it after match.py. People record what they did about a break in data/resolutions.csv: "investigate"
(with a note), or "resolve" (with the reason). A break can be closed by a person only with a reason and
the approval of a second, different person (four eyes). Lines that fail a check are rejected and listed.

    .venv\\Scripts\\python classify.py
"""
import csv
import sqlite3
from pathlib import Path

DB = Path("data/recon.db")
RESOLUTIONS = Path("data/resolutions.csv")
COLUMNS = ["break_id", "action", "on_date", "note", "prepared_by", "approved_by"]


def read_resolutions():
    """The lines people wrote in data/resolutions.csv (none if the file does not exist yet)."""
    if not RESOLUTIONS.exists():
        return []
    with RESOLUTIONS.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def problem(con, row):
    """Why a line from resolutions.csv cannot be applied, or None if it can."""
    on_list = con.execute("SELECT 1 FROM breaks WHERE COALESCE(books_record, custodian_record) = ? "
                          "AND business_date = ?", (row["break_id"], row["on_date"])).fetchone()
    if not on_list:
        return "that break is not on the break list that day"
    if row["action"] not in ("investigate", "resolve"):
        return "the action must be investigate or resolve"
    if not row["note"].strip():
        return "there is no note"
    if row["action"] == "resolve" and not row["approved_by"].strip():
        return "closing a break needs a second person's approval"
    if row["action"] == "resolve" and row["approved_by"].strip() == row["prepared_by"].strip():
        return "the person who prepared it cannot also approve it"
    return None


def classify(con, rows):
    """Check the resolutions, keep the good ones, then type, age and status every break. Returns the rejected."""
    con.execute("DROP TABLE IF EXISTS resolutions")
    con.execute(f"CREATE TABLE resolutions ({', '.join(c + ' TEXT' for c in COLUMNS)})")
    rejected = []
    for row in rows:
        why = problem(con, row)
        if why:
            rejected.append((row, why))
        else:
            con.execute(f"INSERT INTO resolutions VALUES ({', '.join('?' * len(COLUMNS))})",
                        [row[c].strip() for c in COLUMNS])
    con.executescript(Path("sql/classify.sql").read_text(encoding="utf-8"))
    con.commit()
    return rejected


if __name__ == "__main__":
    rows = read_resolutions()
    con = sqlite3.connect(DB)
    rejected = classify(con, rows)
    last = con.execute("SELECT MAX(day) FROM calendar").fetchone()[0]
    total, cleared = con.execute("SELECT COUNT(*), COUNT(resolved_on) FROM break_register").fetchone()
    print(f"Breaks this month: {total}. Closed: {cleared}. Still open on {last}: {total - cleared}")
    print(f"\nOpen on {last}, by type and age in business days:")
    print(f"  {'type':<13}{'0-1':>5}{'2-5':>5}{'>5':>5}{'total':>7}{'USD':>14}")
    for type_, a, b, c, n, usd in con.execute(
            "SELECT break_type, SUM(age_bucket = '0-1'), SUM(age_bucket = '2-5'), SUM(age_bucket = '>5'), "
            "COUNT(*), SUM(value_usd) FROM break_days WHERE business_date = ? AND status <> 'resolved' "
            "GROUP BY break_type ORDER BY SUM(value_usd) DESC", (last,)):
        print(f"  {type_:<13}{a:>5}{b:>5}{c:>5}{n:>7}{usd:>14,.0f}")
    print("\nHow breaks were closed:")
    for reason, n in con.execute("SELECT resolution_reason, COUNT(*) FROM break_register "
                                 "WHERE resolved_on IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"):
        print(f"  {n:>4}  {reason}")
    print(f"\nResolutions from {RESOLUTIONS}: {len(rows) - len(rejected)} applied, {len(rejected)} rejected")
    for row, why in rejected:
        print(f"  rejected: {row['action']} {row['break_id']} on {row['on_date']} by {row['prepared_by']}: {why}")