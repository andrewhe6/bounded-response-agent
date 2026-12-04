// The incident board (DASH-12): every open incident on the System panel, each with its own ID. What waits for you comes
// first, as the cards under "Needs your decision"; then the other open incidents, with the stage each has reached.
// Closed ones, with their outcome, are in History. A change that can't be undone is marked, and so is a control whose undo
// the system no longer allows. A row opens the incident's drawer. History lists every incident the same way.

import { get } from './api.js';
import { byId, fill, h, show } from './dom.js';
import { MEANING, actionLabel, humanize, isPermanent, localTime, readable } from './format.js';
import { STEPS } from './pipeline.js';
import { allTurns } from './yourturn.js';


// An incident's outcome in a word or two, and its tone.
export const OUTCOMES = {
  monitoring: ['No action: kept watching', ''], contained: ['Contained', 'ok'], restored: ['Restored', 'ok'],
  undo_rejected: ['Control kept', ''], repair_rejected: ['Repair rejected', 'bad'], stood_down: ['Stood down', ''],
  run_changed: ['Ended: new run', ''], denied: ['Denied by the Policy Gate', 'bad'], recommended: ['Recommended only', ''],
  closed: ['Closed', ''],
};

// Pure: the last stage an incident reached, in the pipeline's words.
export function stageWords(incident) {
  const stages = (incident && incident.stages) || {};
  let found = null;
  for (const step of STEPS) {
    const key = step.keys.find((name) => stages[name]);
    if (key) found = (step.labels && step.labels[key]) || step.label;
  }
  return found;
}

// Pure: which incidents have something waiting for you, and how many things each, from the requests (a request names
// its incident; the card's proposal and an undo or repair belong to the open incident when they don't).
export function waitingByIncident(overview) {
  const current = (overview.incident || {}).incident_id || null;
  const counts = new Map();
  for (const item of allTurns(overview)) {
    const id = item.incident || current;
    if (id) counts.set(id, (counts.get(id) || 0) + 1);
  }
  return counts;
}

// Pure: one incident as a row: {id, title, opened, state, stage, action, permanent, outcome, tone, undoLost, decisions}.
// `state` is needs (waits for you), working (an agent is at it), open or closed.
export function incidentRow(incident, { waiting = 0, working = null } = {}) {
  const decisions = incident.decisions || [];
  const action = incident.action || (decisions[0] && decisions[0].action) || null;
  const lost = decisions.find((item) => item.undo_lost);
  const closed = incident.status === 'closed';
  const [outcome, tone] = closed ? OUTCOMES[incident.outcome] || [humanize(incident.outcome), ''] : [null, ''];
  return {
    id: incident.incident_id, title: readable(incident.title || ''), outcomeKey: closed ? incident.outcome : null, opened: incident.opened_at, closedAt: incident.closed_at || null,
    state: waiting ? 'needs' : working ? 'working' : closed ? 'closed' : 'open', waiting, working,
    stage: stageWords(incident), action,
    // a change with no undo that was applied: the server's record of the incident's changes, or a decision applied
    permanent: Boolean(incident.permanent) || (incident.changes || []).some(isPermanent)
      || decisions.some((item) => (item.permanent || isPermanent(item.action)) && item.state === 'applied'),
    outcome, tone, undoLost: lost ? lost.undo_lost : null, decisions,
  };
}

// Pure: the board's two parts from the overview (live) and the latest incident list (every few seconds): what waits
// for you, and the other open incidents. Closed ones are in History.
export function boardModel(overview, listed = []) {
  const waiting = waitingByIncident(overview);
  const analysis = overview.analysis || {};
  const response = overview.response || {};
  const current = overview.incident || null;
  const byId = new Map(listed.map((item) => [item.incident_id, item]));
  const working = new Map();
  if (current && (analysis.running || response.status === 'running' || (overview.execution || {}).status === 'running')) {
    working.set(current.incident_id, response.status === 'running' ? 'the Response agent is deciding'
      : (overview.execution || {}).status === 'running' ? 'the Execution agent is applying it' : 'the agents are analyzing it');
  }
  for (const side of (analysis.beside || []).filter((item) => item.incident_id)) {
    if (side.incident_id) working.set(side.incident_id, side.agent === 'response' ? 'the Response agent is deciding' : 'the Investigation agent is reading');
  }
  const open = [];
  const seen = new Set();
  const add = (incident) => {
    if (!incident || seen.has(incident.incident_id)) return;
    seen.add(incident.incident_id);
    const known = byId.get(incident.incident_id) || {};
    open.push(incidentRow({ ...known, ...incident, decisions: known.decisions || [], permanent: known.permanent },
      { waiting: waiting.get(incident.incident_id) || 0, working: working.get(incident.incident_id) || null }));
  };
  if (current) add(current);
  for (const side of (analysis.beside || []).filter((item) => item.incident_id)) add(byId.get(side.incident_id) || { incident_id: side.incident_id, title: side.title, status: 'open' });
  for (const item of listed) if (item.status === 'open') add(item);
  const needs = open.filter((row) => row.state === 'needs');
  const active = open.filter((row) => row.state !== 'needs');
  return { needs, active };
}

const STATE_WORDS = { needs: 'Needs your decision', working: 'In progress', open: 'Open', closed: 'Closed' };

export function rowChips(row) {
  return [
    row.state === 'needs' ? h('span', { class: 'chip warn', title: MEANING.needs }, row.waiting > 1 ? `${row.waiting} wait for you` : 'Needs your decision') : null,
    row.state === 'working' ? h('span', { class: 'chip info', title: MEANING.working }, 'In progress') : null,
    row.outcome ? h('span', { class: ['chip', row.tone], title: MEANING[row.outcomeKey] || null }, row.outcome) : null,
    row.permanent ? h('span', { class: 'chip perm', title: MEANING.permanent }, 'Permanent · no undo') : null,
    row.undoLost ? h('span', { class: 'chip perm-lost', title: `${MEANING.lost} (${row.undoLost})` }, 'Undo no longer possible') : null,
  ];
}

// One row of the board or History: a button that opens the incident.
export function rowNode(row, open, chosen = null) {
  return h('li', { class: ['inc-row', `s-${row.state}`, row.permanent && 'permanent', row.undoLost && 'lost'] },
    h('button', { type: 'button', class: 'inc-open', 'aria-current': row.id === chosen ? 'true' : 'false',
      title: `${STATE_WORDS[row.state]}: open ${row.id}`, onclick: () => open(row.id) },
    h('span', { class: 'inc-top' }, h('span', { class: 'inc-id' }, row.id),
      h('time', { datetime: row.opened }, localTime(row.opened, { seconds: false })),
      h('span', { class: 'inc-go', 'aria-hidden': 'true' }, 'Open ›')),
    h('strong', { class: 'inc-title' }, row.title || 'Flagged activity'),
    h('span', { class: 'inc-line' },
      row.working || (row.stage ? `${row.stage}` : row.state === 'closed' ? '' : 'Flagged'),
      row.action && row.action !== 'continue_monitoring' ? ` · ${actionLabel(row.action)}` : ''),
    h('span', { class: 'inc-chips' }, rowChips(row))));
}

let listed = [];
let opener = () => {};

export function setupBoard(open) {
  opener = open;
}

export async function loadBoard() {
  const data = await get('/api/incidents');
  listed = data.incidents || [];
}

export function boardList() {
  return listed;
}

let drawnKey = null;

export function renderBoard(overview, chosen = null) {
  const model = boardModel(overview, listed);
  const key = JSON.stringify([model, chosen]);  // redrawn only when it changed, so focus survives the poll
  if (key === drawnKey) return model;
  drawnKey = key;
  const active = byId('board-active');
  // The open ones; when only what waits for you is open, the list says nothing more
  show(active, model.active.length > 0 || !model.needs.length);
  show(byId('board-active-title'), model.active.length > 0);
  fill(active, model.active.length ? model.active.map((row) => rowNode(row, opener, chosen))
    : h('li', { class: 'muted empty' }, 'No incident is open. When the Detection agent flags activity, it shows here with its own ID.'));
  byId('board-count').textContent = model.active.length + model.needs.length
    ? `${model.needs.length + model.active.length} open` : '';
  return model;
}
