// ── Review calendar — month navigation ──────────────────────────────────────

var _calIdx = 0;

function calInit() {
  var months = document.querySelectorAll('[data-cal-month]');
  if (!months.length) return;
  _calIdx = Array.from(months).findIndex(function (m) { return !m.classList.contains('hidden'); });
  if (_calIdx < 0) _calIdx = 0;
  _calUpdateNavButtons(months);
}

function calNav(dir) {
  var months = document.querySelectorAll('[data-cal-month]');
  var next = _calIdx + dir;
  if (next < 0 || next >= months.length) return;
  months[_calIdx].classList.add('hidden');
  months[next].classList.remove('hidden');
  _calIdx = next;
  _calUpdateNavButtons(months);
}

function calSetSelected(btn) {
  document.querySelectorAll('[data-cal-month] button[data-date]').forEach(function (b) {
    delete b.dataset.isSelected;
    if (b.dataset.today) {
      b.style.background = 'var(--coral)';
      b.style.color = 'white';
      b.style.fontWeight = '500';
      b.style.border = 'none';
      b.style.animation = 'todayPulse 2.4s ease-out infinite';
    } else {
      b.style.background = 'transparent';
      b.style.color = 'var(--ink)';
      b.style.fontWeight = '';
      b.style.border = '1px solid var(--coral)';
      b.style.animation = '';
    }
  });
  btn.dataset.isSelected = '';
  if (btn.dataset.today) {
    btn.style.background = 'var(--coral)';
    btn.style.color = 'white';
    btn.style.fontWeight = '500';
    btn.style.border = 'none';
    btn.style.animation = 'todayPulse 2.4s ease-out infinite';
  } else {
    btn.style.background = 'var(--ink)';
    btn.style.color = 'var(--btn-fg)';
    btn.style.fontWeight = '500';
    btn.style.border = 'none';
    btn.style.animation = '';
  }
}

function _calUpdateNavButtons(months) {
  document.querySelectorAll('[onclick="calNav(-1)"]').forEach(function (b) {
    b.disabled = _calIdx === 0;
  });
  document.querySelectorAll('[onclick="calNav(1)"]').forEach(function (b) {
    b.disabled = _calIdx === months.length - 1;
  });
}

document.addEventListener('DOMContentLoaded', calInit);

// re-init after HTMX swaps so queue-fade works on the new content
document.addEventListener('htmx:afterSwap', function (e) {
  if (e.target && e.target.id === 'review-queue-inner') {
    initQueueFades();
  }
});

// ── Queue scroll — fade mask only when content is hidden to the right ────────

function _updateQueueFade(el) {
  var atEnd = el.scrollLeft + el.clientWidth >= el.scrollWidth - 1;
  el.classList.toggle('at-scroll-end', atEnd);
}

function initQueueFades() {
  var lists = document.querySelectorAll('.scroll-fade-right');
  lists.forEach(function (el) {
    _updateQueueFade(el);
    el.addEventListener('scroll', function () { _updateQueueFade(el); }, { passive: true });
  });
  window.addEventListener('resize', function () {
    lists.forEach(function (el) { _updateQueueFade(el); });
  }, { passive: true });
}

document.addEventListener('DOMContentLoaded', initQueueFades);

// ── Action button visibility (index page) ───────────────────────────────────

function _updateActionButtons() {
  var container = document.getElementById('action-btns');
  if (!container) return;
  var anyChecked = document.querySelectorAll('[name="topic_ids"]:checked').length > 0;
  container.classList.toggle('hidden', !anyChecked && !_missedSelected);
}

// ── Topic edit / delete mode (index page) ───────────────────────────────────

var _editMode = false;
var _markedForDeletion = new Set();

function enterEditMode() {
  _editMode = true;
  _markedForDeletion.clear();

  document.getElementById('edit-btn').classList.add('hidden');
  document.getElementById('back-btn').classList.remove('hidden');
  document.getElementById('delete-btn').classList.remove('hidden');
  var ab = document.getElementById('action-btns');
  if (ab) ab.classList.add('hidden');
}

function exitEditMode() {
  _editMode = false;
  _markedForDeletion.clear();

  document.querySelectorAll('[data-topic-id]').forEach(function (el) {
    el.style.borderColor = '';
    el.style.backgroundColor = '';
  });

  document.getElementById('edit-btn').classList.remove('hidden');
  document.getElementById('back-btn').classList.add('hidden');
  document.getElementById('delete-btn').classList.add('hidden');
  _updateActionButtons();
}

function interceptTopicClick(event, topicId) {
  if (!_editMode) return;
  event.preventDefault();
  var card = document.querySelector('[data-topic-id="' + topicId + '"]');
  if (!card) return;

  if (_markedForDeletion.has(topicId)) {
    _markedForDeletion.delete(topicId);
    card.style.borderColor = '';
    card.style.backgroundColor = '';
  } else {
    _markedForDeletion.add(topicId);
    card.style.borderColor = 'rgb(220 38 38)';
    card.style.backgroundColor = 'rgba(127 29 29 / 0.3)';
  }
}

function saveEdits() {
  if (_markedForDeletion.size === 0) { exitEditMode(); return; }

  document.getElementById('delete-ids').value = Array.from(_markedForDeletion).join(',');
  document.getElementById('delete-form').submit();
}

// ── Missed Questions config (index page) ────────────────────────────────────

var _missedSelected = false;

function initMissedConfig() {
  var mode      = localStorage.getItem('fc_missed_mode')      || 'recent';
  var threshold = localStorage.getItem('fc_missed_threshold') || '0.30';
  var n         = localStorage.getItem('fc_missed_n')         || '5';

  var modeEl      = document.getElementById('missed-mode-select');
  var thresholdEl = document.getElementById('missed-threshold-input');
  var nEl         = document.getElementById('missed-n-input');

  if (modeEl)      modeEl.value      = mode;
  if (thresholdEl) thresholdEl.value = threshold;
  if (nEl)         nEl.value         = n;

  _updateMissedParamVisibility(mode);
  _syncMissedHiddenFields();
  updateMissedCount();

  var form = document.getElementById('practice-form');
  if (form) {
    form.addEventListener('change', function (e) {
      if (e.target.name === 'topic_ids') _updateActionButtons();
    });
  }
  _updateActionButtons();
}

function saveMissedConfig() {
  var modeEl      = document.getElementById('missed-mode-select');
  var thresholdEl = document.getElementById('missed-threshold-input');
  var nEl         = document.getElementById('missed-n-input');

  var mode = modeEl ? modeEl.value : 'recent';
  localStorage.setItem('fc_missed_mode',      mode);
  localStorage.setItem('fc_missed_threshold', thresholdEl ? thresholdEl.value : '0.30');
  localStorage.setItem('fc_missed_n',         nEl         ? nEl.value         : '5');

  _updateMissedParamVisibility(mode);
  _syncMissedHiddenFields();
  updateMissedCount();
}

function toggleMissed() {
  _missedSelected = !_missedSelected;

  var card  = document.getElementById('missed-card');
  var check = document.getElementById('missed-check');
  var hint  = document.getElementById('missed-hint');

  if (card) {
    card.classList.toggle('border-amber-600',    _missedSelected);
    card.classList.toggle('bg-amber-950/20',     _missedSelected);
    card.classList.toggle('border-zinc-800',     !_missedSelected);
  }
  if (check) check.classList.toggle('hidden', !_missedSelected);
  if (hint)  hint.textContent = _missedSelected ? 'Selected' : 'Click to select';
  if (hint)  hint.classList.toggle('text-amber-400', _missedSelected);
  if (hint)  hint.classList.toggle('text-zinc-600',  !_missedSelected);

  _syncMissedHiddenFields();
  _updateActionButtons();
}

function updateMissedCount() {
  var modeEl      = document.getElementById('missed-mode-select');
  var thresholdEl = document.getElementById('missed-threshold-input');
  var nEl         = document.getElementById('missed-n-input');
  var badge       = document.getElementById('missed-count-badge');
  if (!badge) return;

  var mode      = modeEl      ? modeEl.value      : 'recent';
  var threshold = thresholdEl ? thresholdEl.value : '0.30';
  var n         = nEl         ? nEl.value         : '5';

  fetch('/practice/missed-count?mode=' + mode + '&threshold=' + threshold + '&n=' + n)
    .then(function (r) { return r.json(); })
    .then(function (data) {
      badge.textContent = data.count + ' ' + (data.count === 1 ? 'card' : 'cards');
    });
}

function toggleMissedMode() {
  var config = document.getElementById('missed-config');
  var btn    = document.getElementById('missed-mode-btn');
  if (!config) return;
  var opening = config.classList.contains('hidden');
  config.classList.toggle('hidden', !opening);
  if (btn) btn.textContent = opening ? 'Close' : 'Mode';
}

function _updateMissedParamVisibility(mode) {
  var tg = document.getElementById('threshold-group');
  var ng = document.getElementById('n-group');
  if (tg) tg.classList.toggle('hidden', mode !== 'threshold');
  if (ng) ng.classList.toggle('hidden', mode !== 'last_n');
}

function _syncMissedHiddenFields() {
  var modeEl      = document.getElementById('missed-mode-select');
  var thresholdEl = document.getElementById('missed-threshold-input');
  var nEl         = document.getElementById('missed-n-input');

  var f = function (id, val) {
    var el = document.getElementById(id);
    if (el) el.value = val;
  };
  f('include-missed-field',    _missedSelected ? '1' : '0');
  f('missed-mode-field',       modeEl      ? modeEl.value      : 'recent');
  f('missed-threshold-field',  thresholdEl ? thresholdEl.value : '0.30');
  f('missed-n-field',          nEl         ? nEl.value         : '5');
}

// ── Practice mode (index page) ──────────────────────────────────────────────

function initPracticeMode() {
  var mode = localStorage.getItem('fc_practice_mode') || 'normal';
  var pct  = localStorage.getItem('fc_fill_pct')      || '50';

  var slider = document.getElementById('fill-pct-slider');
  if (slider) slider.value = pct;

  setMode(mode);
}

function setMode(mode) {
  localStorage.setItem('fc_practice_mode', mode);

  var normalBtn    = document.getElementById('mode-normal-btn');
  var fillBtn      = document.getElementById('mode-fill-btn');
  var sliderRow    = document.getElementById('fill-slider-row');
  var pctLabel     = document.getElementById('fill-pct-label');
  var modeField    = document.getElementById('practice-mode-field');

  var isFill = mode === 'fill';

  if (normalBtn) {
    normalBtn.classList.toggle('bg-zinc-700',  !isFill);
    normalBtn.classList.toggle('text-zinc-100', !isFill);
    normalBtn.classList.toggle('text-zinc-400',  isFill);
  }
  if (fillBtn) {
    fillBtn.classList.toggle('bg-zinc-700',   isFill);
    fillBtn.classList.toggle('text-zinc-100',  isFill);
    fillBtn.classList.toggle('text-zinc-400', !isFill);
  }
  if (sliderRow) sliderRow.classList.toggle('hidden', !isFill);
  if (pctLabel)  pctLabel.classList.toggle('hidden',  !isFill);
  if (modeField) modeField.value = mode;

  var pct = localStorage.getItem('fc_fill_pct') || '50';
  _syncFillPct(pct);
}

function updateFillPct(value) {
  localStorage.setItem('fc_fill_pct', value);
  _syncFillPct(value);
}

function _syncFillPct(value) {
  var label = document.getElementById('fill-pct-value');
  var field = document.getElementById('fill-pct-field');
  var slider = document.getElementById('fill-pct-slider');
  if (label) label.textContent = value;
  if (field) field.value = value;
  if (slider) {
    var pct = (parseInt(value, 10) - 10) / (100 - 10) * 100;
    slider.style.background =
      'linear-gradient(to right, #6366f1 ' + pct + '%, #3f3f46 ' + pct + '%)';
  }
}

// ── Word bank (fill-blanks mode) ─────────────────────────────────────────────

var _savedInputWidths = [];   // [{input, width}] saved before circle mode
var _zoneInputs = [];

function toggleWordBank() {
  var bank = document.getElementById('word-bank');
  var btn  = document.getElementById('word-bank-btn');
  if (!bank) return;
  var opening = bank.classList.contains('hidden');
  bank.classList.toggle('hidden', !opening);
  if (btn) btn.textContent = opening ? 'Word bank ▾' : 'Word bank ▸';
  localStorage.setItem('fc_word_bank_open', opening ? '1' : '0');

  // Switch inputs between circle mode (open) and fixed-width mode (closed)
  _zoneInputs.forEach(function (input, i) {
    if (opening) {
      input.style.width   = '';
      input.style.padding = '0';
    } else {
      input.style.width   = _savedInputWidths[i];
      input.style.padding = '';
    }
  });
}

function initWordBank(blankMap) {
  if (localStorage.getItem('fc_word_bank_open') === '1') {
    var bank = document.getElementById('word-bank');
    var btn  = document.getElementById('word-bank-btn');
    if (bank) bank.classList.remove('hidden');
    if (btn)  btn.textContent = 'Word bank ▾';
  }

  var chips = Array.from(document.querySelectorAll('.word-chip'));
  // 'visible' | 'hidden' — tracks intended state, not animation mid-flight
  var chipState = chips.map(function () { return 'visible'; });

  function squish(s) { return s.replace(/\s+/g, '').toLowerCase(); }

  function updateBank() {
    var inputCounts = {};
    _zoneInputs.forEach(function (input) {
      var v = squish(input.value);
      if (v) inputCounts[v] = (inputCounts[v] || 0) + 1;
    });

    var chipUsed = {};
    chips.forEach(function (chip, i) {
      var word = squish(chip.textContent.trim());
      chipUsed[word] = (chipUsed[word] || 0) + 1;
      var shouldHide = chipUsed[word] <= (inputCounts[word] || 0);

      if (shouldHide && chipState[i] === 'visible') {
        chipState[i] = 'hidden';
        chip.classList.add('chip-popping');
        chip.addEventListener('animationend', function () {
          if (chipState[i] === 'hidden') chip.style.display = 'none';
        }, { once: true });
      } else if (!shouldHide && chipState[i] === 'hidden') {
        chipState[i] = 'visible';
        chip.classList.remove('chip-popping');
        chip.style.display = '';
        chip.style.transform = '';
        chip.style.opacity = '';
      }
    });
  }

  var fillZone = document.getElementById('fill-zone');
  _zoneInputs = Array.from(fillZone ? fillZone.querySelectorAll('.fill-blank') : []);

  // Save server-set widths, then apply correct initial state
  var wordBankOpen = localStorage.getItem('fc_word_bank_open') === '1';
  _savedInputWidths = _zoneInputs.map(function (input) { return input.style.width; });
  _zoneInputs.forEach(function (input) {
    if (wordBankOpen) {
      input.style.width   = '';
      input.style.padding = '0';
    }
  });

  _zoneInputs.forEach(function (input) {
    function applyWidth(focused) {
      if (localStorage.getItem('fc_word_bank_open') !== '1') return;
      var val = input.value.replace(/^\s+|\s+$/g, '');
      if (val.length === 0) {
        input.style.width = focused ? 'calc(1.5rem + 1ch)' : '';
        input.style.padding = '0';
      } else {
        var extra = focused ? ' + 1ch' : '';
        input.style.width = 'calc(' + val.length + 'ch + 1.5rem' + extra + ')';
        input.style.padding = '0 0.75rem';
      }
    }
    input.addEventListener('input',  function () { applyWidth(true);  updateBank(); });
    input.addEventListener('focus',  function () { applyWidth(true);  });
    input.addEventListener('blur',   function () { applyWidth(false); });
  });
}

// ── Import preview ──────────────────────────────────────────────────────────

function removeCard(i) {
  var row = document.getElementById('card-row-' + i);
  var flag = document.getElementById('removed-' + i);
  if (!row || !flag) return;
  row.classList.add('hidden');
  flag.value = '1';
  updateImportCount();
}

function updateImportCount() {
  var countInput = document.getElementById('card-count');
  var btn = document.getElementById('import-btn');
  if (!countInput || !btn) return;
  var total = parseInt(countInput.value, 10);
  var remaining = 0;
  for (var i = 0; i < total; i++) {
    var flag = document.getElementById('removed-' + i);
    if (flag && flag.value !== '1') remaining++;
  }
  btn.textContent = 'Import ' + remaining + ' ' + (remaining === 1 ? 'card' : 'cards');
  btn.disabled = remaining === 0;
}

// ── Practice timers + idle pause ─────────────────────────────────────────────

var _sessionInterval = null;
var _questionInterval = null;
var _questionStart = null;
var _sessionStart = null;
var _sessionId = null;
var _idleTimer = null;
var _isPaused = false;
var _pausedAt = null;

var IDLE_MS = 60000;

function startPracticeTimers(sessionId) {
  _sessionId = sessionId;
  var storageKey = 'fc_session_' + sessionId;
  if (!sessionStorage.getItem(storageKey)) {
    sessionStorage.setItem(storageKey, Date.now().toString());
  }
  _sessionStart = parseInt(sessionStorage.getItem(storageKey), 10);
  _questionStart = Date.now();
  _isPaused = false;

  clearInterval(_sessionInterval);
  clearInterval(_questionInterval);
  clearTimeout(_idleTimer);

  _startTimerIntervals();
  _resetIdleTimer();

  ['mousemove', 'mousedown', 'keydown', 'touchstart', 'scroll'].forEach(function (evt) {
    document.addEventListener(evt, _onActivity, { passive: true });
  });
}

function _startTimerIntervals() {
  _sessionInterval = setInterval(function () {
    var el = document.getElementById('session-timer');
    if (el) el.textContent = _fmt(Math.floor((Date.now() - _sessionStart) / 1000));
  }, 1000);

  _questionInterval = setInterval(function () {
    var elapsed = (Date.now() - _questionStart) / 1000;
    var el = document.getElementById('question-timer');
    if (el) el.textContent = _fmt(Math.floor(elapsed));
    var hidden = document.getElementById('time-seconds');
    if (hidden) hidden.value = elapsed.toFixed(2);
  }, 200);
}

function _onActivity() {
  if (_isPaused) return;
  _resetIdleTimer();
}

function _resetIdleTimer() {
  clearTimeout(_idleTimer);
  _idleTimer = setTimeout(pausePractice, IDLE_MS);
}

function pausePractice() {
  if (_isPaused) return;
  _isPaused = true;
  _pausedAt = Date.now();
  clearTimeout(_idleTimer);
  clearInterval(_sessionInterval);
  clearInterval(_questionInterval);
  var overlay = document.getElementById('pause-overlay');
  if (overlay) overlay.classList.remove('hidden');
}

function resumePractice() {
  if (!_isPaused) return;
  var pauseDuration = Date.now() - _pausedAt;
  _sessionStart += pauseDuration;
  _questionStart += pauseDuration;
  if (_sessionId) {
    sessionStorage.setItem('fc_session_' + _sessionId, _sessionStart.toString());
  }
  _isPaused = false;
  _pausedAt = null;
  var overlay = document.getElementById('pause-overlay');
  if (overlay) overlay.classList.add('hidden');
  _startTimerIntervals();
  _resetIdleTimer();
}

function _fmt(secs) {
  return String(Math.floor(secs / 60)).padStart(2, '0') + ':' + String(secs % 60).padStart(2, '0');
}

// ── Practice textarea — Tab / Shift+Tab / Cmd+Enter / double-Enter ───────────

var _lastKeyWasEnter = false;

function setupPracticeTextarea(id) {
  var ta = document.getElementById(id);
  if (!ta) return;
  _lastKeyWasEnter = false;
  ta.addEventListener('keydown', function (e) {
    if (e.key === 'Tab') {
      e.preventDefault();
      e.shiftKey ? _dedent(ta) : _indent(ta);
      _lastKeyWasEnter = false;
      return;
    }
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      _lastKeyWasEnter = false;
      ta.closest('form').requestSubmit();
      return;
    }
    if (e.key === 'Enter') {
      if (_lastKeyWasEnter) {
        e.preventDefault();
        _lastKeyWasEnter = false;
        ta.closest('form').requestSubmit();
      } else {
        _lastKeyWasEnter = true;
      }
      return;
    }
    _lastKeyWasEnter = false;
  });
}

function _indent(ta) {
  var s = ta.selectionStart;
  var v = ta.value;
  ta.value = v.slice(0, s) + '    ' + v.slice(ta.selectionEnd);
  ta.selectionStart = ta.selectionEnd = s + 4;
}

// ── Definition hints toggle (settings page) ──────────────────────────────────

function initDefinitionsEnabled() {
  var enabled = localStorage.getItem('fc_definitions_enabled') !== '0';
  _applyDefinitionsState(enabled);
}

function toggleDefinitionsEnabled() {
  var enabled = localStorage.getItem('fc_definitions_enabled') !== '0';
  var next = !enabled;
  localStorage.setItem('fc_definitions_enabled', next ? '1' : '0');
  _applyDefinitionsState(next);
}

function _applyDefinitionsState(enabled) {
  document.documentElement.classList.toggle('defs-off', !enabled);

  var toggle = document.getElementById('defs-toggle');
  var thumb  = document.getElementById('defs-toggle-thumb');
  if (toggle) {
    toggle.classList.toggle('bg-violet-600', enabled);
    toggle.classList.toggle('bg-zinc-700',   !enabled);
    toggle.setAttribute('aria-checked', enabled ? 'true' : 'false');
  }
  if (thumb) {
    thumb.classList.toggle('translate-x-5', enabled);
  }
}

// ── Definition term — tap-to-toggle on touch devices ────────────────────────

document.addEventListener('click', function (e) {
  var term = e.target.closest('.def-term');

  // Close any open tooltip that wasn't the one tapped
  document.querySelectorAll('.def-term.def-open').forEach(function (el) {
    if (el !== term) el.classList.remove('def-open');
  });

  if (term) {
    e.stopPropagation();
    term.classList.toggle('def-open');
  }
});

function _dedent(ta) {
  var s = ta.selectionStart;
  var v = ta.value;
  var lineStart = v.lastIndexOf('\n', s - 1) + 1;
  if (v.slice(lineStart, lineStart + 4) === '    ') {
    ta.value = v.slice(0, lineStart) + v.slice(lineStart + 4);
    ta.selectionStart = ta.selectionEnd = Math.max(lineStart, s - 4);
  }
}
