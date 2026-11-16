// The header: lab health, live orders per minute, active controls, what the agent is doing now,
// and the bounded-autonomy switch.

import { byId, show } from './dom.js';
import { actionLabel, countdown, localTime, rate } from './format.js';

const DOWN = new Set(['unreachable', 'no_run', 'between_runs', 'incompatible', 'settings', 'invalid']);
const TAGS = { scan: 'WATCHING', busy: 'WORKING', wait: 'YOUR TURN', down: 'LAB DOWN', off: 'OFF' };

// Navigation only: approval still happens in the exact proposal's confirmation dialog.
export function reviewDestination(overview) {
  if (overview.activity?.kind !== 'wait') return null;
  const decision = overview.decision || {};
  if (decision.status === 'completed' && decision.proposal?.approval_required && !decision.operator_choice) {
    return { id: 'decision-panel', label: 'Review response' };
  }
  const restore = overview.restore || {};
  if (restore.status === 'proposed' && restore.proposal) {
    return { id: 'restore-panel', label: restore.proposal.kind === 'repair' ? 'Review repair' : 'Review undo' };
  }
  return null;
}

export function renderHeader(overview, now = new Date()) {
  const lab = overview.lab || {};
  const scan = lab.last_scan;
  const health = byId('lab-health');
  health.title = '';
  if (DOWN.has(lab.status)) {
    health.textContent = 'Not reachable';
    health.className = 'health-bad';
  } else if (!scan) {
    health.textContent = 'Waiting for a scan';
    health.className = 'health-wait';
  } else {
    health.textContent = scan.healthy ? 'Healthy' : 'Unhealthy: orders stopped';
    health.title = `Run ${scan.run_id || ''}`;
    health.className = scan.healthy ? 'health-ok' : 'health-bad';
  }
  const traffic = lab.traffic;
  byId('lab-rate').textContent = traffic && traffic.enabled === false ? 'traffic paused' : rate(lab.orders_per_minute);
  const applied = (scan && [...(scan.applied || [])]) || [];
  const outside = new Set((scan && scan.outside) || []);
  byId('lab-controls').textContent = applied.length
    ? applied.map((name) => `${actionLabel(name)}${outside.has(name) ? ' (outside the agent)' : ''}`).join(' · ') : 'none';

  const activity = overview.activity || { kind: 'scan', text: '' };
  const bar = byId('now-bar');
  bar.className = `now kind-${activity.kind}`;
  byId('now-tag').textContent = TAGS[activity.kind] || '…';
  const left = activity.expires_at ? countdown(activity.expires_at, now) : null;
  byId('now-line').textContent = `${activity.text}${left && left !== 'expired' ? ` (expires in ${left})` : ''}`;
  const destination = reviewDestination(overview);
  const link = byId('review-action');
  show(link, Boolean(destination));
  if (destination) {
    link.href = `#${destination.id}`;
    link.textContent = destination.label;
  }
  for (const id of ['decision-panel', 'restore-panel']) {
    byId(id).classList.toggle('needs-attention', destination?.id === id);
  }
  const watch = overview.watch || {};
  const waiting = lab.status === 'blocked' && watch.pending_alerts > 0;
  show(byId('analyze-now'), waiting && !(overview.analysis && overview.analysis.running));

  const banner = byId('lab-banner');
  const problem = DOWN.has(lab.status) ? lab.message : scan && scan.healthy === false ? lab.message : null;
  show(banner, Boolean(problem));
  banner.textContent = problem || '';

  const autonomy = overview.autonomy || {};
  const button = byId('autonomy-switch');
  button.setAttribute('aria-pressed', autonomy.on ? 'true' : 'false');
  button.textContent = autonomy.on ? 'On' : 'Off';
  button.disabled = !autonomy.store_available;
  const budget = byId('autonomy-budget');
  if (!autonomy.store_available) budget.textContent = 'off: the agent store is unavailable';
  else if (!autonomy.on) budget.textContent = 'every change waits for you';
  else {
    const cooling = autonomy.cooldown_until ? ` · cooldown until ${localTime(autonomy.cooldown_until)}` : '';
    budget.textContent = `may ${(autonomy.eligible_actions || []).map((name) => actionLabel(name).toLowerCase()).join(', ') || 'do nothing'}`
      + ` · ${autonomy.used ?? 0} of ${autonomy.limit ?? '–'} per ${Math.round((autonomy.window_seconds || 0) / 60)} min${cooling}`;
  }
}
