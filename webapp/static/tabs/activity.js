// The activity log: the watch's lines, newest at the bottom, like a terminal, with kind filters.

import { byId, fill, h } from '../dom.js';
import { localTime } from '../format.js';

// The same words as the header's status line, so a line and the header read alike.
const KINDS = { scan: 'HEALTH', agent: 'AGENT', alert: 'ALERT', warn: 'WARN', info: 'INFO', busy: 'WORKING', wait: 'YOUR TURN',
  down: 'SYSTEM DOWN' };
const LIMIT = 500;
const lines = [];
const hidden = new Set(['scan']);
let next = null;

export function logCursor() {
  return next;
}

export function setupActivity() {
  fill(byId('log-filters'), Object.entries(KINDS).map(([kind, tag]) => h('label', { class: 'check' },
    h('input', { type: 'checkbox', checked: !hidden.has(kind), onchange: (event) => {
      if (event.target.checked) hidden.delete(kind); else hidden.add(kind);
      draw();
    } }), tag)));
}

// Add the overview's new lines; the server sends only lines after the cursor once it has one.
export function addLog(overview) {
  let added = next === null;
  for (const entry of overview.log || []) {
    if (!lines.length || entry.seq > lines[lines.length - 1].seq) {
      lines.push(entry);
      added = true;
    }
  }
  lines.splice(0, Math.max(0, lines.length - LIMIT));
  next = overview.log_next;
  if (added) draw();
}

function draw() {
  const list = byId('log');
  const stick = list.scrollTop + list.clientHeight >= list.scrollHeight - 8;
  fill(list, lines.filter((entry) => !hidden.has(entry.kind)).map((entry) => h('li', { class: `k-${entry.kind}` },
    h('time', { datetime: entry.time }, localTime(entry.time)), h('span', { class: 'tag' }, KINDS[entry.kind] || entry.kind), entry.text)));
  if (stick) list.scrollTop = list.scrollHeight;
}
