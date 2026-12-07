// The System views (DASH-10): Controls (an analysis now, the watch, this instance, anomaly detection in the counters),
// the flow graph and its map (S6) under Map, the policy suggestions under Policy, and the connected system with the
// operations journal and the writer lease (N9) under Connection. Everything comes from the overview; `systemModel` is
// pure (Node tests import it), and `loadSystem` draws all of them.

import { byId, fill, h } from '../dom.js';
import { actionLabel, localTime, shortId } from '../format.js';
import { renderPlaces } from '../places.js';

const RULE_NAMES = { A1: 'first seen', A2: 'spike', A3: 'stopped', A4: 'over a reviewed limit' };

function learned(detection) {
  if (detection.state === 'ready') return `ready since ${localTime(detection.ready_at)}`;
  return `learning: ${Math.round(detection.learned_seconds || 0)} of ${detection.warmup_seconds ?? '–'} seconds `
    + `(${detection.intervals || 0} scans); until then only the reviewed limits and the rules flag`;
}

function leaseText(lease = {}) {
  if (lease.held) return `held by this instance (${lease.instance}) until ${localTime(lease.expires_at)}, renewed while it runs`;
  if (lease.other_agent) return 'another instance on this computer writes to this system: this one observes only';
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

function mapperText(mapper) {
  if (mapper.running) return mapper.message || 'mapping…';
  const usage = mapper.usage ? `; ${mapper.usage.calls} of ${mapper.usage.call_limit} model calls` : '';
  if (mapper.status === 'completed') {
    return `drafted ${localTime(mapper.finished_at)}: ${(mapper.functions || []).length} business functions, `
      + `${mapper.todo} item(s) to review${usage}`;
  }
  if (mapper.status && mapper.status !== 'idle') return `${mapper.status.replace(/_/g, ' ')}: ${mapper.message || ''}${usage}`;
  return 'runs only when you ask: up to 4 model calls and 100,000 tokens a mapping';
}

// Pure (S6): the run's flow graph, the pinned map, the drift between them and the Mapper agent.
export function flowmapModel(flowmap = {}) {
  const graph = flowmap.graph;
  const pinned = flowmap.pinned || {};
  const drift = flowmap.drift;
  const mapper = flowmap.mapper || {};
  const graphText = graph
    ? `${graph.flows} flows (${graph.approved} approved by the baseline, ${graph.suspicious} suspicious), `
      + `${graph.nodes} nodes, ${graph.links} container links; updated ${localTime(graph.updated_at)}`
    : flowmap.problem || 'no graph yet: it builds from the scans';
  const pinnedText = pinned.status === 'pinned'
    ? `pinned, reviewed on ${pinned.reviewed_on}: ${(pinned.functions || []).join(', ') || 'no functions'}`
    : pinned.detail || 'none';
  let driftText = '–';
  if (drift) {
    driftText = drift.offer
      ? `${drift.flows} flow(s) and ${drift.nodes} node(s) ${drift.pinned ? 'the pinned map lacks' : 'no reviewed map covers'}`
      : 'none: the pinned map covers every flow';
  }
  return {
    rows: [['Flow graph', graphText], ['Pinned map', pinnedText], ['Drift', driftText], ['Mapper', mapperText(mapper)]],
    drift: drift ? drift.flow_labels || [] : [],
    offer: Boolean(drift && drift.offer),
    running: Boolean(mapper.running),
    draft: mapper.status === 'completed' ? { functions: mapper.functions || [], where: mapper.draft || '' } : null,
    label: pinned.status === 'pinned' ? 'Map again' : 'Map this system',
  };
}

// Pure (U4): the decision history's state, and the policy changes it suggests a person consider.
export function historyModel(history = {}) {
  return {
    rows: [['Decision history', history.available ? 'kept' : `not kept: ${history.problem || 'the store is unavailable'}; nothing runs automatically`]],
    suggestions: (history.suggestions || []).map((item) => ({
      label: item.label || item.action, words: `approved and verified ${item.verified} times in ${item.incidents} incidents, with nothing against it in 30 days`,
      change: item.change, decision: Boolean(item.needs_decision), precedents: item.precedents || [] })),
  };
}

const PART_NAMES = { store: 'Store', reports: 'Reports journal', audit: 'Audit journal', log: 'Instance log' };

function bytes(size = 0) {
  for (const [unit, scale] of [['GB', 2 ** 30], ['MB', 2 ** 20], ['KB', 2 ** 10]]) {
    if (size >= scale) return `${(size / scale).toFixed(1)} ${unit}`;
  }
  return `${size} B`;
}

// RUN-1: each part of the runtime folder, its size and the limits in force.
export function storageRows(usage) {
  if (!usage || !usage.parts) return [['Storage', 'not measured yet']];
  const rows = Object.entries(usage.parts).map(([name, part]) => [PART_NAMES[name] || name,
    `${bytes(part.bytes)}${part.files > 1 ? ` in ${part.files} files` : ''}`]);
  const kept = usage.rows || {};
  if (kept.incidents !== undefined) {
    rows.push(['Kept', `${kept.incidents} incidents, ${kept.action_requests} requests, ${kept.decisions} decisions`]);
  }
  const limits = usage.limits || {};
  rows.push(['Limits', `incidents ${limits.incidents}; requests ${limits.requests}; journals ${limits.journal}; `
    + `log ${limits.log}`]);
  return rows;
}

// Pure (USE-2): what keeps this instance from watching, analyzing or acting, each with the one command that fixes it,
// in the instance's own words (product/readiness.py), the same as `check <system>` and `status` print.
export function readinessItems(overview) {
  return (((overview || {}).readiness || {}).blockers || []).map((item) => ({
    title: `Not ${item.stops}`, words: item.words, fix: item.fix }));
}

// Pure (USE-5): the baseline additions the flags marked expected suggest; a person's review pins one.
export function additionsModel(expected) {
  const found = (expected || {}).suggestions || [];
  return found.map((item) => ({
    rule: item.rule,
    fields: Object.entries(item.except || {}).map(([path, value]) => `${path}=${value}`).join(', '),
    leftOut: `${item.left_out} in the last ${item.window_minutes} minutes`,
    marks: String((item.marks || []).length),
    words: item.refused ? `Not suggested: ${item.refused}` : `Add to rule ${item.rule}'s except list: ${JSON.stringify(item.change)}`,
  }));
}

// Pure (FINAL-03): the notification channels as the page shows them: each one's kind and host, what it sent and what
// failed; never a secret, a path or a query.
export function notifyModel(notify) {
  const found = notify || {};
  if (!found.on) {
    return { on: false, words: 'No channel is set up. Add a [notify] table to the system’s integrations.toml: a webhook, '
      + 'email or the desktop (see the settings reference).', rows: [] };
  }
  return {
    on: true,
    words: `Batched every ${found.batch_seconds ?? '–'} seconds, at most ${found.per_hour ?? '–'} messages a channel an hour`
      + (found.queued ? `; ${found.queued} to send` : '') + '. A notification only tells: it answers nothing.',
    rows: (found.channels || []).map((item) => ({
      channel: item.channel, to: item.to || '–', sent: String(item.sent ?? 0),
      failed: String((item.failed ?? 0) + (item.dropped ? ` (${item.dropped} dropped)` : '')),
      last: item.last_error ? `failed: ${item.last_error}` : (item.last_sent_at ? `sent ${localTime(item.last_sent_at)}` : '–'),
    })),
  };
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
      // Q4b: which lock pins a contract system's manifest; a connector without one shows no row.
      ...(connector.pinned === undefined ? [] : [['Manifest', connector.pinned
        ? `pinned in ${connector.lock || 'its lock'}` : 'not pinned: observing only, every grant refused']]),
    ],
    paused: Boolean(overview.paused),
    watch: [
      ['Instance', overview.paused ? 'disabled: it scans, analyzes and sends nothing, and refuses every grant, until you '
        + 'enable it' : 'running'],
      ['Scans', `every ${watch.interval_seconds ?? '–'} seconds, whether or not this page is open`],
      ['Analyses', watch.analyze_headless ? 'analyzes with no dashboard open (analyze_headless is on)'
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
    flowmap: flowmapModel(overview.flowmap || {}),
    history: historyModel(overview.history || {}),
    storage: storageRows((overview.store || {}).usage),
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

// One group of a view: a card with its title.
function group(title, ...children) {
  return h('section', { class: 'panel' }, h('h3', null, title), children);
}

// The terminal's own words for what a button does (D71).
function command(text) {
  return h('span', { class: 'command' }, text);
}

// FINAL-03: the channels, and a test through each.
function notifyGroup(model, name, actions) {
  return group('Notifications',
    h('p', { class: 'group-note' }, model.words),
    model.rows.length ? table(['Channel', 'To', 'Sent', 'Failed', 'Last'], model.rows,
      (item) => [item.channel, item.to, item.sent, item.failed, item.last]) : null,
    h('p', null, h('button', { type: 'button', class: 'ghost', disabled: !model.on, onclick: () => actions.notifyTest() },
      'Send a test'), ' ', command(`bounded-agent notify test ${name}`)));
}

export function loadSystem(overview, actions) {
  const model = systemModel(overview);
  const name = overview.served_system || '<system>';
  const watch = overview.watch || {};
  const on = watch.enabled !== false && overview.stage !== 'off';
  const analyzing = Boolean(overview.analysis && overview.analysis.running);
  renderPlaces(overview);
  const blockers = readinessItems(overview);
  fill(byId('controls'),
    group('What keeps it from acting',
      blockers.length ? h('ul', { class: 'checks' }, blockers.map((item) => h('li', null, h('strong', null, `${item.title}: `),
        `${item.words}. `, h('span', { class: 'muted' }, 'Fix: '), command(item.fix))))
        : h('p', { class: 'muted' }, 'Nothing: it watches, analyzes and acts as its mode allows.'),
      h('p', null, command(`bounded-agent check ${name}`))),
    group('Analyses',
      h('p', { class: 'group-note' }, 'Flagged activity is analyzed once it settles. You can ask for an analysis of the run now.'),
      h('p', null, h('button', { type: 'button', class: 'ghost', disabled: analyzing, onclick: () => actions.analyze() },
        analyzing ? 'Analyzing…' : 'Analyze now'), ' ', command(`bounded-agent analyze ${name}`))),
    group('The watch',
      h('p', { class: 'group-note' }, on ? 'The watch scans the system every few seconds.' : 'The watch is off: nothing is scanned.'),
      rows(model.watch.slice(1)),
      h('p', null, h('button', { type: 'button', class: 'ghost', id: 'watch-switch', onclick: () => actions.watch(!on) },
        on ? 'Switch the watch off' : 'Switch the watch on'), ' ', command(`bounded-agent watch ${name} ${on ? 'off' : 'on'}`))),
    group('This instance', rows(model.watch.slice(0, 1)),
      h('p', null, h('button', { type: 'button', class: 'ghost', onclick: () => actions.pause(!model.paused) },
        model.paused ? 'Enable' : 'Disable'), ' ', command(`bounded-agent ${model.paused ? 'enable' : 'disable'} ${name}`))),
    notifyGroup(notifyModel(overview.notify), name, actions),
    group('Unusual activity in the counters', rows(model.detection),
      model.anomalies.length ? table(['Anomaly', 'Rule', 'What was measured'], model.anomalies,
        (item) => [h('span', { class: 'mono' }, item.id), item.rule, item.summary])
        : h('p', { class: 'muted' }, 'No anomaly in this run.'),
      h('p', null, h('button', { type: 'button', class: 'ghost', onclick: () => actions.relearn() },
        'Learn the rates again'), ' ', command(`bounded-agent relearn ${name}`))));
  fill(byId('flowmap'), rows(model.flowmap.rows),
    model.flowmap.drift.length ? h('ul', { class: 'drift' }, model.flowmap.drift.map((label) => h('li', { class: 'flow' }, label)))
      : null,
    model.flowmap.draft ? [
      table(['Business function', 'Criticality', 'Flows'], model.flowmap.draft.functions,
        (item) => [item.label, item.criticality, String(item.flows)]),
      h('p', { class: 'muted' }, `The draft is in ${model.flowmap.draft.where}. It changes nothing until a person `
        + 'reviews it and pins it beside the manifest.')] : null,
    h('p', null, h('button', { type: 'button', class: 'ghost', disabled: model.flowmap.running,
      onclick: () => actions.mapSystem() }, model.flowmap.running ? 'Mapping…' : model.flowmap.label), ' ',
    command(`bounded-agent map ${name}`)));
  fill(byId('policy-suggestions'), rows(model.history.rows),
    model.history.suggestions.length ? [
      table(['Action', 'What came of it', 'A change to consider', 'Decisions'], model.history.suggestions,
        (item) => [item.label, item.words, item.decision ? `Needs a decision: ${item.change}` : item.change,
          item.precedents.map((id) => h('button', { type: 'button', class: 'link mono', onclick: () => actions.showDecision(id) }, id))]),
      h('p', { class: 'muted' }, 'A suggestion changes nothing: a person edits the policy, reviews it and pins it.')]
      : h('p', { class: 'muted' }, 'None. One appears once people have approved the same action at least five times in three incidents, each verified.'),
    h('h4', null, 'Baseline additions from flags marked expected'),
    additionsModel(overview.expected).length ? [
      table(['Rule', 'Exception', 'Flags it would have left out', 'Marks', 'To consider'], additionsModel(overview.expected),
        (item) => [item.rule, h('span', { class: 'mono' }, item.fields), item.leftOut, item.marks, item.words]),
      h('p', { class: 'muted' }, 'A suggestion changes nothing: a person adds it to the reviewed baseline and pins it with ',
        command(`bounded-agent review ${name}`), '. The marked flags stay in the history.')]
      : h('p', { class: 'muted' }, (overview.expected || {}).why || 'None. Mark a flag as expected from its incident, or with ',
        (overview.expected || {}).why ? null : command(`bounded-agent expected ${name} <event-id> --reason TEXT`)));
  fill(byId('connection'),
    group('Connected system', rows(model.connector)),
    group('Operations and the writer lease',
      rows([['Writer lease', model.lease], ['Reconciliation', model.reconciling
        ? 'an operation a stopped server left is not settled yet: nothing new is sent until it is' : 'nothing unsettled']]),
      model.operations.length ? table(['Operation', 'Started', 'What', 'Authorized by', 'Outcome', 'Event', 'Detail'],
        model.operations, (item) => [h('span', { class: 'mono' }, item.id), item.when, item.what, item.by, item.outcome,
          item.event, item.detail])
        : h('p', { class: 'muted' }, 'No control, undo or repair has been sent yet.')),
    group('Storage', h('p', { class: 'group-note' }, 'What this instance keeps in its runtime folder. The limits are '
      + 'the [storage] settings.'), rows(model.storage), h('p', null, command(`bounded-agent status`))));
}
