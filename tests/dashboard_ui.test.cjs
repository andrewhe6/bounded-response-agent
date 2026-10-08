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

async function dashboard() {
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
  vm.runInContext(script.replace('__BOOTSTRAP__', JSON.stringify({token:'synthetic-token', cases, live_scenarios:live})), context);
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
  assert.match(ui.node('response-state').textContent, /Contained/);
  assert.match(ui.node('response-outcome').textContent, /Containment verified; cooling preserved/);
  assert.match(ui.node('response-outcome').textContent, /LLM requests: 0/);
  ui.setState(snapshot()); await ui.poll(); assert.equal(ui.node('approval').hidden, true);
  assert.equal(ui.node('response-outcome').textContent, '');
});
