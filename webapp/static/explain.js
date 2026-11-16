// Explain mode: a caption under every panel, and a glossary. The choice is remembered per browser.

import { byId } from './dom.js';

const KEY = 'bounded-response.explain';

function remembered() {
  try {
    return window.localStorage.getItem(KEY) === 'on';
  } catch {
    return false;  // storage can be unavailable; the page works without it
  }
}

function remember(on) {
  try {
    window.localStorage.setItem(KEY, on ? 'on' : 'off');
  } catch {
    // not remembered, still applied
  }
}

function apply(on) {
  document.body.classList.toggle('explaining', on);
  byId('explain-toggle').setAttribute('aria-pressed', on ? 'true' : 'false');
}

export function setupExplain() {
  apply(remembered());
  byId('explain-toggle').addEventListener('click', () => {
    const on = !document.body.classList.contains('explaining');
    apply(on);
    remember(on);
  });
  byId('glossary-open').addEventListener('click', () => byId('glossary-dialog').showModal());
}
