// Private doors (/door): the riddles, owner sign-in and the maintenance screen. The company box itself is on the public page.
import { $, api, h, errText, sleep } from './util.js';

const inner = () => $('#gate-inner');
const reactor = (icon, cls) => h('span', { class: 'reactor ' + cls, 'aria-hidden': 'true', text: icon });
function screen(...nodes) { const el = inner(); el.textContent = ''; el.className = 'gate-inner'; el.append(...nodes); void el.offsetWidth; }
function focusFirst() { const f = $('input', inner()); if (f) f.focus(); }

// Welcome moment for theme-a: the ambient stars flash brighter and pinker, then a shower of
// shooting stars becomes the background's whole focus for a moment, as if she is a star.
function starShower() {
  const ashes = $('.ashes');
  if (ashes) { ashes.classList.add('flash'); setTimeout(() => ashes.classList.remove('flash'), 1400); }
  const COUNT = 7;
  for (let i = 0; i < COUNT; i++) {
    const star = h('span', { class: 'shooting-star', 'aria-hidden': 'true' });
    star.style.setProperty('--star-top', (8 + Math.random() * 55) + '%');
    star.style.setProperty('--star-dy', (35 + Math.random() * 35) + 'vh');
    star.style.setProperty('--star-duration', (1.3 + Math.random() * 0.6) + 's');
    star.style.setProperty('--star-delay', (0.5 + i * 0.22 + Math.random() * 0.15) + 's');
    document.body.append(star);
    setTimeout(() => star.remove(), 4000);
  }
}

function form(fields, buttons, onSubmit, errBox) {
  const f = h('form', { autocomplete: 'off' }, ...fields);
  const row = h('div', { class: buttons.length > 1 ? 'gate-actions' : '' }, ...buttons);
  f.append(row, errBox);
  f.addEventListener('submit', async e => {
    e.preventDefault(); const sub = $('button[type=submit]', f); if (sub.disabled) return;
    sub.disabled = true; errBox.textContent = '';
    try { await onSubmit(); } finally { sub.disabled = false; }
  });
  return f;
}

const leave = () => location.assign('/');

export function createGate({ onEnter }) {
  // ---- private-door riddle (all wording comes from the server)
  function showChallenge(c) {
    document.documentElement.classList.add('theme-' + c.theme);
    const err = h('p', { class: 'err', role: 'alert' });
    const input = h('input', { class: 'field', type: 'password', maxlength: '120', 'aria-label': 'Your answer', placeholder: 'Your answer', autocomplete: 'off' });
    const ok = h('button', { class: 'btn primary', type: 'submit', text: c.button });
    const cancel = h('button', { class: 'btn', type: 'button', text: c.cancel, onclick: leave });
    screen(reactor(c.icon, c.theme === 'a' ? 'heart' : 'devil'), h('h2', { class: 'glow-accent', text: c.title }),
      h('p', { class: 'muted' }, c.prompt, h('br'), h('small', {}, h('i', { text: c.hint }))),
      form([input], [ok, cancel], async () => {
        const r = await api('/api/auth/family', { method: 'POST', body: { answer: input.value } });
        input.value = '';
        if (!r.ok) { err.textContent = errText(r); return; }
        try { localStorage.setItem('kitsuneTheme', r.data.theme); } catch (e) {}
        const line = h('p', { class: 'fade-in muted', text: r.data.lines[0] });
        screen(reactor(r.data.icon, r.data.theme === 'a' ? 'heart' : 'devil'), h('h2', { class: 'fade-in glow-accent', text: r.data.title }), line);
        if (r.data.theme === 'a') starShower();
        await sleep(1200); line.textContent = r.data.lines[1]; line.className = 'glow-accent'; await sleep(2000);
        onEnter();
      }, err));
    focusFirst();
  }

  // ---- owner sign-in: password, then a code sent to the owner's phone
  function showAdminPassword(inMaintenance) {
    const err = h('p', { class: 'err', role: 'alert' });
    const input = h('input', { class: 'field', type: 'password', maxlength: '200', 'aria-label': 'Owner password', placeholder: 'Owner password', autocomplete: 'current-password' });
    const ok = h('button', { class: 'btn primary', type: 'submit', text: 'Execute' });
    const cancel = h('button', { class: 'btn', type: 'button', text: 'Abort', onclick: () => (inMaintenance ? showOffline() : leave()) });
    screen(reactor('\u{1F510}', 'waking'), h('h2', { class: 'glow-red', text: 'AUTHORIZATION REQUIRED' }),
      form([input], [ok, cancel], async () => {
        const r = await api('/api/auth/admin/start', { method: 'POST', body: { password: input.value } });
        input.value = '';
        if (!r.ok) { err.textContent = errText(r); return; }
        showOtp(inMaintenance);
      }, err));
    focusFirst();
  }
  function showOtp(inMaintenance) {
    const err = h('p', { class: 'err', role: 'alert' });
    const input = h('input', { class: 'field', type: 'password', inputmode: 'numeric', maxlength: '6', 'aria-label': '6-digit code', placeholder: '6-digit code', autocomplete: 'one-time-code' });
    const ok = h('button', { class: 'btn primary', type: 'submit', text: 'Verify Access' });
    const cancel = h('button', { class: 'btn', type: 'button', text: 'Abort', onclick: () => (inMaintenance ? showOffline() : leave()) });
    screen(reactor('\u{1F510}', 'waking'), h('h2', { class: 'glow-red', text: 'ENTER YOUR CODE' }),
      h('p', { class: 'muted', text: 'A 6-digit code was sent to your phone.' }),
      form([input], [ok, cancel], async () => {
        const r = await api('/api/auth/admin/verify', { method: 'POST', body: { code: input.value } });
        input.value = '';
        if (!r.ok) { err.textContent = errText(r); return; }
        onEnter();
      }, err));
    focusFirst();
  }

  // ---- maintenance screen (only the owner can get past it)
  function showOffline(reason) {
    const details = h('details', {}, h('summary', { text: 'Admin Access' }),
      h('p', { class: 'muted', text: 'Owner sign-in' }), h('button', { class: 'btn', type: 'button', text: 'Continue', onclick: () => showAdminPassword(true) }));
    screen(reactor('\u{1F98A}', 'sleeping'), h('h2', { class: 'glow-red', text: 'SYSTEM OFFLINE' }),
      h('p', { class: 'muted', text: reason || 'The system is under maintenance. Please check back shortly.' }), details);
  }

  return { showChallenge, showAdminPassword, showOffline };
}
