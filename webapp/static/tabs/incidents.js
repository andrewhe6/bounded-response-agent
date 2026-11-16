// Incidents: the list, newest first, and one incident's timeline.

import { get } from '../api.js';
import { byId, fill, h } from '../dom.js';
import { actionLabel, humanize, localTime } from '../format.js';

let chosen = null;

export async function loadIncidents() {
  const data = await get('/api/incidents');
  const list = byId('incident-list');
  if (!data.incidents.length) {
    fill(list, h('li', { class: 'muted' }, 'No incidents yet.'));
    return;
  }
  if (!chosen) chosen = data.open || data.incidents[0].incident_id;
  fill(list, data.incidents.map((incident) => h('li', null, h('button', {
    type: 'button', 'aria-current': incident.incident_id === chosen ? 'true' : 'false',
    onclick: () => { chosen = incident.incident_id; loadIncidents(); },
  }, h('strong', null, incident.title),
  h('small', null, `${incident.incident_id} · ${localTime(incident.opened_at)} · `
    + (incident.status === 'open' ? 'open' : `closed: ${humanize(incident.outcome)}`)
    + (incident.action ? ` · ${actionLabel(incident.action)}` : ''))))));
  await loadDetail(chosen);
}

async function loadDetail(id) {
  const box = byId('incident-detail');
  try {
    const incident = await get(`/api/incidents/${encodeURIComponent(id)}`);
    const refs = Object.entries(incident.refs || {}).filter(([, ids]) => ids.length);
    fill(box, h('h3', null, incident.title),
      h('p', { class: 'muted' }, `${incident.incident_id} · ${incident.status === 'open' ? 'open' : `closed: ${humanize(incident.outcome)}`}`),
      h('ol', { class: 'timeline' }, (incident.timeline || []).map((entry) => h('li', null,
        h('time', { datetime: entry.at }, localTime(entry.at)), h('strong', null, humanize(entry.kind)), ' ', entry.text))),
      refs.length ? h('details', null, h('summary', null, 'Records'),
        h('dl', { class: 'facts' }, refs.map(([kind, ids]) => [h('dt', null, humanize(kind)), h('dd', { class: 'mono' }, ids.join(', '))]))) : null);
  } catch (error) {
    fill(box, h('p', { class: 'muted' }, error.message));
  }
}
