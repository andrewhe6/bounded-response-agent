// TRUST-1 (D77): who is signed in, with their role, and Sign out. With sign-in off the line stays hidden. The
// server checks the role on every change; a viewer is told here that answers and changes are refused.

import { post } from './api.js';
import { byId } from './dom.js';

// Pure: the line for a signed-in operator, from the page's `operator` meta ("name (role)").
export function operatorLine(label) {
  if (!label) return null;
  const role = /\((viewer|approver|admin)\)$/.exec(label)?.[1] || '';
  const limits = { viewer: 'you can read; answers and changes need an approver or an admin',
    approver: 'you can answer requests; mode and settings changes need an admin', admin: 'you can answer and change everything' };
  return { text: `Signed in as ${label}`, title: limits[role] || '', role };
}

export function renderOperator() {
  const meta = document.querySelector('meta[name="operator"]');
  const line = operatorLine(meta ? meta.content : '');
  if (!line) return;
  const node = byId('operator-line');
  node.textContent = line.text;
  node.title = line.title;
  node.hidden = false;
  document.body.dataset.role = line.role;
  const button = byId('sign-out');
  button.hidden = false;
  button.addEventListener('click', async () => {
    try {
      await post('/api/sign-out', {});
    } finally {
      window.location.reload();
    }
  });
}
