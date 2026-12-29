# Data, assumptions and external tools

## Data sources

All data in this repository is synthetic. `backend/muletrace/generator.py` creates it from a fixed seed. It contains no real people, accounts or UPI records. PaySim, IEEE-CIS and Elliptic were not used.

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

## Assumptions

- The same team wrote the generator and the detector, so these results are optimistic.
- An account is flagged at a score of 45 or more.
- In a money trail, an account is suggested for review if it scores 30 or more, is linked to other alerts, or received mostly money from the reported payment. Busy, long-running businesses are left out.

## External tools

Next.js, React, Cytoscape.js, FastAPI, Uvicorn, pandas, NumPy and NetworkX, SQLAlchemy, psycopg, fpdf2 and pytest, used under their own open-source licences. Exact versions are in `backend/requirements.txt` and `frontend/package-lock.json`. Claude (Anthropic) was used as an AI coding assistant. The running app makes no calls to any AI model.
