// The inbox (Q12): requests that wait for your exact approval while Bounded Response goes on, and
// the latest requests the policy gate denied or saved as recommendations. Approving one runs the
// gate and the review again before the Execution agent applies exactly it.

import { byId, fill, h, show } from './dom.js';
import { actionLabel, humanize, localTime } from './format.js';

// Pure: one waiting request's words, for the list and the confirmation.
// D69 (DASH-3): why a request can't be answered yet, in one line.
export function decidingWords(what) {
  return what ? `${what[0].toUpperCase()}${what.slice(1)} is still deciding this incident: you can answer once it is done (its steps show under Current incident).` : '';
}

export function requestWords(item) {
  const parameters = Object.entries(item.parameters || {}).map(([name, value]) => `${humanize(name)} ${value}`);
  const minutes = item.duration_seconds ? `for ${Math.round(item.duration_seconds / 60)} min` : null;
  return [actionLabel(item.action), item.target, ...parameters, minutes].filter(Boolean).join(' · ');
}

// Z1d (pure): how many things a person can answer now, for the page's title and the sidebar: the card, the inbox
// and an undo or repair (DASH-11: not one whose incident is still being decided, D69).
export function waitingCount(overview) {
  const response = overview.response || {};
  const proposal = response.proposal || {};
  const card = response.status === 'completed' && proposal.approval_required === true && !response.operator_choice
    && proposal.action !== 'continue_monitoring' && !response.deciding ? 1 : 0;
  const restore = overview.restore && overview.restore.status === 'proposed' ? 1 : 0;
  return card + restore + ((overview.inbox && overview.inbox.waiting) || []).filter((item) => !item.deciding).length;
}

export function pageTitle(overview) {
  const waiting = waitingCount(overview);
  return `${waiting ? `(${waiting}) ` : ''}Bounded Response dashboard`;
}

export function renderInbox(overview, act) {
  const inbox = overview.inbox || { waiting: [], decided: [] };
  const chipNode = byId('inbox-chip');
  show(chipNode, inbox.waiting.length > 0);
  fill(chipNode, `${inbox.waiting.length} waiting`);
  const waiting = inbox.waiting.length ? h('ul', { class: 'inbox' }, inbox.waiting.map((item) => h('li', null,
    h('p', { class: 'lead' }, requestWords(item)),
    (item.why || []).length ? h('p', { class: 'muted' }, item.why.join('; ')) : null,
    (item.past || []).length ? h('ul', { class: 'muted' }, item.past.map((line) => h('li', null, line))) : null,
    (item.techniques || []).length ? h('ul', { class: 'muted' }, item.techniques.map((line) => h('li', null, line))) : null,
    item.deciding ? h('p', { class: 'notice info deciding' }, decidingWords(item.deciding)) : null,
    item.action_id === inbox.approving
      ? h('p', { class: 'notice' }, 'Approved: it goes as soon as the stage that runs now ends.')
      : h('div', { class: 'actions' },
        h('button', { type: 'button', disabled: Boolean(item.deciding), onclick: () => act.inbox(item, 'approve') }, 'Approve'),
        h('button', { type: 'button', class: 'ghost', disabled: Boolean(item.deciding), onclick: () => act.inbox(item, 'reject') }, 'Reject')))))
    : h('p', { class: 'muted' }, 'Nothing waits for you.');
  const decided = (inbox.decided || []).length ? h('details', null, h('summary', null, 'Denied and recommended'),
    h('ul', null, inbox.decided.map((item) => h('li', null,
      h('strong', null, item.state === 'denied' ? 'Denied: ' : 'Recommendation: '),
      `${actionLabel(item.operation)} ${item.target || ''} — ${item.reason || ''}`)))) : null;
  const lapsed = inbox.expired || [];
  const expired = lapsed.length ? h('div', { class: 'notice warn' }, 'Expired unanswered:',
    h('ul', { class: 'inbox' }, lapsed.map((item) => h('li', null,
      h('p', null, requestWords(item)),
      h('p', { class: 'muted' }, `${localTime(item.ended_at)}: ${item.reason}.`),
      h('div', { class: 'actions' }, h('button', { type: 'button', class: 'ghost', onclick: () => act.dismiss(item.action_id) }, 'Dismiss')))))) : null;
  fill(byId('inbox-body'), waiting, expired, decided);
}
