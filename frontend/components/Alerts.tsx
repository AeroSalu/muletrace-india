'use client';
import { useState } from 'react';
import type { AlertRow, Band } from '@/lib/api';
import { BandTag, Notice, useLoad } from './ui';

export default function Alerts({ aid, account, onAccount }: { aid: string; account: string | null; onAccount: (a: string) => void }) {
  const { data, error } = useLoad<AlertRow[]>(`/analyses/${aid}/alerts`);
  const clear = useLoad<AlertRow[]>(`/analyses/${aid}/cleared`);
  const [q, setQ] = useState('');
  const [band, setBand] = useState<Band | 'All' | 'Cleared'>('All');
  const [all, setAll] = useState(false);
  const rows = ((band === 'Cleared' ? clear.data : data) ?? []).filter((r) => (band === 'All' || band === 'Cleared' || r.band === band) && `${r.account_id} ${r.ring_id ?? ''}`.toLowerCase().includes(q.trim().toLowerCase()));
  return (
    <section className="panel">
      <header className="row wrap controls">
        <h2>{band === 'Cleared' ? 'Checked and not flagged' : 'Accounts to review'}</h2>
        <label>Search<input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && q.trim()) onAccount(q.trim()); }} placeholder="Account or ring" /></label>
        <fieldset><legend>Band</legend>{(['All', 'High', 'Elevated', 'Review', 'Cleared'] as const).map((b) => <button key={b} aria-pressed={band === b} className={band === b ? 'seg on' : 'seg'} onClick={() => setBand(b)}>{b}</button>)}</fieldset>
      </header>
      {band === 'Cleared' && <p className="muted">These accounts showed a warning sign, but their other activity looks ordinary, so they were not flagged.</p>}
      {error && <Notice kind="error">{error}</Notice>}
      {!data && !error && <p className="muted">Loading alerts…</p>}
      {data && <div className="scroll"><table>
        <thead><tr><th>Account</th><th>Score</th><th>Ring</th><th>{band === 'Cleared' ? 'What looked unusual' : 'Main reason'}</th><th>{band === 'Cleared' ? 'Why it was not flagged' : 'Signs of ordinary use'}</th></tr></thead>
        <tbody>{(all ? rows : rows.slice(0, 60)).map((r) => (
          <tr key={r.account_id} className={account === r.account_id ? 'mark' : ''}>
            <td><button className="linkish" onClick={() => onAccount(r.account_id)}>{r.account_id}</button></td>
            <td><BandTag band={r.band} score={r.score} /></td><td className="ring-cell">{r.ring_id ?? '–'}</td><td>{r.top_reason}</td><td>{r.why_clear ?? (r.checks.join(', ') || '–')}</td>
          </tr>))}</tbody>
      </table></div>}
      {data && rows.length === 0 && <p className="muted">No accounts match in this list. Type a full account number and press Enter to open any account.</p>}
      {!all && rows.length > 60 && <button className="secondary" onClick={() => setAll(true)}>Show all {rows.length}</button>}
    </section>
  );
}
