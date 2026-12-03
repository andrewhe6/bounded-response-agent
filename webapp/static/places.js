// D71 (DASH-6): what the page does that the terminal does too. The watch switch, the system check, the history's
// export as a download, and the commands that stay in the terminal, shown as their exact text with the reason
// (never a button: a model key never passes through a browser, and an operator's attack stays out of the page).

import { download, get } from './api.js';
import { byId, fill, h } from './dom.js';
import { renderPolicy } from './policy.js';

// Pure: the commands that stay in the terminal, for this system.
export function terminalOnly(system) {
  const name = system || '<system>';
  return [
    { command: 'bounded-agent setup', why: 'it asks for the model key, and a key never passes through a browser' },
    { command: `bounded-agent serve ${name}`, why: 'it runs an instance in the terminal it is typed in' },
    { command: `bounded-agent history ${name} --reseal`, why: 'only once you have looked at what changed in its records' },
    { command: 'bounded-agent demo attack', why: 'the built-in demo\u2019s attack is an operator\u2019s action of its own, so it stays out of the dashboard' },
  ];
}

export function renderPlaces(overview, actions) {
  const system = overview.served_system || '';
  const watch = overview.watch || {};
  const on = watch.enabled !== false && overview.stage !== 'off';
  fill(byId('places'),
    h('section', { class: 'system-part' }, h('h3', null, 'The watch'),
      h('p', null, on ? 'The watch scans the system every few seconds.' : 'The watch is off: nothing is scanned.'),
      h('p', null, h('button', { type: 'button', class: 'ghost', id: 'watch-switch', onclick: () => actions.watch(!on) },
        on ? 'Switch the watch off' : 'Switch the watch on'), ' ', h('span', { class: 'muted mono' }, `bounded-agent watch ${system} ${on ? 'off' : 'on'}`))),
    h('section', { class: 'system-part' }, h('h3', null, 'The system check'),
      h('p', null, h('button', { type: 'button', class: 'ghost', id: 'system-check', onclick: () => runCheck() }, 'Check the system'),
        ' ', h('span', { class: 'muted mono' }, `bounded-agent check ${system}`)),
      h('div', { id: 'system-check-result' })),
    h('section', { class: 'system-part' }, h('h3', null, 'Kept in the terminal'),
      h('ul', { class: 'checks' }, terminalOnly(system).map((item) => h('li', null, h('code', null, item.command), `: ${item.why}.`)))));
  // drawn once, and again after a save: the tab's refresh never wipes what you are typing
  if (!byId('policy-editor').hasChildNodes()) renderPolicy(system);
}

async function runCheck() {
  const box = byId('system-check-result');
  fill(box, h('p', { class: 'muted' }, 'Checking, read-only…'));
  try {
    const data = await get('/api/system-check');
    fill(box, data.error ? h('p', { class: 'notice warn' }, data.error) : h('ul', { class: 'checks' }, (data.checks || []).map((item) =>
      h('li', null, h('strong', null, `[${item.status}] ${item.name}`), `: ${item.detail}`, item.fix ? h('span', { class: 'muted' }, ` Fix: ${item.fix}`) : null))));
  } catch (error) {
    fill(box, h('p', { class: 'notice warn' }, `The check couldn't run: ${error.message}`));
  }
}

// The history's export, as `history <system> --export FILE [--captures]` writes it.
export function exportButtons() {
  return h('p', null,
    h('button', { type: 'button', class: 'ghost', onclick: () => download('/api/history/export') }, 'Download the decisions (JSONL)'), ' ',
    h('button', { type: 'button', class: 'ghost', onclick: () => download('/api/history/export?captures=1') }, 'with their captures'));
}
