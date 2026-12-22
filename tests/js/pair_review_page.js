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
  setAttribute(name, value) { this.attributes[name] = String(value); if (name === "id") this.id = String(value); }
  getAttribute(name) { return name in this.attributes ? this.attributes[name] : null; }
  removeAttribute(name) { delete this.attributes[name]; }
  addEventListener(event, run) { (this.listeners[event] = this.listeners[event] || []).push(run); }
  focus() { if (this.isConnected && !this.disabled) document.active = this; }
  scrollIntoView() {}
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
  addEventListener: Node.prototype.addEventListener
};
const windowListeners = { listeners: {}, addEventListener: Node.prototype.addEventListener };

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

const state = { active: true, time: 1766480000000, theme: 0 };
const mount = (more) => review.mount({
  document, window: windowListeners, root, reader, rules, storage, isActive: () => state.active,
  now: () => state.time, toggleTheme: () => { state.theme += 1; }, ...more
});

const names = { fs, document, windowListeners, root, stored, storage, reader, rules, review, all, css, one, button, click, press,
  change, type, field, labelled, title, message, rowLabels, bytes, fileOf, fire, state, mount };
const { script } = JSON.parse(fs.readFileSync(0, "utf8"));
const run = new (Object.getPrototypeOf(async () => {}).constructor)(...Object.keys(names), script);
run(...Object.values(names)).then((value) => {
  process.stdout.write(JSON.stringify(value === undefined ? null : value));
  process.exit(0);
}, (error) => { process.stderr.write(String(error && error.stack)); process.exit(1); });
