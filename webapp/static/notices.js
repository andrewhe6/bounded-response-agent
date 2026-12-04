// Outcome notices (DASH-5): approved, applied and verified, rolled back, failed, refused. Each stays until you
// dismiss it, in this tab of this browser (sessionStorage), and is announced once to a screen reader.

import { byId, fill, h } from './dom.js';
import { actionLabel } from './format.js';

const KEY = 'bra.notices';
const MAX = 8;
const DONE = { verified: ['ok', 'Applied and verified'], rolled_back: ['bad', 'Rolled back'], failed: ['bad', 'Failed'],
  denied: ['bad', 'Refused'] };

function load() {
  try {
    const found = JSON.parse(window.sessionStorage.getItem(KEY) || '[]');
    return Array.isArray(found) ? found : [];
  } catch {
    return [];
  }
}

function save(items) {
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify(items.slice(-MAX)));
  } catch {
    // kept for this page only
  }
}

let notices = [];

// Pure: the notices one poll brings, from the Execution agent's state before and after (a control's or an undo's).
export function outcomeNotices(before, after) {
  const found = [];
  for (const key of ['execution', 'restore']) {
    const was = (before && before[key]) || {};
    const now = (after && after[key]) || {};
    const result = now.result || {};
    const status = key === 'restore' ? result.status : now.status;
    const previous = key === 'restore' ? (was.result || {}).status : was.status;
    if (DONE[status] && status !== previous && (key === 'restore' || ['running', 'ready'].includes(was.status))) {
      const [tone, words] = DONE[status];
      const what = result.action ? actionLabel(result.action) : (key === 'restore' ? 'the undo or repair' : 'the control');
      found.push({ tone, text: `${words}: ${what}${result.target ? ` on ${result.target}` : ''}.` });
    }
  }
  return found;
}

export function addNotice(tone, text) {
  notices.push({ id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`, tone, text });
  notices = notices.slice(-MAX);
  save(notices);
  render();
}

function render() {
  const box = byId('notices');
  if (!box) return;
  fill(box, notices.map((item) => h('p', { class: `notice ${item.tone}` }, item.text, ' ',
    h('button', { type: 'button', class: 'ghost small', 'aria-label': `Dismiss: ${item.text}`, onclick: () => {
      notices = notices.filter((other) => other.id !== item.id);
      save(notices);
      render();
    } }, 'Dismiss'))));
}

export function setupNotices() {
  notices = load();
  render();
}
