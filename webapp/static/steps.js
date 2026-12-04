// The agents' steps (D70, DASH-2): what trusted code recorded of each agent's work on the incident at hand, newest
// last. Every word is the server's data, written as text (dom.js), never as markup: a model's own words among them
// are quoted and stay text.

import { byId, fill, h, show } from './dom.js';
import { localTime } from './format.js';

export const AGENT_LABELS = {
  detection: 'Detection', investigation: 'Investigation', response: 'Response', gate: 'Policy Gate', executor: 'Execution',
};

// Pure: the rows to show, from the overview's `steps` (or none).
export function stepRows(view) {
  const items = (view && Array.isArray(view.items)) ? view.items : [];
  return items.filter((item) => item && typeof item.text === 'string').map((item) => ({
    at: item.at, agent: AGENT_LABELS[item.agent] || 'Bounded Response', kind: item.agent, text: item.text,
  }));
}

// Pure (DASH-10): the incident whose steps the System panel shows, or, when none is open, the last one's ID, which the
// Incidents view keeps with its steps.
export function stepsShown(view, incident) {
  const open = Boolean(incident && incident.status === 'open');
  return { show: open, last: !open && view && view.incident_id ? view.incident_id : null };
}

export function renderSteps(view, incident = null) {
  const rows = stepRows(view);
  const list = byId('agent-steps');
  const shown = stepsShown(view, incident);
  show(byId('agent-steps-box'), shown.show);
  const last = byId('last-incident');
  show(last, Boolean(shown.last));
  if (shown.last) fill(last, `The last incident, ${shown.last}, and its steps are under `, h('a', { href: '#history' }, 'History'), '.');
  if (!rows.length) {
    fill(list, h('li', { class: 'muted' }, 'Nothing yet: the agents\u2019 steps show here as they happen.'));
    return;
  }
  const follow = followsNewest(list, incident && incident.incident_id);
  fill(list, rows.map((row) => h('li', { class: `step step-${row.kind}` },
    h('time', { datetime: row.at }, localTime(row.at)), h('span', { class: 'chip' }, row.agent), h('span', { class: 'step-text' }, row.text))));
  if (follow) list.scrollTop = list.scrollHeight;
}

// DASH-12: a list of steps follows the newest as they come, like a terminal, unless the viewer scrolled up to read
// (it follows again once they scroll back to the bottom); another incident's list starts at its newest.
export function followsNewest(list, key) {
  const fresh = list.dataset.follows !== String(key || '');
  list.dataset.follows = String(key || '');
  return fresh || list.scrollHeight - list.scrollTop - list.clientHeight < 24;
}
