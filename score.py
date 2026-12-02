"""Phase 5: score the engine against the answer key, data/ground_truth.csv (the engine never reads it).

For every planted break: was it found, with the right type, first seen on the right day, and cleared on the
right day (or still open at the end, if it never clears)? For every look-alike: was it wrongly flagged?
And how many records were flagged that nothing was planted on (false breaks)?
Writes output/scorecard.csv (one row per planted item) and output/score_summary.csv (the totals).

    .venv\\Scripts\\python score.py              score the last run (match.py, then classify.py)
    .venv\\Scripts\\python score.py --each-pass  match again with 1 pass, 2 passes, ... and score each
"""
import csv
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import classify
import match

OUTPUT = Path("output")
with open("data/ground_truth.csv", encoding="utf-8", newline="") as f:
    TRUTH = list(csv.DictReader(f))


def records(t):
    return [r for r in (t["books_records"] + ";" + t["custodian_records"]).split(";") if r]


def false_breaks(con):
    """Records on the break list on any day that nothing was planted on."""
    planted = {r for t in TRUTH for r in records(t)}
    flagged = {r for row in con.execute("SELECT books_record, custodian_record FROM breaks") for r in row if r}
    return flagged, len(flagged - planted)


def score(con):
    """One row per planted item, checked against the break register."""
    break_of = dict(con.execute("SELECT books_record, break_id FROM break_days WHERE books_record IS NOT NULL "
                                "UNION SELECT custodian_record, break_id FROM break_days "
                                "WHERE custodian_record IS NOT NULL"))
    register = {r[0]: r for r in con.execute("SELECT break_id, break_type, first_seen, last_seen FROM break_register")}
    next_day = dict(con.execute("SELECT day, LEAD(day) OVER (ORDER BY day) FROM calendar"))
    yes = lambda ok: "yes" if ok else "no"
    rows = []
    for t in TRUTH:
        found = sorted({break_of[r] for r in records(t) if r in break_of})
        row = {"ground_truth_id": t["gt_id"], "kind": t["kind"], "planted_type": t["type"], "found": yes(found),
               "break_id": ";".join(found), "found_type": "", "correct_type": "", "right_first_day": "",
               "right_clear_day": ""}
        if found and t["kind"] == "break":
            _, found_type, first_seen, last_seen = register[found[0]]
            cleared_on = next_day[last_seen] or ""   # the next business day after it was last listed
            row.update(found_type=found_type, correct_type=yes(found_type == t["type"] and len(found) == 1),
                       right_first_day=yes(first_seen == t["first_day"]),
                       right_clear_day=yes(cleared_on == t["clears_on"]))
        rows.append(row)
    return rows


def write(rows, n_false):
    breaks = [r for r in rows if r["kind"] == "break"]
    look = [r for r in rows if r["kind"] == "look-alike"]
    count = lambda rs, col: sum(r[col] == "yes" for r in rs)
    summary = {"breaks": len(breaks), "found": count(breaks, "found"), "right_type": count(breaks, "correct_type"),
               "right_first_day": count(breaks, "right_first_day"), "right_clear_day": count(breaks, "right_clear_day"),
               "look_alikes": len(look), "look_alikes_flagged": count(look, "found"), "false_breaks": n_false}
    OUTPUT.mkdir(exist_ok=True)
    for path, data in ((OUTPUT / "scorecard.csv", rows), (OUTPUT / "score_summary.csv", [summary])):
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, list(data[0]))
            writer.writeheader()
            writer.writerows(data)
    return summary


if __name__ == "__main__":
    con = sqlite3.connect(match.DB)
    if "--each-pass" in sys.argv:
        planted = {t["gt_id"]: (t["kind"], set(records(t))) for t in TRUTH}
        print(f"{'After pass':<16}{'Breaks found':>14}{'Look-alikes flagged':>22}{'False breaks':>15}")
        for n, (name, _) in enumerate(match.PASSES, 1):
            match.reconcile(con, n)
            flagged, n_false = false_breaks(con)
            hits = Counter(kind for kind, recs in planted.values() if recs & flagged)
            totals = Counter(kind for kind, _ in planted.values())
            found = f"{hits['break']} of {totals['break']}"
            look = f"{hits['look-alike']} of {totals['look-alike']}"
            print(f"{str(n) + ' ' + name:<16}{found:>14}{look:>22}{n_false:>15}")
        classify.classify(con, classify.read_resolutions())   # leave the full run in the database
    else:
        rows = score(con)
        summary = write(rows, false_breaks(con)[1])
        print(f"{'Planted break':<14}{'planted':>8}{'found':>7}{'right type':>12}{'right first day':>17}"
              f"{'right clear day':>17}")
        by_type = {}
        for r in rows:
            if r["kind"] == "break":
                by_type.setdefault(r["planted_type"], []).append(r)
        for type_, rs in list(by_type.items()) + [("All breaks", [r for rs in by_type.values() for r in rs])]:
            count = lambda col: sum(r[col] == "yes" for r in rs)
            print(f"{type_:<14}{len(rs):>8}{count('found'):>7}{count('correct_type'):>12}"
                  f"{count('right_first_day'):>17}{count('right_clear_day'):>17}")
        print(f"Look-alikes wrongly flagged: {summary['look_alikes_flagged']} of {summary['look_alikes']}")
        print(f"False breaks (records flagged that nothing was planted on): {summary['false_breaks']}")
        print(f"Wrote {OUTPUT / 'scorecard.csv'} and {OUTPUT / 'score_summary.csv'}")