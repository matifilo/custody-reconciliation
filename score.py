"""Phase 3: score the engine against the answer key, data/ground_truth.csv (the engine never reads it).

A planted break is found if any of its records is on the break list on any day. A look-alike is wrongly
flagged if any of its records is. A record on the break list that nothing was planted on is a false break.

    .venv\\Scripts\\python score.py              score the last run of match.py
    .venv\\Scripts\\python score.py --each-pass  match again with 1 pass, 2 passes, ... and score each
"""
import csv
import sqlite3
import sys
from collections import Counter

import match

with open("data/ground_truth.csv", encoding="utf-8", newline="") as f:
    TRUTH = list(csv.DictReader(f))
PLANTED_ON = {}   # record id -> the answer-key row it belongs to
for t in TRUTH:
    for record_id in (t["books_records"] + ";" + t["custodian_records"]).split(";"):
        if record_id:
            PLANTED_ON[record_id] = t


def score(con):
    flagged = {r for row in con.execute("SELECT books_record, custodian_record FROM breaks") for r in row if r}
    hit = {PLANTED_ON[r]["gt_id"] for r in flagged if r in PLANTED_ON}
    planted, flagged_items = Counter(), Counter()   # (kind, type) -> how many planted / flagged
    for t in TRUTH:
        planted[t["kind"], t["type"]] += 1
        flagged_items[t["kind"], t["type"]] += t["gt_id"] in hit
    false_breaks = sum(r not in PLANTED_ON for r in flagged)
    return planted, flagged_items, false_breaks


def totals(planted, flagged_items, kind):
    return (sum(n for (k, _), n in flagged_items.items() if k == kind),
            sum(n for (k, _), n in planted.items() if k == kind))


if __name__ == "__main__":
    con = sqlite3.connect(match.DB)
    if "--each-pass" in sys.argv:
        print(f"{'After pass':<16}{'Breaks found':>14}{'Look-alikes flagged':>22}{'False breaks':>15}")
        for n, (name, _) in enumerate(match.PASSES, 1):
            match.reconcile(con, n)
            planted, flagged_items, false_breaks = score(con)
            found, n_breaks = totals(planted, flagged_items, "break")
            wrong, n_look = totals(planted, flagged_items, "look-alike")
            print(f"{f'{n} {name}':<16}{f'{found} of {n_breaks}':>14}{f'{wrong} of {n_look}':>22}{false_breaks:>15}")
    else:
        planted, flagged_items, false_breaks = score(con)
        for kind, label in (("break", "Planted breaks found"), ("look-alike", "Look-alikes wrongly flagged")):
            hits, total = totals(planted, flagged_items, kind)
            print(f"{label}: {hits} of {total}")
            for (k, type_), n in planted.items():
                if k == kind:
                    print(f"  {type_:<13}{flagged_items[k, type_]:>3} of {n}")
        print(f"False breaks (records flagged that nothing was planted on): {false_breaks}")