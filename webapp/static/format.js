// Pure formatting: plain-language names and local times. No DOM, so Node tests import it directly.

// The names the page uses for actions, preconditions, rules and business functions. The core's own
// are here; the connected system's come from its connector (`overview.connector.labels`, O3b), set
// once per overview by `setLabels`, so the page names no system of its own.
export const ACTIONS = {
  continue_monitoring: 'Keep monitoring',
};

export const PRECONDITIONS = {
  complete_run_history: 'the run history is incomplete',
  mission_healthy: 'the mission is not healthy',
  not_already_in_effect: 'already in effect',
  control_state_available: 'the control state is unknown',
};

export const RULES = {
  A1: 'A flow or reader the warm-up never saw',
  A2: 'A rate far above the learned one',
  A3: 'A steady series that stopped',
  A4: 'Over a reviewed limit',
};

export const FUNCTIONS = {};

const TABLES = { actions: ACTIONS, preconditions: PRECONDITIONS, rules: RULES, functions: FUNCTIONS };

// Add the connector's labels (strings only; the server's values are data, set as text by the page).
export function setLabels(labels) {
  if (!labels || typeof labels !== 'object') return;
  for (const [name, table] of Object.entries(TABLES)) {
    const given = labels[name];
    if (!given || typeof given !== 'object') continue;
    for (const [key, value] of Object.entries(given)) {
      if (typeof value === 'string' && value) table[key] = value;
    }
  }
}

export const EXECUTION = {
  idle: 'Nothing has run', ready: 'Approved, ready', running: 'Running', verified: 'Verified',
  rolled_back: 'Rolled back', failed: 'Failed', denied: 'Denied', blocked: 'No grant',
};

export function humanize(value) {
  const text = String(value ?? '').replace(/_/g, ' ').trim();
  return text ? text[0].toUpperCase() + text.slice(1) : '';
}

export function actionLabel(action) {
  return ACTIONS[action] || humanize(action || 'action');
}

export function preconditionLabel(name) {
  return PRECONDITIONS[name] || humanize(name);
}

export function plural(count, word, many = `${word}s`) {
  return `${count} ${count === 1 ? word : many}`;
}

function parse(iso) {
  const time = typeof iso === 'string' ? new Date(iso) : null;
  return time && !Number.isNaN(time.getTime()) ? time : null;
}

export function localTime(iso, { seconds = true, locale, timeZone } = {}) {
  const time = parse(iso);
  if (!time) return '–';
  return new Intl.DateTimeFormat(locale, {
    hour: '2-digit', minute: '2-digit', ...(seconds ? { second: '2-digit' } : {}), hourCycle: 'h23', timeZone,
  }).format(time);
}

export function zoneLabel({ locale, timeZone, now = new Date() } = {}) {
  const parts = new Intl.DateTimeFormat(locale, { timeZoneName: 'short', timeZone }).formatToParts(now);
  const zone = parts.find((part) => part.type === 'timeZoneName');
  return zone ? zone.value : 'local time';
}

export function countdown(iso, now = new Date()) {
  const time = parse(iso);
  if (!time) return null;
  const seconds = Math.round((time.getTime() - now.getTime()) / 1000);
  if (seconds <= 0) return 'expired';
  const minutes = Math.floor(seconds / 60);
  return `${minutes}:${String(seconds % 60).padStart(2, '0')}`;
}

export function rate(value) {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(value >= 10 ? 0 : 1) : '–';
}

// "host/process as account > destination" -> "process > destination"
export function shortFlow(label) {
  const match = /^[^/]+\/(\S+) as \S+ > (\S+)$/.exec(String(label || ''));
  return match ? `${match[1]} > ${match[2]}` : String(label || '');
}

export function shortId(eventId) {
  // "abc-000042" -> "abc-42": a prefixed, zero-padded event ID, shortened for the page.
  return typeof eventId === 'string' ? eventId.replace(/^([A-Za-z]+-)0+(?=\d)/, '$1') : '';
}

// SPEED-1: seconds as the page and the terminal say them (product/timing.py's `words`): 0.4 s, 12 s, 2 min 05 s.
export function seconds(value) {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return '';
  if (value < 10) return `${value.toFixed(1)} s`;
  if (value < 120) return `${Math.round(value)} s`;
  const whole = Math.round(value);
  return `${Math.floor(whole / 60)} min ${String(whole % 60).padStart(2, '0')} s`;
}

// DASH-12: the actions with no undo, as the overview names them (a forward action or a repair with no reversal).
const PERMANENT = new Set();

export function setPermanent(names) {
  if (!Array.isArray(names)) return;
  PERMANENT.clear();
  for (const name of names) if (typeof name === 'string' && name) PERMANENT.add(name);
}

export function isPermanent(action) {
  return typeof action === 'string' && PERMANENT.has(action);
}

// Pure: whether a log line speaks of a permanent action, by its name or its label.
export function mentionsPermanent(text) {
  const line = String(text || '');
  for (const name of PERMANENT) {
    if (line.includes(name) || (ACTIONS[name] && line.includes(ACTIONS[name]))) return true;
  }
  return false;
}

// DASH-12 (pure): how long something has run, for the terminal's folded lines: 8 s, 1m 42s, 1h 05m.
export function elapsed(fromIso, toDate = new Date()) {
  const from = parse(fromIso);
  if (!from) return '';
  const total = Math.max(0, Math.round((toDate.getTime() - from.getTime()) / 1000));
  if (total < 60) return `${total} s`;
  const minutes = Math.floor(total / 60);
  if (minutes < 60) return `${minutes}m ${String(total % 60).padStart(2, '0')}s`;
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, '0')}m`;
}

// DASH-12 (pure): a server's words with each action's name (snake_case) replaced by the label its connector gives it.
export function readable(text) {
  return String(text || '').replace(/\b[a-z]+(?:_[a-z]+)+\b/g, (name) => ACTIONS[name] || name);
}

// DASH-12: what the page's marks mean, in plain words, for their tooltips.
export const MEANING = {
  needs: 'Bounded Response waits for your approval or rejection before it changes anything.',
  working: 'An agent is reading the evidence or choosing an option for it right now.',
  permanent: 'This change has no undo: once applied, Bounded Response can\u2019t take it back.',
  lost: 'The system changed this control since, so Bounded Response can no longer undo it.',
  contained: 'A control Bounded Response applied and verified stopped the activity.',
  restored: 'An undo or a repair brought the system back to how it was.',
  monitoring: 'Nothing needed a control: Bounded Response kept watching.',
  stood_down: 'You rejected the control, and Bounded Response stopped proposing.',
  undo_rejected: 'You kept the control in place when its undo was offered.',
  denied: 'The Policy Gate refused it: nothing was sent.',
  closed: 'It ended without a control, for the reason in its timeline.',
};
