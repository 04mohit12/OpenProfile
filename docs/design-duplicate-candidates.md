# Design: duplicate candidates

**Status:** approved 2026-12-11 with four additions (below). Build in progress.
Mock-up: `docs/mockups/duplicate-candidates.html`. It runs on synthetic data and shows the prototype's real output. To see it, serve the repo folder, or open the file in a browser that loads `../../frontend/static/styles.css`.

**Changes in this revision:**
- The user chooses the ID to compare against; the merged ID is suggested.
- New reverse check: possible over-merges.
- Stricter grades for a shared contact.
- PAN conflicts listed apart.
- Specialty lowers the grade.
- The split message.
- Measured memory for profiling then duplicates on a 395 MB file.
- Build plan and tests updated.

**Additions at approval:**
- IDs with more than 50 rows are not skipped silently: they are listed with their row counts, "check by hand" (section 6).
- All thresholds live in one constants object, `DUPLICATE_THRESHOLDS`, shown in the panel as "How matches are graded" (section 4).
- Duplicates are CSV/browser only for now. Excel shows a message; there is no Python implementation (section 8).
- The last build step is a masked validation on real files the user names, then a stop for review and tuning (section 12).

## Goal
Find groups of rows in one file that are probably the same doctor or customer, even when no single identity value repeats exactly. Examples:
- "Dr. Rajesh Kumar Sharma", "DR R.K. SHARMA" and "Sharma Rajesh Kumar" with mobiles `9876501234` and `+91 98765 01234`;
- the same person under two IDs.

The reverse is also checked: **one ID holding rows of different people** (a wrong merge).

Relationships already shows "Possible duplicates (one identity, several IDs)" when an identity value is exactly equal, e.g. pan -> mdmid. This feature adds fuzzy names, normalised contacts and grouping.
- The main finding is **groups under different IDs**; groups already under one ID are shown as already merged.
- The second finding is **IDs whose rows have nothing linking them**.

## Where it runs
- **CSV/TXT (browser engine):** DuckDB-WASM in the user's browser. The file never leaves the laptop.
  - This is a separate step after profiling: a "Find duplicates" button in a new panel below Column relationships.
  - It runs in a **fresh DuckDB engine**: the profiling engine is shut down first and the file is read again with only the chosen columns. Section 2 has the measurements that led to this.
- **Excel: not for now.** The panel shows "Duplicate check works on CSV files. Save the sheet as CSV to use it." There is no server or Python implementation, so there is nothing to keep in step between engines.
- The rules (sections 1-6) live in one browser module, `duplicate-rules.js`, tested in Node (section 8).

## 1. Columns used
Columns are found from their names, using the same word lists as Relationships (`REL_IDENTITY_WORDS`, `REL_GEOGRAPHY_WORDS`). A column is only used if most of its values have the right shape.

| Role | Name words | Shape check (at least 50% of non-empty values, `column_shape`) | Use |
|---|---|---|---|
| Name | `name` (not `file_name` or similar); or first/middle/last name columns, joined | letters | matching |
| Mobile | mobile, mob, phone, contact_no, cell | 10 digits after normalising | blocking + evidence |
| Email | email, mail | `x@y.z` | blocking + evidence |
| PAN | pan | `AAAAA9999A` | blocking + evidence; different PANs veto a match |
| PIN / zip | pin, pincode, zip, zipcode, postal | `^[1-9][0-9]{5}$` (India); other zips: kept as text | name blocking + evidence |
| Specialty | speciality, specialty, spec | - | evidence against: a different specialty lowers the grade (section 4) |
| City, state | city, state | - | shown only; city replaces PIN in name blocking when there is no PIN column |
| Address | address, addr, line1 | - | **off by default**; supporting evidence only (section 3) |
| **Compare against (ID)** | user's choice; suggested as below | non-empty for 90% or more | already merged / different IDs; over-merge check (section 6) |

**Choosing the ID ("Compare against"):**
- **Candidates:**
  - a column whose name has an ID word (`id`, `code`, `no`, `number`), or the key the Keys panel found;
  - non-empty for 90% or more of rows;
  - not used for another role (mobile, email, PAN, PIN, a name part and so on).
- **Suggested:** the candidate whose name has a merge word: `final`, `golden`, `gold`, `master`, `survivor`, `surviving`, `merged`, `winner`, `parent`.
  - "mdm" alone is not a merge word, because both IDs in an MDM extract usually have it.
  - With no merge word, the Keys panel's key is suggested; failing that, the first candidate.
- **Example:** in an extract with `finalmdmid` (the ID after merging) and `mdmid` (before merging), `finalmdmid` is suggested.
  - The screen says: "suggested: finalmdmid looks like the merged ID (its name has "final")".
  - `mdmid` is shown as a second column in the group tables, so both IDs are visible.
- **Why it matters:** compared against the pre-merge `mdmid`, every row has its own ID. Duplicates the MDM already merged then appear as "different IDs", and the over-merge check finds nothing.
- The choice is a dropdown at the top of the panel and in "Columns used", with "(none)".
- **With "(none)":**
  - groups are listed without the merged/different split;
  - the over-merge check does not run;
  - the panel says why.

**Other rules:**
- The "Columns used" panel shows each role with a column picker. Any role can be set to "(none)". The user runs it again after changing them.
- At least a name plus one of mobile, email, PAN or PIN is needed; otherwise the panel explains why it cannot run.

## 2. Blocking, cost and memory
Comparing every pair is impossible: 15 lakh rows make 1.1 trillion pairs. Only rows that share a **blocking key** are compared.

| Key | Built from | Cap |
|---|---|---|
| `M` + mobile | normalised valid mobile | 10 rows |
| `E` + email | normalised valid email | 10 rows |
| `P` + PAN | valid PAN | 10 rows |
| `N` + PIN + first letters | PIN plus the first letter of each word of the sorted name: "RAJESH KUMAR SHARMA" and "R K SHARMA" both give `KRS` | 100 rows |

- **Why first letters:** exact names, swapped word order, initials and most typos keep the same first letters, so they land in one block.
  - A first try used the name's 2 rarest words instead. On 15 lakh rows it made 3 times as many pairs (12.4 million against 4.1 million), took twice as long and used 1.5 times the memory, with the same recall.
  - When there is no PIN column, city takes the place of PIN.
- **Caps:** a block over its cap is skipped and listed under "Not used as evidence". The panel shows the value for contact keys and "N name blocks over 100 rows" for name blocks.
  - A contact value on more than 10 rows is a clinic switchboard or placeholder, not a person.
  - Pairs from a skipped block can still be found through another key.
- **Placeholders** are dropped before blocking, reusing `is_relationship_placeholder()` / `relationship_placeholder_expr()`: `PLACEHOLDER_VALUES`, dummy words, one digit 5+ times. The shape checks drop more: `1234567890` is not a valid mobile (it starts with 1), and `noemail@...` is rejected by the dummy-word rule.
- Pairs are deduplicated: a pair found by several keys is scored once, and the keys are kept as `via`.

### Measured: profiling, then duplicates, in one tab (395 MB file)
**Test file:** synthetic and doctor-like, built to the size of the real 15-lakh extract.
- 15,00,000 rows, 395 MB, 26 columns (263 bytes per row).
- Columns: mdmid, finalmdmid, name, mobile, email, PAN, address, PIN, city, state, specialty, and 15 filler columns (dates, registration numbers, hospital).
- Planted:
  - 50,064 duplicates (30% already under one finalmdmid);
  - 14,174 relatives or colleagues (same surname and email, or same mobile and PIN);
  - 14,516 wrong merges (a row given an unrelated row's finalmdmid);
  - 300 clinic and placeholder phones.

**Method:**
- The real `browser-profiler.js` and the duplicates prototype, run in headless Edge on this laptop.
- The renderer's private bytes and working set were sampled every second, with the page marking each phase.
- Three modes were run:
  - **A, same engine:** profile, then duplicates in the profiling engine. `profileOnce` already drops its tables and the file at the end.
  - **B, fresh engine:** profile, then shut the engine down (`cancel()`, which terminates the worker), start a new one and run duplicates.
  - **C, duplicates alone:** for comparison.

**Results** (GB of the browser tab's renderer, sampled each second; no run crashed):

| Mode | Profiling peak | Between steps | Duplicates peak | Time: profiling + duplicates | Windows peak commit |
|---|---|---|---|---|---|
| A: same engine | 2.82 | 2.81 (engine keeps its heap) | **3.19** | 192 s + 58 s | 5.24 |
| B: fresh engine | 2.81 | 0.32 after restart (1 s) | **2.19** | 199 s + 54 s | 5.24 |
| C: duplicates alone | - | - | 2.17 | 58 s | 3.83 |

**What this shows:**
- **Both fit on this file.** Duplicates never set a new Windows peak: 5.24 GB, from profiling, in both A and B. It is the commit Windows records for the tab, including brief spikes the 1-second samples miss and reserved WASM pages.
- **In A, duplicates start from profiling's heap.** DuckDB-WASM memory never shrinks, so the tab sits at 2.8 GB when duplicates start and ends at 3.2 GB. That is 0.4 GB above profiling, against the engine's limit of about 3.1 GiB of WASM memory.
- **In B, the restart gives the heap back.** `cancel()` terminates the worker: the tab drops to 0.32 GB in 1 second, and duplicates then peak at 2.19 GB, about 1 GB below A. The cost is reading the file again (about 5 s of the 54 s).
- **The real file needs more margin.** Profiling the real 390 MB extract peaks at 3.2 GB in Task Manager, against 2.8 GB here. Wider columns or bigger blocks than the synthetic file would push mode A towards the limit first.

**Decision: duplicates always run in a fresh engine (mode B).**
- The panel's button shuts down the profiling engine, starts a new one (1 s) and reads only the chosen columns.
- Profiling's result is already on screen and does not need the engine.
- A new helper, `restartEngine()`, does this. Profiling a new file starts its own engine as today.
- The duplicates step drops its tables at the end, like `profileOnce`.

**Time on 15 lakh rows** (mode B, 54 s):
- read 4 s, normalise 11 s, blocking keys 4 s, pairs 7 s;
- scoring 21 s for 4.1 million candidate pairs;
- grouping 3 s, over-merge check 2 s.

**Blocks on 15 lakh rows:**

| Kind | Pairs kept | Values over cap |
|---|---|---|
| Name + PIN | 40,86,497 | 173 blocks over 100 rows (30,880 rows) |
| Mobile | 48,053 | 274 numbers over 10 rows (44,605 rows; the largest on 480 rows) |
| Email | 42,096 | 0 |
| PAN | 22,623 | 0 |

## 3. Matching
**Name normalisation:**
1. Upper case; remove apostrophes; every other non-letter becomes a space; collapse spaces.
2. Drop titles as whole words: DR, DOCTOR, MR, MRS, MS, MISS, SMT, SHRI, SRI, KUM, PROF.
3. Sort the words. "KUMAR RAJESH" and "RAJESH KUMAR" both become `KUMAR RAJESH`.

**Name similarity, the measure:**
- **Jaro-Winkler similarity** of the two normalised, sorted names, from 0 to 1, rounded to 3 decimals.
  - DuckDB's `jaro_winkler_similarity`, in the browser engine.
  - The defaults are standard: prefix bonus 0.1 per letter, for up to 4 letters.
- **Thresholds:** "same name" is 1.000; "similar name" is **0.92 or more**; with the same PAN, 0.85 or more is enough.
- **Initials match:**
  - one name has one-letter words;
  - the sorted first letters of all words are equal;
  - every full word of the shorter name is in the other.
  - So "R K SHARMA" fits "RAJESH KUMAR SHARMA". The Jaro-Winkler score of such a pair is low (0.643), so this rule is needed.
- **Measured scores and known limits:**

| Pair (after normalising) | Score |
|---|---|
| RAJESH SHARMA / RAKESH SHARMA | 0.959 |
| PATEL RAJESH / PATEL RAKESH | 0.967 |
| ANITHA KRISHNAN / ANITA KRISHNAN | 0.944 |
| IRFAN MOHAMMED SHAIKH / IRFAN MOHD SHAIKH | 0.938 |
| NAIR RAMESH / NAIR SURESH | 0.905 |
| KAPOOR RITU / MALHOTRA RITU | 0.698 |
| ANIL MEHTA / MEHTA SUNITA | 0.618 |

  - A score of 0.92 is **necessary but not sufficient**. Two different doctors one letter apart (Rajesh / Rakesh) score 0.959, above any useful threshold. So a similar (not equal) name never makes a strong link with one contact alone (section 4).
  - MOHD / MOHAMMED is caught when the PAN agrees. An abbreviation table is v2.

**Contacts:**
- **Mobile:** keep digits only. 12 digits starting `91`, or 11 starting `0`, become the last 10. Valid if `^[6-9][0-9]{9}$` and not one repeated digit.
- **Email:** trim and lower case; valid shape; no dummy words.
- **PAN:** upper case; valid `^[A-Z]{5}[0-9]{4}[A-Z]$`.
- **PIN:** `^[1-9][0-9]{5}$`.
- A contact counts as evidence only if its block was within the cap. A switchboard number never makes two doctors "the same".

**Specialty:**
- Normalised like names: upper case, letters only, words sorted.
- **"Different specialty"** means:
  - both are filled;
  - the Jaro-Winkler score is below 0.85;
  - and neither specialty's words are all contained in the other's.
- **Measured scores:**
  - CARDIOLOGY / CARDIOLOGIST 0.930 (same); PAEDIATRICS / PEDIATRICS 0.913 (same);
  - CARDIOLOGY / DERMATOLOGY 0.801 (different); ENT / ONCOLOGY 0.486 (different);
  - GYNAECOLOGY / OBSTETRICS AND GYNAECOLOGY 0.540: the score alone says different, but the word rule makes it the same;
  - NEUROLOGY / NEUROSURGERY 0.872 counts as the same. This errs towards keeping a link, which is the safe side for a rule that only lowers grades.
- Specialty is never positive evidence: an equal specialty does not raise a grade.

**Address (optional, off by default):** normalised like names (sorted words). "Similar address" is a Jaro-Winkler score of 0.85 or more. It appears in the reason and can lift a name + PIN pair to "possible" when the name is only similar. It never makes a pair strong.

## 4. Scoring
Each candidate pair gets one grade. The first matching rule wins:

| # | Rule | Grade | Shown in |
|---|---|---|---|
| 1 | both PANs valid and different (veto) | not grouped | "Checked but not grouped: different PANs" |
| 2 | same PAN, and name similarity below 0.85 and no initials match | **PAN conflict** | "PAN on different names" list |
| 3 | same PAN (name >= 0.85 or initials match) | **strong** | groups |
| 4 | same name (1.000) or initials match, and same mobile or same email | **strong** | groups |
| 5 | similar name (>= 0.92), and same mobile **and** same email | **strong** | groups |
| 6 | similar name (>= 0.92), and same mobile or same email | possible: "may be a typo, or two doctors sharing a clinic contact" | groups |
| 7 | same mobile or same email, name similarity below 0.92 | **shared contact**: "may be family or colleagues sharing a contact" | own list, not grouped |
| 8 | same name or initials match, and same PIN, nothing else | weak | "Same name and PIN only", not grouped |
| 9 | similar name, same PIN and similar address (address on) | possible | groups |
| 10 | anything else | none | - |

**All numbers in one place.** Every threshold above and in sections 2, 5 and 6 is an entry of one constants object, `DUPLICATE_THRESHOLDS` in `duplicate-rules.js`, like `COMPARE_THRESHOLDS` in `profile-compare.js`. Code reads the numbers only from there, so tuning means changing one object. Each entry has an id, the rule in words and its value(s):

| id | Rule | Value |
|---|---|---|
| `name_similar` | similar name (rules 5-6; over-merge support) | Jaro-Winkler >= 0.92 |
| `name_with_pan` | enough name similarity with the same PAN (rules 2-3) | >= 0.85 |
| `specialty` | specialties differ: both filled, similarity below this, and neither one's words inside the other's | < 0.85 |
| `address_similar` | similar address (rule 9; only when the address column is switched on) | >= 0.85 |
| `contact_cap` | a mobile, email or PAN shared by more rows is not evidence | 10 rows |
| `name_block_cap` | a name block (PIN + first letters) larger than this is skipped | 100 rows |
| `group_cap` | a group larger than this is split by strong links | 20 rows |
| `overmerge_rows` | IDs compared pair by pair in the over-merge check | 2 to 50 rows |
| `weak_default` | "Same name and PIN only" links are grouped | off |
| `shared_contact_default` | "Share a contact, but the names differ" links are grouped | off |
| `list_examples` | examples kept for a list not shown in full: pairs outside groups, groups already under one ID, IDs with not enough data to confirm (all of them when switched on) | first 50 |
| `id_filled` | a column offered as the ID is at least this filled | 90% |
| `column_shape` | a column is used for a role when this share of its filled values has the right shape (section 1) | 50% |

**On screen:** a "How matches are graded" table in the panel (behind a "How matches are graded" link, like "How changes are rated" in Compare), built from the object by `thresholdRows()`: one row per entry with the rule and the value. After the numbers come the over-merge grades of section 6 in words (listed when, strong, possible, not enough data to confirm). Tests check that the table and the grading use the same numbers: a test changes one entry and sees the grade and the table change together.

**Then specialty lowers the grade by one step**, when the pair has a different specialty (section 3):
- strong becomes possible; the reason says "different specialty (lowered from strong)";
- possible or weak becomes "not grouped", listed under "Checked but not grouped: different specialty";
- PAN conflict and shared contact are unchanged (they are not grouped anyway);
- same PAN + different specialty is still lowered (rule 3 -> possible). A PAN is strong evidence, but a different specialty on the same PAN is worth a human look.

**Why these rules:**
- **Rule 6 is not strong:** one shared clinic mobile plus a name one letter apart is exactly what two doctors at one clinic look like (Dr Rajesh / Dr Rakesh Sharma, 0.959). It stays "possible", and the reason says so.
- **Rule 7 is not grouped by default:**
  - a husband and wife share a surname and often an email (Anil / Sunita Mehta, 0.618);
  - a clinic of 8 doctors shares one mobile (below the cap of 10).
  - Grouping these would join families and clinics. The list has an "Include these in groups" switch.
  - **Judgement call for review:** the old design graded these "possible" only when the name was similar; dissimilar names were dropped silently. Now they are counted and listed.
- **Rule 2 is listed apart:** the same PAN on two different names is a data error (one PAN is wrong), not a duplicate. It is listed as "PAN on different names" with both names and IDs, and joins no group.
- **Rule 8 (weak) is its own tier:** on 15 lakh synthetic rows, "same name, same PIN, nothing else" made 2,19,713 links (19,176 still weak after the specialty rule), mostly between different people; in the first version these links caught only 1,519 planted duplicates.
  - Common names are common within a PIN.
  - Weak links are counted and listed, but **do not join groups** unless the user turns on "Include same name and PIN only".

**Measured on the 395 MB synthetic file:** 
- **Pairs by grade:** strong 47,152, possible 1,350, shared contact 11,117, PAN conflict 16, weak 19,176.
  - Not grouped: 8,17,363 different-PAN pairs (vetoed) and 2,01,083 lowered by specialty (2,00,537 of them weak).
- **Recall of planted duplicates:** 48,238 of 50,064 (96.4%).
  - By kind: typo 95.9%, initials 98.5%, word order 98.3%, +91 prefix 98.8%, case 98.6%, no title 98.6%.
  - "Mobile removed" duplicates: 85.3%. About 14% of these have no email and no PAN either (25% x 55% in the generator), which leaves name + PIN only: a weak link, not grouped by design.
- **Relatives and colleagues** (planted 14,174): **210 grouped (1.5%)**.
  - The rest: 10,365 shared contact, 2,795 PAN veto, 327 lowered by specialty.
  - Of the 210, 203 are "possible" with the clinic-contact caution, and 7 strong.

**Reasons in plain words** list the evidence, strongest first, with the name score:
- e.g. "same PAN, same email (case differs), same name in a different word order, same PIN";
- "name similarity 0.96 (RAJESH / RAKESH), same mobile, same PIN: may be a typo, or two doctors sharing a clinic contact";
- "initials match (R K SHARMA fits RAJESH KUMAR SHARMA), same mobile once +91 and spaces are removed".

Cautions are added: "different specialty", "different PIN", "different city".

## 5. Groups from pairs
- **Grouping:** union-find over strong and possible pairs. A group is graded "strong" if its rows are connected by strong pairs alone; otherwise "possible".
- **Guard against one shared value:**
  - the caps (section 2) already stop a clinic phone or placeholder from creating pairs;
  - as a second guard, a group over **20 rows** is not listed as one duplicate. It is split using strong pairs only; any part still over 20 rows is shown as "large linked group (N rows), linked mainly by <value>" and needs a manual look.
  - **The screen says when this happened**, under the counts:
    - "**N large groups split into parts of up to 20** (M rows); K rows left without a strong link. Parts are joined by strong links only; links between parts are listed in each part." (the K part only when K > 0: rows that end up alone after the split are not shown in any group);
    - and, if any: "K linked groups still over 20 rows after splitting: check by hand."
    - Without splits, nothing is shown.
  - **Measured on 15 lakh synthetic rows, first version** (no specialty rule), with all links, weak included: chaining made a group of 28,649 rows, and 245 groups were over 20.
    - After the split, every part was at most 20 rows; strong links alone never make more than 10.
    - Without weak links, chains like that do not form. With the revised rules (specialty lowering), **no group went over 20 rows**: 48,493 groups, 48,488 of 2 rows and 5 of 3. Even with "Include same name and PIN only" on, there were 61,042 groups, none over 20. The 28,649-row chain came from the first version, without the specialty rule. The split stays as a guard for real files, where data may chain more than the synthetic file.
- **ID status** (against the chosen ID):
  - "already under one finalmdmid": all rows share one ID. These are counted in full, but only the first 50 (`list_examples`, largest first) are listed on screen and on the sheet, unless "Show all groups already under one ID" is ticked under Columns used.
    - Measured on 15 lakh synthetic rows (14,443 such groups): peak memory 2.74 GB before, 2.75 GB after (the peak comes from the engine, not the list); engine time 143 s before, 95 s after (fewer rows fetched to show).
  - "**N different finalmdmids**": the real finding, shown first and counted at the top;
  - a mix, e.g. 2 under F1 and 1 under F2, counts as different.

## 6. Possible over-merges (one ID, different people)
The reverse check: rows that share the chosen ID but have **no supporting evidence** that they are one person.

**Which IDs are checked:**
- every ID on 2 to 50 rows (`overmerge_rows`). All pairs within the ID are compared, with no blocking: at most 1,225 pairs per ID.
- **IDs on more than 50 rows are not skipped silently.** They are not compared, and the panel lists them:
  - the line "**N IDs have more than 50 rows - not compared, check by hand**", in amber, next to the over-merge counts;
  - under it, an expandable list of those IDs with their row counts, largest first, 50 at a time;
  - the IDs appear **on screen only**: the saved profile and the profile export keep the count N and nothing else; the duplicates sheet has the count on its Summary sheet, not the IDs;
  - no line when there are none.
- **Why not a capped comparison:** comparing only blocked pairs within a large ID (same PIN and first letters, or a shared contact) would miss exactly the wrong merges this check is for: two people whose names start differently and who share nothing. A partial result for those IDs would look like "checked, fine". A list that says "not compared" is honest, and these IDs are few: the synthetic 15 lakh file has none. If real files show many, a capped method is a later change, and the limit is one constant.

**A pair under one ID is supported when:**
- the PANs are not different (both valid and different is never support);
- and at least one of these holds:
  - similar name (>= 0.92) or initials match;
  - same PAN;
  - same mobile or same email, within the cap.
- **A shared PAN, mobile or email counts only when it is usable:** not a placeholder (the value cleaners give nothing for it) and on no more than `contact_cap` (10) rows in the file, the same limit grouping uses. The engine sends each shared value with its row count; without a count it is not counted. So two different doctors under one ID who share only a clinic mobile used by 12 rows are still listed, with "mobile on 12 rows: not counted" in the reason.

**How it is decided:**
- Union-find over the supported pairs, within the ID.
- **If the ID's rows fall into 2 or more unlinked parts, the ID is listed.**
- So a correct 3-row merge like "Dr Deepak Verma" / "Dr D. Verma" (initials, same email) is not flagged. A row with nothing linking it to the rest is.

**Listed only on a real difference.** An ID in 2 or more unlinked parts is listed as an over-merge only when a pair across the parts shows a real difference. Otherwise it is counted as "not enough data to confirm".

| Between the unlinked parts | Result |
|---|---|
| both PANs valid and different | listed, **strong** |
| no name word in common (3+ letters), and a different mobile or email (both filled) | listed, **strong** |
| a different mobile, email or specialty, and a name word in common | listed, **possible** |
| no name word in common, and no different mobile or email (a different specialty, or nothing else to compare) | listed, **possible** |
| a name word in common and nothing else to compare | **not enough data to confirm**: counted, not listed as an over-merge; the first 50 (`list_examples`) are kept as examples |

- When the names share a word (Ritu Malhotra / Ritu Kapoor), the reason adds: "one name word in common (RITU): may be a name change".
- The panel shows "N IDs: not enough data to confirm (M rows), not counted as over-merges" with the examples; the saved profile and the sheet's Summary keep the count.
- **Extension to note:** a different PAN inside one ID is flagged even when the names match (Dr Nitin Jain twice, different PANs). That is either two people with one name, or a wrong PAN; both need a look.

**Shown on screen:**
- A sub-panel "POSSIBLE OVER-MERGES" under the duplicate groups.
- **Counts:**
  - IDs checked, IDs listed, strong / possible, rows;
  - "N IDs have more than 50 rows - not compared, check by hand", with the expandable list of IDs and row counts.
- **Reasons table:** IDs by reason between the parts: different PAN / mobile / email / specialty, or nothing to compare.
- **Expandable list:** one entry per ID, 50 at a time.
  - Each entry shows its rows grouped by part, with the clashing cells marked and the mdmid as a second column.
- **Not counted as over-merges:** duplicates already merged under one ID (they are supported), and rows with an empty ID.

**Privacy:** the same as the duplicate groups (section 9).
- Values appear only in this browser.
- Saved profiles keep the counts only (IDs checked, listed, by grade, by reason).
- The duplicates sheet adds an "Over-merges" tab, and its warning covers it.

**Measured on the 395 MB synthetic file:** 
- 28,916 IDs on 2 or more rows were checked; none over 50 rows.
- **14,188 IDs listed** (28,935 rows): 13,182 strong, 1,006 possible.
- **Recall:** 14,486 of 14,516 planted wrong merges (99.8%).
- 0 IDs listed that were not planted, and 0 correct merges (planted duplicates under one ID) listed.
- Reasons: different mobile 12,256, different specialty 13,046, different email 7,845, different PAN 2,995, a name word in common 1,312, nothing to compare 45.
- Time: 2 s.

## 7. Screen, saved profiles and Excel
**Panel** ("POSSIBLE DUPLICATE RECORDS", key-panel style; see the mock-up):
1. "Compare against" ID dropdown with the suggestion note.
2. A headline, then counts:
   - groups under different IDs (amber);
   - possible over-merges (amber);
   - already merged;
   - PAN on different names;
   - shared contact, names differ.
3. The split message, when groups were split (section 5).
4. A table of links by evidence (same PAN / mobile / email) by grade.
5. Filters (different IDs / already merged / all; strong only) and the buttons "Columns used" and "Download duplicates sheet".
6. **The group list:**
   - each group is collapsible, showing grade, row count, ID status and the reason;
   - open, it shows the rows (row number, chosen ID, second ID and the chosen columns), with agreeing cells highlighted, clashing specialty marked, and one line per link;
   - the list loads 50 groups at a time.
7. **Lists of what was not grouped:**
   - "Share a contact, but the names differ" (rule 7, with its switch);
   - "PAN on different names" (rule 2);
   - "Same name and PIN only" (weak, with its switch);
   - "Not used as evidence" (values over the cap, placeholders);
   - "Checked but not grouped" (PAN veto, lowered by specialty, names too different).
8. "POSSIBLE OVER-MERGES" (section 6), with the list of IDs over 50 rows.
9. "How matches are graded": the thresholds table (section 4).

**Excel files:** the panel shows only "Duplicate check works on CSV files. Save the sheet as CSV to use it." No button, no counts.

**Duplicates sheet:** a separate "Download duplicates sheet" button. Its confirmation says the sheet holds names, mobiles, emails and PANs.
- **Sheets:**
  - Summary (counts);
  - Groups: one row per record, with group no, grade, ID status, row no, both IDs, the chosen columns and the reason;
  - Over-merges: ID, part, grade, row no, the columns and the reason;
  - PAN conflicts.
  - The Summary sheet has the count of IDs over 50 rows; their IDs are not in the sheet.
- The normal profile export gets only a counts line, never values:
  - "Duplicates: 6 groups under different finalmdmids, 13 rows; 3 possible over-merges".

## 8. Engines
- **Browser only.** Duplicates run in the browser engine for CSV/TXT files. There is no server or Python implementation, so no Python Jaro-Winkler port and no server cross-check.
- **Two modules:**
  - `frontend/static/duplicate-rules.js` (pure JS, UMD like `profile-compare.js`): `DUPLICATE_THRESHOLDS` and `thresholdRows()`; the normalisers (name, mobile, email, PAN, PIN, specialty); the initials rule; the grade table, specialty lowering and reason text; grouping with the 20-row split; over-merge parts, grade and the list of IDs over 50 rows; column detection and the ID suggestion. Tested directly in Node from pytest.
  - `frontend/static/browser-duplicates.js` (ES module): the DuckDB SQL. It reads the file in a fresh engine, normalises, builds blocks within the caps and computes pair features (name score, same or different contacts, specialty). The grading and grouping then run through `duplicate-rules.js`.
- **SQL and JS must agree:** the SQL normalisers and the JS normalisers are both tested on the same edge inputs (the JS in Node; the SQL through the headless check below), and the thresholds reach the SQL only from `DUPLICATE_THRESHOLDS`.
- **Headless check (outside the suite, like `tools/compare_engines.py`):** `tools/check_duplicates.py` runs the real page code on the curated synthetic file in a headless browser and compares groups, grades, reasons and over-merges with the expected table in section 10. The same tool, in a masked mode, does the real-file validation (section 12, last step).
- **Excel:** not supported for now (see "Where it runs"). If it is added later, it gets its own design.

## 9. Privacy
- **CSV/TXT:** values appear only on screen in this browser. The file is never uploaded.
- **Excel:** nothing runs and nothing is sent; the panel only shows the CSV message.
- **Saved profiles (both modes, "Include values" and "Counts only"):** keep only counts and settings:
  - columns used (names) and the chosen ID column;
  - caps;
  - groups and rows by grade, different/merged split, split groups;
  - links by evidence;
  - over-merge counts by grade and reason, and the number of IDs over 50 rows;
  - PAN conflicts and shared-contact pairs (counts);
  - values left out (a count only).
  - No names, contacts, PANs, IDs or row numbers. Identity and name columns are already withheld by `POLICY_RULE`.
  - A re-opened profile shows the counts and "profile the file again to see the groups".
- **Duplicates sheet:** the confirmation warning, as above.

## 10. Test plan
All test data is synthetic and built inside the tests. Nothing from real files.

**Curated file** (57 rows, 11 columns with `mdmid` and `finalmdmid`; the mock-up's data). Compared against `finalmdmid`. Expected:

| Case | Rows | Expected |
|---|---|---|
| A: "Dr. Rajesh Kumar Sharma" / "DR R.K. SHARMA" (+91 98765 01234) / "Sharma Rajesh Kumar" (same email in other case, same PAN); Cardiology / Cardiologist | 1-3 | one strong group, 3 different IDs; specialty counts as the same (0.93) |
| B: Priya Venkatesh, mobile with leading 0, mdmids M1002 / M1015, one finalmdmid | 4-5 | strong, already merged; with "Compare against" = mdmid: different IDs |
| C: Anitha / Anita Krishnan, same mobile | 6-7 | possible (0.944, one contact) |
| D: Mohammed / Mohd Irfan Shaikh, same PAN | 8-9 | strong |
| E: 12 doctors on clinic phone 9820098200 | 10-21 | no group; phone listed as left out (12 rows > 10) |
| E2: Rakesh / Rajesh Patel, same PIN (and the clinic phone) | 10-11 | no group |
| F: Suresh / Ramesh Nair, same mobile | 22-23 | shared contact (0.905 < 0.92), not grouped |
| G: Kavita Joshi, placeholder 9999999999, different PINs | 24-25 | no group |
| H: Amit Gupta, same PIN, different PANs | 26-27 | not grouped (PAN veto) |
| I: "Dr. Neha Singh" / "Smt. Neha Singh", same PIN only | 28-29 | weak, not grouped |
| J: two doctors sharing `noemail@example.com` | 30-31 | no group |
| K: Harpreet Kaur Sandhu / Sandu, same mobile (+91-) and same email (other case) | 32-33 | strong |
| **L: Dr Rajesh / Dr Rakesh Sharma sharing a clinic mobile** | 37-38 | **possible** (0.959, one contact), never strong; reason says "two doctors sharing a clinic contact" |
| **M: husband and wife, Dr Anil / Dr Sunita Mehta, same surname, same email and PIN** | 39-40 | **shared contact** (0.618), not grouped |
| **N: same PAN on Dr Vinod Kumar Yadav / Dr Farhan Ali** | 41-42 | **PAN conflict** (0.54), no group |
| **O: Dr Kiran Rao twice, same mobile, Cardiology / Dermatology** | 43-44 | strong **lowered to possible** by specialty |
| **O2: Dr Ashok Bhat / Bhatt, same mobile, ENT / Oncology** | 45-46 | possible **lowered to not grouped** |
| **P: over-merge, Dr Vijay Kulkarni + Dr Seema Banerjee under F1300** | 47-48 | listed, **strong** (different mobile and specialty, no common word) |
| **Q: Dr Ritu Malhotra + Dr Ritu Kapoor under F1310** | 49-50 | **not enough data to confirm** (one name word in common, nothing else to compare), not listed; reason "one name word in common (RITU): may be a name change" |
| **R: over-merge, Dr Nitin Jain twice under F1320, different PANs** | 51-52 | listed, **strong** (different PAN) |
| **S: F1330 holds 2 x Dr Manoj Tiwari (same mobile) + Dr Pooja Saxena** | 53-55 | Manoj rows: strong group, already merged; F1330 listed in **2 parts**, strong |
| **T: correct merge, Dr Deepak Verma / Dr D. Verma under F1340, same email** | 56-57 | strong group, already merged; **not** an over-merge |
| Singletons | 34-36 | none |

**Totals:**
- 9 groups, 19 rows: 6 strong, 3 possible.
- 6 groups under different IDs (13 rows); 3 already merged (6 rows).
- Over-merges: 6 IDs checked, 3 listed (3 strong, 0 possible), 7 rows; 1 not enough data to confirm.
- Also: 1 PAN conflict; 2 shared-contact pairs; 1 weak pair outside groups; 2 lowered by specialty (1 still grouped).

The prototype gives exactly these grades and over-merges.

**Other tests:**
- **Unit tests per rule:**
  - each title; initials;
  - word order; apostrophes (D'Souza);
  - mobiles `+91 `, `+91-`, `91`, `0`, 9/11/13 digits;
  - email case; invalid PAN/PIN;
  - cap exactly 10 vs 11;
  - group of 21 rows split; no ID column; name only (refuses).
- **Name threshold edges:** 0.919 vs 0.920 with one contact (shared contact vs possible); 0.849 vs 0.850 with the same PAN (PAN conflict vs strong).
- **Specialty:**
  - CARDIOLOGY / CARDIOLOGIST same;
  - GYNAECOLOGY / OBSTETRICS AND GYNAECOLOGY same (word rule);
  - CARDIOLOGY / DERMATOLOGY different;
  - one side empty: not different;
  - lowering at each grade, including the same PAN.
- **ID suggestion:**
  - `finalmdmid` over `mdmid`;
  - `golden_id`, `master_code`, `survivor_id`, `merged_id` and `parent_id` each win over a plain `id`;
  - `mdm_id` alone is not suggested over the Keys panel's key;
  - a column under 90% filled is not offered;
  - `mobile_no` is not offered (contact column).
- **Over-merge:**
  - **the 50-row boundary:** an ID on exactly 50 rows is compared (and listed as an over-merge when its rows split); an ID on 51 rows is not compared and appears in "1 ID has more than 50 rows - not compared, check by hand" with its row count 51;
  - several large IDs are listed largest first with their row counts; the saved profile and the export keep only their number;
  - an empty ID is skipped;
  - one row with nothing to compare joins no part (listed as possible);
  - a chain A-B by mobile and B-C by email makes one part (not listed);
  - a shared clinic mobile on 12 rows does not link two doctors (listed); on 10 rows it does; placeholder values, and a shared email or PAN over the cap, do not link;
  - the same name with different PANs is listed as strong;
  - a merged duplicate is never listed.
- **Split message:**
  - 2 groups of 25 rows split: "2 large groups split into parts of up to 20 (50 rows)";
  - a 25-row group of 4 strong cliques of 5 plus 5 loosely linked rows: "(25 rows); 5 rows left without a strong link";
  - a part still over 20 rows adds the "check by hand" line;
  - no split: no line.
- **Thresholds object:**
  - `thresholdRows()` gives one row per entry, with the values above;
  - changing `name_similar` to 0.95 in a test turns case C (0.944) from possible into shared contact, and the table shows 0.95;
  - changing `overmerge_rows` to 2-49 moves the 50-row ID into the "not compared" list;
  - no number in the grading code outside the object (a test scans `duplicate-rules.js` and `browser-duplicates.js` for the literals 0.92, 0.85 and 0.9 outside the object).
- **Excel message:** an Excel profile shows "Duplicate check works on CSV files. Save the sheet as CSV to use it." and no button (page test).
- **SQL against JS:** the headless check in section 8 on the curated file.
- **Scale (not in the suite):** the 15-lakh, 395 MB synthetic generator plus the headless-browser measurement in section 2.
  - Profiling then duplicates must stay under 3.1 GiB.
  - It must keep 95%+ recall of planted duplicates and planted wrong merges, and group under 5% of planted relatives.
- **Realistic file before shipping:** only on real files the user names, as the last build step (section 12). Masked counts only.

## 11. Out of scope
- Automatic merging or unmerging, survivorship (which record wins), and writing back to MDM.
- Matching across two files.
- Abbreviation tables (MOHD = MOHAMMED), phonetic codes, transliteration (Hindi or Tamil scripts), specialty synonym tables, and learned weights (v2 candidates).
- Matching by address alone.

## 12. Build plan (test-first, small commits, no push, synthetic data only)
Each commit has its tests; the report after each commit gives what changed, the tests, the test count and `git status`.
1. **Constants and normalisers:** `duplicate-rules.js` with `DUPLICATE_THRESHOLDS`, `thresholdRows()` and the normalisers (name, mobile, email, PAN, PIN, specialty), with Node tests (titles, initials, word order, apostrophes, mobile forms, email case, invalid PAN/PIN).
2. **Grade table:** initials rule, rules 1-10, specialty lowering and reason text, with cases A-O2 as pair features and the threshold edges (0.919/0.920, 0.849/0.850), plus the "change one constant" tests.
3. **Groups:** union-find, grade per group, ID status, the 20-row split and its counts and messages.
4. **Over-merges:** parts, grade, reasons, the 50-row boundary and the list of IDs over 50 rows with row counts; cases P-T.
5. **Columns and ID suggestion:** column detection, the ID suggestion, the "Columns used" settings.
6. **Engine restart helper:** `restartEngine()` in `browser-profiler.js`, with a page-wiring test.
7. **Browser pipeline:** `browser-duplicates.js` (fresh engine, read, normalise in SQL, blocks and caps, pair features, then the rules module), and `tools/check_duplicates.py` on the curated synthetic file: all section 10 totals must match.
8. **Panel UI** (light and dark): ID dropdown, counts, split message, filters, group list, the lists of what was not grouped, the over-merge sub-panel with the over-50 list, "How matches are graded", and the Excel message; page-wiring tests.
9. **Saved profiles:** a counts-only section in both modes, with a test that no value or ID is stored.
10. **Exports:** the duplicates sheet download with its warning; the counts line in the profile export; export tests.
11. **Docs:** `profiling-engine.md`, `status.md`.
12. **Real-file validation, then stop.** Only on files the user names. `tools/check_duplicates.py --masked` runs the real page code and prints counts only, per list:
    - groups and rows (strong / possible; different IDs / already merged; split groups);
    - groups under different IDs by strongest evidence, by size, and by distinct IDs per group (under 2, 2, 3, 4-5, 6+) crossed with strongest evidence;
    - links by reason;
    - over-merges by grade and reason, and the number of IDs over 50 rows;
    - PAN conflicts, shared-contact pairs, weak-tier pairs;
    - values left out by kind (counts);
    - run time and peak memory.
    - No names, contacts, PANs, IDs, row numbers or other values are printed or saved.
    - Then the work stops: the user reviews groups on screen, and the thresholds are tuned together.
