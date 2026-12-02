"""Settings for the synthetic month. Change a number here and run generate.py again:
the same seed always gives the same files."""
from datetime import date

SEED = 2026
START = date(2026, 10, 1)      # first business day we reconcile
END = date(2026, 10, 30)       # last business day
OPENING = date(2026, 9, 30)    # both sides agree on every position and cash balance at this close

CUSTODIAN = "Kestrel Custody Bank"
CURRENCY = {"US": "USD", "EU": "EUR", "HK": "HKD"}
SETTLEMENT_DAYS = {"US": 1, "EU": 2, "HK": 2}   # US moved to T+1 on 28 May 2024; Europe and Hong Kong T+2
# Weekends are always closed. Hong Kong also closes on two general holidays in October 2026 (gov.hk).
# A market that is not listed here has no holidays in October.
HOLIDAYS = {"HK": [date(2026, 10, 1), date(2026, 10, 19)]}   # National Day; the day after Chung Yeung

# account_id: (fund name, base currency, {market: number of securities it holds}, trades a day)
FUNDS = {
    "AUR01": ("Aurelian Asia Equity Fund", "USD", {"HK": 12, "US": 5}, 25),
    "CAL01": ("Calder Global Equity Fund", "USD", {"US": 10, "EU": 7, "HK": 5}, 30),
    "VIS01": ("Vistula European Equity Fund", "EUR", {"EU": 10}, 20),
}

# Planted on purpose: breaks must be found and labelled, look-alikes must match
BREAKS = {"TIMING": 25, "MISSING": 20, "QUANTITY": 20, "AMOUNT": 20, "CORP_ACTION": 16,
          "FX": 15, "FEE": 18, "DUPLICATE": 20, "TAX": 10}
LOOK_ALIKES = {"ROUNDING": 20, "TICKER": 20, "PARTIAL": 20}

# Cash matches within this much, per currency (about USD 5 each). Shares must match exactly.
TOLERANCE = {"USD": 5.00, "EUR": 5.00, "HKD": 40.00}

# Fictional companies: (ticker, name, country code of the ISIN). Many Hong Kong listings are
# incorporated in the Cayman Islands (KY) or Bermuda (BM), so their ISINs start with KY or BM.
SECURITIES = {
    "US": [("NWAN US", "Northwind Analytics Inc", "US"), ("BFSC US", "Bluefinch Semiconductor Corp", "US"),
           ("CDRH US", "Cedar Ridge Health Inc", "US"), ("IRVL US", "Ironvale Industrial Corp", "US"),
           ("LMPS US", "Lumenpath Software Inc", "US"), ("GBBC US", "Granite Bay Bancorp", "US"),
           ("SLPY US", "Silverline Payments Inc", "US"), ("RWFR US", "Redwood Freight Corp", "US"),
           ("MGFD US", "Maple Grove Foods Inc", "US"), ("SAEN US", "Summit Arc Energy Inc", "US"),
           ("CBMD US", "Clearbrook Medical Inc", "US"), ("BVRG US", "Bayview Retail Group Inc", "US"),
           ("QLMT US", "Quarry Lane Materials Inc", "US"), ("SMLG US", "Saltmarsh Logistics Inc", "US"),
           ("ELMI US", "Elmstead Insurance Group", "US")],
    "EU": [("RHFC GY", "Rheinfeld Chemie AG", "DE"), ("BALM GY", "Baltrum Maschinenbau AG", "DE"),
           ("KLTE GY", "Kaltenbach Energie AG", "DE"), ("LDWV GY", "Lindwurm Versicherung AG", "DE"),
           ("SABL FP", "Sablons Industries SA", "FR"), ("CORL FP", "Maison Corlay SA", "FR"),
           ("VCPH FP", "Vauclair Pharma SA", "FR"), ("DLFZ NA", "Delfzijl Logistics NV", "NL"),
           ("OOSV NA", "Oostvaart Semiconductors NV", "NL"), ("BFER IM", "Banca Ferrante SpA", "IT"),
           ("TVAL IM", "Tessitura Valdora SpA", "IT"), ("IBLZ SM", "Iberluz Energia SA", "ES"),
           ("GMON SM", "Grupo Montoro SA", "ES")],
    "HK": [("1437 HK", "Lantern Bay Holdings Ltd", "HK"), ("1862 HK", "Kowloon Pearl Properties Ltd", "HK"),
           ("2435 HK", "Jade Ridge Technology Ltd", "KY"), ("2671 HK", "Shek O Power Holdings Ltd", "HK"),
           ("3186 HK", "Red Sail Shipping Ltd", "BM"), ("3519 HK", "Victoria Peak Telecom Ltd", "HK"),
           ("6127 HK", "Sampan Digital Holdings Ltd", "KY"), ("6643 HK", "Lotus Gate Healthcare Ltd", "KY"),
           ("1529 HK", "Dragon Gate Consumer Ltd", "KY"), ("0739 HK", "Tsing Yi Materials Ltd", "HK"),
           ("2196 HK", "Pearl Delta Logistics Ltd", "BM"), ("1258 HK", "Silver Bay Insurance Ltd", "HK")],
}

# Break types (Phase 6): label, the team that usually fixes it, what it means, and the first thing to check
BREAK_TYPES = {
    "TIMING": ("Late settlement", "Settlements",
               "The custodian settled after the contractual date",
               "Ask the custodian when the counterparty will deliver; it clears by itself when it settles."),
    "MISSING": ("Missing on one side", "Settlements",
                "In the books but unknown to the custodian, or the other way round",
                "Check whether the trade was instructed, or what the custodian received and why."),
    "QUANTITY": ("Quantity mismatch", "Fund accounting",
                 "The books and the custodian disagree on the number of shares",
                 "Compare the books with the broker's confirmation; rebook the filled quantity."),
    "AMOUNT": ("Amount outside tolerance", "Fund accounting",
               "Same shares, but the cash differs by more than the tolerance",
               "Check the price and the commission against the broker's confirmation."),
    "CORP_ACTION": ("Corporate action not booked", "Corporate actions",
                    "A split or a dividend at the custodian that the books have not booked",
                    "Find the corporate action notice and book the event."),
    "FX": ("FX rate difference", "Treasury",
           "The custodian converted the USD leg of an FX deal at another rate",
           "Compare the deal rate with the custodian's FX confirmation; claim or rebook."),
    "FEE": ("Fee not booked", "Fund accounting",
            "A custodian fee the books have not booked",
            "Check the fee against the custodian's fee schedule and book it."),
    "DUPLICATE": ("Duplicate booking", "Fund accounting",
                  "The same trade booked twice in the books",
                  "Cancel the second booking."),
    "TAX": ("Withholding tax difference", "Tax and income",
            "A dividend taxed at another rate than the books expected",
            "Check the fund's tax documentation and file a reclaim for the extra tax."),
}


# Phase 7: the model that drafts the investigation notes
NOTES_MODEL = "claude-sonnet-5-5"