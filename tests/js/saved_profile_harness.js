// Runs the real page scripts against a small fake DOM: opens a saved profile
// the way "Open saved profile" does, shows every column in the inspector,
// exports to Excel, and reports errors and every text the page showed.
//
// node saved_profile_harness.js <static dir>
//   stdin: {"text": <file text>, "name": <file name>, "steps": ["open", "inspect", "export"],
//           "fresh": true to show input.text as a profile just run instead of opening a saved file}
//   or stdin: {"script": <body of an async function run in the page>} -> stdout: {"value": ..., "errors": [...]}
// Downloads (a link clicked with a download name) are kept in __downloads: {name, type, parts}.
// stdout: {"messages": {...}, "errors": [...], "texts": [...], "cells": [...],
//          "inspected": {column: {card id: text}}, "not_compared": [...] (with the "compare" step)}
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const staticDir = process.argv[2];
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const errors = [];

function classList() {
  const set = new Set();
  return {
    add: (...names) => names.forEach((n) => set.add(n)),
    remove: (...names) => names.forEach((n) => set.delete(n)),
    toggle(name, force) {
      const on = force === undefined ? !set.has(name) : Boolean(force);
      if (on) set.add(name); else set.delete(name);
      return on;
    },
    contains: (name) => set.has(name),
    get value() { return [...set].join(" "); },
  };
}

function makeNode(tag, id) {
  const node = {
    tagName: String(tag || "div").toUpperCase(),
    id: id || "",
    children: [],
    ownText: "",
    style: { setProperty() {}, removeProperty() {} },
    dataset: {},
    classList: classList(),
    value: "",
    checked: false,
    open: false,
    hidden: false,
    disabled: false,
    title: "",
    files: null,
    offsetWidth: 0,
    clientWidth: 0,
    parentNode: null,
    get textContent() { return node.ownText + node.children.map((c) => c.textContent).join(""); },
    set textContent(text) { node.ownText = String(text); node.children = []; },
    get innerHTML() { return node.textContent; },
    set innerHTML(text) { node.ownText = String(text).replace(/<[^>]*>/g, ""); node.children = []; },
    get className() { return node.classList.value; },
    set className(text) {
      node.classList = classList();
      String(text).split(/\s+/).filter(Boolean).forEach((n) => node.classList.add(n));
    },
    append(...items) {
      for (const item of items) {
        if (item === null || item === undefined) continue;
        const child = typeof item === "object" ? item : textNode(item);
        child.parentNode = node;
        node.children.push(child);
      }
    },
    prepend(...items) { node.append(...items); },
    appendChild(child) { node.append(child); return child; },
    replaceChildren(...items) { node.children = []; node.ownText = ""; node.append(...items); },
    remove() {},
    before() {},
    after() {},
    insertAdjacentElement() {},
    setAttribute(name, val) { node[name] = val; },
    getAttribute(name) { return node[name] === undefined ? null : node[name]; },
    removeAttribute() {},
    toggleAttribute() {},
    // Listeners are kept for the tests (a "fire" helper runs them); nothing fires them here.
    addEventListener(event, fn) { (node._on[event] = node._on[event] || []).push(fn); },
    removeEventListener() {},
    dispatchEvent() { return true; },
    _on: {},
    focus() { document.activeElement = node; },
    blur() {},
    click() {
      if (node.tagName === "A" && node.download) {
        const blob = blobs.get(node.href) || {};
        downloads.push({ name: node.download, type: blob.type || "", parts: blob.parts || [] });
      }
    },
    scrollIntoView() {},
    scrollTo() {},
    select() {},
    closest() { return null; },
    contains() { return false; },
    matches() { return false; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    getBoundingClientRect() { return { left: 0, top: 0, width: 0, height: 0, right: 0, bottom: 0 }; },
    setPointerCapture() {},
    releasePointerCapture() {},
    // Tables
    get rows() { return node.children; },
    get cells() { return node.children; },
    createTHead() { const n = makeNode("thead"); node.append(n); return n; },
    createTBody() { const n = makeNode("tbody"); node.append(n); return n; },
    insertRow() { const n = makeNode("tr"); node.append(n); return n; },
    insertCell() { const n = makeNode("td"); node.append(n); return n; },
  };
  return node;
}

function textNode(text) {
  return { textContent: String(text), children: [], parentNode: null, nodeType: 3 };
}

const byId = new Map();
const blobs = new Map();
const downloads = [];
const document = {
  readyState: "loading",
  body: makeNode("body"),
  documentElement: makeNode("html"),
  getElementById(id) {
    if (!byId.has(id)) byId.set(id, makeNode("div", id));
    return byId.get(id);
  },
  createElement: (tag) => makeNode(tag),
  createTextNode: (text) => textNode(text),
  createDocumentFragment: () => makeNode("fragment"),
  querySelector() { return makeNode("div"); },
  querySelectorAll() { return []; },
  addEventListener() {},
  removeEventListener() {},
};

const storage = new Map();
const cells = [];
const context = {
  console: { log() {}, info() {}, debug() {}, warn() {}, error: (...a) => errors.push(a.map(String).join(" ")) },
  document,
  navigator: { userAgent: "node" },
  location: { href: "http://localhost/", origin: "http://localhost", search: "", hash: "" },
  localStorage: {
    getItem: (k) => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: (k) => storage.delete(k),
  },
  matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
  fetch: () => Promise.reject(new Error("no network in the harness")),
  // Timers do not keep Node running (the export revokes its link after 10 s).
  setTimeout: (fn, ms, ...args) => { const t = setTimeout(fn, ms, ...args); t.unref(); return t; },
  setInterval: (fn, ms, ...args) => { const t = setInterval(fn, ms, ...args); t.unref(); return t; },
  clearInterval: (t) => clearInterval(t),
  clearTimeout, requestAnimationFrame: (f) => f(), getComputedStyle: () => ({ getPropertyValue: () => "" }),
  URL: { createObjectURL: (blob) => { const url = `blob:${blobs.size}`; blobs.set(url, blob); return url; }, revokeObjectURL() {} },
  Blob: class { constructor(parts, options) { this.parts = parts; this.type = (options && options.type) || ""; } },
  __downloads: downloads,
  TextEncoder, TextDecoder, Intl, Date, Math, JSON, Promise, Map, Set, Array, Object, String, Number,
  innerWidth: 1280,
  innerHeight: 800,
  addEventListener() {},
  removeEventListener() {},
};
context.window = context;
context.self = context;
context.globalThis = context;
vm.createContext(context);

for (const file of ["value-display.js", "xlsx-writer.js", "profile-export.js", "lab/profile-rules.js",
  "profile-store.js", "profile-compare.js", "duplicate-rules.js", "duplicate-panel.js", "drilldown-panel.js", "profile-issues.js", "profile-csv.js", "app.js"]) {
  vm.runInContext(fs.readFileSync(path.join(staticDir, file), "utf8"), context, { filename: file });
}

// Capture the workbook instead of downloading it.
vm.runInContext("OpenProfileXlsx.write = (sheets) => { __sheets.push(sheets); };", Object.assign(context, { __sheets: [] }));

function walk(node, out) {
  if (!node) return;
  if (node.ownText) out.push(node.ownText);
  if (node.nodeType === 3 && node.textContent) out.push(node.textContent);
  if (node.title) out.push(node.title);
  for (const child of node.children || []) walk(child, out);
}

// Inspector cards whose text is captured per column (only while their section is shown).
const INSPECTOR_CARDS = [
  ["dateSection", ["dateMin", "dateMax", "dateFormat", "dateChecks"]],
  ["textQualitySection", ["textQualityList"]],
  ["numericStatsSection", ["numericMin", "numericMax", "numericMean", "numericMedian", "numericStddev",
    "numericQ1", "numericQ3", "numericIqr", "numericOutlierCount", "numericInvalidCount"]],
];

(async () => {
  const run = (code) => {
    try {
      return vm.runInContext(code, context);
    } catch (error) {
      errors.push(`${code.slice(0, 40)}: ${error && error.stack ? error.stack.split("\n").slice(0, 3).join(" | ") : error}`);
      return undefined;
    }
  };
  // Script mode: run input.script (the body of an async function) in the page and
  // report what it returns, with the errors. Nothing is opened.
  if (input.script) {
    let value = null;
    try {
      value = await vm.runInContext(`(async () => {\n${input.script}\n})()`, context);
    } catch (error) {
      errors.push(`script: ${error && error.stack ? error.stack.split("\n").slice(0, 3).join(" | ") : error}`);
    }
    process.stdout.write(JSON.stringify({ value: value === undefined ? null : value, errors }));
    return;
  }
  context.__file = { name: input.name, text: async () => input.text };
  try {
    if (input.fresh) {
      // A profile just run: input.text is the profile itself, shown as the app shows a finished run.
      context.__fresh = JSON.parse(input.text);
      vm.runInContext("state.savedProfile = null; renderResults(__fresh, " + JSON.stringify(input.name) + ")", context);
    } else {
      await vm.runInContext("openSavedProfile({ target: { files: [__file], value: '' } })", context);
    }
  } catch (error) {
    errors.push(`open: ${error.stack || error}`);
  }
  const steps = input.steps || ["open", "inspect", "export"];
  const opened = run("Boolean(state.profile)");
  // What the inspector shows for each column, captured right after it is opened.
  const inspected = {};
  if (opened && steps.includes("inspect")) {
    const count = run("state.columns.length") || 0;
    for (let i = 0; i < count; i += 1) {
      run(`showColumnDetails(state.columns[${i}])`);
      const shown = {};
      for (const [section, ids] of INSPECTOR_CARDS) {
        const node = byId.get(section);
        if (!node || node.classList.contains("hidden")) continue;
        for (const id of ids) {
          if (!byId.has(id)) continue;
          const texts = [];
          walk(byId.get(id), texts);
          shown[id] = texts.join(" | ");
        }
      }
      inspected[run(`state.columns[${i}].name`)] = shown;
    }
  }
  // Compare the opened profile with a saved baseline (input.baseline: its JSON text).
  let notCompared = null;
  if (opened && steps.includes("compare")) {
    context.__baseline = { name: "baseline.json", text: async () => input.baseline };
    try {
      await vm.runInContext("compareWithSaved({ target: { files: [__baseline], value: '' } })", context);
    } catch (error) {
      errors.push(`compare: ${error.stack || error}`);
    }
    notCompared = run("JSON.stringify(state.comparison ? state.comparison.result.not_compared : null)");
    notCompared = notCompared ? JSON.parse(notCompared) : null;
  }
  // Excel export with the opened profile's own values choice (Counts only stays Counts only).
  if (opened && steps.includes("export")) {
    run("exportProfile('xlsx', state.savedProfile && state.savedProfile.values_policy.mode === 'counts_only' ? 'counts_only' : 'include_values')");
  }
  for (const sheets of context.__sheets) {
    for (const sheet of sheets) {
      for (const row of sheet.rows || []) {
        for (const cell of row || []) {
          if (cell === null || cell === undefined) continue;
          cells.push(typeof cell === "object" ? String(cell.value) : String(cell));
        }
      }
    }
  }
  const texts = [];
  for (const node of byId.values()) walk(node, texts);
  const message = (id) => (byId.has(id) ? { text: byId.get(id).textContent, cls: byId.get(id).className } : null);
  // The active dataset header: badges, the line under the file name, the save button, the compare strip.
  const shown = (id) => (byId.has(id) ? {
    text: byId.get(id).textContent, title: byId.get(id).title, hidden: byId.get(id).classList.contains("hidden"),
    cls: byId.get(id).className,
  } : null);
  const header = {
    complete: shown("profileCompleteTag"), saved: shown("savedProfileTag"), origin: shown("datasetOrigin"),
    meta: shown("datasetMeta"), filename: shown("resultFilename"), export: (document.getElementById("exportButton"), shown("exportButton")),
    compare: shown("compareButton"), strip: shown("changesStrip"),
  };
  process.stdout.write(JSON.stringify({
    opened: Boolean(opened),
    header,
    messages: { open: message("openSavedMessage"), results: message("resultsMessage") },
    errors,
    texts,
    cells,
    inspected,
    not_compared: notCompared,
    sheets: context.__sheets.length,
  }));
})();
