/*
 * Interactive decision tree for the Resources section.
 * Needs cytoscape, dagre and cytoscape-dagre loaded first.
 *
 *   var dt = renderDecisionTree(containerEl, tree, detailEl);
 *   dt.back(); dt.reset(); dt.fit(); dt.zoomBy(1.2); dt.select('node_id'); dt.destroy();
 *   dt.refresh();   // call when a hidden container (e.g. a closed <details>) is shown again
 *
 * tree = {nodes: [{id, kind, label, detail}], edges: [{id, from, to, label, detail, order, tone?}]}
 * tone ('green' | 'orange') tints an edge's label and its option card in the panel.
 * Colours come from the --dt-* CSS variables in decision_tree.css, so the
 * diagram follows the page theme (body.dark).
 */
(function (global) {
  'use strict';

  var TEXT_WIDTH = 170;   // node labels wrap at this width, px
  var MAX_TEXT_WIDTH = 230;   // labels with typed line breaks may widen up to this, px
  var MIN_TEXT_WIDTH = 90;   // boxes shrink to fit their text, but no narrower than this
  var FONT_SIZE = 16;   // node labels, px (was 13 until 2026-12-24)
  var LINE_HEIGHT = 21;
  var PAD_X = { decision: 60, instruction: 32 };   // total padding around a label, px
  var PAD_Y = { decision: 32, instruction: 24 };   // (hexagons need more for their slanted sides)
  var EDGE_TEXT_WIDTH = 130;   // arrow labels wrap inside a box this wide, px
  var EDGE_FONT_SIZE = 14;   // (was 12 until 2026-12-24)
  var EDGE_LINE_HEIGHT = 18;
  var LABEL_PAD = 3;   // background padding around an arrow label, px
  var LABEL_GAP = 12;   // least space between two neighbouring arrow labels, px
  var LABEL_GAP_Y = 22;   // least space above and below an arrow label, px
  var MIN_ROW_GAP = 44;   // least vertical gap between rows of boxes, px
  var MAX_HEIGHT = 640;   // the diagram never grows taller than this
  var KIND_NAMES = { decision: 'Decision', instruction: 'Step' };

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  // Cytoscape can't size things to wrapped text, so measure it ourselves.
  // Returns the number of lines, the width of the widest line, and the width
  // of a space (Cytoscape counts a trailing space when it wraps a line).
  var measureCtx;
  function measureWrapped(text, font, maxWidth) {
    measureCtx = measureCtx || document.createElement('canvas').getContext('2d');
    measureCtx.font = font;
    var lines = 0, widest = 0;
    String(text).split('\n').forEach(function (para) {
      var line = '';
      para.split(/\s+/).filter(Boolean).forEach(function (word) {
        var test = line ? line + ' ' + word : word;
        if (line && measureCtx.measureText(test).width > maxWidth) {
          widest = Math.max(widest, measureCtx.measureText(line).width);
          lines += 1;
          line = word;
        } else {
          line = test;
        }
      });
      widest = Math.max(widest, measureCtx.measureText(line).width);
      lines += 1;
    });
    return { lines: lines, width: Math.min(widest, maxWidth), space: measureCtx.measureText(' ').width };
  }

  // Horizontal gap between neighbouring boxes. Arrow labels sit at the arrows'
  // midpoints, which are half as far apart as the two children, so siblings
  // must be far enough apart that their labels don't touch.
  function nodeSeparation(els) {
    var width = {}, out = {}, sep = 36;
    els.forEach(function (el) {
      if (el.group === 'nodes') width[el.data.id] = el.data.w;
      else (out[el.data.source] = out[el.data.source] || []).push(el.data);
    });
    Object.keys(out).forEach(function (src) {
      var kids = out[src];   // in 'order' sequence, which is how dagre places them
      for (var i = 1; i < kids.length; i++) {
        var a = kids[i - 1], b = kids[i];
        if (!a.lw || !b.lw) continue;
        sep = Math.max(sep, a.lw + b.lw + 2 * LABEL_GAP - (width[a.target] + width[b.target]) / 2);
      }
    });
    return Math.ceil(sep);
  }

  // dagre uses one gap for every row. Afterwards, push rows down where an
  // arrow label needs more room, so only the arrows with long labels get longer.
  function spaceRowsForLabels(cy) {
    var rows = [];
    cy.nodes().forEach(function (n) {
      var y = Math.round(n.position('y'));
      if (rows.indexOf(y) === -1) rows.push(y);
    });
    rows.sort(function (a, b) { return a - b; });
    var rowOf = {};
    cy.nodes().forEach(function (n) { rowOf[n.id()] = rows.indexOf(Math.round(n.position('y'))); });
    var extra = rows.map(function () { return 0; });
    cy.edges().forEach(function (e) {
      var s = e.source(), t = e.target(), r = rowOf[s.id()];
      if (rowOf[t.id()] !== r + 1) return;   // arrows spanning several rows have room already
      var available = (t.position('y') - t.data('h') / 2) - (s.position('y') + s.data('h') / 2);
      var needed = e.data('lh') ? e.data('lh') + 2 * LABEL_GAP_Y : MIN_ROW_GAP;
      extra[r] = Math.max(extra[r], needed - available);
    });
    var offset = 0;
    var offsets = rows.map(function (_, i) { var o = offset; offset += extra[i]; return o; });
    cy.nodes().forEach(function (n) {
      n.position('y', n.position('y') + offsets[rowOf[n.id()]]);
    });
  }

  function readTheme(el) {
    var cs = getComputedStyle(el);
    function v(name) { return cs.getPropertyValue(name).trim(); }
    return {
      font: cs.fontFamily,
      bg: v('--dt-bg'),
      text: v('--dt-text'),
      decisionBg: v('--dt-decision-bg'),
      decisionBorder: v('--dt-decision-border'),
      instructionBg: v('--dt-instruction-bg'),
      instructionBorder: v('--dt-instruction-border'),
      edge: v('--dt-edge'),
      edgeText: v('--dt-edge-text'),
      highlight: v('--dt-highlight'),
      tones: {
        green: { bg: v('--dt-tone-green-bg'), border: v('--dt-tone-green-border') },
        orange: { bg: v('--dt-tone-orange-bg'), border: v('--dt-tone-orange-border') }
      }
    };
  }

  function buildStyle(t) {
    var toneStyles = Object.keys(t.tones).map(function (name) {
      return { selector: 'edge[tone = "' + name + '"]', style: {
        'text-background-color': t.tones[name].bg, 'text-border-color': t.tones[name].border,
        'text-border-width': 1, 'text-border-opacity': 1 } };
    });
    return [
      { selector: 'node', style: {
        'label': 'data(label)', 'text-wrap': 'wrap', 'text-max-width': 'data(tw)',
        'text-valign': 'center', 'text-halign': 'center', 'line-height': LINE_HEIGHT / FONT_SIZE,
        'font-size': FONT_SIZE, 'font-family': t.font, 'color': t.text,
        'width': 'data(w)', 'height': 'data(h)', 'border-width': 2,
        'overlay-opacity': 0, 'transition-property': 'opacity', 'transition-duration': 150 } },
      { selector: 'node[kind = "decision"]', style: {
        'shape': 'round-hexagon', 'background-color': t.decisionBg,
        'border-color': t.decisionBorder, 'font-weight': 600 } },
      { selector: 'node[kind = "instruction"]', style: {
        'shape': 'round-rectangle', 'background-color': t.instructionBg,
        'border-color': t.instructionBorder } },
      { selector: 'edge', style: {
        'curve-style': 'bezier', 'width': 2, 'line-color': t.edge,
        'target-arrow-color': t.edge, 'target-arrow-shape': 'triangle', 'arrow-scale': 1.1,
        'label': 'data(label)', 'text-wrap': 'wrap', 'text-max-width': EDGE_TEXT_WIDTH,
        'line-height': EDGE_LINE_HEIGHT / EDGE_FONT_SIZE,
        'font-size': EDGE_FONT_SIZE, 'font-family': t.font, 'color': t.edgeText,
        'text-background-color': t.bg, 'text-background-opacity': 1,
        'text-background-padding': LABEL_PAD, 'text-background-shape': 'round-rectangle',
        'overlay-opacity': 0, 'transition-property': 'opacity', 'transition-duration': 150 } }
    ].concat(toneStyles, [
      { selector: 'node.on-path', style: { 'border-color': t.highlight } },
      { selector: 'edge.on-path', style: {
        'width': 3, 'line-color': t.highlight, 'target-arrow-color': t.highlight } },
      { selector: 'node.selected', style: { 'border-width': 4, 'border-color': t.highlight } },
      { selector: 'edge.selected', style: {
        'width': 4, 'line-color': t.highlight, 'target-arrow-color': t.highlight,
        'underlay-color': t.highlight, 'underlay-opacity': 0.15, 'underlay-padding': 4 } },
      { selector: '.dimmed', style: { 'opacity': 0.3 } }
    ]);
  }

  // dagre places sibling nodes in the order they were added, so add nodes
  // breadth-first along the edges (which csv_to_trees.py sorts by 'order')
  function nodesInOrder(tree) {
    var byId = {}, children = {}, hasParent = {}, seen = {}, out = [];
    tree.nodes.forEach(function (n) { byId[n.id] = n; children[n.id] = []; });
    tree.edges.forEach(function (e) { children[e.from].push(e.to); hasParent[e.to] = true; });
    var queue = tree.nodes.filter(function (n) { return !hasParent[n.id]; })
      .map(function (n) { return n.id; });
    while (queue.length) {
      var id = queue.shift();
      if (seen[id]) continue;
      seen[id] = true;
      out.push(byId[id]);
      queue = queue.concat(children[id]);
    }
    return out.concat(tree.nodes.filter(function (n) { return !seen[n.id]; }));
  }

  function buildElements(tree, theme) {
    var font = FONT_SIZE + 'px ' + theme.font;
    var edgeFont = EDGE_FONT_SIZE + 'px ' + theme.font;
    var els = nodesInOrder(tree).map(function (n) {
      var nodeFont = (n.kind === 'decision' ? '600 ' : '') + font;
      // Labels the author broke into lines may widen the box (up to a limit), so
      // each of those lines stays on one line. Then the box shrinks to its widest line.
      var maxWidth = n.label.indexOf('\n') !== -1 ? MAX_TEXT_WIDTH : TEXT_WIDTH;
      var m = measureWrapped(n.label, nodeFont, maxWidth);
      var textWidth = Math.max(MIN_TEXT_WIDTH, Math.ceil(m.width + m.space) + 2);
      return { group: 'nodes', data: {
        id: n.id, kind: n.kind, label: n.label, detail: n.detail || '',
        tw: textWidth,
        w: textWidth + PAD_X[n.kind],
        h: m.lines * LINE_HEIGHT + PAD_Y[n.kind] } };
    });
    tree.edges.forEach(function (e) {
      var label = e.label || '';
      var m = label ? measureWrapped(label, edgeFont, EDGE_TEXT_WIDTH) : { lines: 0, width: 0 };
      els.push({ group: 'edges', data: {
        id: 'edge:' + e.id, source: e.from, target: e.to, kind: 'edge',
        label: label, detail: e.detail || '', tone: e.tone || '',
        lw: label ? m.width + 2 * LABEL_PAD : 0,           // label box size, px
        lh: label ? m.lines * EDGE_LINE_HEIGHT + 2 * LABEL_PAD : 0 } });
    });
    return els;
  }

  function goButton(target, text, via, extraClass) {
    return '<button type="button" class="dt-btn ' + (extraClass || '') + '" data-go="' +
      escapeHtml(target.id()) + '"' + (via ? ' data-via="' + escapeHtml(via.id()) + '"' : '') +
      '>' + text + '</button>';
  }

  function renderDecisionTree(container, tree, detailEl) {
    var theme = readTheme(container);
    var elements = buildElements(tree, theme);
    var cy = cytoscape({
      container: container,
      elements: elements,
      style: buildStyle(theme),
      userZoomingEnabled: false,   // don't hijack page scrolling; use the zoom buttons
      boxSelectionEnabled: false,
      autoungrabify: true,
      autounselectify: true,
      minZoom: 0.3,
      maxZoom: 1.6
    });
    cy.layout({ name: 'dagre', rankDir: 'TB', nodeSep: nodeSeparation(elements),
                rankSep: MIN_ROW_GAP, edgeSep: 16 }).run();
    spaceRowsForLabels(cy);
    var root = cy.nodes().roots().first();

    function fit() {
      cy.fit(undefined, 20);
      if (cy.zoom() > 1) {
        cy.zoom(1);
        cy.center();
      }
    }

    function sizeToContent() {
      var bb = cy.elements().boundingBox();
      var zoom = Math.min(1, ((container.clientWidth || 600) - 40) / bb.w);
      container.style.height = Math.min(MAX_HEIGHT, Math.max(240, bb.h * zoom + 40)) + 'px';
      cy.resize();
      fit();
    }

    function highlight(node) {
      cy.elements().removeClass('selected on-path dimmed');
      if (!node) return;
      var path = node.predecessors();
      var next = node.outgoers();
      path.addClass('on-path');
      node.addClass('selected');
      cy.elements().not(path).not(next).not(node).addClass('dimmed');
    }

    function optionDesc(edge) {
      return edge.data('detail') ? '<div class="dt-option-desc">' + edge.data('detail') + '</div>' : '';
    }

    // Edge text lives in the parent node's panel: one option per outgoing edge
    function nextHtml(node) {
      var out = node.outgoers('edge');
      if (!out.length) {
        return '<div class="dt-detail-next"><p class="dt-detail-end">This is the last step.</p>' +
          goButton(root, 'Start over', null, 'dt-btn-secondary') + '</div>';
      }
      if (node.data('kind') !== 'decision') {
        return '<div class="dt-detail-next"><div class="dt-detail-next-title">Continue to the next step</div>' +
          optionCard(out[0], out[0].target().data('label')) + '</div>';
      }
      return '<div class="dt-detail-next"><div class="dt-detail-next-title">Your options</div>' +
        out.map(function (e) { return optionCard(e, e.data('label')); }).join('') + '</div>';
    }

    function toneClass(edge) {
      return edge.data('tone') ? ' dt-tone-' + escapeHtml(edge.data('tone')) : '';
    }

    function optionCard(edge, label) {
      return '<div class="dt-option' + toneClass(edge) + '" data-go="' + escapeHtml(edge.target().id()) +
        '" data-via="' + escapeHtml(edge.id()) + '"><button type="button" class="dt-option-label">' +
        escapeHtml(label) + '</button>' + optionDesc(edge) + '</div>';
    }

    // Clicking an arrow opens its parent node and points out the matching option
    function focusOption(edge) {
      edge.addClass('selected');
      Array.prototype.forEach.call(detailEl.querySelectorAll('[data-via]'), function (opt) {
        if (opt.getAttribute('data-via') === edge.id()) opt.classList.add('dt-option-focus');
      });
    }

    function backHtml() {
      if (!history.length) return '';
      var prev = history[history.length - 1].ele;
      var title = prev ? prev.data('label') : 'Start';
      return '<button type="button" class="dt-back" data-back title="Back to: ' + escapeHtml(title) +
        '">← Back</button>';
    }

    function showDetail(node, via) {
      if (!node) {
        detailEl.innerHTML = backHtml() + '<p class="dt-detail-empty">Click any box or arrow in the diagram ' +
          'to see more detail here.</p>' + goButton(root, 'Start at the top');
        return;
      }
      var d = node.data();
      var html = backHtml() +
        '<span class="dt-detail-kind dt-kind-' + d.kind + '">' + KIND_NAMES[d.kind] + '</span>';
      if (via && via.data('label')) {
        html += '<div class="dt-detail-via' + toneClass(via) + '">You chose: <b>' + escapeHtml(via.data('label')) + '</b></div>';
      }
      html += '<h4 class="dt-detail-title">' + escapeHtml(d.label) + '</h4>';
      if (d.detail) html += '<div class="dt-detail-body">' + d.detail + '</div>';
      detailEl.innerHTML = html + nextHtml(node);
      Array.prototype.forEach.call(detailEl.querySelectorAll('.dt-detail-body a, .dt-option-desc a'), function (a) {
        a.target = '_blank';
        a.rel = 'noopener';
      });
    }

    // Previously shown panels, for the Back button. Going back doesn't add to it.
    var history = [];
    var current = { ele: null, via: null };

    function select(ele, via, isBack) {
      ele = ele && ele.length ? ele : null;
      var same = ele && current.ele && ele.same(current.ele);
      if (!isBack && !same && (current.ele || history.length)) history.push(current);
      current = { ele: ele, via: via };
      highlight(ele);
      showDetail(ele, via);
      if (ele) {
        // Bring the node into view if the diagram is zoomed in or panned away
        var ext = cy.extent(), bb = ele.boundingBox();
        if (bb.x1 < ext.x1 || bb.x2 > ext.x2 || bb.y1 < ext.y1 || bb.y2 > ext.y2) {
          cy.animate({ center: { eles: ele } }, { duration: 200 });
        }
      }
    }

    function back() {
      if (!history.length) return;
      var prev = history.pop();
      select(prev.ele, prev.via, true);
    }

    function onDetailClick(ev) {
      if (ev.target.closest('[data-back]')) return back();
      if (ev.target.closest('a')) return;   // let links inside option text open normally
      var btn = ev.target.closest('[data-go]');
      if (!btn) return;
      var via = btn.getAttribute('data-via');
      select(cy.getElementById(btn.getAttribute('data-go')), via ? cy.getElementById(via) : null);
    }

    var resizeTimer;
    var resizePending = false;   // the window was resized while the container was hidden
    function onResize() {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(function () {
        if (container.clientWidth) sizeToContent();
        else resizePending = true;
      }, 150);
    }

    // Re-read the colours when the page switches between light and dark mode
    var themeObserver = new MutationObserver(function () {
      theme = readTheme(container);
      cy.style(buildStyle(theme));
    });

    cy.on('tap', 'node', function (ev) { select(ev.target, null); });
    cy.on('tap', 'edge', function (ev) {
      select(ev.target.source(), null);
      focusOption(ev.target);
    });
    cy.on('tap', function (ev) { if (ev.target === cy) select(null); });
    cy.on('mouseover', 'node, edge', function () { container.style.cursor = 'pointer'; });
    cy.on('mouseout', 'node, edge', function () { container.style.cursor = ''; });
    detailEl.addEventListener('click', onDetailClick);
    window.addEventListener('resize', onResize);
    themeObserver.observe(document.body, { attributes: true, attributeFilter: ['class'] });

    sizeToContent();
    showDetail(null);

    return {
      cy: cy,
      fit: fit,
      refresh: function () {
        if (resizePending) { resizePending = false; sizeToContent(); }
      },
      select: function (id) { select(cy.getElementById(id), null); },
      back: back,
      reset: function () {
        history = [];
        select(null, null, true);
        fit();
      },
      zoomBy: function (factor) {
        cy.zoom({ level: cy.zoom() * factor, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
      },
      destroy: function () {
        detailEl.removeEventListener('click', onDetailClick);
        window.removeEventListener('resize', onResize);
        themeObserver.disconnect();
        cy.destroy();
      }
    };
  }

  global.renderDecisionTree = renderDecisionTree;
})(window);
