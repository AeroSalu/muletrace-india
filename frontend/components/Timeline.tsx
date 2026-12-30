'use client';
import { useLayoutEffect, useRef, useState } from 'react';
import type { Timeline as Data } from '@/lib/api';
import { percent, rupees } from '@/lib/format';
import { Notice, useLoad } from './ui';

const H = 280, TOP = 16, BOTTOM = 34, LEFT = 50, RIGHT = 62;
const label = (h: number) => (h < 1 ? `${Math.round(h * 60)} min` : `${h} h`);

/** Position of any moment on the evenly spaced checkpoints. */
function place(hours: number[], h: number) {
  if (h <= hours[0]) return 0;
  const i = hours.findIndex((x) => x >= h);
  return i < 0 ? hours.length - 1 : i - 1 + (h - hours[i - 1]) / (hours[i] - hours[i - 1]);
}

export default function Timeline({ aid, txn, delay }: { aid: string; txn: string; delay: number }) {
  const { data, error } = useLoad<Data>(`/analyses/${aid}/trace/${encodeURIComponent(txn)}/timeline`);
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(280);
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);

  useLayoutEffect(() => {
    if (!box.current) return;
    const el = box.current, fit = () => setWidth(Math.max(280, el.clientWidth));
    fit();
    const watch = new ResizeObserver(fit);
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  const points = data?.points ?? [];
  const share = (n: number) => n / (data?.amount ?? 1);
  const x = (i: number) => LEFT + (i * (width - LEFT - RIGHT)) / Math.max(1, points.length - 1);
  const y = (v: number) => TOP + (1 - Math.min(1, v)) * (H - TOP - BOTTOM);
  const path = (k: 'first' | 'top3') => points.map((p, i) => `${i ? 'L' : 'M'}${x(i)},${y(share(p[k]))}`).join('');
  // Lead with the first moment at which most of the money has left the first account.
  const moved = points.findIndex((p) => share(p.first) < 0.5);
  const main = points[moved < 0 ? points.length - 1 : moved];
  const last = points[points.length - 1];
  const at = hover === null ? null : points[hover];
  const reported = delay > 0 && points.length ? x(place(points.map((p) => p.hours), delay / 3600)) : null;
  return (
    <section className="panel">
      <header className="row wrap"><h2>Why speed matters</h2>{data && <button className="secondary" aria-pressed={table} onClick={() => setTable(!table)}>{table ? 'Show as chart' : 'Show as table'}</button>}</header>
      {main && <p className="speed">After {label(main.hours)}, the first account holds <b>{percent(share(main.first))}</b> of the money. The top 3 on our list hold <b>{percent(share(main.top3))}</b>.</p>}
      {error && <Notice kind="error">{error}</Notice>}
      <ul className="legend" aria-hidden={table}><li><i className="key green" />Top 3 on our list</li><li><i className="key dash" />First account only</li><li><i className="key area" />Extra money found by checking the top 3</li></ul>
      <div ref={box} className="timeline" style={{ height: table ? 0 : H }} onPointerLeave={() => setHover(null)}
        onPointerMove={(e) => { if (!points.length || table) return; const left = e.currentTarget.getBoundingClientRect().left; setHover(Math.max(0, Math.min(points.length - 1, Math.round(((e.clientX - left - LEFT) / (width - LEFT - RIGHT)) * (points.length - 1))))); }}>
        {!data && !error && <p className="muted">Checking each moment…</p>}
        {data && !table && <svg width={width} height={H} role="img" aria-label="Share of the reported money in the first account and in the top 3 accounts over time. Choose Show as table for the values.">
          <path d={`${path('top3')}${[...points].reverse().map((p, i) => `L${x(points.length - 1 - i)},${y(share(p.first))}`).join('')}Z`} className="gap" />
          {[0, 0.5, 1].map((v) => <g key={v}><line x1={LEFT} x2={width - RIGHT} y1={y(v)} y2={y(v)} className="grid" /><text x={LEFT - 8} y={y(v) + 4} textAnchor="end">{percent(v)}</text></g>)}
          {points.map((p, i) => (width > 520 || i % 2 === 0) && <text key={p.hours} x={x(i)} y={H - 8} textAnchor="middle">{label(p.hours)}</text>)}
          {reported !== null && <g><line x1={reported} x2={reported} y1={TOP} y2={H - BOTTOM} className="reported" /><text x={reported + (reported > width - 160 ? -6 : 6)} y={y(0.5) - 6} textAnchor={reported > width - 160 ? 'end' : 'start'} className="tag">Reported</text></g>}
          {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={TOP} y2={H - BOTTOM} className="cross" />}
          <path d={path('first')} className="line first" /><path d={path('top3')} className="line top3" />
          {points.map((p, i) => <g key={p.hours}><circle cx={x(i)} cy={y(share(p.first))} r={hover === i ? 6 : 4} className="dot first" /><circle cx={x(i)} cy={y(share(p.top3))} r={hover === i ? 6 : 4} className="dot top3" /></g>)}
          <text x={width - RIGHT + 10} y={y(share(last.top3)) + 4} className="end">{percent(share(last.top3))}</text>
          {Math.abs(y(share(last.top3)) - y(share(last.first))) > 14 && <text x={width - RIGHT + 10} y={y(share(last.first)) + 4} className="end">{percent(share(last.first))}</text>}
        </svg>}
        {at && !table && <div className="tip" style={{ left: x(hover!) > width / 2 ? Math.max(0, x(hover!) - 212) : Math.min(width - 200, x(hover!) + 12) }}><b>After {label(at.hours)}</b><span>Top 3: {rupees(at.top3)} ({percent(share(at.top3))})</span><span>First account: {rupees(at.first)} ({percent(share(at.first))})</span><span>Taken as cash: {rupees(at.cash)}</span></div>}
      </div>
      {data && table && <div className="scroll"><table><thead><tr><th>Time after the payment</th><th className="num">First account</th><th className="num">Top 3 on our list</th><th className="num">All accounts to review</th><th className="num">Taken as cash</th></tr></thead>
        <tbody>{points.map((p) => <tr key={p.hours}><td>{label(p.hours)}</td><td className="num">{rupees(p.first)}</td><td className="num">{rupees(p.top3)}</td><td className="num">{rupees(p.recoverable)}</td><td className="num">{rupees(p.cash)}</td></tr>)}</tbody></table></div>}
      <p className="muted small">Estimates for this payment. The time steps are not evenly spaced.{aid === 'demo' ? ' The timing comes from synthetic demo data.' : ''}</p>
    </section>
  );
}
