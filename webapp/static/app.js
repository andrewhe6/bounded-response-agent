// The dashboard: one /api/overview poll per second. A sidebar moves between views (DASH-10); a view loads when opened
// and refreshes while open. DASH-12: the System panel is a console of the incidents, the map and the terminal, an incident
// opens in a drawer, and a request bar says what waits for you on every view. Every change to the system goes through
// the server's exact-approval routes; the page holds no grant.

import { get, post } from './api.js';
import { byId, fill, h, show } from './dom.js';
import { approvalBody, renderResponse } from './response.js';
import { confirmDialog } from './dialog.js';
import { setupExplain } from './explain.js';
import { pageTitle, requestWords, waitingCount } from './inbox.js';
import { renderYourTurn, turnItems } from './yourturn.js';
import { loadBoard, renderBoard, setupBoard } from './board.js';
import { chosenIncident, openDecision, openIncident, renderDrawer, setupDrawer } from './drawer.js';
import { setupFolds, setupSidebar, setupTheme } from './view.js';
import { addNotice, outcomeNotices, setupNotices } from './notices.js';
import { setupKeys } from './yourturn.js';
import { actionLabel, countdown, isPermanent, setLabels, setPermanent, zoneLabel } from './format.js';
import { MODES, renderHeader } from './header.js';
import { renderMap } from './map.js';
import { renderOutcome, renderRestore } from './outcome.js';
import { renderPipeline } from './pipeline.js';
import { renderSteps } from './steps.js';
import { addLog, logCursor, setupActivity, tickTerminal } from './tabs/activity.js';
import { loadAudit } from './tabs/audit.js';
import { loadTrends } from './tabs/trends.js';
import { highlight, loadEvidence } from './tabs/evidence.js';
import { loadHistory, setupHistory } from './tabs/history.js';
import { loadModelUse } from './tabs/model.js';
import { loadSystem } from './tabs/system.js';
import { VIEW_NAMES, viewFor } from './views.js';
import { renderOperator } from './operator.js';

// Q26a: a rejection may carry the operator's reason, at most 300 characters; Bounded Response hands it to
// the Response agent as the operator's note, data and never an instruction.
function reasonBox() {
  const box = h('textarea', { id: 'reject-reason', maxlength: '300', rows: '3', 'aria-describedby': 'reject-reason-hint',
    placeholder: 'For example: too disruptive during business hours' });
  return {
    parts: [h('div', { class: 'field' },
      h('label', { for: 'reject-reason' }, 'Why? ', h('span', { class: 'muted' }, '(optional)')), box,
      h('p', { class: 'hint', id: 'reject-reason-hint' }, 'The Response agent reads it as your note, never as an instruction. At most 300 characters.'))],
    value: () => (box.value.trim() ? { reason: box.value.trim().slice(0, 300) } : {}),
  };
}

// DASH-11: what Bounded Response says it does with an answer it took while a step ran, or with a request it reads
// again because the activity went on; an answer never comes back as "busy".
function said(reply) {
  return reply && (reply.queued || reply.renewing) && typeof reply.message === 'string' ? reply.message : null;
}

// DASH-11: what came of an answer that waited for a step, said once, as a notice.
const noted = new Set();
function answerNotes(view) {
  for (const item of ((view && view.inbox) || {}).notes || []) {
    const key = `${item.id} ${item.at}`;
    if (noted.has(key)) continue;
    noted.add(key);
    addNotice('info', item.text);
  }
}

const POLL_MS = 1000;
const VIEW_REFRESH_MS = 5000;
// What each view loads when it opens, and again every few seconds while it is open; the System panel and the activity
// log follow the poll itself.
const system = (data) => loadSystem(data, actions);
const now = async (data) => {  // DASH-12: the incident list, and an incident beside the open one, every few seconds
  await loadBoard();
  renderBoard(data, chosenIncident());
  renderDrawer(data, { refresh: true });
};
const VIEWS = { now, history: loadHistory, evidence: loadEvidence, audit: loadAudit, trends: loadTrends, controls: system, policy: system,
  map: system, model: loadModelUse, connection: system };
let overview = null;
let activeView = 'now';
let viewLoaded = 0;
let timer = null;

function flash(message) {
  const banner = byId('action-banner');
  banner.textContent = message;
  show(banner, true);
  window.clearTimeout(flash.timer);
  flash.timer = window.setTimeout(() => show(banner, false), 5000);  // DASH-12: as long as a notice
}

async function act(work) {
  try {
    const done = await work();
    // DASH-5: what was answered; DASH-12: as a toast that fades, a rejection in the neutral tone
    if (typeof done === 'string') addNotice(/^Rejected/.test(done) ? 'info' : 'ok', done);
  } catch (error) {
    flash(error.message || 'The request failed.');
    addNotice('bad', `Refused: ${error.message || 'the request failed'}`);
  }
  poll();
}

// DASH-12: a change with no undo asks for one more tick in its confirmation.
const ACKNOWLEDGE = "I understand this change can't be undone.";
const lasting = (action) => (isPermanent(action) ? ACKNOWLEDGE : null);
// OPT-7 (D74): the tick, once given, goes with the approval; the server asks for it on a change with no undo.
const ticked = (action) => (isPermanent(action) ? { acknowledged: true } : {});

const actions = {
  approve: (proposal) => act(async () => {
    const ok = await confirmDialog({ title: 'Approve and execute?', body: approvalBody(proposal),
      confirm: `Approve: ${actionLabel(proposal.action)}`, acknowledge: lasting(proposal.action) });
    if (!ok) return;
    const reply = await post('/api/response/review', { proposal_id: proposal.proposal_id, action: proposal.action,
      target: proposal.target, choice: 'approve', execute: true, ...ticked(proposal.action) });
    return said(reply) || `Approved: ${actionLabel(proposal.action)} on ${proposal.target}; the Execution agent applies it.`;
  }),
  reject: (proposal) => act(async () => {
    const note = reasonBox();
    const ok = await confirmDialog({ title: 'Reject this proposal?', danger: true, confirm: 'Reject',
      body: [h('p', null, 'Nothing changes in the system. The Response agent re-thinks without this option, or Bounded Response '
        + 'offers the next less disruptive option, or stops proposing.'),
        h('p', { class: 'lead' }, actionLabel(proposal.action)), ...note.parts] });
    if (!ok) return;
    const reply = await post('/api/response/review', { proposal_id: proposal.proposal_id, action: proposal.action,
      target: proposal.target, choice: 'reject', ...note.value() });
    return said(reply) || `Rejected: ${actionLabel(proposal.action)} on ${proposal.target}.`;
  }),
  inbox: (item, choice) => act(async () => {
    const approve = choice === 'approve';
    const note = reasonBox();
    const ok = await confirmDialog({ title: approve ? 'Approve and execute?' : 'Reject this request?', danger: !approve,
      confirm: approve ? 'Approve' : 'Reject', acknowledge: approve ? lasting(item.action) : null,
      body: [h('p', { class: 'lead' }, requestWords(item)), h('p', { class: 'muted' }, approve
        ? 'It is checked again first; the Execution agent then applies exactly this, once.' : 'Nothing changes in the system.'),
        ...(approve ? [] : note.parts)] });
    if (!ok) return;
    const reply = await post('/api/inbox/review', { action_id: item.action_id, choice,
      ...(approve ? ticked(item.action) : note.value()) });
    return said(reply) || (approve ? `Approved: ${actionLabel(item.action)} on ${item.target}.`
      : `Rejected: ${actionLabel(item.action)} on ${item.target}.`);
  }),
  watch: (enabled) => act(async () => {  // D71: `watch <system> on|off`
    await post('/api/watch', { enabled });
    return enabled ? 'The watch is on.' : 'The watch is off: nothing is scanned.';
  }),
  dismissAll: () => act(async () => {  // D71: `requests --dismiss all`
    await post('/api/inbox/dismiss', { action_id: 'all' });
  }),
  dismiss: (id) => act(async () => {
    await post('/api/inbox/dismiss', { action_id: id });
  }),
  choose: (proposal, candidate) => act(async () => {
    await post('/api/response/choose', { proposal_id: proposal.proposal_id, action: candidate.action, target: candidate.target });
  }),
  restore: (proposal, choice) => act(async () => {
    const approve = choice === 'approve';
    const ok = await confirmDialog({
      title: approve ? 'Approve this undo or repair?' : 'Reject it?', danger: !approve, confirm: approve ? 'Approve' : 'Reject',
      acknowledge: approve ? lasting(proposal.action) : null,
      body: [h('p', { class: 'lead' }, actionLabel(proposal.action)), h('p', null, 'Target ', h('code', null, proposal.target)),
        h('p', { class: 'muted' }, approve ? 'The Execution agent applies it and verifies the path and the mission separately.'
          : 'Nothing changes; you can ask for it again later.')] });
    if (!ok) return;
    const reply = await post('/api/rollback/review', { rollback_id: proposal.rollback_id, action: proposal.action,
      target: proposal.target, choice });
    return said(reply) || `${approve ? 'Approved' : 'Rejected'}: ${actionLabel(proposal.action)} on ${proposal.target}.`;
  }),
  requestRestore: (source) => act(async () => {
    await post('/api/rollback/request', { key: source.key, action: source.action, target: source.target });
  }),
  showEvents: (ids) => {
    highlight(ids);
    go('evidence');
  },
  showDecision: (id) => openDecision(id, overview),
  openIncident: (id) => openIncident(id, overview),
  endObserve: (end, incident) => act(async () => {  // `observe <system> --end ...`
    await post('/api/observe', incident ? { end, incident } : { end });
    return { end_closer: 'Watching closer ended.', end_wait: 'The wait ended; the analysis runs again.',
      clear_escalation: 'The escalation is cleared; its flags are analyzed again.' }[end];
  }),
  analyze: () => act(async () => {  // `analyze <system>`
    await post('/api/analysis/start', { minutes: ((overview && overview.watch) || {}).window_minutes || 60,
      mode: (overview && overview.connector && overview.connector.id) || '' });
    return 'An analysis starts now.';
  }),
  relearn: () => act(async () => {
    const ok = await confirmDialog({ title: 'Learn the rates again?', confirm: 'Learn again',
      body: [h('p', null, 'The detector forgets the rates it learned and learns them again from the next scans. '
        + 'Until it is ready, only the reviewed limits and the rules flag. This is recorded in the audit.')] });
    if (!ok) return;
    await post('/api/detection', { relearn: true });
  }),
  // FINAL-03: one test notification through each channel; the reply says what each did
  notifyTest: () => act(async () => {
    const ok = await confirmDialog({ title: 'Send a test notification?', confirm: 'Send',
      body: [h('p', null, 'One test notification goes through each channel set up in the [notify] table. It says '
        + 'that nothing happened, and it counts toward the hour\'s limit.')] });
    if (!ok) return;
    const reply = await post('/api/notify/test', {});
    return reply.message;
  }),
  pause: (paused) => act(async () => {
    const ok = await confirmDialog({ title: paused ? 'Disable this instance?' : 'Enable this instance?',
      confirm: paused ? 'Disable' : 'Enable',
      body: [h('p', null, paused
        ? 'This instance stops scanning, starts no analysis and sends nothing; its held grants are cleared and what '
          + 'waits for you expires. Controls already in effect stay. It stays disabled across a restart.'
        : 'It goes on watching from where it left off, and says what it missed.')] });
    if (!ok) return;
    await post('/api/agent/pause', { paused });
  }),
  mapSystem: () => act(async () => {
    const ok = await confirmDialog({ title: 'Map this system?', confirm: 'Map',
      body: [h('p', null, "The Mapper agent reads the run's flow graph and drafts the system's business functions, what each "
        + 'depends on and which flows look routine: up to 4 model calls and 100,000 tokens. It changes nothing in the '
        + 'system, and its draft counts only once a person reviews and pins it.')] });
    if (!ok) return;
    await post('/api/map/start', { map: true });
  }),
};

const MODE_NOTES = {
  bounded_autonomy: (eligible) => `${eligible.length ? `The control the policy lets run automatically (${eligible.map(actionLabel).join('; ')}) `
    : "The control the policy lets run automatically "}may then run without your approval, when every check passes and `
    + "within the policy's budget and cooldown. Everything else, and every undo, still waits for you.",
  approval_only: 'Every control, undo and repair waits for your approval. A control already authorized by policy is '
    + 'stopped before it is applied.',
  observe_only: 'Bounded Response keeps watching, analyzing and proposing, and nothing is approved or applied. Pending '
    + 'approvals are withdrawn.',
};

// Each panel is redrawn only when what it shows changed, so focus and open details survive the
// once-a-second poll; countdowns tick in place.
const drawn = {};

function once(name, data, draw) {
  const key = JSON.stringify(data);
  if (drawn[name] === key) return;
  drawn[name] = key;
  draw();
}

function tickCountdowns(now = new Date()) {
  for (const node of document.querySelectorAll('[data-countdown]')) {
    const left = countdown(node.dataset.countdown, now);
    node.textContent = left === null ? '' : left === 'expired' ? 'expired' : `${node.dataset.prefix || ''}${left}`;
  }
}

// DASH-12: the bar that says, on every view, what waits for you and for which incident.
function renderAttention() {
  const items = turnItems(overview);
  const bar = byId('attention');
  show(bar, items.length > 0);
  show(byId('review-action'), false);  // the bar says it instead
  const current = (overview.incident || {}).incident_id || null;
  once('attention', items.map((item) => [item.id, item.incident, item.words, item.expires]), () => {
    if (!items.length) return;
    const first = items[0];
    const incidents = [...new Set(items.map((item) => item.incident || current).filter(Boolean))];
    fill(byId('attention-text'), items.length === 1
      ? [first.incident || current ? `${first.incident || current} · ` : '', first.words,
        isPermanent(first.action) ? ' · permanent, no undo' : '',
        first.expires ? h('span', { class: 'muted', 'data-countdown': first.expires, 'data-prefix': ' · expires in ' }) : null]
      : `${items.length} requests wait for you${incidents.length ? ` (${incidents.join(', ')})` : ''}`);
    bar.classList.toggle('permanent', items.some((item) => isPermanent(item.action)));
  });
}

function render() {
  const connector = overview.connector || {};
  setLabels(connector.labels);
  setPermanent(overview.permanent_actions);
  if (connector.mission) byId('glossary-mission').textContent = connector.mission;
  renderHeader(overview);
  document.title = pageTitle(overview);  // Z1d: the tab counts what waits
  const waiting = waitingCount(overview);  // DASH-10: and so does the sidebar's System panel
  show(byId('nav-waiting'), waiting > 0);
  once('nav-waiting', waiting, () => fill(byId('nav-waiting'), String(waiting), h('span', { class: 'sr-only' }, ' waiting')));
  // DASH-12: the folded sidebar's rail shows the health and what waits
  show(byId('rail-waiting'), waiting > 0);
  once('rail-waiting', waiting, () => fill(byId('rail-waiting'), String(waiting), h('span', { class: 'sr-only' }, ' waiting for you')));
  byId('rail-dot').className = `${byId('health-dot').className} rail-dot`;
  byId('system-name').textContent = connector.title || 'The connected system';
  once('modes', overview.autonomy || {}, () => renderModeNotes((overview.autonomy || {}).eligible_actions || []));
  once('pipeline', [overview.incident, overview.activity],
    () => renderPipeline(overview.incident, overview.activity));
  once('steps', [overview.steps, overview.incident && overview.incident.incident_id],
    () => renderSteps(overview.steps, overview.incident));
  const response = overview.response || {};
  const previewable = Boolean(overview.map && overview.map.after);
  show(byId('effect-toggle-label'), previewable);
  const preview = previewable && byId('effect-toggle').checked;
  // DASH-12: a system whose connector draws no more than itself has no map to show; the terminal takes the room
  const mapped = Object.keys(((overview.map || {}).topology || {}).nodes || {}).length > 1;
  show(byId('map-panel'), mapped);
  byId('map-panel').parentElement.classList.toggle('no-map', !mapped);
  const lastingPreview = preview && isPermanent(response.proposal && response.proposal.action);
  once('map', [overview.map, preview, lastingPreview], () => {
    renderMap(overview, preview);
    // DASH-12: what approving a change with no undo would leave, in the permanent style
    for (const node of document.querySelectorAll('#map .badge.preview, #map .edge.preview, #map .node.preview')) {
      node.classList.toggle('permanent', lastingPreview);
    }
  });
  once('response', [response, overview.analysis && overview.analysis.investigation && overview.analysis.investigation.report],
    () => renderResponse(overview, actions));
  once('outcome', overview.execution, () => renderOutcome(overview));
  once('restore', overview.restore, () => renderRestore(overview, actions));
  once('your-turn', [overview.response, overview.inbox, overview.restore,
    overview.analysis && overview.analysis.investigation && overview.analysis.investigation.report],
  () => renderYourTurn(overview, actions));
  renderAttention();
  renderBoard(overview, chosenIncident());
  renderDrawer(overview);
  tickCountdowns();
  addLog(overview);
  tickTerminal();
}

async function poll() {
  window.clearTimeout(timer);
  try {
    const cursor = logCursor();
    const before = overview;
    overview = await get(`/api/overview${cursor === null ? '' : `?log_after=${cursor}`}`);
    if (before) for (const item of outcomeNotices(before, overview)) addNotice(item.tone, item.text);
    if (!before) for (const item of (overview.inbox || {}).notes || []) noted.add(`${item.id} ${item.at}`);  // old ones
    answerNotes(overview);
    show(byId('server-banner'), false);
    render();
    if (VIEWS[activeView] && Date.now() - viewLoaded > VIEW_REFRESH_MS) refreshView();
  } catch (error) {
    const banner = byId('server-banner');
    banner.textContent = error.status === 403
      ? 'This page is no longer valid: the instance restarted. Reload the page.'
      : "The instance isn't answering. Retrying every second.";
    show(banner, true);
  }
  timer = window.setTimeout(poll, POLL_MS);
}

// The modes, as the Policy view explains them; the bar above switches them.
function renderModeNotes(eligible) {
  fill(byId('mode-notes'), MODES.map((item) => [h('dt', null, item.label),
    h('dd', null, typeof MODE_NOTES[item.mode] === 'function' ? MODE_NOTES[item.mode](eligible) : MODE_NOTES[item.mode])]));
}

async function refreshView() {
  const load = VIEWS[activeView];
  if (!load || !overview) {
    viewLoaded = 0;  // loaded by the first poll instead
    return;
  }
  viewLoaded = Date.now();
  const pane = byId(`view-${activeView}`);
  const view = activeView;
  pane.setAttribute('aria-busy', 'true');
  try {
    await load(overview);
    byId(`view-error-${view}`)?.remove();
  } catch (error) {
    // DASH-5: a view that couldn't load says so, and the next refresh tries again
    if (!byId(`view-error-${view}`)) {
      byId(`view-${view}-title`).after(h('p', { class: 'notice warn', id: `view-error-${view}` },
        `This view couldn't load (${error.message || 'no answer'}); it tries again in ${VIEW_REFRESH_MS / 1000} s.`));
    }
  } finally {
    pane.removeAttribute('aria-busy');
  }
}

// DASH-10: show one view, mark it in the sidebar and load it. The address names it, so Back returns to the last one.
function selectView(name, { part = null, focus = true } = {}) {
  activeView = VIEW_NAMES.includes(name) ? name : 'now';
  for (const view of VIEW_NAMES) show(byId(`view-${view}`), view === activeView);
  for (const link of document.querySelectorAll('.side-nav a[data-view]')) {
    if (link.dataset.view === activeView) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  if (focus) {
    const target = (part && byId(part)) || byId(`view-${activeView}-title`);
    target.focus({ preventScroll: true });
    if (part) target.scrollIntoView({ block: 'start' });
    else window.scrollTo({ top: 0 });  // a new view starts at its top
  }
  viewLoaded = 0;
  refreshView();
}

// A link or a key that leads to a view: the address changes, and the view follows it.
function go(name) {
  if (window.location.hash === `#${name}`) selectView(name);
  else window.location.hash = name;
}

function setupViews() {
  window.addEventListener('hashchange', () => {
    const found = viewFor(window.location.hash);
    selectView(found.view, { part: found.part });
  });
  document.addEventListener('click', (event) => {  // a link to where the address already is: no hashchange comes
    const link = event.target.closest?.('a[href^="#"]');
    if (!link || link.getAttribute('href') !== window.location.hash) return;
    event.preventDefault();
    const found = viewFor(link.getAttribute('href'));
    selectView(found.view, { part: found.part });
  });
  for (const input of document.querySelectorAll('#view-evidence input, input[name="audit-filter"], #trends-days')) {
    input.addEventListener('change', () => { viewLoaded = 0; refreshView(); });
  }
}

function setupHeader() {
  byId('zone-label').textContent = `Times in ${zoneLabel()}`;
  byId('effect-toggle').addEventListener('change', () => overview && render());
  byId('analyze-now').addEventListener('click', () => actions.analyze());
  byId('observing').addEventListener('click', (event) => {  // OPT-5: end a watch closer or a wait, clear an escalation
    const button = event.target.closest('button[data-end]');
    if (button) actions.endObserve(button.dataset.end, button.dataset.incident);
  });
  for (const item of MODES) {
    const button = document.querySelector(`#mode-group [data-mode="${item.mode}"]`);
    button.addEventListener('click', () => act(async () => {
      if (overview && overview.autonomy && overview.autonomy.mode === item.mode) return;
      const ok = await confirmDialog({ title: `Switch to ${item.label.toLowerCase()}?`, confirm: item.label,
        body: [h('p', null, typeof MODE_NOTES[item.mode] === 'function'
          ? MODE_NOTES[item.mode]((overview.autonomy || {}).eligible_actions || []) : MODE_NOTES[item.mode])] });
      if (!ok) return;
      await post('/api/autonomy', { mode: item.mode });
    }));
  }
}

function start() {
  const header = document.querySelector('.topbar');
  header.append(h('p', { class: 'banner', id: 'server-banner', role: 'alert', hidden: true }),
    h('p', { class: 'banner', id: 'action-banner', role: 'alert', hidden: true }));
  setupTheme();
  setupSidebar();
  setupNotices();
  setupKeys(actions, () => activeView === 'now');  // the keys answer only what the System panel shows
  setupExplain();
  setupActivity(actions.openIncident);
  setupBoard(actions.openIncident);
  setupHistory(actions.openIncident);
  setupDrawer();
  setupViews();
  setupHeader();
  setupFolds();
  renderOperator();
  const linked = viewFor(window.location.hash);  // a view can be linked: /#evidence
  selectView(linked.view, { part: linked.part, focus: Boolean(linked.part) });
  poll();
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
else start();
