"""Phase 8: write the files the Power BI dashboard reads, output/powerbi/, as a star schema.

Facts, one row per event:       fact_breaks, fact_matches, fact_runs, fact_scorecard
Dimensions, one row per thing:  dim_security, dim_account, dim_break_type, dim_date
For the break detail page:      dim_break (one row per break, with its checked AI note), fact_break_records
                                (the records behind each break), fact_resolutions (each line people logged, and
                                whether the four-eyes rule applied or rejected it)
Run it after controls.py and score.py. The column names are a contract with the dashboard:
tests/test_exports.py checks every file still has them. Dates are YYYY-MM-DD, decimals use a point.

    .venv\\Scripts\\python export_powerbi.py
"""
import csv
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import check_notes
import classify
import config
import controls
import notes

OUT = Path("output/powerbi")
CONTRACT = {
    "fact_breaks": ["break_id", "business_date", "first_seen", "account_id", "isin", "break_type", "side",
                    "qty_diff", "amount_diff_usd", "value_usd", "age_days", "age_bucket", "status",
                    "resolution_reason", "resolved_on"],
    "fact_matches": ["match_id", "business_date", "account_id", "isin", "match_pass", "records_books",
                     "records_custodian", "amount_usd"],
    "fact_runs": ["run_id", "business_date", "records_books", "records_custodian", "matched", "breaks_new",
                  "breaks_open", "breaks_cleared", "completeness_ok", "positions_tie", "cash_ties", "totals_tie"],
    "fact_scorecard": ["ground_truth_id", "kind", "planted_type", "found", "found_type", "correct_type",
                       "break_id", "right_first_day", "right_clear_day"],
    "dim_security": ["isin", "ticker", "name", "asset_class", "currency", "market"],
    "dim_account": ["account_id", "fund_name", "custodian", "base_currency"],
    "dim_break_type": ["code", "label", "description", "typical_owner", "first_check", "auto_clears"],
    "dim_date": ["date", "is_business_day", "week", "month", "weekday"],
    "dim_break": ["break_id", "fund_name", "security", "break_type_label", "owner", "side", "first_seen", "status",
                  "resolved_on", "resolution_reason", "ai_note", "ai_note_date"],
    "fact_break_records": ["break_id", "side", "record_id", "business_date", "txn_type", "reference", "security_id",
                           "quantity", "price", "currency", "amount", "trade_date", "settle_date", "tax_rate",
                           "source_file"],
    "fact_resolutions": ["break_id", "action", "on_date", "note", "prepared_by", "approved_by", "applied",
                         "rejected_because"],
}
SQL = {
    # one row per break per day it is on the list (status says whether a person has closed it)
    "fact_breaks": """
        SELECT d.break_id, d.business_date, r.first_seen, d.account_id, d.isin, d.break_type, d.side, d.qty_diff,
               ROUND(d.amount_diff_cents / 100.0 * fx.usd_rate, 2), d.value_usd, d.age_days, d.age_bucket,
               d.status, r.resolution_reason, r.resolved_on
        FROM break_days AS d
        JOIN break_register AS r ON r.break_id = d.break_id
        JOIN fx_rates AS fx ON fx.date = d.business_date AND fx.currency = d.currency
        ORDER BY d.business_date, d.break_id""",
    # one row per match: its books record, how many custodian records, which pass, and its size in USD
    "fact_matches": """
        SELECT m.match_id, m.matched_on, b.account_id, COALESCE(s.isin, b.security_id), m.pass, 1,
               (SELECT COUNT(*) FROM matched AS x WHERE x.match_id = m.match_id AND x.record_id <> m.match_id),
               ROUND(ABS(b.amount_cents) / 100.0 * fx.usd_rate, 2)
        FROM matched AS m
        JOIN books AS b ON b.record_id = m.record_id
        LEFT JOIN securities AS s ON s.ticker = b.security_id
        JOIN fx_rates AS fx ON fx.date = m.matched_on AND fx.currency = b.currency
        ORDER BY m.matched_on, m.match_id""",
    "dim_security": "SELECT isin, ticker, name, asset_class, currency, market FROM securities ORDER BY isin",
    "dim_account": "SELECT account_id, fund_name, custodian, base_currency FROM accounts ORDER BY account_id",
    # one row per break, as its last day on the list left it; tables() swaps the type code for its label and owner
    "dim_break": """
        SELECT r.break_id, a.fund_name, COALESCE(s.name || ' (' || s.ticker || ')', 'Cash'), r.break_type, r.side,
               r.first_seen, r.status, r.resolved_on, r.resolution_reason
        FROM break_register AS r
        JOIN accounts AS a ON a.account_id = r.account_id
        LEFT JOIN securities AS s ON s.isin = r.isin
        ORDER BY r.break_id""",
    # the records behind each break: its books record, its custodian record, or both (the two sides share one layout)
    "fact_break_records": """
        WITH records AS (SELECT 'books' AS side, * FROM books UNION ALL SELECT 'custodian', * FROM custodian)
        SELECT r.break_id, x.side, x.record_id, x.business_date, x.txn_type, x.reference, x.security_id, x.quantity,
               x.price, x.currency, ROUND(x.amount_cents / 100.0, 2), x.trade_date, x.settle_date, x.tax_rate,
               x.source_file
        FROM break_register AS r
        JOIN records AS x ON x.record_id IN (r.books_record, r.custodian_record)
        ORDER BY r.break_id, x.side""",
}


def approved_notes(con):
    """The saved AI notes, checked again against the data, as the report does: ({break id: text}, their day).
    If the data changed since they were written, they are left out rather than shown stale."""
    path = Path("output/notes.json")
    if not path.exists():
        return {}, None
    saved = json.loads(path.read_text(encoding="utf-8"))
    if check_notes.check(saved["notes"], notes.build_facts(con, saved["date"], list(saved["notes"]))):
        return {}, None
    return {break_id: check_notes.plain(text) for break_id, text in saved["notes"].items()}, saved["date"]


def tables(con):
    """Every table of the contract, as a list of rows."""
    data = {name: con.execute(sql).fetchall() for name, sql in SQL.items()}
    data["fact_runs"] = [
        ["R" + r["business_date"].replace("-", ""), r["business_date"], r["books_due"], r["custodian_received"],
         r["matched_today"], r["breaks_new"], r["breaks_open"], r["breaks_closed"], r["completeness_ok"],
         r["positions_tie"], r["cash_ties"],
         "yes" if r["positions_tie"] == r["cash_ties"] == "yes" else "no"] for r in controls.run_log(con)]
    with open("output/scorecard.csv", encoding="utf-8", newline="") as f:
        data["fact_scorecard"] = [[r[c] for c in CONTRACT["fact_scorecard"]] for r in csv.DictReader(f)]
    data["dim_break_type"] = [[code, label, meaning, owner, first_check, "yes" if code == "TIMING" else "no"]
                              for code, (label, owner, meaning, first_check) in config.BREAK_TYPES.items()]
    business_days = {d for (d,) in con.execute("SELECT day FROM calendar")}
    data["dim_date"] = []
    day = config.START
    while day <= config.END:   # every calendar day, so Power BI can mark it as a date table
        data["dim_date"].append([day.isoformat(), "yes" if day.isoformat() in business_days else "no",
                                 day.isocalendar().week, day.strftime("%Y-%m"), day.strftime("%A")])
        day += timedelta(days=1)
    ai_notes, notes_day = approved_notes(con)
    register = []
    for break_id, fund, security, code, *rest in data["dim_break"]:   # rest: side ... resolution_reason, as they are
        label, owner = config.BREAK_TYPES[code][:2]
        note = ai_notes.get(break_id)
        register.append([break_id, fund, security, label, owner, *rest, note, notes_day if note else None])
    data["dim_break"] = register
    data["fact_resolutions"] = []
    for row in classify.read_resolutions():   # every line people logged, applied or rejected, with the reason
        why = classify.problem(con, row)
        data["fact_resolutions"].append([row[c].strip() for c in classify.COLUMNS] + ["no" if why else "yes", why])
    return data


if __name__ == "__main__":
    con = sqlite3.connect("data/recon.db")
    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows in tables(con).items():
        with (OUT / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(CONTRACT[name])
            writer.writerows(["" if v is None else v for v in row] for row in rows)
        print(f"  {name + '.csv':<22}{len(rows):>6,} rows")
    print(f"Power BI files in {OUT}")