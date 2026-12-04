// History (section U): the decisions, newest first, and one decision's record. `decisionModel` is pure
// (Node tests import it); it says in words what the record holds.

import { get } from '../api.js';
import { byId, fill, h, show } from '../dom.js';
import { actionLabel, humanize, localTime } from '../format.js';
import { exportButtons } from '../places.js';

const COUNTS = {
  rejected: 'you rejected it', failed: 'it failed its verification', rolled_back: 'it was rolled back',
  unknown: "its outcome couldn't be confirmed", side_effect: 'it was undone for a side effect',
  operator_undo: 'you undid it before Bounded Response proposed to',
};
const CAME_BACK = { yes: 'yes', no: 'no, not within an hour', pending: 'too early to say', not_applicable: '–' };

let chosen = null;
let action = '';
let loaded = [];

export function chooseDecision(id) {
  chosen = id;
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
  const select = byId('history-action');
  select.onchange = () => { action = select.value; loaded = []; loadHistory(); };
  byId('history-more').onclick = () => loadPage(loaded.length ? loaded[loaded.length - 1].decision_id : null);
  if (loaded.length > 50) {  // older pages are open: only the chosen decision refreshes
    if (chosen) await loadDetail(chosen);
    return;
  }
  loaded = [];
  await loadPage(null);
}

async function loadPage(before) {
  const query = new URLSearchParams({ ...(action ? { action } : {}), ...(before ? { before } : {}) }).toString();
  const data = await get(`/api/history${query ? `?${query}` : ''}`);
  const list = byId('history-list');
  byId('history-note').textContent = data.status === 'ok' ? `${data.total} kept` : data.problem || 'unavailable';
  fill(byId('history-action'), h('option', { value: '' }, 'All'), (data.actions || []).map((item) => h('option', {
    value: item.action, selected: item.action === action ? 'selected' : null }, actionLabel(item.action))));
  loaded = loaded.concat(data.decisions);
  show(byId('history-more'), Boolean(data.more));
  if (!loaded.length) {
    fill(list, h('li', { class: 'muted' }, 'No decision yet.'));
    return;
  }
  if (!chosen) chosen = loaded[0].decision_id;
  draw(list);
  await loadDetail(chosen);
}

function draw(list) {
  fill(list, loaded.map((item) => h('li', null, h('button', {
    type: 'button', 'aria-current': item.decision_id === chosen ? 'true' : 'false',
    onclick: () => { chosen = item.decision_id; draw(list); loadDetail(chosen); },
  }, h('strong', null, actionLabel(item.action)), h('small', null, `${item.decision_id} · ${localTime(item.created_at)} · ${item.result}`),
  item.caution ? h('small', { class: 'caution' }, ` · counts against it: ${COUNTS[item.caution.kind] || ''}`) : null))));
}

async function loadDetail(id) {
  const box = byId('history-detail');
  try {
    const item = await get(`/api/history/${encodeURIComponent(id)}`);
    fill(box, h('h3', null, actionLabel(item.action)), h('p', { class: 'muted mono' }, item.decision_id),
      h('dl', { class: 'facts' }, decisionModel(item).map(([name, words]) => [h('dt', null, name), h('dd', null, words)])),
      item.reason ? h('p', null, item.reason) : null,
      (item.options || []).length ? h('details', null, h('summary', null, 'Every option then'),
        h('ul', null, item.options.map((option) => h('li', null, `${actionLabel(option.action)} ${option.target || ''}: `,
          option.preconditions_hold ? option.would_stop_observed_activity ? 'eligible, would stop it' : 'eligible' : `not eligible (${option.failed_preconditions.join(', ')})`)))) : null,
      h('p', { class: 'muted' }, item.has_capture ? 'Its capture is kept.' : 'Its capture is not kept.',
        item.incident_id ? ` Incident ${item.incident_id}.` : ''));
  } catch (error) {
    fill(box, h('p', { class: 'muted' }, error.message));
  }
}
