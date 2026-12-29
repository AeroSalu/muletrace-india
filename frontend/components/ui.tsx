'use client';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import type { Band } from '@/lib/api';
import { get } from '@/lib/api';

export function BandTag({ band, score }: { band: Band; score?: number }) {
  return <span className={`band band-${band.toLowerCase()}`}>{score !== undefined && <b>{score}</b>} {band}</span>;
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
