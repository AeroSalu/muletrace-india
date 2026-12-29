"""Turn a saved case into a PDF report, a CSV of its payments, or a graph file."""
from __future__ import annotations

import csv
import io

import networkx as nx
from fpdf import FPDF
from fpdf.enums import XPos, YPos

DISCLAIMER = ("This report lists potential risk indicators for human review. It is not proof of wrongdoing, and the score is not a probability of fraud. "
              "Any hold or freeze must follow the bank's own process and the law.")
NAVY, GREEN, GREY = (17, 24, 39), (31, 138, 61), (90, 98, 112)


def _t(s) -> str:
    s = str(s).replace("₹", "Rs ").replace("→", "->").replace("–", "-").replace("—", "-").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return s.encode("latin-1", "replace").decode("latin-1")


def _money(x) -> str:
    from .detect import rupees
    return rupees(x or 0)


class _Pdf(FPDF):
    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.set_text_color(*GREY)
        self.cell(0, 5, f"MuleTrace India | potential risk for review, not proof | page {self.page_no()}", align="C")


def pdf(case: dict) -> bytes:
    snap, p = case["snapshot"], _Pdf()
    p.set_title(_t(case["title"]))
    p.set_auto_page_break(True, 16)
    p.add_page()

    def para(text, size=10, bold=False, color=NAVY, gap=1.5):
        p.set_font("Helvetica", "B" if bold else "", size)
        p.set_text_color(*color)
        p.multi_cell(0, size * 0.52, _t(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="L")
        p.ln(gap)

    def head(text):
        if p.get_y() > 250:
            p.add_page()
        p.ln(2)
        para(text, 13, True, GREEN)

    def table(cols, widths, rows, right=()):
        p.set_font("Helvetica", size=8.5)
        p.set_text_color(*NAVY)
        with p.table(col_widths=widths, line_height=5, text_align=["RIGHT" if i in right else "LEFT" for i in range(len(cols))], borders_layout="HORIZONTAL_LINES") as t:
            for r in [cols] + rows:
                row = t.row()
                for v in r:
                    row.cell(_t(v))

    para("MuleTrace India: case report", 18, True)
    para(f"{case['id']}  |  {case['title']}  |  Status: {case['status']}  |  Created {case['created_at'][:10]}", 10, color=GREY)
    para(DISCLAIMER, 9, color=GREY)
    head("Summary")
    para(snap["summary"])
    tr = snap.get("trace")
    if tr:
        head("Accounts to review first")
        para(f"Estimated position {tr['hours']:g} hours after the reported payment of {_money(tr['amount'])}. The range covers three standard ways of "
             "following money through a mixed balance.", 9)
        table(["Order", "Account", "Still there (estimate)", "Range", "Score", "Suggested step"], (12, 34, 34, 46, 14, 40),
              [[r.get("rank") or "-", r["account_id"], _money(r["mid"]), f"{_money(r['low'])} to {_money(r['high'])}", r["score"],
                "Review for a hold" if r["action"] == "review_hold" else "Notify, no hold"] for r in tr["accounts"][:15]], right=(2, 3, 4))
        p.ln(2)
        para(f"Already withdrawn as cash (estimate): {_money(tr['cash'])}.", 9)
    head("Evidence for each account")
    for a in snap["accounts"][:25]:
        para(f"{a['account_id']}   score {a['score']} ({a['band']})", 10, True, gap=0.5)
        for s in a["signals"]:
            para(f"  + {s['points']:g}  {s['label']}: {s['text']}", 9, gap=0.3)
        for s in a["context"]:
            para(f"  - {s['points']:g}  {s['label']}: {s['text']}", 9, color=GREEN, gap=0.3)
        p.ln(1.5)
    head("Payments in this case")
    table(["Time", "Payment", "From", "To", "Amount", "Channel"], (36, 24, 32, 32, 30, 22),
          [[t["ts"].replace("T", " "), t["txn_id"], t["src"], t["dst"], _money(t["amount"]), t["channel"]] for t in snap["transactions"][:120]], right=(4,))
    if case["notes"].strip():
        head("Analyst notes")
        para(case["notes"])
    return bytes(p.output())


def _safe(v):
    """Stop spreadsheet programs from running text in uploaded data as a formula."""
    return "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v


def payments_csv(case: dict) -> bytes:
    snap, out = case["snapshot"], io.StringIO()
    scores = {a["account_id"]: a["score"] for a in snap["accounts"]}
    w = csv.writer(out)
    w.writerow(["txn_id", "time", "from_account", "to_account", "amount_inr", "channel", "from_score", "to_score", "note"])
    for t in snap["transactions"]:
        w.writerow([_safe(v) for v in (t["txn_id"], t["ts"], t["src"], t["dst"], t["amount"], t["channel"], scores.get(t["src"], ""), scores.get(t["dst"], ""),
                                       "potential risk for review")])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def graphml(case: dict) -> bytes:
    snap, g = case["snapshot"], nx.MultiDiGraph()
    for a in snap["accounts"]:
        g.add_node(a["account_id"], score=a["score"], band=a["band"], reasons="; ".join(s["text"] for s in a["signals"]))
    for t in snap["transactions"]:
        g.add_edge(t["src"], t["dst"], key=t["txn_id"], amount=float(t["amount"]), time=t["ts"], channel=t["channel"])
    buf = io.BytesIO()
    nx.write_graphml(g, buf)
    return buf.getvalue()
