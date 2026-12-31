'use client';
import { useRef, useState, type FormEvent } from 'react';
import { post, type Me, type Role } from '@/lib/api';
import { ROLE, ROLES } from '@/lib/me';
import Flow from './Flow';
import { Icon, Notice } from './ui';

export function Logo() {
  return <svg className="logo" viewBox="0 0 26 26" width="26" height="26" aria-hidden="true"><path d="M1 10h6v6H1zM10 1h6v6h-6zM10 10h6v6h-6zM10 19h6v6h-6z" fill="currentColor" /><path d="M19 10h6v6h-6z" fill="#0f5bff" /></svg>;
}

const PIXELS: Record<Role, string[]> = {
  supervisor: ['#########', '#.......#', '#......##', '#.....#.#', '##...#..#', '#.#.#...#', '#..#....#', '#.......#', '#########'],
  analyst: ['.####....', '#....#...', '#....#...', '#....#...', '#....#...', '.####....', '.....##..', '......##.', '.......##'],
  viewer: ['.........', '..#####..', '.#.....#.', '#..###..#', '#..###..#', '#..###..#', '.#.....#.', '..#####..', '.........'],
};
function Pixels({ of }: { of: Role }) {
  return <svg className="pixels" viewBox="0 0 90 90" width="54" height="54" aria-hidden="true">{PIXELS[of].flatMap((row, y) => [...row].map((p, x) => p === '#' && <rect key={`${x}-${y}`} x={x * 10} y={y * 10} width="9" height="9" />))}</svg>;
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
  const first = useRef<HTMLFormElement>(null);
  return (
    <div className="door"><div className="sheet">
      <header className="doorbar"><p className="brand"><Logo /><span>MuleTrace India</span></p><button className="secondary" onClick={() => { first.current?.scrollIntoView({ block: 'center' }); first.current?.querySelector('input')?.focus({ preventScroll: true }); }}>Sign in</button></header>
      <main>
        <section className="top">
          <Flow />
          <div className="pitch"><h1>Find where the <em>stolen money</em> still is</h1>
            <p>MuleTrace finds linked mule accounts, follows a reported payment, and ranks which accounts to check first.</p></div>
          <form ref={first} onSubmit={submit}><h2>{create ? 'Create a team' : 'Sign in'}</h2>
            {note && <Notice>{note}</Notice>}
            {error && <Notice kind="error">{error}</Notice>}
            {create && <>{text('team', 'Team or bank name', 'organization')}{text('name', 'Your name', 'name')}</>}
            {text('username', 'Username', 'username')}
            <Password key={`${create}`} label="Password" value={f.password} onChange={(password) => setF({ ...f, password })} fresh={create} hint={create ? 'At least 10 characters. Three or four unrelated words work well.' : undefined} />
            <button disabled={!!busy}>{busy === 'form' ? (create ? 'Creating…' : 'Signing in…') : create ? 'Create team' : 'Sign in'}</button>
            <p>{create ? 'Already have an account?' : 'New here?'} <button type="button" className="linkish" onClick={() => { setCreate(!create); setError(''); }}>{create ? 'Sign in' : 'Create a team'}</button></p>
          </form>
        </section>
        <section className="try" aria-label="Demo"><div><h2>Try the demo</h2><p>No account needed. Pick a role to start with. You can switch later.</p></div>
          <div className="roles">{ROLES.map((r: Role) => <button key={r} className="role" disabled={!!busy} onClick={() => run(r, () => post<Me>('/auth/demo', { role: r }))}><Pixels of={r} /><span><b>{busy === r ? 'Opening…' : ROLE[r].name}</b>{ROLE[r].does}</span><Icon name="next" /></button>)}</div></section>
      </main>
      <footer>Scores show potential risk for human review, not proof of wrongdoing.</footer>
    </div></div>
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
