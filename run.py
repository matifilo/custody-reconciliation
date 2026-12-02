"""Run the whole reconciliation with one command. It stops at the first step that fails, so a broken step
never feeds the next one.

    .venv\\Scripts\\python run.py           every step, including the AI notes (uses the API: a few US cents)
    .venv\\Scripts\\python run.py --no-ai   every step except the AI notes; the report keeps the saved notes
                                            as long as they still pass the checker against the data
"""
import subprocess
import sys
import time

STEPS = [
    ("generate.py", "Build the synthetic month and the answer key (same seed, same files)"),
    ("load.py", "Load every file into SQLite and check that every file ties"),
    ("match.py", "Match the books against the custodian, day by day, in five passes"),
    ("classify.py", "Give every break a type, an age and a status; apply the resolutions"),
    ("score.py", "Score the engine against the answer key"),
    ("controls.py", "Run the daily controls and write the run log"),
    ("notes.py", "Claude drafts the investigation notes and the checker verifies them (uses the API)"),
    ("export_powerbi.py", "Write the files for the Power BI dashboard"),
    ("report.py", "Lay out the daily report and print the PDF"),
]

skip = {"notes.py"} if "--no-ai" in sys.argv else set()
started = time.time()
for number, (script, what) in enumerate(STEPS, 1):
    print(f"\n[{number}/{len(STEPS)}] {what}" + (": skipped" if script in skip else f"  ({script})"), flush=True)
    if script in skip:
        continue
    result = subprocess.run([sys.executable, script])   # sys.executable: the same Python that runs this file
    if result.returncode != 0:
        raise SystemExit(f"\nStopped: {script} failed, so nothing after it was run.")
print(f"\nDone in {time.time() - started:.0f} seconds. Open output\\report.pdf")
