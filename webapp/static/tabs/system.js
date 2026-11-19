// System: the connected system, the watch, anomaly detection in its counters, and the operations
// journal with the writer lease (N9). Everything comes from the overview; `systemModel` is pure
// (Node tests import it), and `loadSystem` draws it.

import { byId, fill, h } from '../dom.js';
import { actionLabel, localTime, shortId } from '../format.js';

const RULE_NAMES = { A1: 'first seen', A2: 'spike', A3: 'stopped', A4: 'over a reviewed limit' };

function learned(detection) {
  if (detection.state === 'ready') return `ready since ${localTime(detection.ready_at)}`;
  return `learning: ${Math.round(detection.learned_seconds || 0)} of ${detection.warmup_seconds ?? '–'} seconds `
    + `(${detection.intervals || 0} scans); until then only the reviewed limits and the rules flag`;
}

function leaseText(lease = {}) {
  if (lease.held) return `held by this instance (${lease.instance}) until ${localTime(lease.expires_at)}, renewed while it runs`;
  if (lease.other_agent) return 'another agent on this computer writes to this system: this one observes only';
  if (lease.other_expires_at) return `held by another instance until ${localTime(lease.other_expires_at)}: this one observes only`;
  return 'not held: this instance observes only';
}

function outcome(item) {
  if (item.state === 'reconciled') return `reconciled after a restart: ${String(item.verdict || 'unknown').replace(/_/g, ' ')}`;
  if (item.state === 'abandoned') return 'recorded, never sent';
  if (item.state === 'started') return 'starting';
  if (item.state === 'dispatched') return 'sent; waiting for its outcome';
  return item.outcome || item.state || '–';
}

// Pure: the tab's sections.
export function systemModel(overview) {
  const connector = overview.connector || {};
  const watch = overview.watch || {};
  const detection = overview.detection || {};
  const operations = overview.operations || {};
  return {
    connector: [
      ['System', connector.title || '–'], ['Connector', connector.id || '–'], ['Contract', connector.contract ?? '–'],
      ['Deployment', connector.deployment ? `run ${String(connector.deployment).slice(0, 8)}…` : '–'],
      ['Status', connector.compatible === false ? `incompatible: ${connector.status}` : connector.status || '–'],
    ],
    watch: [
      ['Scans', `every ${watch.interval_seconds ?? '–'} seconds, whether or not this page is open`],
      ['Analyses', watch.analyze_headless ? 'also start with no dashboard open (analyze_headless is on)'
        : 'start only while a dashboard is open'],
    ],
    detection: [
      ['Learned rates', learned(detection)],
      ['Series learned', String(detection.series_learned ?? 0)],
      ['Reviewed limits', (detection.limits || []).map((limit) => `${limit.id}: ${limit.title || limit.series}`).join('; ')
        || 'none'],
    ],
    anomalies: (detection.recent || []).slice().reverse().map((item) => ({
      id: item.anomaly_id, rule: `${item.rule} ${RULE_NAMES[item.rule] || ''}`.trim(), summary: item.summary })),
    lease: leaseText(operations.lease),
    reconciling: Boolean(operations.reconcile_pending),
    operations: (operations.recent || []).map((item) => ({
      id: item.operation_id, when: localTime(item.created_at), what: `${item.kind}: ${actionLabel(item.action)}`,
      by: item.authorized_by || '–', outcome: outcome(item),
      event: item.control_event_id ? shortId(item.control_event_id) : '–', detail: item.detail || item.reason || '' })),
  };
}

function rows(pairs) {
  return h('dl', { class: 'facts' }, pairs.map(([name, value]) => [h('dt', null, name), h('dd', null, value)]));
}

function table(head, items, cells) {
  return h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
    h('thead', null, h('tr', null, head.map((name) => h('th', { scope: 'col' }, name)))),
    h('tbody', null, items.map((item) => h('tr', null, cells(item).map((cell) => h('td', null, cell)))))));
}

export function loadSystem(overview, actions) {
  const model = systemModel(overview);
  fill(byId('system'),
    h('section', { class: 'system-part' }, h('h3', null, 'Connected system'), rows(model.connector)),
    h('section', { class: 'system-part' }, h('h3', null, 'Watch'), rows(model.watch)),
    h('section', { class: 'system-part' }, h('h3', null, 'Unusual activity in the counters'), rows(model.detection),
      model.anomalies.length ? table(['Anomaly', 'Rule', 'What was measured'], model.anomalies,
        (item) => [h('span', { class: 'mono' }, item.id), item.rule, item.summary])
        : h('p', { class: 'muted' }, 'No anomaly in this run.'),
      h('p', null, h('button', { type: 'button', class: 'ghost', onclick: () => actions.relearn() },
        'Learn the rates again'))),
    h('section', { class: 'system-part' }, h('h3', null, 'Operations and the writer lease'),
      rows([['Writer lease', model.lease], ['Reconciliation', model.reconciling
        ? 'an operation a stopped server left is not settled yet: nothing new is sent until it is' : 'nothing unsettled']]),
      model.operations.length ? table(['Operation', 'Started', 'What', 'Authorized by', 'Outcome', 'Event', 'Detail'],
        model.operations, (item) => [h('span', { class: 'mono' }, item.id), item.when, item.what, item.by, item.outcome,
          item.event, item.detail])
        : h('p', { class: 'muted' }, 'No control, undo or repair has been sent yet.')));
}
