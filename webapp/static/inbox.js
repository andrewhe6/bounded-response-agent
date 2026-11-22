// The inbox (Q12): requests that wait for your exact approval while Bounded Response goes on, and
// the latest requests the policy gate denied or saved as recommendations. Approving one runs the
// gate and the review again before the Execution agent applies exactly it.

import { byId, fill, h, show } from './dom.js';
import { actionLabel, humanize } from './format.js';

// Pure: one waiting request's words, for the list and the confirmation.
export function requestWords(item) {
  const parameters = Object.entries(item.parameters || {}).map(([name, value]) => `${humanize(name)} ${value}`);
  const minutes = item.duration_seconds ? `for ${Math.round(item.duration_seconds / 60)} min` : null;
  return [actionLabel(item.action), item.target, ...parameters, minutes].filter(Boolean).join(' · ');
}

export function renderInbox(overview, act) {
  const inbox = overview.inbox || { waiting: [], decided: [] };
  const chipNode = byId('inbox-chip');
  show(chipNode, inbox.waiting.length > 0);
  fill(chipNode, `${inbox.waiting.length} waiting`);
  const waiting = inbox.waiting.length ? h('ul', { class: 'inbox' }, inbox.waiting.map((item) => h('li', null,
    h('p', { class: 'lead' }, requestWords(item)),
    (item.why || []).length ? h('p', { class: 'muted' }, item.why.join('; ')) : null,
    h('div', { class: 'actions' },
      h('button', { type: 'button', onclick: () => act.inbox(item, 'approve') }, 'Approve'),
      h('button', { type: 'button', class: 'ghost', onclick: () => act.inbox(item, 'reject') }, 'Reject')))))
    : h('p', { class: 'muted' }, 'Nothing waits for you.');
  const decided = (inbox.decided || []).length ? h('details', null, h('summary', null, 'Denied and recommended'),
    h('ul', null, inbox.decided.map((item) => h('li', null,
      h('strong', null, item.state === 'denied' ? 'Denied: ' : 'Recommendation: '),
      `${actionLabel(item.operation)} ${item.target || ''} — ${item.reason || ''}`)))) : null;
  fill(byId('inbox-body'), waiting, decided);
}
