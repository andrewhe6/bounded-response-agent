// The console's pure functions, run with `node --test tests/js/dashboard.test.mjs` (tests/test_dashboard_warehouse.py
// runs it when Node is installed). No DOM: these modules only build data.

import assert from 'node:assert/strict';
import { test } from 'node:test';

import { actionLabel, countdown, localTime, preconditionLabel, rate, shortId, zoneLabel } from '../../webapp/static/format.js';
import { reviewDestination } from '../../webapp/static/header.js';
import { mapModel } from '../../webapp/static/map.js';
import { nextStep, pipelineSteps } from '../../webapp/static/pipeline.js';

const OPEN = {
  destination: { name: 'archive.example.test', blocked: false },
  flow: { id: 'workstation-07/warehouse-helper>archive.example.test', restricted: false },
  account: { id: 'svc-warehouse-helper', enabled: true },
  workstation: { id: 'workstation-07', connected: true },
  order_intake: { active: 'workstation-07' },
};

function overview(controls = {}, extra = {}) {
  return {
    lab: { last_scan: { controls: { ...structuredClone(OPEN), ...controls }, service_down_event: null }, components: null,
      flagged: [], orders_per_minute: 40, ...extra.lab },
    decision: extra.decision || {},
  };
}

function edge(model, id) {
  return model.edges.find((item) => item.id === id);
}

test('actions read in plain language; unknown names are humanized', () => {
  assert.equal(actionLabel('restrict_network_flow'), "Restrict the helper's archive flow");
  assert.equal(actionLabel('isolate_workstation'), 'Isolate workstation-07');
  assert.equal(actionLabel('something_new'), 'Something new');
  assert.equal(preconditionLabel('order_intake_on_backup (rule C12)'), 'order intake is not on the backup (rule C12)');
  assert.equal(shortId('evt-000042'), 'evt-42');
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
  assert.equal(nextStep(null), 'Nothing needs a response. The agent keeps watching.');
  assert.match(nextStep({ status: 'open', stages: { detected: 'x' } }), /^Next: once the activity settles/);
  assert.equal(nextStep({ status: 'open', stages: { detected: 'x', assessed: 'y', proposed: 'z' } }, { kind: 'wait' }),
    'Your turn: approve or reject below.');
  assert.match(nextStep({ status: 'open', stages: { detected: 'x', verified: 'y' } }), /^Done: the change holds/);
  assert.equal(nextStep({ status: 'closed', outcome: 'contained', stages: { detected: 'x' } }),
    'Closed: contained. The agent keeps watching.');
});

test('the incident summary follows the current activity even without an open incident', () => {
  const closed = { status: 'closed', outcome: 'contained', stages: {} };
  for (const incident of [null, closed]) {
    assert.equal(nextStep(incident, { kind: 'wait' }), 'Your turn: approve or reject below.');
    for (const kind of ['down', 'off', 'busy']) {
      assert.equal(nextStep(incident, { kind, text: 'Current status' }), 'Current status');
    }
  }
});

test('the review shortcut follows the pending response, undo or repair and disappears otherwise', () => {
  const decision = { status: 'completed', proposal: { approval_required: true }, operator_choice: null };
  const restore = { status: 'proposed', proposal: { kind: 'undo' } };
  const waiting = { activity: { kind: 'wait' }, decision, restore };
  assert.deepEqual(reviewDestination(waiting), { id: 'decision-panel', label: 'Review response' });
  for (const done of [{ ...decision, operator_choice: 'approve' }, { ...decision, operator_choice: 'policy' },
    { ...decision, status: 'stale_evidence' }, { ...decision, proposal: { approval_required: false } }]) {
    assert.deepEqual(reviewDestination({ ...waiting, decision: done }), { id: 'restore-panel', label: 'Review undo' });
    assert.equal(reviewDestination({ ...waiting, decision: done, restore: {} }), null);
  }
  assert.deepEqual(reviewDestination({ activity: { kind: 'wait' }, restore: {
    status: 'proposed', proposal: { kind: 'repair' } } }), { id: 'restore-panel', label: 'Review repair' });
  for (const kind of ['scan', 'down', 'busy', 'off']) {
    assert.equal(reviewDestination({ ...waiting, activity: { kind } }), null);
  }
  assert.equal(reviewDestination({}), null);
});

test('the map shows each control as an overlay', () => {
  const calm = mapModel(overview());
  assert.ok(edge(calm, 'lane-a').classes.includes('active') && edge(calm, 'lane-a-backup').classes.includes('idle'));
  assert.equal(calm.summary, 'No control is in effect. Lane A orders come from workstation 07. 40 orders per minute.');
  const blocked = mapModel(overview({ destination: { name: 'archive.example.test', blocked: true } }));
  assert.deepEqual([edge(blocked, 'to-archive').classes, edge(blocked, 'to-archive').label], [['stopped'], 'blocked']);
  const restricted = mapModel(overview({ flow: { ...OPEN.flow, restricted: true } }));
  assert.ok(edge(restricted, 'uploads').classes.includes('limited'));
  const disabled = mapModel(overview({ account: { id: 'svc-warehouse-helper', enabled: false } }));
  assert.deepEqual(disabled.nodes['workstation-08'].badges, ['label sync account disabled']);
  const isolated = mapModel(overview({ workstation: { id: 'workstation-07', connected: false },
    order_intake: { active: 'backup-station-01' } }));
  assert.ok(isolated.nodes['workstation-07'].classes.includes('isolated'));
  assert.ok(edge(isolated, 'lane-a').classes.includes('idle') && edge(isolated, 'lane-a-backup').classes.includes('active'));
  assert.ok(edge(isolated, 'uploads').classes.includes('stopped'));
  assert.match(isolated.summary, /workstation 07 is isolated\. Lane A orders come from the backup station\./);
  const down = mapModel(overview({}, { lab: { last_scan: { controls: OPEN, service_down_event: 'evt-000009' } } }));
  assert.ok(down.nodes['order-service'].classes.includes('down'));
});

test('flagged hosts and paths come from the flags and the proposal flows', () => {
  const model = mapModel(overview({}, {
    lab: { last_scan: { controls: OPEN }, flagged: [{ event_id: 'evt-000004', rule: 'R1', host: 'workstation-07', destination: null }] },
    decision: { proposal: { observed_comparison: { suspicious_flows: [
      { host: 'workstation-07', process: 'warehouse-helper', destination: 'drop.example.test', event_ids: [] }] } } },
  }));
  assert.ok(model.nodes['workstation-07'].classes.includes('flagged'));
  assert.ok(model.nodes['drop.example.test'].classes.includes('flagged'));
  assert.ok(edge(model, 'to-drop').classes.includes('flagged') && edge(model, 'uploads').classes.includes('flagged'));
  assert.ok(!edge(model, 'to-archive').classes.includes('flagged'));
  assert.match(model.summary, /^Flagged: Workstation 07, drop\.example\.test\./);
});

test('the effect of approval previews the simulated controls, and only what changes', () => {
  const after = { ...structuredClone(OPEN), destination: { name: 'archive.example.test', blocked: true } };
  const data = overview({}, { decision: { effect: { action: 'block_one_destination', controls_after: after } } });
  assert.equal(mapModel(data).caption, null);
  const preview = mapModel(data, { effect: true });
  assert.equal(preview.caption, 'If you approve: Block archive.example.test');
  assert.ok(edge(preview, 'to-archive').classes.includes('preview'));
  assert.ok(!edge(preview, 'lane-a').classes.includes('preview'));
  assert.match(preview.summary, /^Preview of approving Block archive\.example\.test\./);
});
