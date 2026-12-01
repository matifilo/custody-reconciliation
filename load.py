"""Phase 2: load every file into SQLite, and prove nothing was lost on the way.

The database is rebuilt from data/raw on every run, so a second run gives the same database.
For every file it counts the rows and adds up the shares and the cash while it reads the text,
then asks the database for the same three numbers. If any file does not tie, or the database
refuses a row, the load stops and deletes the half-built database.

    .venv\\Scripts\\python load.py
"""
import csv
import datetime as dt
import sqlite3
from decimal import Decimal
from pathlib import Path

RAW = Path("data/raw")
DB = Path("data/recon.db")

REFERENCE = {"securities.csv": "securities", "accounts.csv": "accounts", "fx_rates.csv": "fx_rates",
             "prices.csv": "prices", "opening_holdings.csv": "opening_holdings", "opening_cash.csv": "opening_cash"}
DAILY = {"books.csv": "books", "custodian.csv": "custodian", "pending.csv": "pending",
         "holdings.csv": "holdings", "cash.csv": "cash_balances"}

# The custodian names two fields its own way. One layout for both sides keeps the matching simple.
RENAME = {"client_ref": "reference", "isin": "security_id"}
RENAMED_TABLES = {"custodian", "pending"}
MONEY = {"amount": "amount_cents", "balance": "balance_cents"}


def cents(text):
    """'-1234.56' -> -123456. Decimal reads the text exactly as written; a float could not."""
    value = Decimal(text) * 100
    if value != int(value):
        raise ValueError(f"more than two decimals in an amount: {text}")
    return int(value)


def convert(column, text):
    """A value as written in the file -> the value stored in the database. A blank becomes NULL."""
    if text == "":
        return None
    if column in MONEY:
        return cents(text)
    if column == "quantity":
        return int(text)
    if column in ("price", "tax_rate", "usd_rate", "close"):
        return float(text)
    return text


def load_file(con, path, table):
    source = path.as_posix()
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        header, rows = reader.fieldnames, list(reader)

    # 1) Count what is in the file, straight from the text
    shares_in = sum(int(r["quantity"]) for r in rows if r.get("quantity"))
    money = next((c for c in header if c in MONEY), None)
    cents_in = int(sum(Decimal(r[money]) for r in rows if r[money]) * 100) if money else 0
    if table in DAILY.values():
        for r in rows:
            if r["business_date"] != path.parent.name:   # a daily file may only hold its own day
                raise SystemExit(f"{source}: a row dated {r['business_date']}")

    # 2) Insert every row, renamed and converted
    columns = [MONEY.get(c, RENAME.get(c, c) if table in RENAMED_TABLES else c) for c in header]
    values = [[convert(c, r[c]) for c in header] + [source] for r in rows]
    con.executemany(f"INSERT INTO {table} ({', '.join(columns)}, source_file) "
                    f"VALUES ({', '.join('?' * (len(columns) + 1))})", values)

    # 3) Ask the database what arrived from this file, and log whether it ties
    shares_sql = "quantity" if "quantity" in columns else "0"
    money_sql = MONEY[money] if money else "0"
    rows_db, shares_db, cents_db = con.execute(
        f"SELECT COUNT(*), COALESCE(SUM({shares_sql}), 0), COALESCE(SUM({money_sql}), 0) "
        f"FROM {table} WHERE source_file = ?", (source,)).fetchone()
    ties = (len(rows), shares_in, cents_in) == (rows_db, shares_db, cents_db)
    con.execute("INSERT INTO load_log VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (source, table, len(rows), rows_db, shares_in, shares_db, cents_in, cents_db, int(ties),
                 dt.datetime.now().isoformat(timespec="seconds")))
    return ties


DB.unlink(missing_ok=True)   # rebuild from scratch every time
con = sqlite3.connect(DB)
con.execute("PRAGMA foreign_keys = ON")   # SQLite checks REFERENCES only when this is on
loaded = False
try:
    con.executescript(Path("sql/schema.sql").read_text(encoding="utf-8"))
    files = [(RAW / name, table) for name, table in REFERENCE.items()]
    for folder in sorted(p for p in RAW.iterdir() if p.is_dir()):
        files += [(folder / name, table) for name, table in DAILY.items()]
    failed = [path.as_posix() for path, table in files if not load_file(con, path, table)]
    if failed:
        raise SystemExit(f"Load failed: {len(failed)} file(s) do not tie, e.g. {failed[0]}")
    con.commit()
    loaded = True
finally:
    con.close()
    if not loaded:
        DB.unlink(missing_ok=True)   # a failed load leaves no half-built database behind

con = sqlite3.connect(DB)
print(f"Loaded {len(files)} files into {DB}")
for table in list(REFERENCE.values()) + list(DAILY.values()):
    n_files, n_rows = con.execute("SELECT COUNT(*), SUM(rows_loaded) FROM load_log WHERE table_name = ?",
                                  (table,)).fetchone()
    print(f"  {table:<17}{n_rows:>6,} rows from {n_files} file{'s' if n_files > 1 else ''}")
print("Every file ties: the rows, shares and cash in the database are the rows, shares and cash in the file.")