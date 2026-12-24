"use strict";

const API_BASE = "/api/v1";


// Sign-in (email and code) lives in signin.js.


const $ = (id) => document.getElementById(id);


const logoutButton = $("logoutButton");
const signedInEmail = $("signedInEmail");

logoutButton.addEventListener("click", async () => {
  logoutButton.disabled = true;

  try {
    await fetch(`${API_BASE}/auth/logout`, {
      method: "POST",
      credentials: "same-origin",
    });
  } finally {
    window.OpenProfileSignIn.signedOut("You have been signed out.");
    logoutButton.disabled = false;
  }
});


const state = {
  file: null,
  fileType: null,
  excelSourceId: null,
  excelFilename: null,
  profile: null,
  columns: [],
  selectedColumnName: null,
  uploadLimits: null,
  // CSV/TXT: profiled in this browser, never uploaded.
  profileInBrowser: false,
  savedProfile: null,       // set while a saved profile file is shown
  savedProfileFile: null,   // the name of that .json file
  comparison: null,         // { fileName, baseline, result } while compared with a saved baseline
  dupSource: null,          // { file, delimiter } of the CSV/TXT profiled in this browser
  duplicates: null,         // the last duplicate check, in memory only
  dupRun: null,             // { cancel } while a duplicate check runs
  excelSheet: null,         // the worksheet on screen (drill-down sends it again)
  drillRun: null,           // { cancel } while a drill-down reads the file
  browserProfiling: false,  // a CSV/TXT is being profiled in this browser
  view: "profiling",        // the module on screen: "profiling" or "pair-review"
};

let pairReview = null;      // the Sample Pair Manager screen (pair-review.js), once the page is ready

// Load the server's upload limits so oversized files are refused in the
// browser, before any data is sent. The server still checks every upload.
async function loadUploadLimits() {
  try {
    const response = await fetch(`${API_BASE}/upload-limits`);
    if (response.ok) state.uploadLimits = await response.json();
  } catch {
    state.uploadLimits = null;
  }
  return state.uploadLimits;
}

function isExcelType(fileType) {
  return fileType === "xlsx" || fileType === "xls";
}

// Every CSV and TXT file is profiled in this browser (DuckDB-WASM,
// /static/browser-profiler.js) and never uploaded. Excel goes to the server.
function isTextType(fileType) {
  return fileType === "csv" || fileType === "txt";
}

// Files up to 300 MB are read into memory once. Above that the engine reads
// the file again for each step (multi-pass), keeping far less in memory; the
// engine is capped at about 3.1 GiB whatever the RAM. Measured in headless
// Edge on synthetic files: see docs/profiling-engine.md.
const BROWSER_LARGE_FILE_BYTES = 300 * 1024 * 1024;
const BROWSER_MAX_FILE_BYTES = 1000 * 1024 * 1024;
const BROWSER_SECONDS_PER_MB = 1;   // multi-pass, measured
const BROWSER_FREE_MEMORY_NOTE = "Needs about 6 GB of free memory - close other tabs and apps first.";
const BROWSER_TOO_LARGE_MESSAGE =
  "This file is too large to profile in the browser " +
  `(limit ${BROWSER_MAX_FILE_BYTES / (1024 * 1024)} MB). Split it, or run OpenProfile locally.`;

// Expected time for a large file, as a range: "about 12-16 minutes".
function browserTimeEstimate(bytes) {
  const seconds = bytes / (1024 * 1024) * BROWSER_SECONDS_PER_MB;
  const low = Math.max(1, Math.floor(seconds * 9 / 600));
  const high = Math.max(low + 1, Math.ceil(seconds * 12 / 600));
  return `about ${low}-${high} minutes`;
}

// Shown when a large file is chosen, before it is profiled.
function browserLargeFileNotice(file) {
  return `Large file: it will be profiled in several passes over the file, which takes ${browserTimeEstimate(file.size)}. ` +
    `${BROWSER_FREE_MEMORY_NOTE} Nothing is uploaded or stored. ` +
    "Click Analyze dataset to start; you can cancel at any time.";
}

// "ok", "large" (allowed, in several passes) or "too-large" (refused).
function browserFileSize(file) {
  if (file.size > BROWSER_MAX_FILE_BYTES) return "too-large";
  return file.size > BROWSER_LARGE_FILE_BYTES ? "large" : "ok";
}

// The message shown when profiling in the browser fails.
function browserFailureMessage(text) {
  const outOfMemory = /out of memory|memory access out of bounds|allocation|Array buffer/i.test(text);
  return outOfMemory
    ? "The browser ran out of memory for this file. Close other tabs and apps and try again; " +
      "or split the file or run OpenProfile locally."
    : `${textFileLabel()} profiling in the browser failed: ${text}`;
}

// Returns a message when the file is over the limit for its type, else "".
function uploadSizeProblem(file, fileType) {
  if (!file) return "";
  if (isTextType(fileType)) {
    return browserFileSize(file) === "too-large" ? BROWSER_TOO_LARGE_MESSAGE : "";
  }

  const limits = state.uploadLimits;
  if (!limits) return "";

  const toMb = (bytes) => Math.max(1, Math.floor(bytes / (1024 * 1024)));
  const excel = Number(limits.max_excel_upload_bytes);

  if (isExcelType(fileType)) {
    if (Number.isFinite(excel) && file.size > excel) {
      return `This workbook is too large for the server (limit ${toMb(excel)} MB). ` +
        "Save it as CSV to profile it in the browser.";
    }
  }
  return "";
}

// Must match the single-column breakpoint in styles.css.
const STACKED_LAYOUT_QUERY = "(max-width: 980px)";

function isStackedLayout() {
  return window.matchMedia(STACKED_LAYOUT_QUERY).matches;
}

// Width of the field inspector, in pixels: at least 260 and at most 720,
// and never so wide that the explorer gets less than 360.
const INSPECTOR_WIDTH_KEY = "openprofile-inspector-width";
function clampInspectorWidth(px, available) {
  const max = Math.max(260, Math.min(720, available - 360));
  return Math.round(Math.min(max, Math.max(260, px)));
}

function setInspectorWidth(px, save) {
  const grid = document.querySelector(".content-grid");
  const divider = $("paneDivider");
  if (!grid || !divider) return;
  const width = clampInspectorWidth(px, grid.clientWidth || window.innerWidth);
  grid.style.setProperty("--inspector-w", `${width}px`);
  divider.setAttribute("aria-valuenow", String(width));
  if (!save) return;
  try {
    localStorage.setItem(INSPECTOR_WIDTH_KEY, String(width));
  } catch {
    // The width still applies to this page if storage is unavailable.
  }
}

function setupPaneDivider() {
  const divider = $("paneDivider");
  const grid = document.querySelector(".content-grid");
  if (!divider || !grid) return;
  let saved = null;
  try {
    saved = Number(localStorage.getItem(INSPECTOR_WIDTH_KEY));
  } catch {
    // Storage may be unavailable in restricted browser contexts.
  }
  if (saved) setInspectorWidth(saved, false);

  const current = () => $("columnDetailsPanel").getBoundingClientRect().width;
  divider.addEventListener("keydown", event => {
    const step = event.shiftKey ? 64 : 16;
    let width = null;
    if (event.key === "ArrowLeft") width = current() + step;
    else if (event.key === "ArrowRight") width = current() - step;
    else if (event.key === "Home") width = 260;
    else if (event.key === "End") width = 720;
    if (width === null) return;
    event.preventDefault();
    setInspectorWidth(width, true);
  });
  divider.addEventListener("pointerdown", event => {
    event.preventDefault();
    divider.setPointerCapture(event.pointerId);
    divider.classList.add("is-dragging");
    document.body.classList.add("is-resizing");
    const right = grid.getBoundingClientRect().right;
    const move = e => setInspectorWidth(right - e.clientX - 4, false);
    const stop = e => {
      divider.removeEventListener("pointermove", move);
      divider.removeEventListener("pointerup", stop);
      divider.removeEventListener("pointercancel", stop);
      divider.classList.remove("is-dragging");
      document.body.classList.remove("is-resizing");
      setInspectorWidth(right - e.clientX - 4, true);
    };
    divider.addEventListener("pointermove", move);
    divider.addEventListener("pointerup", stop);
    divider.addEventListener("pointercancel", stop);
  });
}

function setInspectorExpanded(expanded) {
  const grid = document.querySelector(".content-grid");
  const button = $("expandInspector");
  if (!grid || !button) return;
  grid.classList.toggle("inspector-expanded", expanded);
  button.setAttribute("aria-pressed", String(expanded));
  button.textContent = expanded ? "Collapse" : "Expand";
}

// Adds a drag handle to the right edge of each header cell. The first drag
// fixes every column at its current width; later drags change one column.
function makeColumnsResizable(table) {
  const headers = Array.from(table.tHead?.rows[0]?.cells || []);
  for (const th of headers) {
    if (th.querySelector(".col-resizer")) continue;
    const handle = document.createElement("span");
    handle.className = "col-resizer";
    handle.setAttribute("aria-hidden", "true");
    th.classList.add("has-resizer");
    th.append(handle);
    handle.addEventListener("click", event => event.stopPropagation());
    handle.addEventListener("pointerdown", event => {
      event.preventDefault();
      event.stopPropagation();
      if (!table.classList.contains("is-resized")) {
        const widths = headers.map(cell => cell.getBoundingClientRect().width);
        headers.forEach((cell, i) => { cell.style.width = `${widths[i]}px`; });
        table.style.width = `${widths.reduce((a, b) => a + b, 0)}px`;
        table.classList.add("is-resized");
      }
      handle.setPointerCapture(event.pointerId);
      handle.classList.add("is-dragging");
      document.body.classList.add("is-resizing");
      const startX = event.clientX;
      const startWidth = parseFloat(th.style.width);
      const startTable = parseFloat(table.style.width);
      const move = e => {
        const width = Math.max(48, startWidth + e.clientX - startX);
        th.style.width = `${width}px`;
        table.style.width = `${startTable + width - startWidth}px`;
      };
      const stop = () => {
        handle.removeEventListener("pointermove", move);
        handle.removeEventListener("pointerup", stop);
        handle.removeEventListener("pointercancel", stop);
        handle.classList.remove("is-dragging");
        document.body.classList.remove("is-resizing");
      };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", stop);
      handle.addEventListener("pointercancel", stop);
    });
  }
}

const el = {
  fileInput: $("fileInput"),
  fileLabel: $("fileLabel"),
  uploadMessage: $("uploadMessage"),
  detectButton: $("detectButton"),
  dropzone: $("dropzone"),

  excelPanel: $("excelPanel"),
  sheetSelect: $("sheetSelect"),
  excelProfileButton: $("excelProfileButton"),
  excelMessage: $("excelMessage"),

  resultsPanel: $("resultsPanel"),
  resultFilename: $("resultFilename"),
  datasetMeta: $("datasetMeta"),
  datasetDelimiter: $("datasetDelimiter"),
  totalRows: $("totalRows"),
  totalRowsFoot: $("totalRowsFoot"),
  keyPanel: $("keyPanel"),
  keyNote: $("keyNote"),
  keyHeadline: $("keyHeadline"),
  keyDetails: $("keyDetails"),
  relPanel: $("relPanel"),
  relNote: $("relNote"),
  relHeadline: $("relHeadline"),
  relDetails: $("relDetails"),
  dupPanel: $("dupPanel"),
  dupNote: $("dupNote"),
  dupHeadline: $("dupHeadline"),
  dupDetails: $("dupDetails"),
  detailRelations: $("detailRelations"),
  totalColumns: $("totalColumns"),
  overallCompleteness: $("overallCompleteness"),
  completenessFoot: $("completenessFoot"),
  columnsWithNulls: $("columnsWithNulls"),
  resultsMessage: $("resultsMessage"),
  cancelBrowserButton: $("cancelBrowserButton"),
  browserDelimiterRow: $("browserDelimiterRow"),
  browserDelimiterSelect: $("browserDelimiterSelect"),
  browserProgress: $("browserProgress"),

  columnSearch: $("columnSearch"),
  typeFilter: $("typeFilter"),
  columnSort: $("columnSort"),
  columnsTable: $("columnsTable"),
  columnCountLabel: $("columnCountLabel"),
  explorerMessage: $("explorerMessage"),

  detailsEmpty: $("detailsEmpty"),
  detailsContent: $("detailsContent"),
  detailColumnName: $("detailColumnName"),
  detailComment: $("detailComment"),
  detailColumnType: $("detailColumnType"),
  detailNullCount: $("detailNullCount"),
  detailBlankCount: $("detailBlankCount"),
  detailCompleteness: $("detailCompleteness"),
  detailCompletenessFill: $("detailCompletenessFill"),
  detailCompletenessLabel: $("detailCompletenessLabel"),
  detailMissingLabel: $("detailMissingLabel"),
  detailDistinctCount: $("detailDistinctCount"),
  detailNonNullCount: $("detailNonNullCount"),
  detailDuplicateCount: $("detailDuplicateCount"),
  detailMinLength: $("detailMinLength"),
  detailMaxLength: $("detailMaxLength"),
  detailAvgLength: $("detailAvgLength"),
  detailBadges: $("detailBadges"),

  validationSection: $("validationSection"),
  validationTitle: $("validationTitle"),
  validationValid: $("validationValid"),
  validationInvalid: $("validationInvalid"),
  validationPercent: $("validationPercent"),

  dateSection: $("dateSection"),
  dateMin: $("dateMin"),
  dateMax: $("dateMax"),
  dateFormat: $("dateFormat"),
  dateChecks: $("dateChecks"),

  patternSection: $("patternSection"),
  unusualSection: $("unusualSection"),
  unusualList: $("unusualList"),
  characterClassList: $("characterClassList"),
  formatTitle: $("formatTitle"),
  formatList: $("formatList"),
  lengthTitle: $("lengthTitle"),
  lengthList: $("lengthList"),

  uniquenessSection: $("uniquenessSection"),
  uniquenessList: $("uniquenessList"),
  topValuesTitle: $("topValuesTitle"),

  textQualitySection: $("textQualitySection"),
  textQualityCaption: $("textQualityCaption"),
  textQualityList: $("textQualityList"),
  detailNote: $("detailNote"),
  topValues: $("topValues"),

  numericStatsSection: $("numericStatsSection"),
  numericMin: $("numericMin"),
  numericMax: $("numericMax"),
  numericMean: $("numericMean"),
  numericMedian: $("numericMedian"),
  numericStddev: $("numericStddev"),
  numericQ1: $("numericQ1"),
  numericQ3: $("numericQ3"),
  numericIqr: $("numericIqr"),
  numericOutlierCount: $("numericOutlierCount"),
  numericInvalidCount: $("numericInvalidCount"),
};

function showMessage(element, message, type = "") {
  if (!element) return;

  element.textContent = message || "";
  element.classList.remove("error", "warning", "success");

  if (type) element.classList.add(type);
}

function formatNumber(value) {
  if (value === null || value === undefined || value === "") {
    return "-";
  }

  const number = Number(value);

  return Number.isFinite(number)
    ? number.toLocaleString("en-IN")
    : String(value);
}

function formatPercent(value) {
  if (value === null || value === undefined || value === "") {
    return "-";
  }

  const number = Number(value);

  return Number.isFinite(number)
    ? `${number.toFixed(1)}%`
    : String(value);
}

function firstDefined(object, keys) {
  for (const key of keys) {
    if (
      object &&
      object[key] !== undefined &&
      object[key] !== null
    ) {
      return object[key];
    }
  }

  return undefined;
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;

  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDelimiter(delimiter) {
  const labels = {
    ",": "Comma (,)",
    ";": "Semicolon (;)",
    "|": "Pipe (|)",
    "\t": "Tab",
    " ": "Space",
  };

  return labels[delimiter] || String(delimiter || "Not detected");
}


function getDelimiterDisplay(profile) {
  if (!profile) return "Delimiter: -";

  const delimiter = profile.delimiter;
  const character = profile.delimiter_character;

  if (delimiter) {
    return `Delimiter: ${delimiter}`;
  }

  if (character) {
    return `Delimiter: ${formatDelimiter(character)}`;
  }

  return "Delimiter: -";
}


function setBusy(button, busy, busyText = "Working...") {
  if (!button) return;

  if (busy) {
    if (button.dataset.busy === "true") return;

    button.dataset.busy = "true";
    button.dataset.originalText = button.textContent;
    button.dataset.originalDisabled = String(button.disabled);
    button.textContent = busyText;
    button.disabled = true;
  } else {
    if (button.dataset.busy !== "true") return;

    button.textContent = button.dataset.originalText || button.textContent;
    button.disabled = button.dataset.originalDisabled === "true";

    delete button.dataset.busy;
    delete button.dataset.originalText;
    delete button.dataset.originalDisabled;
  }
}

async function apiRequest(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, options);
  const responseText = await response.text();

  let data = {};

  try {
    data = responseText ? JSON.parse(responseText) : {};
  } catch {
    data = {
      detail: responseText || "The server returned an unreadable response.",
    };
  }

  if (!response.ok) {
    const detail = firstDefined(data, ["detail", "message", "error"]);

    throw new Error(
      typeof detail === "string"
        ? detail
        : JSON.stringify(detail || `HTTP ${response.status}`)
    );
  }

  return data;
}

function fileFormData(file) {
  const form = new FormData();
  form.append("file", file);
  return form;
}

// Page heading stays plain: the dataset name shows under Active dataset.
function profileHeading() {
  return "Data profile";
}

// [breadcrumb, title, subtitle] for a view. An empty subtitle is hidden.
function pageCopy(view) {
  const pages = {
    profiling: [
      "Profiling",
      profileHeading(),
      state.profile
        ? ""
        : "Upload a dataset to explore its structure, completeness, and quality.",
    ],
    "pair-review": [
      "Sample Pair Manager",
      "Sample Pair Manager",
      "Review the candidate duplicate pairs of an MDM pair file.",
    ],
  };

  return pages[view] || pages.profiling;
}

function applyPageCopy(view) {
  const page = pageCopy(view);
  $("breadcrumbCurrent").textContent = page[0];
  $("pageTitle").textContent = page[1];
  $("pageSubtitle").textContent = page[2];
  $("pageSubtitle").hidden = !page[2];
}

// Show one module. The open profile and its tab stay as they are.
function navigateTo(view) {
  if (view !== "pair-review" && pairReview) pairReview.leave();
  state.view = view;
  document.querySelectorAll(".nav-item").forEach((button) => {
    const on = button.dataset.view === view;
    button.classList.toggle("active", on);
    if (on) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  $("profilingView").classList.toggle("hidden", view !== "profiling");
  $("pairReviewView").classList.toggle("hidden", view !== "pair-review");
  $("headerUploadButton").hidden = view !== "profiling";
  applyPageCopy(view);
}

function showUpload() {
  $("uploadPanel").scrollIntoView({ behavior: "smooth", block: "start" });
}

// After a profile: it never switches the module, as the user may be reviewing pairs.
function showOverview() {
  if (el.resultsPanel.classList.contains("hidden")) return;
  showTab("overview");
  el.resultsPanel.scrollIntoView({ behavior: "smooth", block: "start" });
}

// ------------------------------------------------------------
// Result tabs and Top issues
// ------------------------------------------------------------

// One tab view shows at a time; Compare only while a baseline is loaded.
const RESULT_TABS = ["overview", "columns", "relationships", "duplicates", "compare"];
// Top issues listed before "Show all".
const ISSUES_SHOWN = 8;

function showTab(name) {
  const tab = RESULT_TABS.includes(name) && !$(`tab-${name}`).classList.contains("hidden")
    ? name : "overview";
  for (const other of RESULT_TABS) {
    const on = other === tab;
    $(`tab-${other}`).setAttribute("aria-selected", String(on));
    $(`tab-${other}`).tabIndex = on ? 0 : -1;
    $(`view-${other}`).classList.toggle("hidden", !on);
  }
  state.tab = tab;
}

// Left and right arrows move between the visible tabs, as in any tab list.
function onTabKey(event) {
  const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
  if (!step) return;
  const shown = RESULT_TABS.filter((name) => !$(`tab-${name}`).classList.contains("hidden"));
  const next = shown[(shown.indexOf(state.tab) + step + shown.length) % shown.length];
  event.preventDefault();
  showTab(next);
  $(`tab-${next}`).focus();
}

function setTabCount(id, count, hasIssue) {
  $(id).textContent = count ? formatNumber(count) : "";
  $(id).classList.toggle("has-issue", Boolean(hasIssue));
}

function renderIssueRanking() {
  const I = window.OpenProfileIssues;
  if (!I) return;
  const labels = { problem: "Problem", warning: "Warning" };
  $("issuesRankedList").replaceChildren(...I.ISSUE_RANKING.map((rule) => {
    const item = document.createElement("li");
    const label = document.createElement("strong");
    label.textContent = rule.label;
    item.append(label, ` (${labels[rule.severity]}): ${rule.explanation}`);
    return item;
  }));
}

function renderIssues(data) {
  const I = window.OpenProfileIssues;
  state.issues = I ? I.topIssues(data) : [];
  state.issuesAll = false;
  $("issuesPanel").classList.toggle("hidden", !I);
  if (!$("issuesRankedList").children.length) renderIssueRanking();
  drawIssues();
}

function showAllIssues() {
  state.issuesAll = true;
  drawIssues();
}

function drawIssues() {
  const issues = state.issues || [];
  const problems = issues.filter((issue) => issue.severity === "problem").length;
  const warnings = issues.length - problems;
  const count = (n, one, many) => `${formatNumber(n)} ${n === 1 ? one : many}`;
  $("issuesHeadline").textContent = issues.length
    ? `${count(problems, "problem", "problems")}, ${count(warnings, "warning", "warnings")}`
    : "No issues found";
  $("issuesNote").textContent = issues.length ? "Most serious first" : "";
  const shown = state.issuesAll ? issues : issues.slice(0, ISSUES_SHOWN);
  $("issuesList").replaceChildren(...shown.map(issueItem));
  $("issuesShowAll").textContent = `Show all ${formatNumber(issues.length)}`;
  $("issuesShowAll").classList.toggle("hidden", shown.length >= issues.length);
  setTabCount("tabCountOverview", issues.length, problems > 0);
}

function issueItem(issue) {
  const item = document.createElement("li");
  item.className = "issue";
  const severity = document.createElement("span");
  severity.className = `issue-sev sev-${issue.severity}`;
  severity.textContent = issue.severity === "problem" ? "Problem" : "Warning";
  const what = document.createElement("span");
  what.className = "issue-what";
  const link = document.createElement("button");
  link.type = "button";
  link.className = "issue-link";
  link.addEventListener("click", () => openIssue(issue));
  if (issue.column) {
    link.textContent = issue.column;
    what.append(link, `: ${issue.what}`);
  } else {
    link.textContent = issue.what;
    what.append(link);
  }
  const rows = document.createElement("span");
  rows.className = "issue-rows";
  if (issue.rows) {
    const unit = issue.type === "rule_exception" && issue.unit !== "row" ? ["value", "values"] : ["row", "rows"];
    rows.textContent = `${formatNumber(issue.rows)} ${issue.rows === 1 ? unit[0] : unit[1]}`;
  }
  item.append(severity, what, rows);
  return item;
}

// An issue opens where it can be seen: its column in the inspector (with the
// rows or values behind it, when it has an item), or its tab.
function openIssue(issue) {
  const column = issue.tab === "columns" && issue.column
    ? state.columns.find((c) => c.name === issue.column) : null;
  if (column) {
    showTab("columns");
    showColumnDetails(column);
    const count = issue.item && unusualButtons.get(issue.item);
    if (count) openDrill(count);
    return;
  }
  showTab(issue.tab);
}

function relationshipCount(rel) {
  const list = (value) => (Array.isArray(value) ? value : []);
  return { all: list(rel?.rules).length + list(rel?.exceptions).length, exceptions: list(rel?.exceptions).length };
}

function setFile(file) {
  if (!file) return;

  const extension = file.name.split(".").pop().toLowerCase();

  if (!["csv", "txt", "xlsx", "xls"].includes(extension)) {
    showMessage(
      el.uploadMessage,
      "Unsupported file. Please select CSV, TXT, XLSX, or XLS.",
      "error"
    );
    return;
  }

  const inBrowser = isTextType(extension);
  const sizeProblem = uploadSizeProblem(file, extension);

  if (sizeProblem) {
    state.file = null;
    state.fileType = null;
    el.fileLabel.textContent = `${file.name} | ${formatBytes(file.size)}`;
    el.detectButton.disabled = true;
    el.excelPanel.classList.add("hidden");
    el.browserDelimiterRow.classList.add("hidden");
    showMessage(el.uploadMessage, sizeProblem, "error");
    return;
  }

  state.file = file;
  state.fileType = extension;
  state.profileInBrowser = inBrowser;
  state.savedProfile = null;
  state.savedProfileFile = null;
  state.excelSourceId = null;
  state.excelFilename = null;

  el.fileLabel.textContent = `${file.name} | ${formatBytes(file.size)}`;
  el.detectButton.disabled = false;

  // CSV/TXT: the delimiter is detected unless one is chosen; each file starts on auto.
  el.browserDelimiterSelect.value = "auto";
  el.browserDelimiterRow.classList.toggle("hidden", !inBrowser);

  el.excelPanel.classList.add("hidden");

  const large = inBrowser && browserFileSize(file) === "large";
  showMessage(
    el.uploadMessage,
    large
      ? browserLargeFileNotice(file)
      : inBrowser
        ? "File selected. It will be profiled in this browser and not uploaded. " +
          "Click Analyze dataset to continue."
        : "File selected. Click Analyze dataset to continue.",
    large ? "warning" : "success"
  );

  showMessage(el.excelMessage, "");
  showMessage(el.resultsMessage, "");
}


async function analyzeSelectedFile() {
  if (!state.file) {
    showMessage(el.uploadMessage, "Please select a file first.", "error");
    return;
  }

  // Limits may not have loaded yet if the file was chosen very quickly.
  if (!state.uploadLimits) await loadUploadLimits();

  const sizeProblem = uploadSizeProblem(state.file, state.fileType);
  if (sizeProblem) {
    showMessage(el.uploadMessage, sizeProblem, "error");
    el.detectButton.disabled = true;
    return;
  }

  await cancelDuplicateRun();   // a running duplicate check belongs to the old profile
  await cancelDrillRun();       // so does a drill-down
  if (isTextType(state.fileType)) {
    await profileTextFileInBrowser();
  } else {
    await uploadExcel();
  }
}



// Loads the in-browser engine (a separate function so tests can replace it).
function loadBrowserEngine() {
  return import("/static/browser-profiler.js");
}

// Shown when a CSV/TXT file was profiled as a single column.
function singleColumnMessage(chosenDelimiter) {
  return chosenDelimiter === "auto"
    ? "Single-column file: no delimiter was detected, so it was profiled as one column. " +
      "If the file has a delimiter, choose the delimiter and click Analyze dataset again."
    : "Single-column file: the chosen delimiter did not split it into columns. " +
      "Check the delimiter and click Analyze dataset again.";
}

// Early results: the columns show while the engine still checks keys and
// relationships. Export and Compare wait for the final result.
const PARTIAL_ACTIONS = ["exportButton", "compareButton"];

function setPartialResults(on) {
  el.resultsPanel.classList.toggle("is-partial", on);
  $("partialNote").classList.toggle("hidden", !on);
  if (on) {
    $("profileCompleteTag").classList.add("hidden");
    toggleExportMenu(false);
    closeExportPanel();
  }
  for (const id of PARTIAL_ACTIONS) $(id).disabled = on;
}

// Profiles a CSV/TXT file with DuckDB-WASM in this browser. Same rules and
// results as the server; the file never leaves the computer. Like the
// server, a file with rows of the wrong width is refused, not profiled.
async function profileTextFileInBrowser() {
  const file = state.file;
  const chosenDelimiter = el.browserDelimiterSelect.value || "auto";
  const started = performance.now();
  // Large files: several passes, progress by step, the expected time shown.
  const large = browserFileSize(file) === "large";
  const estimate = large ? ` of ${browserTimeEstimate(file.size)}` : "";
  let lastText = "Loading the in-browser engine (about 34 MB the first time, then cached)...";
  let engine = null;

  // Status line with elapsed time, refreshed every second.
  const elapsed = () => `${Math.round((performance.now() - started) / 1000)} s`;
  let shownEarly = false;   // the columns are on screen before keys and relationships
  let completed = false;
  const show = () => showMessage(el.uploadMessage, `${lastText} | ${elapsed()}${estimate}` +
    (shownEarly ? ". The column results are shown below." : ""));
  const timer = setInterval(show, 1000);
  const onStatus = (text, progress) => {
    lastText = text;
    if (progress && progress.passes) {
      lastText = `Step ${progress.pass} of ${progress.passes}: ${text}`;
      el.browserProgress.max = progress.passes;
      el.browserProgress.value = progress.pass - 1;   // steps finished
    } else if (progress && progress.total) {
      el.browserProgress.max = progress.total + 1;   // the last step counts duplicate rows
      el.browserProgress.value = progress.step === "rows" ? progress.total : progress.done;
    }
    show();
  };

  // Cancel stops the engine; the app does not wait for the stopped run.
  let cancelRun;
  const cancelled = new Promise(resolve => { cancelRun = resolve; });
  const onCancel = async () => {
    el.cancelBrowserButton.disabled = true;
    if (engine) await engine.cancel();
    cancelRun({ cancelled: true });
  };

  setBusy(el.detectButton, true, "Profiling...");
  state.browserProfiling = true;
  el.browserDelimiterSelect.disabled = true;
  el.browserProgress.value = 0;
  el.browserProgress.removeAttribute("value");          // indeterminate until columns start
  el.browserProgress.classList.remove("hidden");
  el.cancelBrowserButton.disabled = false;
  el.cancelBrowserButton.classList.remove("hidden");
  el.cancelBrowserButton.addEventListener("click", onCancel, { once: true });
  show();

  const pageProfile = (result) => {
    const character = result.delimiter_character;
    return {
      ...result,
      delimiter: character ? formatDelimiter(character) : "None (single column)",
      profiled_in_browser: true,
    };
  };
  // A file with rows of the wrong width is refused below, so it never shows.
  const onPartial = (early) => {
    if (early.rejected_rows || state.file !== file) return;
    rememberDuplicateSource(file, early.delimiter_character || "none");
    renderResults(pageProfile(early), file.name);
    setPartialResults(true);
    shownEarly = true;
    show();
  };

  try {
    engine = await loadBrowserEngine();
    const options = large ? { multipass: true, onPartial } : { onPartial };
    const outcome = await Promise.race([
      engine.startEngine().then(() => engine.profileFile(file, chosenDelimiter, onStatus, options)),
      cancelled,
    ]);
    if (outcome && outcome.cancelled) {
      showMessage(el.uploadMessage, "Cancelled. Nothing was uploaded.");
      return;
    }
    if (state.file !== file) return;   // New dataset was chosen meanwhile
    const result = outcome;

    if (result.rejected_rows) {
      const examples = result.rejected_examples
        .map(r => `line ${r.line}: ${r.error.toLowerCase().replace(/_/g, " ")}`)
        .join("; ");
      throw new Error(
        `${formatNumber(result.rejected_rows)} row(s) have the wrong number of fields` +
        (examples ? ` (${examples})` : "") +
        ". No profile was generated. Please correct the file or review its structure."
      );
    }

    rememberDuplicateSource(file, result.delimiter_character || "none");
    const tab = state.tab;
    renderResults(pageProfile(result), file.name);
    setPartialResults(false);
    completed = true;

    const seconds = ((performance.now() - started) / 1000).toFixed(1);   // includes loading the engine
    showMessage(el.uploadMessage,
      `Profiled in this browser in ${seconds} s. The file was not uploaded.`, "success");
    const singleColumn = Number(result.total_columns) === 1;
    showMessage(el.resultsMessage,
      "Profiled in this browser: the file was not uploaded." +
      (singleColumn ? ` ${singleColumnMessage(chosenDelimiter)}` : ""),
      singleColumn ? "error" : "success");
    // After early results the user may be reading another tab: keep it.
    if (shownEarly) showTab(tab);
    else showOverview();
  } catch (error) {
    const text = String(error && error.message || error);
    showMessage(el.uploadMessage, browserFailureMessage(text), "error");
  } finally {
    clearInterval(timer);
    // Cancelled, failed or refused after early results: they are not a profile.
    if (shownEarly && !completed) {
      setPartialResults(false);
      if (state.profile && state.profile.partial) {
        state.profile = null;
        state.columns = [];
        rememberDuplicateSource(null);
        el.resultsPanel.classList.add("hidden");
      }
    }
    el.cancelBrowserButton.removeEventListener("click", onCancel);
    el.cancelBrowserButton.classList.add("hidden");
    el.browserProgress.classList.add("hidden");
    el.browserDelimiterSelect.disabled = false;
    state.browserProfiling = false;
    setBusy(el.detectButton, false);
  }
}

// "CSV" or "TXT", from the selected file, for messages.
function textFileLabel() {
  return (state.fileType || "file").toUpperCase();
}

// ------------------------------------------------------------
// Excel upload and worksheet profiling
// ------------------------------------------------------------

// The server deletes the workbook right after a sheet is profiled.
const EXCEL_UPLOAD_AGAIN =
  "To profile another sheet, click Analyze dataset to upload the workbook again.";

function setSheetChoiceEnabled(enabled) {
  el.sheetSelect.disabled = !enabled;
  el.excelProfileButton.disabled = !enabled;
}

async function uploadExcel() {
  setBusy(el.detectButton, true, "Uploading...");
  showMessage(el.uploadMessage, "Uploading Excel workbook...");

  try {
    const data = await apiRequest("/excel/upload", {
      method: "POST",
      body: fileFormData(state.file),
    });

    state.excelSourceId = data.source_id;
    state.excelFilename = data.filename || state.file.name;

    if (!state.excelSourceId) {
      throw new Error("Excel upload response did not contain source_id.");
    }

    const sheets = Array.isArray(data.sheet_names)
      ? data.sheet_names
      : [];

    el.sheetSelect.replaceChildren();

    sheets.forEach((sheetName) => {
      const option = document.createElement("option");
      option.value = sheetName;
      option.textContent = sheetName;
      el.sheetSelect.appendChild(option);
    });

    if (data.default_sheet && sheets.includes(data.default_sheet)) {
      el.sheetSelect.value = data.default_sheet;
    }

    if (!sheets.length) {
      throw new Error("No worksheets were returned by the Excel upload API.");
    }

    el.excelPanel.classList.remove("hidden");
    setSheetChoiceEnabled(true);

    showMessage(
      el.excelMessage,
      `Workbook uploaded. Select a worksheet from ${sheets.length} available worksheet(s). ` +
        "The workbook is deleted from the server right after profiling, " +
        "so another sheet needs a new upload.",
      "success"
    );

    showMessage(el.uploadMessage, "Excel workbook uploaded.", "success");

    el.excelPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (error) {
    showMessage(
      el.uploadMessage,
      `Excel upload failed: ${error.message}`,
      "error"
    );
  } finally {
    setBusy(el.detectButton, false);
  }
}

async function profileExcel() {
  if (!state.excelSourceId) {
    showMessage(el.excelMessage, EXCEL_UPLOAD_AGAIN, "error");
    return;
  }

  const sheetName = el.sheetSelect.value;

  if (!sheetName) {
    showMessage(el.excelMessage, "Please select a worksheet.", "error");
    return;
  }

  setBusy(el.excelProfileButton, true, "Profiling...");
  showMessage(el.excelMessage, `Profiling worksheet "${sheetName}"...`);

  try {
    const data = await apiRequest("/excel/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source_id: state.excelSourceId,
        sheet_name: sheetName,
      }),
    });

    state.excelSheet = data.sheet_name || sheetName;
    renderResults(
      data.profiling || data,
      `${data.filename || state.excelFilename} - ${data.sheet_name || sheetName}`
    );

    showMessage(
      el.excelMessage,
      `Excel worksheet profiling completed. ${EXCEL_UPLOAD_AGAIN}`,
      "success"
    );
    showOverview();
  } catch (error) {
    showMessage(
      el.excelMessage,
      `Excel profiling failed: ${error.message} ${EXCEL_UPLOAD_AGAIN}`,
      "error"
    );
  } finally {
    setBusy(el.excelProfileButton, false);
    // The server has deleted the workbook, whether profiling worked or not.
    state.excelSourceId = null;
    setSheetChoiceEnabled(false);
  }
}

// ------------------------------------------------------------
// Read the profile response
// ------------------------------------------------------------

function extractColumnProfiles(data) {
  const candidates = [
    data?.column_profiles,
    data?.columns,
    data?.profiles,
    data?.column_stats,
  ];

  for (const candidate of candidates) {
    if (Array.isArray(candidate)) return candidate;

    if (candidate && typeof candidate === "object") {
      return Object.entries(candidate).map(([name, stats]) => ({
        column_name: name,
        ...(stats && typeof stats === "object" ? stats : {}),
      }));
    }
  }

  return [];
}

function extractTotalRows(data) {
  const value = firstDefined(data, [
    "total_rows",
    "row_count",
    "rows",
    "record_count",
  ]);

  if (value !== undefined && Number.isFinite(Number(value))) {
    return Number(value);
  }

  if (Array.isArray(data?.shape) && Number.isFinite(Number(data.shape[0]))) {
    return Number(data.shape[0]);
  }

  return null;
}

function extractTotalColumns(data, columns) {
  const value = firstDefined(data, [
    "total_columns",
    "column_count",
    "columns_count",
    "field_count",
  ]);

  if (value !== undefined && Number.isFinite(Number(value))) {
    return Number(value);
  }

  if (Array.isArray(data?.shape) && Number.isFinite(Number(data.shape[1]))) {
    return Number(data.shape[1]);
  }

  return columns.length || null;
}

function normalizeType(type) {
  const value = String(type || "Unknown").trim().toLowerCase();

  // Preserve semantic types before generic numeric matching.
  if (/phone[\s_-]*number|phonenumber/.test(value)) {
    return "Phone Number";
  }

  if (/postal[\s_-]*code|postcode|zip[\s_-]*code|pincode/.test(value)) {
    return "Postal Code";
  }

  if (/identifier|customerid|accountid|recordid|employeeid|productid|uuid/.test(value)) {
    return "Identifier";
  }

  if (/bool/.test(value)) return "Boolean";
  if (/datetime|timestamp/.test(value)) return "Date / Time";
  if (/date|time/.test(value)) return "Date / Time";
  if (/int|long|short|uint/.test(value)) return "Integer";
  if (/float|double|decimal|numeric|number/.test(value)) {
    return "Float / Decimal";
  }
  if (/str|string|object|utf8|categorical|category/.test(value)) {
    return "String";
  }

  return type ? String(type) : "Unknown";
}

// Completeness level: good from 95%, medium from 80%, otherwise low.
function qualityLevel(percent) {
  return percent >= 95 ? "good" : percent >= 80 ? "medium" : "low";
}

function getTypeFilter(type) {
  const value = normalizeType(type).toLowerCase();

  if (value === "integer") return "integer";
  if (value.includes("float") || value.includes("decimal")) return "float";
  if (value === "boolean") return "boolean";
  if (value.includes("date") || value.includes("time")) return "date";
  if (value === "string") return "string";

  return "other";
}

function normalizeColumn(raw, index, totalRows) {
  const name = firstDefined(raw, [
    "column_name", "name", "column", "field", "columnName",
  ]) ?? `Column ${index + 1}`;

  const type = firstDefined(raw, [
    "inferred_type", "data_type", "dtype", "type", "detected_type",
  ]) ?? "Unknown";

  const nullRaw = firstDefined(raw, [
    "null_count", "nulls", "missing_count", "missing_values", "nulls_count",
  ]);

  const distinctRaw = firstDefined(raw, [
    "distinct_count", "unique_count", "n_unique", "distinct",
    "unique_values_count",
  ]);

  const nonNullRaw = firstDefined(raw, [
    "non_null_count", "nonnull_count", "filled_count", "not_null_count",
  ]);

  const blankRaw = firstDefined(raw, [
    "blank_count", "blankCount", "empty_string_count", "whitespace_count",
  ]);

  let nullCount = nullRaw !== undefined && Number.isFinite(Number(nullRaw))
    ? Number(nullRaw)
    : null;

  let nonNullCount = nonNullRaw !== undefined && Number.isFinite(Number(nonNullRaw))
    ? Number(nonNullRaw)
    : null;

  const blankCount = blankRaw !== undefined && blankRaw !== null &&
    Number.isFinite(Number(blankRaw))
      ? Number(blankRaw)
      : null;

  if (nullCount === null && nonNullCount !== null && totalRows !== null) {
    nullCount = Math.max(0, totalRows - nonNullCount);
  }

  if (nonNullCount === null && nullCount !== null && totalRows !== null) {
    nonNullCount = Math.max(0, totalRows - nullCount);
  }

  const completenessRaw = firstDefined(raw, [
    "completeness", "completeness_pct", "completeness_percentage",
    "filled_percentage", "non_null_percentage",
  ]);

  let completeness = null;

  if (completenessRaw !== undefined && Number.isFinite(Number(completenessRaw))) {
    const value = Number(completenessRaw);
    completeness = value >= 0 && value <= 1 ? value * 100 : value;
  } else if (totalRows > 0 && nonNullCount !== null) {
    completeness = (nonNullCount / totalRows) * 100;
  } else if (totalRows > 0 && nullCount !== null) {
    completeness = ((totalRows - nullCount) / totalRows) * 100;
  }

  const distinctCount = distinctRaw !== undefined && Number.isFinite(Number(distinctRaw))
    ? Number(distinctRaw)
    : null;



  const duplicateRaw = firstDefined(raw, [
      "duplicate_value_count",
      "duplicate_count",
      "duplicates",
      "repeated_count",
  ]);

  const duplicateCount =
      duplicateRaw !== undefined &&
      duplicateRaw !== null &&
      Number.isFinite(Number(duplicateRaw))
          ? Number(duplicateRaw)
          : null;

  return {
    raw,
    name: String(name),
    type: String(type),
    displayType: normalizeType(type),
    filterType: getTypeFilter(type),
    nullCount,
    blankCount,
    nonNullCount,
    distinctCount,
    duplicateCount,
    completeness: completeness === null
      ? null
      : Math.max(0, Math.min(100, completeness)),
    minLength: firstDefined(raw, ["min_length", "minimum_length", "min_len"]),
    maxLength: firstDefined(raw, ["max_length", "maximum_length", "max_len"]),
    avgLength: firstDefined(raw, ["avg_length", "average_length", "mean_length"]),
    isConstant: raw.is_constant === true,
    isEmpty: raw.is_empty === true,
    validationType: firstDefined(raw, ["validation_type"]) ?? null,
    validCount: firstDefined(raw, ["valid_count"]),
    invalidCount: firstDefined(raw, ["invalid_count"]),
    validityPercentage: firstDefined(raw, ["validity_percentage"]),
    isCandidateKey: raw.is_candidate_key === true,
    isUnique: raw.is_unique === true,
    patterns: {
      classes: raw.character_class_counts ?? null,
      formats: Array.isArray(raw.top_patterns) ? raw.top_patterns : [],
      distinctFormats: raw.distinct_pattern_count ?? 0,
      lengths: Array.isArray(raw.length_distribution) ? raw.length_distribution : [],
      distinctLengths: raw.distinct_length_count ?? 0,
    },
    dates: {
      format: raw.date_format ?? null,
      ambiguous: raw.date_format_ambiguous === true,
      min: raw.date_min ?? null,
      max: raw.date_max ?? null,
      future: raw.future_date_count ?? null,
      dummy: raw.dummy_date_count ?? null,
      mix: Array.isArray(raw.date_format_mix) ? raw.date_format_mix : [],
      unparsed: OpenProfileRules.datesApply({ ...raw, name }) ? raw.unparsed_date_count ?? null : null,
      centuryAssumed: raw.century_assumed === true,
      years: Array.isArray(raw.year_distribution) ? raw.year_distribution : [],
    },
    allValuesListed: raw.all_values_listed === true,
    trimmedDistinct: raw.trimmed_distinct_count ?? null,
    caseInsensitiveDistinct: raw.case_insensitive_distinct_count ?? null,
    whitespaceVariants: raw.whitespace_variant_count ?? null,
    caseVariants: raw.case_variant_count ?? null,
    punctuationVariants: raw.punctuation_variant_count ?? null,
    punctuationVariantGroups: Array.isArray(raw.punctuation_variant_groups) ? raw.punctuation_variant_groups : [],
    textQuality: {
      checked: raw.text_checked_count ?? null,
      leadingTrailing: raw.leading_trailing_space_count ?? null,
      doubleSpace: raw.double_space_count ?? null,
      nonAscii: raw.non_ascii_count ?? null,
      placeholder: raw.placeholder_count ?? null,
      placeholderValues: Array.isArray(raw.placeholder_values) ? raw.placeholder_values : [],
      special: raw.special_character_count ?? null,
      digits: raw.contains_digit_count ?? null,
      upper: raw.uppercase_count ?? null,
      lower: raw.lowercase_count ?? null,
      mixed: raw.mixed_case_count ?? null,
      lineBreaks: raw.line_break_count ?? null,
      nonBreakingSpaces: raw.non_breaking_space_count ?? null,
      zeroWidth: raw.zero_width_count ?? null,
      cleanedMin: raw.cleaned_min_length ?? null,
      cleanedMax: raw.cleaned_max_length ?? null,
      cleanedAvg: raw.cleaned_avg_length ?? null,
      flagPair: raw.flag_pair ?? null,
      flagOther: raw.flag_other_count ?? null,
      flagOtherValues: Array.isArray(raw.flag_other_values) ? raw.flag_other_values : [],
    },
    topValues: firstDefined(raw, [
      "top_values", "value_counts", "frequencies",
      "top_value_counts", "distribution", "most_common",
    ]),
    numbersApply: OpenProfileRules.numbersApply({ ...raw, name }),
    numericMin: firstDefined(raw, ["numeric_min"]),
    numericMax: firstDefined(raw, ["numeric_max"]),
    numericMean: firstDefined(raw, ["numeric_mean"]),
    numericMedian: firstDefined(raw, ["numeric_median"]),
    numericStddev: firstDefined(raw, ["numeric_stddev"]),
    numericInvalidCount: firstDefined(raw, ["numeric_invalid_count"]),
    numericQ1: firstDefined(raw, ["numeric_q1"]),
    numericQ3: firstDefined(raw, ["numeric_q3"]),
    numericIqr: firstDefined(raw, ["numeric_iqr"]),
    numericOutlierCount: firstDefined(raw, ["numeric_outlier_count"]),
  };
}

// ------------------------------------------------------------
// Dashboard rendering
// ------------------------------------------------------------

function renderResults(data, filename) {
  clearComparison();   // a new profile clears the comparison
  drill.cache.clear(); // and the drill-down values of the old one
  closeDrill();
  state.profile = data;
  state.profileFileName = filename || "Dataset";

  const rawColumns = extractColumnProfiles(data);
  const totalRows = extractTotalRows(data);
  const totalColumns = extractTotalColumns(data, rawColumns);

  state.columns = rawColumns.map((column, index) =>
    normalizeColumn(column, index, totalRows)
  );

  el.resultFilename.textContent = filename || "Dataset";
  applyPageCopy(state.view);
  el.datasetMeta.textContent =
    `${formatNumber(totalRows)} rows | ${formatNumber(totalColumns)} columns`;
  renderProfileOrigin();


  if (el.datasetDelimiter) {
    el.datasetDelimiter.textContent = getDelimiterDisplay(data);
    el.datasetDelimiter.classList.remove("hidden");
  }

  el.totalRows.textContent = formatNumber(totalRows);
  el.totalColumns.textContent = formatNumber(totalColumns);

  // Whole rows repeated exactly; older results without the field keep the plain label.
  const duplicateRows = data?.duplicate_row_count;
  if (el.totalRowsFoot) {
    el.totalRowsFoot.textContent = duplicateRows === undefined || duplicateRows === null
      ? "Records in dataset"
      : duplicateRows === 0
        ? "Records in dataset · no duplicate rows"
        : `Records in dataset · ${formatNumber(duplicateRows)} duplicate ` +
          `${duplicateRows === 1 ? "row" : "rows"} (${data.duplicate_row_percentage}%)`;
    el.totalRowsFoot.classList.toggle("has-issue", Boolean(duplicateRows));
  }

  renderKeyAnalysis(data?.key_analysis);
  renderRelationships(data?.relationships);
  renderDuplicatePanel();

  const knownNulls = state.columns.filter(c => c.nullCount !== null);

  const knownMissingStats = state.columns.filter(
    c => c.nullCount !== null &&
        c.nullCount !== undefined &&
        c.blankCount !== null &&
        c.blankCount !== undefined
  );

  const withMissing = knownMissingStats.filter(
    c => c.nullCount > 0 || c.blankCount > 0
  ).length;

  el.columnsWithNulls.textContent =
    knownMissingStats.length === state.columns.length
      ? formatNumber(withMissing)
      : "—";


  // Calculate dataset completeness from column completeness percentages,
  // which already exclude both NULL and blank values when supplied by the API.
  let completeness = null;

  if (
    state.columns.length > 0 &&
    state.columns.every(c => c.completeness !== null && c.completeness !== undefined)
  ) {
    completeness = state.columns.reduce(
      (sum, column) => sum + column.completeness,
      0
    ) / state.columns.length;
  }

  el.overallCompleteness.textContent =
    completeness === null ? "-" : formatPercent(completeness);

  el.completenessFoot.textContent = completeness === null
    ? "Not available from the returned statistics"
    : "Calculated from available column statistics";

  el.resultsPanel.classList.remove("hidden");

  renderIssues(data);
  setTabCount("tabCountColumns", state.columns.length, false);
  const related = relationshipCount(data?.relationships);
  setTabCount("tabCountRelationships", related.all, related.exceptions > 0);
  showTab("overview");

  showMessage(el.resultsMessage, "");
  renderColumnTable();
  clearColumnDetails();

  if (!state.columns.length) {
    showMessage(
      el.resultsMessage,
      "The API returned a response, but no column profiles were found. The response structure from the profiler needs to be checked.",
      "error"
    );
  }
}

// ------------------------------------------------------------
// Column explorer
// ------------------------------------------------------------

function renderColumnTable() {
  const search = (el.columnSearch.value || "").trim().toLowerCase();
  const filter = el.typeFilter.value;
  const sort = el.columnSort.value;

  const columns = state.columns.filter(column => {
    const matchesSearch = column.name.toLowerCase().includes(search);

    const matchesType =
      filter === "all" ||
      column.filterType === filter ||
      (filter === "numeric" &&
        ["integer", "float"].includes(column.filterType));

    return matchesSearch && matchesType;
  });

  columns.sort((a, b) => {
    if (sort === "nulls-desc") {
      return compareNullable(b.nullCount, a.nullCount);
    }
    if (sort === "nulls-asc") {
      return compareNullable(a.nullCount, b.nullCount);
    }
    if (sort === "distinct-desc") {
      return compareNullable(b.distinctCount, a.distinctCount);
    }
    if (sort === "completeness-asc") {
      return compareNullable(a.completeness, b.completeness);
    }

    return a.name.localeCompare(b.name);
  });

  el.columnsTable.replaceChildren();

  el.columnCountLabel.textContent =
    `${formatNumber(columns.length)} of ${formatNumber(state.columns.length)} columns`;

  if (!columns.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");

    cell.colSpan = 7;
    cell.className = "empty-state";
    cell.textContent = "No matching columns.";

    row.appendChild(cell);
    el.columnsTable.appendChild(row);
    showMessage(el.explorerMessage, "No matching columns.");
    return;
  }

  columns.forEach(column => {
    const row = document.createElement("tr");
    row.className = "column-row";
    row.dataset.column = column.name;
    row.classList.toggle("is-selected", column.name === state.selectedColumnName);
    row.addEventListener("click", () => showColumnDetails(column));

    const nameCell = document.createElement("td");
    const name = document.createElement("div");
    name.className = "column-name";
    name.title = column.name;
    name.textContent = column.name;
    nameCell.appendChild(name);

    const typeCell = document.createElement("td");
    const type = document.createElement("span");
    type.className = "type-pill";
    type.dataset.type = column.filterType;
    type.textContent = column.displayType;
    typeCell.appendChild(type);

    const nullCell = document.createElement("td");
    nullCell.textContent = formatNumber(column.nullCount);

    const distinctCell = document.createElement("td");
    distinctCell.textContent = formatNumber(column.distinctCount);

    const completenessCell = document.createElement("td");

    if (column.completeness === null) {
      completenessCell.textContent = "-";
    } else {
      const pill = document.createElement("span");

      pill.className = "quality-pill quality-" + qualityLevel(column.completeness);
      pill.style.setProperty("--pct", `${column.completeness}%`);

      pill.textContent = formatPercent(column.completeness);
      completenessCell.appendChild(pill);
    }

    // Change since the baseline, when a comparison is loaded.
    const changeCell = document.createElement("td");
    const changeChip = OpenProfileCompare.columnChip(state.comparison?.result, column.name);
    if (changeChip) {
      const chip = document.createElement("span");
      chip.className = `change-chip change-${changeChip.level}`;
      chip.textContent = changeChip.text;
      chip.title = changeChip.title;
      changeCell.appendChild(chip);
    }

    const actionCell = document.createElement("td");
    const button = document.createElement("button");

    button.className = "details-button";
    button.type = "button";
    button.textContent = "View";
    button.setAttribute("aria-label", `View details for ${column.name}`);
    // The click bubbles to the row, which opens the inspector.

    actionCell.appendChild(button);

    row.append(
      nameCell,
      typeCell,
      nullCell,
      distinctCell,
      completenessCell,
      changeCell,
      actionCell
    );

    el.columnsTable.appendChild(row);
  });

  showMessage(
    el.explorerMessage,
    `Showing ${columns.length} column${columns.length === 1 ? "" : "s"}.`
  );
}

function compareNullable(a, b) {
  if (a === null && b === null) return 0;
  if (a === null) return 1;
  if (b === null) return -1;

  return a - b;
}

// ------------------------------------------------------------
// Column details
// ------------------------------------------------------------

function highlightSelectedRow() {
  el.columnsTable.querySelectorAll("tr.column-row").forEach(row => {
    row.classList.toggle(
      "is-selected",
      row.dataset.column === state.selectedColumnName
    );
  });
}

function clearColumnDetails() {
  state.selectedColumnName = null;
  document.querySelector(".content-grid")?.classList.remove("inspecting");
  highlightSelectedRow();
  el.detailsEmpty.classList.remove("hidden");
  el.detailsContent.classList.add("hidden");
  el.numericStatsSection.classList.add("hidden");
  el.validationSection.classList.add("hidden");
  el.textQualitySection.classList.add("hidden");
  el.uniquenessSection.classList.add("hidden");
  el.dateSection.classList.add("hidden");
  el.patternSection.classList.add("hidden");
  el.unusualSection.classList.add("hidden");
  $("sinceBaselineSection").classList.add("hidden");
}

// "Since baseline" lines for the selected column (from the comparison engine).
function renderSinceBaseline(column) {
  const section = $("sinceBaselineSection");
  if (!section) return;
  const lines = window.OpenProfileCompare
    ? OpenProfileCompare.columnLines(state.comparison?.result, column.name)
    : [];
  const labels = { significant: "Significant", notable: "Notable", info: "Info", not_compared: "Not compared" };
  $("sinceBaselineList").replaceChildren(...lines.map((line) => {
    const row = document.createElement("div");
    row.className = "since-line";
    const level = document.createElement("span");
    level.className = `change-level change-${line.level}`;
    level.textContent = labels[line.level] || line.level;
    const text = document.createElement("span");
    text.textContent = line.text;
    row.append(level, text);
    return row;
  }));
  if (!lines.length && state.comparison) {
    const none = document.createElement("div");
    none.className = "since-none";
    none.textContent = "No changes to this column.";
    $("sinceBaselineList").append(none);
  }
  section.classList.toggle("hidden", !state.comparison);
}

// Redraw the inspector after the comparison is set or cleared.
function refreshSelectedColumn() {
  if (!state.selectedColumnName) return;
  const column = state.columns.find((c) => c.name === state.selectedColumnName);
  if (column) showColumnDetails(column);
}

function showColumnDetails(column) {
  closeDrill();
  state.selectedColumnName = column.name;
  // On a narrow screen the inspector replaces the list until "All columns".
  document.querySelector(".content-grid")?.classList.add("inspecting");
  highlightSelectedRow();
  el.detailsEmpty.classList.add("hidden");
  el.detailsContent.classList.remove("hidden");

  // Column name and inferred data type
  el.detailColumnName.textContent = column.name;
  el.detailColumnType.textContent = column.displayType;

  // The same narrative as the Comments column of the Excel export.
  if (el.detailComment) {
    const text = column.raw && window.OpenProfileExport
      ? OpenProfileExport.comment(column.raw, Number(state.profile?.total_rows) || 0, state.savedProfile?.values_policy)
      : "";
    el.detailComment.textContent = text;
    el.detailComment.classList.toggle("hidden", !text);
  }

  // Same information as / depends on / determines (column relationships).
  if (el.detailRelations) {
    const lines = window.OpenProfileExport
      ? OpenProfileExport.relationshipLines(state.profile?.relationships, column.name,
        (text) => OpenProfileDisplay.showSpaces(text).text, state.savedProfile?.values_policy)
      : [];
    el.detailRelations.replaceChildren(...lines.map(([label, text]) => {
      const line = document.createElement("div");
      line.className = "rel-line";
      const strong = document.createElement("b");
      strong.textContent = `${label}: `;
      line.append(strong, text);
      return line;
    }));
    el.detailRelations.classList.toggle("hidden", !lines.length);
  }

  // NULL, blank, distinct and non-NULL counts
  drillValue(el.detailNullCount, formatNumber(column.nullCount),
    { items: "null", label: "Null values", count: column.nullCount, rows: true });
  if (el.detailBlankCount) {
    drillValue(el.detailBlankCount, formatNumber(column.blankCount),
      { items: "blank", label: "Blank values", count: column.blankCount, rows: true });
  }
  drillValue(el.detailDistinctCount, formatNumber(column.distinctCount),
    { items: "all", label: "All values", count: column.distinctCount, values: true });
  el.detailNonNullCount.textContent = formatNumber(column.nonNullCount);

  // Duplicate count and length statistics
  el.detailDuplicateCount.textContent =
    column.duplicateCount == null ? "—" : formatNumber(column.duplicateCount);
  el.detailMinLength.textContent = formatNumber(column.minLength);
  el.detailMaxLength.textContent = formatNumber(column.maxLength);
  el.detailAvgLength.textContent = formatNumber(column.avgLength);

  // Completeness percentage and progress bar
  el.detailCompleteness.textContent = formatPercent(column.completeness);
  el.detailCompletenessFill.style.width =
    `${column.completeness === null ? 0 : column.completeness}%`;
  const completenessSection = $("detailCompletenessSection");
  if (completenessSection) {
    if (column.completeness === null) delete completenessSection.dataset.level;
    else completenessSection.dataset.level = qualityLevel(column.completeness);
  }
  const typeMark = $("detailTypeMark");
  if (typeMark) typeMark.dataset.type = column.filterType;

  el.detailCompletenessLabel.textContent =
    column.nonNullCount === null
      ? "Filled values unavailable"
      : `${formatNumber(column.nonNullCount)} non-NULL`;

  el.detailMissingLabel.textContent =
    column.nullCount === null
      ? "NULL count unavailable"
      : `${formatNumber(column.nullCount)} NULL`;

  // Keep NULLs distinct from empty and whitespace-only strings.
  if (column.nullCount === null) {
    el.detailNote.textContent =
      "The API did not provide a NULL count for this field.";
  } else if (column.blankCount === null) {
    el.detailNote.textContent =
      `${formatNumber(column.nullCount)} NULL values were reported. ` +
      "Blank-value statistics are unavailable.";
  } else {
    const nulls = column.nullCount;
    const blanks = column.blankCount;

    if (nulls === 0 && blanks === 0) {
      el.detailNote.textContent =
        "No NULL or blank values were reported. " +
        "This does not confirm that every value meets business rules.";
    } else {
      el.detailNote.textContent =
        `${formatNumber(nulls)} NULL values and ` +
        `${formatNumber(blanks)} blank values were found. ` +
        "Review whether missing values are acceptable for this field.";
    }
  }

  renderSinceBaseline(column);
  renderBadges(column);
  renderValidation(column);
  renderDates(column);
  renderUniqueness(column);
  renderTextQuality(column);
  renderUnusual(column);
  renderPatterns(column);
  renderTopValues(column);
  renderNumericStats(column);

  const panel = $("columnDetailsPanel");
  panel.scrollTop = 0;

  // On narrow screens the inspector sits below the table, so bring it into view.
  if (isStackedLayout()) {
    panel.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function renderBadges(column) {
  el.detailBadges.replaceChildren();

  const badges = [];
  if (column.isEmpty) badges.push(["Empty column", "badge-warning"]);
  else if (column.isConstant) badges.push(["Single value", "badge-warning"]);
  if (column.dates.ambiguous) badges.push(["Ambiguous dates", "badge-warning"]);
  if (column.isCandidateKey) badges.push(["Candidate key", "badge-good"]);
  else if (column.isUnique) badges.push(["All values unique", "badge-info"]);

  badges.forEach(([text, className]) => {
    const badge = document.createElement("span");
    badge.className = `detail-badge ${className}`;
    badge.textContent = text;
    el.detailBadges.appendChild(badge);
  });
}

function renderValidation(column) {
  const hasValidation = Boolean(column.validationType);
  el.validationSection.classList.toggle("hidden", !hasValidation);
  if (!hasValidation) return;

  el.validationTitle.textContent = `${column.validationType} format validation`;
  el.validationValid.textContent = formatNumber(column.validCount);
  drillValue(el.validationInvalid, formatNumber(column.invalidCount),
    { items: "invalid", label: `Invalid ${column.validationType} values`, count: column.invalidCount });
  el.validationPercent.textContent = formatPercent(column.validityPercentage);
}

function shareOf(count, total) {
  return total ? ` (${formatPercent((count / total) * 100)})` : "";
}

function appendCheckRow(list, label, valueText, state, detail = "", drillSpec = null) {
  const row = document.createElement("div");
  row.className = `check-row check-${state}`;

  const name = document.createElement("span");
  name.className = "check-label";
  name.textContent = label;

  const value = document.createElement("strong");
  drillValue(value, valueText, drillSpec && { label, ...drillSpec });

  row.append(name, value);

  if (detail) {
    const extra = document.createElement("small");
    extra.className = "check-detail";
    extra.textContent = detail;
    extra.title = detail;
    row.appendChild(extra);
  }

  list.appendChild(row);
  return value;
}

function renderDates(column) {
  const dates = column.dates;
  el.dateChecks.replaceChildren();

  const hasDates = Boolean(dates.format);
  const hasMix = !hasDates && dates.mix.length > 0;
  el.dateSection.classList.toggle("hidden", !hasDates && !hasMix);

  if (hasMix) {
    // A text column holding dates written in more than one way.
    el.dateMin.textContent = "-";
    el.dateMax.textContent = "-";
    el.dateFormat.textContent = dates.mix.length > 1 ? "Mixed" : dates.mix[0].format;
    dates.mix.forEach(item => appendCheckRow(el.dateChecks, item.format,
      formatNumber(item.count), dates.mix.length > 1 ? "issue" : "info"));
    if (dates.unparsed !== null) appendCheckRow(el.dateChecks, "Not a date",
      dates.unparsed ? formatNumber(dates.unparsed) : "None",
      dates.unparsed ? "issue" : "ok",
      "Values that fit none of the supported date formats");
    return;
  }
  if (!hasDates) return;

  el.dateMin.textContent = dates.min ?? withheldText(column, "date_min") ?? "-";
  el.dateMax.textContent = dates.max ?? withheldText(column, "date_max") ?? "-";
  el.dateFormat.textContent = dates.format;

  appendCheckRow(el.dateChecks, "Future dates",
    dates.future ? formatNumber(dates.future) : "None",
    dates.future ? "issue" : "ok", "", { items: "future_date", count: dates.future });
  appendCheckRow(el.dateChecks, "Dummy dates",
    dates.dummy ? formatNumber(dates.dummy) : "None",
    dates.dummy ? "issue" : "ok",
    "Before 1900, or 1900-01-01 / 9999-12-31", { items: "dummy_date", count: dates.dummy });
  appendCheckRow(el.dateChecks, "Day and month order",
    dates.ambiguous ? "Unclear, read as day-first" : "Clear",
    dates.ambiguous ? "issue" : "ok");
  if (dates.years.length) {
    const first = dates.years[0].year, last = dates.years[dates.years.length - 1].year;
    appendCheckRow(el.dateChecks, "Rows per year",
      `${first}${last !== first ? ` to ${last}` : ""} \u00b7 ${formatNumber(dates.years.length)} ` +
        `year${dates.years.length === 1 ? "" : "s"} with data`,
      "info",
      dates.years.map(item => `${item.year}: ${formatNumber(item.count)}`).join(" \u00b7 "));
  } else if (withheldText(column, "year_distribution")) {
    appendCheckRow(el.dateChecks, "Rows per year", withheldText(column, "year_distribution"), "info");
  }
  if (dates.centuryAssumed) {
    appendCheckRow(el.dateChecks, "Century", "Assumed", "issue",
      "Two-digit years read by Oracle's RR rule: 00-49 as 2000-2049, 50-99 as 1950-1999");
  }
}

function renderUniqueness(column) {
  el.uniquenessList.replaceChildren();

  const hasData = column.trimmedDistinct !== null && column.trimmedDistinct > 0 &&
    column.whitespaceVariants !== null;
  el.uniquenessSection.classList.toggle("hidden", !hasData);
  if (!hasData) return;

  appendCheckRow(el.uniquenessList, "Distinct after trimming spaces",
    formatNumber(column.trimmedDistinct), "info");
  appendCheckRow(el.uniquenessList, "Distinct ignoring case",
    formatNumber(column.caseInsensitiveDistinct), "info");
  appendCheckRow(el.uniquenessList, "Values differing only by spaces",
    column.whitespaceVariants ? formatNumber(column.whitespaceVariants) : "None",
    column.whitespaceVariants ? "issue" : "ok");
  appendCheckRow(el.uniquenessList, "Values differing only by case",
    column.caseVariants ? formatNumber(column.caseVariants) : "None",
    column.caseVariants ? "issue" : "ok");

  // Older results without the field skip the row.
  if (column.punctuationVariants !== null) {
    const examples = column.punctuationVariantGroups.slice(0, 3)
      .map(group => group.values.map(item => OpenProfileDisplay.showSpaces(item.value).text).join(" / "))
      .join("; ");
    appendCheckRow(el.uniquenessList, "Values differing only by punctuation or spaces",
      column.punctuationVariants ? formatNumber(column.punctuationVariants) : "None",
      column.punctuationVariants ? "issue" : "ok",
      examples ? `e.g. ${examples}` : "");
  }
}

function renderTextQuality(column) {
  const tq = column.textQuality;
  const checked = Number(tq.checked) || 0;

  el.textQualityList.replaceChildren();
  el.textQualitySection.classList.toggle("hidden", checked === 0);
  if (checked === 0) return;

  el.textQualityCaption.textContent =
    `Checked ${formatNumber(checked)} non-blank value${checked === 1 ? "" : "s"}.`;

  const issue = (label, count, detail = "", items = "") => {
    if (count === null || count === undefined) return;
    appendCheckRow(
      el.textQualityList,
      label,
      count === 0 ? "None" : `${formatNumber(count)}${shareOf(count, checked)}`,
      count === 0 ? "ok" : "issue",
      detail,
      items ? { items, count } : null
    );
  };

  // A saved profile may withhold the values but keep the count.
  const placeholderDetail = tq.placeholderValues
    .slice(0, 6)
    .map(item => `${item.value} \u00d7${formatNumber(item.count)}`)
    .join(", ") || (tq.placeholder ? withheldText(column, "placeholder_values") || "" : "");

  issue("Placeholder values", tq.placeholder, placeholderDetail, "placeholder");
  issue("Leading or trailing spaces", tq.leadingTrailing, "", "leading_trailing_space");
  issue("Repeated spaces inside", tq.doubleSpace, "", "double_space");
  issue("Special characters", tq.special, "", "special_character");
  issue("Non-ASCII characters", tq.nonAscii, "", "non_ascii");
  // Invisible characters that look like spaces; Excel's TRIM leaves them in.
  issue("Line breaks inside values", tq.lineBreaks, "", "line_break");
  issue("Non-breaking spaces", tq.nonBreakingSpaces, "", "non_breaking_space");
  issue("Zero-width characters", tq.zeroWidth, "", "zero_width");
  if (tq.flagPair) {
    issue(`Values other than ${tq.flagPair.replace("/", " / ")}`, tq.flagOther,
      tq.flagOtherValues.slice(0, 6)
        .map(item => `${OpenProfileDisplay.showSpaces(item.value).text} \u00d7${formatNumber(item.count)}`).join(", "),
      "flag_other");
  }

  if (tq.cleanedMax !== null) {
    appendCheckRow(
      el.textQualityList,
      "Length after Excel TRIM",
      `${formatNumber(tq.cleanedMin)} to ${formatNumber(tq.cleanedMax)} \u00b7 avg ${tq.cleanedAvg}`,
      "info",
      "Text values only, ordinary spaces trimmed and collapsed: the size the target field needs"
    );
  }

  if (tq.digits !== null && tq.digits !== undefined) {
    appendCheckRow(
      el.textQualityList,
      "Contains digits",
      `${formatNumber(tq.digits)}${shareOf(tq.digits, checked)}`,
      "info",
      "",
      { items: "contains_digit", count: tq.digits }
    );
  }

  if (tq.upper !== null && tq.upper !== undefined) {
    const parts = [
      [tq.upper, "upper", "case:upper"],
      [tq.lower, "lower", "case:lower"],
      [tq.mixed, "mixed or title", "case:mixed"],
    ].filter(([count]) => count > 0);

    // More than one casing style usually means inconsistent entry.
    const value = appendCheckRow(
      el.textQualityList,
      "Letter case",
      parts.length
        ? parts.map(([count, label]) => `${formatNumber(count)} ${label}`).join(" \u00b7 ")
        : "No letters",
      parts.length > 1 ? "issue" : "info"
    );
    // One button per casing style, same text as before.
    if (parts.length) {
      value.replaceChildren();
      parts.forEach(([count, label, items], index) => {
        if (index) value.append(" \u00b7 ");
        value.append(drillButton(`${formatNumber(count)} ${label}`,
          { items, label: `Letter case: ${label}`, count }));
      });
    }
  }
}

function appendFrequencyRow(list, label, count, percentage, monospace = false, drillSpec = null) {
  const row = document.createElement("div");
  row.className = "top-value-row";

  const name = document.createElement("span");
  if (monospace) name.className = "mono";
  name.textContent = label;
  name.title = label;

  const value = document.createElement("strong");
  drillValue(value, `${formatNumber(count)} \u00b7 ${formatPercent(percentage)}`,
    drillSpec && { count, ...drillSpec });

  row.append(name, value);
  list.appendChild(row);
}

// The checks that flagged this column (the same entries as in Top issues).
// A check on two columns opens its rows; the others open their values.
const unusualButtons = new Map(); // drill-down item -> its button
function renderUnusual(column) {
  const I = window.OpenProfileIssues;
  const checks = I && column.raw ? I.columnChecks(column.raw, state.profile?.row_checks) : [];
  el.unusualList.replaceChildren();
  unusualButtons.clear();
  el.unusualSection.classList.toggle("hidden", !checks.length);
  checks.forEach((check) => unusualButtons.set(check.item, appendCheckRow(el.unusualList, check.label, formatNumber(check.rows), "issue", check.what,
    { items: check.item, count: check.rows, rows: Boolean(check.ofRows) }).children[0]));
}

function renderPatterns(column) {
  const patterns = column.patterns;
  el.characterClassList.replaceChildren();
  el.formatList.replaceChildren();
  el.lengthList.replaceChildren();

  const hasPatterns = Boolean(patterns.classes);
  el.patternSection.classList.toggle("hidden", !hasPatterns);
  if (!hasPatterns) return;

  const classes = patterns.classes;
  const total = ["numeric", "alphabetic", "alphanumeric", "other"]
    .reduce((sum, key) => sum + (Number(classes[key]) || 0), 0);

  // Values not in the main format (one mask covers most values).
  const main = column.raw && column.raw.main_pattern;
  if (main && main.other_count > 0) {
    appendCheckRow(el.characterClassList, `Not matching main format ${main.pattern}`,
      `${formatNumber(main.other_count)}${shareOf(main.other_count, total)}`, "issue",
      `${main.pattern} is the format of ${formatPercent(main.percentage)} of values`,
      { items: "not_main_pattern", count: main.other_count });
  }

  [
    ["Digits only", classes.numeric, "class:numeric"],
    ["Letters only", classes.alphabetic, "class:alphabetic"],
    ["Letters and digits", classes.alphanumeric, "class:alphanumeric"],
    ["Other characters", classes.other, "class:other"],
  ].forEach(([label, count, items]) => {
    if (!count) return;
    appendCheckRow(el.characterClassList, label,
      `${formatNumber(count)}${shareOf(count, total)}`, "info", "", { items, count });
  });

  const shownFormats = patterns.formats.length;
  el.formatTitle.textContent = patterns.distinctFormats > shownFormats
    ? `Formats (top ${shownFormats} of ${formatNumber(patterns.distinctFormats)})`
    : `Formats (${formatNumber(patterns.distinctFormats)})`;
  patterns.formats.forEach(item =>
    appendFrequencyRow(el.formatList, item.pattern, item.count, item.percentage, true,
      { items: `pattern:${item.pattern}`, label: `Format ${item.pattern}` }));

  const shownLengths = patterns.lengths.length;
  el.lengthTitle.textContent = patterns.distinctLengths > shownLengths
    ? `Lengths (top ${shownLengths} of ${formatNumber(patterns.distinctLengths)})`
    : `Lengths (${formatNumber(patterns.distinctLengths)})`;
  patterns.lengths.forEach(item =>
    appendFrequencyRow(el.lengthList,
      `${formatNumber(item.length)} character${item.length === 1 ? "" : "s"}`,
      item.count, item.percentage, false,
      { items: `length:${item.length}`, label: `Length ${formatNumber(item.length)}` }));
}

// Why a saved profile has no value for this statistic ("Withheld (counts only)"),
// or null when its values policy did not remove it.
function withheldText(column, field) {
  const note = OpenProfileExport.withheldNote(column.name, field, state.savedProfile?.values_policy);
  return note ? note[0].toUpperCase() + note.slice(1) : null;
}

function renderNumericStats(column) {
  const fields = [
    ["numericMin", column.numericMin, "numeric_min"],
    ["numericMax", column.numericMax, "numeric_max"],
    ["numericMean", column.numericMean, "numeric_mean"],
    ["numericMedian", column.numericMedian, "numeric_median"],
    ["numericStddev", column.numericStddev, "numeric_stddev"],
    ["numericQ1", column.numericQ1, "numeric_q1"],
    ["numericQ3", column.numericQ3, "numeric_q3"],
    ["numericIqr", column.numericIqr, "numeric_iqr"],
    ["numericOutlierCount", column.numericOutlierCount],
    ["numericInvalidCount", column.numericInvalidCount],
  ];

  const hasNumericStats = column.numbersApply && fields.some(
    ([, value]) => value !== null && value !== undefined
  );

  el.numericStatsSection.classList.toggle("hidden", !hasNumericStats);

  fields.forEach(([elementId, value, field]) => {
    const missing = value === null || value === undefined;
    el[elementId].textContent = (missing && field && withheldText(column, field)) || formatNumber(value);
  });
  drillValue(el.numericOutlierCount, formatNumber(column.numericOutlierCount),
    { items: "outlier_low outlier_high", label: "Numeric outliers", count: column.numericOutlierCount });
  drillValue(el.numericInvalidCount, formatNumber(column.numericInvalidCount),
    { items: "numeric_invalid", label: "Invalid numeric values", count: column.numericInvalidCount });
}

// Row key: the smallest column set that identifies every row, or the
// closest one with the value combinations that repeat. Hidden for results
// without key analysis (older results, or fewer than two distinct rows).
function renderKeyAnalysis(analysis) {
  if (!el.keyPanel) return;
  el.keyDetails.replaceChildren();
  if (!analysis) {
    el.keyPanel.classList.add("hidden");
    return;
  }
  el.keyPanel.classList.remove("hidden");
  el.keyHeadline.textContent = OpenProfileExport.keySummary(analysis);
  el.keyHeadline.classList.toggle("has-issue", !analysis.keys.length);

  const excluded = Number(analysis.duplicate_rows_excluded) || 0;
  el.keyNote.textContent =
    `Checked on ${formatNumber(analysis.rows_checked)} distinct rows` +
    (excluded ? ` (${formatNumber(excluded)} exact duplicate ${excluded === 1 ? "row" : "rows"} set aside)` : "") +
    ` \u00b7 ${formatNumber(analysis.eligible_columns.length)} of ${formatNumber(state.columns.length)} columns considered`;
  el.keyNote.title = "Columns considered: always filled, more than one value, not decimals, yes/no values or long text. " +
    "Values are compared after trimming surrounding spaces.";

  if (analysis.keys.length) {
    const chips = document.createElement("div");
    chips.className = "key-chips";
    for (const key of analysis.keys) {
      const chip = document.createElement("span");
      chip.className = "key-chip";
      chip.append(key.columns.join(" + "));
      const tag = document.createElement("span");
      tag.className = key.identifier_like ? "key-tag" : "key-tag by-chance";
      tag.textContent = key.identifier_like ? "ID columns" : "may be unique by chance";
      chip.append(tag);
      chips.append(chip);
    }
    el.keyDetails.append(chips);
    return;
  }

  const near = analysis.near_key;
  if (!near) return;
  if (!Array.isArray(near.repeated_combinations)) {
    // A saved profile: the values policy removed the combinations.
    const policy = state.savedProfile?.values_policy;
    const note = document.createElement("div");
    note.className = "rel-note";
    note.textContent = policy?.mode === "counts_only"
      ? "Repeated combinations withheld (counts only)"
      : policy ? "Repeated combinations withheld (identity column)" : "Repeated combinations not saved in this file";
    el.keyDetails.append(note);
    return;
  }
  if (!near.repeated_combinations.length) return;
  const table = document.createElement("table");
  table.className = "key-repeats";
  const head = table.createTHead().insertRow();
  for (const name of near.columns) {
    const th = document.createElement("th");
    th.textContent = name;
    head.append(th);
  }
  const rowsHead = document.createElement("th");
  rowsHead.className = "num";
  rowsHead.textContent = "Rows";
  head.append(rowsHead);
  const body = table.createTBody();
  for (const item of near.repeated_combinations) {
    const tr = body.insertRow();
    for (const value of item.values) {
      const td = tr.insertCell();
      const shown = OpenProfileDisplay.showSpaces(value);
      td.textContent = shown.text;
      if (shown.flagged) {
        td.classList.add("hidden-whitespace");
        td.title = `${shown.text}\n${shown.note}`;
      }
    }
    const count = tr.insertCell();
    count.className = "num";
    count.textContent = formatNumber(item.rows);
  }
  const caption = document.createElement("div");
  caption.textContent = near.repeated_combination_count > near.repeated_combinations.length
    ? `Most repeated (${formatNumber(near.repeated_combinations.length)} of ${formatNumber(near.repeated_combination_count)}):`
    : "Repeated:";
  makeColumnsResizable(table);
  el.keyDetails.append(caption, table);
}

// Column relationships: groups of columns with the same information, rules
// (A always has one B) and rules with exceptions, with the examples.
function renderRelationships(rel) {
  if (!el.relPanel) return;
  el.relDetails.replaceChildren();
  const headline = OpenProfileExport.relationshipSummary(rel);
  if (!rel || !headline) {
    el.relPanel.classList.add("hidden");
    return;
  }
  el.relPanel.classList.remove("hidden");
  el.relHeadline.textContent = headline.replace(/^Relationships: /, "");
  // A saved profile may lack any list (older files, values policy): treat it as empty.
  const list = OpenProfileExport.list;
  const exceptions = list(rel.exceptions);
  el.relHeadline.classList.toggle("has-issue", exceptions.length > 0);
  el.relNote.textContent =
    `Checked on ${formatNumber(rel.rows_checked)} distinct rows \u00b7 ` +
    `${formatNumber(list(rel.columns_considered).length)} of ${formatNumber(state.columns.length)} columns considered`;
  el.relNote.title = "A rule: every value of the first column appears with one value of the second. " +
    "Shown only when the data gives real evidence for it (values seen on several rows that chance would not explain). " +
    "Values are trimmed; blanks are ignored.";

  const chip = (names, separator, tagText) => {
    const node = document.createElement("span");
    node.className = "key-chip";
    names.forEach((name, i) => {
      if (i) {
        const sep = document.createElement("span");
        sep.className = "rel-arrow";
        sep.textContent = separator;
        node.append(sep);
      }
      node.append(name);
    });
    if (tagText) {
      const tag = document.createElement("span");
      tag.className = "key-tag";
      tag.textContent = tagText;
      node.append(tag);
    }
    return node;
  };
  const section = (title, items, note) => {
    if (!items.length) return;
    const group = document.createElement("div");
    group.className = "rel-group";
    const head = document.createElement("div");
    head.className = "rel-group-title";
    head.textContent = title;
    group.append(head);
    if (note) {
      const line = document.createElement("div");
      line.className = "rel-note";
      line.textContent = note;
      group.append(line);
    }
    const chips = document.createElement("div");
    chips.className = "key-chips";
    chips.append(...items);
    group.append(chips);
    el.relDetails.append(group);
  };

  section("Copies", list(rel.copies).map((c) => {
    const node = chip([c.column, c.copy_of], " = copy of ", `filled on ${formatNumber(c.rows)} rows`);
    node.title = `${c.column} equals ${c.copy_of} on every row where both are filled; left out of the rules.`;
    return node;
  }));
  section("Same information", list(rel.same_information).map((group) => chip(group, " = ")));
  section("Left out as placeholders or dummy values", list(rel.placeholders_left_out).map((x) => {
    const node = chip([x.column], "", `${formatNumber(x.rows)} rows`);
    node.title = `Rows where ${x.column} is a placeholder (NA, NULL, ...) or a dummy value (dummy, test, noemail, ` +
      "9999999999, ...) count as missing for relationships and copies.";
    return node;
  }));
  section("Rules", list(rel.rules).map((r) => {
    const node = chip([r.determinant, r.dependent], " \u2192 ", OpenProfileExport.ruleTag(r));
    node.title = OpenProfileExport.ruleText(r);
    return node;
  }), OpenProfileExport.RULE_EXPLANATION);

  // One line per exception (heading, consistency, coverage); its examples
  // open on click (closed by default).
  const exceptionNode = (e) => {
    const group = document.createElement("details");
    group.className = "rel-group rel-exception";
    const head = document.createElement("summary");
    head.className = "rel-group-title";
    head.textContent = `${e.determinant} \u2192 ${e.dependent}: ${formatNumber(e.inconsistent_values)} of ` +
      `${formatNumber(e.tested_values)} values have more than one ${e.dependent} (${e.consistency_percentage}% consistent)` +
      OpenProfileExport.coverageNote(e);
    const table = document.createElement("table");
    table.className = "key-repeats";
    const headRow = table.createTHead().insertRow();
    for (const [text, cls] of [[e.determinant, ""], [e.dependent, ""], ["Rows", "num"]]) {
      const th = document.createElement("th");
      th.textContent = text;
      if (cls) th.className = cls;
      headRow.append(th);
    }
    const body = table.createTBody();
    const valueCell = (tr, value) => {
      const td = tr.insertCell();
      const shown = OpenProfileDisplay.showSpaces(value);
      td.textContent = shown.text;
      if (shown.flagged) {
        td.classList.add("hidden-whitespace");
        td.title = `${shown.text}\n${shown.note}`;
      }
    };
    const examples = list(e.examples);
    if (!examples.length) {
      // Removed by the values policy of a saved profile, or never saved.
      const note = document.createElement("div");
      note.className = "rel-note rel-examples-missing";
      note.textContent = OpenProfileExport.missingExamplesNote(e, state.savedProfile?.values_policy);
      group.append(head, note);
      return group;
    }
    for (const example of examples) {
      list(example.dependents).forEach((dep, i) => {
        const tr = body.insertRow();
        if (i) tr.insertCell(); else valueCell(tr, example.value);
        valueCell(tr, dep.value);
        const count = tr.insertCell();
        count.className = "num";
        count.textContent = formatNumber(dep.rows);
      });
    }
    makeColumnsResizable(table);
    group.append(head, table);
    return group;
  };
  // Exceptions under headings: possible duplicates, ID / merge consistency,
  // identity attributes, geography, other (OpenProfileRules.relationshipGroup).
  const byName = new Map((state.profile?.columns || []).map((c) => [c.name, c]));
  for (const [key, title] of OpenProfileExport.EXCEPTION_GROUPS) {
    const items = exceptions.filter((e) => OpenProfileExport.exceptionGroup(e, byName, OpenProfileRules.relationshipGroup) === key);
    if (!items.length) continue;
    const head = document.createElement("div");
    head.className = "rel-group-title rel-section-title";
    head.textContent = `${title} (${formatNumber(items.length)})`;
    el.relDetails.append(head, ...items.map(exceptionNode));
  }
  const hidden = Number(rel.exceptions_hidden) || 0;
  if (hidden) {
    const more = document.createElement("div");
    more.className = "rel-group-title";
    more.textContent = `${formatNumber(hidden)} more ${hidden === 1 ? "rule" : "rules"} with exceptions not listed ` +
      "(listed first: rules between two ID columns, then the most consistent)";
    el.relDetails.append(more);
  }

  // Tendencies: an ID-like column seen on few rows per value, with a column of
  // few values; collapsed, each line opens to its examples like an exception.
  const tendencies = list(rel.tendencies);
  if (tendencies.length) {
    const section = document.createElement("details");
    section.className = "rel-group rel-tendencies";
    const title = document.createElement("summary");
    title.className = "rel-group-title rel-section-title";
    const total = tendencies.length + (Number(rel.tendencies_hidden) || 0);
    title.textContent = `Mostly consistent (tendencies) (${formatNumber(total)})`;
    title.title = "An ID column seen on fewer than 3 rows per value on average, with a column of 50 or fewer values: " +
      "too few rows per value to call the exceptions errors.";
    section.append(title, ...tendencies.map(exceptionNode));
    const tendenciesHidden = Number(rel.tendencies_hidden) || 0;
    if (tendenciesHidden) {
      const more = document.createElement("div");
      more.className = "rel-group-title";
      more.textContent = `${formatNumber(tendenciesHidden)} more not listed`;
      section.append(more);
    }
    el.relDetails.append(section);
  }
}

function renderTopValues(column) {
  const values = column.topValues;
  el.topValues.replaceChildren();

  const listed = Array.isArray(values) ? values.length : 0;
  el.topValuesTitle.textContent = column.allValuesListed
    ? `All values (${formatNumber(listed)})`
    : listed ? `Top ${formatNumber(listed)} values` : "Top values";

  if (
    values === undefined ||
    values === null ||
    (Array.isArray(values) && values.length === 0)
  ) {
    const message = document.createElement("p");
    message.className = "muted-copy";
    message.textContent = "No value distribution was returned for this column.";
    el.topValues.appendChild(message);
    return;
  }

  let entries = [];

  if (Array.isArray(values)) {
    entries = values.slice(0, 20).map(item => {
      if (Array.isArray(item)) return [item[0], item[1]];

      if (item && typeof item === "object") {
        return [
          firstDefined(item, ["value", "name", "label", "key"]) ?? "Unknown",
          firstDefined(item, ["count", "frequency", "total", "n"]),
          firstDefined(item, ["percentage", "percent"]),
        ];
      }

      return [String(item), undefined];
    });
  } else if (typeof values === "object") {
    entries = Object.entries(values).slice(0, 20);
  } else {
    entries = [[String(values), undefined]];
  }


  entries.forEach(([value, count, percentage]) => {
    const row = document.createElement("div");
    row.className = "top-value-row";

    const label = document.createElement("span");

    if (value === null || value === undefined) {
      label.textContent = "(null)";
    } else if (String(value) === "") {
      label.textContent = "(blank)";
    } else if (String(value).trim() === "") {
      label.textContent = "(whitespace only)";
    } else {
      const shown = OpenProfileDisplay.showSpaces(value);
      label.textContent = shown.text;
      if (shown.flagged) label.classList.add("hidden-whitespace");
    }

    label.title = label.classList.contains("hidden-whitespace")
      ? `${label.textContent}\n${OpenProfileDisplay.showSpaces(value).note}`
      : label.textContent;
    row.appendChild(label);


    if (count !== undefined && count !== null) {
      const number = document.createElement("strong");
      number.textContent = percentage === undefined || percentage === null
        ? formatNumber(count)
        : `${formatNumber(count)} \u00b7 ${formatPercent(percentage)}`;
      row.appendChild(number);
    }

    el.topValues.appendChild(row);
  });
}

// ------------------------------------------------------------
// Saved profiles (built and read in this browser: nothing is sent anywhere)
// ------------------------------------------------------------

function downloadText(text, fileName, type) {
  downloadBytes(text, fileName, type);
}

function downloadBytes(data, fileName, type) {
  const url = URL.createObjectURL(new Blob([data], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

// ------------------------------------------------------------
// Export: Excel (.xlsx), CSV (.csv) or JSON (.json), all built in this browser
// from the profile on screen after the values policy (profile-store.js save):
// identity and name-like columns never keep values, and "Counts only" keeps none.
// An opened saved profile exports the same three formats; its own policy is
// never loosened (Counts only stays Counts only).
// ------------------------------------------------------------

const EXPORT_FORMATS = {
  xlsx: { title: "Export to Excel (.xlsx)", what: "Excel file",
    note: "The report: one row per column with every check, plus a Changes sheet when a baseline is loaded." },
  csv: { title: "Export to CSV (.csv)", what: "CSV file",
    note: "One row per column with the key metrics and its top issue. UTF-8, opens in Excel or any tool." },
  json: { title: "Export to JSON (.json)", what: "Saved profile",
    note: "The saved profile: open it again later, or compare a later extract with it. No rows are saved." },
};

const EXPORT_MENU_ITEMS = [["exportXlsxItem", "xlsx"], ["exportCsvItem", "csv"], ["exportJsonItem", "json"]];

function exportMenuItems() {
  return EXPORT_MENU_ITEMS.map(([id]) => $(id));
}

// Opens or closes the format menu; focus: "first" or "last" item when it opens.
function toggleExportMenu(open, focus) {
  const menu = $("exportMenu");
  const show = open === undefined ? menu.classList.contains("hidden") : open;
  if (show && $("exportButton").disabled) return;
  menu.classList.toggle("hidden", !show);
  $("exportButton").setAttribute("aria-expanded", String(show));
  if (show && focus) {
    const items = exportMenuItems();
    items[focus === "last" ? items.length - 1 : 0].focus();
  }
}

function moveInExportMenu(event) {
  const items = exportMenuItems();
  const at = items.indexOf(document.activeElement);
  const go = (index) => { event.preventDefault(); items[(index + items.length) % items.length].focus(); };
  if (event.key === "ArrowDown") go(at + 1);
  else if (event.key === "ArrowUp") go(at < 0 ? items.length - 1 : at - 1);
  else if (event.key === "Home") go(0);
  else if (event.key === "End") go(items.length - 1);
  else if (event.key === "Escape") {
    event.preventDefault();
    toggleExportMenu(false);
    $("exportButton").focus();
  } else if (event.key === "Tab") toggleExportMenu(false);
}

function closeExportPanel() {
  $("exportPanel").classList.add("hidden");
  showMessage($("exportMessage"), "");
}

// The values choice for an export. An opened Counts-only profile has no values
// to give, so "Include values" is off for it.
function openExportPanel(format) {
  if (!EXPORT_FORMATS[format] || !state.profile) return;
  toggleExportMenu(false);
  const panel = $("exportPanel");
  panel.dataset.format = format;
  $("exportHeadline").textContent = EXPORT_FORMATS[format].title;
  $("exportNote").textContent = EXPORT_FORMATS[format].note;
  $("exportLabelField").classList.toggle("hidden", format !== "json");
  const locked = state.savedProfile?.values_policy?.mode === "counts_only";
  $("exportModeInclude").disabled = locked;
  if (locked) {
    $("exportModeInclude").checked = false;
    $("exportModeCounts").checked = true;
  }
  if (format === "json" && state.savedProfile && !$("exportLabelInput").value) {
    $("exportLabelInput").value = state.savedProfile.label || "";
  }
  showMessage($("exportMessage"), "");
  panel.classList.remove("hidden");
  ($("exportModeInclude").checked ? $("exportModeInclude") : $("exportModeCounts")).focus();
}

function confirmExport(event) {
  event.preventDefault();
  const format = $("exportPanel").dataset.format;
  const mode = $("exportModeInclude").checked && !$("exportModeInclude").disabled ? "include_values" : "counts_only";
  try {
    exportProfile(format, mode, $("exportLabelInput").value.trim());
    closeExportPanel();
    $("exportButton").focus();
  } catch (error) {
    showMessage($("exportMessage"), `Could not export: ${error.message || error}`, "error");
  }
}

// Builds and downloads one export; returns { fileName, saved }. Throws on failure.
function exportProfile(format, mode, label = "") {
  if (!state.profile || !EXPORT_FORMATS[format]) return null;
  const opened = state.savedProfile;
  const source = opened?.source && Object.keys(opened.source).length ? opened.source : {
    file_name: state.profileFileName,
    file_type: state.fileType || null,
    delimiter: state.profile.delimiter || null,
    engine: state.profile.profiled_in_browser ? "browser" : "server",
  };
  const saved = OpenProfileStore.save(state.profile, {
    mode,
    label: label || opened?.label || "",
    source,
    savedAt: opened?.saved_at,
    basePolicy: opened?.values_policy,
  });
  const fileName = OpenProfileStore.fileName(source.file_name || state.profileFileName, format);
  if (format === "xlsx") {
    downloadBytes(OpenProfileXlsx.write(excelSheets(saved)), fileName,
      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
  } else if (format === "csv") {
    downloadText(OpenProfileCsv.text(saved.profile), fileName, "text/csv;charset=utf-8");
  } else {
    downloadText(OpenProfileStore.serialize(saved), fileName, "application/json");
  }
  const withheld = saved.values_policy.withheld_columns.length;
  showMessage(el.resultsMessage,
    `${EXPORT_FORMATS[format].what} created: ${fileName}` +
    (withheld ? ` (no values for ${formatNumber(withheld)} identity or name-like column(s))` : ""),
    "success");
  return { fileName, saved };
}

function bindExportMenu() {
  $("exportButton").addEventListener("click", () => toggleExportMenu());
  $("exportButton").addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      toggleExportMenu(true, event.key === "ArrowUp" ? "last" : "first");
    }
  });
  // Enter and Space on the button click it; open with the first item focused.
  $("exportButton").addEventListener("keyup", (event) => {
    if ((event.key === "Enter" || event.key === " ") && !$("exportMenu").classList.contains("hidden")) exportMenuItems()[0].focus();
  });
  $("exportMenu").addEventListener("keydown", moveInExportMenu);
  for (const [id, format] of EXPORT_MENU_ITEMS) $(id).addEventListener("click", () => openExportPanel(format));
  document.addEventListener("click", (event) => {
    if (!$("exportMenu").classList.contains("hidden") && !$("exportWrap").contains(event.target)) toggleExportMenu(false);
  });
  $("exportCancel").addEventListener("click", () => { closeExportPanel(); $("exportButton").focus(); });
  $("exportPanel").addEventListener("submit", confirmExport);
}

// The calendar date of a saved_at timestamp in this computer's time zone, as YYYY-MM-DD.
function localDate(savedAt) {
  const date = new Date(savedAt);
  if (!savedAt || Number.isNaN(date.getTime())) return savedAt ? String(savedAt).slice(0, 10) : "";
  const pad = (value) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

const VALUES_MODE_LABELS = { include_values: "Include values", counts_only: "Counts only" };

// The header badge: "Profile complete" for a run, "Saved profile . saved <date> . <label>" for an
// opened file, with "Opened from <file> . values: <mode>" under the row and column counts.
// A saved profile exports like a run, without loosening its own values policy.
function renderProfileOrigin() {
  const saved = state.savedProfile;
  const badge = (node, text) => {
    const dot = document.createElement("span");
    dot.className = "status-dot";
    node.replaceChildren(dot, ` ${text}`);
    node.title = text;
  };
  badge($("profileCompleteTag"), "Profile complete");
  $("profileCompleteTag").classList.toggle("hidden", Boolean(saved));
  $("savedProfileTag").classList.toggle("hidden", !saved);
  $("datasetOrigin").classList.toggle("hidden", !saved);
  closeExportPanel();
  if (!saved) {
    $("datasetOrigin").textContent = "";
    return;
  }
  const date = localDate(saved.saved_at);
  badge($("savedProfileTag"), ["Saved profile", date && `saved ${date}`, saved.label].filter(Boolean).join(" \u00b7 "));
  const mode = VALUES_MODE_LABELS[saved.values_policy?.mode];
  $("datasetOrigin").textContent = [`Opened from ${state.savedProfileFile || "a saved profile"}`,
    mode && `values: ${mode}`].filter(Boolean).join(" \u00b7 ");
}

async function openSavedProfile(event) {
  const input = event.target;
  const file = input.files && input.files[0];
  input.value = "";
  if (!file) return;
  const message = $("openSavedMessage");
  // A CSV or Excel file picked here by mistake: say where to profile it, without reading it.
  if (!/\.json$/i.test(file.name || "")) {
    showMessage(message, OpenProfileStore.NOT_A_SAVED_PROFILE, "error");
    return;
  }
  try {
    const saved = OpenProfileStore.load(await file.text());
    state.savedProfile = saved;
    state.savedProfileFile = file.name;
    state.fileType = saved.source?.file_type || null;
    state.profileInBrowser = false;
    const name = saved.label || saved.source?.file_name || file.name;
    renderResults(saved.profile, name);
    el.resultsPanel.scrollIntoView({ behavior: "smooth", block: "start" });
    showMessage(message, "");
    const when = saved.saved_at ? `saved ${localDate(saved.saved_at)}` : "saved earlier";
    showMessage(el.resultsMessage, `Showing a saved profile (${when}) from ${file.name}.`, "success");
  } catch (error) {
    showMessage(message, error.message || String(error), "error");
  }
}

// ------------------------------------------------------------
// Compare with a saved profile. One comparison (OpenProfileCompare) feeds
// the Changes panel, the explorer, the inspector and the Excel export.
// Compares profiles, not individual records.
// ------------------------------------------------------------

const METRIC_DELTAS = ["totalRowsDelta", "totalColumnsDelta", "overallCompletenessDelta", "columnsWithNullsDelta"];

function clearComparison() {
  state.comparison = null;
  $("changesPanel").classList.add("hidden");
  $("tab-compare").classList.add("hidden");
  setTabCount("tabCountCompare", 0, false);
  if (state.tab === "compare") showTab("overview");
  $("changesBody").replaceChildren();
  for (const id of METRIC_DELTAS) {
    $(id).textContent = "";
    $(id).classList.add("hidden");
  }
}

// The metric-card figures of a raw profile, computed as renderResults does.
function profileTotals(profile) {
  const columns = Array.isArray(profile?.columns) ? profile.columns : [];
  const known = (value) => typeof value === "number";
  const everyCompleteness = columns.length && columns.every((c) => known(c.completeness_percentage));
  const everyMissing = columns.length && columns.every((c) => known(c.null_count) && known(c.blank_count));
  return {
    rows: profile?.total_rows,
    columns: known(profile?.total_columns) ? profile.total_columns : columns.length,
    completeness: everyCompleteness
      ? columns.reduce((sum, c) => sum + c.completeness_percentage, 0) / columns.length : null,
    withMissing: everyMissing ? columns.filter((c) => c.null_count > 0 || c.blank_count > 0).length : null,
  };
}

async function compareWithSaved(event) {
  const input = event.target;
  const file = input.files && input.files[0];
  input.value = "";
  if (!file || !state.profile) return;
  try {
    const baseline = OpenProfileStore.load(await file.text());
    const current = state.savedProfile || { label: state.profileFileName, profile: state.profile };
    state.comparison = {
      fileName: file.name,
      baseline,
      result: OpenProfileCompare.compare(baseline, current),
    };
    renderComparison();
    renderColumnTable();
    refreshSelectedColumn();
    showMessage(el.resultsMessage, "");
    showTab("compare");
  } catch (error) {
    showMessage(el.resultsMessage, `Could not compare: ${error.message || error}`, "error");
  }
}

const CHANGE_LEVEL_LABELS = { significant: "Significant", notable: "Notable", info: "Info", not_compared: "Not compared" };

// One aligned row: level | column | what changed | baseline -> current, change.
function changeNode(change) {
  const row = OpenProfileCompare.changeRow(change);
  const cell = (className, text) => {
    const node = document.createElement("span");
    node.className = className;
    node.textContent = text;
    return node;
  };
  const values = cell("change-values", row.values);
  if (row.change) {
    const delta = document.createElement("strong");
    delta.textContent = row.change;
    values.append(row.values ? " " : "", delta);
  }
  const cells = [
    cell(`change-level change-${row.level}`, CHANGE_LEVEL_LABELS[row.level] || row.level),
    cell(row.column === "(file)" ? "change-col is-file" : "change-col", row.column),
    cell("change-text", row.text),
    values,
  ];

  const target = state.columns.find((c) => change.columns.includes(c.name));
  if (!change.note && !target) {
    const line = document.createElement("div");
    line.className = "change-line change-row";
    line.append(...cells);
    return line;
  }
  const line = document.createElement("details");
  line.className = "change-line";
  const summary = document.createElement("summary");
  summary.className = "change-row";
  summary.append(...cells);
  line.append(summary);
  const more = document.createElement("div");
  more.className = "change-more";
  if (change.note) {
    const note = document.createElement("span");
    note.textContent = change.note;
    more.append(note);
  }
  if (target) {
    const open = document.createElement("button");
    open.type = "button";
    open.className = "details-button";
    open.textContent = `Inspect ${target.name}`;
    open.addEventListener("click", () => showColumnDetails(target));
    more.append(open);
  }
  line.append(more);
  return line;
}

function renderComparison() {
  const panel = $("changesPanel");
  const comparison = state.comparison;
  if (!comparison) {
    panel.classList.add("hidden");
    return;
  }
  const result = comparison.result;
  panel.classList.remove("hidden");
  $("tab-compare").classList.remove("hidden");
  setTabCount("tabCountCompare", result.verdict.significant, result.verdict.significant > 0);

  $("changesVerdict").textContent = result.verdict.text;
  $("changesVerdict").classList.toggle("has-issue", result.verdict.significant > 0);

  // An opened saved profile is "Current" too: say so, so it does not read as a fresh run.
  const side = (title, info, fromSavedFile) => {
    const node = document.createElement("span");
    node.className = "changes-side";
    const strong = document.createElement("strong");
    strong.textContent = `${title}: `;
    const name = fromSavedFile
      ? `saved profile from ${localDate(info.saved_at) || "an earlier date"}` + (info.label ? ` \u00b7 ${info.label}` : "")
      : (info.label || "unnamed") + (info.saved_at ? `, saved ${localDate(info.saved_at)}` : "");
    node.append(strong, name +
      (typeof info.rows === "number" ? ` \u00b7 ${formatNumber(info.rows)} rows` : "") +
      (info.values_mode === "counts_only" ? " \u00b7 counts only" : ""));
    return node;
  };
  $("changesStrip").replaceChildren(side("Baseline", result.baseline),
    side("Current", result.current, Boolean(state.savedProfile)));

  const warning = $("changesWarning");
  warning.textContent = result.verdict.warning;
  warning.classList.toggle("hidden", !result.verdict.warning);

  // Deltas under the metric cards.
  const before = profileTotals(comparison.baseline.profile);
  const after = profileTotals(state.profile);
  const deltas = {
    totalRowsDelta: OpenProfileCompare.deltaText(before.rows, after.rows),
    totalColumnsDelta: OpenProfileCompare.deltaText(before.columns, after.columns),
    overallCompletenessDelta: OpenProfileCompare.pointsDeltaText(before.completeness, after.completeness),
    columnsWithNullsDelta: OpenProfileCompare.deltaText(before.withMissing, after.withMissing),
  };
  for (const [id, text] of Object.entries(deltas)) {
    $(id).textContent = text ? `${text} vs baseline` : "";
    $(id).classList.toggle("hidden", !text);
  }

  // Changes, by area.
  const body = $("changesBody");
  body.replaceChildren();
  const filter = panel.querySelector('input[name="changesFilter"]:checked')?.value || "all";
  $("changesCountSignificant").textContent = formatNumber(result.verdict.significant);
  $("changesCountAll").textContent = formatNumber(result.changes.length);
  const sections = OpenProfileCompare.sections(result, filter);
  for (const section of sections) {
    const head = document.createElement("div");
    head.className = "rel-group-title rel-section-title";
    head.textContent = `${section.title} (${formatNumber(section.changes.length)})`;
    body.append(head, ...section.changes.map(changeNode));
  }
  if (!sections.length) {
    const none = document.createElement("p");
    none.className = "changes-none";
    none.textContent = filter === "significant" && result.changes.length
      ? "No significant changes. Choose All to see the rest."
      : "No changes found.";
    body.append(none);
  }

  const collapsed = (title, count, nodes) => {
    if (!count) return;
    const group = document.createElement("details");
    group.className = "rel-group changes-collapsed";
    const summary = document.createElement("summary");
    summary.className = "rel-group-title rel-section-title";
    summary.textContent = `${title} (${formatNumber(count)})`;
    group.append(summary, ...nodes);
    body.append(group);
  };
  collapsed("Not compared", result.not_compared.length, result.not_compared.map((item) => changeNode({
    area: item.area, level: "not_compared", column: item.column, check: `${item.check}: ${item.reason}`,
    baseline: "", current: "", change: "", note: "", columns: item.column ? [item.column] : [],
  })));
  const unchanged = document.createElement("div");
  unchanged.className = "key-chips";
  for (const name of result.unchanged) {
    const chip = document.createElement("span");
    chip.className = "key-chip";
    chip.textContent = name;
    unchanged.append(chip);
  }
  collapsed("Unchanged columns", result.unchanged.length, [unchanged]);

  // How changes are rated: the thresholds, from the one table.
  const table = $("changesRatedTable");
  table.replaceChildren();
  const headRow = table.createTHead().insertRow();
  for (const text of ["Check", "Significant", "Notable"]) {
    const th = document.createElement("th");
    th.textContent = text;
    headRow.append(th);
  }
  const rows = table.createTBody();
  for (const row of OpenProfileCompare.thresholdRows()) {
    const tr = rows.insertRow();
    for (const text of [row.check, row.significant, row.notable]) tr.insertCell().textContent = text;
  }
}

// ------------------------------------------------------------
// Excel export sheets (built in this browser: nothing is sent anywhere)
// ------------------------------------------------------------

// The report sheet from the policy-applied profile; with a baseline loaded, a
// Changes sheet compared against that same profile, so it holds no value the
// policy removed.
function excelSheets(saved) {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const stamp = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ` +
    `${pad(now.getHours())}:${pad(now.getMinutes())}`;
  const sheet = OpenProfileExport.sheet(saved.profile, state.profileFileName, {
    showSpaces: OpenProfileDisplay.showSpaces,
    generatedAt: stamp,
    valuesPolicy: saved.values_policy,
  });
  return state.comparison
    ? [sheet, OpenProfileCompare.changesSheet(OpenProfileCompare.compare(state.comparison.baseline, saved), { generatedAt: stamp })]
    : [sheet];
}

// ------------------------------------------------------------
// Possible duplicate records (browser only, never started on its own)
// ------------------------------------------------------------

// Loads the engine and the duplicate check (replaced by tests).
let loadDuplicateEngine = async () => {
  const [engine, dup] = await Promise.all([loadBrowserEngine(), import("/static/browser-duplicates.js")]);
  return { findDuplicates: dup.findDuplicates, cancel: engine.cancel };
};

// The CSV/TXT file just profiled in this browser and its delimiter: the
// duplicate check reads it again (the file stays on this computer).
function rememberDuplicateSource(file, delimiter) {
  state.dupSource = file ? { file, delimiter: delimiter || "none" } : null;
}

function duplicateParts() {
  return { panel: el.dupPanel, note: el.dupNote, headline: el.dupHeadline, details: el.dupDetails };
}

// Columns found in the first megabyte, the suggested ID and the starting settings.
async function duplicateInfo() {
  const P = OpenProfileDuplicatePanel;
  const D = OpenProfileDuplicates;
  const source = state.dupSource;
  const names = state.columns.map((c) => c.name);
  let sample = "";
  try {
    if (source.file && typeof source.file.slice === "function") {
      sample = await source.file.slice(0, P.SAMPLE_BYTES).text();
    }
  } catch (error) {
    sample = "";
  }
  const delimiter = source.delimiter === "none" ? "\u0001" : source.delimiter;
  const parsed = sample ? P.sampleColumns(sample, delimiter, names) : [];
  const columns = parsed.length ? parsed : names.map((name) => ({ name, values: [] }));
  const detected = D.detectColumns(columns);
  const keys = (state.profile && state.profile.key_analysis && state.profile.key_analysis.keys) || [];
  const keyColumn = keys[0] && keys[0].columns && keys[0].columns.length === 1 ? keys[0].columns[0] : null;
  const filled = state.columns.map((c) => ({ name: c.name, filled: (Number(c.completeness) || 0) / 100 }));
  const idChoice = D.suggestId(filled, detected.roles, keyColumn);
  return {
    columns: names, detected, idChoice, fileSize: source.file ? Number(source.file.size) || 0 : 0,
    settings: { id: idChoice.suggested || null, id2: null, roles: { ...detected.roles }, address_on: false,
      weak: false, shared: false },
  };
}

// Picks the view for the profile on screen. Never runs the check.
async function renderDuplicatePanel() {
  const P = window.OpenProfileDuplicatePanel;
  const parts = duplicateParts();
  const view = (state.dupView = (state.dupView || 0) + 1);
  state.duplicates = null;
  state.dupInfo = null;
  if (!P || !parts.panel) return;
  const profile = state.profile || {};
  if (profile.partial) {   // the check waits for the final result
    parts.panel.classList.add("hidden");
    return;
  }
  if (state.savedProfile && state.savedProfile.profile === state.profile) {
    parts.panel.classList.remove("hidden");
    P.renderSaved(document, parts, profile.duplicate_check || null);
    return;
  }
  if (isExcelType(state.fileType) && !profile.profiled_in_browser) {
    parts.panel.classList.remove("hidden");
    P.renderExcel(document, parts);
    return;
  }
  if (!profile.profiled_in_browser || !state.dupSource) {
    parts.panel.classList.add("hidden");
    return;
  }
  const info = await duplicateInfo();
  if (view !== state.dupView) return;   // another profile or a run started meanwhile
  state.dupInfo = info;
  parts.panel.classList.remove("hidden");
  P.renderStart(document, parts, info, info.settings, { run: startDuplicateCheck });
}

// The panel's "Find duplicates" and "Find duplicates again" buttons: the only way to start a check.
function startDuplicateCheck(settings) {
  return runDuplicateCheck(settings);
}

// Runs only from the "Find duplicates" button. A fresh engine reads the file
// again; the profile above is never changed except for the saved counts.
async function runDuplicateCheck(settings) {
  const P = OpenProfileDuplicatePanel;
  const parts = duplicateParts();
  const source = state.dupSource;
  const profile = state.profile;
  if (!source || !profile || state.dupRun) return;
  await cancelDrillRun();   // both use the one engine
  const view = (state.dupView = (state.dupView || 0) + 1);
  const info = state.dupInfo || (await duplicateInfo());
  state.dupInfo = info;
  const started = Date.now();
  let lastText = "Loading the engine";
  let steps = 0;
  let engine = null;
  let cancelRun;
  const cancelled = new Promise((resolve) => { cancelRun = resolve; });
  const run = { cancel: async () => {
    try {
      if (engine) await engine.cancel();
    } finally {
      cancelRun({ cancelled: true });
    }
  } };
  state.dupRun = run;
  parts.panel.classList.remove("hidden");
  const shown = P.renderRunning(document, parts, () => cancelDuplicateRun());
  const show = () => {
    shown.status.textContent = `${lastText} | ${Math.round((Date.now() - started) / 1000)} s`;
  };
  const timer = setInterval(show, 1000);
  const onStatus = (text) => {
    lastText = text;
    steps += 1;
    shown.progress.value = Math.min(steps, shown.progress.max);
    show();
  };
  show();
  const again = (message, next) => {
    if (view !== state.dupView || state.profile !== profile) return;
    P.renderStart(document, parts, info, next || settings, { run: startDuplicateCheck }, message);
  };
  try {
    engine = await loadDuplicateEngine();
    const outcome = await Promise.race([engine.findDuplicates(source.file, source.delimiter, settings, onStatus), cancelled]);
    if (outcome && outcome.cancelled) {
      again({ type: "", text: "Cancelled. The profile above is unchanged." });
      return;
    }
    if (state.profile !== profile) return;   // another file was profiled meanwhile
    state.duplicates = outcome;
    profile.duplicate_check = P.countsOnly(outcome);
    P.renderResult(document, parts, outcome, info, {
      run: startDuplicateCheck,
      download: (options) => downloadDuplicateSheet(outcome, options),
    });
  } catch (error) {
    again({ type: "error", text: P.failureMessage(error) });
  } finally {
    clearInterval(timer);
    if (state.dupRun === run) state.dupRun = null;
  }
}

// Stops a running check: the engine is closed; the next run starts a fresh one.
async function cancelDuplicateRun() {
  const run = state.dupRun;
  if (run) await run.cancel();
}

// The duplicates workbook (values from this browser only), deflated.
// options.includeMerged: also list the groups already under one ID.
async function downloadDuplicateSheet(result, options) {
  const stem = String(state.profileFileName || "Dataset").replace(/\.[^.]+$/, "").replace(/[^A-Za-z0-9_-]+/g, "_");
  const sheets = OpenProfileDuplicatePanel.duplicateSheets(result, state.profileFileName, new Date().toLocaleString(), options);
  const blob = new Blob([await OpenProfileXlsx.writeCompressed(sheets)], {
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${stem || "Dataset"}_duplicates.xlsx`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

// ---- Drill-down
// The values behind one count of one column. Computed only on a click, one
// scan per opened column, kept in memory for this profile only.
const drill = { cache: new Map(), button: null, view: 0, placed: false, values: null };

let loadDrillEngine = async () => {
  const [engine, dd] = await Promise.all([loadBrowserEngine(), import("/static/browser-drilldown.js")]);
  return { drillColumn: dd.drillColumn, showRows: dd.showRows, openValues: dd.openValues, cancel: engine.cancel };
};

function drillHost() {
  return document.getElementById("ddPanel");
}

// A count that opens the values behind it. Same text as the plain count.
function drillButton(text, spec) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "dd-count";
  button.textContent = text;
  button.setAttribute("aria-expanded", "false");
  button.setAttribute("aria-controls", "ddPanel");
  button.title = spec.rows ? "Show the rows behind this count" : "Show the values behind this count";
  if (spec.values) button.title = "Show all values of this column";
  if (spec.rows) button.dataset.ddRows = "1";
  if (spec.values) button.dataset.ddValues = "1";
  button.dataset.ddItems = spec.items;
  button.dataset.ddLabel = spec.label || "";
  button.dataset.ddExpected = String(spec.count);
  button.addEventListener("click", () => openDrill(button));
  return button;
}

// Put the count into target: a button when there is something to show.
function drillValue(target, text, spec) {
  target.replaceChildren();
  if (spec && Number(spec.count) > 0) target.appendChild(drillButton(text, spec));
  else target.textContent = text;
}

function selectedDrillColumn() {
  return state.columns.find((column) => column.name === state.selectedColumnName) || null;
}

function drillView(button, column, extra) {
  const view = { label: `${button.dataset.ddLabel} - ${column.name}`, ...extra };
  if (!view.label) view.label = `${button.dataset.ddLabel} - ${column.name}`;
  return view;
}

function showDrillResult(button, column, result) {
  const ids = button.dataset.ddItems.split(" ").filter(Boolean);
  const expected = Number(button.dataset.ddExpected);
  const item = OpenProfileDrillPanel.combine(result, ids);
  const back = () => {
    drill.view += 1;
    showDrillResult(button, column, result);
  };
  const rows = (value) => {
    const target = value
      ? { value: value.value, basis: OpenProfileRules.drillValueBasis(ids[0]) }
      : ids.length === 1 ? { item: ids[0] } : { items: ids };
    openRows(button, column, target, value ? value.count : item.count, back);
  };
  OpenProfileDrillPanel.render(document, drillHost(), drillView(button, column, {
    kind: "result",
    item,
    expected: Number.isFinite(expected) ? expected : null,
    rows: result.rows,
    profileRows: state.profile ? state.profile.total_rows : undefined,
    filename: state.file ? state.file.name : "",
  }), { close: closeDrill, rows });
}

function openDrill(button) {
  const column = selectedDrillColumn();
  const host = drillHost();
  if (!column || !host) return;
  if (drill.button && drill.button !== button) drill.button.setAttribute("aria-expanded", "false");
  drill.button = button;
  button.setAttribute("aria-expanded", "true");
  const row = button.closest(".check-row, .top-value-row, .detail-card");
  if (row) {
    row.after(host);
    drill.placed = true;
  }
  const show = (kind, extra = {}) => {
    drill.view += 1;
    OpenProfileDrillPanel.render(document, host, drillView(button, column, { kind, ...extra }), {
      close: closeDrill,
      send: () => runDrill(button, column),
    });
  };
  if (button.dataset.ddValues) return openAllValues(button, column);
  closeValues();
  if (button.dataset.ddRows) {
    return openRows(button, column, { item: button.dataset.ddItems }, Number(button.dataset.ddExpected), null);
  }
  const profile = state.profile;
  if (state.savedProfile && state.savedProfile.profile === profile) return show("saved");
  if (drill.cache.has(column.name)) {
    drill.view += 1;
    return showDrillResult(button, column, drill.cache.get(column.name));
  }
  if (profiledOnServer()) {
    if (!state.file) return show("excel-missing");
    return show("excel", { filename: state.file.name, size: state.file.size });
  }
  if (!state.dupSource) return show("no-file");
  if (state.dupRun) return show("busy");
  if (state.browserProfiling) {
    return show("busy", { message: "A file is being profiled. Wait for it to finish, then try again." });
  }
  return runDrill(button, column);
}

// Run one piece of drill-down work in the panel: progress, elapsed time and
// Cancel. task: { rows (true for Show rows), status, work(onStatus, run), done(outcome) }.
// work sets run.engine or run.controller so Cancel can stop it.
async function runInPanel(button, column, task) {
  await cancelDrillRun();
  const host = drillHost();
  const profile = state.profile;
  const view = (drill.view += 1);
  const started = Date.now();
  let lastText = task.status;
  let cancelRun;
  const cancelled = new Promise((resolve) => { cancelRun = resolve; });
  const run = { engine: null, controller: null, cancel: async () => {
    try {
      if (run.controller) run.controller.abort();
      if (run.engine) await run.engine.cancel();
    } finally {
      cancelRun({ cancelled: true });
    }
  } };
  state.drillRun = run;
  const shown = OpenProfileDrillPanel.render(document, host,
    drillView(button, column, { kind: "running", rows: task.rows, all: task.all, status: lastText, label: task.label }),
    { cancel: () => cancelDrillRun() });
  const tick = () => {
    if (view === drill.view) shown.status.textContent = `${lastText} | ${Math.round((Date.now() - started) / 1000)} s`;
  };
  const timer = setInterval(tick, 1000);
  const onStatus = (text) => { lastText = text; tick(); };
  const current = () => view === drill.view && state.profile === profile;
  try {
    const outcome = await Promise.race([task.work(onStatus, run), cancelled]);
    if (outcome && outcome.cancelled) {
      if (current()) {
        OpenProfileDrillPanel.render(document, host,
          drillView(button, column, { kind: "cancelled", label: task.label }), { close: closeDrill, back: task.back });
      }
      return;
    }
    if (state.profile !== profile) return;   // another file was profiled meanwhile
    task.done(outcome, view === drill.view);
  } catch (error) {
    if (current()) {
      OpenProfileDrillPanel.render(document, host, drillView(button, column, {
        kind: "error", rows: task.rows, label: task.label, message: (error && error.message) || String(error),
      }), { close: closeDrill, back: task.back });
    }
  } finally {
    clearInterval(timer);
    if (state.drillRun === run) state.drillRun = null;
  }
}

function excelForm(column) {
  const body = new FormData();
  body.append("file", state.file, state.file.name);
  body.append("sheet_name", state.excelSheet || "");
  body.append("column", column.name);
  return body;
}

function excelRequest(path, body, run) {
  run.controller = typeof AbortController === "function" ? new AbortController() : null;
  return apiRequest(path, { method: "POST", body, signal: run.controller ? run.controller.signal : undefined });
}

function profiledOnServer() {
  const profile = state.profile;
  return isExcelType(state.fileType) && profile && !profile.profiled_in_browser;
}

function runDrill(button, column) {
  const excel = profiledOnServer();
  return runInPanel(button, column, {
    status: excel ? "Sending the workbook" : "Loading the engine",
    work: async (onStatus, run) => {
      if (excel) return excelRequest("/excel/drilldown", excelForm(column), run).then((data) => data.drilldown);
      run.engine = await loadDrillEngine();
      const source = state.dupSource;
      return run.engine.drillColumn(source.file, source.delimiter, column.raw, onStatus);
    },
    done: (outcome, shown) => {
      drill.cache.set(column.name, outcome);
      if (shown) showDrillResult(button, column, outcome);
    },
  });
}

// Show rows: up to DRILL_ROWS_LIMIT rows behind a count or a value, read
// again on each click and shown only (never cached, stored or saved).
// target: { item } | { items } | { value, basis }; total: rows behind it when profiled.
function rowsLabel(button, column, target) {
  if (target.value === undefined) return undefined;
  return `${button.dataset.ddLabel}: ${OpenProfileDisplay.showSpaces(target.value).text} - ${column.name}`;
}

function openRows(button, column, target, total, back) {
  const label = rowsLabel(button, column, target);
  const show = (kind, extra = {}) => {
    drill.view += 1;
    OpenProfileDrillPanel.render(document, drillHost(), drillView(button, column, { kind, rows: true, label, ...extra }), {
      close: closeDrill,
      back,
      send: () => runRows(button, column, target, total, back),
    });
  };
  const profile = state.profile;
  if (state.savedProfile && state.savedProfile.profile === profile) return show("saved");
  if (profiledOnServer()) {
    if (!state.file) return show("excel-missing");
    return show("excel-rows", { filename: state.file.name, size: state.file.size });
  }
  if (!state.dupSource) return show("no-file");
  if (state.dupRun) return show("busy");
  if (state.browserProfiling) {
    return show("busy", { message: "A file is being profiled. Wait for it to finish, then try again." });
  }
  return runRows(button, column, target, total, back);
}

function runRows(button, column, target, total, back) {
  const excel = profiledOnServer();
  const label = rowsLabel(button, column, target);
  return runInPanel(button, column, {
    rows: true,
    label,
    back,
    status: excel ? "Sending the workbook" : "Loading the engine",
    work: async (onStatus, run) => {
      if (excel) {
        const body = excelForm(column);
        if (target.value !== undefined) {
          body.append("value", target.value);
          body.append("basis", target.basis);
        } else {
          (target.items || [target.item]).forEach((id) => body.append("item", id));
        }
        return excelRequest("/excel/rows", body, run).then((data) => data.rows);
      }
      run.engine = await loadDrillEngine();
      const source = state.dupSource;
      const options = { totalRows: state.profile.total_rows };
      const other = OpenProfileRules.partnerColumn(target.item);
      if (other !== null) options.partner = state.columns.find((c) => c.name === other)?.raw;
      return run.engine.showRows(source.file, source.delimiter, column.raw, target, onStatus, options);
    },
    done: (outcome, shown) => {
      if (!shown) return;
      OpenProfileDrillPanel.render(document, drillHost(),
        drillView(button, column, { kind: "rows", label, result: outcome, total }), { close: closeDrill, back });
    },
  });
}

// All values (CSV in the browser only): every distinct value of the column,
// listed from a table kept in the engine while the panel shows them. The
// table is dropped when the panel closes or another count opens; Show rows
// and Cancel restart the engine, and the next query reads the file again.
const FIRST_VALUES_QUERY = { basis: "stored", search: "", sort: "most", once: false, offset: 0 };

function openAllValues(button, column) {
  closeValues();
  const show = (kind, extra = {}) => {
    drill.view += 1;
    OpenProfileDrillPanel.render(document, drillHost(), drillView(button, column, { kind, all: true, ...extra }),
      { close: closeDrill });
  };
  const profile = state.profile;
  if (state.savedProfile && state.savedProfile.profile === profile) return show("saved");
  if (profiledOnServer()) return show("values-excel");
  if (!state.dupSource) return show("no-file");
  if (state.dupRun) return show("busy");
  if (state.browserProfiling) {
    return show("busy", { message: "A file is being profiled. Wait for it to finish, then try again." });
  }
  drill.values = { column: column.name, handle: null, query: { ...FIRST_VALUES_QUERY }, group: "", page: null, groups: null };
  return valuesQuery(button, column, drill.values.query);
}

function valuesQuery(button, column, query) {
  const values = drill.values;
  if (!values) return undefined;
  return runInPanel(button, column, {
    all: true,
    status: "Loading the engine",
    work: async (onStatus, run) => {
      run.engine = await loadDrillEngine();
      if (!values.handle || !values.handle.alive()) {
        const source = state.dupSource;
        values.handle = await run.engine.openValues(source.file, source.delimiter, column.raw, onStatus,
          { totalRows: state.profile.total_rows });
      }
      onStatus("Listing the values");
      const page = await values.handle.page(query);
      const groups = values.group
        ? await values.handle.groups(page.values.map((v) => v.key), query.basis, values.group)
        : null;
      return { page, groups };
    },
    done: (outcome, shown) => {
      if (drill.values !== values) return;
      values.query = query;
      values.page = outcome.page;
      values.groups = outcome.groups;
      if (shown) showValues(button, column);
    },
  });
}

function showValues(button, column) {
  const values = drill.values;
  const back = () => valuesQuery(button, column, values.query);
  back.label = "Back to all values";
  drill.view += 1;
  OpenProfileDrillPanel.render(document, drillHost(), drillView(button, column, {
    kind: "values",
    page: values.page,
    query: values.query,
    group: values.group,
    groups: values.groups,
    columns: state.columns.map((c) => c.name).filter((name) => name !== column.name),
    totalRows: state.profile ? state.profile.total_rows : 0,
  }), {
    close: closeDrill,
    query: (q) => valuesQuery(button, column, q),
    group: (name) => {
      values.group = name;
      return valuesQuery(button, column, values.query);
    },
    rows: (entry) => openRows(button, column, { value: entry.key, basis: values.query.basis }, entry.count, back),
  });
}

function closeValues() {
  const values = drill.values;
  drill.values = null;
  if (values && values.handle) values.handle.close().catch(() => {});
}

async function cancelDrillRun() {
  const run = state.drillRun;
  if (run) await run.cancel();
}

function closeDrill() {
  drill.view += 1;
  cancelDrillRun();
  closeValues();
  const host = drillHost();
  if (drill.button) {
    drill.button.setAttribute("aria-expanded", "false");
    drill.button = null;
  }
  if (!host) return;
  host.replaceChildren();
  host.classList.add("hidden");
  if (drill.placed) {
    el.detailsContent.appendChild(host);
    drill.placed = false;
  }
}
// ---- End of drill-down

// ------------------------------------------------------------
// Reset workspace
// ------------------------------------------------------------

function resetWorkspace() {
  state.file = null;
  state.fileType = null;
  state.profileInBrowser = false;
  state.excelSourceId = null;
  state.excelFilename = null;
  state.excelSheet = null;
  state.profile = null;
  state.savedProfile = null;
  state.savedProfileFile = null;
  rememberDuplicateSource(null);
  clearComparison();
  closeExportPanel();
  toggleExportMenu(false);
  state.columns = [];

  el.fileInput.value = "";
  el.fileLabel.textContent = "No file selected";
  el.detectButton.disabled = true;

  el.excelPanel.classList.add("hidden");
  el.resultsPanel.classList.add("hidden");

  el.columnSearch.value = "";
  el.typeFilter.value = "all";
  el.columnSort.value = "name";

  showMessage(el.uploadMessage, "Choose a file to start profiling.");
  showMessage(el.excelMessage, "");
  showMessage(el.resultsMessage, "");

  applyPageCopy(state.view);
  showUpload();
}

// ------------------------------------------------------------
// Event handlers
// ------------------------------------------------------------

document.addEventListener("DOMContentLoaded", () => {
  // Keep the user's theme choice across refreshes. Fall back to light mode.
  const themeToggle = document.getElementById("themeToggle");
  const themeIcon = themeToggle?.querySelector(".theme-toggle-icon");
  const themeLabel = themeToggle?.querySelector(".theme-toggle-label");
  const themeMeta = document.querySelector('meta[name="theme-color"]');

  function applyTheme(theme) {
    const isDark = theme === "dark";
    document.documentElement.dataset.theme = isDark ? "dark" : "light";
    if (themeIcon) themeIcon.textContent = isDark ? "☀" : "☾";
    if (themeLabel) themeLabel.textContent = isDark ? "Light mode" : "Dark mode";
    if (themeToggle) {
      const label = isDark ? "Switch to light theme" : "Switch to dark theme";
      themeToggle.setAttribute("aria-label", label);
      themeToggle.setAttribute("title", label);
    }
    if (themeMeta) themeMeta.setAttribute("content", isDark ? "#11131b" : "#f6f7fb");
  }

  let savedTheme = "light";
  try {
    savedTheme = localStorage.getItem("openprofile-theme") || "light";
  } catch {
    // Storage may be unavailable in restricted browser contexts.
  }
  applyTheme(savedTheme === "dark" ? "dark" : "light");

  themeToggle?.addEventListener("click", () => {
    const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    applyTheme(nextTheme);
    try {
      localStorage.setItem("openprofile-theme", nextTheme);
    } catch {
      // Theme still works for this page even if persistence is unavailable.
    }
  });

  document.querySelectorAll(".nav-item").forEach(button => {
    button.addEventListener("click", () => navigateTo(button.dataset.view));
  });

  if (window.OpenProfilePairReview) {
    let storage = null;
    try {
      storage = window.localStorage;
    } catch {
      // Blocked storage: the label layout is not remembered.
    }
    pairReview = window.OpenProfilePairReview.mount({
      document,
      window,
      root: $("pairReviewView"),
      reader: window.OpenProfilePairFile,
      rules: window.OpenProfilePairRules,
      profiles: window.OpenProfilePairProfile,
      thresholds: window.OpenProfilePairThresholds,
      suggest: window.OpenProfilePairSuggest,
      report: window.OpenProfilePairReport,
      xlsx: window.OpenProfileXlsx,
      csv: window.OpenProfileCsv,
      storage,
      isActive: () => state.view === "pair-review" && $("loginScreen").classList.contains("hidden"),
      toggleTheme: () => themeToggle.click(),
    });
  }

  $("headerUploadButton").addEventListener("click", showUpload);
  $("newFileButton").addEventListener("click", resetWorkspace);
  bindExportMenu();
  $("openSavedInput").addEventListener("change", openSavedProfile);
  $("compareButton").addEventListener("click", () => $("compareInput").click());
  $("compareInput").addEventListener("change", compareWithSaved);
  $("clearComparisonButton").addEventListener("click", () => {
    clearComparison();
    renderColumnTable();
    refreshSelectedColumn();
    showMessage(el.resultsMessage, "Comparison cleared.");
  });
  document.querySelectorAll('input[name="changesFilter"]').forEach((radio) => {
    radio.addEventListener("change", renderComparison);
  });
  RESULT_TABS.forEach((name) => {
    $(`tab-${name}`).addEventListener("click", () => showTab(name));
    $(`tab-${name}`).addEventListener("keydown", onTabKey);
  });
  $("issuesShowAll").addEventListener("click", showAllIssues);
  $("backToColumns").addEventListener("click", () => {
    document.querySelector(".content-grid").classList.remove("inspecting");
  });
  setupPaneDivider();
  makeColumnsResizable($("columnsTable").closest("table"));
  $("expandInspector").addEventListener("click", () => {
    setInspectorExpanded(!document.querySelector(".content-grid").classList.contains("inspector-expanded"));
  });
  $("closeColumnDetails").addEventListener("click", () => {
    setInspectorExpanded(false);
    clearColumnDetails();
    if (isStackedLayout()) {
      $("explorerSection").scrollIntoView({ behavior: "smooth", block: "start" });
    }
  });

  el.fileInput.addEventListener("change", event => {
    setFile(event.target.files?.[0]);
  });

  el.detectButton.addEventListener("click", analyzeSelectedFile);

  el.excelProfileButton.addEventListener("click", profileExcel);

  el.columnSearch.addEventListener("input", renderColumnTable);
  el.typeFilter.addEventListener("change", renderColumnTable);
  el.columnSort.addEventListener("change", renderColumnTable);

  ["dragenter", "dragover"].forEach(type => {
    el.dropzone.addEventListener(type, event => {
      event.preventDefault();
      el.dropzone.classList.add("drag-over");
    });
  });

  ["dragleave", "drop"].forEach(type => {
    el.dropzone.addEventListener(type, event => {
      event.preventDefault();
      el.dropzone.classList.remove("drag-over");
    });
  });

  el.dropzone.addEventListener("drop", event => {
    const file = event.dataTransfer?.files?.[0];
    if (file) setFile(file);
  });

  el.detectButton.disabled = true;
  showMessage(
    el.uploadMessage,
    "Choose a CSV, TXT, XLSX, or XLS file to begin."
  );

  loadUploadLimits();
});
