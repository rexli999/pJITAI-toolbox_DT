/*
 * Interactive decision tree for the Resources section.
 * Needs cytoscape, dagre and cytoscape-dagre loaded first.
 *
 *   var dt = renderDecisionTree(containerEl, tree, detailEl);
 *   dt.back(); dt.reset(); dt.fit(); dt.zoomBy(1.2); dt.select('node_id'); dt.destroy();
 *   dt.refresh();   // call when a hidden container (e.g. a closed <details>) is shown again
 *
 * tree = {nodes: [{id, kind, label, detail, tone?}], edges: [{id, from, to, label, detail, order, tone?}]}
 * Edge tone ('green' | 'orange') tints an edge's label and its option card in the panel.
 * Node tone 'optional' draws the box with a dashed outline and calls it an optional step.
 * Sibling boxes of the same kind (options of one decision) share the widest one's width.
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
  var STEM_LABEL_GAP = 10;   // from the parent row down to the top of a label beside the stem, px
  var LABEL_BAR_GAP = 8;   // between a label and the bar (or the split) it belongs to, px
  var STEM_CLEAR = 16;  // between the stem and a label beside it, px
  var MIN_STEM = 24;   // least distance from a decision down to its split, px
  var MIN_DROP = 28;   // least distance from the bar down to a child, px
  var ARROW_GAP = 16;   // from the bottom of a label on a drop down to the child box, px
  var MIN_ROW_GAP = 44;   // least vertical gap between rows of boxes, px
  var SNAP_X = 12;   // a child this close to straight under its only parent is lined up with it, px
  var BRANCH_PAST = 16;   // a side branch bends this far past the end of its label, px
  var MIN_NODE_GAP = 80;   // least horizontal gap between options of the same decision, px (was 36 until 2026-12-24)
  var MIN_BRANCH_DX = 125;   // least horizontal distance from a decision to an option beside it, px
  var SUBTREE_GAP = 40;  // least horizontal gap between boxes of different branches, px
  var LEAF_SIBLING_GAP = 40;   // ... between options of the same decision that are both final steps, px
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

  // Horizontal gap between neighbouring boxes. Each arrow label sits on the
  // arrow's last drop, centred above its child, so sibling boxes must be far
  // enough apart that their labels don't touch.
  function nodeSeparation(els) {
    var width = {}, out = {}, sep = MIN_NODE_GAP;
    els.forEach(function (el) {
      if (el.group === 'nodes') width[el.data.id] = el.data.w;
      else (out[el.data.source] = out[el.data.source] || []).push(el.data);
    });
    Object.keys(out).forEach(function (src) {
      var kids = out[src];   // in 'order' sequence, which is how dagre places them
      for (var i = 1; i < kids.length; i++) {
        var a = kids[i - 1], b = kids[i];
        if (!a.lw || !b.lw) continue;
        sep = Math.max(sep, (a.lw + b.lw) / 2 + LABEL_GAP - (width[a.target] + width[b.target]) / 2);
      }
    });
    return Math.ceil(sep);
  }

  // Horizontal positions: a tidy tree layout, replacing dagre's x (dagre still
  // sets the rows). Each box hangs under one tree parent: its parent in the
  // nearest row above (where arrows merge, the other arrows become elbows).
  // Subtrees are packed as close as the gaps allow, row by row: options of the
  // same decision keep MIN_NODE_GAP (LEAF_SIBLING_GAP if both are final steps)
  // and room for their labels at the split; boxes of different branches only
  // need SUBTREE_GAP. Each parent is then
  // centred over its options, so a decision's branches are balanced.
  function tidyX(cy, rowOf) {
    var treeParent = {};
    cy.nodes().forEach(function (n) {
      var best = null;
      n.incomers('edge').forEach(function (e) {
        if (!best || rowOf[e.source().id()] > rowOf[best.id()]) best = e.source();
      });
      if (best) treeParent[n.id()] = best.id();
    });

    // How far an option must sit from its decision: past the label beside the stem
    function reach(e) { return STEM_CLEAR + e.data('lw') + BRANCH_PAST; }

    // Contour of a subtree: for each row it reaches, [left, right] relative to its root
    function merge(into, contour, dx) {
      Object.keys(contour).forEach(function (row) {
        var l = contour[row][0] + dx, r = contour[row][1] + dx;
        into[row] = into[row] ? [Math.min(into[row][0], l), Math.max(into[row][1], r)] : [l, r];
      });
      return into;
    }
    function packNext(acc, contour, siblingRow, siblingGap) {   // least offset that keeps the gaps
      var off = -Infinity, accRight = -Infinity, subLeft = Infinity;
      Object.keys(contour).forEach(function (row) {
        subLeft = Math.min(subLeft, contour[row][0]);
        if (!acc[row]) return;
        var gap = +row === siblingRow ? siblingGap : SUBTREE_GAP;
        off = Math.max(off, acc[row][1] + gap - contour[row][0]);
      });
      if (off === -Infinity) {   // no shared rows: just keep them apart
        Object.keys(acc).forEach(function (row) { accRight = Math.max(accRight, acc[row][1]); });
        off = accRight + SUBTREE_GAP - subLeft;
      }
      return off;
    }

    function layout(n) {   // returns { contour, items: [[node, x relative to n]] }
      var half = n.data('w') / 2, own = {};
      own[rowOf[n.id()]] = [-half, half];
      var edges = n.outgoers('edge').filter(function (e) {
        return treeParent[e.target().id()] === n.id();
      }).toArray();   // in 'order' sequence
      if (!edges.length) return { contour: own, items: [[n, 0]] };
      var subs = edges.map(function (e) { return layout(e.target()); });
      var siblingRow = Math.min.apply(null, edges.map(function (e) { return rowOf[e.target().id()]; }));
      var offsets = [0], acc = merge({}, subs[0].contour, 0);
      for (var i = 1; i < subs.length; i++) {
        // Options that are both final steps need no room for branches below them
        var bothFinal = !edges[i - 1].target().outgoers('edge').length && !edges[i].target().outgoers('edge').length;
        var off = packNext(acc, subs[i].contour, siblingRow, bothFinal ? LEAF_SIBLING_GAP : MIN_NODE_GAP);
        if (edges.length === 2) off = Math.max(off, offsets[0] + reach(edges[0]) + reach(edges[1]));
        offsets.push(off);
        merge(acc, subs[i].contour, off);
      }
      var centre = (offsets[0] + offsets[offsets.length - 1]) / 2;
      var items = [[n, 0]];
      subs.forEach(function (sub, i) {
        sub.items.forEach(function (it) { items.push([it[0], it[1] + offsets[i] - centre]); });
      });
      return { contour: merge(merge({}, acc, -centre), own, 0), items: items };
    }

    var acc = {}, x = 0;
    cy.nodes().roots().forEach(function (root, i) {
      var t = layout(root);
      if (i > 0) x = packNext(acc, t.contour, -1, SUBTREE_GAP);
      merge(acc, t.contour, x);
      t.items.forEach(function (it) { it[0].position('x', it[1] + x); });
    });
  }

  // Arrows are elbow connectors: a stem down from the parent, a split into a
  // horizontal bar, then a drop into each child. The two options' labels sit
  // side by side at the split, just above their own branch of the bar, so they
  // are easy to compare. An option that goes straight down has its label on
  // the line just below the split. The stem grows to fit the labels beside it.
  // dagre uses one gap for every row. Afterwards this lines up children that are
  // almost straight under their parent, sets each row gap's height, and stores
  // per arrow: 'turn' (bend, px below its source box), 'loff' (label position,
  // px along the arrow from its source box) and 'lmx'/'lmy' (label shift from there).
  function layoutRowsAndElbows(cy) {
    var rows = [];
    cy.nodes().forEach(function (n) {
      var y = Math.round(n.position('y'));
      if (rows.indexOf(y) === -1) rows.push(y);
    });
    rows.sort(function (a, b) { return a - b; });
    var rowOf = {};
    cy.nodes().forEach(function (n) { rowOf[n.id()] = rows.indexOf(Math.round(n.position('y'))); });

    tidyX(cy, rowOf);

    // Every option of a decision should leave the split sideways, like a typical
    // left/right branch. If one option sits straight below the decision and the
    // other options are all on one side, that option must bend past its label.
    // Preferably the decision itself moves toward its other options (into free
    // space, so the diagram doesn't get wider); otherwise the option, with
    // everything below it, moves to the free side.
    cy.nodes('[kind = "decision"]').forEach(function (d) {
      var sx = d.position('x'), left = 0, right = 0, straight = [];
      d.outgoers('edge').forEach(function (e) {
        var dx = e.target().position('x') - sx;
        if (Math.abs(dx) < SNAP_X) straight.push(e);
        else if (dx < 0) left++;
        else right++;
      });
      if (straight.length !== 1 || (left && right) || !(left || right)) return;
      var e = straight[0], child = e.target(), dir = left ? 1 : -1;
      var delta = dir * (STEM_CLEAR + e.data('lw') + BRANCH_PAST) - (child.position('x') - sx);
      if (canMoveDecision(d, -delta)) {
        d.position('x', sx - delta);
      } else {
        child.union(child.successors('node')).forEach(function (n) {
          n.position('x', n.position('x') + delta);
        });
        pushApart(dir);
      }
    });

    // The layout above packs a box shared by two decisions (one higher up) under
    // the lower decision, which can squeeze the higher one's branches. Spread each
    // side out to MIN_BRANCH_DX: the nearest option on that side moves out, with
    // everything below it that hasn't already moved.
    cy.nodes('[kind = "decision"]').forEach(function (d) {
      var sx = d.position('x'), moved = {};
      [-1, 1].forEach(function (side) {
        var opts = d.outgoers('edge').targets().filter(function (t) {
          return side * (t.position('x') - sx) >= SNAP_X;
        });
        if (!opts.length) return;
        var nearest = Math.min.apply(null, opts.map(function (t) { return side * (t.position('x') - sx); }));
        var need = MIN_BRANCH_DX - nearest;
        if (need <= 0) return;
        opts.union(opts.successors('node')).forEach(function (n) {
          if (moved[n.id()]) return;
          moved[n.id()] = true;
          n.position('x', n.position('x') + side * need);
        });
        pushApart(side);
      });
    });

    // Can decision d move sideways by 'shift' without hitting a box in its row,
    // turning another option into a straight drop, or putting its labels (beside
    // its stem) on top of an arrow that passes down through the gap below it?
    function canMoveDecision(d, shift) {
      var r = rowOf[d.id()], nx = d.position('x') + shift, w = d.data('w');
      var blocked = cy.nodes().some(function (n) {
        return n !== d && rowOf[n.id()] === r &&
          Math.abs(n.position('x') - nx) < (n.data('w') + w) / 2 + MIN_NODE_GAP;
      });
      if (blocked) return false;
      var spans = [];
      var stillSideways = d.outgoers('edge').every(function (e) {
        var dx = e.target().position('x') - d.position('x');
        if (Math.abs(dx) < SNAP_X) {   // the option being made a side branch
          spans.push(shift < 0 ? [nx + STEM_CLEAR, nx + STEM_CLEAR + e.data('lw')]
                               : [nx - STEM_CLEAR - e.data('lw'), nx - STEM_CLEAR]);
          return true;
        }
        var ndx = e.target().position('x') - nx;
        spans.push(ndx < 0 ? [nx - STEM_CLEAR - e.data('lw'), nx - STEM_CLEAR]
                           : [nx + STEM_CLEAR, nx + STEM_CLEAR + e.data('lw')]);
        return Math.abs(ndx) >= SNAP_X + BRANCH_PAST && (ndx < 0) === (dx < 0);
      });
      if (!stillSideways) return false;
      return !cy.edges().some(function (e) {   // arrows passing down through d's gap
        if (e.source() === d || rowOf[e.source().id()] >= r || rowOf[e.target().id()] <= r) return false;
        var x = e.target().position('x');
        return spans.some(function (sp) { return x > sp[0] - LABEL_GAP && x < sp[1] + LABEL_GAP; });
      });
    }

    // After a move, push boxes over (in the move's direction) so none overlap
    function pushApart(dir) {
      rows.forEach(function (_, r) {
        var inRow = cy.nodes().filter(function (n) { return rowOf[n.id()] === r; }).toArray();
        inRow.sort(function (a, b) { return dir * (a.position('x') - b.position('x')); });
        for (var i = 1; i < inRow.length; i++) {
          var prev = inRow[i - 1], cur = inRow[i];
          var gap = dir * (cur.position('x') - prev.position('x')) - (prev.data('w') + cur.data('w')) / 2;
          if (gap < SUBTREE_GAP) cur.position('x', cur.position('x') + dir * (SUBTREE_GAP - gap));
        }
      });
    }

    function extents() {   // top and bottom edge of each row's boxes
      var top = rows.map(function () { return Infinity; });
      var bottom = rows.map(function () { return -Infinity; });
      cy.nodes().forEach(function (n) {
        var r = rowOf[n.id()], y = n.position('y'), h = n.data('h') / 2;
        top[r] = Math.min(top[r], y - h);
        bottom[r] = Math.max(bottom[r], y + h);
      });
      return { top: top, bottom: bottom };
    }

    // Decide where each label goes. Per source: the nearest option on each side
    // gets its label beside the stem. An option straight below takes a free side
    // (right first), so two options always sit side by side. Any others get
    // their label on their drop, below the split.
    var place = {};
    cy.nodes().forEach(function (src) {
      var sx = src.position('x'), nearest = {}, below = [];
      src.outgoers('edge').forEach(function (e) {
        if (!e.data('lh')) return;
        var dx = e.target().position('x') - sx;
        place[e.id()] = 'drop';
        if (Math.abs(dx) <= 0.5) { below.push(e); return; }
        var side = dx < 0 ? 'left' : 'right';
        if (!nearest[side] || Math.abs(dx) < nearest[side].dx) nearest[side] = { e: e, dx: Math.abs(dx) };
      });
      ['right', 'left'].forEach(function (side) {
        if (!nearest[side] && below.length) nearest[side] = { e: below.shift() };
      });
      Object.keys(nearest).forEach(function (side) { place[nearest[side].e.id()] = side; });
    });

    // Each arrow splits in the gap under its source's row. Per gap: the stem fits
    // the tallest label beside it, and the part below the split fits the tallest drop label.
    var besideH = rows.map(function () { return 0; });
    var dropH = rows.map(function () { return 0; });
    cy.edges().forEach(function (e) {
      if (!e.data('lh')) return;
      var r = rowOf[e.source().id()];
      if (place[e.id()] === 'drop') dropH[r] = Math.max(dropH[r], e.data('lh'));
      else besideH[r] = Math.max(besideH[r], e.data('lh'));
    });
    var stem = rows.map(function (_, r) {
      return Math.max(MIN_STEM, besideH[r] ? STEM_LABEL_GAP + besideH[r] + LABEL_BAR_GAP : 0);
    });
    var labelled = rows.map(function (_, r) { return besideH[r] || dropH[r]; });

    var ext = extents();
    var offset = 0;
    var offsets = rows.map(function (_, r) {
      var o = offset;
      if (r < rows.length - 1) {
        var needed = labelled[r]
          ? stem[r] + (dropH[r] ? LABEL_BAR_GAP + dropH[r] + ARROW_GAP : MIN_DROP)
          : MIN_ROW_GAP;
        offset += Math.max(0, needed - (ext.top[r + 1] - ext.bottom[r]));
      }
      return o;
    });
    cy.nodes().forEach(function (n) {
      n.position('y', n.position('y') + offsets[rowOf[n.id()]]);
    });

    ext = extents();
    cy.edges().forEach(function (e) {
      var src = e.source(), tgt = e.target(), r = rowOf[src.id()];
      var gapTop = ext.bottom[r];
      var gapBottom = r < rows.length - 1 ? ext.top[r + 1] : gapTop + MIN_ROW_GAP;
      var bar = labelled[r] ? gapTop + stem[r] : (gapTop + gapBottom) / 2;
      e.data('turn', Math.max(1, bar - (src.position('y') + src.data('h') / 2)));
      if (!e.data('lh')) return;

      // Where the label's centre should be
      var sx = src.position('x'), tx = tgt.position('x');
      var tgtTop = tgt.position('y') - tgt.data('h') / 2;
      var lw = e.data('lw'), lh = e.data('lh'), cx, cy_;
      if (place[e.id()] === 'drop') {
        cx = tx;
        cy_ = bar + LABEL_BAR_GAP + lh / 2;
      } else {
        cx = sx + (place[e.id()] === 'left' ? -1 : 1) * (STEM_CLEAR + lw / 2);
        cy_ = bar - LABEL_BAR_GAP - lh / 2;
      }
      // Source labels sit on the arrow, 'loff' px along it from the source box, then
      // shift by the margins. Labels beside the stem anchor on the split point, which
      // siblings share, so they line up exactly; labels on a drop anchor on the drop.
      var stemLen = bar - (src.position('y') + src.data('h') / 2), ax, ay, along;
      if (place[e.id()] === 'drop') {
        ax = tx;
        ay = Math.min(Math.max(cy_, bar), tgtTop);
        along = stemLen + Math.abs(tx - sx) + (ay - bar);
      } else {
        ax = sx;
        ay = bar;
        along = stemLen;
      }
      e.data({ loff: along, lmx: cx - ax, lmy: cy_ - ay });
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
      { selector: 'node[tone = "optional"]', style: {   // an optional step: dashed outline
        'border-style': 'dashed', 'border-dash-pattern': [7, 4] } },
      { selector: 'edge', style: {
        'curve-style': 'round-taxi', 'taxi-direction': 'downward', 'taxi-turn': 'data(turn)',
        'taxi-turn-min-distance': 4, 'taxi-radius': 6,
        'width': 2, 'line-color': t.edge,
        'target-arrow-color': t.edge, 'target-arrow-shape': 'triangle', 'arrow-scale': 1.1,
        // The label is a source label, placed by layoutRowsAndElbows (see there)
        'source-label': 'data(label)', 'source-text-offset': 'data(loff)',
        'source-text-margin-x': 'data(lmx)', 'source-text-margin-y': 'data(lmy)',
        'text-wrap': 'wrap', 'text-max-width': EDGE_TEXT_WIDTH,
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
        id: n.id, kind: n.kind, label: n.label, detail: n.detail || '', tone: n.tone || '',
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
        turn: 20, loff: 20, lmx: 0, lmy: 0,   // elbow bend and label position; set after layout
        lw: label ? m.width + 2 * LABEL_PAD : 0,           // label box size, px
        lh: label ? m.lines * EDGE_LINE_HEIGHT + 2 * LABEL_PAD : 0 } });
    });
    matchSiblingWidths(els, tree);
    return els;
  }

  // Options of one decision are easier to compare when they look alike, so
  // boxes of the same kind under the same parent all take the widest one's width.
  // Only the box widens: the text keeps its own wrap width and stays centred.
  // A box with two parents joins both groups (union-find), and they merge.
  function matchSiblingWidths(els, tree) {
    var data = {}, group = {};
    els.forEach(function (el) { if (el.group === 'nodes') data[el.data.id] = el.data; });
    function find(id) { while (group[id] !== id) id = group[id] = group[group[id]]; return id; }
    Object.keys(data).forEach(function (id) { group[id] = id; });
    var firstOfKind = {};   // parent id + kind -> first child seen
    tree.edges.forEach(function (e) {
      var key = e.from + '\u0000' + data[e.to].kind;
      if (firstOfKind[key] === undefined) firstOfKind[key] = e.to;
      else group[find(e.to)] = find(firstOfKind[key]);
    });
    var widest = {};
    Object.keys(data).forEach(function (id) {
      var root = find(id);
      widest[root] = Math.max(widest[root] || 0, data[id].w);
    });
    Object.keys(data).forEach(function (id) { data[id].w = widest[find(id)]; });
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
    layoutRowsAndElbows(cy);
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
      // A decision's arrows are options to pick from. A step's arrows are either all
      // unlabelled (do every one of them) or all labelled (cases: follow the one that
      // applies); csv_to_trees.py rejects a mix.
      var title, useEdgeLabel;
      if (node.data('kind') === 'decision') {
        title = 'Your options'; useEdgeLabel = true;
      } else if (out.length === 1) {
        title = 'Continue to the next step'; useEdgeLabel = false;
      } else if (out[0].data('label')) {
        title = 'Follow the case that applies'; useEdgeLabel = true;
      } else {
        title = 'Do each of these next steps'; useEdgeLabel = false;
      }
      return '<div class="dt-detail-next"><div class="dt-detail-next-title">' + title + '</div>' +
        out.map(function (e) {
          return optionCard(e, useEdgeLabel ? e.data('label') : e.target().data('label'));
        }).join('') + '</div>';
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
        '<span class="dt-detail-kind dt-kind-' + d.kind + (d.tone === 'optional' ? ' dt-kind-optional' : '') + '">' +
        (d.tone === 'optional' ? 'Optional ' + KIND_NAMES[d.kind].toLowerCase() : KIND_NAMES[d.kind]) + '</span>';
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
