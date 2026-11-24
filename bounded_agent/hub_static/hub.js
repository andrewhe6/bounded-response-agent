// The hub (Q22a): every attached system's instance on one page. It reads /api/systems every two seconds and
// sends only Approve, Reject (with an optional reason), Dismiss and Disable or Enable; the hub reaches each instance
// with that instance's own token, which never comes to this page.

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

async function post(path, body) {
  const reply = await fetch(path, { method: 'POST', headers: HEADERS, body: JSON.stringify(body) });
  const data = await reply.json().catch(() => ({}));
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
    h('p', null,
      h('button', { type: 'button', onclick: () => post('/api/answer', { system, id: item.id, choice: 'approve' }) },
        'Approve'),
      h('button', { type: 'button', class: 'ghost', onclick: async () => {
        const reason = await askReason(item);
        if (reason === null) return;
        await post('/api/answer', { system, id: item.id, choice: 'reject', ...(reason ? { reason } : {}) });
      } }, 'Reject')));
}

// Z1d: what expired unanswered, until it is dismissed (at most a day).
function expired(system, item) {
  return h('div', { class: 'request' },
    h('p', null, h('span', { class: 'what' }, `${item.action} → ${item.target}`), ' expired unanswered ',
      h('span', { class: 'mono' }, item.action_id)),
    h('p', { class: 'muted' }, `${new Date(item.ended_at).toLocaleString()}: ${item.reason}.`),
    h('p', null, h('button', { type: 'button', class: 'ghost',
      onclick: () => post('/api/dismiss', { system, id: item.action_id }) }, 'Dismiss')));
}

function system(row) {
  const running = row.state === 'watching' || row.state === 'paused';
  return h('section', { class: 'system' },
    h('header', null, h('h2', null, row.system), h('span', { class: `state ${row.state === 'paused' ? 'paused' : ''}` },
      row.state === 'paused' ? 'disabled' : row.state), row.mode ? h('span', { class: 'muted' }, `mode: ${(row.mode.charAt(0).toUpperCase() + row.mode.slice(1)).replace(/_/g, ' ')}`) : null,
      row.stage ? h('span', { class: 'muted' }, `stage: ${row.stage === 'paused' ? 'disabled' : row.stage.replace(/_/g, ' ')}`) : null,
      row.link ? h('a', { href: row.link, target: '_blank', rel: 'noopener noreferrer' }, 'its dashboard') : null),
    row.problem ? h('p', { class: 'problem' }, row.problem) : null,
    row.notice ? h('p', { class: 'problem' }, row.notice) : null,
    running ? h('p', null, h('button', { type: 'button', class: 'ghost', onclick: () => post('/api/pause',
      { system: row.system, paused: row.state !== 'paused' }) }, row.state === 'paused' ? 'Enable' : 'Disable')) : null,
    row.waiting.length ? row.waiting.map((item) => request(row.system, item))
      : h('p', { class: 'muted' }, running ? 'Nothing waits for you.' : `Start it: bounded-agent start ${row.system}`),
    (row.expired || []).map((item) => expired(row.system, item)));
}

async function refresh() {
  try {
    const reply = await fetch('/api/systems', { headers: HEADERS });
    const data = await reply.json();
    const waiting = data.systems.reduce((total, row) => total + row.waiting.length, 0);
    document.title = `${waiting ? `(${waiting}) ` : ''}Bounded Response: all systems`;  // Z1d
    const list = document.getElementById('systems');
    list.replaceChildren(...(data.systems.length ? data.systems.map(system)
      : [h('p', { class: 'muted' }, 'No system is attached yet: bounded-agent attach.')]));
  } catch (error) {
    say('The hub stopped answering.');
  }
}

refresh();
setInterval(refresh, 2000);
