"""Phase 1: build one month of synthetic custody data, seen from two sides.

One seeded "true" month (trades, FX deals, dividends, two stock splits, fees, investor money in and out)
is recorded twice: as the funds' books, and as the custodian's reports. Phase 1B (plant.py) then plants
breaks on purpose and writes the answer key, data/ground_truth.csv. Run it from the project folder:

    .venv\\Scripts\\python generate.py

The same seed always gives identical files: the last line printed is a fingerprint of all of them.
"""
import csv
import hashlib
import random
import shutil
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path

import config
import plant

rng = random.Random(config.SEED)
RAW = Path("data/raw")
MARKET_OF = {ccy: market for market, ccy in config.CURRENCY.items()}   # "USD" -> "US"


# ---------- 1) Calendar ----------
def is_open(market, day):
    return day.weekday() < 5 and day not in config.HOLIDAYS.get(market, [])


def add_days(market, day, n):
    """The day n business days after `day` in this market. A market with no holidays listed: weekdays."""
    while n > 0:
        day += timedelta(days=1)
        if is_open(market, day):
            n -= 1
    return day


DAYS = []   # the days we reconcile: every weekday of the month (the fund office works on market holidays)
day = config.START
while day <= config.END:
    if day.weekday() < 5:
        DAYS.append(day)
    day += timedelta(days=1)


# ---------- 2) Securities master: fictional companies, real ISIN check digits ----------
def isin_check_digit(first11):
    """ISO 6166: letters become numbers (A=10 ... Z=35), then the Luhn check on all the digits."""
    digits = "".join(str(int(ch, 36)) for ch in first11)
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch) * 2 if i % 2 == 0 else int(ch)   # double every other digit, starting from the right
        total += n // 10 + n % 10                     # 14 counts as 1 + 4
    return str((10 - total % 10) % 10)


securities = {}   # isin -> its row in the securities master
for market, listed in config.SECURITIES.items():
    for ticker, name, country in listed:
        first11 = country + "".join(rng.choice("0123456789") for _ in range(9))
        isin = first11 + isin_check_digit(first11)
        securities[isin] = {"isin": isin, "ticker": ticker, "name": name, "asset_class": "Equity",
                            "currency": config.CURRENCY[market], "market": market}


# ---------- 3) What each fund holds, and the corporate actions of the month ----------
by_market = {m: [i for i, s in securities.items() if s["market"] == m] for m in config.CURRENCY}
holds, currencies = {}, {}   # account -> its securities; account -> the cash currencies it uses
for account, (fund_name, base, mix, per_day) in config.FUNDS.items():
    holds[account] = [isin for market, n in mix.items() for isin in rng.sample(by_market[market], n)]
    currencies[account] = sorted({base} | {config.CURRENCY[m] for m in mix})

held = sorted({isin for isins in holds.values() for isin in isins})
splits = {}       # isin -> effective date of a 2-for-1 split
for isin in rng.sample(held, 2):
    market = securities[isin]["market"]
    splits[isin] = rng.choice([d for d in DAYS[8:13] if is_open(market, d)])   # 13 to 19 October
no_trade = {(isin, d) for isin, e in splits.items() for d in DAYS if 0 <= DAYS.index(e) - DAYS.index(d) <= 3}

TAX_RATE = {"US": 0.15, "EU": 0.15, "HK": 0.0}   # withholding tax the books expect (treaty rate; none in HK)
dividends = {}    # isin -> (ex-date, pay date, dividend as a share of the price)
for isin, s in securities.items():
    if isin in splits:
        continue
    if s["market"] == "US" or rng.random() < 0.6:   # US companies pay every quarter; most others pay now too
        ex = rng.choice([d for d in DAYS[1:16] if is_open(s["market"], d)])   # 2 to 22 October
        dividends[isin] = (ex, add_days(s["market"], ex, rng.randint(3, 6)), rng.uniform(0.004, 0.012))


# ---------- 4) Prices and FX rates: seeded random walks from realistic levels ----------
START_PRICE = {"US": (20, 300), "EU": (15, 250), "HK": (5, 150)}
prices = {}   # (day, isin) -> closing price
for isin, s in securities.items():
    price = rng.uniform(*START_PRICE[s["market"]])
    for d in [config.OPENING] + DAYS:
        if d == splits.get(isin):
            price /= 2                              # twice the shares at half the price
        if d == config.OPENING or is_open(s["market"], d):
            price *= 1 + rng.gauss(0, 0.015)        # a closed market keeps the last price
        prices[d, isin] = round(price, 2)

fx = {}       # (day, currency) -> USD for one unit of the currency
eurusd, usdhkd = 1.1650, 7.7800
for d in [config.OPENING] + DAYS:
    eurusd *= 1 + rng.gauss(0, 0.004)
    usdhkd = min(7.85, max(7.75, usdhkd * (1 + rng.gauss(0, 0.0003))))   # the HKD trades in a 7.75-7.85 band
    fx[d, "USD"], fx[d, "EUR"], fx[d, "HKD"] = 1.0, round(eurusd, 6), round(1 / usdhkd, 6)


# ---------- 5) Opening positions and cash, agreed by both sides ----------
position = Counter()   # (account, isin) -> shares settled so far (the true position)
traded = Counter()     # (account, isin) -> shares including trades not yet settled (so we never oversell)
opening_cash = {}      # (account, currency) -> cents
for account in config.FUNDS:
    for isin in holds[account]:
        value = rng.uniform(4e6, 20e6) / fx[config.OPENING, securities[isin]["currency"]]   # USD 4-20m
        position[account, isin] = traded[account, isin] = int(round(value / prices[config.OPENING, isin], -2))
    for ccy in currencies[account]:
        opening_cash[account, ccy] = round(rng.uniform(30e6, 60e6) / fx[config.OPENING, ccy] * 100)
opening_holdings = dict(position)


# ---------- 6) The true month, recorded by both sides ----------
books, custodian = [], []
seq = iter(range(1, 10**9))     # creation order; the records are numbered from it at the end
refs = Counter()


def new_ref(account, kind):
    refs[account, kind] += 1
    return f"{account}-{kind}{refs[account, kind]:05d}"


def event(booked_on, account, txn_type, reference, currency, amount, settle_date,
          isin=None, quantity=None, price=None, trade_date=None, tax_rate=None, custodian_knows_ref=True):
    """One true event, recorded twice: in the books on the day they book it, at the custodian on the day
    it settles. The custodian starts dividends, splits and fees itself, so it does not know the books' reference."""
    fields = {"account_id": account, "txn_type": txn_type, "reference": reference, "security_id": isin,
              "quantity": quantity, "price": price, "currency": currency, "amount": amount,
              "trade_date": trade_date, "settle_date": settle_date, "tax_rate": tax_rate}
    n = next(seq)
    b = dict(fields, business_date=booked_on, seq=n, event_id=n)   # event_id: the same event on both sides
    c = dict(fields, business_date=settle_date, seq=next(seq), event_id=n)
    if not custodian_knows_ref:
        c["reference"] = None
    books.append(b)
    custodian.append(c)


due = defaultdict(Counter)   # settle date -> shares that move that day
trades_settling = Counter()  # (account, currency, week) -> trades the custodian settles, for its weekly charges
PER_TRADE = {"USD": 1200, "EUR": 1000, "HKD": 9500}   # custodian's charge per settled trade, in cents

for day in DAYS:
    # a) dividends: shareholders at yesterday's close are entitled
    for isin, (ex, pay, dividend_yield) in dividends.items():
        if ex == day:
            s = securities[isin]
            per_share = round(prices[day, isin] * dividend_yield, 4)
            for account in config.FUNDS:
                if position[account, isin] > 0:
                    tax = TAX_RATE[s["market"]]
                    net = round(round(position[account, isin] * per_share * 100) * (1 - tax))
                    event(day, account, "DIV", new_ref(account, "DV"), s["currency"], net, pay,
                          isin=isin, tax_rate=tax, custodian_knows_ref=False)

    # b) 2-for-1 splits: every holder gets as many new shares as it holds
    for isin, effective in splits.items():
        if effective == day:
            for account in config.FUNDS:
                shares = position[account, isin]
                if shares > 0:
                    event(day, account, "SPLIT", new_ref(account, "CA"), securities[isin]["currency"], 0, day,
                          isin=isin, quantity=shares, custodian_knows_ref=False)
                    position[account, isin] += shares
                    traded[account, isin] += shares

    # c) trades due today settle (in the true month everything settles on time)
    for key, shares in due.pop(day, Counter()).items():
        position[key] += shares

    for account, (fund_name, base, mix, per_day) in config.FUNDS.items():
        # d) trades: buy or sell a holding at about today's price
        tradable = [i for i in holds[account] if is_open(securities[i]["market"], day) and (i, day) not in no_trade]
        for _ in range(rng.randint(per_day - 5, per_day + 5)):
            isin = rng.choice(tradable)
            s = securities[isin]
            price = round(prices[day, isin] * (1 + rng.gauss(0, 0.003)), 2)
            shares = max(100, int(round(rng.uniform(0.2e6, 3e6) / fx[day, s["currency"]] / price, -2)))
            gross = shares * round(price * 100)                    # cents
            costs = round(gross * 0.0005)                          # broker commission, 5 basis points
            sell = rng.random() < 0.5 and traded[account, isin] >= shares
            quantity, amount = (-shares, gross - costs) if sell else (shares, -(gross + costs))
            settle = add_days(s["market"], day, config.SETTLEMENT_DAYS[s["market"]])
            event(day, account, "SELL" if sell else "BUY", new_ref(account, "T"), s["currency"], amount, settle,
                  isin=isin, quantity=quantity, price=f"{price:.2f}", trade_date=day)
            traded[account, isin] += quantity
            due[settle][account, isin] += quantity
            trades_settling[account, s["currency"], settle.isocalendar().week] += 1

        # e) FX deals: a USD fund buys (mostly) or sells the currencies it needs, for value in two days
        for ccy in currencies[account]:
            if ccy == base or rng.random() > 0.7:
                continue
            value_date = add_days(MARKET_OF[ccy], day, 2)
            if ccy == "EUR":
                rate = round(fx[day, "EUR"] * (1 + rng.gauss(0, 0.0005)), 4)        # EURUSD: USD per EUR
            else:
                rate = round(1 / fx[day, "HKD"] * (1 + rng.gauss(0, 0.0002)), 4)    # USDHKD: HKD per USD
            foreign = int(round(rng.uniform(0.5e6, 4e6) / fx[day, ccy], -3)) * 100   # cents, whole thousands
            usd = round(foreign * rate) if ccy == "EUR" else round(foreign / rate)
            sign = 1 if rng.random() < 0.6 else -1
            ref = new_ref(account, "FX")
            event(day, account, "FX", ref, ccy, sign * foreign, value_date, price=f"{rate:.4f}", trade_date=day)
            event(day, account, "FX", ref, "USD", -sign * usd, value_date, price=f"{rate:.4f}", trade_date=day)

        # f) investors' money: subscriptions in, redemptions out, in the fund's base currency
        if rng.random() < 0.6:
            sub = rng.random() < 0.55
            amount = round(rng.uniform(0.2e6, 5e6) / fx[day, base] * 100)
            event(day, account, "SUB" if sub else "RED", new_ref(account, "TA"), base,
                  amount if sub else -amount, add_days(MARKET_OF[base], day, 2), trade_date=day)

    # g) custodian fees: September safekeeping on the 5th business day, transaction charges every Friday
    for account in config.FUNDS:
        for ccy in currencies[account]:
            if day == DAYS[4]:
                fee = round(rng.uniform(800, 4000) / fx[day, ccy] * 100)
                event(day, account, "FEE", new_ref(account, "FE"), ccy, -fee, day, custodian_knows_ref=False)
            if day.weekday() == 4 and trades_settling[account, ccy, day.isocalendar().week]:
                fee = trades_settling[account, ccy, day.isocalendar().week] * PER_TRADE[ccy]
                event(day, account, "FEE", new_ref(account, "FE"), ccy, -fee, day, custodian_knows_ref=False)


# ---------- 7) Plant the breaks and look-alikes (plant.py), and get the answer key ----------
truth = plant.plant_all(books, custodian, securities, rng, add_days)


# ---------- 8) The custodian's statements, built from its own records ----------
custodian = [c for c in custodian if c["business_date"] <= config.END]   # November settlements: not yet
pending = []      # trades past their settlement date that have not settled: the custodian reports them daily
for c in custodian:
    for d in DAYS:
        if c["settle_date"] <= d < c["business_date"] and c["reference"]:
            pending.append(dict(c, business_date=d, status="PENDING"))

holdings, cash = [], []
pos, bal = Counter(opening_holdings), Counter(opening_cash)
for d in DAYS:
    for c in custodian:
        if c["business_date"] == d:
            if c["quantity"]:
                pos[c["account_id"], c["security_id"]] += c["quantity"]
            bal[c["account_id"], c["currency"]] += c["amount"]
    holdings += [{"business_date": d, "account_id": a, "isin": i, "quantity": q} for (a, i), q in sorted(pos.items()) if q]
    cash += [{"business_date": d, "account_id": a, "currency": ccy, "balance": b} for (a, ccy), b in sorted(bal.items())]


# ---------- 9) Number the records and write the files ----------
for prefix, rows in (("B", books), ("C", custodian), ("P", pending)):
    rows.sort(key=lambda r: (r["business_date"], r["account_id"], r["seq"]))
    for n, r in enumerate(rows, 1):
        r["record_id"] = f"{prefix}{n:06d}"


def money(cents):
    """Cents as text with two decimals: -123456 -> '-1234.56'. Whole numbers all the way, no rounding."""
    return f"{'-' if cents < 0 else ''}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def write(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(columns)
        for r in rows:
            out.writerow(["" if r.get(col) is None else r[col] for col in columns])


def as_text(r):
    """A record as the files show it: money with two decimals, the custodian's own column names."""
    return dict(r, amount=money(r["amount"]), client_ref=r["reference"], isin=r["security_id"],
                tax_rate=None if r["tax_rate"] is None else f"{r['tax_rate']:.2f}")


shutil.rmtree(RAW, ignore_errors=True)   # start clean, so no file from an older run survives
BOOKS = ["business_date", "record_id", "account_id", "txn_type", "reference", "security_id", "quantity",
         "price", "currency", "amount", "trade_date", "settle_date", "tax_rate"]
CUSTODIAN = ["business_date", "record_id", "account_id", "txn_type", "client_ref", "isin", "quantity",
             "price", "currency", "amount", "trade_date", "settle_date", "tax_rate"]
PENDING = ["business_date", "record_id", "account_id", "client_ref", "isin", "quantity", "currency",
           "amount", "settle_date", "status", "reason"]
for d in DAYS:
    folder = RAW / str(d)
    write(folder / "books.csv", BOOKS, [as_text(r) for r in books if r["business_date"] == d])
    write(folder / "custodian.csv", CUSTODIAN, [as_text(r) for r in custodian if r["business_date"] == d])
    write(folder / "pending.csv", PENDING, [as_text(r) for r in pending if r["business_date"] == d])
    write(folder / "holdings.csv", ["business_date", "account_id", "isin", "quantity"],
          [r for r in holdings if r["business_date"] == d])
    write(folder / "cash.csv", ["business_date", "account_id", "currency", "balance"],
          [dict(r, balance=money(r["balance"])) for r in cash if r["business_date"] == d])

write(RAW / "securities.csv", ["isin", "ticker", "name", "asset_class", "currency", "market"], securities.values())
write(RAW / "accounts.csv", ["account_id", "fund_name", "custodian", "base_currency"],
      [{"account_id": a, "fund_name": f[0], "custodian": config.CUSTODIAN, "base_currency": f[1]}
       for a, f in config.FUNDS.items()])
write(RAW / "fx_rates.csv", ["date", "currency", "usd_rate"],
      [{"date": d, "currency": ccy, "usd_rate": f"{r:.6f}"} for (d, ccy), r in fx.items()])
write(RAW / "prices.csv", ["date", "isin", "close"],
      [{"date": d, "isin": i, "close": f"{p:.2f}"} for (d, i), p in prices.items()])
write(RAW / "opening_holdings.csv", ["account_id", "isin", "quantity"],
      [{"account_id": a, "isin": i, "quantity": q} for (a, i), q in sorted(opening_holdings.items())])
write(RAW / "opening_cash.csv", ["account_id", "currency", "balance"],
      [{"account_id": a, "currency": ccy, "balance": money(b)} for (a, ccy), b in sorted(opening_cash.items())])
write(Path("data/ground_truth.csv"),
      ["gt_id", "kind", "type", "side", "account_id", "security_id", "currency", "books_records",
       "custodian_records", "qty_diff", "amount_diff", "first_day", "clears_on", "note"],
      [dict(t, books_records=";".join(r["record_id"] for r in t["books"]),
            custodian_records=";".join(r["record_id"] for r in t["custodian"]),
            amount_diff=money(t["amount_diff"])) for t in truth])


# ---------- 10) What was made ----------
due_books = [b for b in books if b["settle_date"] <= config.END]
same = lambda r: (r["account_id"], r["txn_type"], r["security_id"], r["currency"], r["quantity"],
                  r["amount"], r["settle_date"])
differ = (Counter(map(same, due_books)) - Counter(map(same, custodian))) + \
         (Counter(map(same, custodian)) - Counter(map(same, due_books)))
print(f"Business days: {len(DAYS)}, {DAYS[0]} to {DAYS[-1]}")
print(f"Books: {len(books):,} records, {len(due_books):,} of them due to settle by {config.END}")
print(f"Custodian: {len(custodian):,} settled records, {len(pending)} pending reports, "
      f"{len(holdings):,} holdings, {len(cash)} cash balances")
print(f"Records that differ between the two sides: {sum(differ.values())}")
print(f"Planted: {sum(t['kind'] == 'break' for t in truth)} breaks, "
      f"{sum(t['kind'] == 'look-alike' for t in truth)} look-alikes (data/ground_truth.csv)")
fingerprint = hashlib.sha256()
for path in sorted(Path("data").rglob("*.csv")):
    fingerprint.update(path.as_posix().encode() + path.read_bytes())
print(f"Fingerprint of all files: {fingerprint.hexdigest()[:12]}")