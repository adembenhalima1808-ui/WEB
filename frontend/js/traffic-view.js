// Draws the traffic simulation on the project card. All behaviour lives in traffic-sim.js.
import { $, $$, reduced } from './util.js';
import { compare, createSim, EDGES, NODES } from './traffic-sim.js';

const W = 100, H = 60;

export function mountTraffic(figure) {
  const canvas = $('canvas', figure), pause = $('[data-pause]', figure), modes = $$('[data-mode]', figure), ctx = canvas.getContext('2d');
  $('img', figure)?.remove();
  [canvas, $('.demo-bar', figure), $('figcaption', figure)].forEach(el => { el.hidden = false; });
  let sim = createSim({ aware: true }), playing = !reduced, visible = false, last = 0, frame = 0, ink = {};
  for (let i = 0; i < 80; i++) sim.step(0.1);                     // start with traffic already flowing

  const colours = () => { const s = getComputedStyle(document.documentElement), v = n => s.getPropertyValue(n).trim(); ink = { bg: v('--surface'), calm: v('--rule'), busy: v('--fire'), jam: v('--act'), robot: v('--ink'), dock: v('--ink-2') }; };
  function size() { const r = canvas.getBoundingClientRect(), d = Math.min(2, devicePixelRatio || 1); canvas.width = Math.round(r.width * d); canvas.height = Math.round(r.width * d * (H / W)); draw(); }

  function draw() {
    const k = canvas.width / W; ctx.setTransform(k, 0, 0, k, 0, 0); ctx.clearRect(0, 0, W, H); ctx.lineCap = 'round';
    EDGES.forEach((e, i) => {
      const load = sim.load(i), [x1, y1] = NODES[e.a], [x2, y2] = NODES[e.b];
      ctx.strokeStyle = load > 1 ? ink.jam : load > 0 ? ink.busy : ink.calm; ctx.lineWidth = load > 1 ? 1.5 : 0.8;
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
    });
    NODES.forEach(([x, y], n) => { const dock = x < 10 || x > 90; ctx.fillStyle = ink.dock; ctx.beginPath(); ctx.arc(x, y, dock ? 1.7 : 1, 0, 7); ctx.fill(); });
    const parked = {};
    sim.robots.forEach(r => {
      let x, y;
      if (r.edge >= 0) {
        const [ax, ay] = NODES[r.from], [bx, by] = NODES[r.to], len = EDGES[r.edge].length;
        x = ax + (bx - ax) * r.done - ((by - ay) / len) * 0.9; y = ay + (by - ay) * r.done + ((bx - ax) / len) * 0.9;     // keep right
      } else { const n = (parked[r.at] = (parked[r.at] || 0) + 1), a = n * 2.4, d = 1.9 + n * 0.16; x = NODES[r.at][0] + Math.cos(a) * d; y = NODES[r.at][1] + Math.sin(a) * d; }
      ctx.fillStyle = r.waiting ? ink.jam : ink.robot; ctx.strokeStyle = ink.bg; ctx.lineWidth = 0.4;
      ctx.beginPath(); ctx.rect(x - 0.95, y - 0.95, 1.9, 1.9); ctx.fill(); ctx.stroke();
    });
  }
  function loop(t) { const dt = Math.min(0.05, (t - last) / 1000 || 0); last = t; sim.step(dt); draw(); frame = requestAnimationFrame(loop); }
  function run() { cancelAnimationFrame(frame); frame = 0; if (playing && visible) { last = performance.now(); frame = requestAnimationFrame(loop); } pause.textContent = playing ? 'Pause' : 'Play'; }

  pause.addEventListener('click', () => { playing = !playing; run(); });
  modes.forEach(b => b.addEventListener('click', () => { sim.aware = b.dataset.mode === 'aware'; modes.forEach(m => m.setAttribute('aria-pressed', String(m === b))); draw(); }));
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; run(); }).observe(canvas);
  new ResizeObserver(size).observe(canvas);
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { colours(); draw(); });
  colours(); size();

  const measure = () => {
    const r = compare(), s = n => `${n.toFixed(1)} s`;
    const out = $('[data-result]', figure); out.textContent = '';
    out.append('Over the same 10 minutes of orders, each robot waits ', Object.assign(document.createElement('b'), { textContent: s(r.shortest.wait) }), ' per delivery on the shortest path and ',
      Object.assign(document.createElement('b'), { textContent: s(r.aware.wait) }), ' when it avoids congestion.');
  };
  (window.requestIdleCallback || (f => setTimeout(f, 300)))(measure);
}
