// The incident pipeline: Flagged → Analyzed → Proposed → Approved (by you or by policy) → Applying →
// Verified or Rolled back → Undo offered → Undone, each with the time it was reached, and one line
// that says what happens next.

import { byId, fill, h, show } from './dom.js';
import { actionLabel, humanize, localTime, readable, seconds } from './format.js';

export const STEPS = [
  { keys: ['detected'], label: 'Flagged' },
  { keys: ['assessed'], label: 'Analyzed' },
  { keys: ['proposed'], label: 'Proposed' },
  { keys: ['approved', 'authorized'], label: 'Approved', labels: { authorized: 'Approved by policy' } },
  { keys: ['executing'], label: 'Applying' },
  { keys: ['verified', 'rolled_back'], label: 'Verified', labels: { rolled_back: 'Rolled back' } },
  { keys: ['undo_proposed'], label: 'Undo offered' },
  { keys: ['restored'], label: 'Undone' },
];

// DASH-12: what each stage means, in plain words, for its tooltip.
const HINTS = {
  Flagged: 'The Detection agent saw unusual activity. A flag asks for a look; it is never proof.',
  Analyzed: 'The Investigation agent read the evidence and said what it shows.',
  Proposed: 'The Response agent, or trusted code, picked the least disruptive option that stops it.',
  Approved: 'You approved it, or the policy let it run by itself within its limits.',
  Applying: 'The Execution agent is sending exactly that control, once.',
  Verified: 'A fresh read shows the control took effect and the business still works.',
  'Undo offered': 'After a quiet period, Bounded Response offers to undo its own control.',
  Undone: 'The undo or repair brought the system back.',
  'Rolled back': 'The control didn’t hold, or it hurt the business, so it was taken back at once.',
  'Approved by policy': 'The pinned policy let it run without you, within its automatic limits.',
};

// What each last-reached status means for the operator. `wait` is "your turn".
const NEXT = {
  detected: 'Next: once the activity settles, the Investigation agent reads the evidence and the Response agent picks an option.',
  assessed: 'Next: the Response agent picks the least disruptive option.',
  proposed: 'Next: it runs automatically if the mode and the policy allow; otherwise it waits for you.',
  approved: 'Next: the Execution agent applies the control and verifies it.',
  authorized: 'Next: the Execution agent applies the control and verifies it.',
  executing: 'Now: the Execution agent is applying the control and verifying it.',
  verified: 'Done: the control holds and the mission still holds. After a quiet period Bounded Response offers to undo it.',
  rolled_back: 'The control did not hold, so it was rolled back at once. See its Result below.',
  undo_proposed: 'Next: your answer to the undo, under Needs your decision.',
  restored: 'Back to normal.',
};

// Pure: one plain sentence for the operator, from the incident and what the instance is doing.
export function nextStep(incident, activity = {}) {
  if (activity.kind === 'wait') return 'Your turn: approve or reject it under Needs your decision.';
  if (['down', 'off', 'busy'].includes(activity.kind)) return activity.text || 'Check the status above.';
  if (!incident) return 'Nothing needs a response. Bounded Response keeps watching.';
  if (incident.status !== 'open') return `Closed: ${humanize(incident.outcome).toLowerCase()}. Bounded Response keeps watching.`;
  const reached = pipelineSteps(incident).find((step) => step.current);
  return (reached && NEXT[reached.key]) || '';
}

// Pure: the steps of one incident (or none), with what was reached, when, and which is current: the one
// reached last. Stages are reached in order, except when new activity joins an incident whose undo was
// offered: then its control is verified after the offer, and the offer no longer says what comes next.
export function pipelineSteps(incident) {
  const stages = (incident && incident.stages) || {};
  let last = -1;
  let lastAt = -Infinity;
  const steps = STEPS.map((step, index) => {
    const reached = step.keys.find((key) => stages[key]);
    if (reached) {
      const at = Date.parse(stages[reached]);
      if (!(at < lastAt)) {  // a later step, unless its time is earlier than one reached already
        last = index;
        if (!Number.isNaN(at)) lastAt = at;
      }
    }
    return {
      key: reached || step.keys[0],
      label: (reached && step.labels && step.labels[reached]) || step.label,
      at: reached ? stages[reached] : null,
      reached: Boolean(reached),
      failed: reached === 'rolled_back',
    };
  });
  const open = Boolean(incident) && incident.status === 'open';
  steps.forEach((step, index) => {
    step.current = open && index === last;
    step.skipped = !step.reached && index < last;
  });
  return steps;
}

// SPEED-1: which recorded stages (product/timing.py) each step's time adds up, in the loop's order.
const TIMED = {
  detected: ['flagged'], assessed: ['settled', 'investigation'], proposed: ['response', 'gate'],
  approved: ['waited'], authorized: ['automatic'], executing: ['applied'], verified: ['verified'],
  rolled_back: ['verified'], restored: ['applied', 'verified'],
};

// Pure: how long each step took, from the incident's stage times, in words ('' when none was recorded).
export function stepSeconds(incident, key) {
  const totals = (incident && incident.timing_summary && incident.timing_summary.stages) || {};
  const parts = (TIMED[key] || []).filter((stage) => typeof totals[stage] === 'number');
  return parts.length ? seconds(parts.reduce((sum, stage) => sum + totals[stage], 0)) : '';
}

// Pure: the incident's totals in one line: from the first flag to a decision, and to a verified control.
export function timingLine(incident) {
  const summary = (incident && incident.timing_summary) || {};
  const parts = [];
  if (typeof summary.to_decision === 'number') parts.push(`flag to a decision in ${seconds(summary.to_decision)}`);
  if (typeof summary.to_verified === 'number') parts.push(`to a verified control in ${seconds(summary.to_verified)}`);
  return parts.length ? `Timing: ${parts.join(', ')}.` : '';
}

export function renderPipeline(incident, activity) {
  const steps = pipelineSteps(incident);
  show(byId('pipeline'), Boolean(incident));  // DASH-10: no empty stages when nothing is open
  fill(byId('pipeline'), steps.map((step) => {
    const took = step.reached ? stepSeconds(incident, step.key) : '';
    return h('li', {
      class: [step.reached && 'reached', step.current && 'current', step.failed && 'failed', step.skipped && 'skipped'],
      'aria-current': step.current ? 'step' : null, title: HINTS[step.label] || null,
    }, h('strong', null, step.label), h('span', null, step.reached ? localTime(step.at) : step.skipped ? 'skipped' : '–'),
    took ? h('span', { class: 'took', title: 'How long this step took' }, took) : null);
  }));
  const next = nextStep(incident, activity);
  const timed = timingLine(incident);
  byId('incident-next').textContent = timed ? `${next} ${timed}` : next;
  const title = byId('incident-title');
  title.title = incident?.incident_id || '';
  show(title, Boolean(incident));
  if (!incident) {
    title.textContent = '';
    return;
  }
  const parts = [readable(incident.title)];
  if (incident.action) parts.push(actionLabel(incident.action));
  if (incident.status !== 'open') parts.push(`closed: ${humanize(incident.outcome)}`);
  title.textContent = parts.filter(Boolean).join(' · ');
}
