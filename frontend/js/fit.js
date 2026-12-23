// Paste a job description: get a requirement-by-requirement fit check, a cover letter draft or interview questions.
import { api, copyText, downloadText, errText, h, renderMd, toast } from './util.js';

const SAY = { yes: 'Yes', partly: 'Partly', no: 'No' };

function report(r) {
  const why = r.capped ? `Capped at ${r.score}: ${r.missing} must-have${r.missing > 1 ? 's are' : ' is'} missing.` : r.missing ? `${r.missing} must-have${r.missing > 1 ? 's are' : ' is'} missing.` : 'Every must-have is at least partly covered.';
  const list = (title, items) => (items.length ? [h('h3', { text: title }), h('ul', { class: 'plain' }, items.map(t => h('li', { text: t })))] : []);
  return [h('p', { class: 'verdict' }, h('b', { text: String(r.score) }), h('span', { text: 'out of 100. ' + why })),
    h('ul', { class: 'reqs' }, r.requirements.map(q => h('li', {}, h('span', { class: 'met ' + q.met, text: SAY[q.met] }), h('span', { text: q.name + (q.must ? '' : ' (nice to have)') }),
      q.evidence ? h('div', { class: 'evidence' }, q.evidence, q.sources && q.sources.length ? h('span', {}, q.sources.map(s => h('a', { href: '#' + s.id, 'data-evidence': s.id, text: s.label }))) : null) : null))),
    ...list('Strongest matches', r.strengths), ...list('Gaps', r.gaps)];
}

export function createFit({ remember, working }) {
  const jd = h('textarea', { id: 'jd', rows: '7', maxlength: '8000', placeholder: 'Paste the job description here' });
  const note = h('p', { class: 'form-note', role: 'alert' }), out = h('div', { class: 'result', 'aria-live': 'polite' });
  const make = (id, label, cls) => h('button', { class: cls, type: 'button', text: label, onclick: () => run(id) });
  const buttons = [make('fit', 'Check the fit', 'button'), make('cover', 'Draft a cover letter', 'quiet'), make('questions', 'Suggest interview questions', 'quiet')];
  async function run(action) {
    note.textContent = '';
    if (!jd.value.trim()) { note.textContent = 'Paste a job description first.'; jd.focus(); return; }
    buttons.forEach(b => { b.disabled = true; }); working(true);
    out.replaceChildren(h('p', { class: 'wait', text: 'Comparing it with my CV and notes. This takes a few seconds…' }));
    const r = await api('/api/agent', { method: 'POST', body: { action, jd: jd.value } });
    buttons.forEach(b => { b.disabled = false; }); working(false);
    if (!r.ok) { out.replaceChildren(); note.textContent = errText(r); return; }
    const text = r.data.output, body = h('div', { class: 'said' });
    if (r.data.report) body.append(...report(r.data.report)); else renderMd(body, text);
    out.replaceChildren(body, h('p', { class: 'jd-more' },
      h('button', { class: 'quiet', type: 'button', text: 'Copy', onclick: () => copyText(text).then(() => toast('Copied'), () => toast('Could not copy')) }),
      action === 'cover' ? h('button', { class: 'quiet', type: 'button', text: 'Download as text', onclick: () => downloadText('Cover_Letter_Adem_Ben_Halima.txt', text) }) : null));
    out.scrollIntoView({ block: 'start', behavior: 'smooth' });
    remember(`${r.data.title} for the job description I pasted.`, text);
  }
  return { nodes: [h('div', { class: 'scroll' },
    h('p', {}, 'Each requirement is checked against my CV and notes, gaps included. A missing must-have caps the score.'),
    h('label', { class: 'sr-only', for: 'jd', text: 'Job description' }), jd,
    h('div', { class: 'jd-actions' }, buttons[0], h('div', { class: 'jd-more' }, buttons[1], buttons[2])), note, out)] };
}
