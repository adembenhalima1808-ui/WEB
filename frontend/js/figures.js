// Turns the server-rendered project figures into live ones. Shared by the homepage and /projects.
import { $, $$, h } from './util.js';

function mountAnswers(figure) {
  const dots = $$('.dot', figure), pick = $('[data-pick]', figure); let data = null, current = null;
  const load = () => (data ||= fetch('/static/report/data.json').then(r => r.json()).then(d => new Map(d.eval.map(q => [q.id, q]))).catch(() => { data = null; return new Map(); }));
  async function show(dot) {
    dots.forEach(d => { d.tabIndex = d === dot ? 0 : -1; d.removeAttribute('aria-current'); }); dot.setAttribute('aria-current', 'true'); current = dot;
    const q = (await load()).get(dot.dataset.id); if (current !== dot) return;
    const grade = { right: 'Correct', partly: 'Partly correct', wrong: 'Wrong' }[dot.className.split(' ')[1]];
    pick.replaceChildren(...(q ? [h('b', { text: q.question }), h('br'), `${grade}. ${q.judge.reason} `, h('a', { href: '/report', text: 'Read every answer' })] : ['Could not load this answer. The full list is in the test report.']));
  }
  dots.forEach((d, i) => {
    d.addEventListener('click', () => show(d));
    d.addEventListener('keydown', e => {
      const to = { ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1, Home: 0, End: dots.length - 1 }[e.key];
      if (to != null) { e.preventDefault(); const next = dots[(to + dots.length) % dots.length]; next.focus(); show(next); }
    });
  });
}

export function mountFigures() {
  $$('[data-demo="answers"]').forEach(mountAnswers);
  const traffic = $$('[data-demo="traffic"]'); if (!traffic.length || !('IntersectionObserver' in window)) return;
  const io = new IntersectionObserver(entries => entries.forEach(e => {
    if (e.isIntersecting) { io.unobserve(e.target); import('./traffic-view.js').then(m => m.mountTraffic(e.target)).catch(() => { /* the cover image stays */ }); }
  }), { rootMargin: '600px' });
  traffic.forEach(t => io.observe(t));
}
