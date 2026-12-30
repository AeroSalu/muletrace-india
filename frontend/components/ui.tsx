'use client';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import type { Band } from '@/lib/api';
import { get } from '@/lib/api';
import { BAND_FILL } from '@/lib/format';

const ICONS = {
  rings: 'M12 4.5 19 9v6.5L12 20l-7-4.5V9zM12 4.5V12m0 0 7 3.5M12 12l-7 3.5',
  trail: 'M4 17c4 0 4-10 8-10s4 10 8 10M17 14l3 3-3 3',
  alerts: 'M12 4 21 19H3zM12 10v4M12 16.6v.1',
  cases: 'M4 7h6l2 2h8v10H4zM8 13h8',
  rules: 'M4 8h9M17 8h3M4 16h3M11 16h9M15 6v4M9 14v4',
  accuracy: 'M12 4a8 8 0 1 0 8 8M12 8a4 4 0 1 0 4 4M12 12l7-7',
  data: 'M5 7c0-4 14-4 14 0v10c0 4-14 4-14 0zM5 7c0 4 14 4 14 0M5 12c0 4 14 4 14 0',
  team: 'M9 11a3.2 3.2 0 1 0 0-6.4A3.2 3.2 0 0 0 9 11zM3.5 19c.6-6.4 10.4-6.4 11 0M15.5 10.6a2.8 2.8 0 1 0-.6-5.4M17 13.6c2 .6 3.3 2.3 3.5 5.4', out: 'M10 4H5v16h5M9.5 12H20M16 8l4 4-4 4',
  play: 'M8 5.5v13l10.5-6.5z', pause: 'M8.5 5.5v13M15.5 5.5v13', close: 'M6 6l12 12M18 6 6 18', next: 'M9 6l6 6-6 6', upload: 'M12 16V5M7.5 9 12 4.5 16.5 9M5 19h14',
  device: 'M8 3.5h8v17H8zM11 17.5h2', clock: 'M12 4a8 8 0 1 0 .01 0M12 8v4.5l3 2', loop: 'M5 12a7 7 0 0 1 12-5l2 2M19 5v4h-4M19 12a7 7 0 0 1-12 5l-2-2M5 19v-4h4', split: 'M4 12h6M10 12l8-6M10 12l8 6M15 5.5l3.5 0 0 3.4M15 18.5l3.5 0 0-3.4',
} as const;
export type IconName = keyof typeof ICONS;
export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill={name === 'play' ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[name]} /></svg>;
}

export function BandTag({ band, score }: { band: Band; score?: number }) {
  return <span className={`band band-${band.toLowerCase()}`}>{score !== undefined && <b>{score}</b>} {band}</span>;
}
/** The 0 to 100 score as an arc, with the number inside. */
export function Gauge({ score, band, size = 46 }: { score: number; band: Band; size?: number }) {
  const w = size > 60 ? 8 : 5, r = (size - w) / 2, len = 2 * Math.PI * r;
  return (
    <svg className="gauge" width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`Score ${score} of 100, ${band}`}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={w} className="track" />
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={w} stroke={BAND_FILL[band]} strokeLinecap="round" strokeDasharray={`${(len * score) / 100} ${len}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      <text x="50%" y="50%" dy=".36em" textAnchor="middle" fontSize={size * 0.38}>{score}</text>
    </svg>);
}
export function Notice({ kind = 'info', children }: { kind?: 'info' | 'error'; children: ReactNode }) {
  return <p className={`notice ${kind}`} role={kind === 'error' ? 'alert' : undefined}>{children}</p>;
}
export function useLoad<T>(path: string | null) {
  const [state, set] = useState<{ path: string | null; data: T | null; error: string }>({ path: null, data: null, error: '' });
  const load = useCallback(() => {
    if (!path) return;
    let live = true;
    get<T>(path).then((data) => live && set({ path, data, error: '' }), (e: Error) => live && set({ path, data: null, error: e.message }));
    return () => { live = false; };
  }, [path]);
  useEffect(() => load(), [load]);
  const fresh = state.path === path;
  return { data: fresh ? state.data : null, error: fresh ? state.error : '', reload: load, setData: (data: T) => set({ path, data, error: '' }) };
}
