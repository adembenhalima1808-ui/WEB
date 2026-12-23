// Homepage: wires the docked agent to the page. The page itself is complete without this file.
import { $, $$, api, errText, reduced } from './util.js';
import { createAgent } from './agent.js';
import { mountFigures } from './figures.js';

const panel = $('#agent'), opener = $('.agent-open'), page = $('#page');
const narrow = matchMedia('(max-width: 1100px)');

// ---- evidence: light up what an answer is about, and bring the first one into view
function light(ids, scroll) {
  $$('.lit').forEach(el => el.classList.remove('lit'));
  const found = ids.map(id => document.getElementById(id)).filter(Boolean);
  found.forEach(el => { void el.offsetWidth; el.classList.add('lit'); });
  if (scroll && found[0]) found[0].scrollIntoView({ block: found[0].offsetHeight > innerHeight * 0.7 ? 'start' : 'center', behavior: reduced ? 'auto' : 'smooth' });
}
const agent = createAgent(panel, { onEvidence: ids => light(ids, !narrow.matches) });
panel.addEventListener('click', e => {
  const a = e.target.closest('[data-evidence]'); if (!a) return;
  e.preventDefault(); if (narrow.matches) sheet(false);
  light([a.dataset.evidence], true);
});

// ---- small screens: the agent is a sheet over the page
function sheet(open) {
  panel.classList.toggle('open', open); document.body.classList.toggle('sheet', open);
  opener.setAttribute('aria-expanded', String(open)); page.inert = open; opener.inert = open;
  if (open) $('.agent-close').focus({ preventScroll: true }); else opener.focus({ preventScroll: true });
}
opener.addEventListener('click', () => sheet(true));
$('.agent-close').addEventListener('click', () => sheet(false));
document.addEventListener('keydown', e => { if (e.key === 'Escape' && panel.classList.contains('open')) sheet(false); });
narrow.addEventListener('change', () => { if (!narrow.matches && panel.classList.contains('open')) sheet(false); });

// ---- company: context for the agent, and the most relevant skills first
const company = $('#company'), companyForm = $('#company-form'), companyNote = $('.form-note', companyForm);
async function setCompany(name) {
  $('[data-company-slot]')?.replaceChildren(name || 'Your team');
  company.value = name; if (!name) return;
  agent.setCompany(name);
  const list = $('[data-skills]'), note = $('[data-skills-note]'); if (!list) return;
  const r = await api('/api/skills');
  if (!r.ok || !r.data.company) { if (note) note.hidden = true; return; }
  list.append(...r.data.order.map(id => document.getElementById(id)).filter(Boolean));
  note.textContent = `Most relevant to ${r.data.company} first. The agent picked the order, I wrote the list.`; note.hidden = false;
}
companyForm.addEventListener('submit', async e => {
  e.preventDefault(); const button = $('button', companyForm); if (button.disabled) return;
  button.disabled = true; companyNote.textContent = '';
  const r = await api('/api/gate', { method: 'POST', body: { text: company.value } });
  button.disabled = false;
  if (r.status === 503) { location.reload(); return; }
  if (!r.ok) { companyNote.textContent = errText(r); return; }
  if (r.data.stage !== 'ready') { location.assign('/door'); return; }
  company.blur(); setCompany(r.data.company);
});

// ---- feedback
$('#feedback')?.addEventListener('submit', async e => {
  e.preventDefault(); const box = $('#feedback-text'), note = $('.form-note', e.target); if (!box.value.trim()) return;
  const r = await api('/api/feedback', { method: 'POST', body: { text: box.value } });
  note.className = 'form-note' + (r.ok ? ' ok' : ''); note.textContent = r.ok ? 'Sent. Thank you.' : errText(r); if (r.ok) box.value = '';
});

mountFigures();
api('/api/visit', { method: 'POST' }).then(r => { if (r.ok && r.data.company) setCompany(r.data.company); });
