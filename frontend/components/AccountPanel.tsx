'use client';
import { useEffect, useState } from 'react';
import { post, type Account, type FeedbackState } from '@/lib/api';
import { rupees, when } from '@/lib/format';
import { useCan } from '@/lib/me';
import { Gauge, Icon, Notice, useLoad } from './ui';

export default function AccountPanel({ aid, account, onClose, feedback, onFeedback }: {
  aid: string; account: string; onClose: () => void; feedback: FeedbackState | null; onFeedback: (f: FeedbackState) => void;
}) {
  const { data: a, error } = useLoad<Account>(`/analyses/${aid}/accounts/${encodeURIComponent(account)}`);
  const can = useCan();
  const [problem, setProblem] = useState('');
  const verdict = feedback?.verdicts[account];
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    addEventListener('keydown', key);
    return () => removeEventListener('keydown', key);
  }, [onClose]);
  const mark = async (v: string) => {
    try { onFeedback(await post<FeedbackState>(`/analyses/${aid}/feedback`, { account_id: account, verdict: verdict === v ? null : v })); setProblem(''); }
    catch (e) { setProblem((e as Error).message); }
  };
  return (
    <aside className="account" aria-label={`Evidence for ${account}`}>
      <header className="row"><h2>{account}</h2><button className="ghost" onClick={onClose}><Icon name="close" size={16} />Close</button></header>
      {error && <Notice kind="error">{error}</Notice>}
      {!a && !error && <p className="muted">Loading evidence…</p>}
      {a && <>
        <div className="who"><Gauge score={a.score} band={a.band} size={84} /><div><b>{a.band === 'Low' ? 'Low risk' : a.band === 'Review' ? 'Worth a review' : `${a.band} risk`}</b><span className="muted">{a.ring_id ?? 'Not in a ring'}{a.bank ? ` · ${a.bank}` : ''}{a.opened_on ? ` · opened ${a.opened_on}` : ''}</span></div></div>
        <dl className="inout"><div><dt>Received</dt><dd>{rupees(a.received)}</dd></div><div><dt>Sent</dt><dd>{rupees(a.sent)}</dd></div><div><dt>Payments</dt><dd>{a.payments}</dd></div></dl>
        <h3>Why it was scored</h3>
        {a.signals.length === 0 && <p className="muted">No warning signs found.</p>}
        <ul className="why">
          {a.signals.map((s) => <li key={s.key}><b className="plus">+{s.points}</b><span><strong>{s.label}</strong><i className="plus-bar" style={{ width: `${Math.min(100, (100 * s.points) / 34)}%` }} />{s.text}</span></li>)}
          {a.context.map((s) => <li key={s.label}><b className="minus">−{s.points}</b><span><strong>{s.label}</strong><i className="minus-bar" style={{ width: `${Math.min(100, (100 * s.points) / 34)}%` }} />{s.text}</span></li>)}
        </ul>
        {a.limit && <Notice>{a.limit}</Notice>}
        {can('feedback') && <><h3>Your view</h3>
        <div className="row">
          <button aria-pressed={verdict === 'suspicious'} className={verdict === 'suspicious' ? '' : 'secondary'} onClick={() => mark('suspicious')}>Needs action</button>
          <button aria-pressed={verdict === 'ordinary'} className={verdict === 'ordinary' ? '' : 'secondary'} onClick={() => mark('ordinary')}>Looks ordinary</button>
        </div></>}
        {problem && <Notice kind="error">{problem}</Notice>}
        <h3>Payments around the alert</h3>
        <div className="scroll"><table>
          <thead><tr><th>Time</th><th>Other account</th><th className="num">Amount</th></tr></thead>
          <tbody>{a.transactions.map((t) => {
            const out = t.src === account;
            return <tr key={t.txn_id} className={t.evidence ? 'mark' : ''}><td>{when(t.ts)}</td><td>{out ? 'To ' : 'From '}{out ? t.dst : t.src}</td><td className="num">{out ? '−' : '+'}{rupees(t.amount)}</td></tr>;
          })}</tbody>
        </table></div>
        <p className="muted small">Highlighted rows are the payments used as evidence.</p>
      </>}
    </aside>
  );
}
