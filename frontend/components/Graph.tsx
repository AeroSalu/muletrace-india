'use client';
import cytoscape, { type Core, type ElementDefinition } from 'cytoscape';
import { useEffect, useRef } from 'react';
import type { GNode, Txn } from '@/lib/api';
import { BAND_FILL, rupees } from '@/lib/format';

type Props = {
  id: string; nodes: GNode[]; edges: Txn[]; victim?: string; selected?: string | null; onSelect: (account: string) => void;
  /** Replay: how many payments have happened so far, and what each account holds now. */
  shown?: number; holding?: Record<string, number>;
};

/** Left to right by the order in which money first reached each account. */
function positions(nodes: GNode[], edges: Txn[]) {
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
  const at: Record<string, { x: number; y: number }> = {};
  for (const [c, ids] of columns) ids.forEach((id, i) => { at[id] = { x: c * 180 + (ids.length > 2 && i % 2 ? 30 : 0), y: (i - (ids.length - 1) / 2) * 90 + (c % 2 ? 18 : 0) }; });
  return at;
}

export default function Graph({ id, nodes, edges, victim, selected, onSelect, shown, holding }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const cy = useRef<Core | null>(null);
  const pick = useRef(onSelect);
  useEffect(() => { pick.current = onSelect; });

  useEffect(() => {
    if (!box.current) return;
    const at = positions(nodes, edges);
    // stretch the drawing to the shape of the panel so labels stay readable
    const xs = Object.values(at).map((p) => p.x), ys = Object.values(at).map((p) => p.y);
    const wide = Math.max(...xs) - Math.min(...xs) + 120, tall = Math.max(...ys) - Math.min(...ys) + 120;
    const want = box.current.clientWidth / box.current.clientHeight / (wide / tall);
    for (const p of Object.values(at)) { p.x *= Math.min(2.4, Math.max(1, want)); p.y *= Math.min(1.5, Math.max(1, 1 / want)); }
    const top = Math.max(1, ...edges.map((e) => e.amount));
    const elements: ElementDefinition[] = [
      ...nodes.map((n) => ({
        data: { id: n.id, label: n.cash ? 'Cash' : n.id, fill: n.cash ? '#ffffff' : n.id === victim ? '#ffffff' : n.member || victim ? BAND_FILL[n.band ?? 'Low'] : '#ffffff' },
        position: at[n.id], classes: n.cash ? 'cash' : n.id === victim ? 'victim' : !n.member && !victim ? 'outside' : '',
      })),
      ...edges.map((e, i) => ({ data: { id: `${e.txn_id}`, source: e.src, target: e.dst, label: rupees(e.amount), w: 1.5 + 4.5 * Math.sqrt(e.amount / top), i } })),
    ];
    const g = cytoscape({
      container: box.current, elements, layout: { name: 'preset', fit: true, padding: 34 }, minZoom: 0.25, maxZoom: 2.5, wheelSensitivity: 0.25,
      style: [
        { selector: 'node', style: { 'background-color': 'data(fill)', 'border-width': 2, 'border-color': '#1b2437', width: 40, height: 40, label: 'data(label)', 'font-size': 14, 'font-family': 'Segoe UI, system-ui, sans-serif', color: '#1b2437', 'text-valign': 'bottom', 'text-margin-y': 5, 'text-wrap': 'wrap', 'text-background-color': '#ffffff', 'text-background-opacity': 0.85, 'text-background-padding': '2px' } },
        { selector: 'node.outside', style: { 'border-style': 'dashed', 'border-color': '#6b7485', width: 30, height: 30, 'font-size': 12, color: '#4a5364' } },
        { selector: 'node.victim', style: { shape: 'diamond', 'border-color': '#1f5fa8', 'border-width': 3, width: 48, height: 48 } },
        { selector: 'node.cash', style: { shape: 'round-rectangle', 'border-color': '#6b7485', width: 46, height: 32 } },
        { selector: 'node.holds', style: { 'border-width': 5, 'border-color': '#1f8a3d', 'font-weight': 'bold' } },
        { selector: 'node.chosen', style: { 'overlay-color': '#1f5fa8', 'overlay-opacity': 0.18, 'overlay-padding': 9 } },
        { selector: 'edge', style: { width: 'data(w)', 'line-color': '#a3acbb', 'target-arrow-color': '#a3acbb', 'target-arrow-shape': 'triangle', 'curve-style': 'bezier', label: 'data(label)', 'font-size': 13, 'font-family': 'Segoe UI, system-ui, sans-serif', color: '#3a4354', 'text-background-color': '#ffffff', 'text-background-opacity': 0.9, 'text-background-padding': '2px' } },
        { selector: 'edge.now', style: { 'line-color': '#d9a012', 'target-arrow-color': '#d9a012', color: '#1b2437', 'font-weight': 'bold', 'z-index': 9 } },
        { selector: '.later', style: { opacity: 0.1, 'text-opacity': 0 } },
      ],
    });
    g.on('tap', 'node', (ev) => { if (!ev.target.hasClass('cash')) pick.current(ev.target.id()); });
    cy.current = g;
    const watch = new ResizeObserver(() => { g.resize(); g.fit(undefined, 34); });
    watch.observe(box.current);
    return () => { watch.disconnect(); g.destroy(); cy.current = null; };
    // The graph is rebuilt only when a different ring or payment is opened, so replay never moves the picture.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  useEffect(() => {
    const g = cy.current;
    if (!g) return;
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
        n.data('label', amount >= 1 ? `${name}\n${rupees(amount)}` : name);
      });
    });
  }, [id, shown, holding, selected, victim]);

  return (
    <div className="graph-wrap">
      <div ref={box} className="graph" role="img" aria-label="Network of accounts and payments. The same information is in the tables on this page." />
      <button className="ghost fit" onClick={() => cy.current?.animate({ fit: { eles: cy.current.elements(), padding: 34 } }, { duration: 200 })}>Fit to screen</button>
    </div>
  );
}

export function Legend({ trail }: { trail?: boolean }) {
  return (
    <ul className="legend" aria-label="Legend">
      {(['High', 'Elevated', 'Review', 'Low'] as const).map((b) => <li key={b}><i style={{ background: BAND_FILL[b] }} />{b}</li>)}
      {trail ? <><li><i className="diamond" />Victim</li><li><i className="green" />Holds traced money</li></> : <li><i className="dashed" />Paid in or paid out, not a member</li>}
    </ul>
  );
}
