// A small page for the Sample Pair Manager screen (tests/test_pair_review.py). Usage:
//   node pair_review_page.js <static dir> <pair file>     with {"script": "..."} on stdin
// The script runs with the helpers below and returns a value, printed as JSON.
// Unlike saved_profile_harness.js, events here are delivered: to the element, its parents and the document.
"use strict";
const fs = require("fs");
const path = require("path");

const [staticDir, pairFile] = process.argv.slice(2);
const load = (name) => require(path.resolve(staticDir, name));
const reader = load("pair-file.js"), rules = load("pair-rules.js"), review = load("pair-review.js");
const thresholds = load("pair-thresholds.js"), suggest = load("pair-suggest.js"), reports = load("pair-report.js");
const fieldTypes = load("pair-fields.js"), profiles = load("pair-profile.js"), xlsx = load("xlsx-writer.js"), csv = load("profile-csv.js");

class Node {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.childNodes = [];
    this.parentNode = null;
    this.attributes = {};
    this.listeners = {};
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
    this.open = false;
    this.names = new Set();
    this.style = {};
    this.classList = {
      add: (n) => this.names.add(n), remove: (n) => this.names.delete(n), contains: (n) => this.names.has(n),
      toggle: (n, on) => (on === undefined ? !this.names.has(n) : on ? this.names.add(n) : this.names.delete(n))
    };
  }
  get type() { return this.attributes.type || (this.tagName === "INPUT" ? "text" : ""); }
  get className() { return [...this.names].join(" "); }
  set className(text) { this.names = new Set(text.split(/\s+/).filter(Boolean)); }
  get children() { return this.childNodes.filter((n) => n instanceof Node); }
  get textContent() { return this.childNodes.map((n) => (n instanceof Node ? n.textContent : n)).join(""); }
  set textContent(text) { this.replaceChildren(String(text)); }
  set innerHTML(text) { throw new Error("innerHTML must not be used: customer values are shown as text"); }
  get isConnected() { let n = this; while (n.parentNode) n = n.parentNode; return n === document.body; }
  append(...items) {
    for (const item of items) {
      if (item instanceof Node) {
        if (item.parentNode) item.parentNode.childNodes = item.parentNode.childNodes.filter((n) => n !== item);
        item.parentNode = this;
      }
      this.childNodes.push(item instanceof Node ? item : String(item));
    }
  }
  replaceChildren(...items) {
    for (const child of this.children) child.parentNode = null;
    this.childNodes = [];
    this.append(...items);
    if (document.active && !document.active.isConnected) document.active = null;   // as a browser does
  }
  remove() { this.parentNode.childNodes = this.parentNode.childNodes.filter((n) => n !== this); this.parentNode = null; }
  setAttribute(name, value) {
    this.attributes[name] = String(value);
    if (name === "id") this.id = String(value);
    if (name === "class") this.className = String(value);
  }
  getAttribute(name) { return name in this.attributes ? this.attributes[name] : null; }
  removeAttribute(name) { delete this.attributes[name]; }
  addEventListener(event, run) { (this.listeners[event] = this.listeners[event] || []).push(run); }
  focus() { if (this.isConnected && !this.disabled) document.active = this; }
  scrollIntoView() {}
  setPointerCapture() {}
  getBoundingClientRect() { return { left: 0, top: 0, width: 0, height: 0 }; }   // nothing is laid out here
  click() { fire(this, "click"); if (this.getAttribute("download")) downloads.push([this.getAttribute("download"), blobs.get(this.getAttribute("href"))]); }
  showModal() { this.open = true; this.before = document.activeElement; }
  // As in a browser: with nothing to return to, the focus still reads as inside the closed dialog.
  contains(node) { let n = node; while (n && n !== this) n = n.parentNode; return Boolean(n); }
  close() {
    this.open = false;
    if (this.before.isConnected && this.before !== document.body) document.active = this.before;
    fire(this, "close");
  }
}

const document = {
  body: new Node("body"), active: null, listeners: {},
  get activeElement() { return this.active || this.body; },
  createElement: (tag) => new Node(tag),
  createElementNS: (space, tag) => new Node(tag),
  addEventListener: Node.prototype.addEventListener
};
// What the page downloaded: [name, bytes].
const downloads = [], blobs = new Map();
const windowListeners = {
  listeners: {}, addEventListener: Node.prototype.addEventListener,
  Blob: class { constructor(parts) { this.bytes = parts[0]; } },
  URL: { createObjectURL: (blob) => { blobs.set(`blob:${blobs.size}`, blob.bytes); return `blob:${blobs.size - 1}`; }, revokeObjectURL() {} }
};

function fire(node, name, more) {
  const event = { type: name, target: node, defaultPrevented: false, preventDefault() { event.defaultPrevented = true; }, ...more };
  for (let n = node; n; n = n.parentNode) for (const run of n.listeners[name] || []) run(event);
  if (node !== document && node !== windowListeners) for (const run of document.listeners[name] || []) run(event);
  return event;
}

const root = new Node("section");
document.body.append(root);
const stored = new Map();
const storage = { getItem: (k) => (stored.has(k) ? stored.get(k) : null), setItem: (k, v) => stored.set(k, v) };

// ---- helpers for the scripts
const all = (test, from = root) => from.children.flatMap((c) => [...(test(c) ? [c] : []), ...all(test, c)]);
const css = (name, from) => all((n) => n.names.has(name), from);
const one = (list) => { if (list.length !== 1) throw new Error(`expected one element, found ${list.length}`); return list[0]; };
const button = (text, from) => one(all((n) => n.tagName === "BUTTON" && (n.textContent === text || n.getAttribute("aria-label") === text), from));
const click = (node) => { if (node.disabled) throw new Error("disabled: " + node.textContent); node.focus(); return fire(node, "click"); };
const press = (key, more) => fire(document.active || document.body, "keydown", { key, ...more });
const change = (node, value) => { node.value = value; return fire(node, "change"); };
const type = (node, value) => { node.focus(); node.value = value; return fire(node, "input"); };
const field = (label) => one(all((n) => n.getAttribute("aria-label") === label));
const labelled = (text) => one(all((n) => n.tagName === "LABEL" && n.textContent.trim().startsWith(text))).children[0];
const title = () => css("pr-card").map((c) => all((n) => n.tagName === "H2", c)[0].childNodes[0])[0];
const message = () => one(css("pr-message")).childNodes.map((n) => n.textContent).join("|");
const rowLabels = () => css("pr-row").slice(1).map((r) => r.children[0].childNodes[0]);
const bytes = () => new Uint8Array(fs.readFileSync(pairFile));
const fileOf = (name = "batch.xls", data = bytes()) => ({ name, arrayBuffer: async () => data });
const failure = (name) => Object.assign(new Error(name), { name });
// A file on the disk with a handle, as Edge and Chrome give it. The tests set the fields that act out a problem.
const onDisk = (name = "batch.xls", data = bytes()) => {
  const file = {
    kind: "file", name, data, permission: "prompt", answer: "granted", asked: 0, writes: 0,
    readError: "", openError: "", closeError: "", spoil: false, afterWrite: null,
    async getFile() { if (file.readError) throw failure(file.readError); return fileOf(name, file.data); },
    async queryPermission({ mode }) { return mode === "readwrite" ? file.permission : "granted"; },
    async requestPermission() { file.asked += 1; file.permission = file.answer; return file.answer; },
    async createWritable() {
      if (file.permission !== "granted") throw failure("NotAllowedError");
      if (file.openError) throw failure(file.openError);
      let next = null;
      return {
        async write(data) { next = data; }, async abort() {},
        async close() {
          if (file.closeError) throw failure(file.closeError);
          file.data = file.spoil ? next.slice(0, -512) : next.slice();
          file.writes += 1;
          if (file.afterWrite) file.afterWrite();
        }
      };
    }
  };
  return file;
};
const decisionsIn = (data) => Object.fromEntries(reader.open(data).pairs.filter((p) => p.decision).map((p) => [p.number, p.decision]));
const dialogBox = () => css("pr-dialog")[0];
const pause = (ms) => new Promise((done) => setTimeout(done, ms));
const until = async (test) => {
  for (let i = 0; i < 1000; i++) { if (test()) return; await pause(5); }
  throw new Error(`waited too long for ${test}`);
};
const saveState = () => one(css("pr-save-state")).textContent;
const notices = () => css("pr-notice").map((n) => n.textContent);

const state = { active: true, time: 1766480000000, theme: 0 };
// A file opens on the Fields screen. Tests about something else continue at once; { fieldsFirst: true } stays there.
const mount = ({ fieldsFirst, ...more } = {}) => {
  const app = review.mount({
  document, window: windowListeners, root, reader, rules, profiles, thresholds, suggest, report: reports, xlsx, csv, storage, isActive: () => state.active,
  now: () => state.time, toggleTheme: () => { state.theme += 1; }, ...more
  });
  if (fieldsFirst) return app;
  return { ...app, openFile: async (...given) => { await app.openFile(...given); passFields(); } };
};
const passFields = () => { for (const node of all((n) => n.reviewKey === "fields-continue")) click(node); };

const names = { fs, document, windowListeners, root, stored, storage, reader, fieldTypes, profiles, rules, review, thresholds, suggest, reports, all, css, one, button, click, press,
  change, type, field, labelled, title, message, rowLabels, bytes, fileOf, fire, state, mount, passFields,
  downloads, onDisk, failure, decisionsIn, dialogBox, pause, until, saveState, notices };
const { script } = JSON.parse(fs.readFileSync(0, "utf8"));
const run = new (Object.getPrototypeOf(async () => {}).constructor)(...Object.keys(names), script);
// The page's own timers would keep Node running, so it must exit; but only once everything is written,
// because on Linux a write to a pipe goes on after the call returns (tests/test_node_output.py).
const finish = (stream, text, code) => stream.write(text, () => process.exit(code));
run(...Object.values(names)).then(
  (value) => finish(process.stdout, JSON.stringify(value === undefined ? null : value), 0),
  (error) => finish(process.stderr, String(error && error.stack), 1));
