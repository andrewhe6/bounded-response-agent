// The hub (Q22a): every attached system's instance on one page. It reads /api/systems every two seconds and
// sends only Approve, Reject (with an optional reason), Dismiss, Choose, Undo, Analyze now, Map again, the mode and
// Disable or Enable; the hub reaches each instance with that instance's own token, which never comes to this page.
// DASH-10: one attached system at a time. The sidebar lists them, each with what waits there; picking one shows it
// alone. Attaching and the demo have views of their own.

const TOKEN = document.querySelector('meta[name="hub-token"]').content;
const HEADERS = { 'X-Hub-Token': TOKEN, 'Content-Type': 'application/json' };

function h(tag, attributes, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attributes || {})) {
    if (key === 'onclick') node.addEventListener('click', value);
    else if (key === 'class') node.className = value;
    else if (value !== null && value !== undefined && value !== false) node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function say(text) {
  const problem = document.getElementById('problem');
  problem.textContent = text || '';
  problem.hidden = !text;
}

// TRUST-1 (D77): a session that ended (idle, a restart, removed) reloads: the same address serves the sign-in page.
function signedOut(reply, data) {
  if (reply.status === 401 && data && data.signin) window.location.reload();
}

async function post(path, body) {
  const reply = await fetch(path, { method: 'POST', headers: HEADERS, body: JSON.stringify(body) });
  const data = await reply.json().catch(() => ({}));
  signedOut(reply, data);
  say(reply.ok ? data.message || '' : data.error || 'The hub refused it.');
  await refresh();
}

function askReason(item) {
  const dialog = document.getElementById('reason-dialog');
  document.getElementById('reason-what').textContent = `${item.action} on ${item.target}`;
  document.getElementById('reason').value = '';
  return new Promise((resolve) => {
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'reject'
      ? document.getElementById('reason').value.trim() : null), { once: true });
    dialog.showModal();
  });
}

function request(system, item) {
  return h('div', { class: 'request' },
    h('p', null, h('span', { class: 'what' }, `${item.action} → ${item.target}`), ` (${item.values}) `,
      h('span', { class: 'mono' }, item.id)),
    h('p', { class: 'muted' }, `Why a person: ${item.why}. Evidence: ${(item.events || []).join(', ') || 'none named'}. `
      + `Expires ${item.expires_at || 'with its evidence'}.`),
    (item.past || []).length ? h('ul', { class: 'muted' }, item.past.map((line) => h('li', null, line))) : null,
    (item.techniques || []).length ? h('ul', { class: 'muted' }, item.techniques.map((line) => h('li', null, line))) : null,
    item.renewed ? h('p', { class: 'notice' }, item.renewed) : null,
    item.joined ? h('p', { class: 'notice' }, item.joined) : null,
    item.no_undo ? h('p', { class: 'notice' }, `No undo: ${item.no_undo}`) : null,
    item.answered ? h('p', { class: 'notice' }, item.answered === 'approve'  // DASH-11: taken, it runs after this step
      ? 'Approved: it runs as soon as the current step ends.' : 'Rejected: Bounded Response takes it as soon as the current step ends.')
      : h('p', null,
        h('button', { type: 'button', onclick: () => {
          // OPT-7 (D74): a change with no undo takes one more acknowledgement
          if (item.no_undo && !window.confirm(`This change can't be undone: ${item.no_undo} Approve it anyway?`)) return null;
          return post('/api/answer', { system, id: item.id, choice: 'approve', ...(item.no_undo ? { acknowledged: true } : {}) });
        } }, 'Approve'),
        h('button', { type: 'button', class: 'ghost', onclick: async () => {
          const reason = await askReason(item);
          if (reason === null) return;
          await post('/api/answer', { system, id: item.id, choice: 'reject', ...(reason ? { reason } : {}) });
        } }, 'Reject')));
}

// Z1d: what expired unanswered, until it is dismissed (at most a day).
function expired(system, item) {
  return h('li', null,
    h('span', { class: 'what' }, `${item.action} → ${item.target}`), ' ', h('span', { class: 'mono muted' }, item.action_id), ' ',
    h('button', { type: 'button', class: 'ghost small', onclick: () => post('/api/dismiss', { system, id: item.action_id }) }, 'Dismiss'),
    h('br'), h('span', { class: 'muted' }, `${new Date(item.ended_at).toLocaleString()}: ${item.reason}.`));
}

// DASH-10: what lapsed is a record to clear, folded under what still waits.
function lapsed(row) {
  const items = row.expired || [];
  return folded(`${row.system} expired`, 'Expired unanswered', items.length
    ? [h('ul', { class: 'lapsed' }, items.map((item) => expired(row.system, item)))] : [], items.length);
}

// Z2: what the system's own dashboard offers too. The page is drawn again every two seconds, so an open list stays open.
const open = new Set();

function folded(key, title, children, count = null) {
  if (!children.length) return null;
  const node = h('details', open.has(key) ? { open: '' } : null, h('summary', null, `${title} (${count ?? children.length})`), ...children);
  node.addEventListener('toggle', () => (node.open ? open.add(key) : open.delete(key)));
  return node;
}

const MODES = {
  bounded_autonomy: ['Bounded autonomy', 'The controls the policy lets run automatically may run without your approval, within its limits. Everything else, and every undo, waits for you.'],
  approval_only: ['Approval only', 'Every control, undo and repair waits for your approval.'],
  observe_only: ['Observe only', 'It watches, analyzes and proposes, and nothing is approved or applied. What waits is withdrawn.'],
};

function modes(row) {
  return h('p', null, Object.entries(MODES).map(([mode, [label, words]]) => h('button', { type: 'button',
    class: row.mode === mode ? '' : 'ghost', disabled: row.mode === mode ? '' : null, title: words,
    onclick: () => (window.confirm(`Switch ${row.system} to ${label}? ${words}`) ? post('/api/mode', { system: row.system, mode }) : null) },
  label)));
}

function option(row, item) {
  return h('p', null, `${item.action} → ${item.target} (${item.stops ? 'stops the activity' : 'stops part of it'}) `,
    h('button', { type: 'button', class: 'ghost', onclick: () => post('/api/choose', { system: row.system,
      proposal_id: item.proposal_id, action: item.action, target: item.target }) }, 'Choose'));
}

function undo(row, item) {
  const what = item.kind === 'repair' ? `A service has failed: ${item.target}`
    : `${item.reverses} on ${item.target}, applied ${item.origin === 'outside' ? 'outside Bounded Response' : 'by Bounded Response'}${item.ends_at ? `, ends by itself at ${new Date(item.ends_at).toLocaleTimeString()}` : ''}`;
  const needed = (item.needed_by || []).join(', ');
  return h('p', null, `${what} `, needed ? h('span', { class: 'muted' }, `(not yet: ${needed} needs it)`)
    : h('button', { type: 'button', class: 'ghost', onclick: () => post('/api/undo', { system: row.system, key: item.key,
      action: item.action, target: item.target }) }, item.kind === 'repair' ? 'Propose its repair' : 'Propose its undo'));
}

// OPT-5: what the Response agent or a person chose that changes nothing in the system, with its own end: a watch
// closer ends now, a wait gives way to an analysis, an escalation is cleared.
function observingList(row) {
  const seen = row.observing || {};
  const end = (what, incident, label) => h('button', { type: 'button', class: 'ghost', onclick: () => post('/api/observe',
    { system: row.system, end: what, ...(incident ? { incident } : {}) }) }, label);
  const items = [];
  if (seen.closer) {
    items.push(h('p', null, `Watching closer until ${new Date(seen.closer.until).toLocaleTimeString()}: `
      + `${(seen.closer.subjects || []).join(', ') || 'the flagged units'} flag at ${seen.closer.percent}% of their rules' thresholds `,
    end('end_closer', null, 'End now')));
  }
  if (seen.wait) {
    items.push(h('p', null, `Waiting for new evidence until ${new Date(seen.wait.until).toLocaleTimeString()} `,
      end('end_wait', null, 'Analyze now')));
  }
  for (const item of seen.escalated || []) {
    items.push(h('p', null, `Escalated to you${item.incident ? ` (${item.incident})` : ''}: ${item.reason || ''}`
      + `${item.held ? ` · ${item.held} flagged event(s) wait` : ''} `, end('clear_escalation', item.incident, 'Clear')));
  }
  return items.length ? group('Observing', ...items) : null;
}

function steer(row) {
  return h('p', null,
    h('button', { type: 'button', class: 'ghost', disabled: row.analyzing ? '' : null,
      onclick: () => post('/api/analyze', { system: row.system }) }, row.analyzing ? 'Analyzing…' : 'Analyze now'),
    h('button', { type: 'button', class: 'ghost', disabled: row.mapping ? '' : null,
      onclick: () => (window.confirm(`Map ${row.system} again? It may spend up to 4 model calls and 100,000 tokens, and changes nothing.`)
        ? post('/api/map', { system: row.system }) : null) }, row.mapping ? 'Mapping…' : 'Map again'));
}

// D71 (DASH-6a): what the terminal does for one system: start and stop its instance, its watch, starting at log-in,
// the system check (read-only) and detach, each with the terminal's own confirmation.
function lifecycle(row, running) {
  const name = row.system;
  return h('p', { class: 'lifecycle' },
    running
      ? h('button', { type: 'button', class: 'ghost', onclick: () => (window.confirm(`Stop ${name}'s instance? Nothing is watched or answered until it starts again.`)
        ? post('/api/lifecycle', { system: name, act: 'stop' }) : null) }, 'Stop its instance')
      : h('button', { type: 'button', onclick: () => post('/api/lifecycle', { system: name, act: 'start' }) }, 'Start its instance'),
    running ? h('button', { type: 'button', class: 'ghost', onclick: () => (window.confirm(row.watch ? `Switch ${name}'s watch off? Nothing is scanned until you switch it on.` : `Switch ${name}'s watch on?`)
      ? post('/api/watch', { system: name, enabled: !row.watch }) : null) }, row.watch ? 'Watch off' : 'Watch on') : null,
    h('button', { type: 'button', class: 'ghost', onclick: () => post('/api/autostart', { system: name, on: !row.autostart }) },
      row.autostart ? 'Don\u2019t start at log-in' : 'Start at log-in'),
    h('button', { type: 'button', class: 'ghost', onclick: () => check(name) }, 'Check'),
    running ? h('button', { type: 'button', class: 'ghost', onclick: () => notifications(name) }, 'Notifications') : null,
    running ? h('button', { type: 'button', class: 'ghost', onclick: () => post('/api/notify/test', { system: name }) },
      'Send a test notification') : null,
    keptNode(`check-${name}`, () => h('pre', { class: 'check', hidden: '' })));
}

function detach(row) {
  const name = row.system;
  return [h('p', { class: 'muted' }, 'Its instance stops, and its folders (settings, tokens, manifest, store) are removed.'),
    h('p', null, h('button', { type: 'button', class: 'ghost', onclick: () => {
      if (!window.confirm(`Detach ${name}? Its instance stops, and its folders (settings, tokens, manifest, store) are removed.`)) return null;
      const keep = window.confirm('Keep a copy of its decisions first? (OK keeps one; Cancel removes them with the rest.)');
      return post('/api/detach', { system: name, keep_copy: keep });
    } }, 'Detach'))];
}

async function check(name) {
  const reply = await fetch('/api/check', { method: 'POST', headers: HEADERS, body: JSON.stringify({ system: name }) });
  const data = await reply.json().catch(() => ({}));
  const box = kept.get(`check-${name}`);
  if (!box) return;
  box.textContent = reply.ok ? (data.lines || []).join('\n') : data.error || 'The check couldn\u2019t run.';
  box.hidden = false;
}

// `notify <system>`: its channels, what each sent and failed, and each report's last, in the check's box.
async function notifications(name) {
  const reply = await fetch('/api/notify/status', { method: 'POST', headers: HEADERS, body: JSON.stringify({ system: name }) });
  const data = await reply.json().catch(() => ({}));
  signedOut(reply, data);
  const box = kept.get(`check-${name}`);
  if (!box) return;
  box.textContent = reply.ok ? data.message || '' : data.error || 'The hub refused it.';
  box.hidden = false;
}

// Kept across the redraws every two seconds: each system's check lines, review flow and restart box.
const kept = new Map();
function keptNode(key, make) {
  if (!kept.has(key)) kept.set(key, make());
  return kept.get(key);
}

function group(title, ...children) {
  return h('section', { class: 'panel' }, h('h3', null, title), ...children);
}

function stateWords(row) {
  return row.state === 'paused' ? 'disabled' : row.state;
}

function modeWords(mode) {
  return (MODES[mode] || [mode.replace(/_/g, ' ')])[0];
}

function waitingFor(row, running) {
  const held = row.deciding || 0;
  return [row.waiting.length ? row.waiting.map((item) => request(row.system, item))
    : h('p', { class: 'muted' }, !running ? `Start it: bounded-agent start ${row.system}`
      : held || (row.renewing || []).length ? 'Nothing to answer just now.' : 'Nothing waits for you.'),
  (row.renewing || []).map((item) => h('p', { class: 'notice' }, `Being read again: ${item.action} → ${item.target}. The `
    + 'activity went on after you approved, so it comes back here on newer evidence for you to approve once more.')),
  held ? h('p', { class: 'muted' }, `${held === 1 ? 'A request shows' : `${held} requests show`} here once the Response `
    + 'agent is done deciding its incident.') : null,
  lapsed(row)];
}

// USE-2: what keeps its instance from watching, analyzing or acting, each with the one command that fixes it.
// FINAL-04: one line of the instance's health, as `status` prints it.
function healthLine(health) {
  if (!health || !health.version) return null;
  const watch = health.watch || {};
  const store = health.store || {};
  const since = watch.seconds_since_tick;
  return h('p', { class: 'muted' }, `Health: version ${health.version}; `
    + (since === null || since === undefined ? 'no scan yet' : `last scan ${since} s ago`)
    + `; ${(health.analysis || {}).last_report_at ? `last analysis ${health.analysis.last_report_at}` : 'no analysis yet'}`
    + `; store ${store.available && !store.problem ? 'ok' : "can't be written"}.`);
}

function blockerList(blockers) {
  if (!blockers || !blockers.length) return null;
  return group('What keeps it from acting',
    h('ul', null, blockers.map((item) => h('li', null, h('strong', null, `Not ${item.stops}: `), `${item.words}. `,
      h('span', { class: 'muted' }, 'Fix: '), h('code', null, item.fix)))));
}

// USE-6: the last week's trends, the same numbers as its dashboard's Trends and `bounded-agent trends`.
const ENDINGS = { automatic: 'ran automatically', approved: 'approved', rejected: 'rejected', expired: 'expired unanswered',
  recommendation: 'a recommendation', denied: 'denied by the Policy Gate' };

function trendList(trends) {
  if (!trends) return null;
  const totals = trends.totals || {};
  const pairs = (counts) => Object.entries(counts || {}).map(([name, count]) => `${name} ${count}`).join(', ') || 'none';
  const seconds = (value) => (value === null || value === undefined ? '–' : `${value} s on average`);
  return group(`The last ${(trends.days || []).length} days`,
    h('ul', null,
      h('li', null, `Flags by rule: ${pairs(totals.flags)}`),
      h('li', null, `Requests: ${Object.entries(ENDINGS).map(([kind, words]) => `${words} ${(totals.ended || {})[kind] || 0}`).join(', ')}`),
      h('li', null, `Flag to a proposal: ${seconds((totals.times || {}).to_proposal)}; request to its answer: ${seconds((totals.times || {}).to_answer)}`),
      h('li', null, `Follow-ups: ${pairs(totals.follow_ups)}`),
      h('li', null, `Model: ${(totals.model || {}).calls || 0} call(s), ${(totals.model || {}).tokens || 0} token(s)`),
      (trends.mostly_expected || []).map((rule) => h('li', null, `Rule ${rule}: most of its flags are marked expected`))),
    h('p', { class: 'muted' }, h('code', null, 'bounded-agent trends <system> --days N'), ' shows each day.'));
}

// One system's own view: what waits, its mode, its analyses, its instance, its review and detaching it.
function systemView(row) {
  const running = row.state === 'watching' || row.state === 'paused';
  const watching = row.state === 'watching';
  return [
    h('h2', { class: 'view-title', id: 'system-title', tabindex: '-1' }, row.system),
    h('p', { class: 'view-note' }, h('span', { class: `state ${row.state === 'paused' ? 'paused' : ''}` }, stateWords(row)),
      row.mode ? ` · mode: ${modeWords(row.mode)}` : '',
      row.stage ? ` · stage: ${row.stage === 'paused' ? 'disabled' : row.stage.replace(/_/g, ' ')}` : ''),
    row.link ? h('p', null, h('a', { class: 'button-link', href: row.link, target: '_blank', rel: 'noopener noreferrer' },
      'Open its dashboard'), h('span', { class: 'muted' }, ' its incidents, records, map and controls')) : null,
    row.problem ? h('p', { class: 'problem' }, row.problem) : null,
    row.notice ? h('p', { class: 'problem' }, row.notice) : null,
    // FINAL-04: the instance's own health: how its last run ended, and what it says is wrong
    row.unclean ? h('p', { class: 'problem' }, 'Its last run ended without a clean stop. Start its instance again.') : null,
    ...(((row.health || {}).problems) || []).map((item) => h('p', { class: 'problem' }, item.words)),
    healthLine(row.health),
    blockerList(row.blockers),
    h('div', { class: 'groups' },
      group('Waiting for you', ...waitingFor(row, running)),
      observingList(row),
      watching ? group('Mode', modes(row)) : null,
      group('Analyses', watching ? steer(row) : h('p', { class: 'muted' }, 'Its instance watches nothing now.'),
        folded(`${row.system} options`, 'Other options', (row.options || []).map((item) => option(row, item))),
        folded(`${row.system} undo`, 'Undo and repair', (row.undo || []).map((item) => undo(row, item)))),
      group('Its instance',
        running ? h('p', null, h('button', { type: 'button', class: 'ghost', onclick: () => post('/api/pause',
          { system: row.system, paused: row.state !== 'paused' }) }, row.state === 'paused' ? 'Enable' : 'Disable')) : null,
        lifecycle(row, running)),
      trendList(row.trends),
      group('Review and pin', reviewing(row)),
      group('Detach', ...detach(row))),
  ];
}

let rows = [];
const drawn = {};

// Redrawn only when what it shows changed, so a button keeps its focus and an open list stays open.
function once(name, data, draw) {
  const key = JSON.stringify(data);
  if (drawn[name] === key) return;
  drawn[name] = key;
  draw();
}

// The address names the view: #system/<name>, #attach or #demo.
function route() {
  const hash = decodeURIComponent(window.location.hash.replace(/^#/, ''));
  if (hash.startsWith('system/')) return { view: 'system', system: hash.slice('system/'.length) };
  return { view: ['attach', 'demo'].includes(hash) ? hash : 'system', system: null };
}

// The system the hub opens on: one with something waiting, else the first; none: attach one.
function first() {
  const pick = rows.find((row) => row.waiting.length) || rows[0];
  return pick ? `#system/${encodeURIComponent(pick.system)}` : '#attach';
}

function renderNav() {
  const at = route();
  once('nav', [rows.map((row) => [row.system, row.state, row.waiting.length]), at], () => {
    document.getElementById('nav-system-list').replaceChildren(...rows.map((row) => h('li', null,
      h('a', { href: `#system/${encodeURIComponent(row.system)}`, 'aria-current': at.system === row.system ? 'page' : null },
        h('span', { class: 'nav-name' }, h('span', { class: `dot ${row.state === 'watching' ? 'ok' : row.state === 'paused' ? 'wait' : ''}` }),
          row.system),
        row.waiting.length ? h('span', { class: 'count' }, String(row.waiting.length), h('span', { class: 'sr-only' }, ' waiting')) : null))));
  });
  for (const link of document.querySelectorAll('.side-nav a[data-view]')) {
    if (link.dataset.view === at.view) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
}

function render() {
  if (route().view === 'system' && !route().system) window.history.replaceState(null, '', first());  // the address keeps it
  const at = route();
  for (const view of ['system', 'attach', 'demo']) document.getElementById(`view-${view}`).hidden = view !== at.view;
  renderNav();
  if (at.view === 'system') {
    const row = rows.find((item) => item.system === at.system);
    once('system', [at.system, row || null], () => document.getElementById('system-view').replaceChildren(
      ...(row ? systemView(row).filter(Boolean) : [h('h2', { class: 'view-title', id: 'system-title', tabindex: '-1' }, at.system),
        h('p', { class: 'muted' }, 'No attached system has this name.')])));
  }
}

async function refresh() {
  try {
    const reply = await fetch('/api/systems', { headers: HEADERS });
    const data = await reply.json();
    signedOut(reply, data);
    rows = data.systems;
    const waiting = rows.reduce((total, row) => total + row.waiting.length, 0);
    document.title = `${waiting ? `(${waiting}) ` : ''}Bounded Response: all systems`;  // Z1d
    render();
    document.getElementById('version').textContent = (data.version || []).join(' \u00b7 ');
  } catch (error) {
    say('The hub stopped answering.');
  }
}

window.addEventListener('hashchange', () => {
  drawn.system = null;
  render();
  const title = document.querySelector('main .view:not([hidden]) .view-title');
  if (title) title.focus({ preventScroll: true });
  window.scrollTo({ top: 0 });
});

refresh();
document.getElementById('demo-stop').addEventListener('click', () => (window.confirm('Stop the built-in demo and its instance?')
  ? post('/api/demo', { act: 'stop' }) : null));
document.getElementById('demo-start').addEventListener('click', () => (window.confirm('Start the built-in demo? It runs a synthetic sign-in app on loopback and attaches an instance to it.')
  ? post('/api/demo', { act: 'start' }) : null));

// DASH-7: attach and review from this page, through the terminal's own flows. The page shows what the flow says; when
// it needs an answer, it asks that question here and runs the flow again with it.
async function flow(path, body, box, answers = {}) {
  box.replaceChildren(h('p', { class: 'muted' }, 'Running…'));
  const reply = await fetch(path, { method: 'POST', headers: HEADERS, body: JSON.stringify({ ...body, answers }) });
  const data = await reply.json().catch(() => ({}));
  signedOut(reply, data);
  if (!reply.ok) {
    box.replaceChildren(h('p', { class: 'problem' }, data.error || 'The hub refused it.'));
    return data;
  }
  const parts = [h('pre', { class: 'check' }, (data.lines || []).join('\n') || '(nothing said)')];
  if (data.needs) {
    const id = `answer-${data.needs.key.replace(/[^a-z0-9]/gi, '-')}`;
    const field = h('input', { id, maxlength: '300', autocomplete: 'off' });
    parts.push(h('p', null, h('label', { for: id }, data.needs.question), ' ', field, ' ',
      h('button', { type: 'button', onclick: () => flow(path, body, box, { ...answers, [data.needs.key]: field.value }) },
        'Answer and go on')));
  }
  box.replaceChildren(...parts);
  await refresh();
  return data;
}

document.getElementById('attach-go').addEventListener('click', () => {
  const location = document.getElementById('attach-location').value.trim();
  const up = document.getElementById('attach-up').checked;
  if (up && !window.confirm('Run the docker compose command attach shows? It starts the project with Bounded Response’s override on this computer.')) return;
  flow('/api/attach', location ? { location } : {}, document.getElementById('attach-flow'), { run_up: up });
});

function reviewing(row) {
  const name = row.system;
  const box = keptNode(`review-${name}`, () => h('div', { class: 'review-flow' }));
  const restart = keptNode(`restart-${name}`, () => h('input', { type: 'checkbox', id: `restart-${name}` }));
  // FIX-3: the comparison the draft proposed is added only when the person ticks this.
  const compare = keptNode(`compare-${name}`, () => h('input', { type: 'checkbox', id: `compare-${name}` }));
  return h('div', null,
    h('p', null,
      h('button', { type: 'button', class: 'ghost', onclick: () => flow('/api/review', { system: name }, box, { act: false }) },
        'Review: show its five parts'),
      h('button', { type: 'button', onclick: () => (window.confirm(`Pin ${name}'s reviewed manifest and let Bounded Response act on it?`)
        ? flow('/api/review', { system: name }, box, { act: true, restart: restart.checked, comparison: compare.checked })
        : null) }, 'Pin and let it act'),
      h('label', { for: `restart-${name}` }, restart, ' restart its project with its tokens if the review asks'),
      h('label', { for: `compare-${name}` }, compare, ' add the drafted comparison, if the review shows one')),
    box);
}

// DASH-4: the dashboard's theme switch: auto (the computer's), light or dark, kept in this browser only.
const THEMES = ['auto', 'light', 'dark'];
function stored() {
  try { return window.localStorage.getItem('bra.theme'); } catch { return null; }
}
function applyTheme(theme) {
  if (theme === 'auto') delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
  const button = document.getElementById('theme-toggle');
  button.textContent = theme === 'auto' ? 'Theme: auto' : `Theme: ${theme}`;
  button.setAttribute('aria-label', theme === 'auto' ? 'Theme: auto, follows this computer' : `Theme: ${theme}`);
}
let theme = THEMES.includes(stored()) ? stored() : 'auto';
applyTheme(theme);
document.getElementById('theme-toggle').addEventListener('click', () => {
  theme = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
  try { window.localStorage.setItem('bra.theme', theme); } catch { /* kept nowhere */ }
  applyTheme(theme);
});

// TRUST-1: who is signed in, and Sign out; hidden with sign-in off. The hub checks the role on every change.
const OPERATOR = (document.querySelector('meta[name="operator"]') || {}).content || '';
if (OPERATOR) {
  const line = document.getElementById('operator-line');
  line.textContent = `Signed in as ${OPERATOR}`;
  line.hidden = false;
  const out = document.getElementById('sign-out');
  out.hidden = false;
  out.addEventListener('click', async () => {
    try {
      await fetch('/api/sign-out', { method: 'POST', headers: HEADERS, body: '{}' });
    } finally {
      window.location.reload();
    }
  });
}

setInterval(refresh, 2000);
