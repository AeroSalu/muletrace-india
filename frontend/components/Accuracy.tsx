'use client';
import type { Evaluation, Measured, Metric } from '@/lib/api';
import { count, percent, short } from '@/lib/format';
import { Notice, useLoad } from './ui';

const KIND: Record<string, string> = { split_collect: 'Split, then collect', pass_chain: 'Straight chain', overlapping: 'Overlapping layers', loop: 'Money loop', smurf: 'Many small payers', slow_split: 'Slow split', small_slow: 'Small and slow' };

function Pair({ label, a, b, note }: { label: string; a: number; b: number; note: string }) {
  return <div className="pair"><h3>{label}</h3><p className="muted small">{note}</p>
    {([['MuleTrace', a, 'green'], ['Simple rule', b, 'grey']] as const).map(([n, v, c]) => <div key={n} className="hbar" title={`${n}: ${percent(v, 1)}`}><span>{n}</span><div><i className={c} style={{ width: `${v * 100}%` }} /></div><b>{percent(v, 1)}</b></div>)}</div>;
}

/** One dot per alert an analyst has to open to reach one flagged mule. */
function Dots({ n, className }: { n: number; className: string }) {
  return <div className={`dots ${className}`} aria-hidden="true">{Array.from({ length: n }, (_, i) => <i key={i} className={i === 0 ? 'hit' : ''} />)}</div>;
}

/** Fixed results of the test in docs/DATA.md. The dataset itself is not part of the app. */
function Outside() {
  return (
    <section className="outside">
      <div><h2>On bank data we did not make</h2><p>Synthetic Indian bank data from the Reserve Bank Innovation Hub (FIH26 D1), with no rule changed. One bank, 56,897 accounts, 122 flagged as mules by the bank.</p>
        <p className="weak"><b>It found only 18.0% of the flagged mules</b> (22 of 122). The simple rule found 45.1%, but with 2,392 alerts to check instead of 148. Finding more is our next goal.</p></div>
      <figure><Dots n={7} className="ours" /><figcaption><b>1 in 7</b>MuleTrace alerts was a flagged mule</figcaption></figure>
      <figure><Dots n={43} className="rule" /><figcaption><b>1 in 43</b>simple-rule alerts was a flagged mule</figcaption></figure>
    </section>);
}

function ThisFile({ aid }: { aid: string }) {
  const { data } = useLoad<{ result: Measured | null }>(`/analyses/${aid}/measured`);
  const m = data?.result;
  if (!data) return null;
  if (!m) return <Notice>The loaded file has no fraud labels, so its accuracy cannot be measured. Add an accounts or labels file with an is_mule column.</Notice>;
  return (
    <section className="panel now-file"><h2>The file loaded now</h2>
      <p className="muted">{m.mules} labelled mules and {count(m.honest)} other accounts. The labels are used only for this check, never for scoring.{aid === 'demo' ? ' We looked at this demo file while building, so the test results below are the fairer measure.' : ''}</p>
      <dl className="facts result"><div><dt>Precision</dt><dd>{percent(m.precision, 1)}</dd></div><div><dt>Recall</dt><dd>{percent(m.recall, 1)}</dd></div>
        <div><dt>False-alert rate</dt><dd>{percent(m.false_alert_rate, 2)}</dd></div><div><dt>Mules flagged</dt><dd>{m.correct} of {m.mules}</dd></div><div><dt>Others flagged by mistake</dt><dd>{m.false_alerts}</dd></div></dl>
    </section>);
}

export default function Accuracy({ aid }: { aid: string }) {
  const { data: e, error } = useLoad<Evaluation>('/evaluation');
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!e) return <p className="muted">Loading results…</p>;
  const row = (name: string, m: Metric, rings: string) => <tr key={name}><td>{name}</td><td className="num">{percent(m.precision, 1)}</td><td className="num">{percent(m.recall, 1)}</td><td className="num">{rings}</td><td className="num">{m.false_alerts} ({percent(m.false_alert_rate, 2)})</td></tr>;
  return (
    <div className="stack">
      <ThisFile aid={aid} />
      <Notice>The results below come from synthetic data that we generated ourselves: {e.test_seeds.length} datasets, {count(e.payments)} payments and {count(e.mules)} mule accounts, none of them used for tuning. Real bank data will be harder.</Notice>
      <section className="panel three">
        <Pair label="Precision" note="Of the accounts flagged, how many were mules" a={e.muletrace.precision} b={e.simple_rule.precision} />
        <Pair label="Recall" note="Of all mules, how many were flagged" a={e.muletrace.recall} b={e.simple_rule.recall} />
        <div className="pair"><h3>Money found</h3><p className="muted small">Share of the {short(e.tracing.still_in_reviewable_accounts)} still recoverable</p>
          {([['Top 3 on our list', e.tracing.top_three_share, 'green'], ['First account only', e.tracing.first_account_share, 'grey']] as const).map(([n, v, c]) => <div key={n} className="hbar"><span>{n}</span><div><i className={c} style={{ width: `${v * 100}%` }} /></div><b>{percent(v, 1)}</b></div>)}</div>
      </section>
      <Outside />
      <div className="split even">
        <section className="panel"><h2>Rings found by type</h2><div className="scroll"><table><thead><tr><th>Ring type</th><th className="num">Found</th></tr></thead>
          <tbody>{Object.entries(e.rings.by_kind).map(([k, v]) => <tr key={k}><td>{KIND[k] ?? k}</td><td className="num ticks"><span aria-hidden="true">{Array.from({ length: v.total }, (_, i) => <i key={i} className={i < v.found ? 'yes' : ''} />)}</span>{v.found} of {v.total}</td></tr>)}<tr className="mark"><td>All rings</td><td className="num">{e.rings.found} of {e.rings.total}</td></tr></tbody></table></div>
          <p className="muted small">Honest look-alikes flagged by mistake: {e.lookalikes.flagged} of {e.lookalikes.total} (simple rule: {e.lookalikes.flagged_by_simple_rule}). Victims flagged: {e.victims_flagged}. False-alert rate: {percent(e.muletrace.false_alert_rate, 2)} (simple rule: {percent(e.simple_rule.false_alert_rate, 1)}).</p></section>
        <section className="panel"><h2>When the data gets harder</h2><div className="scroll"><table><thead><tr><th>Test</th><th className="num">Precision</th><th className="num">Recall</th><th className="num">Rings</th><th className="num">False alerts</th></tr></thead>
          <tbody>{row('Main test', e.muletrace, `${e.rings.found}/${e.rings.total}`)}{Object.values(e.stress_tests).map((t) => row(t.what, t.muletrace, `${t.rings_found}/${t.rings_total}`))}</tbody></table></div>
          <p className="muted small">The simple rule flags any account that sends on 80% of a ₹10,000+ credit within an hour, or deals with 8 or more accounts in a day.</p></section>
      </div>
    </div>
  );
}
