// The warehouse map: the lab's services, the paths between them, live counters from its business
// traffic, and overlays for each control. `mapModel` is pure (Node tests import it); `renderMap`
// draws it as inline SVG.

import { byId, fill, s } from './dom.js';
import { actionLabel, rate } from './format.js';

const W = 152;
const H = 66;
const DESTINATION = 'archive.example.test';
const DROP = 'drop.example.test';

// Three rows: order intake on top, workstation-07's paths in the middle, reporting below. No two
// paths cross.
export const NODES = {
  'workstation-08': { label: 'Workstation 08', x: 20, y: 20 },
  'order-service': { label: 'Order service', x: 280, y: 20 },
  'backup-station-01': { label: 'Backup station', x: 540, y: 20 },
  inventory: { label: 'Inventory', x: 20, y: 165 },
  'workstation-07': { label: 'Workstation 07', x: 280, y: 165 },
  gateway: { label: 'Gateway', x: 540, y: 165 },
  [DESTINATION]: { label: DESTINATION, x: 790, y: 100, external: true },
  [DROP]: { label: DROP, x: 790, y: 235, external: true },
  reporting: { label: 'Reporting', x: 280, y: 310 },
};

// [id, from, to, label, the side each end leaves from: l(eft), r(ight), t(op), b(ottom)]
const EDGES = [
  ['lane-b', 'workstation-08', 'order-service', 'lane B', 'rl'],
  ['lane-a-backup', 'backup-station-01', 'order-service', 'lane A (backup)', 'lr'],
  ['lane-a', 'workstation-07', 'order-service', 'lane A', 'tb'],
  ['stock-reads', 'workstation-07', 'inventory', 'stock reads', 'lr'],
  ['uploads', 'workstation-07', 'gateway', 'uploads', 'rl'],
  ['to-archive', 'gateway', DESTINATION, '', 'rl'],
  ['to-drop', 'gateway', DROP, '', 'rl'],
  ['report-reads', 'reporting', 'inventory', 'report reads', 'lb'],
  ['report-uploads', 'reporting', 'gateway', 'report uploads', 'rb'],
];

// Each node's counters, at most two short lines.
function counts(name, components) {
  const c = components && components[name];
  if (!c) return [];
  switch (name) {
    case 'workstation-07':
      return [`${c.orders} orders`, `${c.reconciliations} reconciles` + (c.stopped ? ` · ${c.stopped} refused` : '')];
    case 'backup-station-01': return [`${c.orders} orders`];
    case 'workstation-08':
      return [`${c.orders} orders`, `${c.label_syncs} label syncs` + (c.label_syncs_denied ? ` · ${c.label_syncs_denied} denied` : '')];
    case 'order-service': return [`${c.accepted} accepted`, `${c.failed} failed`];
    case 'inventory': return [`${c.reservations} reserved`, `${c.reads} reads`];
    case 'reporting': return [`${c.reports} reports`, `${c.uploads} sent` + (c.uploads_denied ? ` · ${c.uploads_denied} denied` : '')];
    case 'gateway': return [`${c.forwarded} forwarded`, `${c.denied} denied`];
    default: return [`${c.received} received`];
  }
}

// Which hosts, destinations and paths the flagged events and the proposal's suspicious flows touch.
function flaggedSets(overview) {
  const hosts = new Set();
  const edges = new Set();
  const flows = [...((overview.lab && overview.lab.flagged) || [])];
  const proposal = overview.decision && overview.decision.proposal;
  if (proposal && proposal.observed_comparison) flows.push(...(proposal.observed_comparison.suspicious_flows || []));
  for (const flow of flows) {
    if (flow.host && NODES[flow.host]) hosts.add(flow.host);
    if (flow.destination && NODES[flow.destination]) {
      hosts.add(flow.destination);
      if (flow.host === 'workstation-07') edges.add('uploads');
      edges.add(flow.destination === DROP ? 'to-drop' : flow.destination === DESTINATION ? 'to-archive' : '');
    } else if (flow.host === 'workstation-07' && flow.rule === 'R3') {
      edges.add('stock-reads');
    }
  }
  return { hosts, edges };
}

// Pure: every node and edge with its classes, badges and label, under these controls.
export function layout(controls, overview) {
  const components = overview.lab && overview.lab.components;
  const scan = (overview.lab && overview.lab.last_scan) || {};
  const flagged = flaggedSets(overview);
  const c = controls || {};
  const blocked = Boolean(c.destination && c.destination.blocked);
  const restricted = Boolean(c.flow && c.flow.restricted);
  const disabled = Boolean(c.account && c.account.enabled === false);
  const isolated = Boolean(c.workstation && c.workstation.connected === false);
  const onBackup = Boolean(c.order_intake && c.order_intake.active === 'backup-station-01');
  const down = Boolean(scan.service_down_event);
  const nodes = {};
  for (const [id, node] of Object.entries(NODES)) {
    nodes[id] = { id, ...node, counts: counts(id, components), classes: [], badges: [] };
    if (node.external) nodes[id].classes.push('external');
    if (flagged.hosts.has(id)) nodes[id].classes.push('flagged');
  }
  if (isolated) { nodes['workstation-07'].classes.push('isolated'); nodes['workstation-07'].badges.push('isolated'); }
  if (disabled) {
    nodes['workstation-07'].badges.push('helper account disabled');
    nodes['workstation-08'].badges.push('label sync account disabled');
  }
  if (onBackup) nodes['backup-station-01'].badges.push('lane A intake here');
  if (down) { nodes['order-service'].classes.push('down'); nodes['order-service'].badges.push('unavailable'); }
  const edges = EDGES.map(([id, from, to, label, sides]) => ({ id, from, to, label, sides, classes: [] }));
  const edge = Object.fromEntries(edges.map((item) => [item.id, item]));
  edge['lane-a'].classes.push(onBackup ? 'idle' : isolated ? 'stopped' : 'active');
  if (isolated && !onBackup) edge['lane-a'].label = 'lane A stopped';
  edge['lane-a-backup'].classes.push(onBackup ? 'active' : 'idle');
  edge['lane-b'].classes.push('active');
  if (isolated) {
    for (const id of ['stock-reads', 'uploads']) { edge[id].classes.push('stopped'); edge[id].label = 'isolated'; }
  } else if (restricted) {
    edge.uploads.classes.push('limited');
    edge.uploads.label = "helper's archive flow restricted";
  }
  if (blocked) { edge['to-archive'].classes.push('stopped'); edge['to-archive'].label = 'blocked'; }
  for (const id of flagged.edges) if (edge[id]) edge[id].classes.push('flagged');
  return { nodes, edges, state: { blocked, restricted, disabled, isolated, onBackup, down } };
}

function same(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

// Pure: the map for this overview; with `effect`, the controls after approval, and what changes.
export function mapModel(overview, { effect = false } = {}) {
  const scan = (overview.lab && overview.lab.last_scan) || {};
  const now = layout(scan.controls, overview);
  const predicted = overview.decision && overview.decision.effect;
  if (!effect || !predicted) return { ...now, caption: null, summary: summarize(now, overview) };
  const after = layout(predicted.controls_after, overview);
  for (const [id, node] of Object.entries(after.nodes)) {
    if (!same(node.badges, now.nodes[id].badges) || !same(node.classes, now.nodes[id].classes)) node.classes.push('preview');
  }
  after.edges.forEach((item, index) => {
    if (!same(item.classes, now.edges[index].classes) || item.label !== now.edges[index].label) item.classes.push('preview');
  });
  return { ...after, caption: `If you approve: ${actionLabel(predicted.action)}`,
    summary: `Preview of approving ${actionLabel(predicted.action)}. ${summarize(after, overview)}` };
}

export function summarize(model, overview) {
  const st = model.state;
  const parts = [];
  const flagged = Object.values(model.nodes).filter((node) => node.classes.includes('flagged')).map((node) => node.label);
  if (flagged.length) parts.push(`Flagged: ${flagged.join(', ')}.`);
  if (st.down) parts.push('The order service is down.');
  const controls = [st.restricted && "the helper's archive flow is restricted", st.blocked && 'archive.example.test is blocked',
    st.disabled && 'svc-warehouse-helper is disabled', st.isolated && 'workstation 07 is isolated'].filter(Boolean);
  parts.push(controls.length ? `In effect: ${controls.join('; ')}.` : 'No control is in effect.');
  parts.push(`Lane A orders come from ${st.onBackup ? 'the backup station' : 'workstation 07'}.`);
  const orders = overview.lab && overview.lab.orders_per_minute;
  if (typeof orders === 'number') parts.push(`${rate(orders)} orders per minute.`);
  return parts.join(' ');
}

function point(node, side) {
  const { x, y } = NODES[node];
  return { l: [x, y + H / 2], r: [x + W, y + H / 2], t: [x + W / 2, y], b: [x + W / 2, y + H] }[side];
}

function anchor(item) {
  return [...point(item.from, item.sides[0]), ...point(item.to, item.sides[1])];
}

export function renderMap(overview, showEffect) {
  const model = mapModel(overview, { effect: showEffect });
  const svg = s('svg', { viewBox: '0 0 960 400', role: 'presentation', focusable: 'false' });
  for (const item of model.edges) {
    const [x1, y1, x2, y2] = anchor(item);
    const [mx, my] = [(x1 + x2) / 2, (y1 + y2) / 2];
    // A label sits beside its path: right of a vertical one, above a level one, and above the
    // open side of a slanted one.
    const place = x1 === x2 ? { x: mx + 8, y: my + 4, 'text-anchor': 'start' }
      : y1 === y2 ? { x: mx, y: my - 7, 'text-anchor': 'middle' }
        : (x2 - x1) * (y2 - y1) > 0 ? { x: mx + 8, y: my - 4, 'text-anchor': 'start' }
          : { x: mx - 8, y: my - 4, 'text-anchor': 'end' };
    svg.append(s('g', { class: ['edge', ...item.classes] },
      s('line', { x1, y1, x2, y2 }),
      item.label ? s('text', place, item.label) : null));
  }
  for (const node of Object.values(model.nodes)) {
    const group = s('g', { class: ['node', ...node.classes] },
      s('rect', { x: node.x, y: node.y, width: W, height: H, rx: 8 }),
      s('text', { x: node.x + 10, y: node.y + 21 }, node.label),
      node.counts.map((line, index) => s('text', { x: node.x + 10, y: node.y + 40 + index * 15, class: 'count' }, line)));
    node.badges.forEach((badge, index) => {
      const y = node.y + H + 4 + index * 18;
      group.append(s('g', { class: ['badge', node.classes.includes('preview') && 'preview'] },
        s('rect', { x: node.x, y, width: W, height: 16, rx: 4 }),
        s('text', { x: node.x + 6, y: y + 12 }, badge)));
    });
    svg.append(group);
  }
  if (model.caption) svg.append(s('text', { x: 20, y: 392, class: 'caption' }, model.caption));
  fill(byId('map'), svg);
  byId('map-summary').textContent = model.summary;
}
