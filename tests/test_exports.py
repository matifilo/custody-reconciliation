"""The Power BI dashboard reads output/powerbi/ by column name, so the names are a contract.

Run from the project folder:  .venv\\Scripts\\python -m pytest
These tests read the committed files, so a change that renames or drops a column fails here, not in the dashboard.
"""
import csv
from pathlib import Path

import pytest

import export_powerbi

FILES = Path(__file__).parent.parent / "output" / "powerbi"


def read(name):
    with (FILES / f"{name}.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


@pytest.mark.parametrize("name", list(export_powerbi.CONTRACT))
def test_each_power_bi_file_has_its_contract_columns(name):
    with (FILES / f"{name}.csv").open(encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    assert header == export_powerbi.CONTRACT[name]


def test_the_files_agree_with_each_other():
    last_run = read("fact_runs")[-1]
    open_breaks = [r for r in read("fact_breaks")
                   if r["business_date"] == last_run["business_date"] and r["status"] != "resolved"]
    assert int(last_run["breaks_open"]) == len(open_breaks)
    assert {r["code"] for r in read("dim_break_type")} >= {r["break_type"] for r in read("fact_breaks")}


def test_the_detail_files_describe_the_same_breaks():
    register = read("dim_break")
    assert sorted(r["break_id"] for r in register) == sorted({r["break_id"] for r in read("fact_breaks")})   # each once
    sides = {}
    for r in read("fact_break_records"):
        sides.setdefault(r["break_id"], []).append(r["side"])
    for r in register:   # a break on both sides has two records, a one-sided break one
        assert sorted(sides[r["break_id"]]) == (["books", "custodian"] if r["side"] == "both" else [r["side"]])
    on_the_list = {(r["break_id"], r["business_date"]) for r in read("fact_breaks") if r["status"] != "resolved"}
    noted = [r for r in register if r["ai_note"]]
    assert noted, "no AI note survived the checker: run notes.py again"
    assert all((r["break_id"], r["ai_note_date"]) in on_the_list for r in noted)


def test_the_four_eyes_log_says_why_a_line_was_rejected():
    for r in read("fact_resolutions"):
        assert (r["applied"] == "yes") == (r["rejected_because"] == "")
        if r["applied"] == "yes" and r["action"] == "resolve":
            assert r["approved_by"] not in ("", r["prepared_by"])   # closed by one person, approved by another