// History (section U, DASH-12): every incident, newest first, each with its decisions and what came of them; a row
// opens the incident's drawer. `decisionModel` is pure (Node tests import it); it says in words what a decision's
// record holds, and the drawer shows it.

import { get } from '../api.js';
import { byId, fill, h } from '../dom.js';
import { actionLabel, humanize, localTime } from '../format.js';
import { exportButtons } from '../places.js';
import { incidentRow, rowNode } from '../board.js';

const COUNTS = {
  rejected: 'you rejected it', failed: 'it failed its verification', rolled_back: 'it was rolled back',
  unknown: "its outcome couldn't be confirmed", side_effect: 'it was undone for a side effect',
  operator_undo: 'you undid it before Bounded Response proposed to',
};
const CAME_BACK = { yes: 'yes', no: 'no, not within an hour', pending: 'too early to say', not_applicable: '–' };

// The outcome filter: what each choice keeps.
export const SHOWN = {
  all: ['Every incident', () => true],
  open: ['Open', (row) => row.state !== 'closed'],
  acted: ['A control was applied', (row) => row.decisions.some((item) => /verified|in effect|applied|undone/i.test(item.result || ''))],
  permanent: ['Permanent changes', (row) => row.permanent],
  lost: ['Undo no longer possible', (row) => Boolean(row.undoLost)],
  rejected: ['You rejected', (row) => row.decisions.some((item) => item.state === 'rejected')],
  none: ['No action', (row) => row.state === 'closed' && !row.decisions.length],
};

let shown = 'all';
let action = '';
let opener = () => {};

export function setupHistory(open) {
  opener = open;
}

// Pure: the rows History lists, after its filters.
export function historyRows(incidents, { which = 'all', actionName = '' } = {}) {
  const keep = (SHOWN[which] || SHOWN.all)[1];
  return incidents.map((item) => incidentRow(item)).filter(keep)
    .filter((row) => !actionName || row.action === actionName || row.decisions.some((item) => item.action === actionName));
}

function units(list) {
  return (list || []).map((unit) => Object.values(unit).map((value) => (value === null ? '?' : String(value))).join(' / ')).join('; ') || '–';
}

// Pure: one decision's record as rows of [name, words].
export function decisionModel(item) {
  const answer = item.answer || {};
  const outcome = item.outcome || {};
  const automatic = item.automatic;
  const who = { model: 'the Response agent', trusted_code: 'trusted code', operator: 'you' }[item.selected_by] || item.selected_by;
  return [
    ['Decided', `${localTime(item.created_at)}, by ${who}`],
    ['Action', `${actionLabel(item.action)}${item.target ? ` on ${item.target}` : ''}`],
    ['For', units(item.acts_on)],
    ['Flags', [...(item.flags || []).map((flag) => `${flag.rule} (${flag.count})`),
      ...(item.anomalies || []).map((found) => `${found.rule} ${found.series}`)].join(', ') || 'none'],
    ['Policy Gate', item.gate && item.gate.outcome ? `${humanize(item.gate.outcome)}${item.gate.reason ? `: ${item.gate.reason}` : ''}` : '–'],
    ['Automatic checks', !automatic ? '–' : automatic.authorized ? 'all passed' : automatic.reason || 'not passed'],
    ['Answer', answer.choice ? `${humanize(answer.choice)}${answer.source ? ` from the ${answer.source}` : ''}${answer.reason ? `: "${answer.reason}"` : ''}` : item.state === 'monitoring' ? 'continued monitoring' : humanize(item.state)],
    ['Outcome', outcome.status ? `${humanize(outcome.status)}${outcome.reason ? ` (${humanize(outcome.reason)})` : ''}` : '–'],
    ['Follow-up', item.follow_up ? humanize(item.follow_up.finding) : '–'],
    ['Undo', item.undo ? `${humanize(item.undo.status)}, asked by ${item.undo.asked_by === 'operator' ? 'you' : 'Bounded Response'}` : '–'],
    ['Came back', CAME_BACK[item.came_back] || '–'],
    ['Counts against it', item.caution ? `${COUNTS[item.caution.kind] || humanize(item.caution.kind)}, ${localTime(item.caution.at)}` : 'no'],
  ];
}

export async function loadHistory() {
  fill(byId('history-export'), exportButtons());
  const data = await get('/api/incidents');
  const incidents = data.incidents || [];
  const filter = byId('history-shown');
  if (!filter.options.length) {
    fill(filter, Object.entries(SHOWN).map(([key, [words]]) => h('option', { value: key }, words)));
    filter.onchange = () => { shown = filter.value; loadHistory(); };
  }
  const actions = [...new Set(incidents.flatMap((item) => [item.action, ...(item.decisions || []).map((one) => one.action)])
    .filter((name) => name && name !== 'continue_monitoring'))].sort();
  const select = byId('history-action');
  select.onchange = () => { action = select.value; loadHistory(); };
  fill(select, h('option', { value: '' }, 'Any action'), actions.map((name) => h('option', {
    value: name, selected: name === action ? 'selected' : null }, actionLabel(name))));
  const rows = historyRows(incidents, { which: shown, actionName: action });
  byId('history-note').textContent = `${rows.length} of ${incidents.length} shown${incidents.length >= 50 ? ' (the latest 50)' : ''}`;
  fill(byId('history-list'), rows.length ? rows.map((row) => rowNode(row, opener))
    : h('li', { class: 'muted empty' }, incidents.length ? 'No incident matches.' : 'No incident yet.'));
}

// Kept for the words a decision's record uses elsewhere.
export function decisionTitle(item) {
  return `${actionLabel(item.action)} · ${humanize(item.state)} · ${localTime(item.created_at)}`;
}
