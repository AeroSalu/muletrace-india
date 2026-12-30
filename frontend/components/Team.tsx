'use client';
import { useContext, useState, type FormEvent } from 'react';
import { post, type Entry, type Me, type Person, type Role } from '@/lib/api';
import { when } from '@/lib/format';
import { MeContext, ROLE, ROLES } from '@/lib/me';
import { NewPassword, Password } from './SignIn';
import { Notice, useLoad } from './ui';

const DOES: [string, Role[]][] = [
  ['See rings, money trails, alerts and cases', ['supervisor', 'analyst', 'viewer']], ['Load data and mark accounts', ['supervisor', 'analyst']],
  ['Create cases, add notes and export', ['supervisor', 'analyst']], ['Escalate or close a case', ['supervisor']], ['Change the scoring rules', ['supervisor']],
  ['Manage the team and see all activity', ['supervisor']]];
function Permissions({ mine }: { mine?: Role }) {
  return <section className="panel"><h2>Who can do what</h2><div className="scroll"><table className="perms"><thead><tr><th>Action</th>{ROLES.map((r) => <th key={r} className={r === mine ? 'mine' : ''}>{ROLE[r].name}</th>)}</tr></thead>
    <tbody>{DOES.map(([what, who]) => <tr key={what}><td>{what}</td>{ROLES.map((r) => <td key={r} className={r === mine ? 'mine' : ''}>{who.includes(r) ? <b className="yes">Yes</b> : <span className="muted">No</span>}</td>)}</tr>)}</tbody></table></div></section>;
}

export default function Team() {
  const me = useContext(MeContext)!;
  const { data: people, error, setData } = useLoad<Person[]>('/team');
  const log = useLoad<Entry[]>('/activity');
  const [f, setF] = useState({ name: '', username: '', role: 'analyst' as Role, password: '' });
  const [reset, setReset] = useState<{ id: string; password: string } | null>(null);
  const [msg, setMsg] = useState<{ bad: boolean; text: string } | null>(null);
  const run = async (path: string, body: unknown, method: string, done: string) => {
    try { setData(await post<Person[]>(path, body, method)); setMsg({ bad: false, text: done }); log.reload(); return true; } catch (e) { setMsg({ bad: true, text: (e as Error).message }); return false; }
  };
  const add = async (e: FormEvent) => { e.preventDefault(); if (await run('/team', f, 'POST', `${f.name} can now sign in as ${f.username.trim().toLowerCase()}. Give them the temporary password in person or by phone.`)) setF({ name: '', username: '', role: 'analyst', password: '' }); };
  return (
    <div className="stack">
      {error && <Notice kind="error">{error}</Notice>}
      {msg && <Notice kind={msg.bad ? 'error' : 'info'}>{msg.text}</Notice>}
      <section className="panel"><h2>{me.team}</h2>
        {me.demo && <p className="muted">This demo team is private to your browser. Create your own team to add people.</p>}
        <div className="scroll"><table><thead><tr><th>Name</th><th>Username</th><th>Role</th><th>Access</th>{!me.demo && <th />}</tr></thead>
          <tbody>{people?.slice().sort((a, b) => Number(b.active) - Number(a.active) || ROLES.indexOf(a.role) - ROLES.indexOf(b.role)).map((p) => { const self = p.id === me.id; return (
            <tr key={p.id}><td><b>{p.name}</b>{self && ' (you)'}</td><td>{p.username ?? '–'}</td>
              <td>{self || me.demo ? ROLE[p.role].name : <select aria-label={`Role for ${p.name}`} value={p.role} onChange={(e) => run(`/team/${p.id}`, { role: e.target.value }, 'PATCH', `${p.name} is now ${ROLE[e.target.value as Role].name}.`)}>{ROLES.map((r) => <option key={r} value={r}>{ROLE[r].name}</option>)}</select>}</td>
              <td>{p.active ? (p.must_change ? 'Waiting for first sign-in' : 'Active') : <span className="bad">Removed</span>}</td>
              {!me.demo && <td>{!self && (reset?.id === p.id
                ? <form className="row start" onSubmit={async (e) => { e.preventDefault(); if (await run(`/team/${p.id}`, { password: reset.password }, 'PATCH', `Password reset for ${p.name}. They must change it when they sign in.`)) setReset(null); }}><Password label="Temporary password" value={reset.password} onChange={(password) => setReset({ id: p.id, password })} fresh /><button>Set</button><button type="button" className="secondary" onClick={() => setReset(null)}>Cancel</button></form>
                : <div className="row start"><button className="secondary" onClick={() => setReset({ id: p.id, password: '' })}>Reset password</button><button className="secondary" onClick={() => run(`/team/${p.id}`, { active: !p.active }, 'PATCH', p.active ? `${p.name} is signed out and can no longer sign in.` : `${p.name} can sign in again.`)}>{p.active ? 'Remove access' : 'Restore access'}</button></div>)}</td>}
            </tr>); })}</tbody></table></div>
      </section>
      <div className="split even">
        {!me.demo && <section className="panel"><form onSubmit={add}><h2>Add a person</h2>
          <label className="field">Name<input required value={f.name} maxLength={80} autoComplete="off" onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="field">Username<input required value={f.username} maxLength={32} autoComplete="off" autoCapitalize="none" spellCheck={false} onChange={(e) => setF({ ...f, username: e.target.value })} /></label>
          <label className="field">Role<select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value as Role })}>{ROLES.map((r) => <option key={r} value={r}>{ROLE[r].name}</option>)}</select><small>{ROLE[f.role].does}</small></label>
          <Password label="Temporary password" value={f.password} onChange={(password) => setF({ ...f, password })} fresh hint="They must replace it the first time they sign in." />
          <button>Add person</button></form></section>}
        <Permissions />
        <section className={`panel ${me.demo ? "" : "activity"}`}><h2>Activity</h2><p className="muted">The last 200 actions. Entries cannot be edited or removed here.</p>
          {log.error && <Notice kind="error">{log.error}</Notice>}
          {log.data && !log.data.length && <p className="muted">Nothing yet. Create a case or change a rule, and it appears here.</p>}
          <ol className="history">{log.data?.map((h) => <li key={h.id}><time dateTime={h.at}>{when(h.at)}</time><span><b>{h.action}</b>{h.who} · {ROLE[h.role].name}{h.target && <> · <a href={`#cases/${h.target}`}>{h.target}</a></>}</span></li>)}</ol></section>
      </div>
    </div>
  );
}

export function You({ onMe }: { onMe: (m: Me) => void }) {
  const me = useContext(MeContext)!;
  return (
    <div className="split even">
      <section className="panel">{me.demo ? <><h2>Demo {me.role}</h2><p className="muted">Demo accounts have no password. Your demo cases stay in this browser’s private team until you leave the demo.</p></> : <><p className="muted">{me.name} · {me.username} · {me.team}</p><NewPassword onDone={onMe} /></>}</section>
      <Permissions mine={me.role} />
    </div>);
}
