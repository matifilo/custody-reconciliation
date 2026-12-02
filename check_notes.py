"""Phase 7: check the AI's investigation notes against the facts they were written from.

Plain code, so it gives the same answer every time and costs nothing. check(notes, facts) returns a list of
problems; an empty list means the notes pass. notes.py and report.py both use it.
"""
import re

CITATION = re.compile(r"\[F:(\w+)\]")
# Facts that are names, not numbers: they may be written without a citation (but only these, only this break's)
IDENTIFIERS = ("books_record", "custodian_record", "twin_record", "books_reference", "custodian_reference",
               "account", "isin", "ticker")


def plain(text):
    """The note without its citations, as the report shows it."""
    return re.sub(r"\s*\[F:\w+\]", "", text).strip()


def check(notes, facts):
    """notes: {break id: text}; facts: {break id: [{name, label, display}, ...]}. Returns the problems found."""
    problems = [f"{b}: there is no such break in the facts; write notes only for the breaks given"
                for b in notes if b not in facts]
    for break_id, items in facts.items():
        note = notes.get(break_id)
        if note is None:
            problems.append(f"{break_id}: the note is missing")
            continue
        display = {f["name"]: f["display"] for f in items}
        words = len(plain(note).split())
        if not 30 <= words <= 100:
            problems.append(f"{break_id}: the note has {words} words; write 40 to 90")
        if re.search(r"[<>*#`]", note):
            problems.append(f"{break_id}: plain text only, no HTML, bold, code or headings")

        # 1) Every citation must name one of this break's facts, right after that fact's exact value
        spans = []   # where each correctly cited value starts, and where its citation ends
        for m in CITATION.finditer(note):
            name = m.group(1)
            before = note[:m.start()].rstrip()
            if name not in display:
                problems.append(f"{break_id}: [F:{name}] is not one of this break's facts")
            elif not before.endswith(display[name]):
                problems.append(f"{break_id}: the value right before [F:{name}] must be exactly '{display[name]}'")
            else:
                spans.append((len(before) - len(display[name]), m.end()))
        rest = note
        for start, end in reversed(spans):   # blank out each cited value with its citation, from the back
            rest = rest[:start] + " " + rest[end:]

        # 2) Blank out the record ids and other names this break's facts contain; any digit left has no source
        for name in IDENTIFIERS + ("break_id",):
            if name in display:
                rest = rest.replace(display[name], " ")
        rest = rest.replace(break_id, " ")
        for m in re.finditer(r"\S*\d\S*", rest):
            problems.append(f"{break_id}: '{m.group().strip('.,;:()')}' has no source: cite a fact for every "
                            "number and date, and mention only this break's record ids")
    return problems
    