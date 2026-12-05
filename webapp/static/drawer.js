// The incident drawer (DASH-12): one incident, opened from the board, History, the terminal or a card. The open
// incident shows live (its stages, decision, result and the agents' steps, as the System panel drew them); any other shows
// its record: the timeline, the steps, and each decision with what came of it.

import { download, get, post } from './api.js';
import { byId, fill, h, show } from './dom.js';
import { actionLabel, humanize, localTime, readable, seconds } from './format.js';
import { incidentRow, rowChips } from './board.js';
import { AGENT_LABELS } from './steps.js';
import { decisionModel } from './tabs/history.js';

let chosen = null;
let returnTo = null;
let loadedFor = null;

export function chosenIncident() {
  return chosen;
}

export function setupDrawer() {
  byId('drawer-close').addEventListener('click', closeIncident);
  byId('agent-steps-box').addEventListener('toggle', (event) => {  // opened: at the newest
    if (event.target.open) byId('agent-steps').scrollTop = byId('agent-steps').scrollHeight;
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && chosen && !document.querySelector('dialog[open]')) closeIncident();
  });
}

export function closeIncident() {
  chosen = null;
  reportFor = null;
  markKey = null;
  loadedFor = null;
  show(byId('incident-drawer'), false);
  document.body.classList.remove('drawer-open');
  if (returnTo && document.contains(returnTo)) returnTo.focus();
  returnTo = null;
}

// Open `id`: live when it is the open incident, its record otherwise.
export function openIncident(id, overview) {
  if (typeof id !== 'string' || !id) return;
  returnTo = document.activeElement;
  chosen = id;
  loadedFor = null;
  show(byId('incident-drawer'), true);
  document.body.classList.add('drawer-open');
  renderDrawer(overview);
  byId('drawer-title').focus();
  const steps = byId('agent-steps');  // drawn while the drawer was closed: start at the newest
  steps.scrollTop = steps.scrollHeight;
}

// Redrawn on each poll while open: the live part follows the overview, a record loads once (and again every few
// seconds while its incident is still open beside the main one).
export function renderDrawer(overview, { refresh = false } = {}) {
  if (!chosen) return;
  const current = ((overview && overview.incident) || {}).incident_id || null;
  const live = chosen === current;
  byId('drawer-title').textContent = chosen;
  renderReport(chosen, overview);
  show(byId('drawer-live'), live);
  show(byId('drawer-record'), !live);
  if (live) {
    fill(byId('drawer-chips'), rowChips(incidentRow({ ...overview.incident, decisions: [] })));
    renderMark(chosen, ((overview.incident || {}).refs || {}).events, overview);
    return;
  }
  if (loadedFor === chosen && !refresh) return;
  loadedFor = chosen;
  loadRecord(chosen, overview);
}

// Pure (USE-3): the incident's report, as `report <system> <incident>` writes it: its downloads and its command.
export function reportLinks(id, system) {
  const path = `/api/incidents/${encodeURIComponent(id)}/report`;
  return { markdown: `${path}?format=md`, json: `${path}?format=json`,
    command: `bounded-agent report ${system || '<system>'} ${id}` };
}

let reportFor = null;

function renderReport(id, overview) {
  if (reportFor === id) return;  // drawn once per incident: a button keeps its focus across polls
  reportFor = id;
  const links = reportLinks(id, (overview || {}).served_system);
  const box = byId('drawer-report');
  const save = (path) => download(path).catch((error) => box.append(h('span', { class: 'muted' }, ` ${error.message}`)));
  fill(box, h('button', { type: 'button', class: 'ghost small', onclick: () => save(links.markdown) }, 'Report (Markdown)'), ' ',
    h('button', { type: 'button', class: 'ghost small', onclick: () => save(links.json) }, 'Report (JSON)'), ' ',
    h('span', { class: 'command' }, links.command));
}

// Pure (USE-5): the flags of an incident a person may mark as expected, newest first, and the command that does it.
export function markChoices(events, system) {
  const ids = [...new Set((events || []).filter((id) => typeof id === 'string' && id))].reverse();
  return { ids, command: `bounded-agent expected ${system || '<system>'} <event-id> --reason TEXT` };
}

let markKey = null;

// USE-5: mark one of the incident's flags as expected. It changes nothing by itself; the Policy view then suggests
// the baseline addition, which only a person's review pins.
function renderMark(id, events, overview) {
  const choices = markChoices(events, (overview || {}).served_system);
  const key = JSON.stringify([id, choices.ids]);
  const box = byId('drawer-mark');
  if (markKey === key) return;  // redrawn only when its flags change: what you type stays
  markKey = key;
  show(box, choices.ids.length > 0);
  if (!choices.ids.length) return;
  const said = h('p', { class: 'muted', 'aria-live': 'polite' });
  const select = h('select', { id: 'mark-event' }, choices.ids.map((value) => h('option', { value }, value)));
  const reason = h('input', { id: 'mark-reason', type: 'text', maxlength: '300', autocomplete: 'off',
    placeholder: 'why it is normal' });
  const send = async () => {
    try {
      const reply = await post('/api/expected', { event_id: select.value, reason: reason.value });
      reason.value = '';
      fill(said, reply.message || 'Marked as expected.');
    } catch (error) {
      fill(said, error.message);
    }
  };
  fill(box, h('summary', null, 'Mark a flag as expected'),
    h('p', { class: 'group-note' }, 'It changes nothing by itself: the flag stays in the history and in every count. '
      + 'The Policy view then suggests a baseline addition, which counts only once a person reviews and pins it.'),
    h('p', null, h('label', { for: 'mark-event' }, 'Flag'), ' ', select, ' ', h('label', { for: 'mark-reason' }, 'Why'), ' ',
      reason, ' ', h('button', { type: 'button', class: 'ghost small', onclick: send }, 'Mark as expected')),
    h('p', null, h('span', { class: 'command' }, choices.command)), said);
}

let recordKey = null;

async function loadRecord(id, overview) {
  const box = byId('drawer-record');
  if (!box.firstChild) fill(box, h('p', { class: 'muted' }, 'Loading…'));
  try {
    const incident = await get(`/api/incidents/${encodeURIComponent(id)}`);
    if (chosen !== id) return;
    const key = JSON.stringify(incident);
    if (key === recordKey && box.dataset.incident === id) return;  // unchanged: the folds and the scroll stay
    // DASH-12: an open incident's record is read again every few seconds; what the viewer opened stays open, and its
    // steps follow the newest unless the viewer scrolled up to read
    const same = box.dataset.incident === id;
    const opened = new Set(same ? [...box.querySelectorAll('details[open] > summary')].map((node) => node.dataset.fold) : []);
    const before = box.querySelector('.agent-steps');
    const follow = !same || !before || before.scrollHeight - before.scrollTop - before.clientHeight < 24;
    recordKey = key;
    box.dataset.incident = id;
    renderMark(id, (incident.refs || {}).events, overview);
    const row = incidentRow(incident);
    fill(byId('drawer-chips'), rowChips(row));
    fill(box,
      h('p', { class: 'lead' }, readable(incident.title)),
      h('p', { class: 'muted' }, `Opened ${localTime(incident.opened_at)}`,
        incident.closed_at ? ` · closed ${localTime(incident.closed_at)}` : ' · still open',
        (incident.timing_summary || {}).to_decision ? ` · flag to decision ${seconds(incident.timing_summary.to_decision)}` : '',
        (incident.timing_summary || {}).to_verified ? ` · flag to verified ${seconds(incident.timing_summary.to_verified)}` : ''),
      row.permanent ? h('p', { class: 'notice perm' }, `${actionLabel(row.action)} has no undo: the change stays.`) : null,
      row.undoLost ? h('p', { class: 'notice perm-lost' }, `Its undo is no longer possible: ${row.undoLost}.`) : null,
      h('h3', null, 'Decisions'),
      (incident.decisions || []).length ? h('ul', { class: 'decisions' }, groupDecisions(settled(incident)).map(decisionItem))
        : h('p', { class: 'muted' }, 'No decision: nothing was proposed for it.'),
      h('h3', null, 'Timeline'),
      h('ol', { class: 'timeline' }, (incident.timeline || []).map((entry) => h('li', null,
        h('time', { datetime: entry.at }, localTime(entry.at)), h('strong', null, humanize(entry.kind)), ' ', readable(entry.text)))),
      (incident.steps || []).length ? h('details', { class: 'steps-box', open: same ? opened.has('steps') : incident.status === 'open' },
        h('summary', { 'data-fold': 'steps' }, `What the agents did (${incident.steps.length})`),
        h('ol', { class: 'agent-steps' }, incident.steps.map((step) => h('li', { class: `step step-${step.agent}` },
          h('time', { datetime: step.at }, localTime(step.at)), h('span', { class: 'chip' }, AGENT_LABELS[step.agent] || 'Bounded Response'),
          h('span', { class: 'step-text' }, step.text))))) : null,
      Object.values(incident.refs || {}).some((ids) => ids.length) ? h('details', { open: opened.has('records') },
        h('summary', { 'data-fold': 'records' }, 'Records'),
        h('dl', { class: 'facts' }, Object.entries(incident.refs).filter(([, ids]) => ids.length)
          .map(([kind, ids]) => [h('dt', null, humanize(kind)), h('dd', { class: 'mono' }, ids.join(', '))]))) : null);
    const steps = box.querySelector('.agent-steps');
    if (steps && follow) steps.scrollTop = steps.scrollHeight;
    steps?.closest('details').addEventListener('toggle', (event) => {
      if (event.target.open) steps.scrollTop = steps.scrollHeight;  // opened: at the newest
    });
  } catch (error) {
    if (chosen === id) fill(box, h('p', { class: 'muted' }, error.message || 'This incident could not be read.'));
  }
}

// Pure: a closed incident's decision that still reads as waiting was never answered: another request covered it, or it
// lapsed with its incident. Say so instead of "waiting".
const PENDING = new Set(['proposed', 'approval', 'waiting']);
export function settled(incident) {
  return (incident.decisions || []).map((item) => (incident.status === 'closed' && PENDING.has(item.state)
    ? { ...item, result: 'not answered: it closed with its incident, or another request covered it' } : item));
}

// Pure: the decisions as the drawer lists them, newest first. The same option on the same target in the same state,
// proposed again as the activity went on, is one entry that says how many times; its newest record speaks for it.
export function groupDecisions(decisions) {
  const groups = [];
  for (const item of decisions || []) {
    const last = groups[groups.length - 1];
    if (last && last.action === item.action && last.target === item.target && last.state === item.state) last.times += 1;
    else groups.push({ ...item, times: 1 });
  }
  return groups;
}

function decisionItem(item) {
  const record = h('div', { class: 'decision-record' });
  const fold = h('details', null, h('summary', null, 'Its record'), record);
  fold.addEventListener('toggle', async () => {
    if (!fold.open || record.firstChild) return;
    try {
      const found = await get(`/api/history/${encodeURIComponent(item.decision_id)}`);
      fill(record, h('dl', { class: 'facts' }, decisionModel(found).map(([name, words]) => [h('dt', null, name), h('dd', null, words)])),
        found.reason ? h('p', null, found.reason) : null);
    } catch (error) {
      fill(record, h('p', { class: 'muted' }, error.message));
    }
  });
  return h('li', { class: ['decision', item.permanent && 'permanent', item.undo_lost && 'lost'] },
    h('p', null, h('strong', null, `${actionLabel(item.action)}${item.target ? ` on ${item.target}` : ''}`),
      h('span', { class: 'muted mono' }, ` ${item.decision_id}`)),
    h('p', null, `Outcome: ${item.result}`),
    item.times > 1 ? h('p', { class: 'muted' }, `Proposed ${item.times} times as the activity went on; this is the latest.`) : null,
    item.permanent ? h('span', { class: 'chip perm' }, 'Permanent · no undo') : null,
    item.undo_lost ? h('span', { class: 'chip perm-lost', title: item.undo_lost }, 'Undo no longer possible') : null,
    fold);
}

// A decision opened from elsewhere (a precedent's link): its incident, or the decision alone.
export async function openDecision(id, overview) {
  try {
    const found = await get(`/api/history/${encodeURIComponent(id)}`);
    if (found.incident_id) {
      openIncident(found.incident_id, overview);
      return;
    }
    openIncident(id, overview);
    fill(byId('drawer-chips'));
    fill(byId('drawer-record'), h('ul', { class: 'decisions' }, decisionItem({ ...found, result: found.result || '–' })));
    loadedFor = id;
  } catch (error) {
    // a decision that can't be read opens nothing
  }
}
