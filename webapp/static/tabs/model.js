// Model use: today's calls and tokens against the system's daily budget (FINAL-02), the current analysis's own cap,
// the calls of the last hour against the hourly cap at which the watch starts no analysis (D64), and the automatic
// actions' budget.

import { get } from '../api.js';
import { byId, fill, h } from '../dom.js';
import { actionLabel, humanize, localTime } from '../format.js';

function meter(used, limit) {
  const ratio = limit ? Math.min(1, used / limit) : 0;
  // A meter's width comes from a class step, never a style attribute (the CSP forbids them).
  return h('progress', { class: ratio >= 1 ? 'meter-bar full' : 'meter-bar', max: limit || 1, value: Math.min(used, limit || 1) });
}

// Pure: the last hour's calls in words, with the cap when the instance has one.
export function hourly(recent) {
  const calls = `${recent.used} model call(s) in the last ${recent.window_minutes} minutes`;
  return recent.cap
    ? `${calls}, of ${recent.cap} an hour: at ${recent.cap} the watch starts no analysis or follow-up until calls age out.`
    : `${calls}.`;
}

// Pure (FINAL-02): today's model use against the system's daily budget, in the words `status` and `usage` print;
// once it is spent, when it frees and the settings that raise it.
export function daily(today) {
  if (!today) return '';
  if (today.known === false) return 'Today’s model use can’t be read from the store: no model is called until it can.';
  const used = `${today.calls} of ${today.call_limit} calls and ${today.tokens} of ${today.token_limit} tokens today (UTC)`;
  return today.spent
    ? `${used}. Spent: no model is called until 00:00 UTC, by the watch or by you; ${today.settings} raise it.`
    : `${used}. Once it is spent, no model is called until 00:00 UTC.`;
}

export async function loadModelUse() {
  const data = await get('/api/model-use');
  const usage = data.analysis.usage;
  const recent = data.last_hour;
  const autonomy = data.autonomy;
  const today = data.today;
  fill(byId('model-use'), h('div', { class: 'cards' },
    today ? h('div', { class: 'card' }, h('h3', null, 'Today'),
      h('p', { class: today.spent ? 'notice warn' : null }, daily(today)),
      today.known === false ? null : meter(today.calls, today.call_limit),
      today.known === false ? null : meter(today.tokens, today.token_limit)) : null,
    h('div', { class: 'card' }, h('h3', null, 'This analysis'),
      usage ? [h('p', null, `${usage.calls} of ${usage.call_limit} model calls · ${usage.tokens} of ${usage.token_limit} tokens`
        + (usage.cached_tokens ? ` · ${usage.cached_tokens} input tokens from the prompt cache` : '')),
        meter(usage.calls, usage.call_limit),
        h('p', { class: 'muted' }, `Investigation ${data.analysis.investigation_rounds} round(s), Response ${data.analysis.response_rounds} round(s)`
          + (data.analysis.model ? ` · ${data.analysis.model}` : ''))]
        : h('p', { class: 'muted' }, 'No analysis has run since the server started.')),
    h('div', { class: 'card' }, h('h3', null, 'Last hour'),
      h('p', null, hourly(recent)),
      recent.cap ? meter(recent.used, recent.cap) : null,
      recent.entries.length ? h('ul', { class: 'checks' }, recent.entries.slice(-10).reverse().map((entry) =>
        h('li', null, `${localTime(entry.at)}: ${entry.calls} call(s)`))) : h('p', { class: 'muted' }, 'None.')),
    h('div', { class: 'card' }, h('h3', null, 'Bounded autonomy'),
      h('p', null, autonomy.on ? `On for ${(autonomy.eligible_actions || []).map(actionLabel).join(', ') || 'nothing'}` : 'Off'),
      h('p', null, `${autonomy.used} of ${autonomy.limit} in ${Math.round(autonomy.window_seconds / 60)} minutes · cooldown ${autonomy.cooldown_seconds} s`
        + (autonomy.review_due ? ` · policy review due ${autonomy.review_due}` : '')),
      autonomy.ledger.length ? h('ul', { class: 'checks' }, autonomy.ledger.slice(-10).reverse().map((entry) =>
        h('li', null, `${localTime(entry.at)}: ${actionLabel(entry.action)} ${humanize(entry.outcome).toLowerCase()} (${entry.proposal_id})`)))
        : h('p', { class: 'muted' }, 'Nothing authorized by policy today.'))));
}
