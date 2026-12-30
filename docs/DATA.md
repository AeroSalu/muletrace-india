# Data, assumptions and external tools

## Data sources

All data in this repository is synthetic. `backend/muletrace/generator.py` creates it from a fixed seed. It contains no real people, accounts or UPI records. PaySim, IEEE-CIS and Elliptic were not used.

For one outside test we used [FIH26 D1 - Core Banking and Labels](https://www.kaggle.com/datasets/rupeshrbih/fih26-d1-core-banking) by the Reserve Bank Innovation Hub (RBIH), licensed CC BY-NC-SA 4.0. It is also synthetic. None of its files are in this repository.

The organisers' common transaction graph was not available to us when this was written. The Data tab accepts CSV and JSON files, and when a file has labels the Accuracy tab reports precision, recall and false-alert rate for it.

## What one dataset contains

About 1,000 accounts and 19,000 payments over 45 days.

| Group | Behaviour |
|---|---|
| Ordinary people | Salary, rent, bills, shopping, friends, ATM withdrawals. Some families share a phone. |
| Shops, billers, suppliers, employers | Many payers or many payees, every day |
| Honest look-alikes | Group collections paid to a vendor soon after, and new accounts passing on one large payment |
| Mule rings (14) | Seven types: split then collect, straight chain, overlapping layers, money loop, many small payers, slow split, small and slow |

Rings use new, dormant and rented accounts. Only some share a phone, some device IDs are missing, and about a quarter leave partly through a real business.

## How we measured

| Purpose | Seeds |
|---|---|
| Tuning the rules | 101 to 106 |
| First check, which led to two changes | 2001 to 2012 |
| **Published results** | **3001 to 3012**, run after the rules were fixed |

The two changes were a weaker signal for patient mules and protection for people who report a loss. The demo file (seed 2027) was seen during development, so its accuracy is shown separately.

- **Precision:** flagged accounts that are mules, divided by all flagged accounts
- **Recall:** flagged mules, divided by all mules
- **False-alert rate:** other accounts flagged, divided by all other accounts
- **Ring found:** at least half of its mules (and at least two) appear together in one reported ring

## Test on outside data (RBIH FIH26 D1)

Run on 30 December 2026 with the default rules and no tuning. The method was written down before any score was compared with a mule flag.

- **Data:** Deccan Urban Co-operative Bank, April 2024 to September 2025. 68,96,506 payments and 56,897 accounts, of which 122 (0.21%) are on the bank's mule-flag list.
- **Input:** successful customer payments and account opening dates. Bank-generated entries, failed payments, device data, alerts, flags and fraud reports were left out.
- **Outside accounts:** the bank sees only its own side of a payment, and other accounts are masked. When both sides of a transfer inside the bank could be matched by amount, time and account endings, they were joined.
- **Scoring:** each month was scored alone, and an account counts as flagged if any month reached a score of 45.
- **Result:** 148 alerts, 22 correct. Precision 14.9% (95% range 10.0 to 21.5), recall 18.0% (12.2 to 25.8), false-alert rate 0.22%. Average precision is 0.052, against 0.012 for the simple rule and 0.002 for random order.
- **Timing:** 20 of the 22 were alerted no later than the month the bank flagged them.
- **First run discarded:** our test script passed the dates wrongly, so we fixed it and ran again before looking at any flag. The app was not affected.
- **Not measured:** ring finding, money tracing and shared devices, and the other four banks.

RBIH says the flags are incomplete and sometimes wrong, so a mule that was never flagged counts here as a false alert.

## Assumptions

- The same team wrote the generator and the detector, so the results on our own data are optimistic. The outside test shows by how much.
- An account is flagged at a score of 45 or more.
- In a money trail, an account is suggested for review if it scores 30 or more, is linked to other alerts, or received mostly money from the reported payment. Busy, long-running businesses are left out.

## External tools

Next.js, React, Cytoscape.js, FastAPI, Uvicorn, pandas, NumPy and NetworkX, SQLAlchemy, psycopg, fpdf2 and pytest, used under their own open-source licences. Exact versions are in `backend/requirements.txt` and `frontend/package-lock.json`. Claude (Anthropic) was used as an AI coding assistant. The running app makes no calls to any AI model.
