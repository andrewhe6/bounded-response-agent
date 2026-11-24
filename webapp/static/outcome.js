// The outcome card (what the Execution agent verified) and the undo and repair card.

import { byId, fill, h, show } from './dom.js';
import { countdownSpan } from './response.js';
import { EXECUTION, actionLabel, humanize, localTime } from './format.js';

function chip(id, text, tone) {
  const node = byId(id);
  show(node, Boolean(text));
  node.textContent = text || '';
  node.className = `chip ${tone || ''}`;
}

const TONE = { verified: 'ok', restored: 'ok', rolled_back: 'warn', running: 'info', failed: 'bad', denied: 'bad',
  path_restored_mission_not_restored: 'warn', rejected: 'bad', proposed: 'warn' };

function answer(value, yes, no) {
  return value === true ? h('span', { class: 'yes' }, yes) : value === false ? h('span', { class: 'health-bad' }, no)
    : h('span', { class: 'muted' }, 'not checked');
}

export function renderOutcome(overview) {
  const execution = overview.execution || {};
  const result = execution.result;
  const body = byId('outcome-body');
  chip('outcome-chip', execution.status && execution.status !== 'idle' ? EXECUTION[execution.status] || humanize(execution.status) : null,
    TONE[execution.status]);
  if (execution.status === 'running') {
    fill(body, h('p', null, execution.message || 'The Execution agent is applying the control and verifying it.'),
      h('p', { class: 'muted' }, execution.authorized_by === 'policy' ? 'Approved automatically, by policy.' : 'Approved by you.'));
    return;
  }
  if (!result) {
    fill(body, h('p', { class: 'muted' }, execution.status === 'ready' ? execution.message : 'Nothing has run since the last analysis.'));
    return;
  }
  fill(body,
    h('p', { class: 'lead' }, `${actionLabel(result.action)}: ${EXECUTION[result.status] || humanize(result.status)}`),
    h('p', null, result.message),
    h('dl', { class: 'facts' },
      h('dt', null, 'Approved'), h('dd', null, execution.authorized_by === 'policy' ? 'automatically, by policy' : 'by you'),
      h('dt', null, 'Control took effect'), h('dd', null, answer(result.control_took_effect, 'yes, shown by a fresh probe', 'no')),
      h('dt', null, 'Mission still holds'), h('dd', null, answer(result.mission_requirements_met, 'yes', 'no')),
      result.rollback ? h('dt', null, 'Rollback') : null,
      result.rollback ? h('dd', null, humanize(result.rollback)) : null),
    result.audit_persisted === false ? h('p', { class: 'notice bad' }, 'The audit could not be recorded.') : null,
    h('details', null, h('summary', null, 'Verification record'),
      h('dl', { class: 'facts' },
        h('dt', null, 'Reason'), h('dd', { class: 'mono' }, result.reason || '–'),
        h('dt', null, 'Audit'), h('dd', null, result.audit_persisted === true ? 'recorded'
          : result.audit_persisted === false ? 'not recorded' : 'unknown'))));
}

// Z4 (pure): one control in effect that could be undone, or a repair, in words, with what stands in the way now.
export function candidateWords(source) {
  if (source.kind === 'repair') return 'A service has failed.';
  const ends = source.ends_at ? `, and ends by itself at ${localTime(source.ends_at)}` : '';
  const needed = (source.needed_by || []).map((name) => (name === 'mission' ? 'the mission' : actionLabel(name)));
  return `${actionLabel(source.reverses)} on ${source.target} is in effect${source.origin === 'outside' ? ', applied outside Bounded Response' : ''}${ends}.`
    + (needed.length ? ` Undo first what needs it: ${needed.join(', ')}.` : '');
}

export function renderRestore(overview, act) {
  const restore = overview.restore || {};
  const proposal = restore.proposal;
  const body = byId('restore-body');
  chip('restore-chip', restore.status && !['idle', 'available'].includes(restore.status) ? humanize(restore.status) : null, TONE[restore.status]);
  if (proposal && restore.status === 'proposed') {
    const repair = proposal.kind === 'repair';
    fill(body,
      h('p', { class: 'lead' }, actionLabel(proposal.action)),
      h('p', { class: 'target' }, 'Target ', h('code', null, proposal.target)),
      h('p', null, repair ? `A service has failed. Bounded Response proposes ${actionLabel(proposal.action).toLowerCase()}; no control changes.`
        : `It undoes ${actionLabel(proposal.reverses)}${proposal.origin === 'outside' ? ', applied outside Bounded Response' : ''}.`),
      h('div', { class: 'actions' },
        h('button', { type: 'button', id: 'restore-approve', onclick: () => act.restore(proposal, 'approve') },
          `Approve: ${actionLabel(proposal.action)}`),
        h('button', { type: 'button', class: 'ghost', id: 'restore-reject', onclick: () => act.restore(proposal, 'reject') }, 'Reject')),
      h('p', { class: 'muted' }, 'Expires in ', countdownSpan(proposal.expires_at)),
      h('details', null, h('summary', null, 'Proposal details'),
        h('dl', { class: 'facts' },
          h('dt', null, 'Proposed by'), h('dd', null, proposal.proposed_by === 'agent' ? 'Bounded Response' : 'you'),
          h('dt', null, 'Expires'), h('dd', null, localTime(proposal.expires_at)),
          h('dt', null, 'Proposal'), h('dd', { class: 'mono' }, proposal.rollback_id))));
    return;
  }
  if (restore.status === 'running') {
    fill(body, h('p', null, restore.message || 'The Execution agent is applying it.'));
    return;
  }
  const candidates = restore.candidates || [];
  const result = restore.result;
  fill(body,
    result ? h('div', null, h('p', { class: 'lead' }, humanize(result.status)), h('p', null, result.message),
      h('dl', { class: 'facts' },
        h('dt', null, 'Path restored'), h('dd', null, answer(result.path_restored, 'yes', 'no')),
        h('dt', null, 'Mission still holds'), h('dd', null, answer(result.mission_requirements_met, 'yes', 'no')))) : null,
    !result && !candidates.length ? h('p', { class: 'muted' }, restore.message || 'Nothing to undo or repair.') : null,
    candidates.map((source) => h('div', { class: 'candidate' },
      h('p', null, candidateWords(source)),
      h('div', { class: 'actions' }, h('button', { type: 'button', class: 'ghost', disabled: (source.needed_by || []).length > 0,
        onclick: () => act.requestRestore(source) }, `Propose: ${actionLabel(source.action)}`)))));
}
