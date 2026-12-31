'use client';
import { useEffect, useRef } from 'react';

const ease = (a: number, b: number, v: number) => { const t = Math.min(1, Math.max(0, (v - a) / (b - a))); return t * t * (3 - 2 * t); };

/** One payment splitting into five streams and joining again, drawn as a field of dots. Decoration only. */
export default function Flow() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current!, ink = c.getContext('2d')!, still = matchMedia('(prefers-reduced-motion: reduce)');
    let frame = 0, last = -1e9;
    const draw = (now: number) => {
      const w = c.clientWidth, h = c.clientHeight, r = Math.min(2, devicePixelRatio || 1), gap = w < 600 ? 6 : 7.5, t = still.matches ? 0 : now / 1000;
      if (c.width !== Math.round(w * r) || c.height !== Math.round(h * r)) { c.width = Math.round(w * r); c.height = Math.round(h * r); }
      ink.setTransform(r, 0, 0, r, 0, 0);
      ink.clearRect(0, 0, w, h);
      for (let px = gap / 2; px < w; px += gap) {
        const x = px / w, open = ease(0.1, 0.42, x) * (1 - ease(0.6, 0.94, x)), wide = h * (0.13 - 0.045 * open);
        for (let py = gap / 2; py < h; py += gap) {
          let clear = 1;
          for (let k = 0; k < 5; k++) {
            const d = py - (h * 0.53 + (k - 2) * h * 0.2 * open + Math.sin(x * 7 + k * 1.7 + t * 0.25) * h * 0.03);
            const near = Math.exp(-((d / wide) ** 2));
            if (near > 0.03) clear *= 1 - near * (0.62 + 0.38 * Math.sin(d * 0.16 + x * 22 - t * 0.9 + k * 2));
          }
          const v = 1 - clear;
          if (v < 0.09) continue;
          ink.fillStyle = v > 0.72 ? '#1f5cf0' : v > 0.42 ? '#4c86ff' : '#9dbeff';
          const s = gap * (0.24 + 0.58 * v);
          ink.fillRect(px - s / 2, py - s / 2, s, s);
        }
      }
    };
    const loop = (now: number) => { frame = requestAnimationFrame(loop); if (document.hidden || now - last < 60) return; last = now; draw(now); };
    if (still.matches) draw(0); else frame = requestAnimationFrame(loop);
    const watch = new ResizeObserver(() => draw(still.matches ? 0 : performance.now()));
    watch.observe(c);
    return () => { cancelAnimationFrame(frame); watch.disconnect(); };
  }, []);
  return <canvas ref={ref} className="flowart" aria-hidden="true" />;
}
