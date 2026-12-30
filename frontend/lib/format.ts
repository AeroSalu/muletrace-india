import type { Band } from './api';

const inr = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
export const rupees = (n: number) => `₹${inr.format(Math.round(n))}`;
export const count = (n: number) => inr.format(n);
export const percent = (n: number, digits = 0) => `${(n * 100).toFixed(digits)}%`;
export function short(n: number): string {
  if (n >= 1e7) return `₹${(n / 1e7).toFixed(2)} crore`;
  if (n >= 1e5) return `₹${(n / 1e5).toFixed(2)} lakh`;
  return rupees(n);
}
export function when(iso: string): string {
  return new Date(`${iso}${iso.endsWith('Z') ? '' : 'Z'}`).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false, timeZone: iso.endsWith('Z') ? undefined : 'UTC' });
}
export function elapsed(sec: number): string {
  const m = Math.round(sec / 60);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  return h < 48 ? `${h} h ${m % 60} min` : `${Math.floor(h / 24)} d ${h % 24} h`;
}
export const BAND_FILL: Record<Band, string> = { Low: '#b7cdc4', Review: '#f5dc7d', Elevated: '#ffab4a', High: '#ff7a62' };
export const bandOf = (s: number): Band => (s >= 80 ? 'High' : s >= 60 ? 'Elevated' : s >= 30 ? 'Review' : 'Low');
