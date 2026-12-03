// Your turn (DASH-4): everything that waits for you, in one place at the top, with the page's only Approve and Reject
// buttons: the Response agent's proposal, the requests waiting in the inbox, and an undo or a repair. Each is checked
// again before anything runs; a request whose incident is still being decided shows greyed out, with why (D69).

import { byId, fill, h, show } from './dom.js';
import { actionLabel, localTime } from './format.js';
import { decidingWords, requestWords } from './inbox.js';
import { countdownSpan } from './response.js';

// Pure: what waits for you, oldest kind first: the card's proposal, the inbox, then an undo or a repair.
export function turnItems(overview) {
  const items = [];
  const response = overview.response || {};
  const proposal = response.proposal || null;
  if (proposal && response.status === 'completed' && proposal.approval_required === true && !response.operator_choice
      && proposal.action !== 'continue_monitoring') {
    items.push({ kind: 'card', id: proposal.action_id || proposal.proposal_id, words: requestWords(proposal),
      why: 'the Response agent’s proposal; its comparison is under Proposal', expires: proposal.expires_at,
      deciding: response.deciding || null, approving: false, source: proposal });
  }
  const inbox = overview.inbox || {};
  for (const item of inbox.waiting || []) {
    items.push({ kind: 'inbox', id: item.action_id, words: requestWords(item), why: (item.why || []).join('; '),
      expires: item.expires_at, deciding: item.deciding || null, approving: item.action_id === inbox.approving,
      source: item, past: item.past || [], techniques: item.techniques || [] });
  }
  const restore = overview.restore || {};
  if (restore.status === 'proposed' && restore.proposal) {
    const undo = restore.proposal;
    items.push({ kind: 'undo', id: undo.rollback_id, words: `${actionLabel(undo.action)} · ${undo.target}`,
      why: undo.kind === 'repair' ? 'a service has failed: every repair needs your approval'
        : `it undoes ${actionLabel(undo.reverses)}: every undo needs your approval`,
      expires: undo.expires_at, deciding: null, approving: false, source: undo });
  }
  return items;
}

const KIND = { card: 'Proposal', inbox: 'Request', undo: 'Undo or repair' };

function answer(item, act, choice) {
  if (item.kind === 'card') return choice === 'approve' ? act.approve(item.source) : act.reject(item.source);
  if (item.kind === 'inbox') return act.inbox(item.source, choice);
  return act.restore(item.source, choice);
}

export function renderYourTurn(overview, act) {
  const items = turnItems(overview);
  const inbox = overview.inbox || {};
  const chipNode = byId('your-turn-chip');
  show(chipNode, items.length > 0);
  fill(chipNode, `${items.length} waiting`);
  byId('your-turn-panel').classList.toggle('waiting', items.length > 0);
  const list = items.length ? h('ul', { class: 'turns' }, items.map((item) => h('li', { class: ['turn', item.deciding && 'held'] },
    h('div', { class: 'turn-head' }, h('span', { class: 'chip' }, KIND[item.kind]), h('strong', null, item.words),
      item.expires ? h('span', { class: 'muted' }, ' expires in ', countdownSpan(item.expires)) : null),
    item.why ? h('p', { class: 'muted' }, `Why you: ${item.why}.`) : null,
    (item.past || []).length ? h('ul', { class: 'muted' }, item.past.map((line) => h('li', null, line))) : null,
    (item.techniques || []).length ? h('ul', { class: 'muted' }, item.techniques.map((line) => h('li', null, line))) : null,
    item.deciding ? h('p', { class: 'notice info deciding' }, decidingWords(item.deciding)) : null,
    item.approving ? h('p', { class: 'notice' }, 'Approved: it goes as soon as the stage that runs now ends.')
      : h('div', { class: 'actions' },
        h('button', { type: 'button', disabled: Boolean(item.deciding), 'data-answer': 'approve',
          onclick: () => answer(item, act, 'approve') }, 'Approve'),
        h('button', { type: 'button', class: 'ghost', disabled: Boolean(item.deciding), 'data-answer': 'reject',
          onclick: () => answer(item, act, 'reject') }, 'Reject')))))
    : h('p', { class: 'muted' }, 'Nothing waits for you. Bounded Response keeps watching.');
  const lapsed = inbox.expired || [];
  const expired = lapsed.length ? h('details', { class: 'notice warn' }, h('summary', null, `Expired unanswered (${lapsed.length})`),
    h('ul', { class: 'inbox' }, lapsed.map((item) => h('li', null,
      h('p', null, requestWords(item)), h('p', { class: 'muted' }, `${localTime(item.ended_at)}: ${item.reason}.`),
      h('div', { class: 'actions' }, h('button', { type: 'button', class: 'ghost', onclick: () => act.dismiss(item.action_id) }, 'Dismiss')))))) : null;
  const decided = (inbox.decided || []).length ? h('details', null, h('summary', null, 'Denied and recommended'),
    h('ul', null, inbox.decided.map((item) => h('li', null,
      h('strong', null, item.state === 'denied' ? 'Denied: ' : 'Recommendation: '),
      `${actionLabel(item.operation)} ${item.target || ''} — ${item.reason || ''}`)))) : null;
  fill(byId('your-turn'), list, expired, decided);
}
