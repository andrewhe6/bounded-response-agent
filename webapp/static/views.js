// The views the sidebar moves between (DASH-10): one at a time, named in the page's address (/#evidence), so a view
// can be linked to and the browser's Back button goes to the last one. DASH-12: the System panel (`#now`, once named
// Now) holds the incidents, the map and the terminal; History holds every incident with its decisions.

export const VIEW_NAMES = ['now', 'history', 'evidence', 'audit', 'trends', 'controls', 'policy', 'map', 'model', 'connection'];

// A part of a view a link may name, and the view it is in; older names lead where their content went (`system` is the
// old System tab's, `incidents` and `activity` the views DASH-12 folded into History and the System panel).
const PARTS = {
  'your-turn-panel': ['now', 'your-turn-panel'], 'board-panel': ['now', 'board-panel'], 'restore-panel': ['now', 'restore-panel'],
  'map-panel': ['now', 'map-panel'], 'terminal-panel': ['now', 'terminal-panel'], activity: ['now', 'terminal-panel'],
  incidents: ['history', null], system: ['controls', null], flows: ['map', null],
};

// Pure: the view an address names, and the part of it to show first (null for the view's top); the System panel for an
// address that names nothing known.
export function viewFor(hash) {
  const name = String(hash || '').replace(/^#/, '');
  if (VIEW_NAMES.includes(name)) return { view: name, part: null };
  if (Object.hasOwn(PARTS, name)) return { view: PARTS[name][0], part: PARTS[name][1] };
  return { view: 'now', part: null };
}
