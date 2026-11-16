// An in-page confirmation (a <dialog>, never the browser's own confirm box): it names exactly what will happen.

import { byId, fill } from './dom.js';

export function confirmDialog({ title, body, confirm = 'Confirm', danger = false }) {
  const dialog = byId('confirm-dialog');
  byId('confirm-title').textContent = title;
  fill(byId('confirm-body'), body);
  const ok = byId('confirm-ok');
  ok.textContent = confirm;
  ok.className = danger ? 'danger' : '';
  return new Promise((resolve) => {
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'confirm'), { once: true });
    dialog.returnValue = '';
    dialog.showModal();
    byId('confirm-cancel').focus();
  });
}
