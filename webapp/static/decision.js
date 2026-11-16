// The decision card: what Decision proposes, why, what it costs, how it compares with the other five
// actions, and the operator's choice. Approval goes through an in-page confirmation that names the
// exact action and target; the server then holds the one-use grant.

import { byId, fill, h, show } from './dom.js';
import { FUNCTIONS, actionLabel, humanize, localTime, preconditionLabel, shortFlow, shortId } from './format.js';

const STOPPED = {
  stale_evidence: 'This proposal expired or the lab changed under it, so it no longer applies.',
  model_output_invalid: 'Decision proposed something the checks refused.',
  insufficient_evidence: 'The evidence was not enough for a proposal.',
  unavailable: 'Decision could not run.',
};

function chip(text, tone, expires) {
  const node = byId('decision-chip');
  show(node, Boolean(text));
  fill(node, text || '', expires ? [' · ', countdownSpan(expires)] : null);
  node.className = `chip ${tone || ''}`;
}

// Kept current by the page's once-a-second tick (app.js), without re-rendering the card.
export function countdownSpan(iso, prefix = '') {
  return h('span', { dataset: { countdown: iso, prefix } });
}

function functions(candidate) {
  const affected = (candidate.affected_functions || []).map((item) => `${FUNCTIONS[item.function] || item.function}: ${humanize(item.effect)}`);
  return affected.length ? affected.join('; ') : 'none';
}

function comparisonTable(proposal, act, choosable) {
  const rows = (proposal.observed_comparison.candidates || []).map((item) => h('tr', {
    class: item.action === proposal.action ? 'chosen' : null,
  },
  h('td', null, h('strong', null, actionLabel(item.action)), h('br'), h('small', { class: 'muted mono' }, item.target || 'no target')),
  h('td', { class: item.would_stop_observed_activity ? 'yes' : 'no' },
    item.would_stop_observed_activity ? 'Stops every flow' : (item.stops_flows || []).length ? 'Partly' : 'No'),
  h('td', null, (item.leaves_open || []).length
    ? item.leaves_open.map((label) => h('span', { class: 'flow', title: label }, shortFlow(label))) : '–'),
  h('td', { class: item.preconditions_hold ? 'yes' : 'no' },
    item.preconditions_hold ? 'Yes' : (item.failed_preconditions || []).map(preconditionLabel).join('; ')),
  h('td', null, functions(item)),
  h('td', null, choosable(item) ? h('button', { type: 'button', class: 'ghost', onclick: () => act.choose(proposal, item) }, 'Choose') : '')));
  return h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
    h('thead', null, h('tr', null, ['Action', 'Stops the activity', 'Leaves open', 'Eligible now', 'Business cost', '']
      .map((name) => h('th', { scope: 'col' }, name)))),
    h('tbody', null, rows)));
}

function autonomyNotice(autonomy) {
  if (!autonomy) return null;
  if (autonomy.authorized) {
    return h('div', { class: 'notice ok' }, `Authorized by policy (bounded autonomy): all ${autonomy.checks.length} checks passed.`,
      h('details', null, h('summary', null, 'The checks'),
        h('ul', { class: 'checks' }, autonomy.checks.map((item) => h('li', { class: item.passed ? 'pass' : 'fail' }, item.detail)))));
  }
  return h('div', { class: 'notice' }, `Autonomy declined: ${autonomy.reason}.`,
    h('details', null, h('summary', null, 'Every check'),
      h('ul', { class: 'checks' }, (autonomy.checks || []).map((item) => h('li', { class: item.passed ? 'pass' : 'fail' }, item.detail)))));
}

function monitorView(report) {
  if (!report) return null;
  return h('div', null, h('h3', null, "Monitor's assessment"),
    h('p', null, h('span', { class: 'chip' }, humanize(report.risk_level)), ' ', h('span', { class: 'muted' }, `${report.confidence} confidence`)),
    h('p', null, report.assessment),
    (report.observations || []).length ? h('details', null, h('summary', null, 'Observations'),
      h('ul', null, report.observations.map((line) => h('li', null, line)))) : null);
}

export function renderDecision(overview, act) {
  const decision = overview.decision || {};
  const proposal = decision.proposal;
  const report = overview.analysis && overview.analysis.monitor && overview.analysis.monitor.report;
  const body = byId('decision-body');
  if (decision.status === 'running') {
    chip('Deciding', 'info');
    fill(body, h('p', null, 'Decision is comparing all six actions on the captured evidence…'), monitorView(report));
    return;
  }
  if (!proposal) {
    chip(STOPPED[decision.status] ? humanize(decision.status) : null, decision.status === 'stale_evidence' ? 'warn' : 'bad');
    const text = STOPPED[decision.status] || (decision.status === 'idle' ? 'No proposal. The watch analyzes flagged activity when it settles.' : decision.message);
    fill(body, h('p', { class: 'muted' }, text || 'No proposal yet.'),
      decision.status === 'stale_evidence' && decision.stale_awaiting
        ? h('p', { class: 'notice warn' }, 'It was waiting for your answer. The agent analyzes the run again if the lab changed under it.') : null,
      decision.message && STOPPED[decision.status] ? h('p', { class: 'muted' }, decision.message) : null);
    return;
  }
  const awaiting = decision.status === 'completed' && proposal.approval_required === true && !decision.operator_choice;
  const monitoring = proposal.action === 'continue_monitoring';
  const candidate = (proposal.observed_comparison.candidates || []).find((item) => item.action === proposal.action) || {};
  if (decision.operator_choice === 'policy') chip('Authorized by policy', 'ok');
  else if (decision.operator_choice === 'approve') chip(monitoring ? 'Acknowledged' : 'Approved', 'ok');
  else if (decision.operator_choice === 'reject') chip('Rejected', 'bad');
  else if (awaiting) chip('Waiting for you', 'warn', proposal.expires_at);
  else chip(monitoring ? 'Monitoring' : humanize(decision.status), null);
  const eligible = (item) => item.action !== proposal.action && item.action !== 'continue_monitoring' && item.preconditions_hold
    && item.executable && decision.status === 'completed' && !decision.operator_choice;
  const others = (proposal.observed_comparison.candidates || []).filter(eligible);
  fill(body,
    h('p', { class: 'lead' }, actionLabel(proposal.action)),
    proposal.target ? h('p', { class: 'target' }, 'Exact target ', h('code', null, proposal.target)) : null,
    proposal.selected_by === 'application' ? h('p', { class: 'notice' }, "No model call: Monitor found routine activity and the application's checks agree.") : null,
    proposal.selected_by === 'operator' ? h('p', { class: 'notice' }, 'You chose this from the checked comparison.') : null,
    proposal.agent_note ? h('p', { class: proposal.after_rejection === 'resuggested' ? 'notice warn' : 'notice' }, proposal.agent_note) : null,
    autonomyNotice(monitoring ? null : decision.autonomy),
    proposal.plan_next ? h('p', { class: 'notice info' }, `Step 1 of 2. Once this is verified, the agent analyzes the run again from fresh evidence and proposes ${actionLabel(proposal.plan_next)}: only the isolation stops every flow, and rule C12 allows it only after order intake has moved.`) : null,
    (proposal.less_disruptive_eligible || []).length ? h('p', { class: 'notice warn' },
      `A less disruptive option would also stop the activity: ${proposal.less_disruptive_eligible.map(actionLabel).join(', ')}.`) : null,
    h('h3', null, 'Why'), h('p', null, proposal.reason),
    h('h3', null, 'Impact'), h('p', null, proposal.mission_impact),
    monitoring ? null : h('p', { class: 'muted' }, `Business cost: ${functions(candidate)}.`),
    monitorView(report),
    h('h3', null, 'Compared with the other five'), comparisonTable(proposal, act, eligible),
    h('h3', null, 'Cited events'),
    h('p', { class: 'cites' }, (proposal.event_ids || []).map((id) => h('button', { type: 'button', class: 'link', onclick: () => act.showEvents([id]) }, shortId(id)))),
    h('dl', { class: 'facts' },
      h('dt', null, 'Proposal'), h('dd', { class: 'mono' }, proposal.proposal_id),
      h('dt', null, 'Expires'), h('dd', null, localTime(proposal.expires_at), awaiting ? [' ', countdownSpan(proposal.expires_at, 'in ')] : null),
      h('dt', null, 'Policy'), h('dd', null, `${proposal.policy_version}`)),
    awaiting && !monitoring ? h('div', { class: 'actions' },
      h('button', { type: 'button', id: 'decision-approve', onclick: () => act.approve(proposal) }, `Approve and execute: ${actionLabel(proposal.action)}`),
      h('button', { type: 'button', class: 'ghost', id: 'decision-reject', onclick: () => act.reject(proposal) }, 'Reject')) : null,
    others.length ? h('div', null, h('h3', null, 'Other eligible options'),
      h('div', { class: 'options' }, others.map((item) => h('button', { type: 'button', onclick: () => act.choose(proposal, item) },
        `${actionLabel(item.action)}${item.would_stop_observed_activity ? '' : ' (partial)'}`)))) : null,
    decision.approval_request && decision.approval_request.status === 'pending' && awaiting
      ? h('p', { class: 'muted' }, 'The approval request is also open through MCP.') : null);
}

export function approvalBody(proposal) {
  return [h('p', null, 'The Executor will apply exactly this control to the lab, then verify it with fresh probes:'),
    h('p', { class: 'lead' }, actionLabel(proposal.action)),
    h('p', null, 'Target ', h('code', null, proposal.target)),
    h('p', { class: 'muted' }, proposal.mission_impact),
    h('p', { class: 'muted' }, 'A one-use grant for this exact proposal is held by the server. You can undo it later; the undo needs your approval too.')];
}
