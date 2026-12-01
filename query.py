"""Run any SQL query against the database and print the result as a table. The database is opened
read-only, so a query can never change it:

    .venv\\Scripts\\python query.py "SELECT txn_type, COUNT(*) FROM books GROUP BY txn_type"
"""
import sqlite3
import sys

con = sqlite3.connect("file:data/recon.db?mode=ro", uri=True)
cursor = con.execute(sys.argv[1])
rows = [[col[0] for col in cursor.description]] + [["" if v is None else str(v) for v in row] for row in cursor]
widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
for row in rows:
    print("  ".join(value.rjust(width) for value, width in zip(row, widths)))