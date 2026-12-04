// The terminal (DASH-12): the watch's lines, newest at the bottom, with kind filters. A stretch of the watch's own
// per-scan lines folds into one line that counts the time ("running for 1m 42s · 21 checks"), and freezes with its
// length when something else happens; each line about an incident names it, and a click opens it.

import { byId, fill, h } from '../dom.js';
import { elapsed, localTime, mentionsPermanent, plural } from '../format.js';

// The same words as the header's status line, so a line and the header read alike.
const KINDS = { scan: 'SCAN', agent: 'AGENT', alert: 'FLAG', warn: 'WARN', info: 'INFO', busy: 'WORKING', wait: 'YOUR TURN',
  down: 'SYSTEM DOWN' };
const LIMIT = 800;
const REPEAT_WINDOW = 12;  // how far back a repeated line is looked for
const lines = [];
const hidden = new Set();
let next = null;
let onIncident = () => {};

export function logCursor() {
  return next;
}

export function setupActivity(openIncident = () => {}) {
  onIncident = openIncident;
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
  else tickTerminal();
}

// Pure: the lines as the terminal shows them. Consecutive per-scan lines of one kind, one status and one incident
// become one fold {fold: true, kind, base, incident, from, to, count, events, flagged}. A quiet stretch ends at the
// first other line, which it stays above with its length. A stretch of waiting or work goes on through the lines that
// happen during it (a flag, a step): it moves below them and keeps counting, so a long wait is one line. The last row,
// if a fold, is the live one. A line that repeats one of the last few moves down to its latest time and counts the
// times. Every other line stays as it is.
export function foldLines(entries) {
  const rows = [];
  let open = null;
  for (const entry of entries) {
    const tick = entry.tick;
    const last = rows[rows.length - 1];
    if (tick && open && open.kind === entry.kind && open.base === tick.base
        && (open.incident || null) === (entry.incident || null) && (last === open || open.kind !== 'scan')) {
      if (rows[rows.length - 1] !== open) {
        rows.splice(rows.indexOf(open), 1);
        rows.push(open);
      }
      open.to = entry.time;
      open.count += 1;
      open.events += tick.new || 0;
      open.flagged += tick.flagged || 0;
      continue;
    }
    if (tick) {
      open = { fold: true, kind: entry.kind, base: tick.base, incident: entry.incident || null, from: entry.time,
        to: entry.time, count: 1, events: tick.new || 0, flagged: tick.flagged || 0, seq: entry.seq };
      rows.push(open);
    } else {
      // The same line again soon after (a flag that joins a waiting request, say) is one line that counts the times
      const again = rows.slice(-REPEAT_WINDOW).find((row) => !row.fold && row.kind === entry.kind && row.text === entry.text
        && (row.incident || null) === (entry.incident || null));
      if (again) {
        rows.splice(rows.indexOf(again), 1);
        rows.push({ ...again, time: entry.time, seq: entry.seq, times: (again.times || 1) + 1 });
      } else {
        rows.push({ fold: false, ...entry });
      }
    }
  }
  if (rows.length && rows[rows.length - 1].fold) rows[rows.length - 1].live = true;
  return rows;
}

// Pure: a fold's words after its status: how long, how many checks and events.
export function foldWords(row, now = new Date()) {
  const span = row.live ? `running for ${elapsed(row.from, now)}` : `lasted ${elapsed(row.from, new Date(row.to))}`;
  const events = row.events ? ` · ${plural(row.events, 'new event')}` : '';
  const flagged = row.flagged ? `, ${row.flagged} flagged` : '';
  return `${span} · ${plural(row.count, 'check')}${events}${flagged}`;
}

function incidentChip(id) {
  return id ? h('button', { type: 'button', class: 'inc', title: `Open ${id}`, onclick: () => onIncident(id) }, id) : null;
}

function row(item) {
  const permanent = !item.fold && mentionsPermanent(item.text);
  return h('li', { class: [`k-${item.kind}`, item.fold && 'fold', item.live && 'live', permanent && 'permanent'],
    'data-seq': String(item.seq) },
  h('time', { datetime: item.fold ? item.from : item.time }, localTime(item.fold ? item.from : item.time)),
  h('span', { class: 'tag' }, KINDS[item.kind] || item.kind),
  permanent ? h('span', { class: 'tag perm' }, 'PERMANENT') : null,
  incidentChip(item.incident),
  // a stretch of one scan that ended at once is just its status
  item.fold ? [item.base, item.count > 1 || item.live ? [' · ', h('span', { class: 'since' }, foldWords(item))] : null]
    : [item.text, item.times > 1 ? h('span', { class: 'times' }, ` (×${item.times})`) : null]);
}

let shown = [];

function draw() {
  const list = byId('log');
  if (!list) return;
  const stick = list.scrollTop + list.clientHeight >= list.scrollHeight - 8;
  shown = foldLines(lines.filter((entry) => !hidden.has(entry.kind)));
  fill(list, shown.map(row));
  if (stick) list.scrollTop = list.scrollHeight;
}

// The live fold's time, once a second, in place.
export function tickTerminal(now = new Date()) {
  const last = shown[shown.length - 1];
  if (!last || !last.live) return;
  const node = document.querySelector('#log li.live .since');
  if (node) node.textContent = foldWords(last, now);
}
