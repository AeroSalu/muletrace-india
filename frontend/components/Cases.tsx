'use client';
import { useState } from 'react';
import { download, post, type Case, type CaseRow } from '@/lib/api';
import { rupees, when } from '@/lib/format';
import { useCan } from '@/lib/me';
import { BandTag, Notice, useLoad } from './ui';

const STATUSES = ['Open', 'Under review', 'Escalated to bank', 'Closed: looks ordinary'];
const DECIDED = STATUSES.slice(2); // only a supervisor may set these

export default function Cases({ caseId, open }: { caseId: string | null; open: (id: string) => void }) {
  const can = useCan();
  const list = useLoad<CaseRow[]>('/cases');
  const id = caseId ?? list.data?.[0]?.id ?? null;
  if (list.error) return <Notice kind="error">{list.error}</Notice>;
  if (!list.data) return <p className="muted">Loading cases…</p>;
  if (!id) return <Notice>No cases yet. {can('case.write') ? 'Open a ring or a money trail and choose “Create case”.' : 'An analyst or a supervisor can create one.'}</Notice>;
  return (
    <div className="split">
      <nav className="panel list" aria-label="Cases"><h2>Saved cases</h2>
        <ul>{list.data.map((c) => <li key={c.id}><button className={`item ${c.id === id ? 'on' : ''}`} onClick={() => open(c.id)}><span><b>{c.title}</b><span className="muted">{when(c.created_at)}</span><span className="flag state">{c.status}</span></span></button></li>)}</ul></nav>
      <One key={id} id={id} changed={list.reload} />
    </div>
  );
}

function One({ id, changed }: { id: string; changed: () => void }) {
  const { data: c, error, setData } = useLoad<Case>(`/cases/${id}`);
  const can = useCan();
  const [notes, setNotes] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ bad: boolean; text: string } | null>(null);
  const run = async (work: () => Promise<unknown>, done: string) => {
    try { await work(); setMsg({ bad: false, text: done }); } catch (e) { setMsg({ bad: true, text: (e as Error).message }); }
  };
  const save = (body: { status?: string; notes?: string }) => run(async () => { setData(await post<Case>(`/cases/${id}`, body, 'PATCH')); changed(); }, 'Saved.');
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!c) return <p className="muted">Loading case…</p>;
  const decided = DECIDED.includes(c.status), decide = can('case.decide'), edit = can('case.write') && (decide || !decided);
  return (
    <section className="panel paper">
      <header className="row wrap"><div><h2>{c.title}</h2><p className="muted">{c.id} · {c.snapshot.dataset}</p></div>
        {can('case.export') && <div className="row">{(['pdf', 'csv', 'graph'] as const).map((k) => <button key={k} className={k === 'pdf' ? '' : 'secondary'} onClick={() => run(() => download(c.id, k), 'Download started.')}>{{ pdf: 'PDF report', csv: 'CSV', graph: 'Graph file' }[k]}</button>)}</div>}</header>
      <p className="summary">{c.snapshot.summary}</p>
      <div className="row wrap controls">
        <label>Status<select value={c.status} disabled={!edit} onChange={(e) => save({ status: e.target.value })}>{STATUSES.map((x) => <option key={x} disabled={!decide && DECIDED.includes(x)}>{x}</option>)}</select></label>
        {!decide && can('case.write') && <p className="muted small">{decided ? 'A supervisor has decided this case, so it is locked.' : 'A supervisor escalates or closes the case.'}</p>}
      </div>
      <label className="block">Analyst notes<textarea rows={4} readOnly={!edit} maxLength={20000} value={notes ?? c.notes} onChange={(e) => setNotes(e.target.value)} placeholder="What did you check, and what should happen next?" /></label>
      <div className="row">{edit && <button disabled={notes === null || notes === c.notes} onClick={() => save({ notes: notes ?? '' })}>Save notes</button>}{msg && <span role="status" className={msg.bad ? 'bad' : 'muted'}>{msg.text}</span>}</div>
      <h3>Accounts and evidence</h3>
      <div className="scroll"><table><thead><tr><th>Account</th><th>Score</th><th className="num">Still there (estimate)</th><th>Evidence</th></tr></thead>
        <tbody>{c.snapshot.accounts.map((a) => {
          const left = c.snapshot.trace?.accounts.find((x) => x.account_id === a.account_id);
          return <tr key={a.account_id}><td>{a.account_id}</td><td><BandTag band={a.band} score={a.score} /></td><td className="num">{left ? rupees(left.mid) : '–'}</td><td>{a.signals.map((x) => <div key={x.key}>{x.text}</div>)}</td></tr>;
        })}</tbody></table></div>
      <h3>Case history</h3>
      <ol className="history">{c.history.map((h) => <li key={h.id}><time dateTime={h.at}>{when(h.at)}</time><span><b>{h.action}</b>{h.who}</span></li>)}</ol>
    </section>
  );
}
