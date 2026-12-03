"""Phase 6: the daily exceptions report, as HTML and PDF: where the reconciliation stands on one business day.

It reads the engine's tables and the files in output/, so every number in it comes from the engine.
Run it after match.py, classify.py, score.py and controls.py.

    .venv\\Scripts\\python report.py                     the last business day
    .venv\\Scripts\\python report.py --date 2026-10-16   any business day of the month
    .venv\\Scripts\\python report.py --html-only         no PDF (no Edge needed)
"""
import csv
import html
import json
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path
from string import Template

import check_notes
import classify
import config
import notes

con = sqlite3.connect("data/recon.db")
days = [d for (d,) in con.execute("SELECT day FROM calendar ORDER BY day")]
day = sys.argv[sys.argv.index("--date") + 1] if "--date" in sys.argv else days[-1]
if day not in days:
    raise SystemExit(f"{day} is not a business day of the reconciliation: {days[0]} to {days[-1]}")
NAVY, MID, LIGHT, SOFT, FLAG = "#0f2a44", "#7d9bb8", "#c9d3dc", "#4d5b69", "#b4461a"


def one(sql, *params):
    return con.execute(sql, params).fetchone()[0]


def long_date(iso):
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}"


def usd(value):
    return f"USD {value / 1e6:,.1f}m" if value >= 1e6 else f"USD {value:,.0f}"


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def approved_notes():
    """The AI notes that passed the checker (notes.py), checked again against today's data, by break id.
    If the data changed since they were approved, the report leaves them out rather than show stale notes."""
    path = Path("output/notes.json")
    if not path.exists():
        return {}
    saved = json.loads(path.read_text(encoding="utf-8"))
    if saved["date"] != day:
        return {}
    problems = check_notes.check(saved["notes"], notes.build_facts(con, day, list(saved["notes"])))
    if problems:
        print(f"AI notes left out: they no longer match the data ({problems[0]}). Run notes.py again.")
        return {}
    return {break_id: check_notes.plain(text) for break_id, text in saved["notes"].items()}


# 1) The day in numbers
OPEN = "FROM break_days WHERE business_date = ? AND status <> 'resolved'"
n_open, n_old, open_usd = con.execute(f"SELECT COUNT(*), SUM(age_bucket = '>5'), SUM(value_usd) {OPEN}",
                                      (day,)).fetchone()
n_old, open_usd = n_old or 0, open_usd or 0   # SUM over no rows is NULL: a day with no open break
n_new = one("SELECT COUNT(*) FROM break_register WHERE first_seen = ?", day)
n_closed = one("SELECT COUNT(*) FROM break_register WHERE resolved_on = ?", day)
matched_today = one("SELECT COUNT(DISTINCT match_id) FROM matched WHERE matched_on = ?", day)
records = one("SELECT (SELECT COUNT(*) FROM books WHERE business_date <= ?1 AND settle_date <= ?1)"
              " + (SELECT COUNT(*) FROM custodian WHERE business_date <= ?1)", day)
match_rate = one("SELECT COUNT(*) FROM matched WHERE matched_on <= ?", day) / records if records else 0
key_rows = "".join(f"<tr><td>{label}</td><td>{value}</td></tr>" for label, value in [
    ("Pairs matched today", f"{matched_today:,}"),
    ("Records matched automatically, month to date", f"{match_rate:.1%}"),
    ("Breaks open", n_open), ("New today", n_new), ("Closed today", n_closed),
    ("Open for more than 5 business days", n_old), ("Size of open breaks", usd(open_usd or 0))])

# 2) Exhibits 1 and 2: open breaks by type and age, and by fund
by_type = {t: r for t, *r in con.execute(
    f"SELECT break_type, SUM(age_bucket = '0-1'), SUM(age_bucket = '2-5'), SUM(age_bucket = '>5'), COUNT(*), "
    f"SUM(value_usd) {OPEN} GROUP BY break_type", (day,))}
type_rows = ""
for type_ in sorted(config.BREAK_TYPES, key=lambda t: -by_type.get(t, [0] * 5)[4]):   # every type, largest first
    a, b, c, n, value = by_type.get(type_, [0] * 5)
    old = f'<span class="old">{c}</span>' if c else "0"
    type_rows += (f"<tr><td>{config.BREAK_TYPES[type_][0]}</td><td>{a}</td><td>{b}</td><td>{old}</td>"
                  f"<td>{n}</td><td>{value:,.0f}</td></tr>")
type_rows += f'<tr class="total"><td>All</td><td></td><td></td><td>{n_old}</td><td>{n_open}</td><td>{open_usd or 0:,.0f}</td></tr>'
fund_rows = "".join(
    f"<tr><td>{html.escape(name)} ({account})</td><td>{n}</td><td>{old}</td><td>{value:,.0f}</td></tr>"
    for name, account, n, old, value in con.execute(
        f"SELECT a.fund_name, a.account_id, COUNT(*), SUM(d.age_bucket = '>5'), SUM(d.value_usd) FROM break_days AS d "
        f"JOIN accounts AS a ON a.account_id = d.account_id WHERE d.business_date = ? AND d.status <> 'resolved' "
        f"GROUP BY a.account_id ORDER BY SUM(d.value_usd) DESC", (day,)))

# 3) The controls, the load, the four-eyes rule and the engine's score
with open("output/run_log.csv", encoding="utf-8", newline="") as f:
    log = [r for r in csv.DictReader(f) if r["business_date"] <= day]
check = '<svg class="{0}" viewBox="0 0 16 16" width="11" height="11"><circle cx="8" cy="8" r="7.2" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="{1}" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>'
TICK, CROSS = "M4.6 8.2l2.2 2.2 4.6-4.8", "M5.5 5.5l5 5m0-5l-5 5"
lines = []
for column, what in (("completeness_ok", "Every due record matched or on the break list"),
                     ("positions_tie", "Shares: books minus custodian fully explained"),
                     ("cash_ties", "Cash: books minus custodian fully explained")):
    passed = sum(r[column] == "yes" for r in log)
    lines.append((passed == len(log), f"{what}: {passed} of {len(log)} days"))
files, tie = con.execute("SELECT COUNT(*), SUM(ties) FROM load_log").fetchone()
lines.append((files == tie, f"Every file loaded in full: {tie} of {files}"))
written = [r for r in classify.read_resolutions() if r["on_date"] <= day]
applied = one("SELECT COUNT(*) FROM resolutions WHERE on_date <= ?", day)
lines.append((True, f"Four eyes on closures: {applied} lines applied, {len(written) - applied} rejected"))
control_rows = "".join(f'<li>{check.format("ok" if ok else "no", TICK if ok else CROSS)}<span>{text}</span></li>'
                       for ok, text in lines)
with open("output/score_summary.csv", encoding="utf-8", newline="") as f:
    s = next(csv.DictReader(f))
evaluation_rows = "".join(f"<tr><td>{label}</td><td>{value}</td></tr>" for label, value in [
    ("Planted breaks found", f"{s['found']} of {s['breaks']}"), ("Right type", s["right_type"]),
    ("Right first day", s["right_first_day"]), ("Right clearing day", s["right_clear_day"]),
    ("Look-alikes wrongly flagged", f"{s['look_alikes_flagged']} of {s['look_alikes']}"),
    ("False breaks", s["false_breaks"])])

# 4) Exhibit 3: open breaks at the end of each day, stacked by age (an SVG chart drawn by hand)
counts = {d: [0, 0, 0] for d in days}
for d, bucket, n in con.execute("SELECT business_date, age_bucket, COUNT(*) FROM break_days "
                                "WHERE status <> 'resolved' GROUP BY 1, 2"):
    counts[d][["0-1", "2-5", ">5"].index(bucket)] += n
W, H, left, bottom, top = 120, 42, 7, 5, 3
step = 20 if max(map(sum, counts.values())) <= 140 else 50
peak = max(step, -(-max(map(sum, counts.values())) // step) * step)   # round the top of the axis up
slot = (W - left) / len(days)
y = lambda v: top + (peak - v) * (H - top - bottom) / peak
svg = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Open breaks per day">']
for v in range(0, peak + 1, step):
    svg.append(f'<line x1="{left}" x2="{W}" y1="{y(v):.2f}" y2="{y(v):.2f}" stroke="#e3e8ec" stroke-width=".2"/>'
               f'<text x="{left - 1.5}" y="{y(v) + .8:.2f}" font-size="2.4" text-anchor="end" fill="{SOFT}">{v}</text>')
for i, d in enumerate(days):
    x, base = left + i * slot + slot * .18, 0
    for n, colour in ((counts[d][2], NAVY), (counts[d][1], MID), (counts[d][0], LIGHT)):   # oldest at the bottom
        if n:
            svg.append(f'<rect x="{x:.2f}" y="{y(base + n):.2f}" width="{slot * .64:.2f}" '
                       f'height="{y(base) - y(base + n):.2f}" fill="{colour}"/>')
            base += n
    weight = ' font-weight="700"' if d == day else ""
    svg.append(f'<text x="{x + slot * .32:.2f}" y="{H - 2:.2f}" font-size="2.3" text-anchor="middle" '
               f'fill="{NAVY if d == day else SOFT}"{weight}>{int(d[-2:])}</text>')
    if d == day:
        svg.append(f'<text x="{x + slot * .32:.2f}" y="{y(base) - 1:.2f}" font-size="2.4" text-anchor="middle" '
                   f'fill="{NAVY}" font-weight="700">{base}</text>')
svg.append("</svg>")
chart = "".join(svg)

# 5) Exhibit 4: the largest open break of each type, with what to check, or the checked AI note (Phase 7)
notes = approved_notes()
top_rows = ""
for break_id, account, type_, age, value in con.execute(
        "SELECT break_id, account_id, break_type, age_days, value_usd FROM ("
        "  SELECT *, ROW_NUMBER() OVER (PARTITION BY break_type ORDER BY value_usd DESC) AS nth "
        "  FROM break_days WHERE business_date = ? AND status <> 'resolved') "
        "WHERE nth = 1 ORDER BY value_usd DESC", (day,)):
    label, owner, _, next_step = config.BREAK_TYPES[type_]
    tag = '<span class="tag">AI draft, checked</span> · ' if break_id in notes else ""
    text = html.escape(notes.get(break_id, next_step))
    top_rows += (f'<tr><td class="id">{break_id}</td><td>{account}</td><td>{label}</td>'
                 f'<td class="n">{age}</td><td class="n">{value:,.0f}</td>'
                 f'<td>{tag}<span class="who">Owner: {owner}</span><br>{text}</td></tr>')
if notes:
    note_heading = "Investigation note"
    note_source = ("Notes drafted by Claude from the break's facts only; a program checked every number, date and "
                   "record id against those facts. A person investigates and closes the break.")
else:
    note_heading = "What to check first"
    note_source = "The first check for each type of break, from the engine's break-type table (config.py)."
quiet = [config.BREAK_TYPES[t][0].lower() for t in config.BREAK_TYPES if t not in by_type]
if quiet:
    note_source += f" No open break on this day for: {', '.join(quiet)}."

# 6) Title, method, and the page
largest = con.execute(f"SELECT d.break_type, a.fund_name, d.value_usd FROM break_days AS d JOIN accounts AS a "
                      f"ON a.account_id = d.account_id WHERE d.business_date = ? AND d.status <> 'resolved' "
                      f"ORDER BY d.value_usd DESC LIMIT 1", (day,)).fetchone()
all_passed = all(ok for ok, _ in lines)
if largest:
    title = (f"{plural(n_open, 'break')} open on {long_date(day)}, "
             f"{n_old} of them for more than five business days")
    first = f"The largest is a {config.BREAK_TYPES[largest[0]][0].lower()} at {largest[1]}, {usd(largest[2])}. "
else:   # the first day of the month, for example: nothing is due yet
    title = f"No breaks open on {long_date(day)}"
    first = "Nothing is waiting to be investigated. "
dek = (first + f"{n_new} new and {n_closed} closed today. "
       + ("Every control has passed on every day so far: each record is matched or on the break list, "
          "and the break list explains every difference in shares and cash." if all_passed
          else "A control failed: see the controls box before using these numbers."))
method = ("Each business day the engine compares the funds' books with the custodian's reports. It pairs records in "
          "five passes (same reference and every detail; cash within the tolerance of USD 5, EUR 5 or HKD 40; a "
          "ticker translated into an ISIN; one trade settled in several deliveries; dividends, splits and fees by "
          "what they are). What is left is the break list. Each break gets a type from fixed rules, an age in "
          "business days and a status. A break closes by itself when its missing side arrives; a person can close "
          "it only with a reason and a second person's approval.")
page = Template(Path("templates/report.html").read_text(encoding="utf-8")).substitute(
    date_long=long_date(day), date_short=long_date(day)[:-5], custodian=config.CUSTODIAN, title=title, dek=dek,
    type_rows=type_rows, fund_rows=fund_rows, key_rows=key_rows, control_rows=control_rows,
    evaluation_rows=evaluation_rows, chart=chart, top_rows=top_rows, note_heading=note_heading,
    note_source=note_source, method=method, seed=config.SEED, generated=long_date(date.today().isoformat()))

html_path, pdf_path = Path("output/report.html"), Path("output/report.pdf")
html_path.write_text(page, encoding="utf-8")
pdf_path.unlink(missing_ok=True)   # never leave an old PDF behind if printing fails or is skipped
if "--html-only" in sys.argv:
    print(f"Report for {day}: {html_path} (no PDF: --html-only)")
    raise SystemExit(0)

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
with tempfile.TemporaryDirectory() as profile:
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
                    "--no-pdf-header-footer", "--virtual-time-budget=15000",
                    f"--print-to-pdf={pdf_path.resolve()}", html_path.resolve().as_uri()],
                   capture_output=True, timeout=120)
    size = -1
    for _ in range(60):   # Edge can return before the file is fully written: wait until its size stops changing
        time.sleep(0.5)
        new = pdf_path.stat().st_size if pdf_path.exists() else -1
        if new > 0 and new == size:
            break
        size = new
if not pdf_path.exists():
    raise SystemExit("Edge did not produce the PDF. Is Microsoft Edge installed in the usual place?")
print(f"Report for {day}: {html_path} and {pdf_path}")


if "--picture" in sys.argv:   # the README's picture: the top of the report as it looks on screen
    picture = Path("docs/report-page1.png")
    picture.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
                        "--hide-scrollbars", "--window-size=900,1240", "--virtual-time-budget=15000",
                        f"--screenshot={picture.resolve()}", html_path.resolve().as_uri()],
                       capture_output=True, timeout=120)
        for _ in range(60):
            if picture.exists() and picture.stat().st_size > 0:
                break
            time.sleep(0.5)
    print(f"Picture for the README: {picture}")