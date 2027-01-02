# MuleTrace India

Finds groups of linked "mule" accounts in payment data, then follows a reported fraud payment and shows **which accounts to check first to recover the most money**.

**Live demo:** https://muletrace-india.onrender.com (free hosting, so the first load may take up to a minute). Pick a role under **Try the demo**. No account is needed.

**Full guide:** [MuleTrace Project Guide](docs/MuleTrace_Project_Guide.docx) (Word, 38 pages) explains every feature, algorithm and file.

Built by Team Envisioners for GDG DIT × Incursion 2027, Track 2 (Firewall Zero), problem FZ-2.

![The money trail for one reported payment](docs/trail.jpg)

> Every result is a **potential risk for human review**. It is not proof of wrongdoing, and the score is not a probability of fraud. MuleTrace never blocks or freezes an account.

## What it does

| Step | What you see |
|---|---|
| Load | Upload CSV or JSON. The app checks columns, times, amounts and duplicates, and reports every row it removes. |
| Find rings | Linked accounts are grouped, with the reason for each link: shared source, shared destination, shared device, money loop or close timing. |
| Follow the money | Replay a reported payment hop by hop and see what each account is estimated to still hold. A chart shows how quickly the money leaves the first account. |
| Decide | Accounts are ranked by money still present, with a low to high range. Accounts that look ordinary are marked "notify only". |
| Explain | Every score is a list of reasons with points, including reasons that lower it. The "Cleared" list shows honest accounts that looked unusual but were not flagged. |
| Act | Save a case, add notes and export PDF, CSV or GraphML. |
| Control | People sign in with a role. Analysts prepare cases, and only a supervisor can escalate or close one, change the rules or manage the team. Every action is logged. |
| Improve | Mark accounts as "Needs action" or "Looks ordinary". The app suggests rule changes, and you choose whether to apply them. |

## Results

Measured on 12 synthetic datasets (2,27,738 payments, 868 mule accounts) that were not used for tuning.

| | MuleTrace | Simple rule |
|---|---|---|
| Precision | **99.7%** | 35.5% |
| Recall | **84.9%** | 53.9% |
| False-alert rate | **0.02%** (2 accounts) | 7.4% (851 accounts) |

- 166 of 168 rings found, and no victim was flagged.
- Checking the top 3 accounts on our list covers **87.6%** of the money still recoverable. Checking only the first account covers 16.7%.
- **Hard case:** when mules keep back 22 to 45% of the money and wait 6 to 22 hours at each step, recall falls to 59.6% and 124 of 168 rings are found.

We generated this data ourselves, and results on data made by others are much lower (next section). The simple rule flags an account that sends on 80% of a ₹10,000+ credit within an hour, or deals with 8 or more accounts in a day. Reproduce the table with `python -m muletrace.evaluate` (about 20 seconds). How the data was made and split is in [docs/DATA.md](docs/DATA.md).

## Results on data we did not make

We ran MuleTrace, with no rule changed, on [FIH26 D1](https://www.kaggle.com/datasets/rupeshrbih/fih26-d1-core-banking), synthetic Indian bank data published by the Reserve Bank Innovation Hub (RBIH). We used one of its five banks for 18 months: 56,897 accounts, of which the bank had flagged 122 as mules.

| | MuleTrace | Simple rule | The bank's own rule alerts |
|---|---|---|---|
| Accounts flagged for review | **148** | 2,392 | 6,859 |
| Flagged mules among them | 22 of 122 | 55 of 122 | 59 of 122 |
| Precision | **14.9%** (1 in 7) | 2.3% (1 in 43) | 0.9% (1 in 116) |
| Recall | 18.0% | 45.1% | **48.4%** |
| False-alert rate | **0.22%** | 4.12% | 11.98% |

- **What works:** an alert is about 6 times more likely to be right than one from the simple rule, so analysts have far fewer accounts to check.
- **What does not work yet:** it missed 100 of the 122 flagged mules. Finding more of them is our next goal.
- With only 22 correct alerts, precision could reasonably be anywhere from 10% to 22%. RBIH says its flags are incomplete and sometimes wrong. Ring finding and money tracing were not measured on this data.

The method is in [docs/DATA.md](docs/DATA.md).

## Speed

One run on a laptop, using synthetic files. Reproduce it with `python -m muletrace.benchmark`.

| Payments | Accounts | Load and check | Score and find rings |
|---|---|---|---|
| 18,777 | 1,031 | 0.1 s | 0.2 s |
| 94,786 | 5,066 | 0.3 s | 0.8 s |
| 2,73,785 | 14,624 | 1.0 s | 2.5 s |

## Run it

You need Python 3.12 and Node.js 20.9 or newer.

```bash
git clone https://github.com/AeroSalu/muletrace-india.git
cd muletrace-india

# 1. Build the web pages
cd frontend
npm ci
npm run build

# 2. Start the app
cd ../backend
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS or Linux
pip install -r requirements.txt
python -m uvicorn muletrace.app:app --port 8000
```

Open http://localhost:8000 and pick a role under **Try the demo**, or create a team. API docs are at http://localhost:8000/docs.

With Docker: `docker build -t muletrace . && docker run -p 8000:8000 muletrace`

**Database.** Cases are saved in a local SQLite file by default. To use PostgreSQL (for example Neon), set the `DATABASE_URL` environment variable.

**File size limit.** Set `MAX_PAYMENTS` to change the largest file accepted. The free-hosting blueprint in `render.yaml` uses 1,00,000 to stay within 512 MB of memory.

**New teams.** Anyone who can open the app can create a team. Set `ALLOW_SIGNUP=false` to stop that once yours exists.

**Tests.** `pip install -r requirements-dev.txt`, then `python -m pytest` in `backend`.

## Sign-in and roles

| | Viewer | Analyst | Supervisor |
|---|---|---|---|
| See rings, money trails, alerts and cases | Yes | Yes | Yes |
| Load data, mark accounts, create cases, add notes, export | No | Yes | Yes |
| Escalate or close a case, or change a decided one | No | No | Yes |
| Change the scoring rules | No | No | Yes |
| Manage people and see all activity | No | No | Yes |

- **The server checks every request.** The screens hide what a role cannot use, but hiding is not the protection. An automated test confirms that every data address refuses anyone who is not signed in.
- **Teams are kept apart.** Cases, feedback, uploaded files and activity can be opened only by the team that owns them.
- **Passwords** are stored only as salted scrypt hashes. Sessions use a cookie that page scripts cannot read, end after 12 hours or 2 hours without use, and are stored only as hashes. Repeated wrong passwords are slowed down.
- **Access changes apply at once.** Removing someone or resetting their password signs them out everywhere. New people must replace their temporary password.
- **Activity log.** It records who created, changed or exported a case, changed a rule or changed someone's access. The app has no way to edit or delete an entry.
- **The demo** gives each browser its own private team, removed after 30 days.

## Load your own data

Open the **Data** tab. Only the payments file is required.

| File | Columns |
|---|---|
| Payments | sender, receiver, amount, time (optional: id, channel) |
| Accounts | account id (optional: bank, opened on, opening balance) |
| Devices | account id, device id |
| Reports | payment id, reported at |

Common names such as `from_account`, `target`, `nameOrig` and `timestamp` are recognised. Sample files are in [`data/demo`](data/demo). Fraud labels, if present, are never used for scoring. Please upload synthetic data only.

## How it works

```mermaid
flowchart LR
  A[CSV or JSON] --> B[FastAPI: checks and cleaning]
  B --> C[Time-ordered payments: pandas]
  C --> D[Six warning signs + ordinary-use checks]
  D --> E[Score 0 to 100 with reasons]
  E --> F[Ring finder: NetworkX]
  E --> G[Money tracer: three accounting rules]
  F --> H[Analyst screens: Next.js, Cytoscape.js]
  G --> H
  H --> I[(PostgreSQL or SQLite: teams, cases, activity)]
  H --> J[PDF, CSV, GraphML]
  H -. feedback .-> D
```

**Warning signs (points):** fast pass-through (34), linked to other alerts (30), split or collect (20), money loop (18), shared device (16), change from own history (12).

**Safeguards:** one kind of evidence alone can never leave the Low band, and High needs three kinds. Known counterparties, steady activity, normal volume, paying an established business and having reported a loss all lower the score.

**Tracing.** Once stolen money mixes with other money, no single answer is right. We run three standard rules side by side (pro rata, first in first out, last in first out) and show the range. In every test, money traced plus cash withdrawn equals the reported amount.

| Folder | Contents |
|---|---|
| `backend/muletrace` | `ingest` (files), `detect` (scores), `rings`, `trace`, `generator` (test data), `evaluate`, `benchmark`, `store`, `exports`, `accounts` (sign-in, roles, activity), `guard` (browser protections), `app` (API) |
| `frontend` | Next.js and TypeScript screens |
| `docs` | Project guide (Word), project details, data notes and evaluation results |

## Limits

- Tested on synthetic data only: our own, and one bank from RBIH's dataset, where it missed most of the flagged mules. The rules and points are starting values.
- It scores a whole file at once. It is not connected to live bank or UPI systems.
- Balances are estimates. When a file has no opening balances, the smallest possible balance is assumed.
- The largest file accepted is 3,00,000 payments (1,00,000 on the free-hosting setup) or 25 MB. The server keeps up to 3,00,000 uploaded payments in memory and drops the oldest file first.
- This is a prototype, so do not store real customer data. There is no two-step sign-in, bank single sign-on or password reset by email: a supervisor resets passwords, and a team whose only supervisor forgets theirs cannot recover it.
