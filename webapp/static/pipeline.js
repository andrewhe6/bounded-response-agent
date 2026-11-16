// The incident pipeline: Detected → Assessed → Proposed → Approved or Authorized by policy →
// Executing → Verified or Rolled back → Undo proposed → Restored, each with the time it was reached.

import { byId, fill, h } from './dom.js';
import { actionLabel, humanize, localTime } from './format.js';

export const STEPS = [
  { keys: ['detected'], label: 'Detected' },
  { keys: ['assessed'], label: 'Assessed' },
  { keys: ['proposed'], label: 'Proposed' },
  { keys: ['approved', 'authorized'], label: 'Approved', labels: { authorized: 'Authorized by policy' } },
  { keys: ['executing'], label: 'Executing' },
  { keys: ['verified', 'rolled_back'], label: 'Verified', labels: { rolled_back: 'Rolled back' } },
  { keys: ['undo_proposed'], label: 'Undo proposed' },
  { keys: ['restored'], label: 'Restored' },
];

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

export function renderPipeline(incident) {
  const steps = pipelineSteps(incident);
  fill(byId('pipeline'), steps.map((step) => h('li', {
    class: [step.reached && 'reached', step.current && 'current', step.failed && 'failed', step.skipped && 'skipped'],
    'aria-current': step.current ? 'step' : null,
  }, h('strong', null, step.label), h('span', null, step.reached ? localTime(step.at) : step.skipped ? 'skipped' : '–'))));
  const title = byId('incident-title');
  if (!incident) {
    title.textContent = 'No open incident: nothing flagged needs a response.';
    return;
  }
  const parts = [incident.incident_id, incident.title];
  if (incident.action) parts.push(actionLabel(incident.action));
  if (incident.status !== 'open') parts.push(`closed: ${humanize(incident.outcome)}`);
  title.textContent = parts.filter(Boolean).join(' · ');
}
