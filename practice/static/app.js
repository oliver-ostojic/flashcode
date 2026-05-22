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

// ── Practice timers (step 7) ─────────────────────────────────────────────────

var _sessionInterval = null;
var _questionInterval = null;
var _questionStart = null;

function startPracticeTimers(sessionId) {
  var storageKey = 'fc_session_' + sessionId;
  if (!sessionStorage.getItem(storageKey)) {
    sessionStorage.setItem(storageKey, Date.now().toString());
  }
  var sessionStart = parseInt(sessionStorage.getItem(storageKey), 10);
  _questionStart = Date.now();

  clearInterval(_sessionInterval);
  clearInterval(_questionInterval);

  _sessionInterval = setInterval(function () {
    var el = document.getElementById('session-timer');
    if (el) el.textContent = _fmt(Math.floor((Date.now() - sessionStart) / 1000));
  }, 1000);

  _questionInterval = setInterval(function () {
    var elapsed = (Date.now() - _questionStart) / 1000;
    var el = document.getElementById('question-timer');
    if (el) el.textContent = _fmt(Math.floor(elapsed));
    var hidden = document.getElementById('time-seconds');
    if (hidden) hidden.value = elapsed.toFixed(2);
  }, 200);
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
