// Entry point for everything behind a door: the owner console, the private areas and the maintenance screen.
import { $, api } from './util.js';
import { createGate } from './gate.js';
import { buildApp } from './shell.js';

async function enter() {
  if (location.pathname !== '/') history.replaceState(null, '', '/');       // so a reload opens the same area
  const [me, cfg] = await Promise.all([api('/api/auth/me'), api('/api/config')]);
  $('#gate').classList.add('hide');
  await buildApp({ role: me.data.role, cfg: cfg.ok ? cfg.data : {} });
  $('#main').focus({ preventScroll: true });
}

(async function boot() {
  const gate = createGate({ onEnter: enter });
  const [me, door] = await Promise.all([api('/api/auth/me'), api('/api/door')]);
  if (me.ok && me.data.role) return enter();
  if (door.ok && door.data.stage === 'admin') return gate.showAdminPassword(me.data.maintenance);
  if (me.ok && me.data.maintenance) return gate.showOffline(me.data.maintenance_reason);
  if (door.ok && door.data.stage === 'challenge') return gate.showChallenge(door.data);
  location.replace('/');
})();
