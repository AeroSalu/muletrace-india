'use client';
import cytoscape, { type Core, type EdgeSingular, type ElementDefinition } from 'cytoscape';
import { useEffect, useRef, useState } from 'react';
import type { GNode, Txn } from '@/lib/api';
import { BAND_FILL, rupees } from '@/lib/format';

type Props = {
  id: string; nodes: GNode[]; edges: Txn[]; victim?: string; selected?: string | null; onSelect: (account: string) => void;
  /** Replay: how many payments have happened so far, and what each account holds now. */
  shown?: number; holding?: Record<string, number>;
};
type Point = { x: number; y: number };

const FONT = 'Anek Latin Variable, Segoe UI, sans-serif'; // the graph library rejects single quotes in font names
const STAGE = '#06382f', PALE = '#eaf5ef', LIME = '#d8ee8b', LINE = '#4f8576', PAD = 34;
const svg = (body: string) => `data:image/svg+xml;utf8,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">${body}</svg>`)}`;
const number = (n: number) => svg(`<text x="24" y="31" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="19" fill="#0b211c">${n}</text>`);
const PERSON = svg('<g fill="none" stroke="#0b211c" stroke-width="3" stroke-linecap="round"><circle cx="24" cy="18" r="6"/><path d="M13 35c2-7 20-7 22 0"/></g>');
const NOTE = svg('<g fill="none" stroke="#0b211c" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M18 15h12M18 21h12M19 15c9 0 9 11 0 11l9 8"/></g>');

/** Left to right by the order in which money first reached each account. */
function positions(nodes: GNode[], edges: Txn[], small: boolean) {
  const layer = new Map<string, number>();
  for (const e of edges) {
    if (!layer.has(e.src)) layer.set(e.src, 0);
    if (!layer.has(e.dst)) layer.set(e.dst, layer.get(e.src)! + 1);
  }
  const last = Math.max(1, ...nodes.filter((n) => !n.cash).map((n) => layer.get(n.id) ?? 0));
  const columns = new Map<number, string[]>();
  for (const n of nodes) {
    const c = n.cash ? last + 1 : layer.get(n.id) ?? 0;
    columns.set(c, [...(columns.get(c) ?? []), n.id]);
  }
  const at: Record<string, Point> = {};
  // Zigzag a column only when a payment runs inside it. Otherwise straight columns keep the amounts clear of the names.
  const inside = new Set(edges.filter((e) => layer.get(e.src) === layer.get(e.dst)).map((e) => layer.get(e.src)));
  const chain = [...columns.values()].every((ids) => ids.length === 1);
  for (const [c, ids] of columns) ids.forEach((id, i) => { at[id] = { x: c * (small ? 108 : chain ? 145 : 180) + (inside.has(c) && i % 2 ? 44 : 0), y: (i - (ids.length - 1) / 2) * 96 + (c % 2 ? (chain ? 50 : 18) : 0) }; });
  return at;
}

/** A point part of the way along a payment line, straight or curved. */
function along(e: EdgeSingular, t: number): Point {
  const a = e.renderedSourceEndpoint(), b = e.renderedTargetEndpoint(), m = e.renderedMidpoint();
  const c = { x: 2 * m.x - (a.x + b.x) / 2, y: 2 * m.y - (a.y + b.y) / 2 }; // the curve through both ends and the middle
  const u = 1 - t;
  return { x: u * u * a.x + 2 * u * t * c.x + t * t * b.x, y: u * u * a.y + 2 * u * t * c.y + t * t * b.y };
}

export default function Graph({ id, nodes, edges, victim, selected, onSelect, shown, holding }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const flow = useRef<HTMLCanvasElement>(null);
  const cy = useRef<Core | null>(null);
  const pick = useRef(onSelect);
  const now = useRef<{ shown?: number; since: number }>({ since: 0 });
  // Labels are painted on a canvas, so wait briefly for the web font before drawing.
  const [ready, setReady] = useState(false);
  useEffect(() => { pick.current = onSelect; });
  useEffect(() => {
    let live = true;
    const go = () => { if (live) setReady(true); };
    Promise.all([500, 700].map((w) => document.fonts.load(`${w} 15px 'Anek Latin Variable'`, 'AC₹1'))).then(go, go);
    const late = setTimeout(go, 1500);
    return () => { live = false; clearTimeout(late); };
  }, []);

  useEffect(() => {
    if (!box.current || !ready) return;
    const small = box.current.clientWidth < 480; // on a phone: closer columns, and amounts only on the current payment
    const at = positions(nodes, edges, small);
    // stretch the drawing to the shape of the panel so labels stay readable
    const xs = Object.values(at).map((p) => p.x), ys = Object.values(at).map((p) => p.y);
    const wide = Math.max(...xs) - Math.min(...xs) + (small ? 60 : 120), tall = Math.max(...ys) - Math.min(...ys) + 120;
    const want = box.current.clientWidth / box.current.clientHeight / (wide / tall);
    for (const p of Object.values(at)) { p.x *= Math.min(2.4, Math.max(1, want)); p.y *= Math.min(1.8, Math.max(1, 1 / want)); }
    const top = Math.max(1, ...edges.map((e) => e.amount));
    const elements: ElementDefinition[] = [
      ...nodes.map((n) => {
        const kind = n.cash ? 'cash' : n.id === victim ? 'victim' : !n.member && !victim ? 'outside' : 'scored';
        return { data: { id: n.id, label: n.cash ? 'Cash' : n.id, size: 46, fill: BAND_FILL[n.band ?? 'Low'], face: kind === 'cash' ? NOTE : kind === 'victim' ? PERSON : number(n.score ?? 0) }, position: at[n.id], classes: kind };
      }),
      ...edges.map((e, i) => ({ data: { id: `${e.txn_id}`, source: e.src, target: e.dst, label: rupees(e.amount), w: 1.5 + 6 * Math.sqrt(e.amount / top), i } })),
    ];
    const g = cytoscape({
      container: box.current, elements, layout: { name: 'preset', fit: true, padding: small ? 14 : PAD }, minZoom: 0.25, maxZoom: 2.5, wheelSensitivity: 0.25,
      style: [
        { selector: 'node', style: { 'background-color': 'data(fill)', 'background-image': 'data(face)', 'background-fit': 'contain', 'border-width': 0, width: 'data(size)', height: 'data(size)', label: 'data(label)', 'font-size': 15, 'font-weight': 500, 'font-family': FONT, color: PALE, 'text-valign': 'bottom', 'text-margin-y': 6, 'text-wrap': 'wrap', 'text-background-color': STAGE, 'text-background-opacity': 0.8, 'text-background-padding': '2px', 'text-background-shape': 'roundrectangle', 'transition-property': 'width, height, border-width, opacity', 'transition-duration': 350 } },
        { selector: 'node.outside', style: { 'background-opacity': 0, 'background-image': 'none', 'border-width': 2, 'border-style': 'dashed', 'border-color': '#8fb8aa', width: 32, height: 32, 'font-size': 13, color: '#a9cbbf' } },
        { selector: 'node.victim', style: { shape: 'round-diamond', 'background-color': '#ffffff', width: 60, height: 60 } },
        { selector: 'node.cash', style: { shape: 'round-rectangle', 'background-color': '#ffffff', width: 54, height: 38 } },
        { selector: 'node.holds', style: { 'border-width': 5, 'border-color': LIME, color: LIME, 'font-weight': 700, 'font-size': 16 } },
        { selector: 'node.chosen', style: { 'overlay-color': '#ffffff', 'overlay-opacity': 0.24, 'overlay-padding': 10 } },
        { selector: 'edge', style: { width: 'data(w)', 'line-color': LINE, 'target-arrow-color': LINE, 'target-arrow-shape': 'triangle', 'curve-style': 'bezier', label: 'data(label)', 'font-size': 14, 'font-weight': 500, 'font-family': FONT, color: '#cfe5db', 'text-background-color': STAGE, 'text-background-opacity': 0.9, 'text-background-padding': '3px', 'text-background-shape': 'roundrectangle' } },
        ...(small ? [{ selector: 'edge', style: { 'text-opacity': 0 } }] : []),
        { selector: 'edge.now', style: { 'text-opacity': 1, 'line-color': LIME, 'target-arrow-color': LIME, color: LIME, 'font-weight': 700, 'font-size': 16, 'z-index': 9 } },
        { selector: '.later', style: { opacity: 0.1, 'text-opacity': 0 } },
      ],
    });
    g.on('tap', 'node', (ev) => { if (!ev.target.hasClass('cash')) pick.current(ev.target.id()); });
    g.on('mouseover', 'node.scored, node.victim, node.outside', () => { box.current?.classList.add('point'); });
    g.on('mouseout', 'node', () => { box.current?.classList.remove('point'); });
    cy.current = g;
    let frame = 0;

    // Small dots travel along the payment lines to show which way the money went.
    const still = matchMedia('(prefers-reduced-motion: reduce)');
    const paint = (t: number) => {
      frame = requestAnimationFrame(paint);
      const c = flow.current, host = box.current;
      if (!c || !host || document.hidden) return;
      const ratio = devicePixelRatio || 1, w = host.clientWidth, h = host.clientHeight;
      if (c.width !== Math.round(w * ratio) || c.height !== Math.round(h * ratio)) { c.width = Math.round(w * ratio); c.height = Math.round(h * ratio); }
      const ink = c.getContext('2d')!;
      ink.setTransform(ratio, 0, 0, ratio, 0, 0);
      ink.clearRect(0, 0, w, h);
      if (still.matches) return;
      const { shown: k, since } = now.current;
      ink.fillStyle = LIME;
      g.edges().forEach((e) => {
        const i = e.data('i') as number;
        const current = k !== undefined && i === k - 1;
        if (k !== undefined && i >= k) return;
        const size = g.zoom() * (1.6 + (e.data('w') as number) * (current ? 0.75 : 0.42));
        const dots = current ? 4 : 1;
        for (let d = 0; d < dots; d++) {
          const at = current ? (t - since) / 900 - d * 0.13 : (t / 2600 + i * 0.37) % 1;
          const p = along(e, current ? ((at % 1.6) + 1.6) % 1.6 : at);
          if (current && (((at % 1.6) + 1.6) % 1.6) > 1) continue;
          ink.globalAlpha = current ? 1 - d * 0.18 : 0.75;
          ink.beginPath(); ink.arc(p.x, p.y, Math.max(1.6, size), 0, 7); ink.fill();
        }
      });
      ink.globalAlpha = 1;
    };
    frame = requestAnimationFrame(paint);
    const watch = new ResizeObserver(() => requestAnimationFrame(() => { if (g.destroyed()) return; g.resize(); g.fit(undefined, small ? 14 : PAD); }));
    watch.observe(box.current);
    return () => { cancelAnimationFrame(frame); watch.disconnect(); g.destroy(); cy.current = null; };
    // The graph is rebuilt only when a different ring or payment is opened, so replay never moves the picture.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, ready]);

  useEffect(() => { now.current = { shown, since: performance.now() }; }, [id, shown]);
  useEffect(() => {
    const g = cy.current;
    if (!g) return;
    const whole = Math.max(1, ...edges.map((e) => e.amount));
    g.batch(() => {
      g.edges().forEach((e) => {
        const i = e.data('i') as number;
        e.toggleClass('later', shown !== undefined && i >= shown).toggleClass('now', shown !== undefined && i === shown - 1);
      });
      g.nodes().forEach((n) => {
        const amount = holding?.[n.id()] ?? 0;
        const waiting = shown !== undefined && n.id() !== victim && !n.connectedEdges().some((e) => (e.data('i') as number) < shown);
        n.toggleClass('later', waiting).toggleClass('holds', amount >= 1 && !n.hasClass('cash')).toggleClass('chosen', n.id() === selected);
        const name = n.hasClass('cash') ? 'Cash' : n.id() === victim ? `Victim ${n.id()}` : n.id();
        // area grows with the money held, so the eye goes to the account worth checking first
        n.data({ label: amount >= 1 ? `${name}\n${rupees(amount)}` : name, size: holding ? Math.round(Math.sqrt(38 * 38 + 74 * 74 * Math.min(1, amount / whole))) : 46 });
      });
    });
  }, [id, ready, shown, holding, selected, victim, edges]);

  return (
    <div className="graph-wrap">
      <div ref={box} className="graph" role="img" aria-label="Network of accounts and payments. The same information is in the tables on this page." />
      <canvas ref={flow} className="flow" aria-hidden="true" />
      <button className="ghost fit" onClick={() => cy.current?.animate({ fit: { eles: cy.current.elements(), padding: PAD } }, { duration: 200 })}>Fit to screen</button>
    </div>
  );
}

export function Legend({ trail }: { trail?: boolean }) {
  return (
    <ul className="legend" aria-label="Legend">
      {(['High', 'Elevated', 'Review', 'Low'] as const).map((b) => <li key={b}><i style={{ background: BAND_FILL[b] }} />{b}</li>)}
      {trail ? <><li><i className="diamond" />Victim</li><li><i className="ringed" />Holds traced money (bigger means more)</li></> : <li><i className="dashed" />Paid in or paid out, not a member</li>}
      <li>Number = score</li>
    </ul>
  );
}
