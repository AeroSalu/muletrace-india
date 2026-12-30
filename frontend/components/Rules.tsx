'use client';
import { useState } from 'react';
import { post, type FeedbackState, type Summary } from '@/lib/api';
import { percent } from '@/lib/format';
import { useCan } from '@/lib/me';
import { Notice } from './ui';

const FIELDS: [string, string, string, number][] = [
  ['pass_ratio', 'Share sent on before it counts as pass-through', '%', 0.01], ['fast_minutes', 'Fast pass-through within (minutes)', '', 1],
  ['split_full', 'New receivers or senders for full points', '', 1], ['alert_score', 'Score that raises an alert', '', 1]];
const WEIGHTS: [string, string][] = [['w_pass', 'Fast pass-through'], ['w_shape', 'Split or collect'], ['w_loop', 'Money loop'], ['w_device', 'Shared device'], ['w_history', 'Change from own history'], ['w_network', 'Linked to other alerts']];

export default function Rules({ s, feedback, onChange }: { s: Summary; feedback: FeedbackState | null; onChange: (s: Summary) => void }) {
  const [v, setV] = useState<Record<string, number>>(s.settings);
  const allowed = useCan()('rules.change');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const keys = [...FIELDS.map((f) => f[0]), ...WEIGHTS.map((w) => w[0])];
  const apply = async (values: Record<string, number>) => {
    setBusy(true);
    try { onChange(await post<Summary>(`/analyses/${s.id}/settings`, Object.fromEntries(keys.map((k) => [k, values[k]])))); setError(''); }
    catch (e) { setError((e as Error).message); }
    setBusy(false);
  };
  const slider = (k: string, label: string, unit = '', step = 1, swatch = '') => (
    <label key={k} className="slide"><span>{swatch && <i className={swatch} />}{label}</span><input type="range" min={s.limits[k][0]} max={s.limits[k][1]} step={step} disabled={!allowed} value={v[k]} onChange={(e) => setV({ ...v, [k]: +e.target.value })} /><b>{unit === '%' ? percent(v[k]) : v[k]}</b></label>);
  return (
    <div className="split even">
      <section className="panel"><h2>Scoring rules</h2><p className="muted">Change a rule and rescore the same data. {s.alerts} accounts raise an alert now.</p>
        {FIELDS.map(([k, l, u, st]) => slider(k, l, u, st))}
        <h3>Points for each warning sign</h3><div className="mix" aria-hidden="true">{WEIGHTS.map(([k], i) => <i key={k} className={`m${i}`} style={{ flexGrow: Math.max(0.01, v[k]) }} />)}</div>{WEIGHTS.map(([k, l], i) => slider(k, l, '', 1, `m${i}`))}
        {!allowed && <Notice>Only a supervisor can change the rules.</Notice>}
        {allowed && <div className="row"><button disabled={busy} onClick={() => apply(v)}>{busy ? 'Rescoring…' : 'Apply and rescore'}</button><button className="secondary" disabled={busy} onClick={() => { setV(s.defaults); apply(s.defaults); }}>Reset</button></div>}
        {error && <Notice kind="error">{error}</Notice>}
      </section>
      <section className="panel"><h2>What your feedback suggests</h2>
        <p className="muted">Mark accounts as “Needs action” or “Looks ordinary”. After three accounts share a warning sign, a change is suggested here. Nothing changes until you apply it.</p>
        <p className="marked"><b>{Object.keys(feedback?.verdicts ?? {}).length}</b> {Object.keys(feedback?.verdicts ?? {}).length === 1 ? 'account' : 'accounts'} marked so far</p>
        <ul className="links">{feedback?.suggestions.map((x) => <li key={x.setting}><strong>{WEIGHTS.find((w) => w[0] === x.setting)?.[1]}</strong><span>{x.ordinary} marked ordinary, {x.suspicious} needing action. Change its points from {x.current} to {x.proposed}.</span>
          <button className="secondary" disabled={busy || !allowed} onClick={() => { const nv = { ...v, [x.setting]: x.proposed }; setV(nv); apply(nv); }}>Apply</button></li>)}</ul>
      </section>
    </div>
  );
}
