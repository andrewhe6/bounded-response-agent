// The header: lab health, live orders per minute, controls in effect, what the agent is doing now,
// the hour's model calls and the bounded-autonomy switch.

import { byId, show } from './dom.js';
import { actionLabel, countdown, localTime, rate } from './format.js';

const DOWN = new Set(['unreachable', 'no_run', 'between_runs', 'incompatible', 'settings', 'invalid']);
const TAGS = { scan: 'HEALTH', busy: 'AGENT', wait: 'WAIT', down: 'DOWN', off: 'OFF' };

export function renderHeader(overview, now = new Date()) {
  const lab = overview.lab || {};
  const scan = lab.last_scan;
  const health = byId('lab-health');
  if (DOWN.has(lab.status)) {
    health.textContent = 'Not reachable';
    health.className = 'health-bad';
  } else if (!scan) {
    health.textContent = 'Waiting for a scan';
    health.className = 'health-wait';
  } else {
    health.textContent = scan.healthy ? `Healthy · run ${String(scan.run_id || '').slice(0, 8)}` : 'Unhealthy: orders are not processed';
    health.className = scan.healthy ? 'health-ok' : 'health-bad';
  }
  const traffic = lab.traffic;
  byId('lab-rate').textContent = traffic && traffic.enabled === false ? 'traffic paused' : rate(lab.orders_per_minute);
  const applied = (scan && [...(scan.applied || [])]) || [];
  const outside = new Set((scan && scan.outside) || []);
  byId('lab-controls').textContent = applied.length
    ? applied.map((name) => `${actionLabel(name)}${outside.has(name) ? ' (outside the agent)' : ''}`).join(' · ') : 'none';
  const hourly = (overview.budgets && overview.budgets.hourly) || {};
  byId('model-calls').textContent = `${hourly.used ?? 0} of ${hourly.limit ?? '–'}`;

  const activity = overview.activity || { kind: 'scan', text: '' };
  const bar = byId('now-bar');
  bar.className = `now kind-${activity.kind}`;
  byId('now-tag').textContent = TAGS[activity.kind] || 'NOW';
  const left = activity.expires_at ? countdown(activity.expires_at, now) : null;
  byId('now-line').textContent = `${activity.text}${left && left !== 'expired' ? ` (expires in ${left})` : ''}`;
  const watch = overview.watch || {};
  const waiting = ['budget', 'blocked'].includes(lab.status) && watch.pending_alerts > 0;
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
  else if (!autonomy.on) budget.textContent = 'every control waits for you';
  else {
    const cooling = autonomy.cooldown_until ? ` · cooldown until ${localTime(autonomy.cooldown_until)}` : '';
    budget.textContent = `${(autonomy.eligible_actions || []).map(actionLabel).join(', ') || 'nothing'} · `
      + `${autonomy.used ?? 0} of ${autonomy.limit ?? '–'} per ${Math.round((autonomy.window_seconds || 0) / 60)} min${cooling}`;
  }
}
