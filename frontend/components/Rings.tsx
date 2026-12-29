'use client';
import type { Ring, Summary } from '@/lib/api';
import { bandOf, rupees, short, when } from '@/lib/format';
import Graph, { Legend } from './Graph';
import { BandTag, Notice, useLoad } from './ui';

export default function Rings({ s, ringId, open, account, onAccount, onTrail, onCase }: {
  s: Summary; ringId: string | null; open: (id: string) => void; account: string | null; onAccount: (a: string) => void; onTrail: (txn: string) => void;
  onCase: (ring: string | null, txn: string | null) => void;
}) {
  const chosen = s.rings.find((r) => r.ring_id === ringId) ?? s.rings[0];
  const { data: ring, error } = useLoad<Ring>(chosen ? `/analyses/${s.id}/rings/${chosen.ring_id}` : null);
  if (!chosen) return <Notice>No linked groups were found in this file. Check the Alerts tab for single accounts.</Notice>;
  return (
    <div className="split">
      <nav className="panel list" aria-label="Possible rings">
        <h2>Possible rings</h2>
        <p className="muted small">Highest review priority first</p>
        <ul>{s.rings.map((r) => (
          <li key={r.ring_id}><button className={`item ${r.ring_id === chosen.ring_id ? 'on' : ''}`} aria-current={r.ring_id === chosen.ring_id} onClick={() => open(r.ring_id)}>
            <span className="row"><b>{r.ring_id}</b><BandTag band={bandOf(r.priority)} score={r.priority} /></span>
            <span className="muted">{r.size} accounts · {short(r.inflow)} in{r.reported ? ' · reported' : ''}</span>
          </button></li>))}</ul>
      </nav>
      <section className="panel main">
        <header className="row wrap">
          <div><h2>{chosen.ring_id}: {chosen.size} linked accounts</h2><p className="muted">{rupees(chosen.inflow)} came in, {rupees(chosen.cash_out)} left as cash · {when(chosen.start)} to {when(chosen.end)}</p></div>
          <div className="row">
            {chosen.start_txn && <button onClick={() => onTrail(chosen.start_txn!)}>Follow the money</button>}
            <button className="secondary" onClick={() => onCase(chosen.ring_id, chosen.start_txn)}>Create case</button>
          </div>
        </header>
        {error && <Notice kind="error">{error}</Notice>}
        {ring ? <Graph id={`${s.id}:${ring.ring_id}`} nodes={ring.nodes} edges={ring.transactions} selected={account} onSelect={onAccount} /> : <div className="graph loading">Drawing the network…</div>}
        <Legend />
        <h3>What links these accounts</h3>
        {chosen.links.length ? <ul className="links">{chosen.links.map((l) => <li key={l.label + l.text}><strong>{l.label}</strong><span>{l.text}</span></li>)}</ul> : <p className="muted">Linked only by the payments shown above.</p>}
      </section>
    </div>
  );
}
