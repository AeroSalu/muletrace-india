'use client';
import { useState } from 'react';
import type { Ring, Summary } from '@/lib/api';
import { useCan } from '@/lib/me';
import { bandOf, elapsed, rupees, short, when } from '@/lib/format';
import Graph, { Legend } from './Graph';
import { BandTag, Gauge, Icon, Notice, useLoad, type IconName } from './ui';

const HIDE = 'muletrace-guide-hidden';
const mark = (label: string): IconName => { const l = label.toLowerCase(); return l.includes('device') || l.includes('phone') ? 'device' : l.includes('loop') ? 'loop' : l.includes('tim') ? 'clock' : 'split'; };

/** Three steps for someone opening the shared demo without us there to explain it. */
function Guide({ s, open, onTrail, onCase }: { s: Summary; open: (id: string) => void; onTrail: (txn: string) => void; onCase: (ring: string | null, txn: string | null) => void }) {
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(HIDE) === '1'; } catch { return false; } });
  const can = useCan();
  const r = s.rings.filter((x) => x.reported && x.start_txn).sort((a, b) => b.size - a.size)[0];
  if (hidden || !r) return null;
  const hide = () => { setHidden(true); try { localStorage.setItem(HIDE, '1'); } catch { /* the choice just is not remembered */ } };
  return (
    <section className="guide" aria-label="Quick guide">
      <h2>New here?<br />Try these {can('case.write') ? 'three' : 'two'} steps</h2>
      <ol>
        <li><button onClick={() => open(r.ring_id)}><b>1</b><span><strong>Open {r.ring_id}</strong>{r.size} linked accounts, and why they are linked.</span></button></li>
        <li><button onClick={() => onTrail(r.start_txn!)}><b>2</b><span><strong>Follow the money</strong>See which accounts to check first.</span></button></li>
        {can('case.write') && <li><button onClick={() => onCase(r.ring_id, r.start_txn)}><b>3</b><span><strong>Create a case</strong>Save the evidence and export a report.</span></button></li>}
      </ol>
      <button className="ghost" onClick={hide}>Hide</button>
    </section>
  );
}

export default function Rings({ s, ringId, open, account, onAccount, onTrail, onCase }: {
  s: Summary; ringId: string | null; open: (id: string) => void; account: string | null; onAccount: (a: string) => void; onTrail: (txn: string) => void;
  onCase: (ring: string | null, txn: string | null) => void;
}) {
  const can = useCan();
  const chosen = s.rings.find((r) => r.ring_id === ringId) ?? s.rings[0];
  const { data: ring, error } = useLoad<Ring>(chosen ? `/analyses/${s.id}/rings/${chosen.ring_id}` : null);
  if (!chosen) return <Notice>No linked groups were found in this file. Check the Alerts tab for single accounts.</Notice>;
  const took = (Date.parse(`${chosen.end}Z`) - Date.parse(`${chosen.start}Z`)) / 1000;
  return (
    <>
    {s.id === 'demo' && <Guide s={s} open={open} onTrail={onTrail} onCase={onCase} />}
    <div className="split">
      <nav className="panel list" aria-label="Possible rings">
        <h2>Possible rings</h2>
        <p className="muted small">Highest review priority first</p>
        <ul>{s.rings.map((r) => (
          <li key={r.ring_id}><button className={`item ${r.ring_id === chosen.ring_id ? 'on' : ''}`} aria-current={r.ring_id === chosen.ring_id} onClick={() => open(r.ring_id)}>
            <Gauge score={r.priority} band={bandOf(r.priority)} />
            <span><b>{r.ring_id}</b><span className="muted">{r.size} accounts · {short(r.inflow)}</span>{r.reported && <span className="flag">Fraud reported</span>}</span>
          </button></li>))}</ul>
      </nav>
      <section className="stage">
        <header>
          <div><h2>{chosen.ring_id}: {chosen.size} linked accounts</h2><p><BandTag band={bandOf(chosen.priority)} score={chosen.priority} /> {when(chosen.start)} to {when(chosen.end)}</p></div>
          <div className="row">
            {chosen.start_txn && <button className="lime" onClick={() => onTrail(chosen.start_txn!)}>Follow the money</button>}
            {can('case.write') && <button className="ghost" onClick={() => onCase(chosen.ring_id, chosen.start_txn)}>Create case</button>}
          </div>
        </header>
        <dl className="figures">
          <div><dt>Money in</dt><dd>{rupees(chosen.inflow)}</dd></div><div><dt>Left as cash</dt><dd>{rupees(chosen.cash_out)}</dd></div>
          <div><dt>Start to finish</dt><dd>{elapsed(took)}</dd></div><div><dt>Transfers</dt><dd>{chosen.transfers}</dd></div>
        </dl>
        {error && <Notice kind="error">{error}</Notice>}
        {ring ? <Graph id={`${s.id}:${ring.ring_id}`} nodes={ring.nodes} edges={ring.transactions} selected={account} onSelect={onAccount} /> : <div className="graph loading">Drawing the network…</div>}
        <Legend />
      </section>
    </div>
    <section className="panel links-panel">
      <h2>What links these accounts</h2>
      {chosen.links.length ? <ul className="links">{chosen.links.map((l) => <li key={l.label + l.text}><Icon name={mark(l.label)} size={26} /><span><strong>{l.label}</strong>{l.text}</span></li>)}</ul> : <p className="muted">Linked only by the payments shown above.</p>}
    </section>
    </>
  );
}
