/* patterns.js — interactions for the Patterns section.
   Covers: theme toggle, subpattern accordion, reading-order toggle, techniques checklist.
   No framework — vanilla JS only. */

(function () {
  'use strict';

  // ── Theme ──────────────────────────────────────────────────────────────────

  const THEME_KEY = 'fc_patterns_theme';

  function getStoredTheme() {
    const stored = localStorage.getItem(THEME_KEY);
    if (stored) return stored;
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    const btn = document.getElementById('p-theme-btn');
    if (btn) btn.textContent = theme === 'dark' ? '◑' : '◐';
  }

  function toggleTheme() {
    const current = document.documentElement.getAttribute('data-theme') || 'light';
    const next = current === 'light' ? 'dark' : 'light';
    localStorage.setItem(THEME_KEY, next);
    applyTheme(next);
  }

  // Apply immediately to avoid flash of wrong theme
  applyTheme(getStoredTheme());

  document.addEventListener('DOMContentLoaded', function () {
    const btn = document.getElementById('p-theme-btn');
    if (btn) btn.addEventListener('click', toggleTheme);

    initAccordion();
    initReadingOrder();
    initChecklist();
  });

  // ── Accordion (subpatterns) ────────────────────────────────────────────────
  // Single-open: clicking an open header closes it; clicking a closed header
  // closes the current open one and opens the new one.

  function initAccordion() {
    const headers = document.querySelectorAll('.p-accordion-header');
    if (!headers.length) return;

    headers.forEach(function (header) {
      header.addEventListener('click', function () {
        const accordion = header.closest('.p-accordion');
        const body = accordion.querySelector('.p-accordion-body');
        const sign = header.querySelector('.p-accordion-sign');
        const isOpen = body.classList.contains('open');

        // Close all
        document.querySelectorAll('.p-accordion-body.open').forEach(function (b) {
          b.classList.remove('open');
        });
        document.querySelectorAll('.p-accordion-sign').forEach(function (s) {
          s.textContent = '+';
        });

        // Open this one if it was closed
        if (!isOpen) {
          body.classList.add('open');
          if (sign) sign.textContent = '−';
        }
      });
    });

    // Open the first accordion by default
    const firstBody = document.querySelector('.p-accordion-body');
    const firstSign = document.querySelector('.p-accordion-sign');
    if (firstBody) {
      firstBody.classList.add('open');
      if (firstSign) firstSign.textContent = '−';
    }
  }

  // ── Reading order toggle ───────────────────────────────────────────────────
  // "Cues first":    Recognition(1) Confusable(2) Mental(3) Pattern(4) Techniques(5) Subpatterns(6)
  // "Concept first": Mental(1) Pattern(2) Recognition(3) Confusable(4) Techniques(5) Subpatterns(6)

  const ORDER_KEY = 'fc_patterns_reading_order';

  const ORDERS = {
    cues:    { rec: 1, dis: 2, men: 3, pat: 4, tec: 5, sub: 6 },
    concept: { rec: 3, dis: 4, men: 1, pat: 2, tec: 5, sub: 6 },
  };

  function applyReadingOrder(mode) {
    const o = ORDERS[mode] || ORDERS.cues;
    const set = function (id, val) {
      const el = document.getElementById(id);
      if (el) el.style.order = val;
    };
    set('section-recognition', o.rec);
    set('section-confusable',  o.dis);
    set('section-mental',      o.men);
    set('section-pattern',     o.pat);
    set('section-techniques',  o.tec);
    set('section-subpatterns', o.sub);

    document.querySelectorAll('.p-seg-btn').forEach(function (btn) {
      btn.classList.toggle('active', btn.dataset.order === mode);
    });
  }

  function initReadingOrder() {
    const btns = document.querySelectorAll('.p-seg-btn[data-order]');
    if (!btns.length) return;

    const stored = localStorage.getItem(ORDER_KEY) || 'cues';
    applyReadingOrder(stored);

    btns.forEach(function (btn) {
      btn.addEventListener('click', function () {
        const mode = btn.dataset.order;
        localStorage.setItem(ORDER_KEY, mode);
        applyReadingOrder(mode);
      });
    });
  }

  // ── Techniques checklist ───────────────────────────────────────────────────
  // Persisted in localStorage keyed by pattern slug.
  // Key: fc_techniques_<slug>  Value: JSON array of checked indices.

  function checklistKey(slug) {
    return 'fc_techniques_' + slug;
  }

  function loadChecked(slug) {
    try {
      return new Set(JSON.parse(localStorage.getItem(checklistKey(slug)) || '[]'));
    } catch (_) {
      return new Set();
    }
  }

  function saveChecked(slug, checked) {
    localStorage.setItem(checklistKey(slug), JSON.stringify(Array.from(checked)));
  }

  function initChecklist() {
    const rows = document.querySelectorAll('.p-check-row[data-technique-index]');
    if (!rows.length) return;

    const slug = document.body.dataset.patternSlug || '';
    const checked = loadChecked(slug);

    rows.forEach(function (row) {
      const idx = parseInt(row.dataset.techniqueIndex, 10);
      const box = row.querySelector('.p-check-box');

      if (checked.has(idx)) {
        row.classList.add('checked');
        if (box) box.textContent = '✓';
      }

      row.addEventListener('click', function () {
        if (checked.has(idx)) {
          checked.delete(idx);
          row.classList.remove('checked');
          if (box) box.textContent = '';
        } else {
          checked.add(idx);
          row.classList.add('checked');
          if (box) box.textContent = '✓';
        }
        saveChecked(slug, checked);
      });
    });
  }

})();
