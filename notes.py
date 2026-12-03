"""Phase 7: Claude drafts an investigation note for the largest open break of each type; a checker verifies them.

Code computes every fact. Claude only writes, and must cite a fact for every number and date it uses.
check_notes.py compares each note with its facts and sends the problems back, at most three rounds.
Only notes that pass are saved (output/notes.json); every round is logged (output/notes_log.json).
A person still investigates and closes the break: a note is where the work starts, not a decision.

    .venv\\Scripts\\python notes.py                     the last business day (uses the API: a few US cents)
    .venv\\Scripts\\python notes.py --date 2026-10-16   another business day
"""
import json
import os
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

import anthropic
from dotenv import load_dotenv

import check_notes
import config

load_dotenv()   # reads ANTHROPIC_API_KEY from the .env file
OUTPUT = Path("output")
MAX_ROUNDS = 3
REASONS = {"CLAC": "the seller has not delivered the shares", "CMON": "the buyer has not paid"}


def money(cents, currency):
    return f"{currency} {abs(cents) / 100:,.2f}"


def largest_of_each_type(con, day):
    """The break ids the report shows in Exhibit 4: the largest open break of each type, largest first."""
    return [b for (b,) in con.execute(
        "SELECT break_id FROM (SELECT break_id, value_usd, ROW_NUMBER() OVER "
        "(PARTITION BY break_type ORDER BY value_usd DESC) AS nth FROM break_days "
        "WHERE business_date = ? AND status <> 'resolved') WHERE nth = 1 ORDER BY value_usd DESC", (day,))]


def build_facts(con, day, break_ids):
    """For each break, the facts Claude may use, each with a name, a label and the exact text to copy."""
    db = con.cursor()
    db.row_factory = sqlite3.Row
    one = lambda sql, *p: db.execute(sql, p).fetchone()
    pack = {}
    for break_id in break_ids:
        k = one("SELECT d.*, a.fund_name, r.first_seen FROM break_days AS d "
                "JOIN accounts AS a ON a.account_id = d.account_id JOIN break_register AS r ON r.break_id = d.break_id "
                "WHERE d.break_id = ? AND d.business_date = ?", break_id, day)
        b = one("SELECT * FROM books WHERE record_id = ?", k["books_record"])
        c = one("SELECT * FROM custodian WHERE record_id = ?", k["custodian_record"])
        s = one("SELECT * FROM securities WHERE isin = ?", k["isin"])
        label, owner, meaning, _ = config.BREAK_TYPES[k["break_type"]]
        facts = []

        def add(name, what, display):
            if display not in (None, ""):
                facts.append({"name": name, "label": what, "display": str(display)})

        add("break_type", "Type of break", f"{label}: {meaning}")
        add("owner", "Team that owns this type of break", owner)
        add("side", "Where the records are", {"books": "in the books only", "custodian": "at the custodian only",
                                              "both": "on both sides, but they disagree"}[k["side"]])
        add("fund", "Fund", k["fund_name"])
        add("account", "Fund's account code", k["account_id"])
        if s:
            add("security", "Security", s["name"])
            add("ticker", "Ticker", s["ticker"])
            add("isin", "ISIN", s["isin"])
        add("first_seen", "First on the break list", k["first_seen"])
        add("age", "Open for", f"{k['age_days']} business day{'' if k['age_days'] == 1 else 's'}")
        add("value_usd", "Size of the break in USD", f"USD {k['value_usd']:,.0f}")
        if k["qty_diff"]:
            add("qty_diff", "Difference in shares between the books and the custodian", f"{abs(k['qty_diff']):,} shares")
        if k["amount_diff_cents"]:
            add("amount_diff", "Difference in cash between the books and the custodian",
                money(k["amount_diff_cents"], k["currency"]))
        for side, r, day_label in (("books", b, "Booked on"), ("custodian", c, "Settled at the custodian on")):
            if r is None:
                continue
            add(f"{side}_record", f"{side.capitalize()} record id", r["record_id"])
            add(f"{side}_type", f"{side.capitalize()} transaction type", r["txn_type"])
            add(f"{side}_reference", f"{side.capitalize()} reference", r["reference"])
            if r["quantity"] is not None:
                add(f"{side}_shares", f"Shares in the {side} record", f"{abs(r['quantity']):,} shares")
            if r["amount_cents"]:
                add(f"{side}_cash", f"Cash in the {side} record", money(r["amount_cents"], r["currency"]))
            if r["price"] is not None:
                add(f"{side}_rate" if r["txn_type"] == "FX" else f"{side}_price",
                    f"{'FX rate' if r['txn_type'] == 'FX' else 'Price'} in the {side} record",
                    f"{r['price']:.4f}" if r["txn_type"] == "FX" else f"{r['price']:.2f}")
            if r["tax_rate"] is not None:
                add(f"{side}_tax_rate", "Withholding tax rate the books expected" if side == "books"
                    else "Withholding tax rate the custodian applied", f"{r['tax_rate']:.0%}")
            add(f"{side}_due", f"Due to settle on ({side})", r["settle_date"])
            add(f"{side}_date", day_label, r["business_date"])

        # What the code can work out for each type, so the AI never has to calculate
        t = k["break_type"]
        if t == "TIMING":
            p = one("SELECT reason, COUNT(*) AS days FROM pending WHERE account_id = ? AND reference = ? "
                    "AND business_date <= ?", b["account_id"], b["reference"], day)
            add("pending_reason", "Custodian's pending report says", f"{p['reason']}: {REASONS[p['reason']]}")
            add("days_pending", "Days on the custodian's pending report", f"{p['days']} business days")
        if t == "DUPLICATE":
            twin = one("SELECT m.record_id, m.matched_on FROM books AS x JOIN matched AS m ON m.record_id = x.record_id "
                       "WHERE x.account_id = ? AND x.reference = ? AND x.record_id <> ?",
                       b["account_id"], b["reference"], b["record_id"])
            add("twin_record", "The other books record with the same reference, already matched", twin["record_id"])
            add("twin_matched_on", "Matched on", twin["matched_on"])
        if t == "MISSING" and c is None:
            add("custodian_status", "At the custodian", "no settled record and no pending instruction")
        if t == "CORP_ACTION" and c["txn_type"] == "SPLIT":
            held = one("SELECT quantity FROM holdings WHERE account_id = ? AND isin = ? AND business_date = "
                       "(SELECT MAX(business_date) FROM holdings WHERE business_date < ?)",
                       c["account_id"], c["security_id"], c["settle_date"])["quantity"]
            add("custodian_position_before", "Shares the custodian held the day before", f"{held:,} shares")
            if held == c["quantity"]:
                add("split_ratio", "New shares equal the holding, as in a split of", "2-for-1")
        if t == "TAX":
            gross = round(b["amount_cents"] / (1 - b["tax_rate"]))
            add("gross_dividend", "Dividend before tax (from the books)", money(gross, b["currency"]))
            add("extra_tax", "Extra tax at the custodian's rate", money(round(gross * (c["tax_rate"] - b["tax_rate"])),
                                                                         b["currency"]))
        if t == "FX":
            leg = one("SELECT * FROM books WHERE account_id = ? AND reference = ? AND currency <> 'USD'",
                      b["account_id"], b["reference"])
            add("foreign_leg", "The other leg of the deal (agrees on both sides)", money(leg["amount_cents"], leg["currency"]))
            add("rate_gap", "Difference between the two rates", f"{abs(b['price'] - c['price']):.4f}")
        if t == "QUANTITY":
            add("share_ratio", "Books shares divided by custodian shares", f"{abs(b['quantity'] / c['quantity']):.2f} times")
        if t == "FEE":
            weekday = date.fromisoformat(c["business_date"]).weekday()
            add("fee_kind", "Kind of fee", "weekly transaction charges" if weekday == 4 else "monthly safekeeping fee")
        pack[break_id] = facts
    return pack


def parse(text):
    """'### B000146' starts a note; returns {break id: note}."""
    notes, current = {}, None
    for line in text.splitlines():
        if line.startswith("### "):
            current = line[4:].strip()
            notes[current] = ""
        elif current:
            notes[current] = (notes[current] + " " + line.strip()).strip()
    return notes


def ask_claude(system, messages):
    """Send the conversation so far; return the text and the token counts."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        raise SystemExit("No API key found. Put a line ANTHROPIC_API_KEY=... in a .env file in the project folder.")
    response = anthropic.Anthropic().messages.create(
        model=config.NOTES_MODEL, max_tokens=4000, system=system, messages=messages)
    text = "".join(block.text for block in response.content if block.type == "text")
    u = response.usage
    return text, {"input": u.input_tokens, "cache_write": u.cache_creation_input_tokens or 0,
                  "cache_read": u.cache_read_input_tokens or 0, "output": u.output_tokens,
                  "stop_reason": response.stop_reason}


if __name__ == "__main__":
    con = sqlite3.connect("data/recon.db")
    days = [d for (d,) in con.execute("SELECT day FROM calendar ORDER BY day")]
    day = sys.argv[sys.argv.index("--date") + 1] if "--date" in sys.argv else days[-1]
    for old in ("notes.json", "notes_log.json", "notes_facts.json"):   # a failed run leaves no old notes behind
        (OUTPUT / old).unlink(missing_ok=True)
    break_ids = largest_of_each_type(con, day)
    facts = build_facts(con, day, break_ids)
    (OUTPUT / "notes_facts.json").write_text(json.dumps(facts, indent=1), encoding="utf-8")   # what the AI was given
    system = [{"type": "text", "text": Path("prompts/notes.md").read_text(encoding="utf-8")},
              {"type": "text", "text": "FACTS:\n" + json.dumps([{"break_id": b, "facts": facts[b]} for b in break_ids],
                                                                indent=1),
               "cache_control": {"type": "ephemeral"}}]
    messages = [{"role": "user", "content": f"Write the {len(break_ids)} investigation notes for {day}."}]
    log = []
    for round_no in range(1, MAX_ROUNDS + 1):
        text, usage = ask_claude(system, messages)
        notes = parse(text)
        problems = check_notes.check(notes, facts)
        if usage["stop_reason"] != "end_turn":
            problems.append(f"The reply did not finish normally (stop reason: {usage['stop_reason']}).")
        log.append({"round": round_no, "time": datetime.now().isoformat(timespec="seconds"),
                    "passed": not problems, "problems": problems, "tokens": usage, "text": text})
        (OUTPUT / "notes_log.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
        print(f"Round {round_no}: {len(problems)} problem(s)   tokens in {usage['input']}, cache write "
              f"{usage['cache_write']}, cache read {usage['cache_read']}, out {usage['output']}")
        for p in problems:
            print("   -", p)
        if not problems:
            break
        messages += [{"role": "assistant", "content": text},
                     {"role": "user", "content": "A program checked your notes against the facts and found these "
                      "problems:\n- " + "\n- ".join(problems) + "\n\nRewrite all the notes and fix every problem. "
                      "Keep what was correct. Follow all the rules. Return only the notes."}]
    if problems:
        raise SystemExit(f"FAILED after {MAX_ROUNDS} rounds: no notes saved. See output/notes_log.json.")
    (OUTPUT / "notes.json").write_text(json.dumps({"date": day, "model": config.NOTES_MODEL, "notes": notes},
                                                  indent=1), encoding="utf-8")
    print(f"PASSED in round {round_no}: {len(notes)} notes -> output/notes.json. Run report.py to show them.")
    