// The bar and the glance (DASH-10): the system's health in the sidebar; what the instance is doing now and its mode
// (Bounded autonomy, Approval only or Observe only) in the bar; the live business rate, active controls, the stage,
// whether it may write and the automatic actions' budget at the top of the System panel.

import { byId, show } from './dom.js';
import { actionLabel, countdown, localTime, rate } from './format.js';

export const MODES = [
  { mode: 'bounded_autonomy', label: 'Bounded autonomy' },
  { mode: 'approval_only', label: 'Approval only' },
  { mode: 'observe_only', label: 'Observe only' },
];

// Pure: the three mode buttons: which one is on, and which can be chosen (Bounded autonomy needs
// the store, which keeps its ledger; a real system's standing allows only the modes it has earned, D78).
export function modeView(autonomy = {}) {
  const allowed = Array.isArray(autonomy.allowed_modes) ? autonomy.allowed_modes : null;
  return MODES.map((item) => ({ ...item, pressed: autonomy.mode === item.mode,
    disabled: (item.mode === 'bounded_autonomy' && autonomy.store_available === false)
      || (allowed !== null && !allowed.includes(item.mode)),
    title: allowed !== null && !allowed.includes(item.mode) ? (autonomy.standing?.reason || '') : '' }));
}

const BLOCKS = { observe_only: 'Observe only', no_store: 'no store: observing', lease: 'another instance writes',
  reconciling: 'reconciling a write', standing: 'observing only: its standing' };

// Pure: whether this instance may write now, in a few words, with the server's sentence as the title.
export function writeState(autonomy = {}) {
  if (autonomy.writes_allowed) {
    return { text: 'allowed', title: 'This instance holds the writer lease; each write is journaled before it is sent.',
      ok: true };
  }
  return { text: BLOCKS[autonomy.write_block] || 'refused', title: autonomy.write_refusal || '', ok: false };
}

const DOWN = new Set(['unreachable', 'no_run', 'between_runs', 'incompatible', 'settings', 'invalid']);
const TAGS = { scan: 'WATCHING', busy: 'WORKING', wait: 'YOUR TURN', down: 'SYSTEM DOWN', off: 'OFF' };

// Navigation only: approval still happens in the exact proposal's confirmation dialog.
export function reviewDestination(overview) {
  if (overview.activity?.kind !== 'wait') return null;
  const response = overview.response || {};
  if (response.status === 'completed' && response.proposal?.approval_required && !response.operator_choice) {
    return { id: 'your-turn-panel', label: 'Your turn: the proposal' };
  }
  const restore = overview.restore || {};
  if (restore.status === 'proposed' && restore.proposal) {
    return { id: 'your-turn-panel', label: restore.proposal.kind === 'repair' ? 'Your turn: the repair' : 'Your turn: the undo' };
  }
  return null;
}

// Q25: the instance's stage in its loop, as the overview names it.
const STAGES = {
  watching: 'Detection watching', mapping: 'Mapper mapping', investigating: 'Investigation analyzing',
  responding: 'Response comparing options', waiting: 'waiting for you', acting: 'Execution acting',
  following_up: 'following up its last action', paused: 'disabled',
};

export function stageText(stage) {
  return STAGES[stage] || 'Detection watching';
}

// SPEED-4: the analyses running beside the page's, each for separate activity in an incident of its own.
export function besideText(beside = []) {
  if (!beside || !beside.length) return '';
  const each = beside.map((item) => `${item.incident_id} (the ${item.agent === 'response' ? 'Response' : 'Investigation'} agent)`);
  return `Also analyzing, beside it: ${each.join('; ')}`;
}

// OPT-5 (D82): what Bounded Response is doing that changes nothing in the system, each with its end.
export function observingItems(observing = {}, now = new Date()) {
  const items = [];
  const closer = observing && observing.closer;
  if (closer) {
    const left = closer.until ? countdown(closer.until, now) : null;
    items.push({ end: 'end_closer', button: 'End now',
      text: `Watching closer${left && left !== 'expired' ? ` for ${left} more` : ''}: `
        + `${(closer.subjects || []).join(', ') || 'the flagged units'} flag at ${closer.percent}% of their rules' thresholds` });
  }
  const wait = observing && observing.wait;
  if (wait) {
    const left = wait.until ? countdown(wait.until, now) : null;
    items.push({ end: 'end_wait', button: 'Analyze now',
      text: `Waiting for new evidence${left && left !== 'expired' ? ` (${left} left)` : ''}; the analysis runs again then` });
  }
  for (const item of (observing && observing.escalated) || []) {
    items.push({ end: 'clear_escalation', incident: item.incident, button: 'Clear',
      text: `Escalated to you${item.incident ? ` (${item.incident})` : ''}: ${item.reason || ''}`
        + `${item.held ? ` · ${item.held} flagged event(s) wait` : ''}` });
  }
  return items;
}

function renderObserving(observing, now) {
  const box = byId('observing');
  if (!box) return;
  const items = observingItems(observing, now);
  box.replaceChildren(...items.flatMap((item) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = item.button;
    button.dataset.end = item.end;
    if (item.incident) button.dataset.incident = item.incident;
    const words = document.createElement('span');
    words.textContent = item.text;
    return [words, button];
  }));
  show(box, items.length > 0);
}

export function renderHeader(overview, now = new Date()) {
  const step = byId('loop-stage');
  if (step) step.textContent = stageText(overview.stage);
  const system = overview.system || {};
  const connector = overview.connector || {};
  const scan = system.last_scan;
  const health = byId('system-health');
  health.title = '';
  if (DOWN.has(system.status)) {
    health.textContent = 'Not reachable';
    health.className = 'health-bad';
  } else if (!scan) {
    health.textContent = 'Waiting for a scan';
    health.className = 'health-wait';
  } else {
    health.textContent = scan.healthy ? 'Healthy' : 'Unhealthy: the mission is not met';
    health.title = `Run ${scan.run_id || ''}`;
    health.className = scan.healthy ? 'health-ok' : 'health-bad';
  }
  byId('health-dot').className = `dot ${{ 'health-ok': 'ok', 'health-bad': 'bad', 'health-wait': 'wait' }[health.className] || ''}`;
  const traffic = system.traffic;
  const business = connector.business || {};
  byId('business-label').textContent = business.label || 'Business work per minute';
  byId('business-rate').textContent = traffic && traffic.enabled === false ? 'traffic paused' : rate(system.business_per_minute);
  const applied = (scan && [...(scan.applied || [])]) || [];
  const outside = new Set((scan && scan.outside) || []);
  byId('system-controls').textContent = applied.length
    ? applied.map((name) => `${actionLabel(name)}${outside.has(name) ? ' (outside Bounded Response)' : ''}`).join(' · ') : 'none';

  const activity = overview.activity || { kind: 'scan', text: '' };
  const bar = byId('now-bar');
  bar.className = `now kind-${activity.kind}`;
  byId('now-tag').textContent = TAGS[activity.kind] || '…';
  const left = activity.expires_at ? countdown(activity.expires_at, now) : null;
  const also = besideText(overview.analysis && overview.analysis.beside);
  byId('now-line').textContent = `${activity.text}${left && left !== 'expired' ? ` (expires in ${left})` : ''}`
    + (also ? `. ${also}.` : '');
  const destination = reviewDestination(overview);
  const link = byId('review-action');
  show(link, Boolean(destination));
  if (destination) {
    link.href = `#${destination.id}`;
    link.textContent = destination.label;
  }
  byId('your-turn-panel').classList.toggle('needs-attention', Boolean(destination));
  const watch = overview.watch || {};
  renderObserving(watch.observing, now);
  const waiting = (system.status === 'blocked' && watch.pending_alerts > 0) || Boolean(watch.gave_up);
  show(byId('analyze-now'), waiting && !(overview.analysis && overview.analysis.running));

  const banner = byId('system-banner');
  const records = (overview.store || {}).records || {};
  const edited = (records.broken || []).length
    ? `Records edited outside Bounded Response: ${records.broken.join('; ')}. bounded-agent check says where; `
      + 'until a person looks, nothing runs automatically on an edited decision history.' : null;
  const problem = DOWN.has(system.status) ? system.message : scan && scan.healthy === false ? system.message : edited;
  show(banner, Boolean(problem));
  banner.textContent = problem || '';

  const autonomy = overview.autonomy || {};
  for (const item of modeView(autonomy)) {
    const button = document.querySelector(`#mode-group [data-mode="${item.mode}"]`);
    if (!button) continue;
    button.setAttribute('aria-pressed', item.pressed ? 'true' : 'false');
    button.disabled = item.disabled;
    if (item.title) button.title = item.title;
    else button.removeAttribute('title');
  }
  const writes = writeState(autonomy);
  const state = byId('write-state');
  state.textContent = writes.text;
  state.title = writes.title;
  state.className = writes.ok ? 'health-ok' : 'health-wait';
  const budget = byId('autonomy-budget');
  if (autonomy.mode === 'observe_only') budget.textContent = 'nothing runs: it watches, analyzes and proposes';
  else if (!autonomy.store_available) budget.textContent = 'off: the store is unavailable';
  else if (!autonomy.on) budget.textContent = 'every control waits for you';
  else {
    const cooling = autonomy.cooldown_until ? ` · cooldown until ${localTime(autonomy.cooldown_until)}` : '';
    budget.textContent = `may ${(autonomy.eligible_actions || []).map((name) => actionLabel(name).toLowerCase()).join(', ') || 'do nothing'}`
      + ` · ${autonomy.used ?? 0} of ${autonomy.limit ?? '–'} per ${Math.round((autonomy.window_seconds || 0) / 60)} min${cooling}`;
  }
}
