"""Phase 1B: plant breaks and look-alikes in the two sides, and write each one down in the answer key.

generate.py calls plant_all() after the true month is recorded and before the custodian's statements are
built, so a late settlement also shows in the pending report and in the holdings. Each planted item
changes records that nothing else touches, so every item has exactly one expected outcome.
"""
from collections import defaultdict

import config

SCALE = {ccy: tol / config.TOLERANCE["USD"] for ccy, tol in config.TOLERANCE.items()}   # USD 1 ~ HKD 8
DELAYS = [1, 1, 1, 1, 2, 2, 2, 3, 3, 4, 6, 8]   # most late trades settle a day or two late, a few over a week
new_seq = iter(range(10**8, 10**9))             # for records planted here, numbered after the real ones


def fmt(cents):
    return f"{abs(cents) / 100:,.2f}"


def plant_all(books, custodian, securities, rng, add_days):
    """Changes `books` and `custodian` in place and returns the answer key (one row per planted item)."""
    truth, used = [], set()   # used: references already changed (each record is changed at most once)
    twin = {c["event_id"]: c for c in custodian}   # the custodian's copy of each books record

    def pick(kind, n, candidates):
        pool = [b for b in candidates if b["reference"] not in used]
        if len(pool) < n:
            raise SystemExit(f"Not enough records to plant {n} {kind} (only {len(pool)}): lower it in config.py")
        chosen = rng.sample(pool, n)
        used.update(b["reference"] for b in chosen)
        return chosen

    def add(kind, type_, side, books_recs, custodian_recs, qty_diff, amount_diff, first_day, clears_on, note):
        r = (custodian_recs + books_recs)[0]   # the custodian always shows the ISIN
        truth.append({"gt_id": f"GT{len(truth) + 1:03d}", "kind": kind, "type": type_, "side": side,
                      "account_id": r["account_id"], "security_id": r["security_id"], "currency": r["currency"],
                      "books": books_recs, "custodian": custodian_recs, "qty_diff": qty_diff,
                      "amount_diff": amount_diff, "first_day": first_day, "clears_on": clears_on, "note": note})

    def drop(records, rec):
        records[:] = [r for r in records if r is not rec]   # [:] changes generate.py's own list

    def books_late_or_never(b, c):
        """The books miss what the custodian did. 4 in 10 catch up 2-5 days later; the rest never do."""
        late = add_days("OFFICE", c["business_date"], rng.randint(2, 5))
        if rng.random() < 0.4 and late <= config.END:
            b["business_date"] = late
            return [b], late, f", booked {late}"
        drop(books, b)
        return [], None, ""

    due = [b for b in books if b["settle_date"] <= config.END]
    trades = [b for b in due if b["txn_type"] in ("BUY", "SELL")]
    market = lambda b: securities[b["security_id"]]["market"]

    # 1) TIMING: the custodian settles late; its pending report shows the trade failing until then
    for b in pick("TIMING", config.BREAKS["TIMING"],
                  [b for b in trades if add_days(market(b), b["settle_date"], 1) <= config.END]):
        c = twin[b["event_id"]]
        delay = rng.choice([d for d in DELAYS if add_days(market(b), b["settle_date"], d) <= config.END])
        c["business_date"] = add_days(market(b), b["settle_date"], delay)
        c["reason"] = "CLAC" if b["txn_type"] == "BUY" else "CMON"   # the seller had no shares / the buyer no cash
        add("break", "TIMING", "books", [b], [c], b["quantity"], b["amount"], b["settle_date"], c["business_date"],
            f"Settled {delay} business day{'s' if delay > 1 else ''} late: " +
            ("the seller was short of shares" if c["reason"] == "CLAC" else "the buyer was short of cash"))

    # 2) MISSING: half booked but never sent to the custodian; half at the custodian but not in the books
    n_books = config.BREAKS["MISSING"] // 2
    for b in pick("MISSING", n_books, trades):
        drop(custodian, twin[b["event_id"]])
        add("break", "MISSING", "books", [b], [], b["quantity"], b["amount"], b["settle_date"], None,
            "Booked, but never instructed: the custodian has no record of it")
    n_cash = (config.BREAKS["MISSING"] - n_books) // 2
    for b in pick("MISSING", n_cash, [b for b in due if b["txn_type"] in ("SUB", "RED")]):
        c = twin[b["event_id"]]
        booked, clears, late = books_late_or_never(b, c)
        add("break", "MISSING", "custodian", booked, [c], None, -c["amount"], c["business_date"], clears,
            f"Investor {'subscription' if c['amount'] > 0 else 'redemption'} at the custodian, not booked{late}")
    held = sorted({(c["account_id"], c["security_id"]) for c in custodian if c["txn_type"] in ("BUY", "SELL")})
    for k in range(config.BREAKS["MISSING"] - n_books - n_cash):
        account, isin = rng.choice(held)
        day = rng.choice([c["business_date"] for c in custodian
                          if c["security_id"] == isin and c["business_date"] < config.END])
        shares = rng.randint(5, 50) * 1000
        c = {"business_date": day, "account_id": account, "txn_type": "TRANSFER", "reference": f"INKIND-{k + 1:03d}",
             "security_id": isin, "quantity": shares, "price": None, "currency": securities[isin]["currency"],
             "amount": 0, "trade_date": None, "settle_date": day, "tax_rate": None,
             "seq": next(new_seq), "event_id": next(new_seq)}
        custodian.append(c)
        b = dict(c, seq=next(new_seq))
        books.append(b)
        booked, clears, late = books_late_or_never(b, c)
        add("break", "MISSING", "custodian", booked, [c], -shares, 0, day, clears,
            f"{shares:,} shares received free of payment (an in-kind transfer), not booked{late}")

    # 3) QUANTITY: the books show the order size, the custodian settled the fill
    for b in pick("QUANTITY", config.BREAKS["QUANTITY"], [b for b in trades if abs(b["quantity"]) >= 1000]):
        c = twin[b["event_id"]]
        b["quantity"] = int(round(c["quantity"] * rng.choice([1.25, 1.5, 2.0]), -2))
        b["amount"] = round(c["amount"] * b["quantity"] / c["quantity"])
        add("break", "QUANTITY", "both", [b], [c], b["quantity"] - c["quantity"], b["amount"] - c["amount"],
            b["settle_date"], None,
            f"Books show the order size, {abs(b['quantity']):,} shares; the custodian settled the fill, {abs(c['quantity']):,}")

    # 4) AMOUNT: same shares, but the books' cash amount is off by USD 25-2,000 (a commission keyed wrong)
    for b in pick("AMOUNT", config.BREAKS["AMOUNT"], trades):
        c = twin[b["event_id"]]
        delta = round(rng.uniform(25, 2000) * SCALE[b["currency"]] * 100)
        b["amount"] -= delta if rng.random() < 0.7 else -delta
        add("break", "AMOUNT", "both", [b], [c], 0, b["amount"] - c["amount"], b["settle_date"], None,
            f"Books cash amount {fmt(b['amount'] - c['amount'])} {b['currency']} off: commission keyed wrong")

    # 5) CORP_ACTION: a split or a dividend at the custodian that the books did not book
    splits = [b for b in books if b["txn_type"] == "SPLIT"]
    picked = pick("CORP_ACTION", min(len(splits), config.BREAKS["CORP_ACTION"]), splits)
    picked += pick("CORP_ACTION", config.BREAKS["CORP_ACTION"] - len(picked),
                   [b for b in due if b["txn_type"] == "DIV" and market(b) != "US"])   # US dividends: for TAX
    for b in picked:
        c = twin[b["event_id"]]
        booked, clears, late = books_late_or_never(b, c)
        if c["txn_type"] == "SPLIT":
            add("break", "CORP_ACTION", "custodian", booked, [c], -c["quantity"], 0, c["business_date"], clears,
                f"2-for-1 split: {c['quantity']:,} new shares at the custodian, not booked{late}")
        else:
            add("break", "CORP_ACTION", "custodian", booked, [c], None, -c["amount"], c["business_date"], clears,
                f"Dividend of {fmt(c['amount'])} {c['currency']} paid by the custodian, not booked{late}")

    # 6) FX: the foreign leg agrees, but the custodian converted the USD leg at another rate
    fx_legs = defaultdict(dict)   # reference -> {currency: books leg}
    for b in due:
        if b["txn_type"] == "FX":
            fx_legs[b["reference"]][b["currency"]] = b
    for b in pick("FX", config.BREAKS["FX"], [b for b in due if b["txn_type"] == "FX" and b["currency"] == "USD"]):
        c = twin[b["event_id"]]
        foreign = next(leg for ccy, leg in fx_legs[b["reference"]].items() if ccy != "USD")
        rate = float(b["price"])
        if foreign["currency"] == "EUR":   # EURUSD, USD per EUR
            other = round(rate + rng.choice([-1, 1]) * rng.uniform(0.0008, 0.0030), 4)
            usd = round(abs(foreign["amount"]) * other)
        else:                              # USDHKD, HKD per USD
            other = round(rate + rng.choice([-1, 1]) * rng.uniform(0.003, 0.012), 4)
            usd = round(abs(foreign["amount"]) / other)
        c["amount"], c["price"] = usd if b["amount"] > 0 else -usd, f"{other:.4f}"
        add("break", "FX", "both", [b], [c], None, b["amount"] - c["amount"], b["settle_date"], None,
            f"USD leg of {foreign['currency']} deal converted at {other:.4f} by the custodian, {rate:.4f} in the books")

    # 7) FEE: a custodian fee the books did not book
    for b in pick("FEE", config.BREAKS["FEE"], [b for b in books if b["txn_type"] == "FEE"]):
        c = twin[b["event_id"]]
        booked, clears, late = books_late_or_never(b, c)
        add("break", "FEE", "custodian", booked, [c], None, -c["amount"], c["business_date"], clears,
            f"Custodian fee of {fmt(c['amount'])} {c['currency']}, not booked{late}")

    # 8) DUPLICATE: the same trade booked twice, the copy the same day or the next
    for b in pick("DUPLICATE", config.BREAKS["DUPLICATE"], trades):
        copy = dict(b, seq=next(new_seq), event_id=next(new_seq))
        if rng.random() < 0.5:
            copy["business_date"] = add_days("OFFICE", b["business_date"], 1)
        books.append(copy)
        add("break", "DUPLICATE", "books", [copy, b], [], copy["quantity"], copy["amount"],
            max(copy["settle_date"], copy["business_date"]), None,
            f"Trade {b['reference']} booked twice")

    # 9) TAX: the custodian withheld 30% US tax instead of the 15% treaty rate (the fund's tax form lapsed)
    for b in pick("TAX", config.BREAKS["TAX"], [b for b in due if b["txn_type"] == "DIV" and market(b) == "US"]):
        c = twin[b["event_id"]]
        gross = round(b["amount"] / (1 - b["tax_rate"]))
        c["amount"], c["tax_rate"] = round(gross * 0.70), 0.30
        add("break", "TAX", "both", [b], [c], None, b["amount"] - c["amount"], c["business_date"], None,
            f"Custodian withheld 30% tax instead of 15%: {fmt(b['amount'] - c['amount'])} {c['currency']} less")

    # Look-alikes: they must match, not become breaks
    # A) ROUNDING: the cash amounts are 0.01 to 2.00 apart, well inside the tolerance
    for b in pick("ROUNDING", config.LOOK_ALIKES["ROUNDING"], trades):
        c = twin[b["event_id"]]
        c["amount"] += rng.choice([-1, 1]) * rng.randint(1, 200)
        add("look-alike", "ROUNDING", "both", [b], [c], 0, b["amount"] - c["amount"], b["settle_date"], None,
            f"Cash amounts {fmt(b['amount'] - c['amount'])} {b['currency']} apart: rounding, inside the tolerance")

    # B) TICKER: the books show the ticker instead of the ISIN; the securities master maps one to the other
    for b in pick("TICKER", config.LOOK_ALIKES["TICKER"], trades):
        c = twin[b["event_id"]]
        b["security_id"] = securities[c["security_id"]]["ticker"]
        add("look-alike", "TICKER", "both", [b], [c], 0, 0, b["settle_date"], None,
            f"Books show the ticker {b['security_id']} instead of the ISIN")

    # C) PARTIAL: the custodian settles one trade in two deliveries on the same day
    for b in pick("PARTIAL", config.LOOK_ALIKES["PARTIAL"], [b for b in trades if abs(b["quantity"]) >= 1000]):
        c = twin[b["event_id"]]
        first = dict(c, seq=next(new_seq), event_id=next(new_seq))
        first["quantity"] = int(round(c["quantity"] * rng.uniform(0.3, 0.7), -2))
        first["amount"] = round(c["amount"] * first["quantity"] / c["quantity"])
        c["quantity"] -= first["quantity"]
        c["amount"] -= first["amount"]
        custodian.append(first)
        add("look-alike", "PARTIAL", "both", [b], [first, c], 0, 0, b["settle_date"], None,
            f"Custodian settled in two deliveries: {abs(first['quantity']):,} + {abs(c['quantity']):,} shares")

    return truth