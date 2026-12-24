/*
 * Sample Pair Manager: the screen.
 *
 * createSession() holds the pairs, the filters, the decisions, the bulk rules and Undo. It knows nothing about the page.
 * mount() draws the screen from it. Section 3 of docs/design-pair-review.md describes both.
 *
 * Customer values are only shown, as text: they are never put in a field and never changed.
 * Saving writes the opened file (Edge, Chrome) or downloads a copy; only Same? differs.
 * Nothing is sent anywhere. The browser keeps one thing: which labels are shown, and in which order.
 */
(function (root) {
  "use strict";

  const DECISIONS = [["yes", "Yes"], ["no", "No"], ["maybe", "Maybe"]];
  const DECISION_WORD = { yes: "Yes", no: "No", maybe: "Maybe" };
  const DECISION_KEYS = { y: "yes", n: "no", m: "maybe" };
  const DECIDED_BY = { person: "A person", suggestion: "Accepted suggestion", rule: "A rule", file: "Already in the file" };
  const DECIDED_SHORT = { person: "Person", suggestion: "Suggestion", rule: "Rule", file: "In the file" };   // in the table
  const TABS = [["review", "Review"], ["table", "Table"], ["rules", "Rules"], ["suggestions", "Suggestions"],
    ["thresholds", "Thresholds"], ["accuracy", "Accuracy"]];
  const NOT_RECOGNIZED = "Not recognized: compared as plain text";
  const PAIR_TABS = ["review", "table"];          // the tabs that show pairs: only these have filters and pair keys
  const EVIDENCE = {
    exact: ["\u2713", "Exact"], similar: ["\u2248", "Similar"], conflict: ["\u2715", "Conflict"],
    different: ["\u2260", "Different"], none: ["\u2013", "Not evidence"]
  };
  // "Differences first": the lower number is shown higher.
  const DIFFERENCE_ORDER = { conflict: 0, different: 1, similar: 2, exact: 3, none: 4, info: 5 };
  // The fields that decide most pairs are repeated as chips above the values.
  const KEY_ROLES = ["name", "pan", "aadhaar", "passport", "licence", "voter", "dob", "phone", "email"];
  const TABLE_ROLES = ["pan", "aadhaar", "passport", "licence", "voter", "dob", "phone", "email"];   // the comparisons shown in the table
  const TABLE_STEP = 40;                          // rows shown at first, and added by "Show more"
  const PREVIEW_PAIRS = 14;                       // pair numbers listed under a rule
  const ROLE_LABEL = {
    name: "Name", pan: "PAN", aadhaar: "Aadhaar", passport: "Passport", licence: "Driving licence", voter: "Voter ID", dob: "Birth date", gender: "Gender",
    phone: "Phone", email: "Email", postal: "Postal code"
  };
  const FIXED_ROWS = [["memrecno", "Member record"], ["source", "Source"], ["more", "Has more data?"]];
  const PROBLEM_TEXT = {
    "rows-differ": "The two rows of this pair hold different Same? values in the file, so it is shown as undecided.",
    "second-row-only": "Only the second row of this pair has a Same? value in the file, so it is shown as undecided.",
    "other-text": "Same? holds a text other than Yes, No or Maybe for this pair, so it is shown as undecided."
  };

  const LAYOUT_KEY = "openprofile-pair-labels";   // label names, order and hidden labels; never a value
  const SPEED_DECISIONS = 20;                     // the speed uses the last 20 decisions
  const SPEED_MIN_DECISIONS = 5;
  const PAUSE_MS = 5 * 60 * 1000;                 // a longer gap is a break, not review time
  const MESSAGE_MS = 6000;

  const SAVE_EVERY = 0;                           // decisions between automatic saves when a file is opened; 0 = off
  const SAVE_EVERY_OFFER = 10;                    // the number the Save dialog suggests
  const REMIND_AFTER = 25;                        // unsaved decisions before the reminder, and between reminders
  const SAVE_PROBLEMS = {
    permission: "The browser needs your permission to write to this file.",
    changed: "The file was changed by another program since you opened it, so it was not overwritten. You can download a copy with your decisions.",
    gone: "The file was moved, renamed or deleted since you opened it. You can download a copy with your decisions.",
    locked: "The file may be open in Excel. Close it in Excel, then save again.",
    unchecked: "The file was written, but reading it back did not give the same content. Do not use the file until a save succeeds, or download a copy."
  };

  const count = (n) => Number(n).toLocaleString("en-IN");
  const plural = (n, word) => `${count(n)} ${word}${n === 1 ? "" : "s"}`;
  const isBlank = (value) => value === null || value === undefined || String(value).trim() === "";
  const numberOf = (text) => (text.trim() === "" || !Number.isFinite(Number(text)) ? null : Number(text));
  const scoreText = (score) => (score === null ? "-" : score.toFixed(1));
  const everyText = (n) => (n === 1 ? "every decision" : `every ${count(n)} decisions`);
  const copyName = (name) => `${name.replace(/\.xls$/i, "").replace(/_reviewed$/i, "")}_reviewed.xls`;
  const sameBytes = (a, b) => a.length === b.length && a.every((byte, i) => byte === b[i]);

  // ---------------------------------------------------------------- the review itself

  const noFilter = () => ({ status: "all", from: null, to: null, conflict: false, joint: false, by: "any" });

  // given: what the columns hold, or else what their names suggest. entity: what the pairs are about.
  function createSession(file, rules, given, entity = "person") {
    const columns = file.attributes.map((a) => a.name), fields = [...(given || rules.fieldsOf(columns))];
    const compared = (pair) => {
      const results = rules.comparePair(fields, pair, entity === "person");
      // jointNow: a joint or spouse name, so a false positive candidate for MDM.
      return { results, conflict: results.some((r) => r.state === "conflict"), jointNow: results.some((r) => r.joint) };
    };
    const items = file.pairs.map((pair, index) => {
      const found = compared(pair);
      return {
        index, pair, ...found, number: String(pair.number),
        score: isBlank(pair.score) || !Number.isFinite(Number(pair.score)) ? null : Number(pair.score),
        joint: found.jointNow,                    // the same, but as it was when the pair was decided
        noteOff: false,                           // the reviewer took the note for MDM away
        noteBy: "",                               // who set that: "person" here, or "report" for a report beside the file
        decision: pair.decision,
        inFile: pair.decision,                    // what the opened file holds
        saved: pair.decision,                     // the last save, in the file or in a downloaded copy
        from: pair.decision ? "file" : "", time: null,
        rule: null,                               // the bulk rule that decided it
        bulk: null,                               // decided in bulk: true or false, null when that is not known
        given: null,                              // the suggestion that was accepted, as it was then
        byScore: false,                           // decided by a bulk rule that uses the score
        fromReport: false                         // "Decided by" comes from a review report opened beside the file
      };
    });
    const byNumber = new Map(items.map((item) => [item.number, item]));
    const history = [];                           // steps: what their pairs were before
    const used = [];                              // applied rules, the first one first
    let filter = noFilter();
    // The pair the reviewer chose last. When a filter hides it, the nearest shown pair is on
    // screen instead, and it comes back when the filter is cleared.
    let chosen = items.find((item) => !item.decision) || items[0];

    // Changes the pairs as one step of Undo. to: the new marks, or a function that gives them for a pair.
    // back: the pair that Undo brings on screen, if any.
    function change(list, to, back) {
      if (!list.length) return list;
      history.push({ back, before: list.map((item) => ({ item, was: {
        decision: item.decision, from: item.from, time: item.time, rule: item.rule, bulk: item.bulk, given: item.given,
        byScore: item.byScore, fromReport: item.fromReport, noteOff: item.noteOff, noteBy: item.noteBy, joint: item.joint
      } })) });
      for (const item of list) {
        Object.assign(item, { decision: null, from: "", time: null, rule: null, bulk: null, given: null, byScore: false, fromReport: false, noteOff: false, noteBy: "", joint: item.jointNow },
          typeof to === "function" ? to(item) : to);
      }
      return list;
    }

    const matches = (item) =>
      (filter.status === "all" || (item.decision || "undecided") === filter.status)
      && (filter.from === null || (item.score !== null && item.score >= filter.from))
      && (filter.to === null || (item.score !== null && item.score <= filter.to))
      && (!filter.conflict || item.conflict)
      && (!filter.joint || item.joint)
      && (filter.by === "any" || item.from === filter.by);

    const session = {
      columns, fields, items, scoreCounts: file.scoreCounts, goToNext: true,

      get filter() { return { ...filter }; },
      get filtered() {
        const none = noFilter();
        return Object.keys(none).some((key) => filter[key] !== none[key]);
      },
      setFilter(change) { filter = { ...filter, ...change }; },
      clearFilter() { filter = noFilter(); },

      // The pairs the filters show, the pair on screen and its place among them.
      view() {
        const list = items.filter(matches);
        const item = list.find((i) => i.index >= chosen.index) || list[list.length - 1] || null;
        return { list, item, at: list.indexOf(item) };
      },
      find(number) { return byNumber.get(String(number).trim()) || null; },
      step(by) {
        const { list, at } = session.view(), next = list[at + by];
        if (at < 0 || !next) return false;
        chosen = next;
        return true;
      },
      // Filters that hide the pair are cleared. Returns null when the file has no such pair.
      goTo(number) {
        const item = session.find(number);
        if (!item) return null;
        const cleared = !matches(item);
        if (cleared) session.clearFilter();
        chosen = item;
        return { item, cleared };
      },

      // value: yes, no, maybe, or null for undecided. Returns the pair that changed, or null.
      decide(value, now) {
        const { list, item, at } = session.view();
        if (!item || (!value && !item.decision)) return null;
        change([item], value ? { decision: value, from: "person", time: now, bulk: false } : {}, item);
        chosen = (value && session.goToNext && list[at + 1]) || item;
        return item;
      },
      // The note for the review report: every joint or spouse name that is No has it, however it was decided,
      // until the reviewer takes it away. That is no step of Undo; a new decision brings the note back.
      noteOf: (item) => (item.joint && item.decision === "no" && !item.noteOff ? rules.JOINT_NAMES.note : ""),
      setNote(item, on) { Object.assign(item, { noteOff: !on, noteBy: "person" }); },
      // Gives undecided pairs the decision their suggestion names. of(item) returns the suggestion.
      // moveOn: go to the next pair, as after a decision on the Review tab. bulk: all suggestions of a group at once.
      accept(list, of, now, moveOn, bulk = false) {
        const { list: shown, at } = session.view(), open = list.filter((item) => !item.decision);
        if (!open.length) return open;
        change(open, (item) => { const given = of(item); return { decision: given.decision, from: "suggestion", time: now, bulk, given }; }, moveOn ? open[0] : undefined);
        if (moveOn) chosen = (session.goToNext && shown[at + 1]) || open[0];
        return open;
      },
      // Says who made decisions that are already in the file, and which of them lost the note for MDM, as a review
      // report has it. Changes no decision and is no step of Undo. A note set here by hand stays as it is.
      // entryOf(item) returns {source: {from, byScore, bulk} or null, noteOff} or null. Returns how many pairs it used, and how many notes.
      relabel(entryOf) {
        let used = 0, notes = 0;
        const mark = (item, marks) => {
          const entry = marks.decision && marks.from === "file" ? entryOf(item) : null, source = entry && entry.source;
          const off = Boolean(entry && entry.noteOff && item.joint && marks.decision === "no" && !marks.noteBy);
          if (source) Object.assign(marks, source, { fromReport: true });
          if (off) Object.assign(marks, { noteOff: true, noteBy: "report" });
          return { any: Boolean(source) || off, off };
        };
        for (const item of items) { const { any, off } = mark(item, item); used += any; notes += off; }
        for (const step of history) for (const { item, was } of step.before) mark(item, was);
        return { used, notes };
      },
      unlabel() {
        const clear = (marks) => {
          if (marks.fromReport) Object.assign(marks, { from: "file", byScore: false, bulk: null, fromReport: false });
          if (marks.noteBy === "report") Object.assign(marks, { noteOff: false, noteBy: "" });
        };
        items.forEach(clear);
        for (const step of history) for (const { was } of step.before) clear(was);
      },
      get entity() { return entity; },
      // Compares all pairs again after the columns or the entity changed. No decision changes, and a decided pair
      // keeps its note for MDM. next: what the columns hold now.
      compareAgain(next, about = entity) {
        fields.splice(0, fields.length, ...next);
        entity = about;
        for (const item of items) {
          Object.assign(item, compared(item.pair));
          if (!item.decision) item.joint = item.jointNow;
        }
      },
      get canUndo() { return history.length > 0; },
      get undoSize() { return history.length ? history[history.length - 1].before.length : 0; },
      // Takes the last step back. Returns its pairs, or null.
      undo() {
        const last = history.pop();
        if (!last) return null;
        for (const { item, was } of last.before) Object.assign(item, was, was.decision ? {} : { joint: item.jointNow });
        if (last.back) chosen = last.back;
        return last.before.map((b) => b.item);
      },

      // Marks pairs chosen in the table. Pairs that already have this decision stay as they are.
      // Two or more pairs at once are in bulk, also when only one of them changes.
      mark(list, value, now, bulk = list.length > 1) {
        return change(list.filter((i) => i.decision !== value), { decision: value, from: "person", time: now, bulk });
      },
      // The pairs a rule matches, whatever the filters show, and those of them it would mark.
      preview(rule) {
        const matching = items.filter((item) => rules.ruleMatches(rule, item));
        return { matching, open: matching.filter((item) => !item.decision) };
      },
      applyRule(rule, now) {
        const kept = { value: rule.value, conditions: rule.conditions.map((c) => ({ ...c })) };
        const marked = change(session.preview(rule).open, { decision: rule.value, from: "rule", time: now, bulk: true, rule: kept, byScore: rules.usesScore(kept) });
        if (marked.length) used.push({ rule: kept, time: now });
        return marked;
      },
      // The applied rules that still hold a decision.
      rulesUsed() {
        return used.map((u) => ({ ...u, count: items.filter((i) => i.rule === u.rule).length })).filter((u) => u.count);
      },
      // Clears what the rule decided, except pairs changed since then.
      undoRule(rule) { return change(items.filter((i) => i.rule === rule), {}); },

      counts() {
        const n = { all: items.length, undecided: 0, yes: 0, no: 0, maybe: 0, changed: 0 };
        for (const item of items) {
          n[item.decision || "undecided"] += 1;
          if (item.decision !== item.saved) n.changed += 1;
        }
        return n;
      },
      // How the pairs were decided: one by one, in bulk, or not known, as for the decisions of the opened file.
      ways() {
        const decided = items.filter((i) => i.decision), of = (bulk) => decided.filter((i) => i.bulk === bulk).length;
        return { hand: of(false), bulk: of(true), unknown: of(null) };
      },
      // What the opened file still lacks: pair number -> decision, as the writer takes it.
      toWrite() { return new Map(items.filter((i) => i.decision !== i.inFile).map((i) => [i.number, i.decision])); },
      // Saving takes a moment and the review goes on, so a save marks what it wrote, not what is decided by then.
      snapshot() { return items.map((i) => i.decision); },
      markSaved(snapshot, inFile) {
        items.forEach((item, i) => {
          item.saved = snapshot[i];
          if (inFile) item.inFile = snapshot[i];
        });
      },
      // Pairs an hour over the last decisions made here, without breaks; null while there are too few.
      speed() {
        const times = items.filter((i) => i.from === "person" && i.time && !i.bulk).map((i) => i.time)
          .sort((a, b) => a - b).slice(-SPEED_DECISIONS);
        const gaps = times.slice(1).map((t, i) => t - times[i]).filter((gap) => gap <= PAUSE_MS);
        if (gaps.length < SPEED_MIN_DECISIONS - 1) return null;
        const spent = Math.max(1, gaps.reduce((a, b) => a + b, 0));
        return Math.max(1, Math.round((3600000 * gaps.length) / spent));
      },
      scoreRange() {
        const scores = items.filter((i) => i.score !== null).map((i) => i.score);
        if (!scores.length) return null;
        return scores.reduce(([low, high], s) => [Math.min(low, s), Math.max(high, s)], [scores[0], scores[0]]);
      }
    };
    return session;
  }

  function timeLeft(rate, left) {
    const minutes = (60 * left) / rate;
    if (minutes < 1) return "under a minute";
    return minutes < 60 ? `${Math.round(minutes)} min` : `${(minutes / 60).toFixed(1)} hours`;
  }

  // ---------------------------------------------------------------- labels and rows

  // One entry per row of the grid, in file order. The key is what the browser remembers.
  function labelsOf(fields, roleOf) {
    const seen = new Map();
    const labels = fields.map((given, index) => {
      const name = given.name, role = roleOf(given), field = name.slice(name.lastIndexOf("|") + 1).trim() || name;
      const times = (seen.get(name) || 0) + 1;
      seen.set(name, times);
      let text = ROLE_LABEL[role];
      if (role === "address") text = `Address ${(field.match(/\d+/) || [""])[0]}`.trim();
      if (!text) text = field.charAt(0).toUpperCase() + field.slice(1);
      return { key: times > 1 ? `${name}#${times}` : name, name, field, index, role, text, on: true };
    });
    const texts = labels.map((l) => l.text);
    for (const l of labels) if (texts.filter((t) => t === l.text).length > 1) l.text = `${l.text} (${l.field})`;
    return FIXED_ROWS.map(([field, text]) => ({ key: `#${field}`, name: "", fixed: field, text, on: true })).concat(labels);
  }

  // The remembered order and hidden labels, for the labels this file has. New labels go last.
  function applyLayout(labels, saved) {
    const place = new Map(((saved && saved.order) || []).map((key, i) => [key, i]));
    const hidden = new Set((saved && saved.hidden) || []);
    const at = (l) => (place.has(l.key) ? place.get(l.key) : Infinity);
    return labels.map((l, i) => ({ l: { ...l, on: !hidden.has(l.key) }, i }))
      .sort((a, b) => (at(a.l) === at(b.l) ? a.i - b.i : at(a.l) - at(b.l))).map(({ l }) => l);
  }

  // What to remember. Labels of other files that this one does not have are kept.
  function layoutToSave(layout, saved, rowOrder) {
    const here = new Set(layout.map((l) => l.key));
    const others = (list) => (list || []).filter((key) => !here.has(key));
    return {
      order: layout.map((l) => l.key).concat(others(saved && saved.order)),
      hidden: layout.filter((l) => !l.on).map((l) => l.key).concat(others(saved && saved.hidden)),
      rows: rowOrder
    };
  }

  // rowOrder: "file" (as in the file), "mine" (the order of the labels) or "differences".
  function gridRows(item, labels, layout, rowOrder) {
    const members = item.pair.members;
    const rows = layout.filter((l) => l.on).map((label) => {
      if (label.fixed) return { label, state: "info", result: null, values: members.map((m) => m[label.fixed]) };
      const result = item.results[label.index];
      return { label, state: result.state, result, values: members.map((m) => m.values[label.index]) };
    });
    const place = new Map((rowOrder === "file" ? labels : layout).map((l, i) => [l.key, i]));
    const by = (r) => (rowOrder === "differences" ? DIFFERENCE_ORDER[r.state] : 0);
    return rows.sort((a, b) => by(a) - by(b) || place.get(a.label.key) - place.get(b.label.key));
  }

  // The word pairings worth showing under two names, for example "MOHD = MOHAMMED spelling variant".
  function nameNotes(result) {
    if (!result || !result.align || result.state === "exact") return [];
    const why = {
      variant: "spelling variant", spelling: "similar spelling", initial: "initial",
      different: "different word", optional: "may be missing"
    };
    const notes = [];
    for (const [one, two, kind] of result.align) {
      if (kind === "same") continue;
      if (kind === "only") notes.push([one || two, `only in member ${one ? 1 : 2}`]);
      else if (!one || !two) notes.push([one || two, why[kind]]);
      else notes.push([`${one} ${kind === "different" ? "\u2260" : "="} ${two}`, why[kind]]);
    }
    if (result.tags && result.tags.length) notes.push([result.tags.join(", "), "left out"]);
    return notes;
  }

  // ---------------------------------------------------------------- the screen

  /*
   * options: document, window, root (an empty element), reader (pair-file.js), rules (pair-rules.js),
   * isActive() (is this screen the one in use), storage (localStorage or null), now(), toggleTheme().
   */
  function mount(options) {
    const { document: doc, root: host, reader, rules, profiles, xlsx, csv, isActive } = options;
    const now = options.now || (() => Date.now());

    let session = null, fileName = "", busy = false, openMessage = "";
    let labels = [], layout = [], rowOrder = "file";
    let compact = false, focusMode = false, keysOn = true, revealed = false;
    let message = null, messageTimer = null;
    let keyed = new Map();
    // Saving. handle: the opened file when the browser may write to it, else null. base: its bytes as last seen.
    // attempt: bytes that were being written when something went wrong.
    let handle = null, base = null, attempt = null, saving = false, lastSave = "", saveProblem = "";
    let saveEvery = SAVE_EVERY, remindAt = REMIND_AFTER;
    let picking = false, pickerBlocked = false;
    // The table and the rules. draft: the rule being built; selected: the ticked pairs.
    // The client profile in use, until the page is reloaded. It is never stored in the browser. confirmed: what the
    // reviewer said that columns hold, for the next file; apart from the profile, which may be for another client.
    let profile = profiles.defaultProfile(), profileNote = "", readingProfile = false, confirmed = {};
    // The Fields screen, or null: {columns, fields, entity, touched}. Without a session it also holds the file that is being opened.
    let form = null;
    let tab = "review", tableRows = TABLE_STEP, draft = null, columnNames = [], starters = [];
    const selected = new Set();

    // ---- elements

    function h(tag, props, ...children) {
      const node = doc.createElement(tag);
      for (const [name, value] of Object.entries(props || {})) {
        if (value === undefined || value === null || value === false) continue;
        if (name === "class") node.className = value;
        else if (name === "on") for (const [event, run] of Object.entries(value)) node.addEventListener(event, run);
        else if (name === "key") { node.reviewKey = value; keyed.set(value, node); }
        else if (["checked", "disabled", "value", "selected", "hidden"].includes(name)) node[name] = value;
        else node.setAttribute(name, String(value));
      }
      node.append(...children.flat(3).filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
      return node;
    }
    const button = (key, text, run, more) => h("button", {
      type: "button", key, on: { click: run }, ...more, class: `button button-small ${(more && more.class) || "button-secondary"}`
    }, text);
    const toggle = (key, text, on, run) =>
      h("button", { type: "button", class: "pr-toggle", key, "aria-pressed": Boolean(on), on: { click: run } }, text);
    const group = (name, label, choices, chosen, run) =>
      h("div", { class: "pr-group", role: "group", "aria-label": label }, choices.map(([value, ...text]) =>
        h("button", { type: "button", key: `${name}:${value}`, "aria-pressed": value === chosen, on: { click: () => run(value) } }, text)));
    const select = (key, label, choices, chosen, run) =>
      h("label", {}, `${label} `, h("select", { key, on: { change: (event) => run(event.target.value) } },
        choices.map(([value, text]) => h("option", { value, selected: value === chosen }, text))));
    const kbd = (text) => h("kbd", { "aria-hidden": true }, text);
    const badge = (decision, text) => h("span", { class: "pr-decision" },
      h("span", { class: `pr-badge pr-badge-${decision || "none"}`, "aria-hidden": true }, decision ? DECISION_WORD[decision][0] : ""),
      text === undefined ? DECISION_WORD[decision] || "Undecided" : text);
    const evidence = (state) => h("span", { class: `pr-evidence pr-is-${state}` },
      h("i", { "aria-hidden": true }, EVIDENCE[state][0]), EVIDENCE[state][1]);

    const head = h("div", { class: "pr-head" }), filters = h("div", { class: "pr-filters" }), view = h("div", { class: "pr-view" });
    const tabs = h("div", { class: "result-tabs pr-tabs", role: "tablist", "aria-label": "Ways to review", on: { keydown: onTabKey } });
    const dock = h("div", { class: "pr-message", on: {
      mouseenter: () => clearTimeout(messageTimer), focusin: () => clearTimeout(messageTimer),
      mouseleave: () => startMessageTimer(), focusout: () => startMessageTimer()
    } });
    const live = h("div", { class: "visually-hidden", role: "status", "aria-live": "polite" });
    const dialog = h("dialog", { class: "pr-dialog", "aria-labelledby": "pairDialogTitle" });
    const palette = h("dialog", { class: "pr-dialog pr-palette", "aria-label": "Commands" });
    host.replaceChildren(head, tabs, filters, view, live, dialog, palette);

    // ---- what the browser remembers: the labels

    function readLayout() {
      try {
        const saved = JSON.parse(options.storage.getItem(LAYOUT_KEY));
        const texts = (list) => (Array.isArray(list) ? list.filter((t) => typeof t === "string") : []);
        return saved && typeof saved === "object"
          ? { order: texts(saved.order), hidden: texts(saved.hidden), rows: saved.rows } : null;
      } catch (error) {
        return null;   // no storage, or not ours: the file order is used
      }
    }
    function keepLayout() {
      try {
        options.storage.setItem(LAYOUT_KEY, JSON.stringify(layoutToSave(layout, readLayout(), rowOrder)));
      } catch (error) {
        // Storage can be blocked. The layout still holds until the page is closed.
      }
    }

    // ---- messages

    function say(text, undo) {
      message = { text, undo: Boolean(undo) };
      live.textContent = text;
      startMessageTimer();
    }
    function startMessageTimer() {
      clearTimeout(messageTimer);
      if (message) messageTimer = setTimeout(() => { message = null; drawMessage(); }, MESSAGE_MS);
    }
    function drawMessage() {
      dock.replaceChildren(...(message ? [h("span", {}, message.text)] : []),
        ...(message && message.undo ? [button("message-undo", "Undo", undo)] : []));
    }

    // ---- actions

    function decide(value) {
      const item = session.decide(value, now());
      if (!item) return;
      const next = session.view().item;
      const unsaved = session.counts().changed, remind = !saveEvery && unsaved >= remindAt;
      if (remind) remindAt += REMIND_AFTER;
      say(`Pair ${item.number} ${value ? `marked ${DECISION_WORD[value]}` : "is undecided again"}` + (session.noteOf(item) ? `, with the note: ${session.noteOf(item)}` : "") +
        (remind ? `. ${plural(unsaved, "unsaved change")}, time to save` : ""), true);
      if (next && next !== item) live.textContent = `${message.text}. Now pair ${next.number}.`;
      draw();
      saveIfDue();
    }
    function setNote(item, on) {
      session.setNote(item, on);
      say(on ? `Note added to pair ${item.number}` : `Note removed from pair ${item.number}`);
      draw();
    }
    function undo() {
      const items = session.undo();
      if (!items) return;
      say(items.length > 1 ? `${plural(items.length, "pair")} put back`
        : `Pair ${items[0].number} put back to ${DECISION_WORD[items[0].decision] || "undecided"}`);
      draw();
      saveIfDue();
    }
    // After the table or a rule changed many pairs at once. The next reminder counts from here.
    function changedMany(text) {
      say(text, true);
      remindAt = session.counts().changed + REMIND_AFTER;
      draw();
      saveIfDue();
    }
    function step(by) {
      if (!session.step(by)) return;
      live.textContent = `Pair ${session.view().item.number}`;
      draw();
    }
    function goTo(number) {
      const found = session.goTo(number);
      if (!found) say(`This file has no pair ${String(number).trim()}`);
      else {
        if (found.cleared) { say(`Filters cleared to show pair ${found.item.number}`); restartTable(); }
        tab = "review";
      }
      draw();
      return Boolean(found);
    }
    function setFilter(change) { session.setFilter(change); restartTable(); draw(); }
    function clearFilter() {
      if (doc.activeElement === bar.clear) bar.status[0].node.focus();   // this button is about to go
      session.clearFilter();
      restartTable();
      draw();
    }
    // From the commands: the rules do not use the filters, so the pairs come on screen.
    function showOnly(change) {
      if (!PAIR_TABS.includes(tab)) tab = "review";
      session.clearFilter();
      setFilter(change);
    }
    function restartTable() { selected.clear(); tableRows = TABLE_STEP; }
    function showTab(name) {
      suggestions.restart();
      tab = name;
      if (focusMode && name !== "review") setFocusMode(false);
      else draw();
    }
    function onTabKey(event) {
      const by = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!by) return;
      event.preventDefault();
      showTab(TABS[(TABS.findIndex(([name]) => name === tab) + by + TABS.length) % TABS.length][0]);
      keyed.get(`tab:${tab}`).focus();
    }
    function setFocusMode(on) {
      focusMode = Boolean(on && session);
      if (focusMode) tab = "review";
      doc.body.classList.toggle("pair-focus", focusMode);
      draw();
    }
    function setRowOrder(order) { rowOrder = order; keepLayout(); draw(); }

    // Edge and Chrome only give write access to a file chosen in their own picker, or dropped.
    async function pick() {
      if (picking || busy) return;
      picking = true;
      try {
        const [chosen] = await options.window.showOpenFilePicker({
          id: "pair-file", types: [{ description: "MDM pair file", accept: { "application/vnd.ms-excel": [".xls"] } }]
        });
        await openFile(await chosen.getFile(), chosen);
      } catch (error) {
        if (!error || error.name !== "AbortError") {             // AbortError: the reviewer cancelled
          pickerBlocked = true;
          openMessage = "This browser does not let the page save to your file. Choose the file again: you can download a copy instead.";
          draw();
        }
      }
      picking = false;
    }
    async function dropped(data) {
      const files = data ? data.files : [];
      if (files.length > 1) { openMessage = "Drop one file at a time."; draw(); return; }
      // The browser answers this only during the drop itself, so it is asked before anything else.
      const item = [...((data && data.items) || [])].find((i) => i.kind === "file");
      let found = null;
      try {
        found = item && item.getAsFileSystemHandle ? await item.getAsFileSystemHandle() : null;
      } catch (error) {
        found = null;   // no write access: the file opens all the same, and saving downloads a copy
      }
      await openFile(files[0], found && found.kind === "file" ? found : null);
    }

    // from: the file's handle, when the browser gave one.
    async function openFile(file, from) {
      if (!file || busy || session || form) return;
      busy = true;
      openMessage = `Reading ${file.name}`;
      draw();
      try {
        const bytes = new Uint8Array(await file.arrayBuffer());
        await new Promise((done) => setTimeout(done, 20));   // lets the message appear before the work starts
        const pairs = reader.open(bytes), columns = pairs.attributes.map((a) => a.name);
        form = {
          file: pairs, name: file.name, bytes, handle: from || null, columns, entity: profile.entity, touched: new Set(),
          fields: profiles.fieldsFor({ fields: confirmed }, columns, profiles.fieldsFor(profile, columns))
        };
        openMessage = profileNote = "";
        readingProfile = false;
      } catch (error) {
        openMessage = error && error.name === "PairFileError" ? error.message : "This file could not be read. Nothing was changed.";
      }
      busy = false;
      draw();
    }
    // What follows from the types of the columns.
    function readColumns() {
      labels = labelsOf(session.fields, rules.roleOf);
      columnNames = labels.filter((l) => l.index !== undefined).map((l) => l.key);
      starters = rules.starterRules(session.fields);
    }
    // From here on the rules run: the reviewer has seen what the columns hold.
    function start({ file, name, bytes, handle: from, fields, entity }) {
      session = createSession(file, rules, fields, entity);
      fileName = name;
      handle = from;
      base = bytes;
      attempt = null;
      lastSave = saveProblem = "";
      saveEvery = SAVE_EVERY;
      remindAt = REMIND_AFTER;
      readColumns();
      const saved = readLayout();
      layout = applyLayout(labels, saved);
      rowOrder = saved && ["mine", "differences"].includes(saved.rows) ? saved.rows : "file";
      tab = "review";
      revealed = false;
      restartTable();
      thresholds.reset();
      suggestions.reset();
      reports.reset();
      profileNote = "";
      readingProfile = false;
      draft = firstDraft();
      filters.replaceChildren(...filterBar());
    }
    function closeFile() {
      if (saving) { say("Wait until the file is saved"); drawMessage(); return; }
      const changed = session.counts().changed;
      const close = () => {
        session = form = null; message = null; handle = base = attempt = null; labels = layout = []; live.textContent = "";
        filters.replaceChildren(); restartTable(); setFocusMode(false);
      };
      if (!changed) { close(); return; }
      ask("Close without saving?", [h("p", {}, `${plural(changed, "decision")} ${changed === 1 ? "is" : "are"} not saved.`)],
        [["Stay"], ["Close without saving", close],
          handle ? ["Save and close", () => saveToFile({ then: close }), true] : ["Download a copy", downloadCopy, true]]);
    }

    // ---- saving

    const problem = (kind, text) => Object.assign(new Error(text || SAVE_PROBLEMS[kind]), { kind });
    const readDisk = async () => new Uint8Array(await (await handle.getFile()).arrayBuffer());
    const timeText = (time) => new Date(time).toTimeString().slice(0, 5);
    const clock = () => timeText(now());

    function sameAs(bytes, disk) {
      if (sameBytes(bytes, disk)) return true;
      try {
        return reader.sameValues(bytes, disk);
      } catch (error) {
        return false;   // no longer a file the reader knows
      }
    }

    // Writes the decisions into the opened file: check, build, write, read back. Throws problem().
    async function writeFile(mayAsk) {
      let disk;
      try {
        const mode = { mode: "readwrite" };
        let allowed = await handle.queryPermission(mode);
        if (allowed !== "granted" && mayAsk) allowed = await handle.requestPermission(mode);
        if (allowed !== "granted") throw problem("permission");
        disk = await readDisk();
      } catch (error) {
        throw writeProblem(error);
      }
      if (!sameAs(base, disk)) {
        if (!attempt || !sameAs(attempt.bytes, disk)) throw problem("changed");
        session.markSaved(attempt.snapshot, true);     // the last save did arrive, only the check of it failed
      }
      base = disk;
      attempt = null;
      const snapshot = session.snapshot(), changes = session.toWrite();
      if (changes.size) {
        const bytes = build(changes);
        try {
          const writer = await handle.createWritable();
          attempt = { bytes, snapshot };
          try {
            await writer.write(bytes);
            await writer.close();                       // the file is replaced here, not before
          } catch (error) {
            try { await writer.abort(); } catch (again) { /* already closed */ }
            throw error;
          }
        } catch (error) {
          throw writeProblem(error);
        }
        let written = null;
        try { written = await readDisk(); } catch (error) { /* reported below */ }
        if (!written || !sameBytes(bytes, written)) throw problem("unchecked");
        base = bytes;
        attempt = null;
      }
      session.markSaved(snapshot, true);
    }
    function build(changes) {
      try {
        return reader.save(base, changes).bytes;
      } catch (error) {
        throw problem("check", error && error.name === "PairFileError" ? error.message : "The new file could not be built. Nothing was written.");
      }
    }
    function writeProblem(error) {
      if (error && error.kind) return error;
      return problem({ NotAllowedError: "permission", SecurityError: "permission", NotFoundError: "gone" }[error && error.name] || "locked");
    }

    // wanted: { every: decisions between automatic saves, then: what to do once it is saved, auto: no questions asked }
    async function saveToFile(wanted) {
      if (saving) return;
      const changed = session.toWrite().size;
      saving = true;
      drawState();
      let failed = null;
      try {
        await new Promise((done) => setTimeout(done, 20));   // lets the state appear before the work starts
        await writeFile(!wanted.auto);
      } catch (error) {
        failed = error.kind ? error : problem("locked");
      }
      saving = false;
      if (failed) { notSaved(failed, wanted); return; }
      saveProblem = "";
      lastSave = `All changes saved, ${clock()}`;
      remindAt = REMIND_AFTER;
      if (wanted.every !== undefined) saveEvery = wanted.every;
      if (wanted.then) { wanted.then(); return; }
      if (!wanted.auto) say(`Saved ${plural(changed, "change")}`);
      drawState();
      saveIfDue();
    }
    function notSaved(failed, wanted) {
      const stopped = wanted.auto ? ` Saving ${everyText(saveEvery)} has stopped.` : "";
      if (wanted.auto) saveEvery = 0;
      saveProblem = `${failed.message}${stopped}`;
      say(`Not saved. ${saveProblem}`, session.canUndo);
      drawState();
      if (wanted.auto || !isActive()) return;            // never a question over another screen
      const again = () => saveToFile(wanted), copy = ["Download a copy", downloadCopy];
      ask("Not saved", [h("p", {}, failed.message), h("p", {}, "Your decisions are still here.")], {
        permission: [["Cancel"], copy, ["Allow and save", again, true]],
        locked: [["Cancel"], copy, ["Try again", again, true]],
        unchecked: [["Cancel"], copy, ["Try again", again, true]],
        check: [["Close"]]
      }[failed.kind] || [["Cancel"], [...copy, true]]);
    }
    function saveIfDue() {
      if (saveEvery && !saving && session && session.counts().changed >= saveEvery) saveToFile({ auto: true });
    }

    function download(name, content, type) {
      const web = options.window, url = web.URL.createObjectURL(new web.Blob([content], { type }));
      const link = h("a", { href: url, download: name });
      doc.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => web.URL.revokeObjectURL(url), 10000);
    }
    // A report is always a file of its own. The name says which type is wanted.
    function saveReport(name, sheets) {
      if (name.endsWith(".csv")) {
        const lines = sheets[0].rows.map((row) => row.map((cell) => csv.field(cell && cell.value !== undefined ? cell.value : cell)).join(","));
        download(name, `\ufeff${lines.join("\r\n")}\r\n`, "text/csv;charset=utf-8");
      } else download(name, xlsx.write(sheets), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
      say(`Downloaded as ${name}`);
      drawState();
    }
    function downloadCopy() {
      if (saving) return;
      const snapshot = session.snapshot(), name = copyName(fileName);
      let bytes;
      try {
        bytes = build(session.toWrite());
      } catch (error) {
        notSaved(error, {});
        return;
      }
      download(name, bytes, "application/vnd.ms-excel");
      session.markSaved(snapshot, false);
      saveProblem = "";
      lastSave = `Downloaded as ${name}, ${clock()}`;
      remindAt = REMIND_AFTER;
      say(`Downloaded as ${name}. Check that it is there before you close this file`);
      drawState();
    }

    const unsavedPairs = () => (handle ? session.toWrite().size : session.counts().changed);
    function saveDialog() {
      if (saving) return;
      const pairs = unsavedPairs();
      if (!pairs) { say("No unsaved changes"); drawMessage(); return; }
      const box = h("input", { type: "checkbox", checked: saveEvery > 0, disabled: !handle });
      const number = h("input", { type: "number", min: 1, step: 1, value: String(saveEvery || SAVE_EVERY_OFFER), disabled: !handle,
        "aria-label": "Decisions between saves", on: { input: () => { box.checked = true; } } });
      const every = () => (box.checked ? Math.max(1, Math.floor(Number(number.value)) || SAVE_EVERY_OFFER) : 0);
      const rows = reader.WRITE_ROWS === "both" ? "both rows" : "the first row";
      ask(handle ? `Save to ${fileName}?` : "Download a copy?", [
        h("p", {}, `${plural(pairs, "pair")} changed. Only Same? is written, on ${rows} of each pair. Everything else stays as it is.`),
        h("p", {}, handle ? "The new file is checked before it replaces the old one, and read back afterwards."
          : `This browser cannot write to the file you opened. The changes go into a copy named ${copyName(fileName)}, and the original is left alone.`),
        h("div", { class: "pr-save-every" }, h("label", {}, box, " From now on, save every "), number, " decisions"),
        !handle && h("p", {}, "That needs Edge or Chrome, and a file opened there with the file picker or by dropping it.")
      ].filter(Boolean), handle
        ? [["Cancel"], ["Download a copy", downloadCopy], ["Save", () => saveToFile({ every: every() }), true]]
        : [["Cancel"], ["Download a copy", downloadCopy, true]]);
    }
    function stateText(n) {
      if (saving) return "Writing and checking the file";
      const every = saveEvery ? ` \u00b7 Saves ${everyText(saveEvery)}` : "";
      if (!n.changed) return (lastSave || "No unsaved changes") + every;
      return plural(n.changed, "unsaved change") + (saveEvery ? every : n.changed >= REMIND_AFTER ? ". Time to save." : "");
    }

    // ---- dialogs

    // Drawing replaces the button a dialog was opened from, so the browser cannot return the focus.
    let openedFrom = null;
    function show(box) {
      if (box.open) return;
      openedFrom = doc.activeElement && doc.activeElement.reviewKey;
      box.showModal();
    }
    for (const box of [dialog, palette]) {
      box.addEventListener("close", () => {
        const active = doc.activeElement;
        if (active && active !== doc.body && !box.contains(active)) return;
        const next = keyed.get(openedFrom) || keyed.get("card");
        if (next) next.focus({ preventScroll: true });
      });
    }

    // buttons: [text, what it does, is it the main one]. The main one has the focus.
    function ask(title, body, buttons) {
      dialog.replaceChildren(h("h2", { id: "pairDialogTitle" }, title), ...body,
        h("div", { class: "pr-dialog-actions" }, buttons.map(([text, run, main]) =>
          button(`dialog:${text}`, text, () => { dialog.close(); if (run) run(); }, { class: main && "button-primary" }))));
      show(dialog);
      const main = buttons.find((b) => b[2]);
      if (main) keyed.get(`dialog:${main[0]}`).focus();
    }

    function moveLabel(from, to) {
      if (to < 0 || to >= layout.length || from === to) return;
      layout.splice(to, 0, layout.splice(from, 1)[0]);
      rowOrder = "mine";
      keepLayout();
      draw();
    }
    function labelsDialog() {
      const list = h("ul", { class: "pr-labels" });
      let dragged = null;
      const fill = () => list.replaceChildren(...layout.map((label, i) => {
        const move = (by) => {
          moveLabel(i, i + by);
          fill();
          const again = [by, -by].map((d) => keyed.get(`label:${label.key}:${d}`)).find((b) => b && !b.disabled);
          if (again) again.focus();
        };
        const arrow = (by, sign, word) => button(`label:${label.key}:${by}`, sign, () => move(by),
          { "aria-label": `Move ${label.text} ${word}`, disabled: i + by < 0 || i + by >= layout.length });
        return h("li", { draggable: true, on: {
          dragstart: (event) => { dragged = i; if (event.dataTransfer) event.dataTransfer.setData("text/plain", label.text); },
          dragover: (event) => { if (dragged !== null) event.preventDefault(); },
          drop: (event) => { event.preventDefault(); if (dragged !== null) moveLabel(dragged, i); dragged = null; fill(); },
          dragend: () => { dragged = null; }
        } },
          h("span", { class: "pr-grip", "aria-hidden": true }, "\u22ee\u22ee"),
          h("label", {}, h("input", { type: "checkbox", checked: label.on, on: {
            change: (event) => { label.on = event.target.checked; keepLayout(); draw(); }
          } }), ` ${label.text} `, label.name && h("small", {}, label.name)),
          arrow(-1, "\u2191", "up"), arrow(1, "\u2193", "down"));
      }));
      fill();
      ask("Labels", [h("p", {}, "Tick the labels to show. Drag to reorder, or use the arrows. This browser remembers the labels, never the values."), list], [
        ["Show all, in file order", () => { layout = labels.map((l) => ({ ...l, on: true })); rowOrder = "file"; keepLayout(); draw(); }],
        ["Done"]]);
    }

    function rulesDialog() {
      const { NAME_RULES: names, PLACEHOLDERS: empty, PLACEHOLDER_EMAILS: emails, PLACEHOLDER_SHAPES: shapes, SIMILAR_WORDS: similar, KNOWN_DIFFERENT_NAMES: apart, SHORT_REAL_NAMES: short, SAME_SOUND: sound, JOINT_NAMES: joint } = rules;
      const line = (word, text) => h("li", {}, h("strong", {}, word), ` ${text}`);
      const state = (name, text) => h("li", {}, evidence(name), h("span", {}, text));
      ask("How pairs are compared", [
        h("ul", { class: "pr-rules" },
          state("exact", "The same value on both sides."),
          state("similar", "The same thing written differently, for example a spelling variant or a phone with 91 in front."),
          state("conflict", "Two valid values that cannot both be right: PAN, Aadhaar, passport, driving licence, voter ID, birth date or gender. Also a name that may hold a second person."),
          state("different", "Not the same, but not proof either."),
          state("none", "Blank, a value that only fills the field, or an ID that is not valid. The same gender too: it does not identify a person.")),
        h("h3", {}, "Names"),
        h("ul", { class: "pr-rules" },
          line("Titles left out:", names.titles.join(", ")),
          line("Tags left out and noted:", names.tags.join(", ")),
          line("Left out with the text after them:", names.relations.join(", ")),
          names.variants.map((row) => line("Same name:", row.join(" = "))),
          line("Similar spelling:", `Jaro-Winkler similarity of at least ${similar.atLeast.toFixed(2)}. ` +
            `Words under ${similar.minLetters} letters must be equal or listed. ` +
            sound.map(([from, to]) => `${from.source} is read as ${to}.`).join(" ")),
          apart.map((row) => line("Different names, however similar:", row.join(", "))),
          line("Initials written together:", "RK is read as R K when each letter fits a name of the other member, in order."),
          line("Short real names, never read as initials:", short.join(", ")),
          line("May be missing on one side:", names.optional.join(", "))),
        h("h3", {}, "Identifiers and the address"),
        h("ul", { class: "pr-rules" },
          line("Identifiers:", "PAN, Aadhaar, passport, driving licence, voter ID, real birth date, mobile, email."),
          line("Driving licence:", "any number counts, without spaces and hyphens."),
          line("Definite match:", "a name that fits, one matching identifier and the same address suggest Yes, High."),
          line("The same address:", "the same postal code, the same city and state, or the same address line. Alone it is never enough."),
          line("Gender:", "only a conflict counts.")),
        h("h3", {}, "Joint and spouse names"),
        h("ul", { class: "pr-rules" },
          line("Between two names:", joint.titles.concat(joint.joiners).join(", ")),
          line("Anywhere in a name:", joint.alone.join(", ")),
          line("With a name after it:", joint.relations.join(", ")),
          h("li", {}, "One of these is enough, whatever the genders. The other name must be one of the two people."),
          line("The wife or husband alone:", "MEENA W/O RAVI beside MEENA is one person, unless the genders differ."),
          line("Without one:", "the longer name adds another given name after the surname, and the genders differ. One more surname is not enough: RAVI and RAVI SHARMA."),
          line("Surnames known for this:", `${joint.surnames.join(", ")}, and a word that stands twice in the name`),
          line("Never read as another person:", joint.others.join(", ")),
          line("Suggestion:", `No, High, with the note: ${joint.note}`),
          line("Same PAN:", "likely the primary holder's, so the suggestion stays No.")),
        h("h3", {}, "Values that only fill a field"),
        h("ul", { class: "pr-rules" }, KEY_ROLES.concat("postal", "gender", "any").map((role) => {
          const values = shapes.filter((s) => s.role === role).map((s) => s.text).concat(
            role === "email" ? emails.names.map((n) => `${n}@`) : [], empty[role] || [], role === "email" ? emails.domains.map((d) => `@${d}`) : []);
          return values.length > 0 && line(`${role === "any" ? "Any field" : ROLE_LABEL[role]}:`, values.join(", "));
        }), line("Also in any field:", "a value without a letter or a digit, such as a comma or dashes."))
      ], [["Close"]]);
    }

    // ---- command palette

    let commands = [], commandAt = 0;
    const paletteInput = h("input", {
      type: "text", role: "combobox", "aria-expanded": true, "aria-controls": "pairCommands", autocomplete: "off",
      "aria-label": "Pair number or command", placeholder: "Pair number or command",
      on: { input: () => drawPalette(), keydown: onPaletteKey }
    });
    const paletteList = h("ul", { id: "pairCommands", role: "listbox", "aria-label": "Commands" });
    palette.append(paletteInput, paletteList);
    palette.addEventListener("click", (event) => { if (event.target === palette) palette.close(); });

    const numberIn = (typed) => typed.replace(/^(go to|go|pair|\s)+/, "");
    function findCommands(text) {
      const typed = text.trim().toLowerCase(), all = [];
      const add = (where, name, run, key) => all.push({ where, name, run, key });
      const number = numberIn(typed);
      if (number && session.find(number)) return [{ where: "Go to", name: `Go to pair ${session.find(number).number}`, run: () => goTo(number) }];
      if (/^\d+$/.test(number)) return [];
      const n = session.counts();
      if (session.canUndo) add("Actions", `Undo the last ${session.undoSize > 1 ? `${count(session.undoSize)} decisions` : "decision"}`, undo, "Ctrl Z");
      add("Actions", handle ? "Save" : "Save as a downloaded copy", saveDialog, "Ctrl S");
      if (handle) add("Actions", "Download a copy", downloadCopy);
      if (saveEvery) add("Actions", `Stop saving ${everyText(saveEvery)}`, () => { saveEvery = 0; say("Saving is up to you again"); draw(); });
      add("Actions", focusMode ? "Leave focus mode" : "Focus on the pair", () => setFocusMode(!focusMode), "F");
      add("Actions", "Differences first", () => setRowOrder("differences"));
      add("Actions", "Rows as in the file", () => setRowOrder("file"));
      add("Actions", compact ? "Comfortable rows" : "Compact rows", () => { compact = !compact; draw(); });
      add("Actions", "Labels", labelsDialog);
      add("Actions", "How pairs are compared", rulesDialog);
      add("Actions", "Columns and entity", openFields);
      if (holdsAadhaar()) add("Actions", revealed ? "Hide Aadhaar numbers" : "Show Aadhaar numbers", toggleAadhaar);
      add("Actions", "Export the review report", reports.dialog);
      add("Actions", `Turn letter and arrow keys ${keysOn ? "off" : "on"}`, () => { keysOn = !keysOn; draw(); });
      if (options.toggleTheme) add("Actions", "Light or dark mode", options.toggleTheme);
      add("Actions", "Close this file", closeFile);
      for (const [name, word] of TABS) if (name !== tab) add("Actions", `Open the ${word.toLowerCase()}`, () => showTab(name));
      add("Filter", `Show all pairs (${count(n.all)})`, () => showOnly({}));
      add("Filter", `Show Undecided (${count(n.undecided)})`, () => showOnly({ status: "undecided" }));
      for (const [value, word] of DECISIONS) add("Filter", `Show ${word} (${count(n[value])})`, () => showOnly({ status: value }));
      add("Filter", "Show pairs with a conflict", () => showOnly({ conflict: true }));
      add("Filter", "Show false positive candidates", () => showOnly({ joint: true }));
      for (const rule of starters) add("Rules, opens the preview", `${rule.name}: ${DECISION_WORD[rule.value]}`, () => { useRule(rule); showTab("rules"); });
      const words = typed.split(/\s+/);
      return all.filter((c) => words.every((w) => `${c.where} ${c.name}`.toLowerCase().includes(w)));
    }
    function openPalette() {
      paletteInput.value = "";
      drawPalette();
      show(palette);
      paletteInput.focus();
    }
    function drawPalette() {
      commands = findCommands(paletteInput.value);
      commandAt = 0;
      const wanted = numberIn(paletteInput.value.trim().toLowerCase());
      const rows = commands.map((c, i) => [
        (!i || commands[i - 1].where !== c.where) && h("li", { class: "pr-command-group", role: "presentation" }, c.where),
        h("li", { role: "option", id: `pairCommand${i}`, on: { click: () => runCommand(i) } }, h("span", {}, c.name), c.key && kbd(c.key))
      ]);
      paletteList.replaceChildren(...(rows.length ? rows.flat().filter(Boolean)
        : [h("li", { class: "pr-command-group", role: "presentation" }, /^\d+$/.test(wanted) ? `This file has no pair ${wanted}` : "Nothing found")]));
      markCommand();
    }
    function markCommand() {
      const rows = [...paletteList.children].filter((li) => li.getAttribute("role") === "option");
      rows.forEach((li, i) => {
        li.setAttribute("aria-selected", String(i === commandAt));
        if (i === commandAt) li.scrollIntoView({ block: "nearest" });
      });
      if (rows.length) paletteInput.setAttribute("aria-activedescendant", `pairCommand${commandAt}`);
      else paletteInput.removeAttribute("aria-activedescendant");
    }
    function runCommand(i) {
      const command = commands[i];
      if (!command) return;
      palette.close();
      command.run();
    }
    function onPaletteKey(event) {
      const by = { ArrowDown: 1, ArrowUp: -1 }[event.key];
      if (by && commands.length) {
        commandAt = (commandAt + by + commands.length) % commands.length;
        markCommand();
      }
      if (event.key === "Enter") runCommand(commandAt);
      if (by || event.key === "Enter") event.preventDefault();
    }

    // ---- keys. They never change a filter: on a list, letters and side arrows are kept from it.

    function onKey(event) {
      if (!isActive() || !session) return;
      const key = String(event.key).toLowerCase(), target = event.target || {}, command = event.ctrlKey || event.metaKey;
      // The browser's own "Save page" would write the customer values on screen to a file.
      if (command && key === "s") event.preventDefault();
      if (dialog.open || palette.open) return;
      const typing = target.tagName === "INPUT" && target.type !== "checkbox";
      if (command) {
        if (key === "k") { event.preventDefault(); openPalette(); }
        if (key === "s" && !event.repeat) saveDialog();
        if (key === "z" && !event.shiftKey && !typing) { event.preventDefault(); undo(); }
        return;
      }
      if (event.altKey || typing) return;
      // Holding Enter on a decision button would decide pair after pair.
      if (event.repeat && key === "enter") { event.preventDefault(); return; }
      if (key === "escape" && focusMode) { setFocusMode(false); return; }
      const arrow = { arrowleft: -1, arrowright: 1 }[key];
      // Arrow keys on a tab have moved to the next tab already (onTabKey).
      if (!keysOn || !PAIR_TABS.includes(tab) || (arrow && String(target.reviewKey).startsWith("tab:"))) return;
      if (target.tagName === "SELECT" && (arrow || /^\S$/.test(key))) event.preventDefault();
      if (tab !== "review" || (event.repeat && !arrow)) return;   // in the table no single pair is meant
      if (DECISION_KEYS[key]) decide(DECISION_KEYS[key]);
      else if (key === "u") decide(null);
      else if (key === "f") setFocusMode(!focusMode);
      else if (arrow) step(arrow);
      else return;
      event.preventDefault();
    }
    doc.addEventListener("keydown", onKey);

    // Reloading or closing the page loses the decisions: the browser asks first.
    if (options.window) options.window.addEventListener("beforeunload", (event) => {
      if (session && (saving || session.counts().changed)) { event.preventDefault(); event.returnValue = true; }
    });

    // A file dropped beside the drop area would replace this page and lose every decision.
    for (const name of ["dragover", "drop"]) {
      doc.addEventListener(name, (event) => {
        const types = event.dataTransfer ? [...(event.dataTransfer.types || [])] : [];
        if (!isActive() || !types.includes("Files")) return;
        event.preventDefault();
        if (name === "drop" && (session || form)) { say("Close this file before you open another one"); drawMessage(); }
      });
    }

    // ---- drawing

    function openScreen() {
      const zone = h("label", { class: "dropzone", on: {
        click: (event) => {
          if (!options.window || !options.window.showOpenFilePicker || pickerBlocked) return;   // the plain file field opens
          event.preventDefault();
          pick();
        },
        dragover: (event) => { event.preventDefault(); zone.classList.add("drag-over"); },
        dragleave: () => zone.classList.remove("drag-over"),
        drop: (event) => {
          event.preventDefault();
          zone.classList.remove("drag-over");
          dropped(event.dataTransfer);
        }
      } },
        h("input", { type: "file", accept: ".xls", key: "open", disabled: busy, on: { change: (event) => openFile(event.target.files[0]) } }),
        h("span", { class: "upload-symbol", "aria-hidden": true }, "\u2191"),
        h("strong", {}, "Drop a pair file here, or ", h("span", {}, "browse files")),
        h("span", { class: "dropzone-subtitle" }, "Excel 97-2003 (.xls) from MDM, with the sheets \"Sample Pairs\" and \"Score Counts\""));
      const point = (strong, text) => h("li", {}, h("strong", {}, strong), ` ${text}`);
      return [zone,
        h("p", { class: "pr-open-message", role: "status" }, openMessage),
        h("div", { class: "pr-facts" },
          h("div", {}, h("h2", {}, "What stays true"), h("ul", {},
            point("Nothing is uploaded.", "The file is read in this browser."),
            point("Only Same? can change.", "Customer values are read-only."),
            point("Nothing from the file is kept.", "The browser remembers only which labels you show, and their order."))),
          h("div", {}, h("h2", {}, "Saving"), h("ul", {},
            point("Edge and Chrome", "save to the file you opened, after asking for your permission."),
            point("Other browsers", "download a copy. The original is left alone."),
            point("Unsaved decisions", "are lost when the page is closed. You are asked first."))))];
    }

    function drawHead() {
      const n = session.counts(), done = n.all - n.undecided, rate = session.speed(), range = session.scoreRange();
      const total = session.scoreCounts && session.scoreCounts.totalMembers;
      const facts = [plural(n.all, "pair"), range && `scores ${scoreText(range[0])} to ${scoreText(range[1])}`,
        typeof total === "number" && `${count(total)} members in total`].filter(Boolean);
      const pace = !n.undecided ? "All pairs decided"
        : rate ? `About ${count(rate)} pairs an hour \u00b7 ${timeLeft(rate, n.undecided)} left` : `Speed shows after ${SPEED_MIN_DECISIONS} decisions`;
      head.replaceChildren(
        h("div", { class: "pr-file" },
          h("div", {}, h("h2", {}, fileName), h("p", {}, facts.join(" \u00b7 "))),
          h("div", { class: "pr-actions" },
            h("span", { class: `pr-save-state${n.changed ? " pr-unsaved" : ""}` }, stateText(n)),
            button("save", [handle ? "Save " : "Download a copy ", kbd("Ctrl S")], saveDialog,
              { class: "button-primary", disabled: saving || !unsavedPairs() }),
            button("undo", "Undo", undo, { disabled: !session.canUndo }),
            button("commands", ["Commands ", kbd("Ctrl K")], openPalette),
            button("rules", "How pairs are compared", rulesDialog),
            button("close", "Close file", closeFile))),
        ...(saveProblem ? [h("p", { class: "pr-notice" }, h("strong", {}, "Not saved."), ` ${saveProblem}`)] : []),
        h("div", { class: "pr-progress", role: "img", "aria-label": `${count(done)} of ${count(n.all)} pairs decided` },
          ["yes", "no", "maybe", "undecided"].filter((d) => n[d]).map((d) => h("i", { class: `pr-bar-${d}`, style: `flex:${n[d]}` }))),
        h("div", { class: "pr-progress-text" },
          h("strong", {}, `${count(done)} of ${count(n.all)} decided (${Math.floor((100 * done) / n.all)}%)`),
          DECISIONS.map(([d, word]) => badge(d, `${word} ${count(n[d])}`)), h("span", { class: "pr-pace" }, pace)));
    }

    // The bar is built once per file and then only updated, so typing in it is never interrupted.
    const bar = {};
    function filterBar() {
      const score = (key, label) => h("input", { type: "number", step: "0.5", "aria-label": label, placeholder: key,
        on: { input: (event) => setFilter({ [key]: numberOf(event.target.value) }) } });
      bar.status = [["all", "All"], ["undecided", "Undecided"], ...DECISIONS].map(([value, word]) => {
        const amount = h("span", { class: "pr-count" });
        const node = h("button", { type: "button", on: { click: () => setFilter({ status: value }) } }, word, " ", amount);
        return { value, node, amount };
      });
      bar.from = score("from", "Score from");
      bar.to = score("to", "Score to");
      bar.conflict = h("button", { type: "button", class: "pr-toggle", on: { click: () => setFilter({ conflict: !session.filter.conflict }) } }, "Has a conflict");
      bar.joint = h("button", { type: "button", class: "pr-toggle", title: "Joint or spouse names", on: { click: () => setFilter({ joint: !session.filter.joint }) } }, "False positive candidates");
      bar.by = h("select", { on: { change: (event) => setFilter({ by: event.target.value }) } },
        [["any", "Anyone"], ...Object.entries(DECIDED_BY)].map(([value, text]) => h("option", { value }, text)));
      bar.shown = h("span", { class: "pr-shown" });
      bar.clear = h("button", { type: "button", class: "button button-small button-secondary", on: { click: clearFilter } }, "Clear filters");
      bar.number = h("input", { type: "text", inputmode: "numeric", autocomplete: "off", "aria-label": "Pair number" });
      return [
        h("div", { class: "pr-group", role: "group", "aria-label": "Decision" }, bar.status.map((s) => s.node)),
        h("span", { class: "pr-range" }, "Score ", bar.from, " to ", bar.to), bar.conflict, bar.joint,
        h("label", {}, "Decided by ", bar.by), bar.shown, bar.clear,
        h("form", { class: "pr-goto", on: { submit: (event) => {
          event.preventDefault();
          if (bar.number.value.trim() && goTo(bar.number.value)) bar.number.value = "";
        } } }, h("span", { "aria-hidden": true }, "Go to pair"), bar.number,
          h("button", { type: "submit", class: "button button-small button-secondary" }, "Go"))
      ];
    }
    function drawFilters(shown) {
      const filter = session.filter, n = session.counts();
      for (const { value, node, amount } of bar.status) {
        node.setAttribute("aria-pressed", String(filter.status === value));
        amount.textContent = count(n[value]);
      }
      // Text that already means this limit, such as "12.", is left as typed.
      for (const key of ["from", "to"]) {
        if (numberOf(bar[key].value) !== filter[key]) bar[key].value = filter[key] === null ? "" : String(filter[key]);
      }
      bar.conflict.setAttribute("aria-pressed", String(filter.conflict));
      bar.joint.setAttribute("aria-pressed", String(filter.joint));
      bar.by.value = filter.by;
      bar.shown.textContent = session.filtered ? `${plural(shown, "pair")} shown` : "";
      bar.clear.hidden = !session.filtered;
    }

    // Aadhaar numbers show their last four digits until they are revealed. That is for this file only and never stored.
    const holdsAadhaar = () => labels.some((l) => l.role === "aadhaar" || l.role === "kyc");
    function toggleAadhaar() { revealed = !revealed; draw(); }

    function valueCell(row, member) {
      const value = row.values[member];
      if (isBlank(value)) return h("div", { class: "pr-value pr-blank", role: "cell", "data-member": member + 1 }, "blank");
      const role = row.result && row.result.role, marks = row.result ? rules.differenceMarks(row.result, role, ...row.values)[member] : [[String(value), false]];
      const parts = revealed || !row.result ? marks : rules.maskedMarks(marks, row.label.role, value);
      return h("div", { class: "pr-value", role: "cell", "data-member": member + 1 },
        parts.map(([text, marked]) => (marked ? h("mark", {}, text) : text)));
    }
    function gridRow(row) {
      const notes = nameNotes(row.result);
      return h("div", { class: `pr-row pr-row-${row.state}`, role: "row" },
        h("div", { class: "pr-label", role: "rowheader" }, row.label.text, row.label.name && h("small", {}, row.label.name)),
        valueCell(row, 0), valueCell(row, 1),
        h("div", { class: "pr-result", role: "cell" }, row.result && [evidence(row.state), row.result.note && h("small", {}, row.result.note)]),
        notes.length > 0 && h("div", { class: "pr-words", role: "cell" }, notes.map(([word, text]) => h("span", {}, h("b", {}, word), ` ${text}`))));
    }
    function noteLine(item) {
      const note = session.noteOf(item);
      return h("p", { class: "pr-mdm-note" }, h("span", {}, note ? `Note for the report: ${note}` : "The note for MDM was removed."),
        button("mdm-note", note ? "Remove the note" : "Add the note", () => setNote(item, !note)));
    }
    function pairCard({ list, item, at }) {
      const problem = !item.decision && PROBLEM_TEXT[item.pair.problem];
      // The place of a label among the key fields. A KYC column counts as the kind of ID it holds in this pair.
      const place = (l) => (l.fixed ? -1 : KEY_ROLES.indexOf(item.results[l.index].role));
      const keyRows = labels.filter((l) => place(l) >= 0).sort((a, b) => place(a) - place(b));
      const fact = (name, ...value) => h("span", { class: "pr-fact" }, name, h("b", {}, value));
      const time = item.time ? `, ${timeText(item.time)}` : "";
      return h("article", { class: `pr-card${compact ? " pr-compact" : ""}`, "aria-label": `Pair ${item.number}`, tabindex: "-1", key: "card" },
        h("div", { class: "pr-card-head" },
          h("h2", {}, `Pair ${item.number}`, h("small", {}, `${count(at + 1)} of ${count(list.length)}${session.filtered ? " shown" : ""}`)),
          fact("Score", scoreText(item.score)), fact("Decision", badge(item.decision)),
          item.decision && fact("Decided by", h("span", { class: "pr-by" }, `${DECIDED_BY[item.from]}${time}`)),
          h("div", { class: "pr-tools" },
            select("order", "Order", [["file", "As in the file"], ["mine", "My order"], ["differences", "Differences first"]], rowOrder, setRowOrder),
            group("density", "Row spacing", [["comfortable", "Comfortable"], ["compact", "Compact"]], compact ? "compact" : "comfortable",
              (value) => { compact = value === "compact"; draw(); }),
            button("labels", "Labels", labelsDialog),
            holdsAadhaar() && toggle("reveal", "Show Aadhaar", revealed, toggleAadhaar),
            suggestions.stripToggle(),
            toggle("focus", ["Focus ", keysOn && kbd("F")], focusMode, () => setFocusMode(!focusMode)))),
        h("div", { class: "pr-chips", role: "group", "aria-label": "Key fields" }, keyRows.map((l) => {
          const { state } = item.results[l.index];
          return h("span", { class: `pr-chip pr-chip-${state}` }, l.text, evidence(state));
        })),
        problem && h("p", { class: "pr-problem" }, `${problem} Your decision is written to both rows.`),
        h("div", { class: "pr-grid", role: "table", "aria-label": "Values of both members, read-only" },
          h("div", { class: "pr-row pr-row-head", role: "row" },
            ["Label", "Member 1", "Member 2", "Comparison"].map((t) => h("div", { role: "columnheader" }, t))),
          gridRows(item, labels, layout, rowOrder).map(gridRow)),
        suggestions.strip(item),
        item.joint && item.decision === "no" && noteLine(item),
        h("div", { class: "pr-bar" },
          button("previous", "\u2190", () => step(-1), { disabled: at === 0, "aria-label": "Previous pair" }),
          DECISIONS.map(([value, word]) => button(`decide:${value}`, [word, keysOn && kbd(word[0])], () => decide(value),
            { "aria-pressed": item.decision === value, class: `button-secondary pr-decide pr-decide-${value}` })),
          button("decide:none", ["Clear", keysOn && kbd("U")], () => decide(null), { disabled: !item.decision, class: "button-secondary pr-decide pr-decide-none" }),
          button("next", "\u2192", () => step(1), { disabled: at === list.length - 1, "aria-label": "Next pair" }),
          h("label", { class: "pr-option" }, h("input", { type: "checkbox", key: "go-to-next", checked: session.goToNext,
            on: { change: (event) => { session.goToNext = event.target.checked; } } }), " Go to next"),
          h("label", { class: "pr-option pr-keys" }, h("input", { type: "checkbox", key: "keys", checked: keysOn,
            on: { change: (event) => { keysOn = event.target.checked; draw(); } } }), " Letter and arrow keys"),
          dock));
    }

    // ---- the table

    function setTicked(items, on) {
      for (const item of items) { if (on) selected.add(item); else selected.delete(item); }
      draw();
    }
    function markSelected(items, value) {
      const undecided = items.filter((i) => !i.decision), decided = items.length - undecided.length, word = DECISION_WORD[value];
      const mark = (list) => {
        const changed = session.mark(list, value, now(), items.length > 1).length;
        selected.clear();
        if (changed) changedMany(`${plural(changed, "pair")} marked ${word}`);
        else { say(`Already marked ${word}`); draw(); }
      };
      if (!items.some((i) => i.decision && i.decision !== value)) { mark(items); return; }
      const single = items.length === 1, which = undecided.length ? `${count(decided)} of the ${count(items.length)}` : `All ${count(items.length)}`;
      ask(undecided.length ? "Some of these are already decided" : "Already decided",
        [h("p", {}, single ? "This pair already has a decision." : `${which} selected pairs already ${decided === 1 ? "has" : "have"} a decision.`)],
        [["Cancel"], [single ? "Change it" : `Change all ${count(items.length)}`, () => mark(items)],
          undecided.length > 0 && [`Mark only the ${count(undecided.length)} undecided`, () => mark(undecided), true]].filter(Boolean));
    }
    function namesCell(item, nameLabels) {
      const sides = [0, 1].map((side) => nameLabels.map((l) => {
        const values = item.pair.members.map((m) => m.values[l.index]);
        return isBlank(values[side]) ? [] : rules.differenceMarks(item.results[l.index], l.role, ...values)[side];
      }).filter((parts) => parts.length));
      return h("td", { class: "pr-names" }, sides.map((names) => (!names.length ? h("div", { class: "pr-blank" }, "blank")
        : h("div", {}, names.map((parts, i) => [i > 0 && " ", ...parts.map(([text, marked]) => (marked ? h("mark", {}, text) : text))])))));
    }
    const openPair = (item, where) => h("button", { type: "button", class: "pr-link", key: `${where}:${item.number}`,
      "aria-label": `Open pair ${item.number}`, on: { click: () => goTo(item.number) } }, item.number);
    function pairTable({ list }) {
      const nameLabels = labels.filter((l) => l.role === "name");
      const compared = TABLE_ROLES.map((role) => labels.find((l) => l.role === role)).filter(Boolean);
      const shown = list.slice(0, tableRows), ticked = list.filter((i) => selected.has(i)), more = Math.min(TABLE_STEP, list.length - shown.length);
      const all = h("input", { type: "checkbox", key: "select-all", checked: ticked.length === list.length,
        on: { change: (event) => setTicked(list, event.target.checked) } });
      all.indeterminate = ticked.length > 0 && ticked.length < list.length;
      const row = (item) => {
        const node = h("tr", { class: selected.has(item) && "pr-ticked" },
          h("td", { class: "pr-tick" }, h("input", { type: "checkbox", key: `tick:${item.number}`, "aria-label": `Select pair ${item.number}`,
            checked: selected.has(item), on: { change: (event) => setTicked([item], event.target.checked) } })),
          h("td", { "data-label": "Pair" }, openPair(item, "row")),
          h("td", { class: "pr-number", "data-label": "Score" }, scoreText(item.score)),
          nameLabels.length > 0 && namesCell(item, nameLabels),
          compared.map((l) => h("td", { "data-label": l.text, "data-state": item.results[l.index].state }, evidence(item.results[l.index].state))),
          h("td", {}, badge(item.decision)),
          h("td", { class: "pr-from" }, DECIDED_SHORT[item.from] || ""));
        node.reviewPair = item.number;
        return node;
      };
      return h("section", { "aria-label": "Pairs" },
        h("div", { class: "pr-action-bar", tabindex: "-1", key: "card" },
          h("label", { class: "pr-select-all" }, all, ` Select all ${plural(list.length, "pair")}${session.filtered ? " in this filter" : ""}`),
          ticked.length ? [
            h("strong", {}, `${plural(ticked.length, "pair")} selected`),
            h("div", { class: "pr-mark" }, DECISIONS.map(([value, word]) => button(`mark:${value}`, `Mark ${word}`, () => markSelected(ticked, value)))),
            button("clear-selection", "Clear selection", () => { selected.clear(); draw(); })
          ] : h("span", { class: "pr-hint" }, "Tick pairs to decide several at once."),
          dock),
        h("div", { class: "table-wrap" }, h("table", { class: "pr-table" },
          h("thead", {}, h("tr", {}, h("th", { scope: "col" }, h("span", { class: "visually-hidden" }, "Select")),
            ["Pair", "Score", nameLabels.length > 0 && "Names", ...compared.map((l) => l.text), "Decision", "Decided by"].filter(Boolean)
              .map((text) => h("th", { scope: "col", class: text === "Score" && "pr-number" }, text)))),
          h("tbody", {}, shown.map(row)))),
        more > 0 && h("div", { class: "pr-more" },
          button("show-more", `Show ${count(more)} more`, () => { tableRows += TABLE_STEP; draw(); }),
          h("span", {}, `${count(shown.length)} of ${count(list.length)} shown. Select all covers every pair in the filter, not only these.`)));
    }

    // ---- the rules

    function firstDraft() {
      const roles = labels.filter((l) => l.index !== undefined);
      const found = ["pan", "passport", "dob"].map((role) => roles.find((l) => l.role === role)).find(Boolean);
      return { value: "no", conditions: [found ? { column: found.index, test: "conflict" } : { column: "score", test: "max", value: null }] };
    }
    function useRule(rule) { draft = { value: rule.value, conditions: rule.conditions.map((c) => ({ ...c })) }; }
    function previewText({ matching, open }) {
      if (draft.conditions.some((c) => c.column === "score" && c.value === null)) return ["", "Enter a score to see the pairs."];
      if (!matching.length) return ["", "No pair matches this rule."];
      const matches = `${plural(matching.length, "pair")} ${matching.length === 1 ? "matches" : "match"}.`;
      if (!open.length) return ["", `${matches} All are already decided.`];
      const decided = matching.length - open.length;
      return [`${plural(open.length, "undecided pair")} would be marked ${DECISION_WORD[draft.value]}`,
        `${matches} ${decided ? `${count(decided)} already decided, left as they are.` : "None is decided yet."}`];
    }
    // Drawn apart from the conditions, so typing a score is never interrupted.
    const rulePreview = h("div", { class: "pr-preview" }), ruleActions = h("div", { class: "pr-rule-actions" });
    function drawPreview() {
      const found = session.preview(draft), [result, text] = previewText(found), { open } = found;
      const listed = open.slice(0, PREVIEW_PAIRS), rest = open.length - listed.length;
      rulePreview.replaceChildren(...[
        result && h("p", { class: "pr-preview-result" }, result), h("p", {}, text),
        listed.length > 0 && h("p", { class: "pr-preview-pairs" }, "Pairs ", listed.map((item) => [openPair(item, "preview"), " "]), rest > 0 && `and ${count(rest)} more`),
        rules.usesScore(draft) && h("p", { class: "pr-warning" }, "This rule uses the score. Its decisions stay out of the thresholds unless you include them there, because they would only repeat the score.")
      ].filter(Boolean));
      ruleActions.replaceChildren(button("rule-apply", open.length ? `Mark ${plural(open.length, "pair")} as ${DECISION_WORD[draft.value]}` : "Nothing to mark",
        applyDraft, { class: "button-primary", disabled: !open.length }), dock);
      return result || text;
    }
    function changeDraft(run) {
      run();
      draw();
      live.textContent = previewText(session.preview(draft))[0] || previewText(session.preview(draft))[1];
    }
    function applyDraft() {
      const marked = session.applyRule(draft, now()).length;
      if (marked) changedMany(`${plural(marked, "pair")} marked ${DECISION_WORD[draft.value]} by a rule`);
    }
    function undoRule(rule) {
      const cleared = session.undoRule(rule).length;
      if (cleared) changedMany(`${plural(cleared, "pair")} ${cleared === 1 ? "is" : "are"} undecided again`);
    }
    function conditionRow(condition, i) {
      const { conditions } = draft, isScore = condition.column === "score", name = (what) => `Condition ${i + 1}, ${what}`;
      const choose = (what, choices, chosen, run) => h("select", { key: `condition:${i}:${what}`, "aria-label": name(what),
        on: { change: (event) => changeDraft(() => run(event.target.value)) } },
        choices.map(([value, text]) => h("option", { value, selected: value === chosen }, text)));
      const field = choose("field", [["score", "Score"], ...columnNames.map((text, column) => [String(column), text])], String(condition.column), (value) => {
        if (value === "score") conditions[i] = { column: "score", test: "min", value: null };
        else conditions[i] = { column: Number(value), test: isScore ? "same" : condition.test };
      });
      const test = choose("test", isScore ? Object.entries(rules.SCORE_TESTS).map(([key, [text]]) => [key, `is ${text}`])
        : Object.entries(rules.RULE_TESTS).map(([key, [text]]) => [key, text]), condition.test, (value) => { condition.test = value; });
      field.value = String(condition.column);
      test.value = condition.test;
      return h("li", {}, h("span", { "aria-hidden": true }, i ? "and" : "If"), field, test,
        isScore && h("input", { type: "number", step: "0.5", key: `condition:${i}:score`, "aria-label": name("score"),
          value: condition.value === null ? "" : String(condition.value),
          on: { input: (event) => { condition.value = numberOf(event.target.value); live.textContent = drawPreview(); } } }),
        conditions.length > 1 && button(`condition:${i}:remove`, "\u2715", () => {
          changeDraft(() => conditions.splice(i, 1));
          keyed.get(`condition:${Math.min(i, conditions.length - 1)}:field`).focus();
        }, { "aria-label": `Remove condition ${i + 1}` }));
    }
    function addCondition() {
      const taken = draft.conditions.map((c) => c.column), free = columnNames.findIndex((_, column) => !taken.includes(column));
      changeDraft(() => draft.conditions.push(free < 0 ? { column: "score", test: "min", value: null } : { column: free, test: "same" }));
      keyed.get(`condition:${draft.conditions.length - 1}:field`).focus();
    }
    function rulesScreen() {
      const box = (title, ...content) => h("section", { class: "pr-rule-box" }, h("h2", {}, title), ...content);
      const used = session.rulesUsed();
      drawPreview();
      return h("div", { class: "pr-rules-screen" },
        h("section", { class: "pr-rule-box", tabindex: "-1", key: "card" }, h("h2", {}, "Mark pairs by a rule"),
          h("p", {}, "You see the pairs first. Pairs that already have a decision are never changed."),
          h("ul", { class: "pr-conditions" }, draft.conditions.map(conditionRow)),
          button("condition:add", "Add condition", addCondition, { disabled: draft.conditions.length >= rules.MAX_CONDITIONS }),
          h("div", { class: "pr-mark-as" }, h("span", { "aria-hidden": true }, "Mark as"),
            group("rule-value", "Mark as", DECISIONS, draft.value, (value) => changeDraft(() => { draft.value = value; }))),
          rulePreview, ruleActions),
        h("div", {},
          box("Starter rules", h("p", {}, starters.length ? "Opens the rule in the editor. Nothing is marked yet." : "No starter rule fits the columns of this file."),
            starters.length > 0 && h("ul", { class: "pr-rule-list" }, starters.map((rule, i) => h("li", {},
              h("span", {}, rule.name, h("small", {}, rules.ruleText(rule, columnNames))), badge(rule.value),
              button(`starter:${i}`, "Use", () => changeDraft(() => useRule(rule)), { "aria-label": `Use rule: ${rule.name}` }))))),
          box("Rules used on this file", used.length === 0 ? h("p", {}, "None yet.")
            : h("ul", { class: "pr-rule-list" }, used.map(({ rule, time, count: pairs }, i) => h("li", {},
              h("span", {}, rules.ruleText(rule, columnNames),
                h("small", {}, `${plural(pairs, "pair")}, ${timeText(time)}${rules.usesScore(rule) ? ", uses the score" : ""}`)),
              badge(rule.value), button(`rule-undo:${i}`, "Undo rule", () => undoRule(rule)))))),
          profileBox()),
        suggestions.ruleList(), suggestions.proposedList());
    }

    // ---- fields: what the columns hold and what the pairs are about

    const sameField = (a, b) => Boolean(a && b) && a.type === b.type && a.relative === b.relative;
    const suggested = (columns) => rules.fieldsOf(columns);
    function fieldState(i, usual) {
      const field = form.fields[i], given = Object.getOwnPropertyDescriptor(profile.fields, field.name);
      if (form.touched.has(i)) return "Changed by you";
      if (given && sameField(field, given.value)) return "From the client profile";
      if (!sameField(field, usual[i])) return "As you confirmed it before";
      return field.type === "other" ? NOT_RECOGNIZED : "Suggested from the name";
    }
    function setField(i, change) {
      form.fields[i] = { ...form.fields[i], ...change };
      form.touched.add(i);
      draw();
    }
    // Opens the screen again for the file under review.
    function openFields() {
      if (focusMode) setFocusMode(false);
      if (!form) form = { columns: session.columns, fields: [...session.fields], entity: session.entity, touched: new Set() };
      profileNote = "";
      showTab("rules");
    }
    function closeFields() {
      form = null;
      readingProfile = false;
      profileNote = "";
      message = null;
      draw();
    }
    function confirmFields() {
      const { fields, entity } = form, opening = !session;
      if (opening) {
        try {
          start(form);
        } catch (error) {
          session = null;
          openMessage = "The pairs of this file could not be compared. Nothing was changed.";
        }
      } else compareWith(fields, entity);
      confirmed = { ...confirmed, ...Object.fromEntries(fields.map(({ name, type, relative }) => [name, { type, relative }])) };
      profile = { ...profile, entity };
      form = null;
      message = null;
      if (!opening) say("The pairs were compared again. No decision was changed.");
      draw();
    }
    function fieldsScreen() {
      const usual = suggested(form.columns), states = form.columns.map((name, i) => fieldState(i, usual));
      const unknown = states.filter((s) => s === NOT_RECOGNIZED).length;
      return h("section", { class: "pr-rule-box pr-fields", tabindex: "-1", key: "card" }, h("h2", {}, "Check what the columns hold"),
        h("p", {}, form.file ? h("strong", {}, form.name) : h("strong", {}, fileName),
          `: ${plural(form.file ? form.file.pairs.length : session.items.length, "pair")}, ${plural(form.columns.length, "column")}. `,
          "The rules use the types below, never the column names. ",
          form.file ? "No rule has run yet." : "When you continue, the pairs are compared again. No decision changes."),
        unknown > 0 && h("p", { class: "pr-fields-unknown" }, `${plural(unknown, "column")} ${unknown === 1 ? "was" : "were"} not recognized. ${unknown === 1 ? "It is" : "They are"} compared as plain text until you choose a type.`),
        h("div", { class: "pr-rule-actions" },
          select("fields-entity", "The pairs are about", Object.entries(rules.ENTITIES).map(([id, e]) => [id, e.label]), form.entity,
            (value) => { form.entity = value; draw(); })),
        !rules.hasRules(form.entity) && h("p", { class: "pr-no-rules" }, options.suggest.GENERAL_NOTE),
        h("div", { class: "table-wrap" }, h("table", { class: "pr-fields-table" },
          h("thead", {}, h("tr", {}, ["Column", "Holds", "About another person", "Why"].map((text) => h("th", { scope: "col" }, text)))),
          h("tbody", {}, form.fields.map((field, i) => h("tr", {},
            h("th", { scope: "row" }, field.name),
            h("td", {}, h("select", { key: `field-type:${i}`, "aria-label": `What ${field.name} holds`, on: { change: (event) => setField(i, { type: event.target.value }) } },
              Object.entries(rules.FIELD_TYPES).map(([id, type]) => h("option", { value: id, selected: id === field.type }, type.label)))),
            h("td", {}, h("input", { type: "checkbox", key: `field-relative:${i}`, checked: field.relative, "aria-label": `${field.name} is about another person`,
              on: { change: (event) => setField(i, { relative: event.target.checked }) } })),
            h("td", { class: "pr-field-state" }, states[i])))))),
        h("p", {}, "Choose Not used to leave a column out. A column about another person, such as a father or a nominee, is shown but is no evidence."),
        h("div", { class: "pr-rule-actions" },
          button("fields-continue", "Continue", confirmFields, { class: "button-primary", disabled: readingProfile }),
          form.file ? button("fields-close", "Close file", closeFields) : button("fields-cancel", "Cancel", closeFields)),
        form.file && h("div", { class: "pr-rule-actions" }, h("span", {}, "Client profile: ", h("strong", {}, profile.name)), profileTools()),
        form.file && profileState(), form.file && dock);
    }

    // ---- client profile

    // Decisions stay as they are; the pairs are compared again and get new suggestions.
    function compareWith(fields, entity) {
      session.compareAgain(fields, entity);
      readColumns();
      const place = new Map(layout.map((l, i) => [l.key, i])), on = new Map(layout.map((l) => [l.key, l.on]));
      layout = labels.map((l) => ({ ...l, on: on.get(l.key) })).sort((a, b) => place.get(a.key) - place.get(b.key));
      suggestions.forget();
    }
    const rulesOn = () => profile.rules.on || [];
    // A cleaning rule changes what a comparison says, so then the pairs are compared again.
    function setRules(off, on) {
      const cleaned = rules.CLEANING.some((id) => on.includes(id) !== rulesOn().includes(id));
      profile = { ...profile, rules: profiles.rulesOf(off, on) };
      rules.useCleaning(on);
      if (cleaned) compareWith(session.fields, session.entity);
    }
    // The types of the profile win. A column it does not name keeps its type; without keep it gets the suggested one.
    function useProfile(next, keep) {
      const now = session || form, names = new Set(Object.keys(next.fields));
      const fields = profiles.fieldsFor(next, now.columns, keep ? now.fields : null), entity = next.entity || now.entity;
      profile = { ...next, entity };
      confirmed = keep ? Object.fromEntries(Object.entries(confirmed).filter(([name]) => !names.has(name))) : {};
      rules.useWords(profile.words);
      rules.useCleaning(rulesOn());
      if (session) { compareWith(fields, entity); return; }
      Object.assign(form, { fields, entity, touched: new Set([...form.touched].filter((i) => keep && !names.has(form.columns[i]))) });
    }
    async function loadProfile(file) {
      if (!file || readingProfile) return;
      const opened = session || form;
      readingProfile = true;
      draw();
      let next = null, reason = "It could not be read.";
      try {
        if (file.size > profiles.LIMITS.file) reason = "It is too large for a client profile.";
        else next = profiles.read(new TextDecoder("utf-8").decode(await file.arrayBuffer()));
        const wrong = next && next.rules.off.find((id) => !options.suggest.canSwitch(id));
        const unknown = next && (next.rules.on || []).find((id) => !options.suggest.isProposed(id));
        if (wrong) { next = null; reason = `It turns off ${wrong}, which this app does not have or cannot turn off.`; }
        else if (unknown) { next = null; reason = `It turns on ${unknown}, which this app does not have or cannot turn on.`; }
      } catch (error) {
        if (error && error.name === "PairProfileError") reason = error.message;
      }
      if ((session || form) !== opened) return;      // the pair file was closed meanwhile
      readingProfile = false;
      if (next) {
        useProfile(next, true);
        profileNote = "";
        say(`Client profile ${profile.name} loaded.${session ? " No decision was changed." : ""}`);
      } else profileNote = `${file.name} was not loaded. ${reason} Nothing changed.`;
      draw();
    }
    function saveProfile(name) {
      try {
        profile = { ...profiles.withFields(profile, session.fields), name: profiles.readName(name) };
        profileNote = "";
        download(profiles.fileName(profile.name), profiles.write(profile), "application/json");
        say(`Client profile ${profile.name} saved`);
      } catch (error) {
        if (!error || error.name !== "PairProfileError") throw error;
        profileNote = `The profile was not saved. ${error.message}`;
      }
      draw();
    }
    function profileDialog() {
      const name = h("input", { type: "text", maxlength: 80, value: profile.name, "aria-label": "Profile name", autocomplete: "off" });
      ask("Save client profile", [
        h("p", {}, "The profile holds the column names of this file, what they hold, what the pairs are about, the word lists of the rules, and the rules that are turned on or off. It holds no value of a pair and no decision."),
        h("label", { class: "pr-reviewer" }, "Profile name", name),
        h("p", {}, "It belongs to the client: keep it with the client's files.")
      ], [["Cancel"], ["Save", () => saveProfile(name.value), true]]);
    }
    function useDefault() {
      useProfile(profiles.defaultProfile(), false);
      profileNote = "";
      say(`The default profile is in use, with the suggested column types.${session ? " No decision was changed." : ""}`);
      draw();
    }
    function profileTools() {
      const now = session || form, types = suggested(now.columns), usual = profiles.defaultProfile();
      return [
        h("label", { class: "pr-report-file" }, "Load profile ", h("input", { type: "file", accept: ".json", key: "profile-open", disabled: readingProfile,
          on: { change: (event) => loadProfile(event.target.files[0]) } })),
        session && button("profile-save", "Save profile", profileDialog),
        button("profile-default", "Use the default", useDefault, { disabled: profile.name === usual.name && !profile.rules.off.length && !rulesOn().length &&
          now.entity === usual.entity && now.fields.every((field, i) => sameField(field, types[i])) })
      ];
    }
    const profileState = () => [
      readingProfile && h("p", { class: "pr-report-note pr-profile-busy" }, "Reading the profile"),
      profileNote && h("p", { class: "pr-report-note", role: "status" }, profileNote)];
    function profileBox() {
      return h("section", { class: "pr-rule-box pr-profile" }, h("h2", {}, "Client profile"),
        h("p", {}, "In use: ", h("strong", {}, profile.name), ". It says what the columns hold, what the pairs are about and which words the rules know. It stays until this page is reloaded; the browser does not store it."),
        h("p", {}, `The pairs are about: ${rules.ENTITIES[session.entity].label}. `, button("fields-open", "Columns and entity", openFields)),
        h("div", { class: "pr-rule-actions" }, profileTools()), profileState());
    }

    // What the other tabs get from this one.
    const kit = {
      h, button, badge, count, plural, select, toggle, rules, now, draw, saveReport, ask, dock, openPair, scoreText,
      document: doc, window: options.window, session: () => session, fileName: () => fileName,
      reportBase: () => fileName.replace(/\.xls$/i, "").replace(/_reviewed$/i, ""), stamp: options.report.stamp,
      keep: (key, node) => { node.reviewKey = key; keyed.set(key, node); },
      say: (text) => say(text), accept, reportBox: () => reports.box(),
      rulesOff: () => profile.rules.off, rulesOn, setRules, ruleId: options.suggest.ruleId, layerOf: options.suggest.layerOf,
      suggestion: (item) => suggestions.of(item), levelWord: options.suggest.LEVEL_WORD, ruleText: (rule) => rules.ruleText(rule, columnNames)
    };
    const thresholds = options.thresholds.createScreen(kit), suggestions = options.suggest.createScreen(kit), reports = options.report.createScreen(kit);

    function accept(list, moveOn, bulk) {
      const accepted = session.accept(list, suggestions.of, now(), moveOn, bulk);
      if (accepted.length) changedMany(accepted.length === 1 ? `Suggestion accepted for pair ${accepted[0].number}` : `${count(accepted.length)} suggestions accepted`);
    }

    function drawTabs() {
      tabs.replaceChildren(...(session ? TABS : []).map(([name, word]) => h("button", { type: "button", class: "result-tab", role: "tab",
        key: `tab:${name}`, "aria-selected": String(name === tab), tabindex: name === tab ? "0" : "-1", on: { click: () => showTab(name) } }, word)));
      if (session) {
        view.setAttribute("role", "tabpanel");
        view.setAttribute("aria-label", TABS.find(([name]) => name === tab)[1]);
      } else for (const name of ["role", "aria-label"]) view.removeAttribute(name);
    }
    // Redrawing removes the focused button; the new one takes the focus, or the pair does.
    function keepingFocus(paint) {
      const active = doc.activeElement, key = active && active.reviewKey;
      const inView = Boolean(key) && !dialog.open && !palette.open;
      paint();
      if (inView && !active.isConnected) {
        const again = keyed.get(key);
        const next = again && !again.disabled ? again : keyed.get("card") || keyed.get("open");
        if (next) next.focus({ preventScroll: true });
      }
    }
    // While a save runs, the pair itself is not drawn again: that could swallow a click on it.
    function drawState() { keepingFocus(() => { drawHead(); drawMessage(); }); }
    function draw() { keepingFocus(drawAll); }
    function drawAll() {
      keyed = new Map();
      host.classList.toggle("pr-open", Boolean(session || form));
      drawMessage();
      drawTabs();
      filters.hidden = Boolean(session) && !PAIR_TABS.includes(tab);
      if (!session) {
        head.replaceChildren();
        view.replaceChildren(...(form ? [fieldsScreen()] : openScreen()));
      } else {
        const now = session.view();
        drawHead();
        drawFilters(now.list.length);
        if (tab === "rules") view.replaceChildren(form ? fieldsScreen() : rulesScreen());
        else if (tab === "thresholds") {
          view.replaceChildren(thresholds.view());
          thresholds.place();                     // the chart needs the width it gets on the page
        } else if (tab === "suggestions") view.replaceChildren(suggestions.view());
        else if (tab === "accuracy") view.replaceChildren(suggestions.accuracy());
        else view.replaceChildren(now.item ? (tab === "table" ? pairTable : pairCard)(now) : h("div", { class: "pr-card pr-empty" },
          h("h2", {}, "No pairs match these filters"),
          h("p", {}, "Change or clear the filters to see pairs again."),
          button("clear-empty", "Clear filters", clearFilter), dock));
      }
    }
    draw();

    return {
      openFile,
      // Called when another screen is shown: nothing of this one may stay on top of it.
      leave() {
        if (dialog.open) dialog.close();
        if (palette.open) palette.close();
        if (focusMode) setFocusMode(false);
      }
    };
  }

  const api = {
    LAYOUT_KEY, createSession, timeLeft, labelsOf, applyLayout, layoutToSave, gridRows, nameNotes, copyName, mount
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfilePairReview = api;
})(typeof self !== "undefined" ? self : this);
