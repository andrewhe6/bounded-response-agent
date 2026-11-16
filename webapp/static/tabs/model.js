// Model use: the current analysis's own budget, the watch's hourly ledger, and bounded autonomy's.

import { get } from '../api.js';
import { byId, fill, h } from '../dom.js';
import { actionLabel, humanize, localTime } from '../format.js';

function meter(used, limit) {
  const ratio = limit ? Math.min(1, used / limit) : 0;
  // A meter's width comes from a class step, never a style attribute (the CSP forbids them).
  return h('progress', { class: ratio >= 1 ? 'meter-bar full' : 'meter-bar', max: limit || 1, value: Math.min(used, limit || 1) });
}

export async function loadModelUse() {
  const data = await get('/api/model-use');
  const usage = data.analysis.usage;
  const hourly = data.hourly;
  const autonomy = data.autonomy;
  fill(byId('model-use'), h('div', { class: 'cards' },
    h('div', { class: 'card' }, h('h3', null, 'This analysis'),
      usage ? [h('p', null, `${usage.calls} of ${usage.call_limit} model calls · ${usage.tokens} of ${usage.token_limit} tokens`),
        meter(usage.calls, usage.call_limit),
        h('p', { class: 'muted' }, `Monitor ${data.analysis.monitor_rounds} round(s), Decision ${data.analysis.decision_rounds} round(s)`
          + (data.analysis.model ? ` · ${data.analysis.model}` : ''))]
        : h('p', { class: 'muted' }, 'No analysis has run since the server started.')),
    h('div', { class: 'card' }, h('h3', null, 'Automatic analyses this hour'),
      h('p', null, `${hourly.used} of ${hourly.limit} model calls in ${hourly.window_minutes} minutes; one analysis may need ${hourly.per_analysis}.`),
      meter(hourly.used, hourly.limit),
      hourly.entries.length ? h('ul', { class: 'checks' }, hourly.entries.slice(-10).reverse().map((entry) =>
        h('li', null, `${localTime(entry.at)}: ${entry.calls} call(s)`))) : h('p', { class: 'muted' }, 'None in this window.')),
    h('div', { class: 'card' }, h('h3', null, 'Bounded autonomy'),
      h('p', null, autonomy.on ? `On for ${(autonomy.eligible_actions || []).map(actionLabel).join(', ') || 'nothing'}` : 'Off'),
      h('p', null, `${autonomy.used} of ${autonomy.limit} in ${Math.round(autonomy.window_seconds / 60)} minutes · cooldown ${autonomy.cooldown_seconds} s`
        + (autonomy.review_due ? ` · policy review due ${autonomy.review_due}` : '')),
      autonomy.ledger.length ? h('ul', { class: 'checks' }, autonomy.ledger.slice(-10).reverse().map((entry) =>
        h('li', null, `${localTime(entry.at)}: ${actionLabel(entry.action)} ${humanize(entry.outcome).toLowerCase()} (${entry.proposal_id})`)))
        : h('p', { class: 'muted' }, 'Nothing authorized by policy today.'))));
}
