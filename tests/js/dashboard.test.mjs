// The console's pure functions, run with `node --test tests/js/dashboard.test.mjs` (tests/webapp/test_dashboard_warehouse.py
// runs it when Node is installed). No DOM: these modules only build data.

import assert from 'node:assert/strict';
import { test } from 'node:test';

import { actionLabel, countdown, localTime, preconditionLabel, rate, RULES, seconds, setLabels, shortId, zoneLabel } from '../../webapp/static/format.js';
import { besideText, modeView, observingItems, reviewDestination, stageText, writeState } from '../../webapp/static/header.js';
import { answeredNotice, choices, counters, evidenceNotice, listed, past, techniquesSeen, unreviewed, windowNotice } from '../../webapp/static/response.js';
import { candidateWords } from '../../webapp/static/outcome.js';
import { pageTitle, waitingCount } from '../../webapp/static/inbox.js';
import { labelLines, labelPlace, mapModel } from '../../webapp/static/map.js';
import { nextStep, pipelineSteps, stepSeconds, timingLine } from '../../webapp/static/pipeline.js';
import { followsNewest, stepRows, stepsShown } from '../../webapp/static/steps.js';
import { VIEW_NAMES, viewFor } from '../../webapp/static/views.js';
import { answeredWords, turnItems } from '../../webapp/static/yourturn.js';
import { nextTheme, themeLabel } from '../../webapp/static/view.js';
import { decisionModel } from '../../webapp/static/tabs/history.js';
import { daily, hourly } from '../../webapp/static/tabs/model.js';
import { elapsed, isPermanent, mentionsPermanent, setPermanent } from '../../webapp/static/format.js';
import { operatorLine } from '../../webapp/static/operator.js';
import { terminalOnly } from '../../webapp/static/places.js';
import { foldLines, foldWords } from '../../webapp/static/tabs/activity.js';
import { boardModel, incidentRow, stageWords, waitingByIncident } from '../../webapp/static/board.js';
import { historyRows } from '../../webapp/static/tabs/history.js';
import { markChoices, reportLinks } from '../../webapp/static/drawer.js';
import { trendsModel } from '../../webapp/static/tabs/trends.js';
import { additionsModel, flowmapModel, historyModel, notifyModel, readinessItems, storageRows, systemModel } from '../../webapp/static/tabs/system.js';

// A connector's map as the overview carries it (N9): the topology, and the state now and after.
const TOPOLOGY = {
  title: 'Kiosk map', view_box: '0 0 400 120', node_size: [152, 66],
  nodes: { kiosk: { label: 'Kiosk', x: 20, y: 20, external: false }, sales: { label: 'Sales feed', x: 220, y: 20, external: true } },
  edges: [{ id: 'feed', from: 'kiosk', to: 'sales', label: 'sales', sides: 'rl' },
    { id: 'ghost', from: 'kiosk', to: 'nowhere', label: 'dropped', sides: 'rl' }],
  legend: [{ key: 'flow', label: 'Sales' }],
};

function view(paused, preview = false) {
  return { nodes: { sales: { counts: ['12 sales'], classes: ['external'], badges: paused ? ['paused'] : [] } },
    edges: { feed: { classes: [paused ? 'stopped' : 'active', ...(preview ? ['preview'] : [])], label: paused ? 'paused' : 'sales' } },
    summary: paused ? 'The sales feed is paused.' : 'The sales feed runs.' };
}

function edge(model, id) {
  return model.edges.find((item) => item.id === id);
}

test('actions read in the connector\'s plain language; unknown names are humanized', () => {
  assert.equal(actionLabel('pause_feed'), 'Pause feed');  // before the connector's labels arrive
  assert.equal(actionLabel('continue_monitoring'), 'Keep monitoring');  // the core's own
  setLabels({ actions: { pause_feed: 'Pause the sales feed', bad: 7 }, preconditions: { feed_running: 'the feed is not running' },
    rules: { K1: 'Unlisted login' }, other: { ignored: 'yes' } });
  setLabels(null);
  assert.equal(actionLabel('pause_feed'), 'Pause the sales feed');
  assert.equal(actionLabel('bad'), 'Bad');
  assert.equal(actionLabel('something_new'), 'Something new');
  assert.equal(preconditionLabel('feed_running'), 'the feed is not running');
  assert.equal(RULES.K1, 'Unlisted login');
  assert.equal(shortId('evt-000042'), 'evt-42');
  assert.equal(shortId('ksk-00007'), 'ksk-7');
  assert.equal(shortId('ksk-0'), 'ksk-0');
  assert.equal(rate(40), '40');
  assert.equal(rate(2.25), '2.3');
  assert.equal(rate(null), '–');
});

test('times show in the given zone, with its label', () => {
  assert.equal(localTime('2026-11-15T23:05:09+00:00', { locale: 'en-GB', timeZone: 'UTC' }), '23:05:09');
  assert.equal(localTime('2026-11-15T00:05:09+00:00', { locale: 'en-US', timeZone: 'UTC' }), '00:05:09');
  assert.equal(localTime('not a time'), '–');
  assert.equal(zoneLabel({ locale: 'en-US', timeZone: 'UTC' }), 'UTC');
});

test('a countdown counts down and then says expired', () => {
  const now = new Date('2026-11-15T12:00:00Z');
  assert.equal(countdown('2026-11-15T12:14:05Z', now), '14:05');
  assert.equal(countdown('2026-11-15T11:59:00Z', now), 'expired');
  assert.equal(countdown(null, now), null);
});

test('the pipeline marks each reached stage, the current one, and the alternatives', () => {
  assert.ok(pipelineSteps(null).every((step) => !step.reached && !step.current));
  const policy = pipelineSteps({ status: 'open', stages: {
    detected: '2026-11-15T12:00:00Z', assessed: '2026-11-15T12:00:05Z', proposed: '2026-11-15T12:00:09Z',
    authorized: '2026-11-15T12:00:09Z', executing: '2026-11-15T12:00:10Z', verified: '2026-11-15T12:00:20Z' } });
  assert.deepEqual(policy.map((step) => step.label), ['Flagged', 'Analyzed', 'Proposed', 'Approved by policy',
    'Applying', 'Verified', 'Undo offered', 'Undone']);
  assert.deepEqual(policy.filter((step) => step.current).map((step) => step.label), ['Verified']);
  const failed = pipelineSteps({ status: 'closed', stages: { detected: 'x', rolled_back: 'y' } });
  assert.equal(failed[5].label, 'Rolled back');
  assert.ok(failed[5].failed && failed[1].skipped && !failed.some((step) => step.current));
  assert.equal(pipelineSteps({ status: 'open', stages: { approved: 'x' } })[3].label, 'Approved');
});

test('one line says what happens next', () => {
  assert.equal(nextStep(null), 'Nothing needs a response. Bounded Response keeps watching.');
  assert.match(nextStep({ status: 'open', stages: { detected: 'x' } }), /^Next: once the activity settles/);
  assert.equal(nextStep({ status: 'open', stages: { detected: 'x', assessed: 'y', proposed: 'z' } }, { kind: 'wait' }),
    'Your turn: approve or reject it under Needs your decision.');
  assert.match(nextStep({ status: 'open', stages: { detected: 'x', verified: 'y' } }), /^Done: the control holds/);
  assert.equal(nextStep({ status: 'closed', outcome: 'contained', stages: { detected: 'x' } }),
    'Closed: contained. Bounded Response keeps watching.');
  // The undo offered for one control, then new activity flagged, approved and verified in the same incident:
  // the offer came first, so it isn't what happens next (seen in the demo's rehearsal).
  const joined = { status: 'open', stages: { undo_proposed: '2026-11-29T22:51:43Z', detected: '2026-11-29T22:51:51Z',
    assessed: '2026-11-29T22:52:21Z', proposed: '2026-11-29T22:52:39Z', approved: '2026-11-29T22:53:09Z',
    executing: '2026-11-29T22:53:09Z', verified: '2026-11-29T22:53:11Z' } };
  assert.match(nextStep(joined), /^Done: the control holds/);
  assert.deepEqual(pipelineSteps(joined).filter((step) => step.current).map((step) => step.label), ['Verified']);
  assert.ok(!pipelineSteps(joined).some((step) => step.skipped));
  // In order, the offer after the control is what comes next.
  assert.match(nextStep({ status: 'open', stages: { detected: '2026-11-29T22:45:55Z', verified: '2026-11-29T22:46:26Z',
    undo_proposed: '2026-11-29T22:47:28Z' } }), /^Next: your answer to the undo/);
});

test('the model use tab names the hourly cap the instance has (D64), never that there is none', () => {
  const line = hourly({ used: 10, window_minutes: 60, cap: 60 });
  assert.match(line, /^10 model call\(s\) in the last 60 minutes, of 60 an hour/);
  assert.doesNotMatch(line, /no hourly cap/);
  assert.equal(hourly({ used: 0, window_minutes: 60 }), '0 model call(s) in the last 60 minutes.');
});

test('the model use tab says today’s use, and once spent when it frees and what raises it (FINAL-02)', () => {
  const today = { known: true, calls: 12, call_limit: 100, tokens: 140000, token_limit: 1000000, spent: false,
    settings: '[watch] model_calls_per_day and model_tokens_per_day' };
  assert.equal(daily(today), '12 of 100 calls and 140000 of 1000000 tokens today (UTC). Once it is spent, no model is '
    + 'called until 00:00 UTC.');
  assert.equal(daily({ ...today, calls: 100, spent: true }), '100 of 100 calls and 140000 of 1000000 tokens today (UTC). '
    + 'Spent: no model is called until 00:00 UTC, by the watch or by you; [watch] model_calls_per_day and '
    + 'model_tokens_per_day raise it.');
  assert.match(daily({ ...today, known: false, spent: true }), /can’t be read from the store/);
  assert.equal(daily(null), '');
});

test('the incident summary follows the current activity even without an open incident', () => {
  const closed = { status: 'closed', outcome: 'contained', stages: {} };
  for (const incident of [null, closed]) {
    assert.equal(nextStep(incident, { kind: 'wait' }), 'Your turn: approve or reject it under Needs your decision.');
    for (const kind of ['down', 'off', 'busy']) {
      assert.equal(nextStep(incident, { kind, text: 'Current status' }), 'Current status');
    }
  }
});

test('the review shortcut follows the pending response, undo or repair and disappears otherwise', () => {
  const response = { status: 'completed', proposal: { approval_required: true }, operator_choice: null };
  const restore = { status: 'proposed', proposal: { kind: 'undo' } };
  const waiting = { activity: { kind: 'wait' }, response, restore };
  assert.deepEqual(reviewDestination(waiting), { id: 'your-turn-panel', label: 'Your turn: the proposal' });
  for (const done of [{ ...response, operator_choice: 'approve' }, { ...response, operator_choice: 'policy' },
    { ...response, status: 'stale_evidence' }, { ...response, proposal: { approval_required: false } }]) {
    assert.deepEqual(reviewDestination({ ...waiting, response: done }), { id: 'your-turn-panel', label: 'Your turn: the undo' });
    assert.equal(reviewDestination({ ...waiting, response: done, restore: {} }), null);
  }
  assert.deepEqual(reviewDestination({ activity: { kind: 'wait' }, restore: {
    status: 'proposed', proposal: { kind: 'repair' } } }), { id: 'your-turn-panel', label: 'Your turn: the repair' });
  for (const kind of ['scan', 'down', 'busy', 'off']) {
    assert.equal(reviewDestination({ ...waiting, activity: { kind } }), null);
  }
  assert.equal(reviewDestination({}), null);
});

test('the map joins the connector topology with its state, and knows no system', () => {
  const model = mapModel({ map: { topology: TOPOLOGY, now: view(false), after: null, caption: null } });
  assert.equal(model.title, 'Kiosk map');
  assert.deepEqual(Object.keys(model.nodes), ['kiosk', 'sales']);
  assert.deepEqual(model.nodes.sales.counts, ['12 sales']);
  assert.deepEqual(model.nodes.kiosk.classes, []);  // a node without state is drawn plain
  assert.deepEqual(model.edges.map((item) => item.id), ['feed']);  // a path to an unknown node is dropped
  assert.deepEqual([edge(model, 'feed').classes, edge(model, 'feed').label], [['active'], 'sales']);
  assert.equal(model.summary, 'The sales feed runs.');
  assert.equal(model.caption, null);
  assert.equal(model.previewable, false);
  const empty = mapModel({});
  assert.deepEqual([empty.nodes, empty.edges, empty.summary], [{}, [], '']);
});

test('the effect of approval shows the after state only when asked', () => {
  const data = { map: { topology: TOPOLOGY, now: view(false), after: view(true, true), caption: 'If you approve: pause the feed' } };
  const now = mapModel(data);
  assert.equal(now.caption, null);
  assert.equal(now.previewable, true);
  assert.ok(!edge(now, 'feed').classes.includes('preview'));
  const preview = mapModel(data, { effect: true });
  assert.equal(preview.caption, 'If you approve: pause the feed');
  assert.deepEqual(edge(preview, 'feed').classes, ['stopped', 'preview']);
  assert.deepEqual(preview.nodes.sales.badges, ['paused']);
  assert.equal(preview.summary, 'The sales feed is paused.');
});

test('a path label fits beside its path, cut at words, never over its nodes (FIX-18)', () => {
  // The warehouse's restricted uploads path: a level gap of 108 between two nodes.
  const place = labelPlace([432, 198, 540, 198], "helper's archive flow restricted");
  assert.deepEqual(place.lines, ["helper's", 'archive flow', 'restricted']);
  for (const line of place.lines) assert.ok(line.length * 6.2 <= 108 - 12 || !line.includes(' '));
  assert.equal(place.anchor, 'middle');
  assert.equal(place.x, 486);
  assert.equal(place.y, 198 - 7 - 2 * 12);  // stacked upward, the last line just above the path
  assert.deepEqual(labelPlace([432, 198, 540, 198], 'uploads').lines, ['uploads']);
  assert.equal(labelPlace([432, 198, 540, 198], 'uploads').y, 191);
  assert.deepEqual(labelPlace([356, 165, 356, 86], 'lane A'), { x: 364, y: 129.5, anchor: 'start', lines: ['lane A'] });
  assert.deepEqual(labelLines('', 100), []);
  assert.deepEqual(labelLines('a-very-long-single-word-label', 40), ['a-very-long-single-word-label']);
});

test('the three modes show which is on, and bounded autonomy needs the store', () => {
  const on = modeView({ mode: 'observe_only', store_available: true });
  assert.deepEqual(on.map((item) => [item.mode, item.pressed, item.disabled]), [
    ['bounded_autonomy', false, false], ['approval_only', false, false], ['observe_only', true, false]]);
  assert.equal(modeView({ mode: 'approval_only', store_available: false })[0].disabled, true);
  // D78: a real system's standing allows only the modes it has earned, and the button says why
  const real = modeView({ mode: 'observe_only', store_available: true, allowed_modes: ['observe_only'],
    standing: { reason: 'observing, day 2 of 7' } });
  assert.deepEqual(real.map((item) => [item.disabled, item.title]), [
    [true, 'observing, day 2 of 7'], [true, 'observing, day 2 of 7'], [false, '']]);
  assert.deepEqual(writeState({ writes_allowed: true }).text, 'allowed');
  for (const [block, text] of [['observe_only', 'Observe only'], ['lease', 'another instance writes'],
    ['reconciling', 'reconciling a write'], ['no_store', 'no store: observing'], ['other', 'refused']]) {
    const state = writeState({ writes_allowed: false, write_block: block, write_refusal: 'Because.' });
    assert.deepEqual([state.text, state.title, state.ok], [text, 'Because.', false]);
  }
});

test('the header names the step of the loop', () => {
  assert.equal(stageText('investigating'), 'Investigation analyzing');
  assert.equal(stageText('waiting'), 'waiting for you');
  assert.equal(stageText('following_up'), 'following up its last action');
  assert.equal(stageText(undefined), 'Detection watching');
});

test("the Now line names the analyses running beside the page's (SPEED-4)", () => {
  assert.equal(besideText([]), '');
  assert.equal(besideText(undefined), '');
  assert.equal(besideText([{ incident_id: 'INC-1', agent: 'investigation' }, { incident_id: 'INC-2', agent: 'response' }]),
    'Also analyzing, beside it: INC-1 (the Investigation agent); INC-2 (the Response agent)');
});

test('the system tab reads the connector, the watch, detection and the operations', () => {
  const model = systemModel({
    connector: { id: 'kiosk', title: 'Kiosk', contract: '1.x', deployment: 'abcdef0123456789', compatible: true, status: 'connected' },
    watch: { interval_seconds: 5, analyze_headless: true },
    detection: { state: 'learning', learned_seconds: 40.4, warmup_seconds: 120, intervals: 8, series_learned: 3,
      limits: [{ id: 'L1', series: 'bytes', title: 'Uploads above 1 MiB a minute' }],
      recent: [{ anomaly_id: 'ANOM-000000000001', rule: 'A4', summary: 'uploads reached 6.0 MiB a minute' },
        { anomaly_id: 'ANOM-000000000002', rule: 'A1', summary: 'a new flow' }] },
    operations: { lease: { held: false, other_expires_at: null }, reconcile_pending: true,
      recent: [{ operation_id: 'OP-1', kind: 'control', action: 'restrict_network_flow', state: 'reconciled',
        verdict: 'not_applied', authorized_by: 'operator', detail: 'nothing changed', control_event_id: null }] },
  });
  assert.deepEqual(model.connector[0], ['System', 'Kiosk']);
  assert.equal(model.paused, false);
  assert.deepEqual(model.watch[0], ['Instance', 'running']);
  const paused = systemModel({ paused: true });
  assert.equal(paused.paused, true);
  assert.match(paused.watch[0][1], /^disabled: it scans, analyzes and sends nothing/);
  assert.equal(model.connector[3][1], 'run abcdef01…');
  assert.equal(model.connector.length, 5);  // no manifest row for a connector without one
  const pinned = (lock) => systemModel({ connector: { pinned: lock !== null, lock } }).connector[5];
  assert.deepEqual(pinned('the local lock (reviewed by Ana on 2026-11-19)'),
    ['Manifest', 'pinned in the local lock (reviewed by Ana on 2026-11-19)']);
  assert.deepEqual(pinned(null), ['Manifest', 'not pinned: observing only, every grant refused']);
  assert.match(model.watch[2][1], /no dashboard open/);
  assert.match(model.detection[0][1], /^learning: 40 of 120 seconds \(8 scans\)/);
  assert.equal(model.detection[2][1], 'L1: Uploads above 1 MiB a minute');
  assert.deepEqual(model.anomalies.map((item) => [item.id, item.rule]), [
    ['ANOM-000000000002', 'A1 first seen'], ['ANOM-000000000001', 'A4 over a reviewed limit']]);
  assert.equal(model.lease, 'not held: this instance observes only');
  assert.equal(model.reconciling, true);
  assert.deepEqual([model.operations[0].what, model.operations[0].outcome, model.operations[0].event],
    ['control: Restrict network flow', 'reconciled after a restart: not applied', '–']);
  assert.equal(systemModel({}).detection[0][1].startsWith('learning'), true);
});

test('the system tab shows what the runtime folder keeps, by part, and the limits (RUN-1)', () => {
  assert.deepEqual(storageRows(undefined), [['Storage', 'not measured yet']]);
  const rows = storageRows({
    parts: { store: { bytes: 2 * 1024 * 1024, files: 1 }, reports: { bytes: 512, files: 1 },
      audit: { bytes: 3 * 1024 * 1024 + 1, files: 3 }, log: { bytes: 0, files: 0 } },
    rows: { incidents: 12, action_requests: 30, decisions: 7 },
    limits: { incidents: '200 kept', requests: '500 kept', journal: '10 MB a file', log: '5 MB a file' } });
  assert.deepEqual(rows.slice(0, 4), [['Store', '2.0 MB'], ['Reports journal', '512 B'],
    ['Audit journal', '3.0 MB in 3 files'], ['Instance log', '0 B']]);
  assert.deepEqual(rows[4], ['Kept', '12 incidents, 30 requests, 7 decisions']);
  assert.match(rows[5][1], /^incidents 200 kept; requests 500 kept; journals 10 MB a file; log 5 MB a file$/);
  assert.equal(systemModel({ store: {} }).storage[0][0], 'Storage');
});

test('Controls say what keeps the instance from acting, with the one command that fixes each (USE-2)', () => {
  assert.deepEqual(readinessItems({}), []);
  assert.deepEqual(readinessItems({ readiness: { blockers: [{ key: 'approval_only', stops: 'acting automatically',
    words: 'its mode is Approval only', fix: 'bounded-agent mode shop bounded' }] } }),
  [{ title: 'Not acting automatically', words: 'its mode is Approval only', fix: 'bounded-agent mode shop bounded' }]);
});

test('the notification channels show their kind, host and outcomes, never a secret (FINAL-03)', () => {
  assert.equal(notifyModel(undefined).on, false);
  assert.match(notifyModel({ on: false }).words, /\[notify\] table/);
  const model = notifyModel({ on: true, batch_seconds: 30, per_hour: 12, queued: 2, channels: [
    { channel: 'webhook', to: 'https://hooks.example.com', sent: 3, failed: 1, dropped: 1, last_error: 'the webhook answered 500' },
    { channel: 'desktop', to: 'this computer', sent: 0, failed: 0 }] });
  assert.match(model.words, /every 30 seconds, at most 12 messages a channel an hour; 2 to send/);
  assert.deepEqual(model.rows[0], { channel: 'webhook', to: 'https://hooks.example.com', sent: '3', failed: '1 (1 dropped)',
    last: 'failed: the webhook answered 500' });
  assert.equal(model.rows[1].last, '–');
});

test('an incident’s report downloads as the report command writes it (USE-3)', () => {
  assert.deepEqual(reportLinks('INC-0A1B2C3D', 'signin'), { markdown: '/api/incidents/INC-0A1B2C3D/report?format=md',
    json: '/api/incidents/INC-0A1B2C3D/report?format=json', command: 'bounded-agent report signin INC-0A1B2C3D' });
  assert.equal(reportLinks('INC-1', undefined).command, 'bounded-agent report <system> INC-1');
});

test('a flag is marked expected from its incident, and the Policy view shows what it suggests (USE-5)', () => {
  assert.deepEqual(markChoices(['evt-000001', 'evt-000002', 'evt-000001', null], 'signin'),
    { ids: ['evt-000002', 'evt-000001'], command: 'bounded-agent expected signin <event-id> --reason TEXT' });
  assert.deepEqual(markChoices(undefined, undefined).ids, []);
  const [row, refused] = additionsModel({ suggestions: [
    { rule: 'S2', except: { 'detail.address': '192.0.2.10' }, left_out: 3, window_minutes: 60, marks: ['EXP-1', 'EXP-2'],
      refused: null, change: { rule: 'S2', except: [{ 'detail.address': '192.0.2.10' }] } },
    { rule: 'R4', except: { event_type: 'http_request' }, left_out: 0, window_minutes: 60, marks: ['EXP-3'],
      refused: 'it names no client, account or flow, so it would quiet the whole rule', change: null }] });
  assert.equal(row.fields, 'detail.address=192.0.2.10');
  assert.equal(row.leftOut, '3 in the last 60 minutes');
  assert.match(row.words, /^Add to rule S2's except list: /);
  assert.match(refused.words, /^Not suggested: it names no client/);
  assert.deepEqual(additionsModel(undefined), []);
});

test('Trends show each day and the total, as the terminal does (USE-6)', () => {
  const model = trendsModel({ days: ['2026-12-03', '2026-12-04'], flags: { S1: [2, 3] }, anomalies: {},
    ended: { automatic: [0, 1], approved: [1, 0], rejected: [0, 0], expired: [0, 1], recommendation: [0, 0], denied: [0, 0] },
    times: { to_proposal: [12.5, null], to_answer: [null, 40] }, follow_ups: { activity_stopped: [0, 1] },
    model: { calls: [4, 6], tokens: [9000, 12000], note: 'No daily model budget is set.' },
    totals: { ended: { automatic: 1, approved: 1, expired: 1 }, times: { to_proposal: 12.5, to_answer: 40 }, model: { calls: 10, tokens: 21000 } },
    mostly_expected: ['S1'] });
  assert.deepEqual(model.head, ['', '12-03', '12-04', 'Total']);
  assert.deepEqual(model.flags, [['S1', '2', '3', '5']]);
  assert.deepEqual(model.ended[0], ['ran automatically', '0', '1', '1']);
  assert.deepEqual(model.ended[3], ['expired unanswered', '0', '1', '1']);
  assert.deepEqual(model.times[0], ['Flag to a proposal', '12.5 s', '–', '12.5 s']);
  assert.deepEqual(model.followUps, [['activity stopped', '0', '1', '1']]);
  assert.deepEqual(model.model[0], ['Calls', '4', '6', '10']);
  assert.deepEqual(model.mostly, ['S1']);
  assert.deepEqual(trendsModel(undefined).flags, []);
});

test('an option that may cut an unreviewed flow says so, and one that cuts none says nothing', () => {
  const proposal = { flow_review: { status: 'ok', options: {
    narrow: { flows: [], ids: [], note: null },
    broad: { flows: ['a/b > c'], ids: ['E-0000000001'], note: 'May interrupt an unreviewed flow: a/b > c.' } } } };
  assert.equal(unreviewed(proposal, 'narrow'), null);
  assert.equal(unreviewed(proposal, 'broad').note, 'May interrupt an unreviewed flow: a/b > c.');
  assert.equal(unreviewed({}, 'broad'), null);
});

test('what could be undone says what stands in the way, when it ends and who applied it', () => {
  assert.equal(candidateWords({ kind: 'repair' }), 'A service has failed.');
  assert.equal(candidateWords({ kind: 'rollback', reverses: 'limit', target: 'x', origin: 'outside', needed_by: ['mission'] }),
    'Limit on x is in effect, applied outside Bounded Response. Undo first what needs it: the mission.');
  assert.match(candidateWords({ kind: 'rollback', reverses: 'limit', target: 'x', origin: 'agent', ends_at: '2026-11-24T10:00:00Z' }),
    /is in effect, and ends by itself at /);
});

test('the page title counts what waits for a person', () => {
  const waits = { response: { status: 'completed', proposal: { approval_required: true } },
    inbox: { waiting: [{}, {}] }, restore: { status: 'proposed' } };
  assert.equal(waitingCount(waits), 4);
  assert.equal(pageTitle(waits), '(4) Bounded Response dashboard');
  assert.equal(pageTitle({ response: { status: 'completed', proposal: { approval_required: true }, operator_choice: 'policy' } }),
    'Bounded Response dashboard');
});

test('a proposal on a shorter window says how much it compared', () => {
  const made = (minutes) => ({ window_start: '2026-11-24T10:00:00Z', window_end: new Date(Date.parse('2026-11-24T10:00:00Z') + minutes * 60000).toISOString() });
  assert.equal(windowNotice(made(15)), 'It compared the last 15 minutes of the run.');
  assert.equal(windowNotice(made(60)), null);
  assert.equal(windowNotice({}), null);
  assert.equal(evidenceNotice({ ...made(15), observed_comparison: { history: 'incomplete' } }),
    'The event history is incomplete, so no control is eligible. It compared the last 15 minutes of the run.');
});

test('activity already answered is named on the card', () => {
  assert.equal(answeredNotice({ observed_comparison: { answered: [] } }), null);
  assert.match(answeredNotice({ observed_comparison: { answered: [{ unit: 'client 198.51.100.7', action: 'limit' }] } }),
    /^Already answered, so left out: client 198\.51\.100\.7 \(Limit\)\./);
});

test('a cautioned option is listed after the others, and its rank stays', () => {
  const proposal = { observed_comparison: { candidates: [{ action: 'watch', disruption_rank: 0 }, { action: 'limit', disruption_rank: 1 },
    { action: 'block', disruption_rank: 2 }] }, precedents: { order: ['watch', 'block', 'limit'],
    options: [{ action: 'limit', summary: 'rejected once', caution: { kind: 'rejected' } }] } };
  assert.deepEqual(listed(proposal).map((item) => [item.action, item.disruption_rank]), [['watch', 0], ['block', 2], ['limit', 1]]);
  assert.equal(past(proposal, 'limit').summary, 'rejected once');
  assert.equal(past(proposal, 'block'), null);
  assert.deepEqual(listed({ observed_comparison: { candidates: [{ action: 'limit' }] } }).map((item) => item.action), ['limit']);
  assert.deepEqual(listed(null), []);
});

test('the system tab shows what a person could consider changing, and never as done', () => {
  const model = historyModel({ available: true, suggestions: [{ action: 'limit', label: 'Limit one client', verified: 5, incidents: 3,
    needs_decision: true, change: 'needs a decision', precedents: ['DEC-1'] }] });
  assert.equal(model.suggestions[0].decision, true);
  assert.match(model.suggestions[0].words, /5 times in 3 incidents/);
  assert.deepEqual(historyModel({ available: false, problem: 'disk full' }).rows, [['Decision history', 'not kept: disk full; nothing runs automatically']]);
  assert.deepEqual(historyModel().suggestions, []);
});

test('a decision reads as what it was and what came of it', () => {
  const rows = Object.fromEntries(decisionModel({ created_at: '2026-11-24T12:00:00+00:00', selected_by: 'trusted_code', action: 'limit',
    target: '198.51.100.7', acts_on: [{ client: '198.51.100.7', process: null }], flags: [{ rule: 'S1', count: 6 }], anomalies: [],
    gate: { outcome: 'approval', reason: 'always needs you' }, automatic: { authorized: false, reason: 'off' },
    answer: { choice: 'rejected', source: 'terminal', reason: 'Not now' }, state: 'rejected', caution: { kind: 'rejected', at: '2026-11-24T12:01:00+00:00' },
    came_back: 'not_applicable' }));
  assert.match(rows.Decided, /by trusted code$/);
  assert.equal(rows.For, '198.51.100.7 / ?');
  assert.equal(rows.Flags, 'S1 (6)');
  assert.match(rows.Answer, /from the terminal: "Not now"/);
  assert.match(rows['Counts against it'], /^you rejected it/);
  assert.equal(rows.Outcome, '–');
});

test('an option may be chosen for any target the evidence names but the one proposed', () => {
  const proposal = { action: 'limit', target: 'a' };
  assert.deepEqual(choices({ action: 'limit', target: 'a', targets: ['a', 'b'] }, proposal), ['b']);
  assert.deepEqual(choices({ action: 'disable', target: 'x', targets: ['x', 'y'] }, proposal), ['x', 'y']);
  assert.deepEqual(choices({ action: 'limit', target: 'a' }, proposal), []);
  assert.deepEqual(choices({ action: 'block', target: 'z' }, proposal), ['z']);
});

test('a proposal on part of its window says so, and a whole one says nothing', () => {
  const held = (history) => evidenceNotice({ observed_comparison: { history } });
  assert.match(held('part_window'), /no longer holds this window's oldest events/);
  assert.match(held('incomplete'), /incomplete/);
  assert.equal(held('whole_window'), null);
  assert.equal(held('whole_run'), null);
  assert.equal(evidenceNotice({ observed_comparison: {} }), null);  // a connector that judges a whole run
});

test('the system tab shows the flow graph, the pinned map, the drift and offers to map again', () => {
  const idle = flowmapModel({ graph: null, pinned: { status: 'none', detail: 'No reviewed map.' }, drift: null,
    mapper: { status: 'idle' } });
  assert.equal(idle.label, 'Map this system');
  assert.equal(idle.offer, false);
  assert.match(idle.rows[3][1], /only when you ask: up to 4 model calls/);
  const drifting = flowmapModel({
    graph: { flows: 5, approved: 3, suspicious: 1, nodes: 7, links: 0, updated_at: '2026-11-19T12:00:00+00:00' },
    pinned: { status: 'pinned', reviewed_on: '2026-11-20', functions: ['Partner sync'] },
    drift: { pinned: true, flows: 1, nodes: 1, flow_labels: ['a/b > c'], offer: true },
    mapper: { status: 'completed', finished_at: '2026-11-19T12:01:00+00:00', functions: [{ label: 'Partner sync' }],
      todo: 4, usage: { calls: 1, call_limit: 4 }, draft: 'drafts/portal/map.json' } });
  assert.equal(drifting.label, 'Map again');
  assert.deepEqual(drifting.drift, ['a/b > c']);
  assert.match(drifting.rows[2][1], /1 flow\(s\) and 1 node\(s\) the pinned map lacks/);
  assert.match(drifting.rows[3][1], /1 business functions, 4 item\(s\) to review; 1 of 4 model calls/);
  assert.equal(drifting.draft.where, 'drafts/portal/map.json');
});

test('the card says what each option counters, from D3FEND, and that a technique is no proof', () => {
  const proposal = { techniques: {
    techniques: [{ id: 'T1110', name: 'Brute Force', basis: 'tag', from: ['S1', 'S2'] },
      { id: 'T1078', name: 'Valid Accounts', basis: 'hypothesis', from: ['the Investigation agent'] }],
    options: { rate_limit_logins: { counters: [], in_part: ['T1110'], leaves_open: ['T1078'] },
      continue_monitoring: { counters: [], in_part: [], leaves_open: [] } } } };
  assert.deepEqual(techniquesSeen(proposal), ['T1110 Brute Force (S1, S2)', 'T1078 Valid Accounts (hypothesis)']);
  assert.equal(counters(proposal, 'rate_limit_logins'), 'in part T1110; leaves open T1078');
  assert.equal(counters(proposal, 'continue_monitoring'), null);
  assert.equal(counters({}, 'rate_limit_logins'), null);
  assert.deepEqual(techniquesSeen({}), []);
});

test('SPEED-1: each step says how long it took, and the incident its totals', () => {
  assert.equal(seconds(0.42), '0.4 s');
  assert.equal(seconds(12.4), '12 s');
  assert.equal(seconds(125), '2 min 05 s');
  assert.equal(seconds(undefined), '');
  const incident = { timing_summary: { stages: { flagged: 1.2, settled: 6, investigation: 9.5, response: 7, gate: 0.01 },
    to_decision: 24.2, to_verified: 27 } };
  assert.equal(stepSeconds(incident, 'detected'), '1.2 s');
  assert.equal(stepSeconds(incident, 'assessed'), '16 s');
  assert.equal(stepSeconds(incident, 'proposed'), '7.0 s');
  assert.equal(stepSeconds(incident, 'executing'), '');
  assert.equal(stepSeconds({}, 'detected'), '');
  assert.equal(timingLine(incident), 'Timing: flag to a decision in 24 s, to a verified control in 27 s.');
  assert.equal(timingLine({}), '');
});

test('DASH-2: the agents’ steps, as rows of plain text', () => {
  const rows = stepRows({ incident_id: 'INC-1', items: [
    { at: '2026-12-02T12:00:00+00:00', agent: 'detection', text: 'flagged by rule S1' },
    { at: '2026-12-02T12:00:01+00:00', agent: 'nobody', text: '<b>x</b>' },
    { at: '2026-12-02T12:00:02+00:00', agent: 'gate', text: 42 }] });
  assert.deepEqual(rows.map((row) => [row.agent, row.text]), [['Detection', 'flagged by rule S1'], ['Bounded Response', '<b>x</b>']]);
  assert.deepEqual(stepRows(null), []);
});

test('FIX-13: a request lists the flags that joined it, on the card and in the inbox', () => {
  const proposal = { action_id: 'OP-1', proposal_id: 'DEC-1', action: 'block_client', target: '198.51.100.20',
    approval_required: true, expires_at: '2099-01-01T00:00:00Z' };
  const joined = { count: 3, units: ['198.51.100.21', 'carol'], line: '3 flagged event(s) joined it since' };
  const items = turnItems({
    response: { status: 'completed', proposal, operator_choice: null, joined },
    inbox: { waiting: [{ action_id: 'OP-2', action: 'disable_account', target: 'dana', joined: null }] } });
  assert.deepEqual(items.map((item) => [item.id, item.joined]), [['OP-1', joined], ['OP-2', null]]);
});

test('DASH-4: everything that waits, in one place, and the theme switch', () => {
  const proposal = { action_id: 'OP-1', proposal_id: 'DEC-1', action: 'disable_account', target: 'dana', approval_required: true,
    expires_at: '2099-01-01T00:00:00Z' };
  const items = turnItems({
    response: { status: 'completed', proposal, operator_choice: null, deciding: 'the Response agent' },
    inbox: { waiting: [{ action_id: 'OP-2', action: 'block_client', target: '198.51.100.7', why: ['it always needs approval'] }],
      answering: [{ id: 'OP-2', choice: 'approve' }] },
    restore: { status: 'proposed', proposal: { rollback_id: 'RBK-1', action: 'allow_client', target: '198.51.100.7', kind: 'undo',
      reverses: 'block_client' } } });
  // DASH-11: the card's proposal, still being decided, shows once it can be answered; an answer taken while a step
  // ran says so instead of its buttons
  assert.deepEqual(items.map((item) => [item.kind, item.id]), [['inbox', 'OP-2'], ['undo', 'RBK-1']]);
  assert.equal(items[0].answered, 'approve');
  assert.equal(items[1].answered, null);
  assert.equal(answeredWords('approve'), 'Approved: it runs as soon as the current step ends.');
  assert.match(answeredWords('reject'), /^Rejected: Bounded Response takes it as soon as the current step ends/);
  assert.equal(waitingCount({ response: { status: 'completed', proposal, deciding: 'the Response agent' } }), 0);
  assert.equal(waitingCount({ response: { status: 'completed', proposal } }), 1);
  assert.deepEqual(turnItems({ response: { status: 'completed', proposal: { ...proposal, action: 'continue_monitoring' } } }), []);
  assert.deepEqual(turnItems({ response: { status: 'completed', proposal, operator_choice: 'approve' } }), []);
  assert.deepEqual(turnItems({}), []);
  assert.deepEqual(['auto', 'light', 'dark', 'odd'].map(nextTheme), ['light', 'dark', 'auto', 'auto']);
  assert.equal(themeLabel('auto'), 'Theme: auto');
});

test('DASH-10: the address names a view, and an old tab or a panel goes to its view', () => {
  assert.deepEqual(viewFor('#evidence'), { view: 'evidence', part: null });
  assert.deepEqual(viewFor(''), { view: 'now', part: null });
  assert.deepEqual(viewFor('#your-turn-panel'), { view: 'now', part: 'your-turn-panel' });
  assert.deepEqual(viewFor('#system'), { view: 'controls', part: null });
  assert.deepEqual(viewFor('#map-panel'), { view: 'now', part: 'map-panel' });
  // DASH-12: the old Incidents and Activity log views lead where their content went
  assert.deepEqual(viewFor('#incidents'), { view: 'history', part: null });
  assert.deepEqual(viewFor('#activity'), { view: 'now', part: 'terminal-panel' });
  assert.deepEqual(viewFor('#history'), { view: 'history', part: null });
  assert.deepEqual(viewFor('#nothing-here'), { view: 'now', part: null });
  assert.equal(new Set(VIEW_NAMES).size, VIEW_NAMES.length);
});

test("DASH-10: the System panel shows an open incident's steps, and points to the last one's otherwise", () => {
  const view = { incident_id: 'INC-1', items: [] };
  assert.deepEqual(stepsShown(view, { incident_id: 'INC-1', status: 'open' }), { show: true, last: null });
  assert.deepEqual(stepsShown(view, null), { show: false, last: 'INC-1' });
  assert.deepEqual(stepsShown(null, null), { show: false, last: null });
});


// ----- DASH-12: the console -----

const tick = (seq, time, base, extra = {}) => ({ seq, time, kind: 'scan', text: `${base} · 1 new event`,
  tick: { base, new: 1, flagged: 0 }, ...extra });

test('DASH-12: a stretch of scans folds into one line that counts its time, and freezes when something happens', () => {
  const rows = foldLines([
    tick(1, '2026-12-03T10:00:00Z', 'lab healthy'),
    tick(2, '2026-12-03T10:00:02Z', 'lab healthy'),
    tick(3, '2026-12-03T10:01:44Z', 'lab healthy'),
    { seq: 4, time: '2026-12-03T10:01:45Z', kind: 'alert', text: 'flagged: an upload', incident: 'INC-AAAA0001' },
    tick(5, '2026-12-03T10:01:46Z', 'lab healthy'),
  ]);
  assert.equal(rows.length, 3);
  assert.equal(rows[0].fold, true);
  assert.equal(rows[0].count, 3);
  assert.equal(rows[0].events, 3);
  assert.equal(rows[0].live, undefined);
  assert.equal(foldWords(rows[0]), 'lasted 1m 44s · 3 checks · 3 new events');
  assert.equal(rows[1].fold, false);
  assert.equal(rows[1].incident, 'INC-AAAA0001');
  assert.equal(rows[2].live, true);
  assert.equal(foldWords(rows[2], new Date('2026-12-03T10:02:28Z')), 'running for 42 s · 1 check · 1 new event');
});

test('DASH-12: a wait goes on counting through the flags that come during it, as one line below them', () => {
  const wait = (seq, time) => ({ ...tick(seq, time, 'Your turn: approve'), kind: 'wait', incident: 'INC-AAAA0001' });
  const rows = foldLines([
    wait(1, '2026-12-03T10:00:00Z'),
    { seq: 2, time: '2026-12-03T10:00:01Z', kind: 'alert', text: 'flagged: rng-000002', incident: 'INC-AAAA0001' },
    wait(3, '2026-12-03T10:00:02Z'),
    { seq: 4, time: '2026-12-03T10:00:03Z', kind: 'alert', text: 'flagged: rng-000004', incident: 'INC-AAAA0001' },
    wait(5, '2026-12-03T10:01:00Z'),
  ]);
  assert.deepEqual(rows.map((row) => [row.fold, row.count || null]), [[false, null], [false, null], [true, 3]]);
  assert.equal(rows[2].live, true);
  assert.equal(foldWords(rows[2], new Date('2026-12-03T10:01:30Z')), 'running for 1m 30s · 3 checks · 3 new events');
});

test('DASH-12: a line that repeats soon after is one line that counts the times, at its latest place', () => {
  const join = (seq) => ({ seq, time: `2026-12-03T10:00:0${seq}Z`, kind: 'agent', text: '1 flagged event(s) join the request',
    incident: 'INC-AAAA0001' });
  const flag = (seq) => ({ seq, time: `2026-12-03T10:00:0${seq}Z`, kind: 'alert', text: `flagged: rng-00000${seq}` });
  const rows = foldLines([join(1), flag(2), join(3), flag(4), join(5)]);
  assert.deepEqual(rows.map((row) => [row.text, row.times || 1]), [
    ['flagged: rng-000002', 1], ['flagged: rng-000004', 1], ['1 flagged event(s) join the request', 3]]);
  assert.equal(rows[2].time, '2026-12-03T10:00:05Z');
});

test('DASH-12: a change of status, kind or incident starts a new fold', () => {
  const rows = foldLines([
    tick(1, '2026-12-03T10:00:00Z', 'lab healthy'),
    tick(2, '2026-12-03T10:00:02Z', 'lab healthy · controls: Block'),
    { ...tick(3, '2026-12-03T10:00:04Z', 'Your turn: approve'), kind: 'wait', incident: 'INC-AAAA0001' },
    { ...tick(4, '2026-12-03T10:00:06Z', 'Your turn: approve'), kind: 'wait', incident: 'INC-AAAA0002' },
  ]);
  assert.deepEqual(rows.map((row) => row.count), [1, 1, 1, 1]);
});

test('DASH-12: elapsed time reads as seconds, minutes or hours', () => {
  const from = '2026-12-03T10:00:00Z';
  assert.equal(elapsed(from, new Date('2026-12-03T10:00:09Z')), '9 s');
  assert.equal(elapsed(from, new Date('2026-12-03T10:01:42Z')), '1m 42s');
  assert.equal(elapsed(from, new Date('2026-12-03T11:05:00Z')), '1h 05m');
  assert.equal(elapsed('not a time'), '');
});

test('DASH-12: the overview names the actions with no undo, and a log line about one is marked', () => {
  setLabels({ actions: { restart_order_service: 'Restart the order service' } });
  setPermanent(['restart_order_service']);
  assert.equal(isPermanent('restart_order_service'), true);
  assert.equal(isPermanent('block_one_destination'), false);
  assert.equal(mentionsPermanent('operator approved the repair: Restart the order service'), true);
  assert.equal(mentionsPermanent('restart_order_service -> order-service waits'), true);
  assert.equal(mentionsPermanent('block_one_destination applied'), false);
  setPermanent('not a list');
  assert.equal(isPermanent('restart_order_service'), true);
  setPermanent([]);
});

const closed = (id, outcome, extra = {}) => ({ incident_id: id, title: `Incident ${id}`, status: 'closed', outcome,
  opened_at: '2026-12-03T09:00:00Z', stages: { detected: '2026-12-03T09:00:00Z' }, decisions: [], ...extra });

test('DASH-12: an incident row says its stage, its outcome, and when its change has no undo or lost its undo', () => {
  setPermanent(['restart_order_service']);
  const open = incidentRow({ incident_id: 'INC-1', status: 'open', stages: { detected: 'a', assessed: 'b', proposed: 'c' } });
  assert.equal(open.state, 'open');
  assert.equal(open.stage, 'Proposed');
  assert.equal(stageWords({ stages: { authorized: 'x', detected: 'y' } }), 'Approved by policy');
  const repaired = incidentRow(closed('INC-2', 'restored', { action: 'restrict_network_flow', changes: ['restart_order_service'] }));
  assert.equal(repaired.permanent, true);  // the repair it applied has no undo
  assert.equal(incidentRow(closed('INC-5', 'repair_rejected', { action: 'restart_order_service' })).permanent, false);
  assert.equal(repaired.outcome, 'Restored');
  const lost = incidentRow(closed('INC-3', 'contained', { decisions: [{ action: 'block_one_destination', undo_lost: 'changed since' }] }));
  assert.equal(lost.undoLost, 'changed since');
  assert.equal(lost.permanent, false);
  const rejected = incidentRow(closed('INC-4', 'stood_down', { decisions: [{ action: 'restart_order_service', permanent: true, state: 'rejected' }] }));
  assert.equal(rejected.permanent, false);  // rejected: nothing was changed
  const applied = incidentRow(closed('INC-6', 'contained', { decisions: [{ action: 'restart_order_service', permanent: true, state: 'applied' }] }));
  assert.equal(applied.permanent, true);
  setPermanent([]);
});

test('DASH-12: what waits for you goes first, then the other open incidents', () => {
  const overview = {
    incident: { incident_id: 'INC-OPEN', status: 'open', title: 'Open', stages: { detected: 'a' } },
    analysis: { running: false, beside: [{ incident_id: 'INC-SIDE', title: 'Beside', agent: 'investigation' }] },
    response: { status: 'completed', proposal: { proposal_id: 'P1', action: 'block_one_destination', approval_required: true,
      incident_id: 'INC-OPEN' } },
    inbox: { waiting: [] }, restore: {},
  };
  assert.deepEqual([...waitingByIncident(overview)], [['INC-OPEN', 1]]);
  const listed = [closed('INC-OLD', 'contained'), { incident_id: 'INC-SIDE', title: 'Beside', status: 'open', stages: {}, decisions: [] }];
  const model = boardModel(overview, listed);
  assert.deepEqual(model.needs.map((row) => row.id), ['INC-OPEN']);
  assert.deepEqual(model.active.map((row) => [row.id, row.state]), [['INC-SIDE', 'working']]);
  assert.deepEqual(Object.keys(model), ['needs', 'active']);  // closed ones are in History
});

test('DASH-12: History filters incidents by what came of them and by action', () => {
  setPermanent(['restart_order_service']);
  const incidents = [
    closed('INC-A', 'restored', { permanent: true }),
    closed('INC-B', 'contained', { action: 'block_one_destination', decisions: [{ action: 'block_one_destination', result: 'verified', undo_lost: 'changed since' }] }),
    closed('INC-C', 'monitoring'),
    { ...closed('INC-D', null), status: 'open' },
  ];
  assert.deepEqual(historyRows(incidents).map((row) => row.id), ['INC-A', 'INC-B', 'INC-C', 'INC-D']);
  assert.deepEqual(historyRows(incidents, { which: 'permanent' }).map((row) => row.id), ['INC-A']);
  assert.deepEqual(historyRows(incidents, { which: 'lost' }).map((row) => row.id), ['INC-B']);
  assert.deepEqual(historyRows(incidents, { which: 'open' }).map((row) => row.id), ['INC-D']);
  assert.deepEqual(historyRows(incidents, { which: 'none' }).map((row) => row.id), ['INC-A', 'INC-C']);
  assert.deepEqual(historyRows(incidents, { actionName: 'block_one_destination' }).map((row) => row.id), ['INC-B']);
  setPermanent([]);
});

test('DASH-12: the steps follow the newest unless the viewer scrolled up, and start at the newest for another incident', () => {
  const list = { dataset: {}, scrollHeight: 1000, clientHeight: 300, scrollTop: 0 };
  assert.equal(followsNewest(list, 'INC-1'), true);  // a new incident: at the newest
  list.scrollTop = 700;
  assert.equal(followsNewest(list, 'INC-1'), true);  // at the bottom: it follows
  list.scrollTop = 200;
  assert.equal(followsNewest(list, 'INC-1'), false);  // scrolled up to read: it stays
  assert.equal(followsNewest(list, 'INC-2'), true);  // another incident
});

test('TRUST-1: the signed-in operator\'s line, and nothing with sign-in off', () => {
  assert.equal(operatorLine(''), null);
  const line = operatorLine('cy (viewer)');
  assert.equal(line.text, 'Signed in as cy (viewer)');
  assert.equal(line.role, 'viewer');
  assert.match(line.title, /answers and changes need an approver or an admin/);
  assert.equal(operatorLine('ada (admin)').role, 'admin');
});

test('TRUST-1: the list of operators is kept in the terminal, shown as its command', () => {
  assert.ok(terminalOnly('signin').some((item) => item.command.startsWith('bounded-agent operator add')));
});

test('OPT-5: what is watched closer, waited for or escalated, each with its end', () => {
  const now = new Date('2026-12-06T10:00:00Z');
  assert.deepEqual(observingItems({}, now), []);
  const items = observingItems({
    closer: { subjects: ['198.51.100.7'], percent: 50, until: '2026-12-06T10:10:00Z' },
    wait: { until: '2026-12-06T10:05:00Z' },
    escalated: [{ incident: 'INC-1', reason: 'looks deliberate', held: 2 }],
  }, now);
  assert.deepEqual(items.map((item) => item.end), ['end_closer', 'end_wait', 'clear_escalation']);
  assert.match(items[0].text, /198\.51\.100\.7 flag at 50%/);
  assert.match(items[2].text, /looks deliberate · 2 flagged event\(s\) wait/);
  assert.equal(items[2].incident, 'INC-1');
});
