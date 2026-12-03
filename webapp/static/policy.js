// The policy editor (DASH-8): the pinned policy's automatic limits, its protected targets, which eligible kinds may
// run automatically and the rules that may contain first, saved only as a draft beside the pinned policy. Nothing
// past the code's own limits can be chosen, and only `bounded-agent review <system>` pins the draft.

import { get, post } from './api.js';
import { byId, fill, h } from './dom.js';

// Pure: the changes the form asks for, from its fields' values.
export function formChanges(values) {
  const list = (text) => String(text || '').split(',').map((item) => item.trim()).filter(Boolean);
  const changes = {};
  for (const key of ['max_per_window', 'window_seconds', 'cooldown_seconds']) {
    if (values[key] !== '' && values[key] !== undefined) changes[key] = Number(values[key]);
  }
  if (values.review_due) changes.review_due = values.review_due;
  changes.eligible_actions = values.eligible_actions || [];
  changes.contain_first_rules = list(values.contain_first_rules);
  changes.protected = Object.fromEntries(Object.entries(values.protected || {}).map(([kind, text]) => [kind, list(text)]));
  return changes;
}

function field(id, label, value, type = 'text') {
  return h('p', null, h('label', { for: id }, label), ' ', h('input', { id, type, value: value ?? '', autocomplete: 'off' }));
}

export async function renderPolicy(system) {
  const box = byId('policy-editor');
  if (!box) return;
  let data;
  try {
    data = await get('/api/policy');
  } catch (error) {
    fill(box, h('p', { class: 'notice warn' }, `The policy couldn't be read: ${error.message}`));
    return;
  }
  if (!data.editable) {
    fill(box, h('p', { class: 'muted' }, data.why || 'No policy to edit.'));
    return;
  }
  const now = data.draft || data.editable;
  const kinds = data.editable.choices.eligible_actions;
  const protectedKinds = Object.keys(now.protected || {});
  const parts = [
    h('p', { class: 'muted' }, 'Saved as a draft beside the pinned policy. Only ', h('code', null, `bounded-agent review ${system}`),
      ' pins it; nothing past the code\u2019s own limits can be set here.'),
    field('policy-max_per_window', 'Automatic actions in a window (1\u201310)', now.max_per_window, 'number'),
    field('policy-window_seconds', 'The window, in seconds (60\u201386400)', now.window_seconds, 'number'),
    field('policy-cooldown_seconds', 'The cooldown, in seconds (0\u20133600)', now.cooldown_seconds, 'number'),
    field('policy-review_due', 'Review due (YYYY-MM-DD)', now.review_due),
    h('fieldset', null, h('legend', null, 'May run automatically'), kinds.length ? kinds.map((name) => h('label', { class: 'check' },
      h('input', { type: 'checkbox', value: name, class: 'policy-eligible', checked: (now.eligible_actions || []).includes(name) }), ` ${name} `))
      : h('span', { class: 'muted' }, 'Nothing in this policy may run automatically, by this build\u2019s code.')),
    ...protectedKinds.map((kind) => field(`policy-protected-${kind}`, `Protected ${kind}s (comma-separated)`, (now.protected[kind] || []).join(', '))),
    field('policy-contain_first_rules', 'Rules whose flag may contain first (D73), comma-separated', (now.contain_first_rules || []).join(', ')),
    h('p', null, h('button', { type: 'button', id: 'policy-save', onclick: async () => {
      const values = {
        max_per_window: byId('policy-max_per_window').value, window_seconds: byId('policy-window_seconds').value,
        cooldown_seconds: byId('policy-cooldown_seconds').value, review_due: byId('policy-review_due').value,
        eligible_actions: [...document.querySelectorAll('.policy-eligible')].filter((box_) => box_.checked).map((box_) => box_.value),
        contain_first_rules: byId('policy-contain_first_rules').value,
        protected: Object.fromEntries(protectedKinds.map((kind) => [kind, byId(`policy-protected-${kind}`).value])),
      };
      try {
        await post('/api/policy', { changes: formChanges(values) });
        await renderPolicy(system);
      } catch (error) {
        byId('policy-result').textContent = `Not saved: ${error.message}`;
      }
    } }, 'Save as a draft')),
    h('div', { id: 'policy-result', role: 'status' }, (data.difference || []).length
      ? [h('p', null, 'The draft changes:'), h('ul', { class: 'checks' }, data.difference.map((line) => h('li', null, line)))]
      : null),
  ];
  if (data.why) parts.unshift(h('p', { class: 'notice' }, data.why));
  fill(box, ...parts);
}
