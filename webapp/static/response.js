// The proposal: what the Response agent proposes, why and what it costs, Investigation's assessment, the comparison
// with every other option and the cited events. A proposal that waits for you is one card under Your turn (DASH-10),
// whose Details fold holds all of it; the incident's Decision shows what was decided otherwise. Approval goes through
// an in-page confirmation that names the exact action and target; the server then holds the one-use grant.

import { decidingWords } from './inbox.js';
import { byId, fill, h, show } from './dom.js';
import { FUNCTIONS, actionLabel, humanize, isPermanent, localTime, preconditionLabel, shortFlow, shortId } from './format.js';

const STOPPED = {
  stale_evidence: 'This proposal expired, or the system changed under it, so it no longer applies.',
  model_output_invalid: 'The Response agent proposed something the checks refused, so nothing is proposed.',
  insufficient_evidence: 'The evidence was not enough for a proposal.',
  unavailable: 'The Response agent could not run.',
};

function chip(text, tone, expires) {
  const node = byId('response-chip');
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

// S4 (pure): what the flow review says of one option, the flows it may cut besides the activity it
// targets that neither the reviewed baseline nor a pinned map covers; null when there are none.
export function unreviewed(proposal, action) {
  const option = (((proposal || {}).flow_review || {}).options || {})[action];
  return option && (option.flows || []).length ? option : null;
}

// D45 (pure): what a long run's evidence leaves out, as the card says it; null when the window is whole.
export function evidenceNotice(proposal) {
  const short = windowNotice(proposal);
  const held = heldNotice(proposal);
  return held && short ? `${held} ${short}` : held || short;
}

// Z5b (pure): the window the analysis compared, when the operator set a shorter one than an hour; else null.
export function windowNotice(proposal) {
  const minutes = Math.round((Date.parse((proposal || {}).window_end) - Date.parse((proposal || {}).window_start)) / 60000);
  return minutes > 0 && minutes < 60 ? `It compared the last ${minutes} minutes of the run.` : null;
}

function heldNotice(proposal) {
  const held = ((proposal || {}).observed_comparison || {}).history;
  if (held === 'part_window') {
    return "The system no longer holds this window's oldest events, so earlier activity in it could not be compared. A control needs your approval.";
  }
  return held === 'incomplete' ? 'The event history is incomplete, so no control is eligible.' : null;
}

// Z5f (pure): what the comparison leaves out as already answered; null when nothing is.
export function answeredNotice(proposal) {
  const answered = ((proposal || {}).observed_comparison || {}).answered || [];
  return answered.length ? `Already answered, so left out: ${answered.map((item) => `${item.unit} (${actionLabel(item.action)})`).join('; ')}. Its follow-up found it contained, and nothing has flagged it since.` : null;
}

// U2 (pure): what the decision history says of one option of the comparison; null when it has nothing.
export function past(proposal, action) {
  return (((proposal || {}).precedents || {}).options || []).find((item) => item.action === action) || null;
}

// U3 (pure): the options as listed, a cautioned one after the others; the disruption ranks stay the comparison's.
export function listed(proposal) {
  const order = ((proposal || {}).precedents || {}).order || [];
  const place = (item) => { const at = order.indexOf(item.action); return at < 0 ? order.length : at; };
  const found = (((proposal || {}).observed_comparison || {}).candidates || []).slice();
  return order.length ? found.sort((one, other) => place(one) - place(other)) : found;
}

// OPT-1 (pure): an option's kind, as the comparison names it; an older proposal's option is a control unless it is
// monitoring.
const KINDS = { observe: 'Observe', control: 'Control', repair: 'Repair', escalate: 'Escalate' };
export function kindOf(item) {
  const found = (item || {}).category;
  if (KINDS[found]) return found;
  return (item || {}).action === 'continue_monitoring' ? 'observe' : 'control';
}

// OPT-1 (pure): whether an option changes nothing in the system (observe or escalate): no gate, no grant, no approval.
export function changesNothing(item) {
  return ['observe', 'escalate'].includes(kindOf(item));
}

// OPT-1, OPT-4 (pure): an option's kind and, where the system declares one, its scope, as one line.
export function kindLine(item) {
  return KINDS[kindOf(item)] + ((item || {}).scope ? ` · ${item.scope}` : '');
}

// Z1a (pure): the targets an option may be chosen for, the proposal's own left out; one with an exact target has one.
export function choices(item, proposal) {
  const named = (item.targets || []).length ? item.targets : [item.target];
  return named.filter((target) => item.action !== proposal.action || target !== proposal.target).slice(0, 6);
}

// T4, T8 (pure): what an option counters, from the countermeasures beside the comparison.
export function counters(proposal, action) {
  const option = ((((proposal || {}).techniques || {}).options) || {})[action];
  if (!option) return null;
  const parts = [];
  if ((option.counters || []).length) parts.push(`counters ${option.counters.join(', ')}`);
  if ((option.in_part || []).length) parts.push(`in part ${option.in_part.join(', ')}`);
  if ((option.leaves_open || []).length) parts.push(`leaves open ${option.leaves_open.join(', ')}`);
  return parts.length ? parts.join('; ') : null;
}

// T8 (pure): the techniques seen, each with what says so.
export function techniquesSeen(proposal) {
  return (((proposal || {}).techniques || {}).techniques || []).map((item) =>
    `${item.id} ${item.name} (${item.basis === 'hypothesis' ? 'hypothesis' : (item.from || []).join(', ')})`);
}

function techniquesNotice(proposal) {
  const view = proposal.techniques;
  if (!view || !(view.techniques || []).length) return null;
  const mine = counters(proposal, proposal.action);
  const plans = (view.plans || []).filter((plan) => plan.plan_id !== proposal.derived_plan);
  return h('div', { class: 'notice info' },
    h('p', null, 'Consistent with: ', techniquesSeen(proposal).join('; '), '.'),
    proposal.derived_plan ? h('p', null, `This plan is ${proposal.derived_plan}, which trusted code worked out from D3FEND; the Response agent proposed it.`) : null,
    mine && (proposal.steps || []).length <= 1 ? h('p', null, `This option ${mine}.`) : null,
    plans.length ? h('details', null, h('summary', null, `Plans trusted code worked out (${plans.length})`),
      h('ul', null, plans.map((plan) => h('li', null, `${plan.plan_id}: `,
        plan.steps.map((step) => `${actionLabel(step.operation)} ${step.target}`).join(', then '),
        ` — counters ${(plan.counters || []).join(', ') || 'nothing in full'}. ${plan.why}`)))) : null,
    (view.missing || []).length ? h('details', null, h('summary', null, 'Not offered by this system'),
      h('ul', null, view.missing.map((item) => h('li', null, `${item.technique} ${item.name}: `,
        item.countermeasures.map((entry) => `${entry.id} ${entry.name}`).join(', '))))) : null,
    h('p', { class: 'muted' }, 'A technique is evidence to weigh, never proof. A plan is a suggestion: you approve it the first time.'));
}

function comparisonTable(proposal, act, choosable) {
  const rows = listed(proposal).map((item) => h('tr', {
    class: item.action === proposal.action ? 'chosen' : null,
  },
  h('td', null, h('strong', null, actionLabel(item.action)), ' ', h('span', { class: `chip kind-${kindOf(item)}` }, kindLine(item)),
    h('br'), h('small', { class: 'muted mono' }, item.target || 'no target'),
    unreviewed(proposal, item.action) ? [h('br'), h('small', { class: 'caution', title: unreviewed(proposal, item.action).flows.join('; ') },
      'May interrupt an unreviewed flow')] : null,
    past(proposal, item.action) ? [h('br'), h('small', { class: past(proposal, item.action).caution ? 'caution' : 'muted' },
      `Before: ${past(proposal, item.action).summary}`)] : null),
  h('td', { class: item.would_stop_observed_activity ? 'yes' : 'no' },
    item.would_stop_observed_activity ? 'Stops every flow' : (item.stops_flows || []).length ? 'Partly' : 'No'),
  h('td', null, (item.leaves_open || []).length
    ? item.leaves_open.map((label) => h('span', { class: 'flow', title: label }, shortFlow(label))) : '–'),
  h('td', { class: item.preconditions_hold ? 'yes' : 'no' },
    item.preconditions_hold ? 'Yes' : (item.failed_preconditions || []).map(preconditionLabel).join('; ')),
  h('td', null, functions(item)),
  h('td', { class: 'mono' }, counters(proposal, item.action) || '–'),
  h('td', null, choosable(item) ? choices(item, proposal).map((target) => h('button', { type: 'button', class: 'ghost',
    onclick: () => act.choose(proposal, { ...item, target }) }, (item.targets || []).length > 1 ? `Choose ${target}` : 'Choose')) : '')));
  return h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
    h('thead', null, h('tr', null, ['Action', 'Stops the activity', 'Leaves open', 'Eligible now', 'Business cost', 'Techniques', '']
      .map((name) => h('th', { scope: 'col' }, name)))),
    h('tbody', null, rows)));
}

// Q11 (pure): the policy gate's outcome for the proposal's action request, as the card says it.
export function gateNotice(gate) {
  if (!gate || !gate.outcome) return null;
  const words = {
    automatic: "Within the policy's automatic limits.",
    approval: 'Needs your approval under the policy.',
    denied: 'Denied by the policy gate: nothing was sent.',
    recommendation: 'Saved as a recommendation for review: no connector here can do it, so nothing was sent.',
  };
  const tone = { automatic: 'ok', approval: '', denied: 'bad', recommendation: 'info' }[gate.outcome] || '';
  return h('div', { class: `notice ${tone}` }, words[gate.outcome] || humanize(gate.outcome),
    (gate.reasons || []).length ? h('ul', { class: 'checks' }, gate.reasons.map((line) => h('li', null, line))) : null);
}

function autonomyNotice(autonomy, awaiting) {
  if (!autonomy) return null;
  if (autonomy.authorized) {
    return h('div', { class: 'notice ok' }, 'Authorized automatically, by policy.',
      h('details', null, h('summary', null, 'Authorization checks'),
        h('ul', { class: 'checks' }, autonomy.checks.map((item) => h('li', { class: item.passed ? 'pass' : 'fail' }, item.detail)))));
  }
  return h('div', { class: 'notice' }, awaiting ? 'This proposal needs your approval.'
    : 'This did not run automatically.',
    h('details', null, h('summary', null, 'Why it did not run automatically'), h('p', null, humanize(autonomy.reason)),
      h('ul', { class: 'checks' }, (autonomy.checks || []).map((item) => h('li', { class: item.passed ? 'pass' : 'fail' }, item.detail)))));
}

// U2: what came of this option before, in the server's words, and the closest past decisions.
function pastNotice(lines, proposal, act) {
  const closest = ((proposal.precedents || {}).closest) || [];
  if (!(lines || []).length && !closest.length) return null;
  const caution = past(proposal, proposal.action);
  return h('div', { class: caution && caution.caution ? 'notice warn' : 'notice' },
    (lines || []).map((line) => h('p', null, line)),
    closest.length ? h('details', null, h('summary', null, `Similar decisions (${closest.length})`),
      h('ul', null, closest.map((item) => h('li', null,
        h('button', { type: 'button', class: 'link', onclick: () => act.showDecision(item.decision_id) }, item.decision_id),
        ` ${localTime(item.at)}: ${actionLabel(item.action)} ${item.target || ''}, ${item.result}`)))) : null,
    h('p', { class: 'muted' }, 'Past decisions are records to weigh, never an approval.'));
}

// The events a fact or an explanation rests on, each a link to the Evidence tab.
function cited(ids, act) {
  return (ids || []).length ? [' ', h('span', { class: 'cites' }, ids.map((id) => h('button', { type: 'button', class: 'link',
    onclick: () => act.showEvents([id]) }, shortId(id))))] : null;
}

// SKILL-2: a report's facts, each with its events, and the routine and concerning explanations it weighed. An
// older report has only its observations.
function investigationView(report, act) {
  if (!report) return null;
  const facts = report.facts || null;
  const explanations = report.explanations || [];
  const weighed = ['routine', 'concerning'].map((kind) => [kind, explanations.filter((item) => item.kind === kind)]);
  return h('div', null, h('h4', null, "Investigation's assessment"),
    h('p', null, h('span', { class: 'chip' }, humanize(report.risk_level)), ' ', h('span', { class: 'muted' }, `${report.confidence} confidence`)),
    h('p', null, report.assessment),
    facts ? (facts.length ? h('details', null, h('summary', null, `Facts (${facts.length})`),
      h('ul', null, facts.map((item) => h('li', null, item.text, cited(item.event_ids, act))))) : null)
      : (report.observations || []).length ? h('details', null, h('summary', null, 'Observations'),
        h('ul', null, report.observations.map((line) => h('li', null, line)))) : null,
    explanations.length ? h('details', null, h('summary', null, 'Explanations weighed'),
      weighed.map(([kind, items]) => items.length ? [h('p', { class: 'muted' }, humanize(kind)),
        h('ul', null, items.map((item) => h('li', null, item.text, cited(item.event_ids, act))))] : null)) : null,
    (report.missing_evidence || []).length ? h('details', null, h('summary', null, "What it couldn't see"),
      h('ul', null, report.missing_evidence.map((line) => h('li', null, line)))) : null);
}

// SKILL-3: what the pick stops, with its events, what it leaves open and why; why not each other option; and what
// is unsure, with what would settle it. An older proposal has only its reason.
function whyView(proposal, act) {
  const rationale = proposal.rationale;
  if (!rationale) return h('p', null, proposal.reason);
  const others = proposal.other_options || [];
  const questions = proposal.open_questions || [];
  return [h('p', null, h('strong', null, 'Stops: '), rationale.stops, cited(rationale.stops_event_ids, act)),
    rationale.leaves_open ? h('p', null, h('strong', null, 'Leaves open: '), rationale.leaves_open) : null,
    h('p', null, rationale.why_this_option),
    others.length ? h('details', null, h('summary', null, `Why not the others (${others.length})`),
      h('ul', null, others.map((item) => h('li', null, h('strong', null, actionLabel(item.action)),
        ` would stop: ${item.would_stop} Not picked: ${item.why_not}`)))) : null,
    questions.length ? h('details', null, h('summary', null, `Open questions (${questions.length})`),
      h('ul', null, questions.map((item) => h('li', null, item.question,
        item.settled_by ? h('span', { class: 'muted' }, ` Settled by: ${item.settled_by}`) : null)))) : null];
}

function waitsForYou(response, proposal) {
  return response.status === 'completed' && proposal.approval_required === true && !response.operator_choice;
}

function targetLine(proposal) {
  return proposal.target ? h('p', { class: 'target' }, 'Target ', h('code', null, proposal.target),
    Object.keys(proposal.parameters || {}).length ? [' · ', Object.entries(proposal.parameters).map(([name, value]) => `${humanize(name)} ${value}`).join(', ')] : null,
    proposal.duration_seconds ? [' · for ', `${Math.round(proposal.duration_seconds / 60)} min`] : null) : null;
}

// What a proposal's card says before its Details: what it stops and what it costs, in a line each.
export function cardSummary(overview) {
  const proposal = (overview.response || {}).proposal;
  if (!proposal) return [];
  const candidate = ((proposal.observed_comparison || {}).candidates || []).find((item) => item.action === proposal.action) || {};
  const rationale = proposal.rationale || {};
  return [rationale.stops ? h('p', null, h('strong', null, 'Stops: '), rationale.stops) : null,
    rationale.leaves_open ? h('p', null, h('strong', null, 'Leaves open: '), rationale.leaves_open) : null,
    h('p', null, h('strong', null, 'Business cost: '), functions(candidate))];
}

// Everything about the proposal: the gate's answer, a plan's steps, the notes, why, its impact, and the evidence with
// every option (each one choosable while it waits).
export function proposalDetails(overview, act) {
  const response = overview.response || {};
  const proposal = response.proposal;
  if (!proposal) return [];
  const report = overview.analysis && overview.analysis.investigation && overview.analysis.investigation.report;
  const awaiting = waitsForYou(response, proposal);
  const monitoring = changesNothing(proposal);
  const candidate = (proposal.observed_comparison.candidates || []).find((item) => item.action === proposal.action) || {};
  const eligible = (item) => choices(item, proposal).length > 0 && !changesNothing(item) && item.preconditions_hold
    && item.executable && response.status === 'completed' && !response.operator_choice;
  return [
    h('p', { class: 'muted' }, h('span', { class: `chip kind-${kindOf(proposal)}` }, kindLine({ ...candidate, ...proposal })), ' ',
      changesNothing(proposal) ? 'Changes nothing in the system.' : kindOf(proposal) === 'repair'
        ? 'Brings a failed service back; it has no undo.' : 'Changes the system; it has an undo unless marked otherwise.'),
    monitoring ? null : gateNotice(proposal.gate),
    (proposal.steps || []).length > 1 ? h('div', { class: 'notice info' },
      proposal.option === 'own' ? (proposal.derived_plan
        ? 'A plan trusted code worked out from D3FEND, proposed by the Response agent: each step is proposed again from fresh evidence, and needs your approval.'
        : 'A plan the Response agent made itself: each step is proposed again from fresh evidence, and needs your approval.')
        : `A saved plan (${proposal.option_name || 'listed'}): each step is proposed again from fresh evidence.`,
      h('ol', null, proposal.steps.map((step, index) => h('li', { class: proposal.step === index + 1 || (!proposal.step && index === 0) ? 'chosen' : null },
        `${actionLabel(step.operation)} ${step.target}`,
        step.when === 'after' ? ' — after the step before is verified' : step.when === 'if_continues' ? ` — only if the activity goes on within ${step.within_seconds} s` : '')))) : null,
    (proposal.recommendations || []).length ? h('div', { class: 'notice' }, 'Recommended for a person (no connector here can do these):',
      h('ul', null, proposal.recommendations.map((item) => h('li', null, `${item.operation} ${item.target}: ${item.why}`,
        item.d3fend ? ` (D3FEND ${item.d3fend})` : '')))) : null,
    techniquesNotice(proposal),
    proposal.selected_by === 'application' && monitoring ? h('p', { class: 'notice' }, "No model call: the Investigation agent found routine activity, and trusted code's checks agree.") : null,
    proposal.selected_by === 'operator' ? h('p', { class: 'notice' }, 'You chose this from the comparison.') : null,
    proposal.agent_note ? h('p', { class: proposal.after_rejection === 'resuggested' ? 'notice warn' : 'notice' }, proposal.agent_note) : null,
    autonomyNotice(monitoring ? null : response.autonomy, awaiting),
    evidenceNotice(proposal) ? h('p', { class: 'notice warn' }, evidenceNotice(proposal)) : null,
    pastNotice(response.past, proposal, act),
    answeredNotice(proposal) ? h('p', { class: 'notice' }, answeredNotice(proposal)) : null,
    !monitoring && unreviewed(proposal, proposal.action) ? h('p', { class: 'notice warn' }, unreviewed(proposal, proposal.action).note) : null,
    proposal.plan_next ? h('p', { class: 'notice info' }, `Step 1 of 2. Once this is verified, Bounded Response analyzes again and proposes ${actionLabel(proposal.plan_next)}, which the system's own rules allow only after this step.`) : null,
    (proposal.less_disruptive_eligible || []).length ? h('p', { class: 'notice warn' },
      `A less disruptive option would also stop the activity: ${proposal.less_disruptive_eligible.map(actionLabel).join(', ')}.`) : null,
    h('h4', null, 'Why'), whyView(proposal, act),
    h('h4', null, 'Impact'), h('p', null, proposal.mission_impact),
    monitoring ? null : h('p', { class: 'muted' }, `Business cost: ${functions(candidate)}.`),
    h('details', { class: 'more' }, h('summary', null, 'Evidence and all options'),
      investigationView(report, act),
      h('h4', null, 'All options'), comparisonTable(proposal, act, eligible),
      h('h4', null, 'Cited events'),
      h('p', { class: 'cites' }, (proposal.event_ids || []).map((id) => h('button', { type: 'button', class: 'link', onclick: () => act.showEvents([id]) }, shortId(id)))),
      h('dl', { class: 'facts' },
        h('dt', null, 'Proposal'), h('dd', { class: 'mono' }, proposal.proposal_id),
        h('dt', null, 'Expires'), h('dd', null, localTime(proposal.expires_at)),
        h('dt', null, 'Policy'), h('dd', null, `${proposal.policy_version}`))),
    response.approval_request && response.approval_request.status === 'pending' && awaiting
      ? h('p', { class: 'muted' }, 'The approval request is also open through MCP.') : null,
  ];
}

// The incident's Decision: what the Response agent is doing or decided. Shown only when there is one; a proposal that
// waits for you points to its card under Your turn, which holds its details.
export function renderResponse(overview, act) {
  const response = overview.response || {};
  const proposal = response.proposal;
  const report = overview.analysis && overview.analysis.investigation && overview.analysis.investigation.report;
  const body = byId('response-body');
  const block = byId('response-panel');
  if (response.status === 'running') {
    show(block, true);
    chip('Deciding', 'info');
    fill(body, h('p', null, 'The Response agent is comparing the options…'), investigationView(report, act));
    return;
  }
  if (!proposal) {
    const stopped = STOPPED[response.status];
    show(block, Boolean(stopped));
    chip(stopped ? humanize(response.status) : null, response.status === 'stale_evidence' ? 'warn' : 'bad');
    fill(body, h('p', { class: 'muted' }, stopped || ''),
      response.status === 'stale_evidence' && response.stale_awaiting
        ? h('p', { class: 'notice warn' }, 'It was waiting for your answer. Bounded Response analyzes the run again if the system changed under it.') : null,
      response.message && stopped ? h('p', { class: 'muted' }, response.message) : null);
    return;
  }
  show(block, true);
  const awaiting = waitsForYou(response, proposal);
  const monitoring = proposal.action === 'continue_monitoring';
  if (response.operator_choice === 'policy') chip('Approved by policy', 'ok');
  else if (response.operator_choice === 'approve') chip(monitoring ? 'Acknowledged' : 'Approved', 'ok');
  else if (response.operator_choice === 'reject') chip('Rejected', 'bad');
  else if (response.operator_choice === 'observe') chip('You chose a choice that changes nothing', 'ok');
  else if (awaiting) chip('Waiting for you', 'warn', proposal.expires_at);
  else if (response.status === 'denied') chip('Denied', 'bad');
  else if (response.status === 'recommended') chip('Recommendation', 'info');
  else chip(monitoring ? 'Monitoring' : humanize(response.status), null);
  if (awaiting && !monitoring) {
    fill(body, h('p', null, h('strong', null, actionLabel(proposal.action)), proposal.target ? ` · ${proposal.target}` : '',
      ': it waits for you under ', h('a', { href: '#your-turn-panel' }, 'Needs your decision'),
      response.deciding ? `, once it can be answered. ${decidingWords(response.deciding)}` : ', where its card shows why and every option.'));
    return;
  }
  fill(body, h('p', { class: 'lead' }, actionLabel(proposal.action)), targetLine(proposal),
    h('details', { class: 'more' }, h('summary', null, 'Details: why, what it costs, every option'),
      proposalDetails(overview, act)));
}

export function approvalBody(proposal) {
  return [h('p', null, 'Apply this control to the system, then check that it took effect and the mission still holds:'),
    h('p', { class: 'lead' }, actionLabel(proposal.action)),
    h('p', null, 'Target ', h('code', null, proposal.target)),
    h('p', { class: 'muted' }, proposal.mission_impact),
    isPermanent(proposal.action)
      ? h('p', { class: 'notice perm' }, 'This approval applies only to this action and target. This change has no undo: once applied, it stays.')
      : h('p', { class: 'muted' }, 'This approval applies only to this action and target. You can request an undo later; it also needs your approval.')];
}
