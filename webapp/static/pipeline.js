// The incident pipeline: Flagged → Analyzed → Proposed → Approved (by you or by policy) → Applying →
// Verified or Rolled back → Undo offered → Undone, each with the time it was reached, and one line
// that says what happens next.

import { byId, fill, h } from './dom.js';
import { actionLabel, humanize, localTime } from './format.js';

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

// What each last-reached status means for the operator. `wait` is "your turn".
const NEXT = {
  detected: 'Next: once the activity settles, the Investigation agent reads the evidence and the Response agent picks an option.',
  assessed: 'Next: the Response agent picks the least disruptive option.',
  proposed: 'Next: it runs automatically if the mode and the policy allow; otherwise it waits for you.',
  approved: 'Next: the Execution agent applies the control and verifies it.',
  authorized: 'Next: the Execution agent applies the control and verifies it.',
  executing: 'Now: the Execution agent is applying the control and verifying it.',
  verified: 'Done: the control holds and the mission still holds. After a quiet period Bounded Response offers to undo it.',
  rolled_back: 'The control did not hold, so it was rolled back at once. See Result.',
  undo_proposed: 'Next: your answer to the undo, under Undo and repair.',
  restored: 'Back to normal.',
};

// Pure: one plain sentence for the operator, from the incident and what the instance is doing.
export function nextStep(incident, activity = {}) {
  if (activity.kind === 'wait') return 'Your turn: approve or reject below.';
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

export function renderPipeline(incident, activity) {
  const steps = pipelineSteps(incident);
  fill(byId('pipeline'), steps.map((step) => h('li', {
    class: [step.reached && 'reached', step.current && 'current', step.failed && 'failed', step.skipped && 'skipped'],
    'aria-current': step.current ? 'step' : null,
  }, h('strong', null, step.label), h('span', null, step.reached ? localTime(step.at) : step.skipped ? 'skipped' : '–'))));
  byId('incident-next').textContent = nextStep(incident, activity);
  const title = byId('incident-title');
  title.title = incident?.incident_id || '';
  if (!incident) {
    title.textContent = 'None.';
    return;
  }
  const parts = [incident.title];
  if (incident.action) parts.push(actionLabel(incident.action));
  if (incident.status !== 'open') parts.push(`closed: ${humanize(incident.outcome)}`);
  title.textContent = parts.filter(Boolean).join(' · ');
}
