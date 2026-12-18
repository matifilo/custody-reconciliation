# Custody reconciliation engine

This engine reconciles three funds' records against their custodian's statements every business day, for securities and cash, under US, European and Hong Kong settlement rules. Every break (a difference between the two sides) gets a type, an age and an owner, daily controls confirm that nothing was lost, and a two-page exceptions report shows each open break's age and value. For the largest open break of each type, AI drafts an investigation note for the break's owner.

The data is synthetic and fictional, because no real custody data is public: a generator made one month (October 2026) and **planted 164 breaks and 60 look-alikes on purpose**, with an answer key the engine never reads. That turns "it seems to work" into a score:

| Result | What was measured |
|---:|:---|
| **164&nbsp;of&nbsp;164** | planted breaks found, each with the right type, first day and clearing day |
| **0&nbsp;of&nbsp;60** | look-alikes wrongly flagged as breaks |
| **0** | false breaks: records flagged where nothing was planted |
| **5&nbsp;of&nbsp;5** | fresh months (seeds 1 to 5) with the same score |
| **22&nbsp;of&nbsp;22** | business days on which all three daily controls passed: completeness, shares and cash |
| **94.6%** | of records matched automatically, month to date. Every record left unmatched belongs to a planted break: far more breaks than real books have, on purpose |
| **43** | automated tests, a few seconds to run, no API key needed |

The engine is written in Python and SQL, and a Power BI dashboard reads its output. Its Overview page, on the last day of the test month:

[![The dashboard's Overview page: 121 open breaks on 30 October, worth USD 101.1M](docs/dashboard-overview.png)](docs/custody-reconciliation-dashboard.pdf)

**[The dashboard, all five pages (PDF)](docs/custody-reconciliation-dashboard.pdf)** · **[The daily report (PDF, 2 pages)](output/report.pdf)** · **[The business case (PDF, 1 page)](docs/business-case.pdf)** · [Run it yourself](#run-it-yourself) · [Decisions log](docs/decisions.md)

## Why I built it

Every business day, a fund administrator has to prove that the funds' own books agree with what the custodian bank holds, share by share and cent by cent. Whatever doesn't agree is a break, and someone has to find, explain and fix it. I built this engine to learn how securities services teams do this work, and how automation and AI can accelerate it and improve its accuracy.

## The daily report

Each day's run ends with a two-page exceptions report: the open breaks by type, age and fund, the day's controls, the engine's score, and the largest open break of each type with the AI's draft note for its owner.

<p align="center"><a href="output/report.pdf"><img src="docs/report-page1.png" width="600" alt="First page of the daily reconciliation report, 30 October 2026"></a></p>

**[Read the daily report (PDF, 2 pages)](output/report.pdf)**

## The dashboard

A Power BI report reads the engine's export in `output/powerbi/` and shows the test month in five pages. Its Overview page is the picture at the top of this README.

| Page | The question it answers |
|---|---|
| Overview | Where the month ended: how many breaks are open, how old they are, how much they're worth, in which fund |
| Break analysis | Which breaks to clear first, filtered by day, fund and team |
| Break detail | One break: its row in the register, the records on both sides, its value at each close, Claude's note |
| Controls | Did the engine's own checks pass every day, and what did the four-eyes rule reject |
| Engine evaluation | How the engine scored against the answer key |

**[All five pages (PDF)](docs/custody-reconciliation-dashboard.pdf)** · The other pages as pictures: [Break analysis](docs/dashboard-break-analysis.png) · [Break detail](docs/dashboard-break-detail.png) · [Controls](docs/dashboard-controls.png) · [Engine evaluation](docs/dashboard-engine-evaluation.png)

Every chart and table title is a measure that writes its finding from the data, so it stays true under any filter. The daily counts behind them (open, new, cleared and matched) equal the engine's own run log on all 22 business days, and the 28 text measures were tested in nine filter states, including a tie and a day with nothing due.

To open the dashboard yourself, download [`powerbi/custody-reconciliation.pbix`](powerbi/custody-reconciliation.pbix). Power BI Desktop (free, for Windows) opens it with the data inside. Its source is the Power BI project beside it, [`powerbi/reconciliation-dashboard.pbip`](powerbi/reconciliation-dashboard.pbip), which keeps the model as TMDL and the pages as JSON, so every measure can be read here on GitHub. To load your own run of the engine, open the `.pbip`, go to **Home → Transform data → Edit parameters**, set `DataFolder` to your `output\powerbi\` folder, and apply the changes.

## How it works

| Who | Does what |
|---|---|
| Python and SQL | Load the files, match the records, type and age every break, run the controls, score the engine |
| A person | Investigates and closes breaks. A closure needs a reason and a second person's approval (four eyes) |
| Claude (Sonnet) | Drafts one investigation note per break, from facts that code computed. It never matches, changes or closes anything |
| A checker (plain code) | Verifies every number, date and record id in the notes against those facts; a note that fails is never shown |

```mermaid
flowchart LR
    A["generate.py<br/>a synthetic month,<br/>planted breaks,<br/>answer key"] --> B["load.py<br/>SQLite: every file<br/>must tie"]
    B --> C["match.py<br/>5 passes,<br/>day by day"]
    C --> D["classify.py<br/>type, age, status,<br/>four eyes"]
    D --> E["controls.py<br/>completeness,<br/>shares, cash"]
    D --> F["notes.py<br/>AI drafts notes,<br/>checked against<br/>the facts"]
    E --> G["report.py<br/>daily report,<br/>HTML + PDF"]
    F --> G
    D --> H["export_powerbi.py<br/>star schema<br/>for Power BI"]
    A -. "answer key" .-> S["score.py<br/>164 of 164"]
    D --> S
```

| Step | File | What it does |
|---|---|---|
| 1 Generate | `generate.py`, `plant.py`, `config.py` | One true month of trades, FX deals, dividends, splits, fees and investor flows for 3 fictional funds and 40 fictional securities (USD, EUR, HKD), recorded twice: as the books and as the custodian's daily reports. Then 164 breaks and 60 look-alikes are planted, and each is written into `data/ground_truth.csv` |
| 2 Load | `load.py`, `sql/schema.sql` | Loads 116 files into SQLite with one layout for both sides. Money is stored in whole cents. The database refuses impossible rows (a buy with cash coming in, a record twice, an unknown fund), and every file must tie on rows, shares and cash |
| 3 Match | `match.py`, `sql/engine.sql`, `sql/passes.sql` | One business day at a time, five passes pair what agrees; what is left is the day's break list |
| 4 Classify | `classify.py`, `sql/classify.sql` | Gives every break an id, a type (from fixed rules), an age in business days, a size in USD and a status; applies `data/resolutions.csv` under the four-eyes rule |
| 5 Prove | `score.py`, `controls.py`, `seeds.py` | Scores the engine against the answer key; checks three controls every day; reruns everything on five fresh seeds |
| 6 Report | `report.py`, `templates/report.html` | The daily exceptions report, printed to PDF by headless Microsoft Edge |
| 7 AI notes | `notes.py`, `check_notes.py`, `prompts/notes.md` | Claude drafts a note for the largest open break of each type; the checker sends problems back, at most three rounds |
| 8 Power BI | `export_powerbi.py` | Writes `output/powerbi/`, a star schema for Power BI |
| All | `run.py` | Runs every step in order and stops at the first failure |

## What was planted, and how the engine tells

| Break | Planted | How the engine finds and labels it |
|---|---:|---|
| Late settlement | 25 | Only in the books, and the custodian's pending report lists it; it clears by itself when it settles |
| Missing on one side | 20 | Only on one side, with no pending instruction |
| Quantity mismatch | 20 | Paired by reference, the shares differ |
| Amount outside tolerance | 20 | Paired, same shares, cash differs by more than the tolerance |
| Corporate action not booked | 16 | A split or dividend only at the custodian |
| FX rate difference | 15 | The two legs of an FX deal: the foreign leg agrees, the USD leg doesn't |
| Fee not booked | 18 | A fee only at the custodian |
| Duplicate booking | 20 | Only in the books, and a books record with the same reference has already matched |
| Withholding tax difference | 10 | A dividend paired on what it is; the custodian withheld 30% instead of 15% |
| *Look-alike:* rounding | 20 | Must match: cash 0.01 to 2.00 apart, inside the tolerance |
| *Look-alike:* ticker instead of ISIN | 20 | Must match, through the securities master |
| *Look-alike:* two deliveries | 20 | Must match: the deliveries add up to the booked trade |

Tolerances: shares must match exactly; cash within USD 5, EUR 5 or HKD 40. Not a percentage: 0.01% of a USD 10m trade would let USD 1,000 through.

## The passes, and what each one adds

The matching runs in passes, strictest first, and each pass only sees what the stricter ones left. Running the month with one pass, then two, and so on (`score.py --each-pass`):

| After pass | Pairs | Breaks found | Look-alikes flagged | False breaks |
|---|---|---:|---:|---:|
| 1 exact | same reference, every detail equal to the cent | 164 of 164 | 60 of 60 | 48 |
| 2 tolerance | cash within the tolerance | 164 of 164 | 40 of 60 | 48 |
| 3 mapped | the books' ticker translated into an ISIN | 164 of 164 | 20 of 60 | 48 |
| 4 aggregate | several deliveries add up to one trade | 164 of 164 | 0 of 60 | 48 |
| 5 no_reference | dividends, splits and fees, which share no reference, paired on what they are | 164 of 164 | 0 of 60 | 0 |

The first column is the one to watch when adding a pass. A pass that is too loose would pair a real break away, and that number would fall.

## The controls

- **Completeness, every day:** every due record is either matched or on the break list, never neither. If a record falls through, the run stops and names the day.
- **Shares, every day:** for each fund and security, the books' position minus the custodian's holdings statement equals exactly the shares on the break list.
- **Cash, every day:** the books' cash minus the custodian's cash balance equals the break list plus the rounding accepted inside the tolerance. That rounding is real money, so it's counted openly, not hidden in "matched".
- **Every file ties on load:** rows, shares and cash counted in the text and again in the database. A failed load deletes the half-built database.
- **One match per record:** the database's primary key refuses to match a record twice.
- **Four eyes:** a person can close a break only with a reason and the approval of someone else. Lines that fail are rejected and listed.
- **Same inputs, same outputs:** the generator prints a fingerprint of its files, and two runs of `run.py --no-ai` give byte-identical outputs.
- **The report checks the AI again:** it shows a note only if it still passes the checker against the current data.

## The AI investigation notes

For the largest open break of each type, code works out every fact a note needs, including the ones that take arithmetic:
- for a split, the custodian's holding the day before, which equals the new shares (2-for-1);
- for a tax difference, the dividend before tax and the extra tax;
- for an FX break, the other leg of the deal and the gap between the two rates.

Claude writes about 70 words per break: what the records show, the likely cause, and the next step for the owner. Every number and date must be followed by the fact it came from, as in `USD 7,885.00 [F:amount_diff]`. The checker rejects a value that differs from its fact, a number or date with no source, and a record id from another break.

On 30 October, all 8 notes passed in the first round. The call used about 9,000 input tokens, written to the prompt cache, and 3,600 output tokens: a few US cents. Two earlier test runs of the same prompt also passed in the first round.

**What the checker can't catch:** a cause the facts don't show, written without a number ("certainly a system error"). A test documents this. It's why the note is labelled a draft and a person closes every break.

## Honest limits

- **I wrote both the data and the rules.** The score proves the engine catches the breaks I designed, on any month the generator makes. It doesn't prove it catches a kind of break nobody planted. Fresh seeds show the score isn't luck of one month, and nothing more.
- **Real custody feeds are messier:**
  - references shared or reused across trades;
  - corrections booked as a cancel and rebook;
  - market claims around dividend dates;
  - two corporate actions in one security on one day: the no-reference pass could pair them the wrong way round, and if neither matches, classification stops with an error rather than guess;
  - bonds with accrued interest, and many custodians.
- **One month, three funds, equities and cash only.** Hong Kong's two October holidays are modelled; a market with none listed is treated as open every weekday.
- **A break keeps its id from its first day.** If a one-sided break later gained a partner that disagreed, its id would change. It doesn't happen in this data, but a production engine would need to handle it.
- **The AI notes cover the largest break of each type, not all 121.** That's a choice of cost and attention, not a limit of the method.

## Things that went wrong, or nearly did

1. **A JOIN hides a duplicate booking.** When the same trade sits twice in the books, a plain JOIN pairs the custodian's one record with both copies, and the duplicate disappears from the break list. The `matched` table's primary key refused the second match, so the run failed loudly instead of quietly. The fix is a one-to-one rule (`ROW_NUMBER`): the first copy matches, and the second stays open as the duplicate.
2. **A LEFT JOIN loses breaks without an error.** The break list must keep unpaired records from both sides, which takes a FULL OUTER JOIN. With a LEFT JOIN, an unbooked fee or dividend simply vanishes. The completeness control stops the run on the first day it happens (2 October).
3. **A tax difference looked like two breaks.** The custodian starts a dividend payment itself, so it shares no reference with the books. The two sides showed up as two unrelated breaks, a "missing" one and a "corporate action". Pairing such records on what they are (fund, type, security, currency, date) made it one tax break with both sides.
4. **The books' own position was the wrong evidence.** For an unbooked split, the AI's facts first compared the new shares with the books' position before the split. That was 3,302,300 shares, not the 3,036,800 the custodian credited, because other planted breaks in the same security had distorted the books. The evidence now comes from the custodian's own holding the day before. Lesson: evidence must come from a source the break itself can't distort.
5. **"Nine types, eight rows."** Reviewing the report, I counted nine break types but only eight rows. Nothing was missing: no late settlement was open on 30 October. But the report shouldn't make the reader work that out, so it now lists every type, zeros included.

6. **The quiet first day.** After publishing, an audit ran the report for every day of the month, not just the last. It crashed on 1 October, the only day with no open break, because the title named "the largest break". The report now handles an empty day. The same audit hardened two rare cases the generated data never contains, each with a test that fails on the old code: a duplicated trade settled in two deliveries, which stopped the run, and a break that changes type, which kept its first-day type. Lesson: test the empty case and the extremes, not only the day you show.

## Data for Power BI

`export_powerbi.py` writes a star schema to `output/powerbi/`, ready to load into Power BI. Dates are written `YYYY-MM-DD`, and decimals use a point. `tests/test_exports.py` checks that every file keeps these columns.

The last three files feed the dashboard's break detail page: the records behind each break, every line people logged about a break with the four-eyes verdict, and the AI notes. The export checks the notes against the data again, as the report does, and leaves out any that no longer pass.

| File | One row per | Columns |
|---|---|---|
| `fact_breaks.csv` | break per day it is on the list | break_id, business_date, first_seen, account_id, isin, break_type, side, qty_diff, amount_diff_usd, value_usd, age_days, age_bucket, status, resolution_reason, resolved_on |
| `fact_matches.csv` | match | match_id, business_date, account_id, isin, match_pass, records_books, records_custodian, amount_usd |
| `fact_runs.csv` | business day | run_id, business_date, records_books, records_custodian, matched, breaks_new, breaks_open, breaks_cleared, completeness_ok, positions_tie, cash_ties, totals_tie |
| `fact_scorecard.csv` | planted item | ground_truth_id, kind, planted_type, found, found_type, correct_type, break_id, right_first_day, right_clear_day |
| `dim_security.csv` | security | isin, ticker, name, asset_class, currency, market |
| `dim_account.csv` | fund | account_id, fund_name, custodian, base_currency |
| `dim_break_type.csv` | break type | code, label, description, typical_owner, first_check, auto_clears |
| `dim_date.csv` | calendar day | date, is_business_day, week, month, weekday |
| `dim_break.csv` | break | break_id, fund_name, security, break_type_label, owner, side, first_seen, status, resolved_on, resolution_reason, ai_note, ai_note_date |
| `fact_break_records.csv` | record behind a break: two for a break on both sides | break_id, side, record_id, business_date, txn_type, reference, security_id, quantity, price, currency, amount, trade_date, settle_date, tax_rate, source_file |
| `fact_resolutions.csv` | line in `data/resolutions.csv`, applied or rejected | break_id, action, on_date, note, prepared_by, approved_by, applied, rejected_because |

## Run it yourself

Windows, Python 3.13. The PDF step uses Microsoft Edge in headless mode.

```powershell
git clone https://github.com/matifilo/custody-reconciliation.git
cd custody-reconciliation
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python run.py --no-ai     # everything except the AI notes: about 10 seconds
.venv\Scripts\python run.py             # with the AI notes: needs .env with ANTHROPIC_API_KEY=your-key
```

The result is `output/report.pdf`, plus the Power BI files in `output/powerbi/`. Other useful commands:
- `.venv\Scripts\python report.py --date 2026-10-16` prints the report for any day of the month.
- `.venv\Scripts\python seeds.py` runs the whole engine on five fresh months.
- `.venv\Scripts\python query.py "SELECT ..."` asks the database anything, read-only.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

43 tests in three files. None need an API key.

- `tests/test_engine.py` (20): each test runs the real engine on a tiny month built in memory. They cover:
  - the tolerance edge: 5.00 apart matches, 5.01 breaks;
  - a duplicate matched once;
  - a late settlement typed as timing that clears by itself;
  - tickers, two deliveries and a tax difference;
  - the four-eyes rule;
  - an identical second run;
  - the completeness, position and cash controls catching a record, a share or cash that nobody explains;
  - two rare cases an audit found: a duplicated trade settled in two deliveries, and a break that changes type.

  Six deliberate breaks of the engine each make a test fail: no one-to-one rule, `<` instead of `<=` in the tolerance, a LEFT JOIN, no pending check, the four-eyes rule switched off, and no-reference pairing switched off.
- `tests/test_notes.py` (9): the checker passes the real AI notes and catches each kind of mistake, broken in code so the tests work with whatever words Claude chose. One test documents what still gets through.
- `tests/test_exports.py` (14): every Power BI file keeps its columns, and the files agree with each other: the detail files describe the same 164 breaks, each AI note sits on a break still open on its day, and each rejected four-eyes line says why.

## About

Built by Mateusz Filochowski, November and December 2026. I decided the scope, which is logged in [`docs/decisions.md`](docs/decisions.md), and built every engine file from guides and code that Claude wrote, running and checking each step; I built the Power BI model and measures the same way. Claude Code wrote the five Power BI report pages directly, and I checked everything it produced. For the one-page [business case](docs/business-case.pdf), I set the format and structure and chose the design from three prototypes; Claude Code wrote the text and built the page. The git history shows the build phase by phase.
All the funds, the custodian, the companies and every record are fictional. This is a portfolio project, not a production system.

[LinkedIn](https://www.linkedin.com/in/mateuszfilochowski)