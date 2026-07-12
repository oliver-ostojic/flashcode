/* study.js — vanilla-JS interactions for the Study dashboard (Today + Setup).
   Covers: theme toggle, Today/Week/Month/Year tab switching, reading-bar drag-scrub,
   job-prep clock live tick, behavioral modal close, Setup answer-row accordion.
   No framework — the server is the source of truth; this only handles pure
   client-side interactions and one small AJAX round-trip for the drag-scrub bar. */

(function () {
  'use strict';

  // ── Theme ──────────────────────────────────────────────────────────────────
  // Same localStorage key + pattern as _nav.html / patterns.js, so theme state
  // is shared across the whole site.

  var THEME_KEY = 'tracker_theme';

  function getStoredTheme() {
    var stored = localStorage.getItem(THEME_KEY);
    if (stored) return stored;
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    var btn = document.getElementById('sd-theme-btn');
    if (btn) btn.textContent = theme === 'dark' ? '◑' : '◐';
  }

  function toggleTheme() {
    var current = document.documentElement.getAttribute('data-theme') || 'light';
    var next = current === 'light' ? 'dark' : 'light';
    localStorage.setItem(THEME_KEY, next);
    applyTheme(next);
  }

  // Apply immediately to avoid a flash of the wrong theme.
  applyTheme(getStoredTheme());

  // ── Today/Week/Month/Year tabs ────────────────────────────────────────────

  function initTabs() {
    var tabs = document.querySelectorAll('.sd-tab');
    if (!tabs.length) return;

    tabs.forEach(function (tab) {
      tab.addEventListener('click', function () {
        var key = tab.dataset.tab;

        tabs.forEach(function (t) {
          var active = t === tab;
          t.style.fontWeight = active ? '600' : '400';
          t.style.color = active ? 'var(--ink)' : 'var(--muted)';
          t.style.borderBottom = '2px solid ' + (active ? 'var(--coral)' : 'transparent');
          var dot = t.querySelector('.sd-tab-dot');
          if (dot) dot.style.background = active ? 'var(--coral)' : 'var(--muted)';
        });

        document.querySelectorAll('[id^="tab-panel-"]').forEach(function (panel) {
          panel.style.display = panel.id === 'tab-panel-' + key ? 'block' : 'none';
        });
      });
    });
  }

  // ── Reading progress bar (drag to set page) ───────────────────────────────
  // Delegated on the document so it keeps working after the reading card is
  // swapped in by an hx-post (± buttons) or by this same drag flow.

  function initReadingBars() {
    document.addEventListener('mousedown', function (e) {
      var bar = e.target.closest('.sd-reading-bar');
      if (!bar) return;

      var totalPages = parseInt(bar.dataset.totalPages, 10) || 0;
      var postUrl = bar.dataset.postUrl;
      var fill = bar.querySelector('div');

      var apply = function (clientX) {
        var rect = bar.getBoundingClientRect();
        var frac = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
        var page = Math.round(frac * totalPages);
        if (fill) fill.style.width = (totalPages ? (page / totalPages * 100) : 0) + '%';
        return page;
      };

      var finalPage = apply(e.clientX);

      var move = function (ev) {
        ev.preventDefault();
        finalPage = apply(ev.clientX);
      };
      var up = function () {
        document.removeEventListener('mousemove', move);
        document.removeEventListener('mouseup', up);
        submitReadingPage(postUrl, finalPage);
      };
      document.addEventListener('mousemove', move);
      document.addEventListener('mouseup', up);
    });
  }

  function submitReadingPage(url, page) {
    if (!url) return;
    fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: 'page=' + encodeURIComponent(page),
    })
      .then(function (r) { return r.text(); })
      .then(function (html) {
        var temp = document.createElement('div');
        temp.innerHTML = html.trim();
        var newEl = temp.firstElementChild;
        var old = document.getElementById('sec-reading');
        if (old && newEl) {
          old.replaceWith(newEl);
          if (window.htmx) window.htmx.process(newEl);
        }
      });
  }

  // ── Job prep clock live tick ──────────────────────────────────────────────
  // Re-reads #sec-clock's data-* attributes every second rather than caching
  // them, since HTMX swaps that element on punch/adjust.

  function fmtClock(totalSeconds) {
    totalSeconds = Math.max(0, Math.round(totalSeconds));
    var hours = Math.floor(totalSeconds / 3600);
    var remainder = totalSeconds % 3600;
    var minutes = Math.floor(remainder / 60);
    var seconds = remainder % 60;
    var pad = function (n) { return String(n).padStart(2, '0'); };
    return hours > 0 ? (hours + ':' + pad(minutes) + ':' + pad(seconds)) : (pad(minutes) + ':' + pad(seconds));
  }

  function tickClock() {
    var el = document.getElementById('sec-clock');
    if (!el || el.dataset.running !== 'true') return;

    var startAtMs = parseFloat(el.dataset.startAtMs);
    var baseSeconds = parseFloat(el.dataset.baseSeconds) || 0;
    if (!startAtMs) return;

    var liveSeconds = (Date.now() - startAtMs) / 1000;
    var display = document.getElementById('sd-clock-display');
    if (display) display.textContent = fmtClock(baseSeconds + liveSeconds);
  }

  // ── Behavioral modal (backdrop click / close button) ──────────────────────

  function initModalClose() {
    document.addEventListener('click', function (e) {
      var closesModal = e.target.classList.contains('sd-modal-overlay') || e.target.closest('.sd-modal-close');
      if (!closesModal) return;
      var root = document.getElementById('modal-root');
      if (root) root.innerHTML = '';
    });
  }

  // ── Setup: behavioral question row accordion ──────────────────────────────
  // No persisted "expanded" state server-side, so this is pure client state,
  // reset to collapsed whenever the section re-renders after a CRUD action.

  function initQuestionAccordion() {
    document.addEventListener('click', function (e) {
      var header = e.target.closest('.sd-qrow-header');
      if (!header) return;
      var body = header.nextElementSibling;
      if (!body) return;
      var label = header.querySelector('.sd-qrow-toggle-label');
      var isOpen = body.style.display === 'flex';
      body.style.display = isOpen ? 'none' : 'flex';
      if (label) label.textContent = isOpen ? 'Manage answers' : 'Close';
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    // Re-apply now that the button exists, so its icon syncs to the theme
    // already set on <html> by the early call above (which ran before <body> existed).
    applyTheme(getStoredTheme());

    var themeBtn = document.getElementById('sd-theme-btn');
    if (themeBtn) themeBtn.addEventListener('click', toggleTheme);

    initTabs();
    initReadingBars();
    initModalClose();
    initQuestionAccordion();
    setInterval(tickClock, 1000);
  });
})();
