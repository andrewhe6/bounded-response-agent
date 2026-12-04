// The views the sidebar moves between (DASH-10): one at a time, named in the page's address (/#evidence), so a view
// can be linked to and the browser's Back button goes to the last one.

export const VIEW_NAMES = ['now', 'incidents', 'history', 'evidence', 'activity', 'audit', 'controls', 'policy', 'map',
  'model', 'connection'];

// A part of a view a link may name, and the view it is in; `system` is the old System tab's name.
const PARTS = {
  'your-turn-panel': 'now', 'pipeline-panel': 'now', 'response-panel': 'now', 'restore-panel': 'now', 'map-panel': 'map',
  system: 'controls',
};

// Pure: the view an address names, and the part of it to show first (null for the view's top); the Now view for an
// address that names nothing known.
export function viewFor(hash) {
  const name = String(hash || '').replace(/^#/, '');
  if (VIEW_NAMES.includes(name)) return { view: name, part: null };
  if (Object.hasOwn(PARTS, name)) return { view: PARTS[name], part: name === 'system' ? null : name };
  return { view: 'now', part: null };
}
