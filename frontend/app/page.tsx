'use client';
import dynamic from 'next/dynamic';
import { useCallback, useEffect, useState } from 'react';
import Accuracy from '@/components/Accuracy';
import AccountPanel from '@/components/AccountPanel';
import Alerts from '@/components/Alerts';
import Cases from '@/components/Cases';
import Rules from '@/components/Rules';
import Upload from '@/components/Upload';
import { Notice } from '@/components/ui';
import { get, post, type Case, type FeedbackState, type Summary } from '@/lib/api';
import { count } from '@/lib/format';

const Rings = dynamic(() => import('@/components/Rings'), { ssr: false });
const Trail = dynamic(() => import('@/components/Trail'), { ssr: false });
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
  const [tab, id] = route;
  const side = account && ['rings', 'trail', 'alerts'].includes(tab);
  return (
    <>
      <header className="top">
        <a className="brand" href="#rings">MuleTrace <span>India</span></a>
        <nav aria-label="Main">{TABS.map(([k, l]) => <a key={k} href={`#${k}`} aria-current={tab === k ? 'page' : undefined}>{l}</a>)}</nav>
      </header>
      <main>
        <h1 className="sr">MuleTrace India</h1>
        {error && <Notice kind="error">{error} {!s && <button className="secondary" onClick={demo}>Try again</button>}</Notice>}
        {!s && !error && <p className="muted big">Loading the demo data and checking every account…</p>}
        {s && <>
          <dl className="facts">
            <div><dt>Payments checked</dt><dd>{count(s.quality.rows_used)}</dd></div><div><dt>Accounts</dt><dd>{count(s.quality.accounts)}</dd></div>
            <div><dt>Alerts</dt><dd>{count(s.alerts)}</dd></div><div><dt>Possible rings</dt><dd>{s.rings.length}</dd></div>
            <div className="name"><dt>Data</dt><dd>{s.name}</dd></div>
          </dl>
          <div className={side ? 'with-side' : ''}>
            <div>
              {tab === 'rings' && <Rings s={s} ringId={id} open={(x) => { setAccount(null); go('rings', x); }} account={account} onAccount={setAccount} onTrail={(t) => { setAccount(null); go('trail', t); }} onCase={makeCase} />}
              {tab === 'trail' && <Trail s={s} txn={id} open={(x) => { setAccount(null); go('trail', x); }} account={account} onAccount={setAccount} onCase={makeCase} />}
              {tab === 'alerts' && <Alerts aid={s.id} account={account} onAccount={setAccount} />}
              {tab === 'cases' && <Cases caseId={id} open={(x) => go('cases', x)} />}
              {tab === 'rules' && <Rules key={s.id} s={s} feedback={feedback} onChange={(x) => { setS(x); setAccount(null); }} />}
              {tab === 'accuracy' && <Accuracy aid={s.id} />}
              {tab === 'data' && <Upload s={s} onLoaded={(x) => loaded(x, 'data')} onDemo={() => { demo(); go('rings'); }} />}
            </div>
            {side && <AccountPanel key={account} aid={s.id} account={account} onClose={() => setAccount(null)} feedback={feedback} onFeedback={setFeedback} />}
          </div>
        </>}
      </main>
      <footer>Scores show potential risk for human review. They are not proof of wrongdoing and not a probability of fraud.</footer>
    </>
  );
}
