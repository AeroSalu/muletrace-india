'use client';
import { useRef, useState } from 'react';
import { upload, type Summary } from '@/lib/api';
import { count } from '@/lib/format';
import { useCan } from '@/lib/me';
import { Icon, Notice } from './ui';

const CHECKS: Record<string, string> = { missing_account: 'missing sender or receiver', bad_amount: 'bad amount', bad_time: 'bad time', self_transfer: 'sent to itself', duplicate: 'duplicate' };

export default function Upload({ s, onLoaded, onDemo }: { s: Summary; onLoaded: (s: Summary) => void; onDemo: () => void }) {
  const can = useCan();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const take = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true);
    try { onLoaded(await upload([...files])); setError(''); } catch (e) { setError((e as Error).message); }
    setBusy(false);
    if (input.current) input.current.value = '';
  };
  const q = s.quality;
  const bad = Object.entries(q.checks).filter(([, n]) => n > 0);
  return (
    <div className="split even">
      <section className="panel"><h2>Load payment data</h2>
        {can('data.upload') ? <div className="drop" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); take(e.dataTransfer.files); }}>
          <Icon name="upload" size={44} /><p>Drop CSV or JSON files here</p>
          <input ref={input} id="files" type="file" multiple accept=".csv,.json" className="hidden" onChange={(e) => take(e.target.files)} />
          <button disabled={busy} onClick={() => input.current?.click()}>{busy ? 'Checking and scoring…' : 'Choose files'}</button>
        </div> : <Notice>Your role can look at the data but not load new files. Ask an analyst or a supervisor.</Notice>}
        {error && <Notice kind="error">{error}</Notice>}
        <p>The payments file needs a sender, a receiver, an amount and a time. Accounts, devices and reported payments are optional extra files. Common column names are recognised.</p>
        <p className="muted">Use synthetic data only. Uploaded files are visible only to your team, stay in memory, and are dropped when the server restarts. Saved cases keep the payments they contain.</p>
        {s.id !== 'demo' && <button className="secondary" onClick={onDemo}>Back to the demo data</button>}
      </section>
      <section className="panel"><h2>Data quality</h2><p>{s.name}</p>
        <div className="kept" role="img" aria-label={`${count(q.rows_used)} of ${count(q.rows_read)} payments used`}><i style={{ width: `${(100 * q.rows_used) / Math.max(1, q.rows_read)}%` }} /></div>
        <table><tbody>
          <tr><td>Payments read</td><td className="num">{count(q.rows_read)}</td></tr><tr><td>Payments used</td><td className="num">{count(q.rows_used)}</td></tr>
          <tr><td>Removed</td><td className="num">{count(q.rows_dropped)}{bad.length ? ` (${bad.map(([k, n]) => `${n} ${CHECKS[k]}`).join(', ')})` : ''}</td></tr>
          <tr><td>Accounts</td><td className="num">{count(q.accounts)}</td></tr><tr><td>Accounts with no device ID</td><td className="num">{count(q.accounts_without_device)}</td></tr>
          <tr><td>Period</td><td className="num">{q.start.slice(0, 10)} to {q.end.slice(0, 10)}</td></tr>
          <tr><td>Fraud labels in file</td><td className="num">{q.has_labels ? 'Yes, never used for scoring' : 'No'}</td></tr>
        </tbody></table>
        {!q.has_devices && <Notice>No device IDs were found, so the shared-device check is off.</Notice>}
      </section>
    </div>
  );
}
