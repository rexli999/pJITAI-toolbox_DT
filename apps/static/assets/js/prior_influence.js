/* Prior-influence panels on the Configuration Summary (includes/prior_influence.html).
 *
 * Each series has p (its equal-weight point n50); its prior weight after n observations is
 * w(n) = p / (p + n), as in apps/home/prior_influence.py (prior_weight). The three panels share
 * one observation count n (number input or hover) and one x-range 0..N. Everything is
 * computed here from the page's JSON: no request is sent and nothing is saved.
 */
(function () {
    'use strict';
    var root = document.getElementById('pi-root');
    var dataEl = document.getElementById('pi-data');
    if (!root || !dataEl) return;
    var data = JSON.parse(dataEl.textContent);

    // Categorical slots in fixed order (dataviz reference palette), light and dark steps.
    var SLOTS_LIGHT = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'];
    var SLOTS_DARK = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263'];
    // Dash patterns: a second encoding, so overlapping or same-hue lines stay distinguishable.
    var DASHES = ['', '7 4', '2 3', '10 3 2 3'];
    var SVGNS = 'http://www.w3.org/2000/svg';

    var panels = [
        {key: 'alpha', series: data.alpha || []},
        {key: 'beta', series: data.beta || []},
        {key: 'error', series: data.error ? [data.error] : []}
    ];
    panels.forEach(function (panel) {
        panel.el = root.querySelector('.pi-panel[data-panel="' + panel.key + '"]');
        panel.plot = panel.el.querySelector('.pi-plot');
        panel.legend = panel.el.querySelector('.pi-legend');
    });
    // The panels share one x-axis label, drawn under the last (bottom) panel only.
    panels[panels.length - 1].xlabel = root.getAttribute('data-xlabel');

    var numIn = document.getElementById('pi-n');
    var horizonIn = document.getElementById('pi-horizon');
    var state = {n: 20, N: 200};

    function weight(n, p) {  // p / (p + n) without overflow; w(0) = 1
        if (n <= 0) return 1;
        if (n <= p) return 1 / (1 + n / p);
        var r = p / n;
        return r / (1 + r);
    }

    function isDark() { return document.body.classList.contains('dark'); }

    // Line style follows the entity (intercept/treatment = 0, k-th covariate = k), so a covariate
    // looks the same in the α and β panels. The single σ² line uses the neutral text color.
    function style(s) {
        if (s.entity === null || s.entity === undefined) {
            return {color: isDark() ? '#e9ecef' : '#3f4d67', dash: ''};
        }
        var e = s.entity, slots = isDark() ? SLOTS_DARK : SLOTS_LIGHT;
        return {color: slots[e % slots.length], dash: DASHES[(e + Math.floor(e / slots.length)) % DASHES.length]};
    }

    function fmtPct(w) { return (100 * w).toFixed(1) + '%'; }
    function fmtCount(x) {
        if (Number.isInteger(x) || x >= 1000) return Math.round(x).toLocaleString();
        if (x >= 100) return x.toFixed(0);
        if (x >= 10) return x.toFixed(1);
        if (x >= 0.01) return x.toFixed(2);
        return x.toPrecision(2);
    }
    function niceStep(span, count) {
        var raw = span / count, mag = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / mag;
        return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * mag;
    }
    function niceCeil(x) {  // a round horizon at or above x: 1, 2 or 5 times a power of ten
        var mag = Math.pow(10, Math.floor(Math.log10(x)));
        return [1, 2, 5, 10].map(function (k) { return k * mag; }).filter(function (v) { return v >= x; })[0];
    }

    function el(name, attrs, parent) {
        var node = document.createElementNS(SVGNS, name);
        Object.keys(attrs).forEach(function (k) { node.setAttribute(k, attrs[k]); });
        if (parent) parent.appendChild(node);
        return node;
    }

    function drawLegend(panel) {
        panel.legend.textContent = '';
        if (panel.series.length < 2) return;  // one line: the panel title names it
        panel.series.forEach(function (s) {
            var st = style(s), item = document.createElement('span');
            item.className = 'pi-legend-item';
            var key = el('svg', {width: 26, height: 10, 'aria-hidden': 'true'}, item);
            el('line', {x1: 1, y1: 5, x2: 25, y2: 5, stroke: st.color, 'stroke-width': 2,
                        'stroke-dasharray': st.dash, 'stroke-linecap': 'round'}, key);
            var text = document.createElement('span');
            text.textContent = s.label;
            item.appendChild(text);
            panel.legend.appendChild(item);
        });
    }

    function drawPanel(panel) {
        // Same plot height and x-range in every panel; only the bottom one leaves room for the x label.
        var m = {l: 64, r: 58, t: 10, b: panel.xlabel ? 40 : 24}, ph = 150;
        var W = Math.max(280, panel.plot.clientWidth), H = m.t + ph + m.b;
        var pw = W - m.l - m.r, N = state.N;
        var x = function (n) { return m.l + (n / N) * pw; };
        var y = function (w) { return m.t + (1 - w) * ph; };
        var muted = isDark() ? '#c0c8d0' : '#6c757d';
        var grid = isDark() ? '#3d4b5e' : '#e9ecef';

        panel.plot.textContent = '';
        panel.plot.setAttribute('aria-label', panel.plot.getAttribute('data-label') + ' Equal-weight points: ' +
            panel.series.map(function (s) { return s.label + ' at n = ' + fmtCount(s.p); }).join('; ') + '.');
        var svg = el('svg', {width: W, height: H, viewBox: '0 0 ' + W + ' ' + H, class: 'pi-svg'}, panel.plot);
        panel.geom = {m: m, pw: pw, x: x, y: y, svg: svg};

        // Gridlines and y labels (0-100%); the 50% line is the dashed reference instead.
        [0, 0.25, 0.75, 1].forEach(function (w) {
            el('line', {x1: m.l, x2: m.l + pw, y1: y(w), y2: y(w), stroke: grid, 'stroke-width': 1}, svg);
        });
        [0, 0.25, 0.5, 0.75, 1].forEach(function (w) {
            var t = el('text', {x: m.l - 6, y: y(w) + 4, 'text-anchor': 'end', fill: muted, class: 'pi-tick'}, svg);
            t.textContent = (100 * w) + '%';
        });
        var step = niceStep(N, 5);
        for (var v = 0; v <= N + 1e-9; v += step) {
            var t = el('text', {x: x(v), y: m.t + ph + 16, 'text-anchor': 'middle', fill: muted, class: 'pi-tick'}, svg);
            t.textContent = fmtCount(v);
        }
        if (panel.xlabel) {
            var xl = el('text', {x: m.l + pw / 2, y: H - 4, 'text-anchor': 'middle', fill: muted, class: 'pi-axis-label'}, svg);
            xl.textContent = panel.xlabel;
        }
        var yx = 14, yy = m.t + ph / 2;
        var yl = el('text', {x: yx, y: yy, 'text-anchor': 'middle', fill: muted, class: 'pi-axis-label',
                             transform: 'rotate(-90 ' + yx + ' ' + yy + ')'}, svg);
        yl.textContent = root.getAttribute('data-ylabel');

        // Data lines, sampled at about one point per pixel (exact formula, no interpolation of rounded values).
        var samples = Math.min(Math.ceil(N), Math.ceil(pw));
        panel.series.forEach(function (s) {
            var st = style(s), pts = [];
            for (var i = 0; i <= samples; i++) {
                var n = (i / samples) * N;
                pts.push(x(n).toFixed(1) + ',' + y(weight(n, s.p)).toFixed(1));
            }
            el('polyline', {points: pts.join(' '), fill: 'none', stroke: st.color, 'stroke-width': 2,
                            'stroke-dasharray': st.dash, 'stroke-linejoin': 'round', 'stroke-linecap': 'round'}, svg);
        });

        // 50% reference line over the plot, labelled; then the equal-weight dots on top.
        el('line', {x1: m.l, x2: m.l + pw, y1: y(0.5), y2: y(0.5), stroke: muted, 'stroke-width': 1.5,
                    'stroke-dasharray': '6 4'}, svg);
        // Its name sits in the right margin, clear of the data lines.
        ['Equal', 'weight'].forEach(function (word, i) {
            var t = el('text', {x: m.l + pw + 6, y: y(0.5) - 2 + 12 * i, fill: muted, class: 'pi-tick'}, svg);
            t.textContent = word;
        });
        var surface = isDark() ? '#2C394B' : '#ffffff';
        panel.series.forEach(function (s) {
            if (s.p > N) return;
            el('circle', {cx: x(s.p), cy: y(0.5), r: 4.5, fill: style(s).color, stroke: surface, 'stroke-width': 2}, svg);
        });

        // Shared count: vertical guide at n.
        panel.guide = el('line', {y1: m.t, y2: m.t + ph, stroke: isDark() ? '#e9ecef' : '#3f4d67',
                                  'stroke-width': 1, class: 'pi-guide'}, svg);
        panel.markers = panel.series.map(function (s) {
            return el('circle', {r: 4, fill: style(s).color, stroke: surface, 'stroke-width': 2}, svg);
        });

        // Hover target over the whole plot area: it sets the shared n.
        var hit = el('rect', {x: m.l, y: m.t, width: pw, height: ph, fill: 'transparent', class: 'pi-hit'}, svg);
        // Near an equal-weight dot (within 6 px) the guide snaps to that exact n50; elsewhere to whole n.
        hit.addEventListener('pointermove', function (ev) {
            var px = ev.clientX - svg.getBoundingClientRect().left;
            var n = Math.max(0, Math.min(N, ((px - m.l) / pw) * N));
            var snap = null;
            panel.series.forEach(function (s) {
                var d = Math.abs(x(s.p) - px);
                if (s.p <= N && d <= 6 && (snap === null || d < snap.d)) snap = {d: d, n: s.p};
            });
            setN(snap ? snap.n : (N > 400 ? n : Math.round(n)), panel, ev);
        });
        hit.addEventListener('pointerleave', function () { hideTip(panel); });
        drawGuide(panel);
    }

    function drawGuide(panel) {
        var g = panel.geom, n = Math.min(state.n, state.N);
        panel.guide.setAttribute('x1', g.x(n));
        panel.guide.setAttribute('x2', g.x(n));
        panel.series.forEach(function (s, i) {
            panel.markers[i].setAttribute('cx', g.x(n));
            panel.markers[i].setAttribute('cy', g.y(weight(n, s.p)));
        });
    }

    function tip(panel) {
        if (!panel.tip) {
            panel.tip = document.createElement('div');
            panel.tip.className = 'pi-tooltip';
            panel.tip.setAttribute('aria-hidden', 'true');
            panel.plot.parentNode.appendChild(panel.tip);
        }
        return panel.tip;
    }
    function showTip(panel, ev) {
        var t = tip(panel);
        t.textContent = '';
        var head = document.createElement('div');
        head.className = 'pi-tooltip-head';
        head.textContent = 'n = ' + fmtCount(state.n) + ': prior mean weight';
        t.appendChild(head);
        panel.series.forEach(function (s) {
            var row = document.createElement('div'), sw = document.createElement('span'), lab = document.createElement('span'),
                val = document.createElement('b'), eq = document.createElement('span');
            row.className = 'pi-tooltip-row';
            sw.className = 'pi-swatch';
            sw.style.background = style(s).color;
            lab.textContent = s.label;
            val.textContent = fmtPct(weight(state.n, s.p));
            eq.className = 'pi-tooltip-eq' + (Math.abs(s.p - state.n) < 1e-9 ? ' pi-at-eq' : '');
            eq.textContent = '50% at n = ' + fmtCount(s.p) + (s.p > state.N ? ' (beyond chart)' : '');
            row.appendChild(sw); row.appendChild(lab); row.appendChild(val); row.appendChild(eq);
            t.appendChild(row);
        });
        var box = panel.el.getBoundingClientRect(), left = ev.clientX - box.left + 14;
        t.style.display = 'block';
        if (left + t.offsetWidth > box.width) left = ev.clientX - box.left - t.offsetWidth - 14;
        t.style.left = Math.max(0, left) + 'px';
        t.style.top = (ev.clientY - box.top + 12) + 'px';
    }
    function hideTip(panel) { if (panel.tip) panel.tip.style.display = 'none'; }

    // "≈ [number] [unit] at k decision points/period". The number (right-aligned) and the unit each sit in
    // their own slot, as wide as a hidden sizer in the same grid cell. The number's sizer is the largest
    // estimate the chart allows (n never exceeds the "Show up to" value N, so N / k with one decimal) and
    // the unit's is its plural, so the unit, the rest of the line and the "Show up to" box stay put as n
    // changes; they only shift when N does.
    function slot(cls, sizerText, align) {
        var box = document.createElement('span'), sizer = document.createElement('span'), text = document.createElement('span');
        box.className = 'pi-days-slot ' + align;
        sizer.className = 'pi-days-sizer';
        sizer.setAttribute('aria-hidden', 'true');
        sizer.textContent = sizerText;
        text.className = cls;
        box.appendChild(sizer);
        box.appendChild(text);
        return box;
    }
    function renderDays() {
        var out = document.getElementById('pi-n-days'), k = data.decision_points_n, per = data.decision_points_period;
        if (!k || !per) { out.textContent = ''; return; }
        var p = per.toLowerCase();
        if (!out.querySelector('.pi-days-num')) {
            out.textContent = '';
            out.appendChild(document.createTextNode('≈ '));
            out.appendChild(slot('pi-days-num', '', 'pi-right'));
            out.appendChild(document.createTextNode(' '));
            out.appendChild(slot('pi-days-unit', p + 's', 'pi-left'));
            out.appendChild(document.createTextNode(' at ' + fmtCount(k) + ' decision point' + (k === 1 ? '' : 's') + '/' + p));
        }
        out.querySelector('.pi-right .pi-days-sizer').textContent = Math.floor(state.N / k).toLocaleString() + '.9';
        var periods = +(state.n / k).toFixed(1);
        out.querySelector('.pi-days-num').textContent = periods.toLocaleString(undefined, {maximumFractionDigits: 1});
        out.querySelector('.pi-days-unit').textContent = p + (periods === 1 ? '' : 's');
    }

    function setN(n, hovered, ev) {
        state.n = n;
        numIn.value = Number.isInteger(n) ? n : +n.toFixed(2);
        panels.forEach(drawGuide);
        renderDays();
        if (hovered && ev) showTip(hovered, ev);
    }

    function setHorizon(N) {
        state.N = N;
        horizonIn.value = N;
        if (state.n > N) state.n = N;
        drawAll();
    }

    function drawAll() {
        panels.forEach(function (panel) { drawLegend(panel); drawPanel(panel); });
        setN(state.n);
    }

    // The summary page sits inside a <form>: Enter in a number input must apply it, not submit the form.
    [numIn, horizonIn].forEach(function (input) {
        input.addEventListener('keydown', function (ev) {
            if (ev.key === 'Enter') {
                ev.preventDefault();
                input.dispatchEvent(new Event('change'));
            }
        });
    });
    numIn.addEventListener('change', function () {
        var n = parseFloat(numIn.value);
        if (!isFinite(n) || n < 0) n = 0;
        if (n > state.N) { setHorizon(Math.min(100000, niceCeil(n))); n = Math.min(n, state.N); }
        setN(n);
    });
    horizonIn.addEventListener('change', function () {
        var N = parseFloat(horizonIn.value);
        setHorizon(isFinite(N) ? Math.max(10, Math.min(100000, Math.round(N))) : 200);
    });

    var resizeTimer;
    window.addEventListener('resize', function () {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(drawAll, 100);
    });
    // Redraw when the theme switches (body.dark toggled by dark-mode.js).
    new MutationObserver(drawAll).observe(document.body, {attributes: true, attributeFilter: ['class']});

    drawAll();
})();
