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

  // ── Init ──────────────────────────────────────────────────────────────────

  document.addEventListener('DOMContentLoaded', function () {
    animateGauge();
    initSort();
  });

  // Re-run gauge after HTMX swaps the weekly section in place
  document.addEventListener('htmx:afterSwap', function (evt) {
    if (evt.detail.target && evt.detail.target.id === 'weekly-section') {
      animateGauge();
    }
  });
}());
