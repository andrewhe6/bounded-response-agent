/* Browser-controller regressions without a browser, HTTP server, or API key.
 * Run with: node --test tests/dashboard_ui.test.cjs
 * The small DOM double covers controller behavior; visual checks use the real GUI.
 */
'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

test('an active backup checkpoint shows its full sequence and keeps containment pending', async () => {
  const ui = await dashboard(), current = pendingApproval();
  current.response.approval = {...current.response.approval, purpose:'containment', status:'consumed',
    steps:['transition_to_backup', 'isolate_endpoint']};
  current.response.evidence = {execution:{steps:[{tool:'transition_to_backup', status:'monitoring', samples:[{}]}]}};
  ui.setState(current); await ui.poll();
  assert.match(ui.node('response-timeline').textContent, /Checkpoint 1\/2.*1 \/ 3.*backup monitoring; containment pending/);
  assert.doesNotMatch(ui.node('response-outcome').textContent, /Containment verified/);
});

test('partial undo and omitted console history are visible without a success claim', async () => {
  const ui = await dashboard(), current = pendingApproval();
  current.response.approval = {...current.response.approval, purpose:'undo', status:'consumed'};
  current.response.evidence = {execution:{steps:[{tool:'transition_to_backup'}, {tool:'isolate_endpoint'}],
    rollback:{manual:true, restoration_verified:false, steps_restored:['isolate_endpoint']}}};
  current.response.outcome = {status:'recovery_failed'};
  current.log_info = {returned:250, total:270, omitted:20};
  ui.setState(current); await ui.poll();
  assert.match(ui.node('response-timeline').textContent, /Approved undo: restoration not verified.*Restored steps: isolate endpoint/);
  assert.match(ui.node('response-outcome').textContent, /Recovery could not be verified/);
  assert.match(ui.node('log-history').textContent, /20 earlier entries omitted/);
  ui.setState(snapshot()); await ui.poll();
  assert.doesNotMatch(ui.node('log-history').textContent, /omitted/);
});

class Node {
  constructor(tag = 'div') {
    this.tag = tag; this.children = []; this.value = ''; this.scrollHeight = 0;
    this.scrollTop = 0; this.clientHeight = 0; this.listeners = new Map(); this.hidden = false;
  }
  set textContent(value) { this.text = String(value); this.children = []; }
  get textContent() { return (this.text || '') + this.children.map(child => child.textContent).join(''); }
  append(...children) {
    this.children.push(...children);
    if (this.tag === 'select' && !this.value) this.value = children[0].value;
  }
  replaceChildren(...children) { this.text = ''; this.children = children; }
  addEventListener(name, callback) { this.listeners.set(name, callback); }
  removeAttribute(name) { delete this[name]; }
  showModal() { this.open = true; }
  close() { this.open = false; }
}

function snapshot(overrides = {}) {
  return { server:'ready', resetting:false,
    configuration:{configured:true, model:'synthetic-model', message:'Synthetic settings.', max_output_tokens:800},
    logs:[], job:{id:'idle', action:null, case:null, status:'idle', stage:'Ready', current_tool:null, tools:[], results:[],
      completed_tools:0, expected_tools:0, api_requests:0, input_tokens:0, output_tokens:0, total_tokens:0, usage_available:true},
    ...overrides };
}
function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promise, resolve, reject};
}
const reply = data => ({ok:true, json:async () => data});

test('corrected tool evidence and updated result warnings refresh without another row', async () => {
  const ui = await dashboard(), current = snapshot();
  current.job = {...current.job, id:'foundation', action:'live', case:'mvp-egress', status:'running',
    tools:[{case:'mvp-egress', name:'get_response_context', arguments:'{}', result:'incomplete progress'}],
    results:[{case:'mvp-egress', status:'completed', final_answer:'Checked comparison.'}]};
  ui.setState(current); await ui.poll();
  ui.node('tools').children[0].open = true;
  current.job.tools[0].result = 'final returned evidence';
  current.job.results[0].trace_warning = 'Trace could not be saved; session only.';
  ui.setState(current); await ui.poll();
  assert.match(ui.node('tools').textContent, /final returned evidence/);
  assert.doesNotMatch(ui.node('tools').textContent, /incomplete progress/);
  assert.equal(ui.node('tools').children[0].open, true);
  assert.match(ui.node('results').textContent, /Trace could not be saved; session only/);
  assert.equal(ui.node('results').children.length, 1);
});

test('the overview prioritizes the current decision and keeps undo separate from containment', async () => {
  const ui = await dashboard(), current = pendingApproval();
  ui.setState(current); await ui.poll();
  assert.equal(ui.node('overview-title').textContent, 'Review the response');
  assert.equal(ui.node('overview-link').href, '#approval');
  assert.equal(ui.node('cooling-value').textContent, 'Available');
  assert.equal(ui.node('threat-value').textContent, 'Not satisfied');
  current.response.outcome = {status:'verified'};
  current.response.approval.purpose = 'undo';
  ui.setState(current); await ui.poll();
  assert.equal(ui.node('overview-title').textContent, 'Review the undo');
  assert.match(ui.node('overview-description').textContent, /fresh decision/);
  assert.equal(ui.node('approve').textContent, 'Approve Undo');
  current.job.status = 'running'; current.job.stage = 'Requesting undo review';
  current.response.approval.status = 'consumed';
  ui.setState(current); await ui.poll();
  assert.equal(ui.node('overview-title').textContent, 'Preparing the undo review');
  assert.equal(ui.node('approve').disabled, true);
  current.job.stage = 'Dispatching approved simulation';
  ui.setState(current); await ui.poll();
  assert.equal(ui.node('overview-title').textContent, 'Observe the restoration');
  assert.doesNotMatch(ui.node('overview').className, /success/);
  assert.equal(ui.requests.filter(item => item.url === '/api/run').length, 0);
});

test('readable approval scope preserves the exact bound account and session targets', async () => {
  const ui = await dashboard(), current = pendingApproval();
  current.response.approval.scope = {asset_id:'engineering-ws-01', flow_ids:[], account_id:'synthetic-suspect',
    session_ids:['suspect-session'], backup_provider_id:null};
  ui.setState(current); await ui.poll();
  assert.match(ui.node('approval-scope').textContent, /Account: synthetic-suspect\nSessions: suspect-session/);
  assert.doesNotMatch(ui.node('approval-scope').textContent, /account_id|backup_provider_id/);
  current.response.approval.scope.unrecognized = 'Declared additional scope';
  ui.setState(current); await ui.poll();
  assert.match(ui.node('approval-scope').textContent, /Declared additional scope/);
});

test('a passing backup checkpoint cannot promote the overview to verified containment', async () => {
  const ui = await dashboard(), current = pendingApproval();
  current.job.status = 'running'; current.response.approval.status = 'consumed';
  current.response.state.threat_contained = false;
  current.response.evidence = {execution:{steps:[{tool:'transition_to_backup', status:'checkpoint_verified', samples:[{}, {}, {}]}]}};
  ui.setState(current); await ui.poll();
  assert.equal(ui.node('overview-title').textContent, 'Observe the response');
  assert.doesNotMatch(ui.node('overview').className, /success/);
  assert.equal(ui.node('approve').disabled, true);
  assert.equal(ui.node('response-outcome').hidden, true);
  current.job.status = 'completed';
  current.response.outcome = {status:'verified'};
  current.response.state.threat_contained = true;
  ui.setState(current); await ui.poll();
  assert.equal(ui.node('overview-title').textContent, 'Containment verified');
  assert.match(ui.node('overview').className, /success/);
});

test('rollback and recovery failure retain distinct outcomes and state emphasis', async () => {
  const ui = await dashboard();
  for (const [status, heading, color, cooling] of [
    ['rolled_back', 'State restored after failure', 'warning', true],
    ['recovery_failed', 'Recovery needs review', 'danger', false],
    ['undone', 'Previous state restored', 'info', true]
  ]) {
    const current = pendingApproval(); current.response.approval.status = 'consumed';
    current.response.state.cooling_monitoring_available = cooling;
    current.response.outcome = {status};
    ui.setState(current); await ui.poll();
    assert.equal(ui.node('overview-title').textContent, heading);
    assert.match(ui.node('overview').className, new RegExp(color));
    assert.doesNotMatch(ui.node('overview-title').textContent, /Containment verified/);
    assert.equal(ui.node('cooling-value').textContent, cooling ? 'Available' : 'Interrupted');
  }
});

test('unknown or disconnected state never appears as healthy in the overview', async () => {
  const ui = await dashboard(), current = pendingApproval();
  current.response.state.cooling_monitoring_available = 1;
  current.response.state.threat_contained = 0;
  ui.setState(current); await ui.poll();
  assert.equal(ui.node('cooling-value').textContent, 'Unknown');
  assert.equal(ui.node('threat-value').textContent, 'Unknown');
  assert.match(ui.node('response-state').textContent, /Cooling monitoringUnknown/);
  ui.setTransport(async () => {throw new Error('Synthetic disconnected state');}); await ui.poll();
  assert.equal(ui.node('overview-title').textContent, 'Dashboard disconnected');
  assert.equal(ui.node('approve').disabled, true);
  ui.setTransport(async () => reply(snapshot())); await ui.poll();
  assert.equal(ui.node('overview-title').textContent, 'Ready to plan');
});

test('no-safe-action and rejected proposals direct the operator to evidence without enabling execution', async () => {
  const ui = await dashboard();
  for (const [modelStatus, status, heading] of [
    ['accepted', 'no_safe_action', 'No safe response'],
    ['rejected', 'ok', 'Proposal not accepted'],
    ['provider_error', 'ok', 'Proposal not accepted']
  ]) {
    const current = snapshot(); current.job = {...current.job, action:'live', status:'completed',
      results:[{case:'cooling-egress', status:'completed', model_status:modelStatus, final_answer:'Synthetic checked comparison.',
        workflow:{status, complete:true, recommendation:null, completed_steps:9, required_steps:9}}]};
    ui.setState(current); await ui.poll();
    assert.equal(ui.node('overview-title').textContent, heading);
    assert.equal(ui.node('overview-link').href, '#progress-panel');
    assert.equal(ui.node('approve').disabled, true);
  }
});

async function dashboard(extraBootstrap = {}) {
  const nodes = new Map(), requests = [], timers = new Map();
  let timerId = 0, current = snapshot(), transport = async () => reply(current);
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, new Node(id === 'live-case' ? 'select' : 'div'));
    return nodes.get(id);
  };
  ['all', 'tests', 'live'].forEach(id => { node(id).className = 'run'; });
  const context = vm.createContext({
    document:{getElementById:node, createElement:tag => new Node(tag),
      createTextNode:text => { const value = new Node('text'); value.textContent = text; return value; },
      querySelectorAll:() => [...nodes.values()].filter(value => value.className?.split(' ').includes('run'))},
    console:{info() {}}, Intl, AbortController,
    setTimeout:callback => { timers.set(++timerId, callback); return timerId; },
    clearTimeout:id => timers.delete(id), setInterval:() => {},
    fetch:async (url, options) => { requests.push({url, options}); return transport(url, options); }
  });
  const html = fs.readFileSync(path.join(__dirname, '../bounded_response/dashboard.html'), 'utf8');
  const script = html.match(/<script nonce="__NONCE__">([\s\S]*?)<\/script>/)[1];
  const cases = [{id:'dependent', title:'Suspicious Command Review', prompt:'Synthetic request.', flow:'Inspect evidence.'}];
  const live = [{id:'cooling-egress', title:'External Threat: Preserve Cooling', flow:'Compare responses.'}];
  vm.runInContext(script.replace('__BOOTSTRAP__', JSON.stringify({token:'synthetic-token', cases, live_scenarios:live, ...extraBootstrap})), context);
  await vm.runInContext('poll()', context);
  return {node, nodes, requests, timers, context,
    setState:value => { current = value; }, setTransport:value => { transport = value; },
    poll:() => vm.runInContext('poll()', context),
    start:(action = 'demo') => vm.runInContext(`start('${action}', ${action === 'demo' ? "'dependent'" : 'null'})`, context)};
}

test('idle and reset retain useful placeholders and clear prior evidence', async () => {
  const ui = await dashboard();
  assert.match(ui.node('results').textContent, /Choose a demo/);
  assert.match(ui.node('tools').textContent, /evidence will appear/);
  const completed = snapshot();
  completed.job = {...completed.job, id:'done', action:'demo', status:'completed', case:'dependent',
    results:[{case:'dependent', status:'completed', final_answer:'Returned evidence.'}],
    tools:[{case:'dependent', name:'get_event', arguments:'{}', result:'{}'}]};
  ui.setState(completed); await ui.poll();
  assert.match(ui.node('results').textContent, /Returned evidence/);
  ui.setState(snapshot({job:{...snapshot().job, id:'reset'}})); await ui.start('reset');
  assert.match(ui.node('results').textContent, /Choose a demo/);
  assert.doesNotMatch(ui.node('tools').textContent, /get_event/);
});

test('a stale idle poll cannot unlock a newly accepted job or dispatch a second click', async () => {
  const ui = await dashboard(), stale = deferred(), fresh = deferred();
  let reads = 0;
  ui.setTransport(async url => {
    if (url === '/api/run') return reply({job_id:'accepted'});
    return ++reads === 1 ? stale.promise : fresh.promise;
  });
  const earlier = ui.poll(), start = ui.start();
  await ui.start();
  assert.equal(ui.requests.filter(item => item.url === '/api/run').length, 1);
  stale.resolve(reply(snapshot())); await earlier;
  assert.equal(ui.node('all').disabled, true);
  const running = snapshot(); running.job = {...running.job, id:'accepted', action:'demo', status:'running', case:'dependent'};
  fresh.resolve(reply(running)); await start;
  assert.equal(ui.node('all').disabled, true);
  assert.equal(ui.node('reset').disabled, false);
});

test('connection recovery removes only the connection error and re-enables controls', async () => {
  const ui = await dashboard();
  ui.setTransport(async () => { throw new Error('Synthetic connection failure.'); }); await ui.poll();
  assert.equal(ui.node('server').textContent, 'Disconnected');
  assert.equal(ui.node('live').disabled, true);
  ui.setTransport(async () => reply(snapshot())); await ui.poll();
  assert.equal(ui.node('error').hidden, true);
  assert.equal(ui.node('live').disabled, false);
  ui.setTransport(async url => url === '/api/run' ? {ok:false, json:async () => ({error:'Another run is active.'})} : reply(snapshot()));
  await ui.start();
  assert.match(ui.node('error').textContent, /Another run is active/);
  await ui.poll(); assert.equal(ui.node('error').hidden, false);
});

test('hung status reads time out and permit subsequent polling', async () => {
  const ui = await dashboard();
  ui.setTransport(async (url, {signal}) => new Promise((resolve, reject) => {
    signal.addEventListener('abort', () => { const error = new Error('aborted'); error.name = 'AbortError'; reject(error); });
  }));
  const blocked = ui.poll();
  for (const expire of ui.timers.values()) expire();
  await blocked;
  assert.equal(ui.node('server').textContent, 'Disconnected');
  assert.equal(ui.timers.size, 0);
  ui.setTransport(async () => reply(snapshot())); await ui.poll();
  assert.equal(ui.node('server').textContent, 'Ready · HTTP MCP');
});

test('a timed-out button request is never retried automatically', async () => {
  const ui = await dashboard();
  ui.setTransport(async (url, {signal}) => {
    if (url === '/api/state') return reply(snapshot());
    return new Promise((resolve, reject) => signal.addEventListener('abort', () => {
      const error = new Error('aborted'); error.name = 'AbortError'; reject(error);
    }));
  });
  const start = ui.start(); for (const expire of ui.timers.values()) expire(); await start;
  assert.equal(ui.requests.filter(item => item.url === '/api/run').length, 1);
  assert.match(ui.node('error').textContent, /timed out.*never automatically repeated/);
  assert.equal(ui.node('all').disabled, false);
});

test('confirmation cancellation sends no request and preserves the selected scenario', async () => {
  const ui = await dashboard();
  ui.node('live').listeners.get('click')();
  assert.equal(ui.node('confirmation').open, true);
  assert.match(ui.node('confirm-message').textContent, /cooling-egress.*800 output tokens/);
  ui.node('cancel-live').listeners.get('click')();
  assert.equal(ui.node('confirmation').open, false);
  assert.equal(ui.requests.filter(item => item.url === '/api/run').length, 0);
});

test('live confirmation retains the settings revision reviewed before a later status update', async () => {
  const ui = await dashboard(), current = snapshot();
  current.configuration.configuration_revision = 'a'.repeat(64);
  ui.setState(current); await ui.poll();
  ui.node('live').listeners.get('click')();
  const changed = snapshot(); changed.configuration.configuration_revision = 'b'.repeat(64);
  changed.configuration.model = 'replacement-model';
  ui.setState(changed); await ui.poll();
  assert.match(ui.node('confirm-message').textContent, /synthetic-model/);
  ui.node('confirm-live').listeners.get('click')(); await ui.poll();
  const body = JSON.parse(ui.requests.find(item => item.url === '/api/run').options.body);
  assert.equal(body.configuration_revision, 'a'.repeat(64));
  assert.equal(ui.requests.filter(item => item.url === '/api/run').length, 1);
});

test('default live scenario and observed scenario remain distinct before planning', async () => {
  const ui = await dashboard({default_live_scenario:'mvp-egress', live_scenarios:[
    {id:'cooling-egress', title:'Legacy scenario'}, {id:'mvp-egress', title:'MVP external block'}]});
  assert.equal(ui.node('live-case').value, 'mvp-egress');
  const current = pendingApproval(); current.response.state.scenario_id = 'cooling-egress';
  ui.setState(current); await ui.poll();
  assert.equal(ui.node('observed-scenario').textContent, 'Observed scenario: Legacy scenario');
  assert.equal(ui.node('live-case').value, 'mvp-egress');
  assert.equal(ui.requests.filter(item => item.url === '/api/run').length, 0);
});

test('workflow separates validated predictions, the fresh undo decision, and observed recovery', async () => {
  const ui = await dashboard(), current = pendingApproval();
  current.job.results = [{case:'cooling-egress', status:'completed', model_status:'accepted',
    workflow:{complete:true}, candidates:[{action:'block_external_destination', effective:true, mission_safe:true, eligible:true}]}];
  ui.setState(current); await ui.poll();
  assert.match(ui.node('workflow').textContent, /EvidenceCheckedProposalValidatedDecisionAwaiting decisionOutcomeNot observed/);
  assert.equal(ui.node('review-comparison').hidden, false);
  current.response.outcome = {status:'verified'};
  current.response.approval.purpose = 'undo';
  ui.setState(current); await ui.poll();
  assert.match(ui.node('workflow').textContent, /Undo decisionAwaiting decisionOutcomeAwaiting undo decision/);
  assert.equal(ui.node('review-comparison').hidden, true);
  current.response.approval.status = 'consumed'; current.response.outcome = {status:'rolled_back'};
  ui.setState(current); await ui.poll();
  assert.match(ui.node('workflow').textContent, /OutcomeRestored after failure/);
  assert.doesNotMatch(ui.node('workflow').children.at(-1).className, /success/);
});

test('state details expose exact flows and never infer identity or endpoint health from malformed booleans', async () => {
  const ui = await dashboard(), current = pendingApproval();
  current.response.state = {...current.response.state, active_flow_ids:['required-cooling'], blocked_flow_ids:['external-suspect'],
    endpoint_isolated:0, accounts:{suspect:1}, sessions:{session:null}, provider_health:{backup:'healthy'}};
  ui.setState(current); await ui.poll();
  const detail = ui.node('response-state').textContent;
  assert.match(detail, /Active flowsrequired-coolingBlocked flowsexternal-suspect/);
  assert.match(detail, /EndpointUnknown/);
  assert.match(detail, /suspect: Unknown/); assert.match(detail, /session: Unknown/); assert.match(detail, /backup: Unknown/);
});

test('completed evidence calls with missing evidence show a blocked stage and skip the proposal', async () => {
  const ui = await dashboard(), current = snapshot();
  current.job = {...current.job, id:'missing', action:'live', status:'completed', results:[{case:'cooling-unknown',
    status:'completed', model_status:'not_requested', workflow:{complete:true, status:'insufficient_evidence'}}]};
  ui.setState(current); await ui.poll();
  assert.match(ui.node('workflow').textContent, /EvidenceInsufficient evidenceProposalSkipped/);
  assert.equal(ui.node('workflow').children[0].className, 'warning');
  assert.equal(ui.node('approve').disabled, true);
  assert.equal(ui.requests.filter(item => item.url === '/api/run').length, 0);
});

test('API failure and rejected proposal remain separate from the checked MCP decision', async () => {
  const ui = await dashboard();
  for (const modelStatus of ['rejected', 'provider_error', 'accepted', 'not_requested']) {
    const result = {case:'cooling-egress', status:'completed', final_answer:'MCP evidence retained.', model_status:modelStatus,
      workflow:{complete:true, completed_steps:5, required_steps:5, status:'ok', recommendation:'block_external_destination', human_approval_required:true},
      api_usage:{api_requests:modelStatus === 'not_requested' ? 0 : 1, input_tokens:20, output_tokens:10, total_tokens:30, usage_available:modelStatus !== 'provider_error'},
      model_validation:modelStatus === 'rejected' ? {code:'decision_mismatch'} : null,
      model_error:modelStatus === 'provider_error' ? {error_type:'OpenAIError'} : null,
      model_proposal:modelStatus === 'accepted' ? {recommendation:'block_external_destination', human_approval_required:true} : null};
    ui.context.sampleResult = result;
    const rendered = vm.runInContext("renderResult(sampleResult, 'live')", ui.context);
    assert.match(rendered.textContent, /MCP-validated decision/);
    assert.match(rendered.textContent, /Block the suspicious external destination/);
    assert.match(rendered.textContent, /API requests/);
    assert.match(rendered.textContent, modelStatus === 'accepted' ? /Passed — proposal matches/ : modelStatus === 'not_requested' ? /Skipped/ : /checked MCP decision retained/);
  }
});

test('tool text and console headers remain text and evidence timestamps display HST', async () => {
  const ui = await dashboard(), state = snapshot();
  state.logs = [{id:1, time:'09:00:00 HST', message:'- [MCP evidence] -', kind:'section'},
    {id:2, time:'09:00:00 HST', message:'<script>synthetic</script>', kind:'message'}];
  state.job = {...state.job, id:'evidence', tools:[{name:'get_event', arguments:'{}', result:'2026-09-27T20:06:00Z'}]};
  ui.setState(state); await ui.poll();
  assert.equal(ui.node('logs').children[0].className, 'log-section');
  assert.match(ui.node('logs').textContent, /<script>synthetic<\/script>/);
  assert.match(ui.node('tools').textContent, /10:06:00 AM HST/);
});

function pendingApproval() {
  const current = snapshot();
  current.job = {...current.job, id:'aabbccdd', action:'live', case:'cooling-egress', status:'completed'};
  current.response = {approval:{approval_id:'a'.repeat(32), job_id:current.job.id, status:'pending',
    action:'block_external_destination', asset_id:'engineering-ws-01', destination_ip:'203.0.113.66', flow_id:'external-suspect',
    expires_at:'2026-10-06T20:05:00+00:00'},
    state:{status:'ready', revision:0, cooling_monitoring_available:true, threat_contained:false}};
  return current;
}

test('approval click binds only the displayed run and approval, locks both decisions, and does not retry', async () => {
  const ui = await dashboard(), current = pendingApproval(), accepted = deferred();
  ui.setState(current); await ui.poll();
  assert.equal(ui.node('approve').disabled, false);
  assert.match(ui.node('approval-scope').textContent, /203.0.113.66/);
  ui.setTransport(async url => url === '/api/run' ? accepted.promise : reply(current));
  const first = vm.runInContext("operatorDecision('approve')", ui.context);
  await vm.runInContext("operatorDecision('reject')", ui.context);
  assert.equal(ui.node('approve').disabled, true);
  assert.equal(ui.node('reject').disabled, true);
  const posts = ui.requests.filter(item => item.url === '/api/run');
  assert.equal(posts.length, 1);
  assert.deepEqual(JSON.parse(posts[0].options.body), {action:'approve', approval_id:'a'.repeat(32), job_id:'aabbccdd'});
  current.response.approval.status = 'consumed'; current.job.status = 'running';
  accepted.resolve(reply({job_id:current.job.id})); await first;
  assert.equal(ui.node('approve').disabled, true);
});

test('only a current pending approval enables operator controls; observed results remain separate', async () => {
  const ui = await dashboard();
  for (const status of ['expired', 'rejected', 'revoked', 'consumed', 'invalidated']) {
    const current = pendingApproval(); current.response.approval.status = status;
    ui.setState(current); await ui.poll();
    assert.equal(ui.node('approve').disabled, true); assert.equal(ui.node('reject').disabled, true);
  }
  const mismatch = pendingApproval(); mismatch.response.approval.job_id = 'different';
  ui.setState(mismatch); await ui.poll(); assert.equal(ui.node('approve').disabled, true);
  const completed = pendingApproval(); completed.response.approval.status = 'consumed';
  completed.response.state.threat_contained = true;
  completed.response.outcome = {status:'verified', limitations:[]};
  ui.setState(completed); await ui.poll();
  assert.match(ui.node('response-state').textContent, /Satisfied/);
  assert.match(ui.node('response-outcome').textContent, /Containment verified; cooling preserved/);
  assert.match(ui.node('response-outcome').textContent, /LLM requests: 0/);
  ui.setState(snapshot()); await ui.poll(); assert.equal(ui.node('approval').hidden, true);
  assert.equal(ui.node('response-outcome').textContent, '');
});

test('undo requires a fresh displayed review and sends only the bound action and run IDs', async () => {
  const ui = await dashboard(), current = pendingApproval(), accepted = deferred();
  current.response.approval.status = 'consumed';
  current.response.undo_action_id = 'a'.repeat(32);
  current.response.outcome = {status:'verified', action_id:'a'.repeat(32)};
  ui.setState(current); await ui.poll();
  assert.equal(ui.node('request-undo').disabled, false);
  ui.setTransport(async url => url === '/api/run' ? accepted.promise : reply(current));
  const pending = ui.node('request-undo').listeners.get('click')();
  await ui.node('request-undo').listeners.get('click')();
  const posts = ui.requests.filter(request => request.url === '/api/run');
  assert.equal(posts.length, 1);
  assert.deepEqual(JSON.parse(posts[0].options.body), {action:'request_undo', action_id:'a'.repeat(32), job_id:'aabbccdd'});
  current.response.approval = {...current.response.approval, purpose:'undo', status:'pending', approval_id:'b'.repeat(32),
    warning:'Restoration reopens previous threat access.', restore_state:{accounts:{'synthetic-suspect':true}}};
  accepted.resolve(reply({job_id:current.job.id})); await pending;
  assert.equal(ui.node('request-undo').disabled, true);
  assert.equal(ui.node('approve').textContent, 'Approve Undo');
  assert.match(ui.node('approval-scope').textContent, /reopens previous threat access/);
  await ui.node('request-undo').listeners.get('click')();
  assert.equal(ui.requests.filter(request => request.url === '/api/run').length, 1);
});

test('confirmation binds the fault selected before the run', async () => {
  const ui = await dashboard({faults:{none:'Normal operation', delayed_mission_failure:'Delayed mission failure'}});
  ui.node('fault').value = 'delayed_mission_failure';
  ui.node('live').listeners.get('click')();
  assert.match(ui.node('confirm-message').textContent, /Delayed mission failure/);
  ui.node('fault').value = 'none';
  await ui.node('confirm-live').listeners.get('click')();
  await ui.poll();
  const post = ui.requests.find(request => request.url === '/api/run');
  assert.equal(JSON.parse(post.options.body).fault, 'delayed_mission_failure');
});

test('six alternatives expose rejection reasons, effects, and checkpoint timelines', async () => {
  const ui = await dashboard(), current = pendingApproval();
  const actions = ['continue_monitoring', 'block_external_destination', 'restrict_selected_flows', 'disable_account', 'isolate_workstation', 'transition_to_backup_and_isolate'];
  current.job.results = [{case:'cooling-egress', status:'completed', final_answer:'Synthetic predictions.',
    candidates:actions.map(action => ({action, effective:false, mission_safe:true, eligible:false,
      rejection_reasons:['Declared requirement not contained.'], steps:action === 'continue_monitoring' ? [] : ['isolate_endpoint'], scope:{asset_id:'engineering-ws-01'}}))}];
  current.response.evidence = {execution:{steps:[{tool:'transition_to_backup', status:'checkpoint_verified', samples:[{}, {}, {}]},
    {tool:'isolate_endpoint', status:'verified', samples:[{}, {}, {}]}], rollback:{restoration_verified:true}}};
  ui.setState(current); await ui.poll();
  assert.match(ui.node('results').textContent, /Six alternatives/);
  assert.match(ui.node('results').textContent, /Declared requirement not contained/);
  assert.match(ui.node('results').textContent, /scope and reasons/);
  assert.match(ui.node('response-timeline').textContent, /3 \/ 3 passing samples/);
  assert.match(ui.node('response-timeline').textContent, /Failure rollback: restoration verified/);
});

test('modified state selects its active scenario across tabs and requires Reset for the batch', async () => {
  const ui = await dashboard({live_scenarios:[{id:'cooling-egress', title:'Egress'}, {id:'mvp-identity', title:'Identity'}]}), current = pendingApproval();
  current.response.state = {...current.response.state, modified:true, scenario_id:'mvp-identity'};
  ui.setState(current); await ui.poll();
  assert.equal(ui.node('live-case').value, 'mvp-identity');
  assert.equal(ui.node('live-case').disabled, true);
  assert.equal(ui.node('all').disabled, true);
  assert.equal(ui.node('reset').disabled, false);
  assert.match(ui.node('response-state').textContent, /Reset before switching/);
});

test('response fault presets are hidden for monitoring and unavailable-action scenarios', async () => {
  const ui = await dashboard({live_scenarios:[{id:'cooling-egress', title:'Egress'}, {id:'mvp-monitor', title:'Observe'}],
    faults:{none:'Normal', delayed_mission_failure:'Delayed failure', backup_failure:'Backup failure'},
    fault_scenarios:{delayed_mission_failure:['cooling-egress'], backup_failure:['mvp-backup']}});
  assert.equal(ui.node('fault').children.length, 2);
  ui.node('live-case').value = 'mvp-monitor';
  ui.node('live-case').listeners.get('change')();
  assert.equal(ui.node('fault').children.length, 1);
  assert.equal(ui.node('fault').children[0].value, 'none');
});
