/* progress.js — interactions for the Progress page.
   Covers: gauge animation, topic sort. Theme handled by _nav.html. */

(function () {
  'use strict';

  // ── Gauge animation ───────────────────────────────────────────────────────

  function animateGauge() {
    const arc = document.getElementById('pg-gauge-arc');
    if (!arc) return;
    const target = parseFloat(arc.dataset.gaugeTarget);
    const dur = 1200;
    const start = performance.now();

    function tick(now) {
      const t = Math.min(1, (now - start) / dur);
      const e = 1 - Math.pow(1 - t, 3);
      arc.style.strokeDashoffset = String(100 - (100 - target) * e);
      if (t < 1) {
        requestAnimationFrame(tick);
      }
    }

    requestAnimationFrame(tick);
    // Fallback: snap to final if tab was hidden
    setTimeout(function () {
      arc.style.strokeDashoffset = String(target);
    }, dur + 300);
  }

  // ── Topic sort ────────────────────────────────────────────────────────────

  var activeSort = { col: 'solved', dir: 'desc' };

  function applySort(col, dir) {
    // Update button states
    document.querySelectorAll('.pg-sort-btn').forEach(function (btn) {
      const isActive = btn.dataset.col === col;
      btn.classList.toggle('active', isActive);
      const caret = btn.querySelector('.pg-sort-caret');
      if (caret) caret.textContent = isActive ? (dir === 'asc' ? ' ▲' : ' ▼') : '';
    });

    const tbody = document.getElementById('pg-topic-tbody');
    if (!tbody) return;
    const rows = Array.from(tbody.querySelectorAll('.pg-topic-row'));

    rows.sort(function (a, b) {
      var av, bv;
      if (col === 'topic') {
        av = a.dataset.topic || '';
        bv = b.dataset.topic || '';
        return dir === 'asc' ? av.localeCompare(bv) : bv.localeCompare(av);
      }
      var key = col === 'solved' ? 'solved'
              : col === 'ontime' ? 'ontime'
              : col === 'time'   ? 'time'
              : col === 'grade'  ? 'grade'
              : 'solved';
      av = parseFloat(a.dataset[key]);
      bv = parseFloat(b.dataset[key]);
      if (isNaN(av)) av = dir === 'asc' ? Infinity : -Infinity;
      if (isNaN(bv)) bv = dir === 'asc' ? Infinity : -Infinity;
      return dir === 'asc' ? av - bv : bv - av;
    });

    rows.forEach(function (r) { tbody.appendChild(r); });
  }

  function initSort() {
    document.querySelectorAll('.pg-sort-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        const col = btn.dataset.col;
        const defDir = btn.dataset.dir || 'desc';
        const dir = (activeSort.col === col && activeSort.dir === defDir)
          ? (defDir === 'asc' ? 'desc' : 'asc')
          : defDir;
        activeSort = { col: col, dir: dir };
        applySort(col, dir);
      });
    });

    // Apply initial default sort indicator
    applySort(activeSort.col, activeSort.dir);
  }

  // ── Week-over-week chart ──────────────────────────────────────────────────

  var WOW_METRICS = [
    { key:'solved', label:'Solved / day', color:'var(--coral)',       min:2,  max:5,   fmt:function(v){ return v.toFixed(1); } },
    { key:'grade',  label:'Avg grade',    color:'var(--accent-blue)', min:2,  max:4,   fmt:function(v){ return v.toFixed(1); } },
    { key:'ontime', label:'On-time',      color:'var(--good)',        min:50, max:100, fmt:function(v){ return Math.round(v)+'%'; } },
    { key:'time',   label:'Solve time',   color:'var(--b-violet-fg)', min:6,  max:20,  fmt:function(v){ return Math.round(v)+'m'; } },
  ];

  function initWowChart() {
    var card = document.getElementById('wow-chart-card');
    if (!card) return;

    var weeks;
    try { weeks = JSON.parse(card.dataset.wowWeeks || '[]'); } catch (e) { return; }
    if (!weeks || weeks.length < 2) return;

    var WW=1000, WH=300, padL=46, padR=18, padT=18, padB=30, n=weeks.length;
    var activeKey='solved', hoverWeek=null, animE=0;

    function xFor(i) { return padL + i * (WW - padL - padR) / (n - 1); }
    function bandY(frac) { return padT + (1 - frac) * (WH - padT - padB); }
    function normY(m, v) { return bandY(Math.max(0, Math.min(1, (v - m.min) / (m.max - m.min)))); }

    function smooth(pts) {
      if (pts.length < 2) return '';
      var d = 'M' + pts[0].x.toFixed(1) + ' ' + pts[0].y.toFixed(1);
      for (var i = 0; i < pts.length - 1; i++) {
        var p0=pts[i>0?i-1:i], p1=pts[i], p2=pts[i+1], p3=pts[i+2]||p2;
        var c1x=p1.x+(p2.x-p0.x)/6, c1y=p1.y+(p2.y-p0.y)/6;
        var c2x=p2.x-(p3.x-p1.x)/6, c2y=p2.y-(p3.y-p1.y)/6;
        d += ' C'+c1x.toFixed(1)+' '+c1y.toFixed(1)+' '+c2x.toFixed(1)+' '+c2y.toFixed(1)+' '+p2.x.toFixed(1)+' '+p2.y.toFixed(1);
      }
      return d;
    }

    function svgEl(tag, attrs) {
      var e = document.createElementNS('http://www.w3.org/2000/svg', tag);
      Object.keys(attrs).forEach(function(k) { e.setAttribute(k, attrs[k]); });
      return e;
    }

    var svgNode  = document.getElementById('wow-svg');
    var tipNode  = document.getElementById('wow-tooltip');
    var legNode  = document.getElementById('wow-legend');
    var axisNode = document.getElementById('wow-active-label');

    function buildLegend() {
      legNode.innerHTML = '';
      WOW_METRICS.forEach(function(m) {
        var isActive = m.key === activeKey;
        var pill = document.createElement('span');
        pill.style.cssText = 'display:inline-flex;align-items:center;gap:8px;border:1px solid ' +
          (isActive ? m.color : 'var(--hairline)') + ';border-radius:9999px;padding:6px 14px;cursor:pointer;background:' +
          (isActive ? 'var(--surface)' : 'transparent') + ';';
        var dot = document.createElement('span');
        dot.style.cssText = 'width:10px;height:10px;border-radius:3px;flex:none;background:' + m.color + ';opacity:' + (isActive ? '1' : '0.5') + ';';
        var lbl = document.createElement('span');
        lbl.style.cssText = 'font-family:Inter,sans-serif;font-size:12.5px;font-weight:' + (isActive ? '600' : '400') + ';color:' + (isActive ? 'var(--ink)' : 'var(--slate)') + ';';
        lbl.textContent = m.label;
        pill.appendChild(dot);
        pill.appendChild(lbl);
        pill.addEventListener('click', (function(key, label) {
          return function() {
            activeKey = key;
            if (axisNode) axisNode.textContent = label;
            buildLegend();
            buildChart();
          };
        }(m.key, m.label)));
        legNode.appendChild(pill);
      });
    }

    function buildChart() {
      svgNode.innerHTML = '';
      var active = WOW_METRICS.find(function(m) { return m.key === activeKey; });

      // Grid lines + Y axis labels
      [0,1,2,3].forEach(function(i) {
        var frac = 1 - i/3, y = bandY(frac);
        svgNode.appendChild(svgEl('line', { x1:'46', y1:y.toFixed(1), x2:'982', y2:y.toFixed(1), stroke:'var(--hairline)', 'stroke-width':'1' }));
        var t = svgEl('text', { x:'38', y:(y+3.5).toFixed(1), 'text-anchor':'end', 'font-family':"'JetBrains Mono',monospace", 'font-size':'10', fill:'var(--muted)' });
        t.textContent = active.fmt(active.min + (active.max - active.min) * frac);
        svgNode.appendChild(t);
      });

      // X labels
      weeks.forEach(function(w, i) {
        var t = svgEl('text', { x:xFor(i).toFixed(1), y:'292', 'text-anchor':'middle', 'font-family':"'JetBrains Mono',monospace", 'font-size':'10', 'letter-spacing':'0.3', fill:hoverWeek===i?'var(--ink)':'var(--muted)' });
        t.textContent = w.label;
        svgNode.appendChild(t);
      });

      // Hover guide line
      if (hoverWeek !== null) {
        svgNode.appendChild(svgEl('line', { x1:xFor(hoverWeek).toFixed(1), y1:'18', x2:xFor(hoverWeek).toFixed(1), y2:'270', stroke:'var(--muted)', 'stroke-width':'1', 'stroke-dasharray':'3 3', opacity:'0.5' }));
      }

      // Lines: inactive first, active last (so it sits on top)
      var order = WOW_METRICS.filter(function(m) { return m.key !== activeKey; }).concat([active]);
      order.forEach(function(m) {
        var isActive = m.key === activeKey;
        var pts = weeks.map(function(w, i) {
          var v = w[m.key];
          return { x:xFor(i), y:v != null ? normY(m, v) : bandY(0.5) };
        });
        svgNode.appendChild(svgEl('path', {
          d:smooth(pts), fill:'none', stroke:m.color,
          'stroke-width':isActive ? '3.4' : '2',
          opacity:isActive ? '1' : '0.3',
          'stroke-linecap':'round', 'stroke-linejoin':'round',
          pathLength:'100', 'stroke-dasharray':'100',
          'stroke-dashoffset':((1-animE)*100).toFixed(1),
        }));
        // Resting dots on the active line only
        if (isActive && animE > 0.5) {
          pts.forEach(function(p, i) {
            svgNode.appendChild(svgEl('circle', { cx:p.x.toFixed(1), cy:p.y.toFixed(1), r:weeks[i].current ? '4' : '3', fill:m.color }));
          });
        }
      });

      // Hover markers
      if (hoverWeek !== null) {
        WOW_METRICS.filter(function(m) { return m.key !== activeKey; }).forEach(function(m) {
          var v = weeks[hoverWeek][m.key];
          if (v == null) return;
          svgNode.appendChild(svgEl('circle', { cx:xFor(hoverWeek).toFixed(1), cy:normY(m,v).toFixed(1), r:'3.5', fill:m.color, stroke:'var(--card)', 'stroke-width':'1.5' }));
        });
        var av = weeks[hoverWeek][activeKey];
        if (av != null) {
          var ax=xFor(hoverWeek).toFixed(1), ay=normY(active, av).toFixed(1);
          svgNode.appendChild(svgEl('circle', { cx:ax, cy:ay, r:'11', fill:active.color, opacity:'0.18' }));
          svgNode.appendChild(svgEl('circle', { cx:ax, cy:ay, r:'6', fill:'var(--card)', stroke:active.color, 'stroke-width':'3' }));
        }
      }

      // Transparent hit rect for hover capture
      var rect = svgEl('rect', { x:'46', y:'18', width:'936', height:'252', fill:'transparent' });
      rect.style.cursor = 'crosshair';
      rect.addEventListener('mousemove', onHover);
      rect.addEventListener('mouseleave', onLeave);
      svgNode.appendChild(rect);
    }

    function onHover(ev) {
      var r = svgNode.getBoundingClientRect();
      var xInViewbox = (ev.clientX - r.left) / r.width * WW;
      var idx = Math.round((xInViewbox - padL) / (WW - padL - padR) * (n - 1));
      idx = Math.max(0, Math.min(n - 1, idx));
      if (idx === hoverWeek) return;
      hoverWeek = idx;
      buildChart();
      showTooltip();
    }

    function onLeave() {
      hoverWeek = null;
      buildChart();
      tipNode.style.display = 'none';
    }

    function showTooltip() {
      if (hoverWeek === null) return;
      var active = WOW_METRICS.find(function(m) { return m.key === activeKey; });
      var w = weeks[hoverWeek];
      tipNode.style.display = 'block';
      tipNode.style.left = (xFor(hoverWeek) / WW * 100).toFixed(1) + '%';
      tipNode.style.transform = hoverWeek <= 1 ? 'translateX(-10%)' : hoverWeek >= n - 2 ? 'translateX(-90%)' : 'translateX(-50%)';
      var rows = WOW_METRICS.map(function(m) {
        var val = w[m.key] != null ? m.fmt(w[m.key]) : '—';
        var wt = m.key === activeKey ? '600' : '400';
        return '<div style="display:flex;align-items:center;gap:8px;">' +
          '<span style="width:9px;height:9px;border-radius:2px;background:' + m.color + ';flex:none;"></span>' +
          '<span style="font-family:Inter,sans-serif;font-size:12px;color:var(--body);flex:1;white-space:nowrap;">' + m.label + '</span>' +
          '<span style="font-family:\'Space Grotesk\',Inter,sans-serif;font-size:14px;color:var(--ink);font-weight:' + wt + ';">' + val + '</span>' +
          '</div>';
      }).join('');
      tipNode.innerHTML =
        '<div style="font-family:\'JetBrains Mono\',monospace;font-size:10px;letter-spacing:0.3px;text-transform:uppercase;color:var(--muted);margin-bottom:9px;">Week of ' + w.label + '</div>' +
        '<div style="display:flex;flex-direction:column;gap:7px;">' + rows + '</div>';
    }

    function runAnimation() {
      var start = performance.now(), dur = 1200;
      function tick(now) {
        var t = Math.min(1, (now - start) / dur);
        animE = 1 - Math.pow(1 - t, 3);
        buildChart();
        if (t < 1) requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
      setTimeout(function() { animE = 1; buildChart(); }, dur + 300);
    }

    buildLegend();
    runAnimation();
  }

  // ── Init ──────────────────────────────────────────────────────────────────

  document.addEventListener('DOMContentLoaded', function () {
    animateGauge();
    initSort();
    initWowChart();
  });

  // Re-run gauge and WoW chart after HTMX swaps the weekly section in place
  document.addEventListener('htmx:afterSwap', function (evt) {
    if (evt.detail.target && evt.detail.target.id === 'weekly-section') {
      animateGauge();
      initWowChart();
    }
  });
}());
