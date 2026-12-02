"""The Power BI dashboard reads output/powerbi/ by column name, so the names are a contract.

Run from the project folder:  .venv\\Scripts\\python -m pytest
These tests read the committed files, so a change that renames or drops a column fails here, not in the dashboard.
"""
import csv
from pathlib import Path

import pytest

import export_powerbi

FILES = Path(__file__).parent.parent / "output" / "powerbi"


@pytest.mark.parametrize("name", list(export_powerbi.CONTRACT))
def test_each_power_bi_file_has_its_contract_columns(name):
    with (FILES / f"{name}.csv").open(encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    assert header == export_powerbi.CONTRACT[name]


def test_the_files_agree_with_each_other():
    read = lambda name: list(csv.DictReader((FILES / f"{name}.csv").open(encoding="utf-8", newline="")))
    last_run = read("fact_runs")[-1]
    open_breaks = [r for r in read("fact_breaks")
                   if r["business_date"] == last_run["business_date"] and r["status"] != "resolved"]
    assert int(last_run["breaks_open"]) == len(open_breaks)
    assert {r["code"] for r in read("dim_break_type")} >= {r["break_type"] for r in read("fact_breaks")}
    