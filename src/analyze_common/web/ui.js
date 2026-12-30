// UI helpers shared by both GUIs, loaded as a classic script before the app's
// main.js, which calls them as globals: the fonts of canvas text, the most tracks of a comparison, SVG icons,
// the theme toggle's drawing, the input bar's button icons, the rows of the comparison queue, tooltips,
// button widths reserved across both languages, the drop overlay's text and
// the error line of the status area.  They read window.i18n.

// The font family of text drawn on a canvas, which does not take the page's font: the families of the page's font in
// common.css, in the same order.
const CHART_FONT_FAMILY = "-apple-system, 'Segoe UI', 'Meiryo', system-ui, sans-serif";
// The fonts of a uPlot axis, which a chart spreads into the axis's options.
const CHART_AXIS_FONTS = { font: "12px " + CHART_FONT_FAMILY, labelFont: "bold 12px " + CHART_FONT_FAMILY };

// How many tracks a comparison holds. A mirror of MAX_TRACKS in analyze_common/server.py. A property of window, so a
// consumer's script can still declare a constant of that name.
window.MAX_TRACKS = 6;

// 24x24 outline icons drawn with currentColor: sun / crescent moon / half-filled circle.
var _THEME_ICON_SHAPES = {
  light: [
    ["circle", { cx: 12, cy: 12, r: 4 }],
    ["path", { d: "M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" }],
  ],
  dark: [
    ["path", { d: "M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z" }],
  ],
  auto: [
    ["circle", { cx: 12, cy: 12, r: 8 }],
    ["path", { d: "M12 4a8 8 0 0 1 0 16z", fill: "currentColor" }],
  ],
};

// Warning triangle for status messages, same drawing conventions as the theme icons.
var _WARNING_ICON_SHAPES = [
  ["path", { d: "M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" }],
  ["path", { d: "M12 9v4M12 17h.01" }],
];

// Icons of the input bar buttons, by button id: a folder (Browse) and a
// document (Load JSON).
var _BUTTON_ICON_SHAPES = {
  "browse-btn": [
    ["path", { d: "M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" }],
  ],
  "load-btn": [
    ["path", { d: "M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z" }],
    ["path", { d: "M14 3v6h6" }],
  ],
};

// An eye while titles are shown, the same eye struck through while they are hidden.
var _TITLES_ICON_SHAPES = {
  show: [
    ["path", { d: "M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7z" }],
    ["circle", { cx: 12, cy: 12, r: 3 }],
  ],
  hide: [
    ["path", { d: "M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7z" }],
    ["circle", { cx: 12, cy: 12, r: 3 }],
    ["path", { d: "M4 20 20 4" }],
  ],
};

var _titlesMode = (window.analyzeSettings || {}).titles === "hide" ? "hide" : "show";

// True while the page shows "Track n" in place of a source's title and names no source.
function _titlesHidden() {
  return _titlesMode === "hide";
}

// What stands for the title of track n (counted from 1) while titles are hidden.
function _hiddenTrackName(n) {
  return window.i18n.t("track.name", { n: n });
}

// The name part of a saved file while titles are hidden: the time of the analysis (20261230-141203), or "result" when the
// result does not say it.
function _hiddenFileName(analyzedAt) {
  const d = new Date(analyzedAt);
  if (!analyzedAt || isNaN(d)) return "result";
  const two = v => String(v).padStart(2, "0");
  return "" + d.getFullYear() + two(d.getMonth() + 1) + two(d.getDate()) + "-" + two(d.getHours()) + two(d.getMinutes()) + two(d.getSeconds());
}

// Marks <html> with the titles mode and redraws the #titles-toggle button (icon, title, aria-label).
function _applyTitlesMode() {
  document.documentElement.setAttribute("data-titles", _titlesMode);
  const btn = document.getElementById("titles-toggle");
  if (!btn) return;
  btn.textContent = "";
  btn.appendChild(_createIcon(_TITLES_ICON_SHAPES[_titlesMode], 18));
  btn.title = window.i18n.t("titles.title." + _titlesMode);
  btn.setAttribute("aria-label", window.i18n.t("titles.aria_state." + _titlesMode));
}

// Puts the button that shows or hides titles at the start of the toolbar.  onChange(mode) runs after each click, with
// the page already marked.
function _addTitlesToggle(onChange) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.id = "titles-toggle";
  btn.className = "titles-toggle";
  btn.addEventListener("click", function () {
    _titlesMode = _titlesHidden() ? "show" : "hide";
    _applyTitlesMode();
    onChange(_titlesMode);
  });
  document.querySelector(".toolbar").prepend(btn);
  _applyTitlesMode();

  // The page also moves the focus to the URL field, so the focus alone does not uncover its text (common.css).
  const field = document.getElementById("url-input");
  ["pointerdown", "input"].forEach(type => field.addEventListener(type, () => field.classList.add("revealed")));
  field.addEventListener("blur", () => field.classList.remove("revealed"));
}

// Puts a source the user did not type (a chosen file, the source of a loaded result) in the URL field, covered while titles
// are hidden even when the user was typing there.
function _fillUrlInput(source) {
  const field = document.getElementById("url-input");
  field.classList.remove("revealed");
  field.value = source;
}

// Writes "text: name" to the status line, where the name is a title, a source or a path.  common.css leaves ": name" out
// while titles are hidden.
function _setNamedStatus(statusEl, text, name) {
  statusEl.textContent = text;
  const named = document.createElement("span");
  named.className = "status-name";
  named.textContent = ": " + name;
  statusEl.appendChild(named);
}

function _createThemeIcon(mode) {
  return _createIcon(_THEME_ICON_SHAPES[mode], 18);
}

// Puts the icon of each input bar button in front of its label.  The label is
// the button's <span data-i18n>, so the translation pass leaves the icon in
// place.  A button that already has an icon is left as it is.
function _applyButtonIcons() {
  for (const id of Object.keys(_BUTTON_ICON_SHAPES)) {
    const button = document.getElementById(id);
    if (!button || button.querySelector("svg")) continue;
    const icon = _createIcon(_BUTTON_ICON_SHAPES[id], 16);
    icon.setAttribute("class", "inline-icon");
    button.insertBefore(icon, button.firstChild);
  }
}

// One row of the comparison queue (role="listitem"): the track's color, its
// number, its kind (track.tag_<kind>: URL / FILE / JSON), its source, and the
// buttons that move it up, move it down and remove it, named by the track
// number (track.move_up / track.move_down / track.remove).  The first row's up
// button and the last row's down button keep their slot hidden, so the rows
// stay aligned.  The buttons are disabled while busy.
// track: {index, count, color, kind, label, busy}; on: {up, down, remove}.
function _createTrackRow(track, on) {
  const n = track.index + 1;
  const row = document.createElement("div");
  row.className = "track-item";
  row.setAttribute("role", "listitem");

  const swatch = document.createElement("span");
  swatch.className = "track-swatch";
  swatch.setAttribute("aria-hidden", "true");
  swatch.style.background = track.color;
  row.appendChild(swatch);

  const num = document.createElement("span");
  num.className = "track-num";
  num.textContent = String(n);
  row.appendChild(num);

  const tag = document.createElement("span");
  tag.className = "track-tag";
  tag.textContent = window.i18n.t("track.tag_" + track.kind);
  row.appendChild(tag);

  const label = document.createElement("span");
  label.className = "track-label";
  if (_titlesHidden()) {
    label.textContent = _hiddenTrackName(n);
  } else {
    label.textContent = track.label;
    label.title = track.label;
  }
  row.appendChild(label);

  const first = track.index === 0;
  const last = track.index === track.count - 1;
  row.appendChild(_trackRowButton("up", "↑", "track.move_up", n, track.busy, first ? null : on.up));
  row.appendChild(_trackRowButton("down", "↓", "track.move_down", n, track.busy, last ? null : on.down));
  row.appendChild(_trackRowButton("remove", "×", "track.remove", n, track.busy, on.remove));
  return row;
}

// A button of a queue row, marked with its action (data-action: up / down /
// remove).  Without onClick it is a placeholder: hidden, disabled and out of
// the tab order, holding the slot of a move the row cannot make.
function _trackRowButton(action, text, ariaKey, n, busy, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = action === "remove" ? "track-btn remove" : "track-btn";
  button.dataset.action = action;
  button.textContent = text;
  button.setAttribute("aria-label", window.i18n.t(ariaKey, { n: n }));
  if (onClick) {
    button.disabled = busy;
    button.addEventListener("click", onClick);
  } else {
    button.classList.add("placeholder");
    button.disabled = true;
    button.setAttribute("aria-hidden", "true");
    button.tabIndex = -1;
  }
  return button;
}

// Puts rows (made by _createTrackRow()) into list in place of its rows.
// When a row button has the focus, the focus goes to the button with the same
// action in the row at the same position (the last row when the queue got
// shorter), or to that row's remove button when the same action has no button
// there now.  With move ({from, to}: the tracks of those two rows swapped), a
// focus in either row follows its track to the other row, and that row itself
// takes the focus when the same action has no button there (a move to the
// top or the bottom), so a further key press does nothing.  A focused row
// keeps the focus the same way.  No row left, or a disabled button (while
// busy), takes no focus.
function _replaceTrackRows(list, rows, move) {
  const active = document.activeElement;
  const activeRow = active && list.contains(active) ? active.closest(".track-item") : null;
  let place = null;
  if (activeRow && (active === activeRow || active.classList.contains("track-btn"))) {
    place = {
      index: Array.prototype.indexOf.call(list.children, activeRow),
      action: active === activeRow ? null : active.dataset.action,
    };
  }
  list.textContent = "";
  for (const row of rows) list.appendChild(row);
  if (!place || rows.length === 0) return;
  let index = place.index;
  if (move && index === move.from) index = move.to;
  else if (move && index === move.to) index = move.from;
  const row = rows[Math.min(index, rows.length - 1)];
  let target = place.action
    ? row.querySelector('.track-btn[data-action="' + place.action + '"]:not(.placeholder)')
    : null;
  if (!target && (move || !place.action)) {
    row.tabIndex = -1;
    target = row;
  }
  if (!target) target = row.querySelector('.track-btn[data-action="remove"]');
  target.focus({ preventScroll: true });
}

// The scroll position at the first call of the run of _afterResize() calls
// that waits, when an input or a textarea had the focus at that call; null
// otherwise.
let _scrollAtResize = null;
let _afterResizeTimer = null;

// Runs then() 200 ms after the last of a run of calls; the consumers call it on
// each `resize` event.  When an input or a textarea has the focus at the first
// call of the run, a redraw that then() runs through _redrawKeepingFocus() goes
// back to the scroll position the page had at that call.
function _afterResize(then) {
  if (_afterResizeTimer === null) {
    const active = document.activeElement;
    if (active && (active.tagName === "INPUT" || active.tagName === "TEXTAREA")) _scrollAtResize = [window.scrollX, window.scrollY];
  }
  clearTimeout(_afterResizeTimer);
  _afterResizeTimer = setTimeout(function () {
    _afterResizeTimer = null;
    try {
      then();
    } finally {
      _scrollAtResize = null;
    }
  }, 200);
}

// While a run of _afterResize() calls keeps a scroll position, the page goes
// back to it on each `scroll` event.
window.addEventListener("scroll", function () {
  if (_scrollAtResize && (window.scrollX !== _scrollAtResize[0] || window.scrollY !== _scrollAtResize[1])) window.scrollTo(_scrollAtResize[0], _scrollAtResize[1]);
});

// Runs redraw(), which rebuilds what is inside container.  When the focus was
// inside container and the redraw took it out, container takes it (container
// has tabindex="-1").  Focus anywhere else stays where it is, and the page goes
// back to the scroll position it had, or to the one _afterResize() kept, in a
// microtask queued after redraw().
function _redrawKeepingFocus(container, redraw) {
  const hadFocus = container.contains(document.activeElement);
  const scrollX = _scrollAtResize ? _scrollAtResize[0] : window.scrollX;
  const scrollY = _scrollAtResize ? _scrollAtResize[1] : window.scrollY;
  redraw();
  if (hadFocus && !container.contains(document.activeElement)) container.focus({ preventScroll: true });
  queueMicrotask(() => window.scrollTo(scrollX, scrollY));
}

function _createIcon(shapes, size) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", String(size));
  svg.setAttribute("height", String(size));
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "2");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  for (const [tag, attrs] of shapes) {
    const el = document.createElementNS(ns, tag);
    for (const k of Object.keys(attrs)) el.setAttribute(k, attrs[k]);
    svg.appendChild(el);
  }
  return svg;
}

function _systemDark() {
  return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
}

// Applies the theme mode ("light" | "dark" | "auto") to <html> and redraws the
// #theme-toggle button (icon, title, aria-label) when the page has one.
function _applyThemeMode(mode) {
  const resolved = mode === "auto" ? (_systemDark() ? "dark" : "light") : mode;
  document.documentElement.setAttribute("data-theme", resolved);
  const btn = document.getElementById("theme-toggle");
  if (!btn) return;
  btn.textContent = "";
  btn.appendChild(_createThemeIcon(mode));
  btn.title = window.i18n.t("theme.title." + mode);
  btn.setAttribute("aria-label", window.i18n.t("theme.aria_state." + mode));
}

function _applyDropText() {
  document.body.setAttribute("data-drop-text", window.i18n.t("drop.overlay"));
}

// Reserve each variable-label button's width for the widest label it can show,
// across both languages, so a language switch or a state change never resizes
// the button and shifts the row.  Measured in place, so the button's own font
// and padding apply.
function _reserveButtonWidth(btn, keys, textSel) {
  if (!btn || !window.i18n || !window.i18n.tr) return;
  const target = textSel ? btn.querySelector(textSel) : btn;
  if (!target) return;
  const savedText = target.textContent;
  const savedFlex = btn.style.flex;
  btn.style.flex = "none";
  btn.style.width = "auto";
  btn.style.minWidth = "0";
  let max = 0;
  for (const lang of ["en", "ja"]) {
    for (const key of keys) {
      target.textContent = window.i18n.tr(key, lang);
      const w = btn.getBoundingClientRect().width;
      if (w > max) max = w;
    }
  }
  target.textContent = savedText;
  btn.style.flex = savedFlex;
  // Pin both the floor and the flex-basis: at a narrow viewport the input bar
  // switches to flex:1 1 auto, where a bare min-width still lets the width
  // follow the current label through the auto basis.
  btn.style.minWidth = max + "px";
  btn.style.width = max + "px";
}

// The widest label of a button class that is created later (an off-screen
// probe of that class), across both languages.
function _classButtonWidth(className, keys) {
  if (!window.i18n || !window.i18n.tr) return 0;
  const btn = document.createElement("button");
  btn.className = className;
  btn.style.position = "absolute";
  btn.style.left = "-9999px";
  btn.style.visibility = "hidden";
  document.body.appendChild(btn);
  let max = 0;
  for (const lang of ["en", "ja"]) {
    for (const key of keys) {
      btn.textContent = window.i18n.tr(key, lang);
      const w = btn.getBoundingClientRect().width;
      if (w > max) max = w;
    }
  }
  document.body.removeChild(btn);
  return max;
}

// Tooltips: one .tip-popup at a time, shown 200 ms after hover or focus,
// linked to its anchor with aria-describedby.
var _tipEl = null;
var _tipTimer = null;
var _tipAnchor = null;
var _tipSeq = 0;

function _showTip(anchor, text) {
  _hideTip();
  _tipAnchor = anchor;
  _tipTimer = setTimeout(() => {
    _tipEl = document.createElement("div");
    _tipEl.className = "tip-popup";
    _tipEl.setAttribute("role", "tooltip");
    _tipEl.id = anchor.getAttribute("aria-describedby") || ("tip-" + (++_tipSeq));
    anchor.setAttribute("aria-describedby", _tipEl.id);
    _tipEl.textContent = text;
    document.body.appendChild(_tipEl);
    var r = anchor.getBoundingClientRect();
    // The popup's size as drawn: common.css narrows it on a narrow page.
    var tw = _tipEl.offsetWidth, th = _tipEl.offsetHeight;
    var left = r.left + r.width / 2 - tw / 2;
    var top = r.bottom + 6;
    // The page's width and height without its scrollbars.
    var right = document.documentElement.clientWidth;
    var bottom = document.documentElement.clientHeight;
    if (left + tw > right - 4) left = right - tw - 4;
    if (left < 4) left = 4;
    if (top + th > bottom - 4) top = r.top - th - 6;
    _tipEl.style.left = left + "px";
    _tipEl.style.top = top + "px";
  }, 200);
}

function _hideTip() {
  clearTimeout(_tipTimer);
  if (_tipAnchor) _tipAnchor.removeAttribute("aria-describedby");
  _tipAnchor = null;
  if (_tipEl) { _tipEl.remove(); _tipEl = null; }
}

function _addTip(cell, textOrFn) {
  cell.className = (cell.className ? cell.className + " " : "") + "has-tip";
  cell.tabIndex = 0;
  var resolve = typeof textOrFn === "function" ? textOrFn : () => textOrFn;
  cell.addEventListener("mouseenter", () => _showTip(cell, resolve()));
  cell.addEventListener("mouseleave", _hideTip);
  cell.addEventListener("focus", () => _showTip(cell, resolve()));
  cell.addEventListener("blur", _hideTip);
}

// Result title row: the title as an h2 (.result-title).  The caller appends
// its buttons after it.
function _createTitleRow(title) {
  const row = document.createElement("div");
  row.className = "title-row";
  const heading = document.createElement("h2");
  heading.className = "result-title";
  heading.textContent = title;
  row.appendChild(heading);
  return row;
}

// Writes an error into the status element: role="alert", a warning icon, the
// message after err.prefix, and a Copy button (reserved at copyBtnWidth) when
// the clipboard is available.
function _renderError(statusEl, message, copyBtnWidth) {
  statusEl.setAttribute("role", "alert");
  statusEl.setAttribute("aria-live", "assertive");
  statusEl.classList.remove("loading");
  statusEl.classList.add("error");
  statusEl.textContent = "";
  const icon = document.createElement("span");
  icon.className = "error-icon";
  icon.setAttribute("aria-hidden", "true");
  icon.appendChild(_createIcon(_WARNING_ICON_SHAPES, 16));
  statusEl.appendChild(icon);
  const text = document.createElement("span");
  text.className = "error-text";
  text.textContent = window.i18n.t("err.prefix") + message;
  statusEl.appendChild(text);
  if (navigator.clipboard) {
    const btn = document.createElement("button");
    btn.className = "copy-btn";
    btn.textContent = window.i18n.t("btn.copy");
    btn.style.minWidth = copyBtnWidth + "px";
    btn.addEventListener("click", () => {
      navigator.clipboard.writeText(message).then(() => {
        btn.textContent = window.i18n.t("btn.copied");
        setTimeout(() => { btn.textContent = window.i18n.t("btn.copy"); }, 1500);
      }).catch(() => {
        btn.textContent = window.i18n.t("btn.copy_failed");
        setTimeout(() => { btn.textContent = window.i18n.t("btn.copy"); }, 1500);
      });
    });
    statusEl.appendChild(btn);
  }
}
