# Project details

**Project:** MuleTrace India
**Team:** Envisioners
**Track:** 2, Firewall Zero (FZ-2: uncovering coordinated mule-account networks and suspicious money trails)

## Short description

MuleTrace India finds linked mule accounts in payment data and follows a reported fraud payment through them. It then ranks the accounts by how much of the money is estimated to still be there, so an analyst knows which ones to review first. Every alert shows its reasons in plain language and is presented as a potential risk, never as proof.

## The problem

Stolen money is split and passed through several accounts within minutes. Looking at one account at a time misses the group, and checking only the first account is too late because most of the money has already moved on.

## What is new

1. **Ranking by recoverable money.** The list is ordered by rupees estimated to still be present, not only by suspicion. In our tests the top 3 accounts covered 87.6% of the recoverable money, against 16.7% for the first account alone.
2. **An honest range.** Three standard tracing rules run side by side, so the analyst sees a low to high estimate where money has mixed.
3. **Protection for ordinary people.** Signs of normal use lower the score, victims are recognised, and low-risk receivers are marked "notify only".

## Features

- CSV and JSON upload with a data-quality report
- Ring discovery with the reason for every link
- Money-trail replay, with the position when reported, after 24 hours and after 72 hours
- Money-over-time chart: how fast the money leaves the first account, next to our top 3
- Explainable 0 to 100 score with points for and against
- Case workspace with status and notes, and PDF, CSV and GraphML export
- Sign-in with three roles (viewer, analyst, supervisor), separate teams, and a log of every action
- Adjustable rules, with suggestions from analyst feedback
- Built-in accuracy page, including a test where mules try to avoid detection

## Technology

| Part | Used |
|---|---|
| Screens | Next.js, TypeScript, Cytoscape.js |
| API | Python, FastAPI |
| Analysis | pandas, NetworkX |
| Storage | PostgreSQL (Neon), or SQLite when run locally |
| Reports | fpdf2 |
| Security | scrypt password hashing, server-side sessions, role checks on every request |
| Delivery | Docker |

## Evaluation criteria

- **Functionality:** the full path from file upload to exported case works, with automated tests.
- **Technical implementation:** 99.7% precision and 84.9% recall on synthetic data kept apart from tuning, with 166 of 168 rings found. On synthetic bank data published by the Reserve Bank Innovation Hub, with no rule changed, 1 in 7 alerts was a flagged mule, against 1 in 43 for a simple rule. It found 18% of the flagged mules there, against 45% for the simple rule, so finding more of them is our next goal.
- **Scalability:** a file of 2,73,785 payments is loaded and scored in about 4 seconds on a laptop, and the 18,951-payment demo in under a second. For national volumes, the per-account checks can run on separate machines because each account is scored from its own payments first.
- **Security:** analysts prepare cases, and only a supervisor can escalate or close one, or change the rules. Teams cannot open each other's data, and automated tests check this.
- **Feasibility:** it needs only a payments file, and works without device data (82.3% recall).
- **Impact:** it points the first calls at the accounts where money can still be saved.

## What comes next

Finding more of the mules in outside data (we found 18% of those flagged in the RBIH data), testing on the organisers' dataset, live updates as payments arrive, and two-step sign-in with a bank's own login system. The optional LLM summary in our idea deck is not built. Case summaries are written by fixed templates from computed facts, so they cannot invent evidence.
