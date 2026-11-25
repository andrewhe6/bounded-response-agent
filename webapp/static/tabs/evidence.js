// Evidence: the run's anomalies in the system's counters (N5c) and its events as the watch last read
// them, each with the rule it matched and who cites it.

import { get } from '../api.js';
import { byId, fill, h } from '../dom.js';
import { RULES, localTime, shortId } from '../format.js';

let highlighted = new Set();

export function highlight(ids) {
  highlighted = new Set(ids);
}

function describe(event) {
  const detail = event.detail || {};
  const bits = [detail.process, detail.account && `as ${detail.account}`, detail.destination && `> ${detail.destination}`,
    detail.connection, detail.reason, detail.action, detail.target, detail.table && `${detail.rows} rows of ${detail.table}`]
    .filter(Boolean);
  return bits.join(' ');
}

export async function loadEvidence() {
  const data = await get('/api/evidence');
  const flaggedOnly = byId('evidence-flagged').checked;
  const citedOnly = byId('evidence-cited').checked;
  const rows = data.events.filter((event) => (!flaggedOnly || event.rule) && (!citedOnly || event.cited_by.length));
  const anomalies = data.anomalies || [];
  fill(byId('evidence-anomalies'), anomalies.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'table' },
    h('caption', null, 'Anomalies in the counters'),
    h('thead', null, h('tr', null, ['Anomaly', 'Rule', 'What was measured', 'Consistent with', 'Cited by'].map((name) => h('th', { scope: 'col' }, name)))),
    h('tbody', null, anomalies.slice().reverse().map((item) => h('tr', { class: 'flagged' },
      h('td', { class: 'mono' }, item.anomaly_id),
      h('td', null, h('span', { title: RULES[item.rule] || '' }, `${item.rule} ${RULES[item.rule] || ''}`)),
      h('td', null, item.summary),
      h('td', { class: 'mono' }, (item.techniques || []).join(', ') || '–'),
      h('td', null, (item.cited_by || []).join(', ') || '–')))))) : null);
  byId('evidence-note').textContent = data.run_id
    ? `Run ${data.run_id.slice(0, 8)}… · ${data.events.length} events${data.complete === false ? ' · incomplete' : ''} · read ${localTime(data.scanned_at)}`
    : 'No scan yet.';
  fill(byId('evidence-table'),
    h('thead', null, h('tr', null, ['Event', 'Time', 'Source', 'Type', 'Details', 'Rule', 'Consistent with', 'Cited by'].map((name) => h('th', { scope: 'col' }, name)))),
    h('tbody', null, rows.slice().reverse().map((event) => h('tr', {
      id: `event-${event.event_id}`,
      class: [event.rule && event.flag === 'alert' && 'flagged', highlighted.has(event.event_id) && 'highlight'],
    },
    h('td', { class: 'mono' }, shortId(event.event_id)),
    h('td', { class: 'mono' }, localTime(event.timestamp)),
    h('td', null, event.source_asset),
    h('td', null, event.event_type),
    h('td', null, describe(event), event.outcome !== 'observed' ? h('span', { class: 'health-bad' }, ` (${event.outcome})`) : null),
    h('td', null, event.rule ? h('span', { title: RULES[event.rule] || '' }, `${event.rule} ${RULES[event.rule] || ''}`)
      : event.agent_run ? h('span', { class: 'muted' }, "Bounded Response's own control or probe: not scanned") : '–'),
    h('td', { class: 'mono', title: 'A technique tag is evidence to weigh, never proof of intent' },
      (event.techniques || []).join(', ') || '–'),
    h('td', null, event.cited_by.join(', ') || '–')))));
  const first = [...highlighted][0];
  if (first) {
    const row = document.getElementById(`event-${first}`);
    if (row) row.scrollIntoView({ block: 'center' });
  }
}
