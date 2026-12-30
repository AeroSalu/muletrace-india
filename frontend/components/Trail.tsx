'use client';
import { useEffect, useMemo, useState } from 'react';
import type { Summary, Trace } from '@/lib/api';
import { elapsed, percent, rupees, when } from '@/lib/format';
import Graph, { Legend } from './Graph';
import Timeline from './Timeline';
import { useCan } from '@/lib/me';
import { Icon, Notice, useLoad } from './ui';

const seconds = (iso: string) => Date.parse(`${iso}Z`) / 1000;

export default function Trail({ s, txn, open, account, onAccount, onCase }: {
  s: Summary; txn: string | null; open: (txn: string) => void; account: string | null; onAccount: (a: string) => void;
  onCase: (ring: string | null, txn: string | null, hours: number) => void;
}) {
  const can = useCan();
  const start = txn ?? s.reports[0]?.txn_id ?? s.rings.find((r) => r.start_txn)?.start_txn ?? null;
  const report = s.reports.find((r) => r.txn_id === start);
  const [span, setSpan] = useState<'report' | '24' | '72'>('72');
  const delay = report ? seconds(report.reported_at) - seconds(report.paid_at) : 0;
  const hours = span === 'report' && report ? Math.max(0.05, delay / 3600) : span === '24' ? 24 : 72;
  const { data: t, error } = useLoad<Trace>(start ? `/analyses/${s.id}/trace/${encodeURIComponent(start)}?hours=${hours.toFixed(4)}` : null);
  const key = t ? `${s.id}:${t.txn_id}:${t.hours}` : '';
  const [play, setPlay] = useState<{ key: string; at: number; on: boolean }>({ key: '', at: 0, on: false });
  const n = t?.steps.length ?? 0;
  const at = play.key === key ? play.at : n;
  const on = play.key === key && play.on;

  useEffect(() => {
    if (!on) return;
    const id = setTimeout(() => setPlay((p) => ({ ...p, at: Math.min(n, p.at + 1), on: p.at + 1 < n })), 1100);
    return () => clearTimeout(id);
  }, [on, at, n]);

  const step = t && at > 0 ? t.steps[at - 1] : null;
  const holding = useMemo(() => {
    const h: Record<string, number> = {};
    for (const [a, v] of Object.entries(step?.holding ?? {})) h[a] = v[1];
    if (step?.cash) h['CASH-OUT'] = step.cash;
    return h;
  }, [step]);

  if (!start) return <Notice>This file has no reported payment. Open a ring and choose “Follow the money”, or search for an account in Alerts.</Notice>;
  const hold = t?.accounts.filter((a) => a.action === 'review_hold') ?? [];
  const rest = t?.accounts.filter((a) => a.action === 'notify') ?? [];
  const most = Math.max(1, ...(t?.accounts.map((a) => a.high) ?? []));
  return (
    <div className="stack">
      <section className="money">
        <div className="row wrap controls">
          <label>Reported payment
            <select value={start} onChange={(e) => open(e.target.value)}>
              {!report && <option value={start}>{start}</option>}
              {s.reports.map((r) => <option key={r.txn_id} value={r.txn_id}>{r.txn_id} · {rupees(r.amount)} · {when(r.paid_at)}</option>)}
            </select>
          </label>
          <fieldset><legend>Show the position</legend>
            {([['report', 'When it was reported'], ['24', 'After 24 hours'], ['72', 'After 72 hours']] as const).map(([v, l]) =>
              <button key={v} disabled={v === 'report' && !report} aria-pressed={span === v} className={span === v ? 'seg on' : 'seg'} onClick={() => setSpan(v)}>{l}</button>)}
          </fieldset>
          {can('case.write') && <button disabled={!t} onClick={() => onCase(report?.ring_id ?? null, start, hours)}>Create case</button>}
        </div>
        {error && <Notice kind="error">{error}</Notice>}
        {t && <div className="compare">
          <p className="hero"><b>{rupees(t.recoverable)}</b><span>of {rupees(t.amount)} is estimated to still be in {hold.length} {hold.length === 1 ? 'account' : 'accounts'} worth reviewing{report ? `. Reported ${elapsed(delay)} after the payment.` : '.'}</span></p>
          <dl>
            {([['Check only the first account', t.layer1, 'grey'], ['Check the top 3 on this list', t.top3, 'green']] as const).map(([l, v, c]) =>
              <div key={l}><dt>{l}</dt><dd><i className={c} style={{ width: `${(100 * v) / t.amount}%` }} /><b>{rupees(v)}</b><span>{percent(v / t.amount)}</span></dd></div>)}
          </dl>
        </div>}
      </section>
      <div className="split wide-right">
        <section className="stage trail">
          <div className="player">
            <button className="lime" disabled={!n} onClick={() => setPlay({ key, at: at >= n ? 0 : at, on: !on })}><Icon name={on ? 'pause' : 'play'} size={18} />{on ? 'Pause' : at >= n ? 'Replay' : 'Play'}</button>
            <input type="range" min={0} max={n} value={at} aria-label="Position in the money trail" aria-valuetext={step ? `Payment ${at} of ${n}, ${elapsed(step.seconds)} after the fraud` : 'Start'} onChange={(e) => setPlay({ key, at: +e.target.value, on: false })} />
            <output>{step ? <><b>{elapsed(step.seconds)}</b> after the fraud: {step.src} sent {rupees(step.amount)} to {step.dst === 'CASH-OUT' ? 'cash' : step.dst}</> : 'Press Play to see the money move'}</output>
          </div>
          {t ? <Graph id={key} nodes={t.nodes} edges={t.steps} victim={t.victim} selected={account} onSelect={onAccount} shown={at} holding={holding} /> : <div className="graph loading">Following the money…</div>}
          <Legend trail />
        </section>
        <section className="panel">
          <h2>Review these accounts first</h2>
          <p className="muted small">Largest estimated amount still present, first. The thin line is the range from three standard ways of tracing mixed money. Amounts under 1% of the payment are left out.</p>
          <ol className="holders">{hold.map((a) => (
            <li key={a.account_id}><button className={`item ${account === a.account_id ? 'on' : ''}`} onClick={() => onAccount(a.account_id)}>
              <span className="rank">{a.rank}</span><span className="row"><b>{a.account_id}</b><b>{rupees(a.mid)}</b></span>
              <span className="range" title={`${rupees(a.low)} to ${rupees(a.high)}`}><i className="bar" style={{ width: `${(100 * a.mid) / most}%` }} /><i className="line" style={{ left: `${(100 * a.low) / most}%`, width: `${(100 * (a.high - a.low)) / most}%` }} /></span>
              <span className="muted small">{rupees(a.low)} to {rupees(a.high)} · step {a.hop} · score {a.score}</span>
            </button></li>))}</ol>
          {t && hold.length === 0 && <p className="muted">No account holding this money shows enough evidence for a review.</p>}
          {rest.length > 0 && <><h3>Notify only, do not hold</h3><p className="muted small">These received some of the money but look ordinary.</p>
            <ul className="plain">{rest.map((a) => <li key={a.account_id} className="row"><button className="linkish" onClick={() => onAccount(a.account_id)}>{a.account_id}</button><span>{rupees(a.mid)}</span></li>)}</ul></>}
          {t && <p className="row total"><span>Already withdrawn as cash</span><b>{rupees(t.cash)}</b></p>}
        </section>
      </div>
      <Timeline key={`${s.id}:${start}`} aid={s.id} txn={start} delay={delay} />
    </div>
  );
}
