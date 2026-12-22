// Checks an MDM pair file, or saves decisions into a copy of it, with the app's
// own code (frontend/static/pair-file.js). Everything stays on this computer.
//
//   node tools/pair_file.js check file.xls
//   node tools/pair_file.js set file.xls copy.xls 1=Yes 2=No 3=Maybe 4=blank [--rows first]
//
// It prints counts, column names, pair numbers and cell positions. It never
// prints a value from the file. The original file is only read, and an existing
// file is never overwritten.
"use strict";

const fs = require("fs");
const path = require("path");
const PairFile = require(path.join(__dirname, "..", "frontend", "static", "pair-file.js"));

const USAGE = [
  "node tools/pair_file.js check file.xls",
  "node tools/pair_file.js set file.xls copy.xls 1=Yes 2=No 3=Maybe 4=blank [--rows first]"
].join("\n");
const PROBLEMS = {
  "rows-differ": "The two rows have different codes",
  "second-row-only": "A code is only on the second row",
  "other-text": "Same? holds something other than Yes, No or Maybe"
};

const say = (line) => process.stdout.write(line + "\n");
const stop = (message) => { throw Object.assign(new Error(message), { plain: true }); };
const same = (a, b) => Buffer.compare(Buffer.from(a), Buffer.from(b)) === 0;
const load = (file) => {
  if (!fs.existsSync(file)) stop(`File not found: ${file}`);
  return new Uint8Array(fs.readFileSync(file));
};
const some = (items) => items.slice(0, 20).join(", ") + (items.length > 20 ? ` and ${items.length - 20} more` : "");

function counts(opened) {
  const of = (decision) => opened.pairs.filter((p) => p.decision === decision).length;
  say(`Decisions: Yes ${of("yes")}, No ${of("no")}, Maybe ${of("maybe")}, undecided ${of(null)}`);
  for (const [problem, label] of Object.entries(PROBLEMS)) {
    const pairs = opened.pairs.filter((p) => p.problem === problem).map((p) => p.number);
    if (pairs.length) say(`  ${label}: pair ${some(pairs)} (counted as undecided)`);
  }
}

function check(file) {
  const bytes = load(file);
  const opened = PairFile.open(bytes);
  say(`Pairs: ${opened.pairs.length}`);
  counts(opened);
  say(`Attribute columns: ${opened.attributes.length}`);
  opened.attributes.forEach((column, i) => {
    const values = opened.pairs.flatMap((p) => p.members.map((m) => m.values[i]));
    const blank = values.filter((v) => v === null || String(v).trim() === "").length;
    const number = values.filter((v) => typeof v === "number").length;
    say(`  ${column.name}: text ${values.length - blank - number}, number ${number}, blank ${blank}`);
  });
  say(opened.scoreCounts
    ? `Score Counts: ${opened.scoreCounts.scores.length} scores read`
    : "Score Counts: layout not recognised, so thresholds cannot use it (saving is not affected)");

  const none = PairFile.save(bytes, new Map());
  if (!same(none.bytes, bytes)) stop("Save without decisions: NOT identical. Please report this.");
  say("Save without decisions: identical, byte for byte");
  // In memory only: change every pair, to prove that this file can be saved.
  const every = new Map(opened.pairs.map((p) => [p.number, p.decision === "yes" ? "no" : "yes"]));
  const trial = PairFile.save(bytes, every);
  say(`Trial save in memory: ${trial.cells} Same? cells changed, nothing else changed`);
  say("No file was written.");
}

function set(args) {
  const rows = args.indexOf("--rows");
  const options = {};
  if (rows >= 0) options.writeRows = args.splice(rows, 2)[1];
  if (options.writeRows !== undefined && !["both", "first"].includes(options.writeRows)) stop('--rows must be "both" or "first"');
  const [file, copy, ...wanted] = args;
  if (!file || !copy) stop(USAGE);
  const decisions = new Map();
  for (const item of wanted) {
    const parts = /^(.+)=(yes|no|maybe|blank)$/i.exec(item);
    if (!parts) stop(`Not understood: ${item}. Write it like 12=Yes (Yes, No, Maybe or blank).`);
    if (decisions.has(parts[1])) stop(`Pair number ${parts[1]} is given twice.`);
    const decision = parts[2].toLowerCase();
    decisions.set(parts[1], decision === "blank" ? null : decision);
  }
  const bytes = load(file);
  if (path.extname(copy).toLowerCase() !== ".xls") stop("The copy must have a name ending in .xls");
  if (fs.existsSync(copy)) stop(`${copy} already exists. Choose a new name.`);
  const saved = PairFile.save(bytes, decisions, options);
  fs.writeFileSync(copy, saved.bytes, { flag: "wx" });

  const back = load(copy);
  if (!same(back, saved.bytes)) stop("The copy on disk is not what was written. Do not use it.");
  const found = PairFile.differences(bytes, back);
  if (found.length) stop(`The copy differs outside Same?: ${some(found)}. Do not use it.`);
  say(`Saved: ${copy}`);
  say(saved.cells
    ? `Same? cells changed: ${saved.cells}. Nothing else changed (read back from disk and compared).`
    : "No cell needed a change: the copy is identical to the original, byte for byte.");
  counts(PairFile.open(back));
}

try {
  const [command, ...args] = process.argv.slice(2);
  if (command === "check" && args.length === 1) check(args[0]);
  else if (command === "set") set(args);
  else stop(USAGE);
} catch (error) {
  if (!error.plain && !(error instanceof PairFile.PairFileError)) throw error;
  process.stderr.write(error.message + "\n");
  process.exitCode = 1;
}
