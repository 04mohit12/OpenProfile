// Sample Pair Manager: thresholds (section 6 of docs/design-pair-review.md).
// From the reviewed pairs and Score Counts it suggests the two MDM lines, clerical review and autolink,
// and shows what happens when they move. It never changes a decision and never writes to the pair file.
//
// The calculations take plain pairs, { score, decision } with decision "yes", "no", "maybe" or null, and
// counts, [{ score, frequency }] from the Score Counts sheet, or null when the file has none.
(function (root) {
  "use strict";

  // The rule for the suggested lines: Yes at least 95% from the autolink line up, No at least 95% below the
  // clerical review line, each with at least 10 reviewed pairs. All three can be changed on the screen.
  const RULE = { yes: 95, no: 95, atLeast: 10 };
  const NEAR = 1;                                 // how close to a line a pair must be for "near the line"
  const STEP = 0.5;                               // the lines move in half scores
  const BIG_STEP = 2;                             // Page Up and Page Down
  const MOST_BARS = 120;                          // a wider score range gets wider bars
  const ASSUMPTION = '"Frequency" in Score Counts is read as the number of pairs at that score in the whole population.';
  const KINDS = ["yes", "maybe", "no"];
  const WORD = { yes: "Yes", maybe: "Maybe", no: "No" };
  const SVG = "http://www.w3.org/2000/svg";

  const reviewedOf = (pairs) => pairs.filter((p) => p.decision && p.score !== null);
  const sumOf = (list, value) => list.reduce((sum, item) => sum + value(item), 0);
  const halfDown = (score) => Math.floor(score * 2 + 1e-9) / 2;

  // ---- the calculations

  function suggestLines(pairs, counts, rule) {
    const reviewed = reviewedOf(pairs);
    const known = counts && counts.length ? [...counts].sort((a, b) => a.score - b.score) : null;
    const measure = (part, word) => ({ pairs: part.length, hits: part.filter((p) => p.decision === word).length });
    // The share in each Score Counts band counts as often as the band has pairs; bands without reviewed pairs do not count.
    const weightedShare = (part, word) => {
      if (!known) return null;
      const bands = known.map((band, i) => ({ frequency: band.frequency,
        ...measure(part.filter((p) => p.score >= band.score && (i + 1 === known.length || p.score < known[i + 1].score)), word) }))
        .filter((band) => band.pairs);
      const total = sumOf(bands, (band) => band.frequency);
      return total ? (100 * sumOf(bands, (band) => band.frequency * band.hits / band.pairs)) / total : null;
    };
    const lineAt = (at, side, near, word) => {
      const part = reviewed.filter(side);
      return { at, ...measure(part, word), weighted: weightedShare(part, word), near: measure(part.filter(near), word) };
    };
    const enough = (line, share) => line.pairs >= rule.atLeast && 100 * line.hits >= share * line.pairs;

    let scores = [];
    if (known) scores = known.map((band) => band.score);
    else if (reviewed.length) {
      const ends = reviewed.map((p) => halfDown(p.score));
      for (let at = Math.min(...ends); at <= Math.max(...ends); at += STEP) scores.push(at);
    }
    let autolink = null, clerical = null;
    for (const at of scores) {
      if (!autolink) {
        const line = lineAt(at, (p) => p.score >= at, (p) => p.score < at + NEAR, "yes");
        if (enough(line, rule.yes)) autolink = line;
      }
      const line = lineAt(at, (p) => p.score < at, (p) => p.score >= at - NEAR, "no");
      if (enough(line, rule.no)) clerical = line;
    }
    return { autolink, clerical, cross: Boolean(autolink && clerical && clerical.at > autolink.at) };
  }

  // Below review, clerical review, autolink. A score on a line belongs to the area above it.
  function areas(pairs, counts, clerical, autolink) {
    const areaOf = (score) => (score >= autolink ? 2 : score >= clerical ? 1 : 0);
    const out = [0, 1, 2].map(() => ({ population: counts ? 0 : null, yes: 0, maybe: 0, no: 0 }));
    for (const { score, frequency } of counts || []) out[areaOf(score)].population += frequency;
    for (const { score, decision } of reviewedOf(pairs)) out[areaOf(score)][decision] += 1;
    return out;
  }

  function bars(pairs, counts) {
    const scores = [...pairs.map((p) => p.score).filter((s) => s !== null), ...(counts || []).map((c) => c.score)];
    if (!scores.length) return [];
    const low = scores.reduce((a, b) => Math.min(a, b)), high = scores.reduce((a, b) => Math.max(a, b));
    let size = STEP;
    const place = (score) => Math.floor(score / size + 1e-9);
    while (place(high) - place(low) + 1 > MOST_BARS) size *= 2;
    const first = place(low), out = [];
    for (let i = first; i <= place(high); i++) {
      out.push({ from: i * size, to: (i + 1) * size, yes: 0, maybe: 0, no: 0, population: counts ? 0 : null });
    }
    for (const { score, decision } of reviewedOf(pairs)) out[place(score) - first][decision] += 1;
    for (const { score, frequency } of counts || []) out[place(score) - first].population += frequency;
    return out;
  }

  // ---- text

  const scoreText = (score) => score.toFixed(1);
  // Cut, not rounded: 94.96% must not read as the 95% it does not reach.
  const cutShare = (hits, pairs) => Math.floor((1000 * hits) / pairs + 1e-9) / 10;
  const cut = (percent) => Math.floor(percent * 10 + 1e-9) / 10;
  const partText = (part, whole) => {
    if (!whole) return "0%";
    const share = (100 * part) / whole;
    return part && share < 0.1 ? "<0.1%" : `${Number(share.toFixed(1))}%`;
  };
  const autolinkRule = (rule) => `Lowest score from which at least ${rule.yes}% of the reviewed pairs are Yes`;
  const clericalRule = (rule) => `Highest score below which at least ${rule.no}% of the reviewed pairs are No`;
  const reportName = (fileName) => `${fileName.replace(/\.xls$/i, "").replace(/_reviewed$/i, "")}_thresholds`;
  const NO_LINE = "No score meets the rule yet";

  // ---- the tab

  // kit: what pair-review.js lends to its tabs.
  function createScreen(kit) {
    const { h, button, badge, count, plural } = kit;
    let state, facts, chart, parts, dragging, watcher = null;

    // In memory only, and gone with the file.
    const reset = () => { state = { own: false, clerical: 0, autolink: 0, include: false, noBulk: false, rule: { ...RULE } }; dragging = null; };
    reset();

    function collect() {
      const session = kit.session(), scoreCounts = session.scoreCounts;
      const byScoreRule = (item) => Boolean(item.decision) && item.byScore;
      const scoreRuled = session.items.filter(byScoreRule).length;
      const usable = session.items.filter((item) => item.decision && (state.include || !byScoreRule(item))), bulk = usable.filter((item) => item.bulk).length;
      const used = usable.filter((item) => !state.noBulk || !item.bulk), way = (value) => used.filter((item) => item.bulk === value).length;
      const kept = new Set(used);
      const pairs = session.items.map((item) => ({ score: item.score, decision: kept.has(item) ? item.decision : null }));
      const counts = scoreCounts && scoreCounts.scores.length ? scoreCounts.scores : null;
      const from = (source) => used.filter((item) => item.from === source).length;
      const list = bars(pairs, counts), suggested = suggestLines(pairs, counts, state.rule);
      facts = {
        pairs, counts, scoreRuled, suggested, bars: list, used: used.length, bulk, ways: { hand: way(false), bulk: way(true), unknown: way(null) },
        file: from("file"), person: from("person"), suggestion: from("suggestion"), rule: from("rule"),
        undecided: session.items.filter((item) => !item.decision).length,
        withoutScore: used.filter((item) => item.score === null).length,
        population: counts ? sumOf(counts, (c) => c.frequency) : null,
        low: list.length ? list[0].from : 0, high: list.length ? list[list.length - 1].to : 0
      };
      if (!state.own) {
        // Without a suggestion a line stands at the end of the scale, where it says nothing.
        state.autolink = suggested.autolink ? suggested.autolink.at : facts.high;
        state.clerical = suggested.clerical ? Math.min(suggested.clerical.at, state.autolink) : facts.low;
      }
    }

    function suggestionText(name, line, word) {
      if (!line) return [`${name}: no score meets the rule yet.`];
      const share = (part) => `${cutShare(part.hits, part.pairs)}%`;
      const direction = word === "yes" ? "from here up" : "below it";
      return [`${name} from `, h("strong", {}, scoreText(line.at)),
        `: ${count(line.hits)} of ${count(line.pairs)} reviewed pairs ${direction} are ${WORD[word]} (${share(line)}).`,
        line.weighted === null ? "" : ` Weighted by Score Counts: ${cut(line.weighted)}%.`,
        ` Within ${NEAR.toFixed(1)} of the line: ${line.near.pairs ? `${count(line.near.hits)} of ${count(line.near.pairs)}` : "no reviewed pairs"}.`];
    }

    function ruleInput(key, label, name, valid) {
      return h("label", {}, h("span", {}, label), h("input", {
        type: "number", key: `threshold-rule:${key}`, "aria-label": name, step: key === "atLeast" ? "1" : "any", min: "1", value: String(state.rule[key]),
        on: { change: (event) => {
          const text = String(event.target.value).trim(), number = Number(text);
          if (text === "" || !valid(number)) { event.target.value = String(state.rule[key]); return; }
          state.rule[key] = number;
          kit.draw();
        } }
      }));
    }
    function lineInput(which, label) {
      return h("label", {}, h("span", {}, label), h("input", {
        type: "number", key: `threshold-line:${which}`, "aria-label": label, step: String(STEP), min: String(facts.low), max: String(facts.high),
        value: scoreText(state[which]), on: { change: (event) => {
          const text = String(event.target.value).trim();
          if (text !== "" && Number.isFinite(Number(text))) setLine(which, Number(text));
          event.target.value = scoreText(state[which]);
        } }
      }));
    }

    function view() {
      collect();
      const { suggested, counts, scoreRuled } = facts;
      const box = (title, ...content) => h("section", { class: "pr-rule-box" }, h("h2", {}, title), ...content);
      const percent = (n) => Number.isFinite(n) && n > 0 && n <= 100, whole = (n) => Number.isInteger(n) && n >= 1;
      if (!facts.bars.length) {
        return h("div", { class: "pr-thresholds" }, h("section", { class: "pr-rule-box", tabindex: "-1", key: "card" }, h("h2", {}, "Thresholds"),
          h("p", {}, "No pair in this file has a score, so there is nothing to show.")));
      }
      parts = {
        areas: h("div", { class: "pr-areas" }), cross: h("p", { class: "pr-warning", hidden: true }),
        clerical: lineInput("clerical", "Clerical review from"), autolink: lineInput("autolink", "Autolink from"),
        back: button("threshold-back", "Back to suggested", () => { state.own = false; kit.draw(); })
      };
      chart = h("div", { class: "pr-chart" });
      const includeText = !scoreRuled ? "No pairs were decided by rules that use the score"
        : `Include ${plural(scoreRuled, "pair")} decided by rules that use the score${state.include ? "" : " (left out now: they would only repeat the score)"}`;
      return h("div", { class: "pr-thresholds" },
        h("section", { class: "pr-rule-box", tabindex: "-1", key: "card" }, h("h2", {}, "What if the lines moved?"),
          h("p", {}, counts ? "Drag a line, or type a score. The large numbers come from Score Counts, the rest from the pairs reviewed so far."
            : "Drag a line, or type a score. This file has no Score Counts in the usual layout, so only the reviewed pairs are shown."),
          h("div", { class: "pr-threshold-fields" }, parts.clerical, parts.autolink, parts.back),
          parts.cross, parts.areas,
          h("div", { class: "pr-legend" }, KINDS.map((kind) => badge(kind))),
          chart,
          counts && h("p", {}, `Assumption: ${ASSUMPTION}`),
          h("details", { class: "pr-threshold-table" }, h("summary", {}, "Show as a table"), scoreTable())),
        h("div", { class: "pr-threshold-side" },
          box("Reviewed pairs used",
            h("p", {}, `Based on ${plural(facts.used, "reviewed pair")}: ${count(facts.file)} already in the file, ${count(facts.person)} by a person, ${
              count(facts.suggestion)} from accepted suggestions, ${
              count(facts.rule)} by bulk rules. ${plural(facts.undecided, "undecided pair")} ${facts.undecided === 1 ? "is" : "are"} left out.`,
              facts.withoutScore > 0 && ` ${plural(facts.withoutScore, "reviewed pair")} without a score cannot be used.`),
            h("label", { class: "pr-check" }, h("input", { type: "checkbox", key: "threshold-include", checked: state.include && scoreRuled > 0, disabled: !scoreRuled,
              on: { change: (event) => { state.include = event.target.checked; kit.draw(); } } }), h("span", {}, includeText)),
            h("p", {}, `How they were decided: ${count(facts.ways.hand)} by hand, ${count(facts.ways.bulk)} in bulk, ${count(facts.ways.unknown)} not known.`),
            h("label", { class: "pr-check" }, h("input", { type: "checkbox", key: "threshold-bulk", checked: state.noBulk && facts.bulk > 0, disabled: !facts.bulk,
              on: { change: (event) => { state.noBulk = event.target.checked; kit.draw(); } } }),
              h("span", {}, facts.bulk ? `Leave out ${plural(facts.bulk, "pair")} decided in bulk` : "No pairs used here were decided in bulk")),
            facts.file > 0 && h("p", {}, `The .xls does not say who made the ${plural(facts.file, "decision")} already in it, so a score rule among them cannot be left out. Open the review report of this file on the Suggestions tab, if there is one.`)),
          box("Suggested lines",
            h("p", { class: "pr-suggested" }, suggestionText("Autolink", suggested.autolink, "yes")),
            h("p", { class: "pr-suggested" }, suggestionText("Clerical review", suggested.clerical, "no")),
            h("p", {}, `Autolink is the lowest score from which at least ${state.rule.yes}% of the reviewed pairs are Yes. Clerical review starts at the highest score below which at least ${
              state.rule.no}% are No. A Maybe counts against both. Each side needs ${plural(state.rule.atLeast, "reviewed pair")}.`),
            h("div", { class: "pr-threshold-fields" },
              ruleInput("yes", "Yes, at least %", "Autolink: Yes at least, in percent", percent),
              ruleInput("no", "No, at least %", "Clerical review: No at least, in percent", percent),
              ruleInput("atLeast", "Reviewed pairs, at least", "Reviewed pairs on each side, at least", whole))),
          box("Threshold report", h("p", {}, "A separate file. Never written into the MDM file. It holds scores and counts, no customer values."),
            h("div", { class: "pr-threshold-fields" },
              button("threshold-xlsx", "Threshold report (Excel)", () => report("xlsx")),
              button("threshold-csv", "Threshold report (CSV)", () => report("csv"))))));
    }

    function scoreTable() {
      const cells = (tag, list) => h("tr", {}, list.map((text) => h(tag, tag === "th" ? { scope: "col" } : {}, text)));
      return h("div", { class: "pr-threshold-scroll", tabindex: "0", role: "region", "aria-label": "Reviewed pairs and Score Counts by score" },
        h("table", {}, h("thead", {}, cells("th", ["Score from", "Yes", "Maybe", "No", "Score Counts"])),
          h("tbody", {}, facts.bars.map((b) => cells("td", [scoreText(b.from), ...KINDS.map((k) => count(b[k])), b.population === null ? "-" : count(b.population)])))));
    }

    // ---- the lines

    const crossing = () => !state.own && facts.suggested.cross;

    function setLine(which, score) {
      const inside = Math.max(facts.low, Math.min(facts.high, Math.round(score * 2) / 2));
      state[which] = which === "clerical" ? Math.min(inside, state.autolink) : Math.max(inside, state.clerical);
      state.own = true;
      showLines();
    }
    function onLineKey(which, event) {
      const steps = { ArrowLeft: -STEP, ArrowDown: -STEP, ArrowRight: STEP, ArrowUp: STEP, PageDown: -BIG_STEP, PageUp: BIG_STEP };
      const to = event.key === "Home" ? facts.low : event.key === "End" ? facts.high : event.key in steps ? state[which] + steps[event.key] : null;
      if (to === null || event.ctrlKey || event.metaKey || event.altKey) return;
      event.preventDefault();
      setLine(which, to);
    }

    // Everything that follows the lines, without drawing the chart again: a dragged line keeps the pointer.
    function showLines() {
      const { clerical, autolink } = state, list = areas(facts.pairs, facts.counts, clerical, autolink);
      const names = ["Below review: rejected", "Clerical review", "Autolink"];
      const ranges = [`below ${scoreText(clerical)}`, clerical === autolink ? "No scores" : `${scoreText(clerical)} to under ${scoreText(autolink)}`, `${scoreText(autolink)} and up`];
      parts.areas.replaceChildren(...list.map((area, i) => {
        const reviewed = sumOf(KINDS, (kind) => area[kind]), wrong = i === 0 ? area.yes : i === 2 ? area.no : 0;
        const unknown = area.population === null || (i === 1 && crossing());
        const note = i === 1 ? `${count(reviewed)} reviewed here` : !reviewed ? "No reviewed pairs here" : !wrong ? "No reviewed pair on the wrong side"
          : i === 0 ? `${count(wrong)} Yes would be lost` : `${count(wrong)} No would be linked wrongly`;
        return h("div", { class: "pr-area" }, h("h3", {}, names[i]), h("span", { class: "pr-area-range" }, ranges[i]),
          h("span", { class: "pr-area-count" }, unknown ? "-" : count(area.population)),
          h("span", { class: "pr-area-share" }, unknown ? "Not known" : `${partText(area.population, facts.population)} of Score Counts`),
          h("div", { class: "pr-area-reviewed" }, KINDS.map((kind) => badge(kind, `${WORD[kind]} ${count(area[kind])}`))),
          h("span", { class: wrong ? "pr-area-wrong" : "pr-area-note" }, note));
      }));
      parts.cross.hidden = !crossing();
      parts.cross.textContent = crossing() ? `The two suggested lines cross: autolink at ${scoreText(facts.suggested.autolink.at)}, clerical review at ${
        scoreText(facts.suggested.clerical.at)}. No review area can be suggested. Review more pairs near these scores, or ask for higher shares.` : "";
      for (const which of ["clerical", "autolink"]) parts[which].children[1].value = scoreText(state[which]);
      parts.back.disabled = !state.own;
      if (!chart.lines) return;
      const { x, width, left, right } = chart.place;
      for (const [which, handle] of Object.entries(chart.lines)) {
        const at = x(state[which]);
        // The two labels stand on the outer sides of their lines, so they never cover each other.
        let tag = which === "clerical" ? Math.max(0, at - TAG + 1) : Math.min(width - TAG, at - 1);
        if (which === "autolink") tag = Math.max(tag, Math.max(0, x(clerical) - TAG + 1) + TAG + 1);
        else tag = Math.min(tag, width - 2 * TAG - 1);
        handle.group.setAttribute("transform", `translate(${at} 0)`);
        handle.group.setAttribute("aria-valuenow", state[which]);
        handle.group.setAttribute("aria-valuetext", scoreText(state[which]));
        handle.tag.setAttribute("x", tag - at);
        handle.text.setAttribute("x", tag - at + TAG / 2);
        handle.text.textContent = `${which === "clerical" ? "Clerical" : "Autolink"} ${scoreText(state[which])}`;
      }
      chart.below.setAttribute("width", Math.max(0, x(clerical) - left));
      chart.above.setAttribute("x", x(autolink));
      chart.above.setAttribute("width", Math.max(0, width - right - x(autolink)));
    }

    // ---- the chart: reviewed pairs above, Score Counts below, one score scale

    const TAG = 78, HEIGHT = 312, UPPER = [44, 172], LOWER = [210, 280];   // [top, base] of the two parts

    // The top of a scale: a number whose half is easy to read as well.
    function niceTop(most, least) {
      const size = Math.max(most, least), power = 10 ** Math.floor(Math.log10(size));
      return [1, 2, 4, 6, 8, 10].map((n) => n * power).find((n) => n >= size);
    }
    const short = (n) => (n >= 1e6 ? `${Number((n / 1e6).toFixed(1))}M` : n >= 1000 ? `${Number((n / 1000).toFixed(1))}k` : String(n));

    function place() {
      if (!facts || !facts.bars.length || !chart) return;
      drawChart();
      showLines();
      const Observer = kit.window.ResizeObserver;
      if (watcher) watcher.disconnect();
      if (!Observer) return;
      watcher = new Observer(() => {
        if (!chart.isConnected || !chart.clientWidth || chart.clientWidth === chart.drawnFor) return;
        const active = kit.document.activeElement, held = active && active.reviewKey;
        drawChart();
        showLines();
        if (held && !active.isConnected && chart.lines) {
          const line = Object.values(chart.lines).find((l) => l.group.reviewKey === held);
          if (line) line.group.focus({ preventScroll: true });
        }
      });
      watcher.observe(chart);
    }

    function drawChart() {
      const svg = (tag, attributes, ...children) => {
        const node = kit.document.createElementNS(SVG, tag);
        for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
        node.append(...children);
        return node;
      };
      const list = facts.bars, left = 40, right = 6, width = Math.max(200, chart.clientWidth || 640), step = (width - left - right) / list.length;
      const size = list[0].to - list[0].from, x = (score) => left + ((score - facts.low) / size) * step;
      const text = (px, y, words, more) => svg("text", { x: px, y, ...more }, words);
      const reviewedTop = niceTop(Math.max(...list.map((b) => b.yes + b.maybe + b.no)), 4);
      const populationTop = niceTop(Math.max(...list.map((b) => b.population || 0)), 2);
      const bar = (kind, px, y, w, high, round) => {
        const r = round ? Math.min(3, w / 2, high) : 0;
        return svg("path", { class: `pr-fill-${kind}`, d: `M${px} ${y + high}V${y + r}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}V${y + high}Z` });
      };
      const below = svg("rect", { class: "pr-shade-below", x: left, y: 28, width: 0, height: LOWER[1] - 28 });
      const above = svg("rect", { class: "pr-shade-above", x: left, y: 28, width: 0, height: LOWER[1] - 28 });
      const marks = [below, above];
      for (const [[top, base], most] of facts.counts ? [[UPPER, reviewedTop], [LOWER, populationTop]] : [[UPPER, reviewedTop]]) {
        for (const part of [0, 0.5, 1]) {
          const y = base - part * (base - top);
          marks.push(svg("line", { class: part ? "pr-gridline" : "pr-axis", x1: left, x2: width - right, y1: y, y2: y }),
            text(left - 6, y + 4, short(most * part), { "text-anchor": "end" }));
        }
      }
      marks.push(text(left + 6, UPPER[0] - 6, "Reviewed pairs", { class: "pr-chart-title" }));
      marks.push(text(left + 6, LOWER[0] - 8, facts.counts ? "Score Counts (whole population)" : "No Score Counts", { class: "pr-chart-title" }));
      for (const b of list) {
        const w = Math.max(2, step - 2), px = x(b.from) + (step - w) / 2, kinds = KINDS.filter((kind) => b[kind]);
        let y = UPPER[1];
        kinds.forEach((kind, i) => {
          const high = (b[kind] / reviewedTop) * (UPPER[1] - UPPER[0]);
          y -= high;
          marks.push(bar(kind, px, y, w, Math.max(1, high - (i ? 2 : 0)), i === kinds.length - 1));
        });
        if (b.population) {
          const high = Math.max(1, (b.population / populationTop) * (LOWER[1] - LOWER[0]));
          marks.push(bar("population", px, LOWER[1] - high, w, high, high > 4));
        }
      }
      // Whole scores under the chart, as many as fit.
      const perScore = step / size, every = [1, 2, 4, 5, 10, 20, 50, 100, 200, 500, 1000].find((n) => n * perScore > 24) || 1000;
      for (let score = Math.ceil(facts.low / every) * every; score < facts.high; score += every) {
        marks.push(text(x(score), LOWER[1] + 16, String(score), { "text-anchor": "middle" }));
      }
      marks.push(text(width - right, HEIGHT - 1, "Score", { "text-anchor": "end" }));

      const line = (which, label) => {
        const tag = svg("rect", { class: "pr-line-tag", y: 2, width: TAG, height: 20, rx: 3 }), words = svg("text", { y: 16, "text-anchor": "middle" });
        const node = svg("g", { class: "pr-line", role: "slider", tabindex: "0", "aria-label": label, "aria-valuemin": facts.low, "aria-valuemax": facts.high },
          svg("rect", { class: "pr-line-grip", x: -12, y: 0, width: 24, height: LOWER[1] }), svg("line", { y1: 22, y2: LOWER[0] - 24 }),
          svg("line", { y1: LOWER[0] - 3, y2: LOWER[1] }), tag, words);
        node.addEventListener("keydown", (event) => onLineKey(which, event));
        node.addEventListener("pointerdown", (event) => {
          if (event.button) return;
          event.preventDefault();
          dragging = which;
          node.setPointerCapture(event.pointerId);
          node.focus({ preventScroll: true });
        });
        kit.keep(`threshold:${which}`, node);
        return { group: node, tag, text: words };
      };
      dragging = null;
      const lines = { clerical: line("clerical", "Clerical review from"), autolink: line("autolink", "Autolink from") };
      const tip = h("div", { class: "pr-tip", hidden: true });
      const picture = svg("svg", { viewBox: `0 0 ${width} ${HEIGHT}`, height: HEIGHT, role: "group", "aria-label": "Reviewed pairs and Score Counts by score" },
        ...marks, lines.clerical.group, lines.autolink.group);
      const stop = () => { dragging = null; };
      picture.addEventListener("pointermove", (event) => {
        const frame = picture.getBoundingClientRect(), px = event.clientX - frame.left, py = event.clientY - frame.top;
        if (dragging) { tip.hidden = true; setLine(dragging, facts.low + ((px - left) / step) * size); return; }
        const b = px >= left ? list[Math.floor((px - left) / step)] : null;
        tip.hidden = !b || py < 24 || py > LOWER[1];
        if (tip.hidden) return;
        tip.replaceChildren(h("strong", {}, `Score ${scoreText(b.from)} to under ${scoreText(b.to)}`),
          h("span", {}, `Reviewed: ${KINDS.map((kind) => `${WORD[kind]} ${count(b[kind])}`).join(", ")}`),
          b.population !== null && h("span", {}, `Score Counts: ${count(b.population)}`) || "");
        tip.style.left = `${Math.max(0, Math.min(width - tip.offsetWidth, px + 14))}px`;
        tip.style.top = `${Math.max(0, py - 60)}px`;
      });
      picture.addEventListener("pointerup", stop);
      picture.addEventListener("pointercancel", stop);
      picture.addEventListener("lostpointercapture", stop);
      picture.addEventListener("pointerleave", () => { tip.hidden = true; });
      Object.assign(chart, { lines, below, above, place: { x, width, left, right }, drawnFor: chart.clientWidth });
      chart.replaceChildren(picture, tip);
    }

    // ---- the report: scores and counts, never a customer value

    function reportRows() {
      const { suggested, counts, bars: list } = facts, { rule, clerical, autolink } = state;
      const header = (...names) => names.map((value) => ({ value, style: "header" }));
      const round = (n) => (n === null ? "" : cut(n)), when = new Date(kit.now()), two = (n) => String(n).padStart(2, "0");
      const line = (name, found) => (found ? [name, found.at, found.pairs, found.hits, cutShare(found.hits, found.pairs), round(found.weighted), found.near.pairs, found.near.hits]
        : [name, NO_LINE]);
      const parts3 = areas(facts.pairs, counts, clerical, autolink);
      const area = (name, i, from, to) => [name, from, to, parts3[i].population === null ? "" : parts3[i].population,
        parts3[i].population === null || !facts.population ? "" : Number(((100 * parts3[i].population) / facts.population).toFixed(1)), ...KINDS.map((kind) => parts3[i][kind])];
      return [
        [{ value: "Threshold report", style: "title" }],
        ["File", kit.fileName()],
        ["Made", `${when.getFullYear()}-${two(when.getMonth() + 1)}-${two(when.getDate())} ${two(when.getHours())}:${two(when.getMinutes())}`],
        [],
        header("Reviewed pairs", "Value"),
        ["Reviewed pairs used", facts.used],
        ["Already in the file", facts.file],
        ["By a person", facts.person],
        ["From accepted suggestions", facts.suggestion],
        ["By bulk rules", facts.rule],
        ["Decided by hand", facts.ways.hand],
        ["Decided in bulk", facts.bulk ? `${plural(facts.bulk, "pair")}, ${state.noBulk ? "left out" : "included"}` : "None"],
        ["Hand or bulk not known", facts.ways.unknown],
        ["Undecided pairs, left out", facts.undecided],
        ["Decided by rules that use the score", facts.scoreRuled ? `${plural(facts.scoreRuled, "pair")}, ${state.include ? "included" : "left out"}` : "None"],
        ...(facts.withoutScore ? [["Reviewed pairs without a score, not used", facts.withoutScore]] : []),
        [],
        header("Rule", "Value"),
        ["Autolink rule", autolinkRule(rule)],
        ["Clerical review rule", clericalRule(rule)],
        ["Reviewed pairs on each side, at least", rule.atLeast],
        [],
        header("Suggested line", "From score", "Reviewed pairs", "Agree", "Agree %", "Agree %, weighted by Score Counts", `Reviewed within ${NEAR.toFixed(1)}`, `Agree within ${NEAR.toFixed(1)}`),
        line("Suggested autolink", suggested.autolink),
        line("Suggested clerical review", suggested.clerical),
        ...(suggested.cross ? [["Note", "The two suggested lines cross, so no review area can be suggested"]] : []),
        [],
        ["Lines moved by hand", state.own ? "Yes" : "No"],
        header("Area", "From score", "To under", "Pairs in Score Counts", "% of Score Counts", "Reviewed Yes", "Reviewed Maybe", "Reviewed No"),
        area("Below review", 0, "", clerical),
        area("Clerical review", 1, clerical, autolink),
        area("Autolink", 2, autolink, ""),
        [],
        ["Assumption", counts ? ASSUMPTION : "This file has no Score Counts in the usual layout"],
        [],
        header("Score from", "Yes", "Maybe", "No", "Score Counts"),
        ...list.map((b) => [b.from, b.yes, b.maybe, b.no, b.population === null ? "" : b.population])
      ];
    }
    function report(type) {
      const rows = reportRows(), name = `${reportName(kit.fileName())}.${type}`;
      kit.saveReport(name, [{ name: "Thresholds", rows, widths: [40, 24, 16, 22, 18, 34, 18, 18], freezeRows: 0 }]);
    }

    return { view, place, reset };
  }

  const api = { RULE, ASSUMPTION, suggestLines, areas, bars, createScreen };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.OpenProfilePairThresholds = api;
})(typeof self !== "undefined" ? self : this);
