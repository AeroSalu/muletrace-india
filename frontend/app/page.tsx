'use client';
import dynamic from 'next/dynamic';
import { useCallback, useEffect, useState } from 'react';
import Accuracy from '@/components/Accuracy';
import AccountPanel from '@/components/AccountPanel';
import Alerts from '@/components/Alerts';
import Cases from '@/components/Cases';
import Rules from '@/components/Rules';
import Upload from '@/components/Upload';
import { Icon, Notice } from '@/components/ui';
import { get, post, type Case, type FeedbackState, type Summary } from '@/lib/api';
import { count } from '@/lib/format';

const Rings = dynamic(() => import('@/components/Rings'), { ssr: false });
const Trail = dynamic(() => import('@/components/Trail'), { ssr: false });
const GROUPS = [['Investigate', ['rings', 'trail', 'alerts', 'cases']], ['Set up and check', ['rules', 'accuracy', 'data']]] as const;
const SAFE = 'Scores show potential risk for human review. They are not proof of wrongdoing and not a probability of fraud.';
const TABS = [['rings', 'Rings'], ['trail', 'Money trail'], ['alerts', 'Alerts'], ['cases', 'Cases'], ['rules', 'Rules'], ['accuracy', 'Accuracy'], ['data', 'Data']] as const;

export default function Page() {
  const [route, setRoute] = useState<[string, string | null]>(['rings', null]);
  const [s, setS] = useState<Summary | null>(null);
  const [error, setError] = useState('');
  const [account, setAccount] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<FeedbackState | null>(null);

  useEffect(() => {
    const read = () => { const [tab, id] = location.hash.slice(1).split('/'); setRoute([TABS.some((t) => t[0] === tab) ? tab : 'rings', id ? decodeURIComponent(id) : null]); };
    read();
    addEventListener('hashchange', read);
    return () => removeEventListener('hashchange', read);
  }, []);
  const go = (tab: string, id?: string | null) => { location.hash = id ? `${tab}/${encodeURIComponent(id)}` : tab; };
  const demo = useCallback(() => { get<Summary>('/analyses/demo').then((x) => { setS(x); setError(''); }, (e: Error) => setError(e.message)); }, []);
  useEffect(demo, [demo]);
  useEffect(() => { if (s) get<FeedbackState>(`/analyses/${s.id}/feedback`).then(setFeedback, () => setFeedback(null)); }, [s]);

  const loaded = (x: Summary, tab: string) => { setS(x); setAccount(null); go(tab); };
  const makeCase = async (ring: string | null, txn: string | null, hours = 72) => {
    try { const c = await post<Case>('/cases', { analysis_id: s!.id, ring_id: ring, txn_id: txn, hours }); setError(''); setAccount(null); go('cases', c.id); }
    catch (e) { setError((e as Error).message); }
  };
  const closeAccount = useCallback(() => setAccount(null), []);
  const [tab, id] = route;
  const side = account && ['rings', 'trail', 'alerts'].includes(tab);
  return (
    <div className="app">
      <header className="rail">
        <a className="brand" href="#rings"><svg viewBox="0 0 32 32" width="34" height="34" aria-hidden="true"><path d="M7 16 16 8l9 8-9 8z" stroke="#d8ee8b" strokeWidth="2" fill="none" /><circle cx="7" cy="16" r="3.4" fill="#fff" /><circle cx="16" cy="8" r="3.4" fill="#ff7a62" /><circle cx="16" cy="24" r="3.4" fill="#ff7a62" /><circle cx="25" cy="16" r="4.2" fill="#d8ee8b" /></svg><span>MuleTrace<small>India</small></span></a>
        <nav aria-label="Main">{GROUPS.map(([name, keys]) => <div key={name}><p>{name}</p>{keys.map((k) => <a key={k} href={`#${k}`} aria-current={tab === k ? 'page' : undefined}><Icon name={k} />{TABS.find((t) => t[0] === k)![1]}</a>)}</div>)}</nav>
        <p className="safe">{SAFE}</p>
      </header>
      <main>
        {error && <Notice kind="error">{error} {!s && <button className="secondary" onClick={demo}>Try again</button>}</Notice>}
        {!s && !error && <p className="muted big">Loading the demo data and checking every account…</p>}
        {s && <>
          <div className="head"><h1>{TABS.find((t) => t[0] === tab)![1]}</h1>
            <dl className="funnel">
              <div><dd>{count(s.quality.rows_used)}</dd><dt>Payments checked</dt></div><div><dd>{count(s.quality.accounts)}</dd><dt>Accounts</dt></div>
              <div><dd>{count(s.alerts)}</dd><dt>Alerts</dt></div><div><dd>{s.rings.length}</dd><dt>Possible rings</dt></div>
            </dl>
            <p className="source"><span className="sr">Data: </span>{s.name}</p></div>
          <div className={side ? `with-side at-${tab}` : ''}>
            <div>
              {tab === 'rings' && <Rings s={s} ringId={id} open={(x) => { setAccount(null); go('rings', x); }} account={account} onAccount={setAccount} onTrail={(t) => { setAccount(null); go('trail', t); }} onCase={makeCase} />}
              {tab === 'trail' && <Trail s={s} txn={id} open={(x) => { setAccount(null); go('trail', x); }} account={account} onAccount={setAccount} onCase={makeCase} />}
              {tab === 'alerts' && <Alerts aid={s.id} account={account} onAccount={setAccount} />}
              {tab === 'cases' && <Cases caseId={id} open={(x) => go('cases', x)} />}
              {tab === 'rules' && <Rules key={s.id} s={s} feedback={feedback} onChange={(x) => { setS(x); setAccount(null); }} />}
              {tab === 'accuracy' && <Accuracy aid={s.id} />}
              {tab === 'data' && <Upload s={s} onLoaded={(x) => loaded(x, 'data')} onDemo={() => { demo(); go('rings'); }} />}
            </div>
            {side && <AccountPanel key={account} aid={s.id} account={account} onClose={closeAccount} feedback={feedback} onFeedback={setFeedback} />}
          </div>
        </>}
      </main>
      <footer>{SAFE}</footer>
    </div>
  );
}
