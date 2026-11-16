// Audit: the journal's newest entries, all or for the open incident or the waiting proposal.

import { get } from '../api.js';
import { byId, fill, h } from '../dom.js';
import { humanize, localTime } from '../format.js';

export async function loadAudit(overview) {
  const filter = document.querySelector('input[name="audit-filter"]:checked').value;
  const incident = overview.incident && overview.incident.incident_id;
  const proposal = overview.decision && overview.decision.proposal && overview.decision.proposal.proposal_id;
  const query = filter === 'incident' && incident ? `?incident=${encodeURIComponent(incident)}`
    : filter === 'proposal' && proposal ? `?proposal=${encodeURIComponent(proposal)}` : '';
  const table = byId('audit-table');
  if (filter !== 'all' && !query) {
    fill(table, h('tbody', null, h('tr', null, h('td', { class: 'muted' }, `No ${filter} is open.`))));
    return;
  }
  const data = await get(`/api/audit${query}`);
  fill(table,
    h('thead', null, h('tr', null, ['Time', 'Event', 'Subject', 'Details'].map((name) => h('th', { scope: 'col' }, name)))),
    h('tbody', null, data.entries.length ? data.entries.map((entry) => h('tr', null,
      h('td', { class: 'mono' }, localTime(entry.created_at)),
      h('td', null, humanize(entry.event_type)),
      h('td', { class: 'mono' }, entry.subject_id),
      h('td', { class: 'mono' }, String(entry.details).slice(0, 300))))
      : h('tr', null, h('td', { class: 'muted' }, data.available ? 'No entries.' : 'The audit journal is unavailable.'))));
}
