// The agents' steps (D70, DASH-2): what trusted code recorded of each agent's work on the incident at hand, newest
// last. Every word is the server's data, written as text (dom.js), never as markup: a model's own words among them
// are quoted and stay text.

import { byId, fill, h } from './dom.js';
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

export function renderSteps(view) {
  const rows = stepRows(view);
  const list = byId('agent-steps');
  if (!rows.length) {
    fill(list, h('li', { class: 'muted' }, 'Nothing yet: the agents\u2019 steps show here as they happen.'));
    return;
  }
  fill(list, rows.map((row) => h('li', { class: `step step-${row.kind}` },
    h('time', { datetime: row.at }, localTime(row.at)), h('span', { class: 'chip' }, row.agent), h('span', { class: 'step-text' }, row.text))));
}
