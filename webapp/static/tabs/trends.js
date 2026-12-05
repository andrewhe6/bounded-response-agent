// Trends (USE-6): over days, flags by rule and series, how requests ended, the times, the follow-ups, the model's use
// and the flags marked expected, from the day's counts in the store. The same numbers `bounded-agent trends` prints
// and the hub shows.

import { get } from '../api.js';
import { byId, fill, h } from '../dom.js';

export const ENDINGS = { automatic: 'ran automatically', approved: 'approved', rejected: 'rejected',
  expired: 'expired unanswered', recommendation: 'a recommendation', denied: 'denied by the Policy Gate' };
const TIMES = { to_proposal: 'Flag to a proposal', to_answer: 'Request to its answer' };

function seconds(value) {
  return value === null || value === undefined ? '–' : `${value} s`;
}

// Pure: the view's tables, one row per series and one column per day, with each row's total.
export function trendsModel(data) {
  const days = (data && data.days) || [];
  const short = days.map((day) => day.slice(5));
  const rows = (series) => Object.entries(series || {}).map(([name, values]) => [name, ...values.map(String),
    String(values.reduce((sum, value) => sum + value, 0))]);
  const totals = (data && data.totals) || {};
  return {
    head: ['', ...short, 'Total'],
    flags: rows(data && data.flags),
    anomalies: rows(data && data.anomalies),
    ended: Object.entries(ENDINGS).map(([kind, words]) => [words, ...((data && data.ended && data.ended[kind]) || days.map(() => 0)).map(String),
      String((totals.ended || {})[kind] || 0)]),
    times: Object.entries(TIMES).map(([name, words]) => [words, ...((data && data.times && data.times[name]) || days.map(() => null)).map(seconds),
      seconds((totals.times || {})[name])]),
    followUps: rows(data && data.follow_ups).map(([name, ...rest]) => [name.replace(/_/g, ' '), ...rest]),
    model: [['Calls', ...(((data && data.model) || {}).calls || []).map(String), String((totals.model || {}).calls || 0)],
      ['Tokens', ...(((data && data.model) || {}).tokens || []).map(String), String((totals.model || {}).tokens || 0)]],
    note: ((data && data.model) || {}).note || '',
    mostly: (data && data.mostly_expected) || [],
  };
}

function table(head, rows) {
  return h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
    h('thead', null, h('tr', null, head.map((name) => h('th', { scope: 'col' }, name)))),
    h('tbody', null, rows.map((cells) => h('tr', null, cells.map((cell, index) => (index === 0
      ? h('th', { scope: 'row' }, cell) : h('td', null, cell))))))));
}

export async function loadTrends() {
  const select = byId('trends-days');
  const data = await get(`/api/trends?days=${encodeURIComponent(select ? select.value : '7')}`);
  const box = byId('trends');
  if (!data.available) {
    fill(box, h('p', { class: 'muted' }, data.why || 'The trends can\u2019t be read.'));
    return;
  }
  const model = trendsModel(data);
  fill(box,
    h('h3', null, 'Flags by rule'), model.flags.length ? table(model.head, model.flags) : h('p', { class: 'muted' }, 'No flag.'),
    model.mostly.length ? h('p', { class: 'notice' }, `Most flags of ${model.mostly.join(', ')} are marked expected: the Policy `
      + 'view suggests their exceptions.') : null,
    model.anomalies.length ? [h('h3', null, 'Anomalies by series'), table(model.head, model.anomalies)] : null,
    h('h3', null, 'How requests ended'), table(model.head, model.ended),
    h('h3', null, 'Times (average)'), table(model.head, model.times),
    model.followUps.length ? [h('h3', null, 'Follow-ups'), table(model.head, model.followUps)] : null,
    h('h3', null, 'Model use'), table(model.head, model.model), h('p', { class: 'muted' }, model.note));
}
