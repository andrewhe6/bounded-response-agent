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
