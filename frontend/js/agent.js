// The docked agent on the public page: streamed answers with links to the evidence, a job-description check and
// direct messages to the owner. Replies are rendered with renderMd (DOM nodes only, never innerHTML).
import { $, api, errText, h, renderMd } from './util.js';
import { makeTabs } from './tabs.js';
import { createComm } from './chat.js';
import { createFit } from './fit.js';

const QUESTIONS = ['What has Adem built, and how well does it work?', 'Has he trained machine learning models?', 'When can he start, and where?'];

/** POST a message and read the reply as it is written. Resolves with { ok, text, sources, error }. */
async function streamChat(body, { onText, signal }) {
  let res;
  try {
    res = await fetch('/api/chat/stream', { method: 'POST', credentials: 'same-origin', signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  } catch (e) { return { ok: false, stopped: e.name === 'AbortError', text: '', error: 'Network error. Please try again.' }; }
  if (!res.ok || !res.body) {
    let data = {}; try { data = await res.json(); } catch { /* not JSON */ }
    return { ok: false, text: '', error: errText({ status: res.status, data }) };
  }
  const reader = res.body.getReader(), decoder = new TextDecoder();
  let buffer = '', text = '', sources = null, error = null;
  try {
    for (;;) {
      const { done, value } = await reader.read(); if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const events = buffer.split('\n\n'); buffer = events.pop();
      for (const ev of events) {
        if (!ev.startsWith('data: ')) continue;
        const d = JSON.parse(ev.slice(6));
        if (d.text) { text += d.text; onText(text); }
        if (d.done) sources = d.sources;
        if (d.error) error = d.error;
      }
    }
  } catch (e) { if (e.name === 'AbortError') return { ok: !!text, stopped: true, text, sources: [] }; error = 'The connection dropped. Please ask again.'; }
  if (!error && !sources) error = 'The answer was cut off. Please ask again.';
  return { ok: !error, text, sources: sources || [], error };
}

const sourceLinks = sources => h('p', { class: 'sources' }, h('span', { text: 'On this page:' }),
  sources.map(s => h('a', { href: '#' + s.id, 'data-evidence': s.id, text: s.label })));

function createChat(root, { onEvidence }) {
  const history = []; let busy = null, asks = QUESTIONS.slice();
  const log = h('div', { class: 'log', role: 'log', 'aria-live': 'polite', 'aria-label': 'Conversation', tabindex: '0' });
  const input = h('input', { maxlength: '1500', placeholder: 'Ask in English or French', autocomplete: 'off', 'aria-label': 'Your question', enterkeyhint: 'send' });
  const send = h('button', { class: 'button', type: 'submit', text: 'Ask' });
  const form = h('form', { class: 'composer' }, input, send);
  const list = h('div', { class: 'asks', role: 'group', 'aria-label': 'Suggested questions' });
  const say = (who, ...kids) => { const m = h('div', { class: 'said ' + who }, ...kids); log.append(m); log.scrollTop = log.scrollHeight; return m; };
  const showAsks = () => { list.replaceChildren(...asks.map(q => h('button', { type: 'button', text: q, onclick: () => ask(q, q) }))); log.append(list); log.scrollTop = log.scrollHeight; };

  say('kitsune', h('p', { text: 'Hi, I’m Kitsune. Ask me about Adem’s projects, experience or availability. When I answer, the part of the page I’m talking about lights up, so you can check it.' }));
  showAsks(); log.scrollTop = 0;

  async function ask(text, suggested) {
    text = text.trim(); if (!text || busy) return;
    busy = new AbortController(); input.value = ''; list.remove(); send.textContent = 'Stop';
    if (suggested) asks = asks.filter(q => q !== suggested);
    say('you', text);
    const body = h('div', {}, h('p', { class: 'wait', text: 'Reading the notes…' })), reply = say('kitsune', body);
    root.classList.add('working'); log.setAttribute('aria-busy', 'true');
    let latest = '', queued = false;
    const paint = () => { queued = false; const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 60; renderMd(body, latest); if (atEnd) log.scrollTop = log.scrollHeight; };
    const r = await streamChat({ message: text, history: history.slice(-8) }, { signal: busy.signal, onText: t => { latest = t; if (!queued) { queued = true; requestAnimationFrame(paint); } } });
    latest = r.text; paint();
    if (r.sources && r.sources.length) { reply.append(sourceLinks(r.sources)); onEvidence(r.sources.map(s => s.id)); }
    if (r.stopped) reply.append(h('p', { class: 'wait', text: 'Stopped.' }));
    else if (!r.ok) reply.append(h('p', { class: 'bad', text: r.error }));
    log.scrollTop = log.scrollHeight;
    if (r.ok) history.push({ role: 'user', content: text }, { role: 'assistant', content: r.text });
    root.classList.remove('working'); log.removeAttribute('aria-busy'); send.textContent = 'Ask'; busy = null;
    showAsks();
    if (r.ok && !r.stopped && suggested) {
      const s = await api('/api/suggest', { method: 'POST', body: { user: text, bot: r.text } });
      if (s.ok && s.data.suggestion && !busy) { asks = [s.data.suggestion, ...asks].slice(0, 3); showAsks(); }
    }
  }
  form.addEventListener('submit', e => { e.preventDefault(); busy ? busy.abort() : ask(input.value); });
  return {
    nodes: [log, h('div', { class: 'foot' }, form, h('p', { class: 'fine', text: 'Adem can read these conversations. Kitsune can make mistakes, so check what matters with him.' }))],
    ask, focus: () => input.focus(),
    remember: (user, bot) => history.push({ role: 'user', content: user }, { role: 'assistant', content: bot }),
    setCompany(name) { asks = [`Why would Adem fit at ${name}?`, ...asks.filter(q => !q.startsWith('Why would Adem fit at '))].slice(0, 3); if (!busy) showAsks(); },
  };
}

export function createAgent(root, { onEvidence }) {
  const comm = root.dataset.comm ? createComm({ refresh: Number(root.dataset.refresh) || 5, placeholder: 'Your message', me: 'You', empty: 'This goes straight to my phone. If I’m around, my answer shows up here. Add your email if you’d like a reply later.' }) : null;
  const tabs = makeTabs(['Ask', 'Check a job'].concat(comm ? ['Message me'] : []), { onChange: i => { if (comm) (i === 2 ? comm.start() : comm.stop()); } });
  const chat = createChat(root, { onEvidence });
  const fit = createFit({ remember: chat.remember, working: on => root.classList.toggle('working', on) });
  tabs.panels[0].append(...chat.nodes); tabs.panels[1].append(...fit.nodes);
  if (comm) tabs.panels[2].append(...comm.el.children);
  $('#agent-body').append(tabs.list, ...tabs.panels);
  tabs.panels.forEach(p => p.removeAttribute('tabindex'));
  return { ask: q => { tabs.select(0); chat.ask(q); }, focus: chat.focus, setCompany: chat.setCompany };
}
