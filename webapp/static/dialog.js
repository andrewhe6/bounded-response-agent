// An in-page confirmation (a <dialog>, never the browser's own confirm box): it names exactly what will happen.
// DASH-12: `acknowledge` adds a box to tick first, for a change that can't be undone.

import { byId, fill, h } from './dom.js';

export function confirmDialog({ title, body, confirm = 'Confirm', danger = false, acknowledge = null }) {
  const dialog = byId('confirm-dialog');
  byId('confirm-title').textContent = title;
  const ok = byId('confirm-ok');
  ok.textContent = confirm;
  ok.className = danger ? 'danger' : '';
  ok.disabled = false;
  let tick = null;
  if (acknowledge) {
    tick = h('input', { type: 'checkbox', id: 'confirm-acknowledge' });
    tick.addEventListener('change', () => { ok.disabled = !tick.checked; });
    ok.disabled = true;
  }
  fill(byId('confirm-body'), body,
    acknowledge ? h('p', { class: 'acknowledge' }, h('label', { class: 'check', for: 'confirm-acknowledge' }, tick, acknowledge)) : null);
  dialog.classList.toggle('permanent', Boolean(acknowledge));
  return new Promise((resolve) => {
    dialog.addEventListener('close', () => {
      ok.disabled = false;
      resolve(dialog.returnValue === 'confirm' && (!tick || tick.checked));
    }, { once: true });
    dialog.returnValue = '';
    dialog.showModal();
    byId('confirm-cancel').focus();
  });
}
