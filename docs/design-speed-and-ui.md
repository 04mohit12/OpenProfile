# Design: faster browser profiler and a simpler page

Status: proposal for review. Nothing in the app has changed. All timings come from
synthetic files; no real data was used.

## 1. How it was measured

- Files: a generated 26-column doctor master (codes, names, emails, phones, dates,
  numbers, flags, free text; 1% exact repeated rows; placeholders, spaces, case and
  format noise), CRLF, written with Polars. Sizes 50 MB (205,480 rows), 300 MB and
  800 MB.
- Harness: the unmodified `browser-profiler.js` served from a local server and run in
  headless Edge on this laptop (8 cores). A wrapper around `conn.query` times every
  query and files it under a stage by its call site. Peak memory is the browser's
  private bytes.
- Variants: single pass, multi-pass (`{ multipass: true }`), threaded (cross-origin
  isolated page, coi bundle), and the two exact speed fixes below (`--fast`). Every
  variant's `result` JSON was compared field by field with the single-thread run.
- Scripts (scratchpad, not in the repo): `make_synth.py`, `bench.py`, `harness.html`.

## 2. Stage timings

Today's engine, one thread. Seconds and share of the profile time (engine start
excluded). 800 MB is multi-pass only: single pass is limited to 300 MB, and an 800 MB single-pass
run was not made.

| Stage | 50 MB single | 50 MB multi | 300 MB single | 300 MB multi | 800 MB multi |
|---|---|---|---|---|---|
| Placeholders for relationships (per column) | 13.8 (20%) | 14.3 (19%) | 69.7 (25%) | 70.8 (29%) | 174.9 (30%) |
| Relationships: build hashed table (rc) | 6.5 (9%) | 7.5 (10%) | 51.8 (19%) | 42.7 (17%) | 108.5 (19%) |
| Patterns (masks) | 8.9 (13%) | 9.6 (13%) | 36.3 (13%) | 30.3 (12%) | 63.5 (11%) |
| Basic stats (counts, nulls, lengths, top values) | 5.2 (7%) | 6.8 (9%) | 22.8 (8%) | 19.2 (8%) | 43.9 (8%) |
| Relationships: rule counts | 6.2 (9%) | 2.9 (4%) | 14.4 (5%) | 12.0 (5%) | 29.2 (5%) |
| Relationships: copy checks | 13.1 (19%) | 13.0 (17%) | 16.2 (6%) | 11.2 (5%) | 11.6 (2%) |
| Load (read CSV) | 2.6 (4%) | 3.3 (4%) | 16.8 (6%) | 7.8 (3%) | 15.3 (3%) |
| Multi-pass: re-read column groups | - | 3.2 (4%) | - | 6.5 (3%) | 33.1 (6%) |
| Repeated rows | 0.7 (1%) | 2.0 (3%) | 5.3 (2%) | 8.3 (3%) | 16.6 (3%) |
| Trimmed distinct values | 2.2 (3%) | 2.3 (3%) | 11.5 (4%) | 9.3 (4%) | 21.0 (4%) |
| Text quality | 3.3 (5%) | 2.9 (4%) | 9.1 (3%) | 7.4 (3%) | 14.3 (2%) |
| Cleaned lengths | 2.2 (3%) | 1.9 (3%) | 7.6 (3%) | 6.8 (3%) | 15.9 (3%) |
| Group values | 0.8 (1%) | 0.9 (1%) | 4.8 (2%) | 3.6 (1%) | 9.6 (2%) |
| Flags, types, numbers, dates, validation | 2.5 (4%) | 2.5 (3%) | 6.6 (2%) | 5.4 (2%) | 11.2 (2%) |
| Keys (single and combined) | under 0.1 | under 0.1 | under 0.1 | under 0.1 | under 0.1 |
| Relationships: evidence test and other | 1.0 (1%) | 0.6 (1%) | 4.1 (1%) | 3.5 (1%) | 8.0 (1%) |
| JavaScript between queries, cleanup | 0.5 (1%) | 1.0 (1%) | 1.1 (0%) | 0.7 (0%) | 0.7 (0%) |
| **Total, wall clock** | **69.7** | **74.8** | **278.0** | **245.5** | **577.3** |
| Engine start (not in total) | 1.1 | 3.7 | 3.7 | 4.5 | 3.2 |
| Peak browser memory | 1.13 GB | 0.72 GB | 2.18 GB | 1.40 GB | 2.30 GB |

Notes:
- Multi-pass gives the same result as single pass (compared field by field: 0
  differences at 50 and 300 MB), and at 300 MB it is faster and uses 36% less memory.
- Keys cost nothing (they reuse per-column counts). Relationship work (the
  placeholder scan, which runs inside the column loop, plus the relationship step)
  is the biggest block: 56 to 58% of the time at every size.
- The placeholder scan reads every row of every eligible column to find values like
  `NA` or `9999999999`, even when the column has none: 25 full scans, the single
  largest cost at every size.

## 3. Progressive results

The column loop finishes every column's numbers before keys start, and the key and
relationship steps only read those results. So the page can show columns as soon as
the loop ends, with no change to any number.

| State | Shown | Placeholder |
|---|---|---|
| Reading | Top bar with file name and size, progress line "Read file" | Tabs shown but empty |
| Columns | Progress "Columns n of N"; nothing else changes yet (columns are computed one by one; showing half a table invites wrong reads) | |
| Columns done, keys and relationships running | Overview cards (rows, columns, completeness, repeated rows), column issues in Top issues, the whole Columns tab with drill-down | Row key card: skeleton "checking..."; Relationships tab: "checking..."; a line in Top issues says key and relationship issues follow |
| Complete | Key card, relationship issues merged into Top issues by the same ranking, Relationships tab count | Progress line goes away |
| Cancelled after columns | Column results stay, marked "Keys and relationships not checked" | Save and export allowed, the export says so |

Rules:
- One new callback, `onPartial(result)`, called once after the column loop with the
  same `result` object minus `key_analysis` and `relationships` (both `undefined`, not
  `null`, so "not checked yet" is never confused with "none found").
- The final result is built exactly as now. A test compares the final object with
  and without the callback: identical.
- Save, Compare and Export wait for the complete result (buttons disabled with
  "after the profile finishes"), so a saved profile is always whole.
- Show rows and All values work during the key step only if they queue behind it
  (one connection). Simpler first version: they wait, with "available when checks
  finish".

## 4. Multi-threaded DuckDB-WASM

**What it needs**

| Need | Our state |
|---|---|
| Page is cross-origin isolated: `Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Embedder-Policy: require-corp` on the HTML | Not sent. One middleware in `backend/app/main.py` next to `NO_CACHE` would add them to `/` and static files |
| Every cross-origin resource sends CORS or `Cross-Origin-Resource-Policy: cross-origin` | Only jsdelivr is cross-origin. It sends `Access-Control-Allow-Origin: *` and `Cross-Origin-Resource-Policy: cross-origin` on the module, the coi wasm, the coi worker and the pthread worker (checked) |
| DuckDB-WASM coi bundle | 1.32.0 ships it (`duckdb-coi.wasm`, `duckdb-browser-coi.worker.js`, `duckdb-browser-coi.pthread.worker.js`). `selectBundle` picks it when `crossOriginIsolated` is true |
| Workers from a blob | The pthread worker must be wrapped in a same-origin blob (`importScripts`), as we already do for the main worker; pass it to `db.instantiate(mainModule, pthreadWorker)` then `db.open({ maximumThreads })` |

**What breaks, and the fix**

- Reading the file: with threads > 1, a query that reads the registered file fails
  with "No HTML5 file registered with name input.csv" (the browser file handle lives
  in one worker; the other threads cannot see it). This also explains the note in
  `loadEngine` about a 101-column file returning 0 rows.
  - Tried: `SET threads = 1` around queries that read the file. Works in a short
    probe, but in a real run `SET threads = 1` hangs for ever once a query has run on
    8 threads (seen at the first load, 3 runs). Not usable.
  - Works: register the file as a buffer (`registerFileBuffer`, the whole file copied
    into engine memory) instead of a file handle. Every thread can read it; results
    identical (below). Cost: one extra copy of the file in memory, so this cannot
    reach the 800 MB to 1 GB range (the browser engine has a 4 GB memory ceiling).
- Engine download: the coi wasm is fetched and compiled on first use, about 7 s
  on this laptop the first time (cached after).
- Login, API calls: same origin, not affected by COEP.
- Downloads (Excel export, saved profiles): blob URLs from the page, not affected.
- Anything embedded later from another site (fonts, analytics, an iframe) must send
  CORP/CORS or it stops loading. Today there is none.
- Browsers: measured on Edge only. Firefox and Safari were not tested. Keep the current
  single-thread path as the fallback whenever `crossOriginIsolated` is false or the
  coi bundle fails to start.
- Memory: threads raise peak memory (each thread has its own buffers). Measured
  below: 2.01 GB at 8 threads against 1.13 GB today on 50 MB.

**Measured speed-up** (same files, results compared field by field):

| File, mode | Today (1 thread) | 2 threads | 8 threads | Results |
|---|---|---|---|---|
| 50 MB, single pass | 69.7 s, 1.13 GB | 173.2 s, 1.41 GB | 205.5 s, 2.01 GB | identical (0 differences) |

Threaded is **2.5 to 3 times slower**, and needs more memory. Every stage got slower,
not just the load: placeholders 13.8 -> 48.0 s, rc build 6.5 -> 30.3 s, patterns
8.9 -> 25.8 s (8 threads). Our profile is hundreds of small queries, one column at a
time; the thread start-up and the shared-memory build cost more than they save. An
earlier probe showed about 2x on one large in-memory query (a regex over all rows:
5.5 -> 2.5 s), which is not what the profiler does.
Larger files were not run threaded: at 3x slower and with a file copy in memory,
they would take longer and reach the memory ceiling sooner.

**Verdict: do not adopt.** It confirms the note in `loadEngine`. Keep one thread.

## 5. Ranked options

Gain measured on synthetic files, results compared field by field with today's
engine (0 differences in every run listed).

| # | Option | Measured gain | Effort | Risk |
|---|---|---|---|---|
| 1 | **Skip the placeholder scan for a column with no placeholder value.** Check the column's distinct values (already in `u`) first; scan all rows only if one is a placeholder | With 2: 50 MB 69.7 -> 58.7 s (-16%), peak memory 1.13 -> 0.61 GB; 300 MB multi-pass 245.5 -> 191.4 s (-22%) | Small: a few lines in `placeholderValues` | Low; engine-internal, same results. Node cross-check stays green |
| 2 | **Placeholders as a list literal in relationship text** (`list_contains([...], x)` instead of `x IN (SELECT x FROM ph WHERE c = i)`) | Measured together with 1: copy checks 13.1 -> 7.4 s at 50 MB | Small: a few lines in `relationships` | Low |
| 3 | **Progressive results**, with the placeholder scan moved from the column loop to the start of the relationship step (it is only used there) | Total time unchanged. Column results appear at about 42% of the total instead of 100%: from the stage sums, about 29 s of 70 s (50 MB), 105 s of 246 s (300 MB), 245 s of 577 s (800 MB) | Medium: `onPartial` callback, new UI states (section 3), the move | Low for results (keys and relationships only read the column results); UI must keep Save/Compare/Export until done |
| 4 | **Use multi-pass from a lower size** (today single pass up to 300 MB) | 300 MB: 278.0 -> 245.5 s (-12%) and 2.18 -> 1.40 GB (-36%). 50 MB: multi-pass is 7% slower. The best switch-over point lies between them; not measured | Tiny: one constant, after a 100 and 150 MB run | Low; same results at 50 and 300 MB |
| 1+2+4 | Combined, 300 MB | 278.0 -> 191.4 s (**-31%**), 2.18 -> 1.40 GB | Small | Low |
| 5 | Multi-threaded DuckDB-WASM | **2.5 to 3 times slower** (section 4) | Large: headers, buffer registration, fallback | High: hangs with mixed thread settings, file copy in memory, browser differences |

Not measured, worth a look after 1 to 4 (from the stage table):
- The rc build for relationships (9 to 19%) hashes 21 columns over the distinct rows in
  one query; building it from the per-column codes already computed could cut it.
- Patterns (11 to 17%): 4 queries per column; one query with all masks could do it.

Recommended order: 1+2 (one small change, biggest measured gain), then 3 (biggest
perceived gain), then 4 after the 100/150 MB runs. Drop 5.

## 6. Page audit

Every section of the current page, in order. "Move" means it keeps working, somewhere
else.

| Part | Now | Recommendation | Why |
|---|---|---|---|
| Sidebar: brand | Top left | Keep, in top bar | Identity |
| Sidebar: Overview / Column explorer / Upload dataset | Buttons that only scroll | Done 2026-12-22 (`feature/pair-review`): the sidebar now switches modules, Profiling and Sample Pair Manager | Duplicates the page; scrolling is not navigation |
| Sidebar: "Profiling workspace" status and footnote | Bottom of sidebar | Remove | Decoration; states nothing about the file |
| Topbar: breadcrumb | "Workspace / Overview" | Remove | One page; tabs say where you are |
| Topbar: signed-in email, Sign out, avatar | Top right | Move into More menu | Needed rarely; email stays visible in the menu |
| Topbar: theme toggle | Top right | Move into More menu | Rare |
| Page heading: eyebrow, h1 "Data profile", subtitle | Above everything | Remove once a file is loaded; keep a short h1 on the upload screen | The file name is the heading |
| "+ New dataset" in page heading | Always | Remove (duplicate) | Same as New file in the dataset heading |
| Upload: kicker, h2, paragraph, STEP 01 chip | Big panel | Shrink: before a file, a plain drop area with one line; after, a "New file" button | Steps are decoration; the panel pushes results down |
| Upload: privacy note (files stay in the browser) | Under dropzone | Keep, one line | Real reassurance |
| Upload: Delimiter select | Shown when unsure | Keep | Needed |
| Upload: Open saved profile | Link under dropzone | Keep on upload screen; also in More menu | Used to reopen work |
| Upload: progress bar | Under buttons | Move to the progress line under the top bar | Visible while results arrive |
| Excel sheet picker (STEP 02) | Under upload | Keep, without the chip | Needed for Excel |
| Dataset heading: icon, ACTIVE DATASET, file name, meta, origin | Results top | Shrink into the top bar | Same facts, one line |
| "Profile complete" tag | Dataset heading | Remove; the progress line disappearing says it | Redundant |
| "Saved profile" tag | Dataset heading | Keep in top bar meta ("saved profile, 12 Dec") | Tells the user nothing is live |
| Save profile, Compare..., Export to Excel | Buttons | Export stays a button; Save and Compare move to More | Export is the common action |
| "+ New dataset" (newFileButton) | Dataset heading | Keep as "New file" | Needed |
| Save form (values or counts, warning, label) | Inline panel | Keep as a dialog; warning text behind an info link | Rare; shorter |
| 4 metric cards | Results | Keep, add Row key card; feet link to the tab | Core summary |
| Changes since baseline panel | Above key panel | Move to Compare tab, shown only with a baseline | Not relevant otherwise |
| "How changes are rated" table | Inside changes panel | Move behind info link | Long reference text |
| Row key panel | Above explorer | Move: headline on Overview card, details (chips, near-key table) in Relationships tab | Short answer first |
| Relationships panel (Copies, Same information, Placeholders, Rules, Exceptions, Tendencies) | Above explorer, all open | Move to Relationships tab, each group collapsed with a count; exceptions group open | Long; most users want the exceptions |
| RULE_EXPLANATION and the relationships tooltip note | Under heading | Move behind info link | Long reference text |
| Possible duplicate records panel | Above explorer | Move to Duplicates tab; only the start button until run | Optional, slow, on demand |
| Explorer: kicker, h2, paragraph, count badge | Columns panel | Shrink to the tab label with count | Repeated text |
| Explorer: search, type filter, sort | Toolbar | Keep; add "With issues" filter and "Most issues" sort | Faster route to problems |
| Explorer table: Column, Type, Nulls, Distinct, Completeness, Change | Table | Keep; replace Nulls with Issues count; Change column only with a baseline | Issues is what people scan for |
| Pane divider, Expand | Explorer/inspector | Keep | Works |
| Inspector: type mark, badges, comment | Top | Keep; comment becomes the one-line summary | Key reading |
| Inspector: relations, since-baseline | Top | Keep (since-baseline only with baseline) | Context |
| Inspector: completeness bar, 8 detail cards | Top | Shrink to 6 compact figures | Less height |
| Format validation, Dates, Uniqueness, Text quality, Patterns, Numbers | Always open | Keep, as collapsible sections, open only those with an issue | Height |
| Issues with Show rows (drill-down panel) | Inside inspector | Keep; first section | It is the action people come for |
| Data quality note | Under drill-down | Remove | Generic text that repeats the comment |
| Top values (+ All values) | Bottom | Keep, collapsible | Used |
| Results message | Under grid | Keep | Errors |
| Page footer | Bottom | Remove | Decoration |
| Sign-in "Good to know" notes | Sign-in screen | Keep, behind "About" link | Not in the way of signing in, but long |

Nothing that works is deleted from the code: every feature above that is not
decoration or a proven duplicate moves.

## 7. Proposed layout

Mock-up: `docs/mockups/simple-layout.html` (open in a browser; state switcher at the top;
URL options `?theme=dark&state=done&baseline=1&tab=columns&col=email`). It uses the
app's own `styles.css`, so the tokens are the current ones.

- Top bar: brand, file name with rows, columns and where it was profiled, then
  New file, Export to Excel, More (Save profile, Compare, Open saved profile, theme,
  sign out with the email).
- Progress line while running (section 3).
- Tabs: Overview, Columns (count), Relationships (count of rules with exceptions),
  Duplicates, Compare (only with a baseline).
- Overview: 4 cards (rows, columns, completeness, row key), then Top issues and a
  short facts column (repeated rows, relationships, how the file was read).
- Top issues: built only from figures already in the profile, using the same
  signals as the Excel comment (`profile-export.js comment()`), plus rule exceptions
  and key status. Problems first (invalid values, missing values, ambiguous dates,
  rule exceptions), then warnings; within each, most rows first. Eight shown, "Show
  all". Each column name opens Columns with that column inspected.
- Columns: explorer and inspector side by side; at 375 px the list fills the screen
  and the inspector opens over it with "All columns" to go back.
- Relationships: one summary line, then collapsed groups with counts.
- Duplicates: one paragraph and the start button; results as today once run.
- Compare: significant changes first, "Show all", rating rules behind an info link.
- Info links open a small dialog; reference tables live there.

## 8. Open questions for review

1. Tabs or one long page with collapsed sections? The mock-up uses tabs; a long page
   keeps Ctrl+F across everything.
2. Should Top issues include warnings at all, or problems only with a "warnings" link?
3. Switch-over size for multi-pass (option 4): run 100 and 150 MB first, or keep 300 MB?
4. Progressive results: move the placeholder scan out of the column loop (option 3),
   so columns show at about 42% of the time instead of about 61 to 73%?
