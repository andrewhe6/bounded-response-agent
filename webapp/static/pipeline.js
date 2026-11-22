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

// What each last-reached step means for the operator. `wait` is the agent's own "your turn".
const NEXT = {
  detected: 'Next: once the activity settles, Investigation reads the evidence and Response picks a response.',
  assessed: 'Next: Response picks the least disruptive response.',
  proposed: 'Next: the agent applies it if bounded autonomy allows; otherwise it waits for you.',
  approved: 'Next: the Executor applies the change and checks it.',
  authorized: 'Next: the Executor applies the change and checks it.',
  executing: 'Now: the Executor is applying the change and checking it.',
  verified: 'Done: the change holds and the mission still holds. After a quiet period the agent offers to undo it.',
  rolled_back: 'The change did not hold, so it was undone at once. See Result.',
  undo_proposed: 'Next: your answer to the undo, under Undo and repair.',
  restored: 'Back to normal.',
};

// Pure: one plain sentence for the operator, from the incident and what the agent is doing.
export function nextStep(incident, activity = {}) {
  if (activity.kind === 'wait') return 'Your turn: approve or reject below.';
  if (['down', 'off', 'busy'].includes(activity.kind)) return activity.text || 'Check the agent status above.';
  if (!incident) return 'Nothing needs a response. The agent keeps watching.';
  if (incident.status !== 'open') return `Closed: ${humanize(incident.outcome).toLowerCase()}. The agent keeps watching.`;
  const reached = pipelineSteps(incident).filter((step) => step.reached).pop();
  return (reached && NEXT[reached.key]) || '';
}

// Pure: the steps of one incident (or none), with what was reached, when, and which is current.
export function pipelineSteps(incident) {
  const stages = (incident && incident.stages) || {};
  let last = -1;
  const steps = STEPS.map((step, index) => {
    const reached = step.keys.find((key) => stages[key]);
    if (reached) last = index;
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
