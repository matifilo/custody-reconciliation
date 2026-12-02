"""Tests for the checker of the AI's investigation notes. No AI is called.

Run from the project folder:  .venv\\Scripts\\python -m pytest
The fixtures are frozen copies of a real, passing run of notes.py: the notes Claude wrote (notes.json) and the
facts it was given (notes_facts.json). Each test breaks those notes in one way and checks that the checker
notices. The breaks are made by code, not by hand, so the tests work with whatever words Claude chose.
"""
import json
import re
from pathlib import Path

import check_notes

FIXTURES = Path(__file__).parent / "fixtures"
NOTES = json.loads((FIXTURES / "notes.json").read_text(encoding="utf-8"))["notes"]
FACTS = json.loads((FIXTURES / "notes_facts.json").read_text(encoding="utf-8"))
FIRST = next(iter(NOTES))   # the first break's id


def with_first_note(new_text):
    return check_notes.check(dict(NOTES, **{FIRST: new_text}), FACTS)


def test_the_real_notes_pass():
    assert list(NOTES) == list(FACTS)
    assert check_notes.check(NOTES, FACTS) == []


def test_a_wrong_number_is_caught():
    note = NOTES[FIRST]
    m = re.search(r"\d(?=[^\d]*\[F:)", note)   # the last digit before the first citation
    wrong = note[:m.start()] + str((int(m.group()) + 1) % 10) + note[m.end():]
    assert with_first_note(wrong)


def test_a_citation_to_a_fact_this_break_does_not_have_is_caught():
    assert with_first_note(re.sub(r"\[F:\w+\]", "[F:not_a_fact]", NOTES[FIRST], count=1))


def test_a_number_without_a_source_is_caught():
    assert with_first_note(NOTES[FIRST] + " About 42 more shares may be affected.")


def test_a_record_id_from_another_break_is_caught():
    other = [b for b in NOTES if b != FIRST][0]
    assert with_first_note(NOTES[FIRST] + f" Compare with {other}.")


def test_a_missing_note_and_an_extra_note_are_caught():
    last = list(NOTES)[-1]
    missing = {b: n for b, n in NOTES.items() if b != last}
    assert check_notes.check(missing, FACTS) == [f"{last}: the note is missing"]
    extra = dict(NOTES, B999999="Books record B999999 is a duplicate.")
    assert any(p.startswith("B999999") for p in check_notes.check(extra, FACTS))


def test_html_is_caught():
    assert with_first_note("<b>" + NOTES[FIRST] + "</b>")


def test_the_checker_cannot_judge_a_made_up_cause():
    # What still gets through: a cause the facts do not show, written without a number. This is why
    # a person investigates and closes every break; the note is only where the work starts.
    assert with_first_note(NOTES[FIRST] + " Certainly a system error.") == []


def test_plain_removes_the_citations_for_the_report():
    assert check_notes.plain("Gap of USD 7,885.00 [F:amount_diff] today.") == "Gap of USD 7,885.00 today."