// Outcome notices (DASH-5): approved, applied and verified, rolled back, failed, refused. DASH-12: each shows as a
// toast in the corner that fades away after about five seconds (longer while the pointer or the keyboard is on it),
// or at once with its Dismiss button, and is announced once to a screen reader. What happened stays in the terminal,
// the incident and History.

import { byId, h } from './dom.js';
import { actionLabel } from './format.js';

export const SHOWN_MS = 5000;
const FADE_MS = 400;
const MAX = 4;
const DONE = { verified: ['ok', 'Applied and verified'], rolled_back: ['bad', 'Rolled back'], failed: ['bad', 'Failed'],
  denied: ['bad', 'Refused'] };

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

function remove(node) {
  if (!node.isConnected || node.classList.contains('leaving')) return;
  node.classList.add('leaving');
  window.setTimeout(() => node.remove(), FADE_MS);
}

// One toast: it leaves after SHOWN_MS, counted again from when the pointer or the focus leaves it.
export function addNotice(tone, text) {
  const box = byId('notices');
  if (!box) return;
  let timer = null;
  const node = h('p', { class: `notice toast ${tone}` }, h('span', null, text), ' ');
  const later = () => {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => remove(node), SHOWN_MS);
  };
  node.append(h('button', { type: 'button', class: 'ghost small', 'aria-label': `Dismiss: ${text}`,
    onclick: () => remove(node) }, 'Dismiss'));
  node.addEventListener('mouseenter', () => window.clearTimeout(timer));
  node.addEventListener('mouseleave', later);
  node.addEventListener('focusin', () => window.clearTimeout(timer));
  node.addEventListener('focusout', later);
  box.append(node);
  while (box.children.length > MAX) box.firstElementChild.remove();
  later();
}

export function setupNotices() {
  try {
    window.sessionStorage.removeItem('bra.notices');  // the kept notices of DASH-5's design
  } catch {
    // nothing kept
  }
}
