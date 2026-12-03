// The connected system's map, as its connector draws it (N9): the topology (nodes, the paths between
// them, a legend) and each node's and path's state now, or after approving the waiting proposal.
// The page knows no system: `mapModel` joins the two (it is pure; Node tests import it) and
// `renderMap` draws the result as inline SVG.

import { byId, fill, h, s } from './dom.js';

const EMPTY = { title: 'Map', view_box: '0 0 960 400', node_size: [152, 66], nodes: {}, edges: [], legend: [] };

// Pure: every node and path with its geometry, label, counts, classes and badges.
export function mapModel(overview, { effect = false } = {}) {
  const map = overview.map || {};
  const topology = { ...EMPTY, ...(map.topology || {}) };
  const preview = Boolean(effect && map.after);
  const view = (preview ? map.after : map.now) || { nodes: {}, edges: {}, summary: '' };
  const nodes = {};
  for (const [id, node] of Object.entries(topology.nodes)) {
    const state = (view.nodes || {})[id] || {};
    nodes[id] = { id, ...node, counts: state.counts || [], classes: state.classes || [], badges: state.badges || [] };
  }
  const edges = topology.edges.filter((edge) => nodes[edge.from] && nodes[edge.to]).map((edge) => {
    const state = (view.edges || {})[edge.id] || {};
    return { ...edge, classes: state.classes || [], label: state.label ?? edge.label };
  });
  return { title: topology.title, viewBox: topology.view_box, size: topology.node_size, legend: topology.legend,
    nodes, edges, caption: preview ? map.caption || null : null, summary: view.summary || '',
    previewable: Boolean(map.after) };
}

function point(model, id, side) {
  const { x, y } = model.nodes[id];
  const [w, hgt] = model.size;
  return { l: [x, y + hgt / 2], r: [x + w, y + hgt / 2], t: [x + w / 2, y], b: [x + w / 2, y + hgt] }[side];
}

function anchor(model, item) {
  return [...point(model, item.from, item.sides[0]), ...point(model, item.to, item.sides[1])];
}

export function renderMap(overview, showEffect) {
  const model = mapModel(overview, { effect: showEffect });
  const [w, hgt] = model.size;
  const svg = s('svg', { viewBox: model.viewBox, role: 'presentation', focusable: 'false' });
  for (const item of model.edges) {
    const [x1, y1, x2, y2] = anchor(model, item);
    const [mx, my] = [(x1 + x2) / 2, (y1 + y2) / 2];
    // A label sits beside its path: right of a vertical one, above a level one, and above the
    // open side of a slanted one.
    const place = x1 === x2 ? { x: mx + 8, y: my + 4, 'text-anchor': 'start' }
      : y1 === y2 ? { x: mx, y: my - 7, 'text-anchor': 'middle' }
        : (x2 - x1) * (y2 - y1) > 0 ? { x: mx + 8, y: my - 4, 'text-anchor': 'start' }
          : { x: mx - 8, y: my - 4, 'text-anchor': 'end' };
    svg.append(s('g', { class: ['edge', ...item.classes] },
      s('line', { x1, y1, x2, y2 }),
      item.label ? s('text', place, item.label) : null));
  }
  for (const node of Object.values(model.nodes)) {
    const group = s('g', { class: ['node', ...node.classes] },
      s('rect', { x: node.x, y: node.y, width: w, height: hgt, rx: 8 }),
      s('text', { x: node.x + 10, y: node.y + 21 }, node.label),
      node.counts.map((line, index) => s('text', { x: node.x + 10, y: node.y + 40 + index * 15, class: 'count' }, line)));
    node.badges.forEach((badge, index) => {
      const y = node.y + hgt + 4 + index * 18;
      group.append(s('g', { class: ['badge', node.classes.includes('preview') && 'preview'] },
        s('rect', { x: node.x, y, width: w, height: 16, rx: 4 }),
        s('text', { x: node.x + 6, y: y + 12 }, badge)));
    });
    svg.append(group);
  }
  const bottom = Number(String(model.viewBox).split(' ')[3]) || 400;
  if (model.caption) svg.append(s('text', { x: 20, y: bottom - 8, class: 'caption' }, model.caption));
  fill(byId('map'), svg);
  byId('map-title').textContent = model.title;
  byId('map-summary').textContent = model.summary || 'The system as its connector draws it: its parts and the paths between them.';
  fill(byId('map-legend'), model.legend.map((item) => h('li', null, h('span', { class: ['key', `key-${item.key}`] }),
    item.label)));
}
