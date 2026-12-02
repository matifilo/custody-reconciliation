"""Phase 5: run the whole engine on five fresh seeds and score each one.

Each seed is a different month: other trades, other amounts, other records planted. The engine runs
unchanged, from generate.py to controls.py, in a temporary copy of the code; this folder is not touched.
I wrote both the data and the rules, so this shows the score is not luck of one month. It cannot show
that the engine catches a kind of break nobody planted.

    .venv\\Scripts\\python seeds.py
"""
import csv
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SEEDS = [1, 2, 3, 4, 5]
STEPS = ["generate.py", "load.py", "match.py", "classify.py", "score.py", "controls.py"]

print(f"{'Seed':<6}{'found':>11}{'right type':>12}{'right days':>12}{'look-alikes flagged':>21}"
      f"{'false breaks':>14}{'controls':>10}")
for seed in SEEDS:
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp)
        for path in list(Path(".").glob("*.py")) + list(Path("sql").glob("*.sql")):
            (copy / path).parent.mkdir(exist_ok=True)
            shutil.copy(path, copy / path)
        config = (copy / "config.py").read_text(encoding="utf-8")
        (copy / "config.py").write_text(re.sub(r"^SEED = \d+", f"SEED = {seed}", config, flags=re.M),
                                        encoding="utf-8")
        for step in STEPS:   # controls.py stops with an error if a control fails, and so does this
            result = subprocess.run([sys.executable, step], cwd=copy, capture_output=True, text=True)
            if result.returncode != 0:
                raise SystemExit(f"Seed {seed}: {step} failed\n{result.stdout}{result.stderr}")
        with (copy / "output/score_summary.csv").open(encoding="utf-8") as f:
            s = next(csv.DictReader(f))
    right_days = min(int(s["right_first_day"]), int(s["right_clear_day"]))
    print(f"{seed:<6}{s['found'] + ' of ' + s['breaks']:>11}{s['right_type']:>12}{right_days:>12}"
          f"{s['look_alikes_flagged'] + ' of ' + s['look_alikes']:>21}{s['false_breaks']:>14}{'passed':>10}")