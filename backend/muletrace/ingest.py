"""Load payment files, accept common column names, and report every data-quality problem found."""
from __future__ import annotations

import io
import json
import os
import re
from dataclasses import dataclass, field

import pandas as pd

CASH = "CASH-OUT"
MAX_ROWS = int(os.environ.get("MAX_PAYMENTS") or 300_000)
ALIASES = {
    "txn_id": ["txn_id", "transaction_id", "transfer_id", "tx_id", "id", "utr", "edge_id"],
    "src": ["src", "source", "from", "sender", "from_account", "sender_id", "src_account", "source_account", "sender_account",
            "nameorig", "payer", "from_id", "debit_account"],
    "dst": ["dst", "dest", "destination", "target", "to", "receiver", "to_account", "receiver_id", "dst_account", "dest_account",
            "destination_account", "receiver_account", "namedest", "payee", "beneficiary", "beneficiary_id", "to_id", "credit_account"],
    "amount": ["amount", "amt", "value", "amount_inr", "txn_amount", "transaction_amount", "amount_paid"],
    "ts": ["ts", "timestamp", "time", "datetime", "date", "txn_time", "transaction_time", "created_at", "transaction_date", "step"],
    "channel": ["channel", "type", "mode", "payment_mode", "txn_type", "payment_format", "transaction_type"],
    "account_id": ["account_id", "account", "acc_id", "account_no", "node_id", "id"],
    "device_id": ["device_id", "device", "device_fingerprint", "phone_id", "imei"],
    "opened_on": ["opened_on", "open_date", "created_at", "account_open_date", "opened_at", "creation_date"],
    "opening_balance": ["opening_balance", "balance", "initial_balance", "start_balance"],
    "is_mule": ["is_mule", "label", "mule", "is_fraud", "isfraud", "is_suspicious", "fraud", "is_laundering"],
}


class DataError(ValueError):
    """The file cannot be used; the message says why in plain words."""


@dataclass
class Dataset:
    name: str
    transactions: pd.DataFrame
    accounts: pd.DataFrame
    devices: pd.DataFrame
    reports: pd.DataFrame
    labels: pd.DataFrame | None = None
    scenarios: pd.DataFrame | None = None
    scenario_transactions: pd.DataFrame | None = None
    quality: dict = field(default_factory=dict)


def _norm(c) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_")


def _pick(df: pd.DataFrame, wanted: list[str]) -> pd.DataFrame:
    cols, out = {_norm(c): c for c in df.columns}, {}
    for w in wanted:
        hit = next((cols[a] for a in ALIASES[w] if a in cols and cols[a] not in out.values()), None)
        if hit is not None:
            out[w] = hit
    return df[list(out.values())].rename(columns={v: k for k, v in out.items()})


def _clean_id(s: pd.Series) -> pd.Series:
    return s.astype("string").str.strip().replace({"": pd.NA, "nan": pd.NA, "None": pd.NA})


def _times(s: pd.Series) -> pd.Series:
    num = pd.to_numeric(s, errors="coerce")
    if num.notna().mean() > 0.9:
        big = num.max()
        if big > 1e11:
            return pd.to_datetime(num, unit="ms", errors="coerce")
        if big > 1e8:
            return pd.to_datetime(num, unit="s", errors="coerce")
        return pd.Timestamp("2026-01-01") + pd.to_timedelta(num, unit="h")  # PaySim-style hourly steps
    out = pd.to_datetime(s, errors="coerce", format="mixed", utc=True)
    return out.dt.tz_localize(None)


def build(name: str, transactions: pd.DataFrame, accounts=None, devices=None, reports=None, labels=None, scenarios=None,
          scenario_transactions=None) -> Dataset:
    if len(transactions) > MAX_ROWS:
        raise DataError(f"The file has {len(transactions):,} payments; this prototype accepts up to {MAX_ROWS:,}.")
    tx = _pick(transactions, ["txn_id", "src", "dst", "amount", "ts", "channel"])
    missing = [c for c in ("src", "dst", "amount", "ts") if c not in tx]
    if missing:
        plain = dict(src="sender account", dst="receiver account", amount="amount", ts="time")
        raise DataError("Could not find these columns in the payments file: " + ", ".join(plain[m] for m in missing)
                        + f". Columns found: {', '.join(map(str, transactions.columns[:20]))}.")
    n0 = len(tx)
    if "txn_id" not in tx:
        tx.insert(0, "txn_id", [f"TX{i + 1:06d}" for i in range(n0)])
    if "channel" not in tx:
        tx["channel"] = ""
    for c in ("txn_id", "src", "dst"):
        tx[c] = _clean_id(tx[c])
    tx["channel"] = tx["channel"].astype("string").fillna("").str.strip()
    cashy = tx["channel"].str.upper().isin(["ATM", "CASH", "CASH_OUT", "CASH-OUT", "WITHDRAWAL"])
    tx.loc[cashy, "dst"] = CASH
    tx["amount"] = pd.to_numeric(tx["amount"], errors="coerce")
    tx["ts"] = _times(tx["ts"])
    checks = {}
    for key, bad in (("missing_account", tx.src.isna() | tx.dst.isna()), ("bad_amount", tx.amount.isna() | (tx.amount <= 0)),
                     ("bad_time", tx.ts.isna()), ("self_transfer", (tx.src == tx.dst).fillna(False))):
        checks[key] = int(bad.sum())
        tx = tx[~bad.reindex(tx.index)]
    dup = tx.duplicated("txn_id") | tx.duplicated(["src", "dst", "amount", "ts"])
    checks["duplicate"] = int(dup.sum())
    tx = tx[~dup]
    if tx.empty:
        raise DataError("No usable payments were left after the data checks.")
    tx = tx.astype({"txn_id": str, "src": str, "dst": str, "channel": str}).sort_values(["ts", "txn_id"], kind="stable").reset_index(drop=True)

    ids = sorted((set(tx.src) | set(tx.dst)) - {CASH})
    acc, lab = pd.DataFrame({"account_id": ids}), labels
    if accounts is not None and len(accounts):
        extra = _pick(accounts, ["account_id", "device_id", "opened_on", "opening_balance", "is_mule"])
        bank = next((c for c in accounts.columns if _norm(c) in ("bank", "bank_name", "ifsc")), None)
        if bank:
            extra["bank"] = accounts[bank]
        if "account_id" in extra:
            extra["account_id"] = _clean_id(extra["account_id"])
            extra = extra.dropna(subset=["account_id"]).drop_duplicates("account_id")
            if "is_mule" in extra:
                if lab is None:
                    lab = extra[["account_id", "is_mule"]].copy()
                extra = extra.drop(columns="is_mule")  # the detector never sees labels
            if "device_id" in extra:
                if devices is None:
                    devices = extra[["account_id", "device_id"]]
                extra = extra.drop(columns="device_id")
            acc = acc.merge(extra, on="account_id", how="left")
    for c in ("bank", "opened_on", "opening_balance"):
        if c not in acc:
            acc[c] = None
    acc["opening_balance"] = pd.to_numeric(acc["opening_balance"], errors="coerce")
    acc["opened_on"] = pd.to_datetime(acc["opened_on"], errors="coerce")
    dev = pd.DataFrame(columns=["account_id", "device_id"])
    if devices is not None and len(devices):
        dev = _pick(devices, ["account_id", "device_id"])
        if {"account_id", "device_id"} <= set(dev):
            dev = dev.assign(account_id=_clean_id(dev.account_id), device_id=_clean_id(dev.device_id)).dropna().drop_duplicates()
            dev = dev[dev.account_id.isin(ids)].astype(str)
        else:
            dev = pd.DataFrame(columns=["account_id", "device_id"])
    rep = pd.DataFrame(columns=["txn_id", "reported_at"])
    if reports is not None and len(reports):
        rep = reports[["txn_id", "reported_at"]].copy()
        rep["reported_at"] = pd.to_datetime(rep["reported_at"], errors="coerce")
        rep = rep[rep.txn_id.isin(tx.txn_id)].dropna()
    if lab is not None:
        lab = lab.copy()
        lab["is_mule"] = lab["is_mule"].map(lambda v: int(str(v).strip().lower() in ("1", "1.0", "true", "yes", "mule", "fraud", "suspicious")))
        lab = lab[lab.account_id.isin(ids)]
        if lab.empty:
            lab = None
    quality = dict(rows_read=n0, rows_used=len(tx), rows_dropped=n0 - len(tx), checks=checks, accounts=len(ids),
                   accounts_without_device=len(set(ids) - set(dev.account_id)), has_devices=bool(len(dev)),
                   has_labels=lab is not None, start=tx.ts.min().isoformat(), end=tx.ts.max().isoformat(),
                   total_amount=float(tx.amount.sum()))
    return Dataset(name, tx, acc, dev, rep, lab, scenarios, scenario_transactions, quality)


def read_table(filename: str, raw: bytes) -> pd.DataFrame:
    low = filename.lower()
    try:
        if low.endswith(".json"):
            data = json.loads(raw)
            if isinstance(data, dict):
                data = next((v for k, v in data.items() if k.lower() in ("transactions", "transfers", "edges", "links")), data)
            return pd.DataFrame(data)
        return pd.read_csv(io.BytesIO(raw), dtype=str)
    except Exception as e:  # noqa: BLE001 - any parser failure gets the same plain message
        raise DataError(f"{filename} could not be read as {'JSON' if low.endswith('.json') else 'CSV'}.") from e


def from_uploads(name: str, files: dict[str, bytes]) -> Dataset:
    """Work out which uploaded file is which from its columns."""
    parts: dict[str, pd.DataFrame] = {}
    for fn, raw in files.items():
        if fn.lower().endswith(".json"):
            try:
                data = json.loads(raw)
            except ValueError as e:
                raise DataError(f"{fn} is not valid JSON.") from e
            if isinstance(data, dict):
                for k, v in data.items():
                    key = {"transactions": "transactions", "transfers": "transactions", "edges": "transactions", "links": "transactions",
                           "accounts": "accounts", "nodes": "accounts", "devices": "devices"}.get(k.lower())
                    if key and isinstance(v, list):
                        parts[key] = pd.DataFrame(v)
                continue
        df = read_table(fn, raw)
        cols = {_norm(c) for c in df.columns}
        has = lambda k: any(a in cols for a in ALIASES[k])  # noqa: E731
        if has("src") and has("dst") and has("amount"):
            parts["transactions"] = df
        elif "reported_at" in cols and "txn_id" in cols:
            parts["reports"] = df
        elif has("device_id") and has("account_id") and len(cols) <= 3:
            parts["devices"] = df
        elif has("is_mule") and has("account_id") and not has("opened_on"):
            parts["labels"] = _pick(df, ["account_id", "is_mule"])
        elif has("account_id"):
            parts["accounts"] = df
    if "transactions" not in parts:
        raise DataError("No payments file found. It needs a sender, a receiver, an amount and a time column.")
    return build(name, **parts)
