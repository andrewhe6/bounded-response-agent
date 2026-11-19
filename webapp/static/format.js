// Pure formatting: plain-language names and local times. No DOM, so Node tests import it directly.

export const ACTIONS = {
  continue_monitoring: 'Keep monitoring',
  restrict_network_flow: "Restrict the helper's archive flow",
  block_one_destination: 'Block archive.example.test',
  disable_account: 'Disable svc-warehouse-helper',
  activate_backup: 'Move order intake to the backup station',
  isolate_workstation: 'Isolate workstation-07',
  allow_network_flow: 'Lift the flow restriction',
  unblock_one_destination: 'Unblock archive.example.test',
  enable_account: 'Re-enable svc-warehouse-helper',
  restore_primary: 'Move order intake back to workstation-07',
  reconnect_workstation: 'Reconnect workstation-07',
  restart_order_service: 'Restart the order service',
};

export const PRECONDITIONS = {
  complete_run_history: 'the run history is incomplete',
  mission_healthy: 'the mission is not healthy',
  not_already_in_effect: 'already in effect',
  suspicious_transfer_observed: 'no open suspicious transfer it would stop',
  no_covering_change: 'an approved change covers the uploads',
  'order_intake_on_backup (rule C12)': 'order intake is not on the backup (rule C12)',
  control_state_available: 'the control state is unknown',
};

export const RULES = {
  R1: 'Unknown process',
  R2: 'Upload outside the baseline',
  R3: 'Inventory read beyond the baseline',
  R4: 'Control denial',
  R5: 'Control changed outside the agent',
  R6: 'Order service unavailable',
  I1: 'Approved change recorded',
  A1: 'A flow or reader the warm-up never saw',
  A2: 'A rate far above the learned one',
  A3: 'A steady series that stopped',
  A4: 'Over a reviewed limit',
};

export const FUNCTIONS = {
  'order-intake': 'Order intake',
  'archive-reconciliation': 'Archive reconciliation',
  reporting: 'Reporting',
  'label-sync': 'Label sync',
};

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

// "workstation-07/archive-sync as svc-archive-sync > archive.example.test" -> "archive-sync > archive.example.test"
export function shortFlow(label) {
  const match = /^[^/]+\/(\S+) as \S+ > (\S+)$/.exec(String(label || ''));
  return match ? `${match[1]} > ${match[2]}` : String(label || '');
}

export function shortId(eventId) {
  return typeof eventId === 'string' ? eventId.replace(/^evt-0*/, 'evt-') : '';
}
