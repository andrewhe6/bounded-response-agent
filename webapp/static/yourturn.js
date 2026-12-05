// Your turn (DASH-4): everything that waits for you, in one place at the top, with the page's only Approve and Reject
// buttons: the Response agent's proposal, the requests waiting in the inbox, and an undo or a repair. Each is one card
// (DASH-10): what it is, what it stops and costs, the buttons, and a Details fold with why and every option. Each is
// checked again before anything runs. DASH-11: a request shows only once it can be answered (D69: not while the
// Response agent decides its incident); an answer given while a step runs is taken at once and says so on its card;
// a request read again because the activity went on says why, and comes back to be approved once more.

import { byId, fill, h, show } from './dom.js';
import { actionLabel, isPermanent, localTime } from './format.js';
import { requestWords } from './inbox.js';
import { cardSummary, countdownSpan, proposalDetails } from './response.js';

// Pure: everything that waits for you, oldest kind first: the card's proposal, the inbox, then an undo or a repair;
// one whose incident the Response agent still decides is marked, and `turnItems` leaves it out.
export function allTurns(overview) {
  const items = [];
  const response = overview.response || {};
  const proposal = response.proposal || null;
  const inbox = overview.inbox || {};
  const answered = (id) => ((inbox.answering || []).find((item) => item.id === id) || {}).choice || null;
  if (proposal && response.status === 'completed' && proposal.approval_required === true && !response.operator_choice
      && proposal.action !== 'continue_monitoring') {
    const id = proposal.action_id || proposal.proposal_id;
    items.push({ kind: 'card', id, words: requestWords(proposal),
      why: 'the policy asks your approval for it', expires: proposal.expires_at, renewed: proposal.renewed || null,
      deciding: response.deciding || null, answered: answered(id), source: proposal, incident: proposal.incident_id || null,
      action: proposal.action, joined: response.joined || null });
  }
  for (const item of inbox.waiting || []) {
    items.push({ kind: 'inbox', id: item.action_id, words: requestWords(item), why: (item.why || []).join('; '),
      expires: item.expires_at, renewed: item.renewed || null, deciding: item.deciding || null,
      answered: answered(item.action_id), source: item, past: item.past || [], techniques: item.techniques || [],
      incident: item.incident_id || null, action: item.action, joined: item.joined || null });
  }
  const restore = overview.restore || {};
  if (restore.status === 'proposed' && restore.proposal) {
    const undo = restore.proposal;
    items.push({ kind: 'undo', id: undo.rollback_id, words: `${actionLabel(undo.action)} · ${undo.target}`,
      why: undo.kind === 'repair' ? 'a service has failed: every repair needs your approval'
        : `it undoes ${actionLabel(undo.reverses)}: every undo needs your approval`,
      expires: undo.expires_at, renewed: null, deciding: null, answered: answered(undo.rollback_id), source: undo,
      incident: undo.incident_id || null, action: undo.action });
  }
  return items;
}

// Pure: what you can answer now (DASH-11): a request whose incident is still being decided shows once it is done.
export function turnItems(overview) {
  return allTurns(overview).filter((item) => !item.deciding);
}

// Pure: what an answer taken while a step ran says on its card until it runs.
export function answeredWords(choice) {
  return choice === 'approve' ? 'Approved: it runs as soon as the current step ends.'
    : 'Rejected: Bounded Response takes it as soon as the current step ends.';
}

const KIND = { card: 'Proposal', inbox: 'Request', undo: 'Undo or repair' };

function answer(item, act, choice) {
  if (item.kind === 'card') return choice === 'approve' ? act.approve(item.source) : act.reject(item.source);
  if (item.kind === 'inbox') return act.inbox(item.source, choice);
  return act.restore(item.source, choice);
}

// DASH-5: what the keys act on, and which requests were announced; DASH-10: when the keys apply at all.
const state = { items: [], act: null, selectedId: null, seen: null, when: () => true };

function selectedIndex() {
  const index = state.items.findIndex((item) => item.id === state.selectedId);
  return index >= 0 ? index : 0;
}

// The keys: N moves to the next request, A approves it and R rejects it, each through its confirmation; never
// while you type, or while a dialog is open.
export function setupKeys(act, when = () => true) {
  state.act = act;
  state.when = when;
  document.addEventListener('keydown', (event) => {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || !state.items.length || !state.when()) return;
    const key = (event.key || '').toLowerCase();
    if (!['a', 'r', 'n'].includes(key)) return;
    if (event.target.closest?.('input, textarea, select, [contenteditable]') || document.querySelector('dialog[open]')) return;
    event.preventDefault();
    if (key === 'n') {
      const next = state.items[(selectedIndex() + 1) % state.items.length];
      state.selectedId = next.id;
      for (const node of document.querySelectorAll('#your-turn li.turn')) node.classList.toggle('selected', node.dataset.turn === next.id);
      document.querySelector(`#your-turn li.turn[data-turn="${CSS.escape(next.id)}"]`)?.focus();
      return;
    }
    const item = state.items[selectedIndex()];
    if (!item.answered) answer(item, state.act, key === 'a' ? 'approve' : 'reject');
  });
}

function announce(items) {
  const known = state.seen;
  state.seen = new Set(items.map((item) => item.id));
  if (known === null) return;  // the page's first look: nothing is new
  const fresh = items.filter((item) => !known.has(item.id));
  if (fresh.length) byId('announcer').textContent = `New, waiting for you: ${fresh.map((item) => item.words).join('; ')}.`;
}

// The Details folds a viewer opened, kept open across the poll's redraws.
const opened = new Set();

function details(item, overview, act) {
  const parts = item.kind === 'card' ? proposalDetails(overview, act)
    : [(item.past || []).length ? h('ul', { class: 'muted' }, item.past.map((line) => h('li', null, line))) : null,
      (item.techniques || []).length ? h('ul', { class: 'muted' }, item.techniques.map((line) => h('li', null, line))) : null];
  if (!parts.some(Boolean)) return null;
  const node = h('details', { class: 'turn-details', open: opened.has(item.id) },
    h('summary', null, item.kind === 'card' ? 'Details: why, what it costs, every option' : 'Details: what came before, the techniques'),
    parts);
  node.addEventListener('toggle', () => (node.open ? opened.add(item.id) : opened.delete(item.id)));
  return node;
}

function card(item, overview, act, selectedId) {
  // DASH-12: the incident it belongs to, and a mark when it can't be undone
  const incident = item.incident || (overview.incident || {}).incident_id || null;
  const permanent = isPermanent(item.action);
  return h('li', {
    class: ['turn', item.deciding && 'held', item.id === selectedId && 'selected', permanent && 'permanent'], tabindex: '-1',
    'data-turn': item.id, 'aria-label': `${KIND[item.kind]}${incident ? ` for ${incident}` : ''}: ${item.words}` },
  h('div', { class: 'turn-head' },
    incident ? h('button', { type: 'button', class: 'inc', title: `Open ${incident}`, onclick: () => act.openIncident(incident) }, incident) : null,
    h('span', { class: 'chip' }, KIND[item.kind]), h('strong', null, item.words),
    permanent ? h('span', { class: 'chip perm' }, 'Permanent · no undo') : null,
    item.expires ? h('span', { class: 'muted' }, ' expires in ', countdownSpan(item.expires)) : null),
  permanent ? h('p', { class: 'notice perm' }, 'This change has no undo: once applied, Bounded Response can’t take it back.') : null,
  item.renewed ? h('p', { class: 'notice info' }, item.renewed) : null,
  item.joined ? h('p', { class: 'notice info', 'data-joined': item.joined.count }, item.joined.line) : null,
  item.kind === 'card' ? cardSummary(overview) : null,
  item.why ? h('p', { class: 'muted' }, `Why you: ${item.why}.`) : null,
  item.answered ? h('p', { class: 'notice ok' }, answeredWords(item.answered))
    : h('div', { class: 'actions' },
      h('button', { type: 'button', 'data-answer': 'approve', onclick: () => answer(item, act, 'approve') }, 'Approve'),
      h('button', { type: 'button', class: 'ghost', 'data-answer': 'reject', onclick: () => answer(item, act, 'reject') },
        'Reject')),
  details(item, overview, act));
}

export function renderYourTurn(overview, act) {
  const items = turnItems(overview);
  state.items = items;
  announce(items);
  const selectedId = items.length ? items[selectedIndex()].id : null;
  const inbox = overview.inbox || {};
  const chipNode = byId('your-turn-chip');
  show(chipNode, items.length > 0);
  fill(chipNode, `${items.length} waiting`);
  show(byId('your-turn-keys'), items.length > 0);
  byId('your-turn-panel').classList.toggle('waiting', items.length > 0);
  const held = allTurns(overview).length - items.length;
  const renewing = inbox.renewing || [];
  const list = items.length ? h('ul', { class: 'turns' }, items.map((item) => card(item, overview, act, selectedId)))
    : h('p', { class: 'muted' }, held || renewing.length ? 'Nothing to answer just now.'
      : 'Nothing waits for you. Bounded Response keeps watching.');
  const coming = [
    ...renewing.map((item) => h('p', { class: 'notice info' }, `Being read again: ${actionLabel(item.action)} · ${item.target}. `
      + 'The activity went on after you approved, so it comes back here on newer evidence for you to approve once more.')),
    held ? h('p', { class: 'muted' }, `${held === 1 ? 'A request shows' : `${held} requests show`} here once the Response `
      + 'agent is done deciding its incident (open the incident to see its steps).') : null];
  const lapsed = inbox.expired || [];
  const expired = lapsed.length ? h('details', { class: 'notice' }, h('summary', null, `Expired unanswered (${lapsed.length})`),
    h('p', null, h('button', { type: 'button', class: 'ghost small', onclick: () => act.dismissAll() }, 'Dismiss all')),
    h('ul', { class: 'inbox' }, lapsed.map((item) => h('li', null,
      h('p', null, requestWords(item)), h('p', { class: 'muted' }, `${localTime(item.ended_at)}: ${item.reason}.`),
      h('div', { class: 'actions' }, h('button', { type: 'button', class: 'ghost', onclick: () => act.dismiss(item.action_id) }, 'Dismiss')))))) : null;
  const decided = (inbox.decided || []).length ? h('details', null, h('summary', null, 'Denied and recommended'),
    h('ul', null, inbox.decided.map((item) => h('li', null,
      h('strong', null, item.state === 'denied' ? 'Denied: ' : 'Recommendation: '),
      `${actionLabel(item.operation)} ${item.target || ''} — ${item.reason || ''}`)))) : null;
  fill(byId('your-turn'), list, coming, expired, decided);
}
