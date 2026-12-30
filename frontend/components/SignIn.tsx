'use client';
import { useState, type FormEvent } from 'react';
import { post, type Me, type Role } from '@/lib/api';
import { ROLE, ROLES } from '@/lib/me';
import { Icon, Notice } from './ui';

export function Logo() {
  return <svg viewBox="0 0 32 32" width="34" height="34" aria-hidden="true"><path d="M7 16 16 8l9 8-9 8z" stroke="#d8ee8b" strokeWidth="2" fill="none" /><circle cx="7" cy="16" r="3.4" fill="#fff" /><circle cx="16" cy="8" r="3.4" fill="#ff7a62" /><circle cx="16" cy="24" r="3.4" fill="#ff7a62" /><circle cx="25" cy="16" r="4.2" fill="#d8ee8b" /></svg>;
}

export function Password({ label, value, onChange, fresh, hint }: { label: string; value: string; onChange: (v: string) => void; fresh?: boolean; hint?: string }) {
  const [show, setShow] = useState(false);
  return (
    <label className="field">{label}
      <span className="secret"><input required type={show ? 'text' : 'password'} value={value} minLength={fresh ? 10 : undefined} maxLength={128} autoComplete={fresh ? 'new-password' : 'current-password'} onChange={(e) => onChange(e.target.value)} />
        <button type="button" className="ghost" aria-pressed={show} onClick={() => setShow(!show)}>{show ? 'Hide' : 'Show'}</button></span>
      {hint && <small>{hint}</small>}
    </label>);
}

/** One reported payment splitting and coming back together, drawn once as a still picture. */
function Picture() {
  const mid = [40, 100, 160, 220, 280];
  return (
    <svg className="picture" viewBox="0 0 460 320" aria-hidden="true">
      <g fill="none" stroke="#4f8576">{mid.map((y, i) => <g key={y} strokeWidth={2 + ((i * 7) % 5)}><path d={`M118 160 L235 ${y}`} /><path d={`M235 ${y} L352 160`} /></g>)}<path d="M30 160H118" strokeWidth="9" /><path d="M352 160H430" strokeWidth="3" /></g>
      <path d="M30 138 52 160 30 182 8 160z" fill="#fff" /><circle cx="118" cy="160" r="24" fill="#ff7a62" />
      {mid.map((y, i) => <circle key={y} cx="235" cy={y} r="19" fill={i === 1 ? '#ff7a62' : '#ffab4a'} />)}
      <circle cx="352" cy="160" r="35" fill="#ffab4a" stroke="#d8ee8b" strokeWidth="6" /><rect x="410" y="142" width="44" height="36" rx="8" fill="#fff" />
    </svg>);
}

export default function SignIn({ onDone, note }: { onDone: (m: Me) => void; note?: string }) {
  const [create, setCreate] = useState(false);
  const [f, setF] = useState({ team: '', name: '', username: '', password: '' });
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const run = async (what: string, work: () => Promise<Me>) => {
    setBusy(what); setError('');
    try { onDone(await work()); } catch (e) { setError((e as Error).message); setBusy(''); }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); run('form', () => post<Me>(create ? '/auth/sign-up' : '/auth/sign-in', create ? f : { username: f.username, password: f.password })); };
  const text = (k: 'team' | 'name' | 'username', label: string, auto: string) => (
    <label className="field">{label}<input required value={f[k]} maxLength={k === 'username' ? 32 : 80} autoComplete={auto} autoCapitalize={k === 'username' ? 'none' : undefined} spellCheck={false} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></label>);
  return (
    <div className="door">
      <section className="pitch">
        <p className="brand"><Logo /><span>MuleTrace<small>India</small></span></p>
        <Picture />
        <div><h1>Find where the stolen money still is</h1>
          <p>MuleTrace finds linked mule accounts, follows a reported payment, and ranks which accounts to check first.</p></div>
      </section>
      <main className="enter">
        {note && <Notice>{note}</Notice>}
        {error && <Notice kind="error">{error}</Notice>}
        <section aria-label="Demo"><h2>Try the demo</h2><p className="muted">No account needed. Pick a role to start with. You can switch later.</p>
          <div className="roles">{ROLES.map((r: Role) => <button key={r} className="role" disabled={!!busy} onClick={() => run(r, () => post<Me>('/auth/demo', { role: r }))}><span><b>{busy === r ? 'Opening…' : ROLE[r].name}</b>{ROLE[r].does}</span><Icon name="next" /></button>)}</div></section>
        <form onSubmit={submit}><h2>{create ? 'Create a team' : 'Sign in'}</h2>
          {create && <>{text('team', 'Team or bank name', 'organization')}{text('name', 'Your name', 'name')}</>}
          {text('username', 'Username', 'username')}
          <Password key={`${create}`} label="Password" value={f.password} onChange={(password) => setF({ ...f, password })} fresh={create} hint={create ? 'At least 10 characters. Three or four unrelated words work well.' : undefined} />
          <button disabled={!!busy}>{busy === 'form' ? (create ? 'Creating…' : 'Signing in…') : create ? 'Create team' : 'Sign in'}</button>
          <p>{create ? 'Already have an account?' : 'New here?'} <button type="button" className="linkish" onClick={() => { setCreate(!create); setError(''); }}>{create ? 'Sign in' : 'Create a team'}</button></p>
        </form>
        <p className="muted small">Scores show potential risk for human review, not proof of wrongdoing.</p>
      </main>
    </div>
  );
}

export function NewPassword({ forced, onDone, onLeave }: { forced?: boolean; onDone: (m: Me) => void; onLeave?: () => void }) {
  const [old, setOld] = useState('');
  const [next, setNext] = useState('');
  const [msg, setMsg] = useState<{ bad: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true);
    try { const me = await post<Me>('/auth/password', { old, new: next }); setOld(''); setNext(''); setMsg({ bad: false, text: 'Password changed. Your other devices are signed out.' }); onDone(me); }
    catch (x) { setMsg({ bad: true, text: (x as Error).message }); }
    setBusy(false);
  };
  return (
    <form onSubmit={submit}><h2>{forced ? 'Choose your own password' : 'Change password'}</h2>
      {forced && <p className="muted">You signed in with a temporary password. Replace it to continue.</p>}
      <Password label={forced ? 'Temporary password' : 'Current password'} value={old} onChange={setOld} />
      <Password label="New password" value={next} onChange={setNext} fresh hint="At least 10 characters. Three or four unrelated words work well." />
      <div className="row start"><button disabled={busy}>{busy ? 'Saving…' : 'Change password'}</button>{onLeave && <button type="button" className="secondary" onClick={onLeave}>Sign out</button>}</div>
      {msg && <Notice kind={msg.bad ? 'error' : 'info'}>{msg.text}</Notice>}
    </form>);
}
