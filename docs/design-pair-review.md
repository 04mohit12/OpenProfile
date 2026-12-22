# Design: Pair review

**Status:** approved 2026-12-22 with the changes below. Step 1 (read and save the file) comes first, then a stop for a test in the real MDM Pair Manager.
Branch: `feature/pair-review`, made from `feature/advanced-profiling` at `43671c9`.
Mock-up: `docs/mockups/pair-review.html`, on 120 made-up pairs. The comparison, suggestion and threshold rules in it really run; opening and saving a file is only shown. To see it with its styles, open the file in a browser such as Edge. URL options are in its first comment.

**Changes at approval:**
- The sidebar has two items: "Profiling" (its tabs are Overview, Columns, Relationships, Duplicates, Compare) and "Pair review". Own commit.
- Customer attribute values are read-only. Only Same? can change (section 2).
- Optional "Save every N decisions" to the user's own file, and a reminder after 25 unsaved decisions (section 2).
- "Accept all" starts at High confidence only (section 5).
- The review report marks accepted suggestions and decisions set by a person; the Thresholds tab counts the accepted ones (sections 6 and 8).
- The Frequency assumption is written on the Thresholds tab (section 6).
- GitHub Actions also runs for `feature/pair-review` (section 11).

**Added later the same day:** ideas borrowed from another tool, and two we will not adopt (section 13).

The mock-up shows the design before these changes, except for the sidebar.

## Goal
Replace IBM Initiate Pair Manager for reviewing MDM candidate pairs, so that match thresholds can be calibrated.
- **Pair Manager, modernised:** open the MDM `.xls`, decide Yes / No / Maybe, save the same file.
- **Assisted review:** fixed rules suggest a decision with reasons. The reviewer decides.

Not included: other file formats, cloud AI, several reviewers in one file at a time, changes to the MDM file beyond the Same? column.

## Where it runs
- Everything runs in the browser. The file is not uploaded and there is no new API route.
- It is a new item, "Pair review", in the existing page. It shares the login, theme and styles.
- **Nothing from the file is stored in the browser.** Only the label layout is remembered (column names, order, shown or hidden).
- If the login expires during a review, the login screen appears over the page. Decisions stay in memory and are there after signing in again.
- If the browser or laptop stops, unsaved decisions are lost. "Save every N decisions" limits how many (section 2).

## 1. The file
`.xls`, BIFF8. Two sheets.

**Sample Pairs:** `Same? | Pair number | Score | Original score | memrecno | Source | Has more data?`, then attribute columns named `SEGMENT|field`.
- Attribute columns are read from the header, by position, so they can vary per batch.
- Two rows per pair, joined by Pair number.

**Score Counts:** read for the threshold figures. Never written.

The file is refused, with a plain message, when:
- it is not BIFF8 (for example `.xlsx`, or HTML saved as `.xls`), or it has a password;
- a sheet or one of the first seven columns is missing;
- a pair does not have exactly two rows (the message gives the pair numbers).

### Same? codes
```js
const SAME_CODES = { yes: "Yes", no: "No", maybe: "Maybe" };  // blank = undecided
const WRITE_ROWS = "both";                                    // or "first"
```
- The three codes are confirmed from a real reviewed file.
- Reading ignores upper/lower case and spaces around the text. Writing uses the exact text above.
- The code is written on both rows of the pair. `WRITE_ROWS` can be changed to `"first"`. Reading accepts both forms: a code on the first row with a blank second row counts as that decision.
- When the two rows hold different codes, a code is only on the second row, or a cell holds some other text, the pair counts as undecided and is listed in a notice. Its cells stay as they are until the reviewer decides that pair.

## 2. Saving: only the Same? cells change
**Choice: our own small writer that edits the original bytes.** It changes the Same? cells and the few internal records that must follow. It does not build a new file.

SheetJS was tested first (Community Edition 0.20.3, licence Apache-2.0). It writes BIFF8 and keeps values, but not the rest of the file:

| Test on synthetic files | SheetJS | Own writer |
|---|---|---|
| Values and types in both sheets | all the same | all the same |
| Save with no decisions | different bytes; 79,872 grew to 98,304 or more | **identical bytes** |
| Cell styles | changed on every cell | no change |
| Frozen header, row records | lost | no change |
| Time to save 5,000 pairs (3.4 MB), with all checks | - | about 0.7 s |

**Built in step 1** (`frontend/static/pair-file.js`, tests in `tests/test_pair_file.py`):
- Setting Yes, No, Maybe and blank changes no other cell, in value, type, style or order. A second reader (`xlrd`) checks this.
- It also covers files over 7 MB, files under 4 KB, names in other scripts, and files saved by Excel.
- Excel 16 opens the results without a repair message.
- A layout it does not know is refused with a plain message. It never guesses.
- A pair counts as undecided, with a notice, when its two rows have different codes, only the second row has a code, or Same? holds another text. The file keeps what it had until that pair is decided.

**Not proven yet:** import into MDM. Only you can test that, and it is the real acceptance test.

### Read-only customer data
- The writer takes decisions by pair number, and nothing else. It has no way to change another cell.
- The screen shows attribute values as text, never as input fields.

### Safety on every save
1. Build the new bytes in memory.
2. Read them back. Every cell outside Same?, in both sheets, must equal the original in value, type and order. Any difference stops the save.
3. Write the file, then read it back from disk and compare.

### Where it saves
| Situation | What happens |
|---|---|
| Edge or Chrome, file opened with the picker or dropped | Saves to the same file. The browser asks for permission once per session. |
| Another browser, or company policy blocks it | Downloads a copy with the same name. |
| File is open in Excel | "Close it in Excel, then save again", with "Download a copy". |
| File changed since it was opened | Warns before overwriting. |

Excel changes a file just by opening it: in our test it wrote the Windows user name into 16 bytes, with no save. So the "changed" check compares cell values, not the file date or raw bytes.

Leaving the page, closing the file or opening another one with unsaved decisions gives a warning.

### Unsaved decisions
```js
const SAVE_EVERY = 0;          // decisions between automatic saves; 0 = off
const REMIND_AFTER = 25;       // unsaved decisions before the reminder
```
- **Save every N decisions** is off until the reviewer turns it on and picks N. It writes to the file they opened, with the same checks as Save. It needs Edge or Chrome and write permission; elsewhere the option is disabled with the reason.
- If an automatic save fails, it stops, says why, and the decisions stay unsaved in memory.
- **Reminder** at 25 unsaved decisions, and again after every 25 more. It does not block the review.
- Nothing is ever kept in browser storage.

## 3. Reviewing a pair
- Title: file name. Then "Pair x of N", score and match status.
- Grid: label, member 1, member 2, comparison. Each comparison has an icon and a word, so colour is never the only sign.
- Filters: All / Undecided / Yes / No / Maybe, score range, "Has a conflict".
- Go to pair number, previous, next, and "Go to the next pair after deciding".
- Undo, including undo of a bulk accept in one step.
- Configure labels: show or hide, drag, or use the up and down buttons from the keyboard.

| Key | Action |
|---|---|
| Y / N / M / U | Yes / No / Maybe / Undecided |
| Left / Right | Previous / next pair |
| Ctrl+S | Save |

Keys do nothing while typing in a field or with a dialog open. The letter and arrow keys can be switched off.

## 4. Comparing values
Each attribute gets a role from its column name (name, PAN, passport, birth date, gender, phone, email, postal code, address, city). Unknown columns are compared as plain text.

| Result | Colour | When |
|---|---|---|
| Exact match | green | Same value. Case and extra spaces are ignored. |
| Similar | amber | Name: same words, initials, another order, one name shorter, one letter different, or a suffix removed. Phone: same last 10 digits. Birth date: day and month swapped. Address: at least 60% of words shared. |
| Conflict | red | Two valid but different PANs, passports, birth dates or genders. |
| Different | none | Different names, phones, emails or addresses. People have several, so this is not a conflict. |
| Not evidence | grey | Blank on either side, a placeholder, or an ID with an invalid format. **Two equal placeholders are grey, never green.** |

All values are in one constants object, shown on screen as "How pairs are compared":
- **Placeholders:** birth date 1900-01-01, 1901-01-01, 9999-12-31; postal code 000000, 111111, 999999; gender 0, U, UNKNOWN, NA; phone 0000000000, 9999999999, 1234567890; any column NA, N/A, NULL, NONE, UNKNOWN, "-", ".".
- **Name suffixes removed:** STAFF, STF, HUF, CODE (with the number after it). Titles such as MR, MRS and DR are ignored.

## 5. Suggestions
The first rule that applies decides. Reasons are plain words and contain no values.

| # | Evidence | Suggestion | Confidence |
|---|---|---|---|
| 1 | HUF on one side only | No | High with different PANs, else Medium |
| 2 | Different valid PANs | No | High; Low when name, birth date and mobile all agree |
| 3 | Different real birth dates, but same PAN or passport | Maybe | Low |
| 4 | Different real birth dates | No | High; Medium when name and mobile agree |
| 5 | Different first names, but same PAN or passport | Maybe | Low |
| 6 | Different first names, even with the same mobile (family) | No | High when gender or passport also conflicts, else Medium |
| 7 | Different valid passports, with no matching PAN or birth date | No | Medium |
| 8 | Same PAN, passport or mobile, name fits, but different gender | Maybe | Low |
| 9 | Same PAN, passport or mobile, and name fits | Yes | High; Medium for a mobile without a matching birth date |
| 10 | Same PAN or passport, but names do not fit | Maybe | Low |
| 11 | Anything else | Maybe | Medium when the names fit, else Low |

- Rules 3, 5, 8 and 10 are my addition: the SOP does not say what to do when strong evidence disagrees (decision 3).
- Passports are renewed with a new number, so a different passport alone is weaker than a different PAN (decision 2).
- The Suggestions tab lists undecided pairs, most confident first. The reviewer can accept one, accept all of one kind at or above a confidence, or decide otherwise.
- **Nothing goes into Same? without an explicit accept.** "Accept all" starts at **High confidence only**; Medium or Low must be chosen each time. It first shows how many pairs it will change.
- On the Review tab suggestions are hidden by default, so they do not influence a manual review.

On the synthetic file the rules agree with the intended answer for all 120 pairs. **This proves little, because I made both the data and the rules.** The accuracy tab on your reviewed files is the real test.

## 6. Thresholds
- **Autolink** = the lowest score where the reviewed pairs at or above it are at least X% Yes.
- **Clerical review** = the highest score where the reviewed pairs below it are at least Y% No.
- Defaults: X = 95, Y = 95, and at least 10 reviewed pairs on that side. All three can be changed on screen.
- Maybe counts as neither Yes nor No. Undecided pairs are left out, and their number is shown.

| Case | What is shown |
|---|---|
| No score meets the rule | "No score meets the rule yet" and no number |
| Clerical above autolink | A message that they cross, and no review count |
| Weak scores hidden by strong ones above them | The result for the first point above autolink, beside the total |
| The sample does not follow the real score spread | A second percentage, weighted by the Score Counts frequencies |
| Some decisions are accepted suggestions | "N of M decisions came from accepted suggestions", always shown: these show what the rules think, not what a reviewer saw |

- From Score Counts it also shows how many pairs would autolink, go to review, or fall below review.
- **Assumption, written on the tab:** "Frequency in Score Counts is read as the number of pairs at that score in the whole population."
- Chart: Yes / Maybe / No per whole score with both thresholds marked, details on hover or keyboard focus, and the same figures as a table. Its blue, grey and orange are separate from the green, amber and red of the comparison.

Example, all 120 synthetic pairs with their intended answers: clerical 7.0 (18 of 18 No), autolink 14.0 (38 of 39 Yes, 97.4%; 96.5% weighted). The mock-up changes some decisions on purpose, so its counts differ slightly.

## 7. Accuracy
For a reviewed file: agreement overall and by confidence, and a table of suggestion against decision.
- Counts only. No names, IDs or pair numbers on screen or in an export, so results from real files can be shared.
- Pairs decided by accepting a suggestion in this session are left out. After saving and reopening, the file cannot show which those were, so use files reviewed without suggestions.

## 8. Reports
Separate files, `.xlsx` or `.csv`. The MDM file never gets extra columns or sheets.
- **Review report:** pair number, score, suggestion, confidence, reasons, final decision, and **Decided by**: "Accepted suggestion", "Person", or "Already in the file" (its origin is not known).
- **Threshold report:** the rule, both thresholds with their counts, and the table by score.

Neither contains names, IDs or contact values. They reuse `xlsx-writer.js`, which already guards against formulas in text.

## 9. Files
| File | Purpose |
|---|---|
| `frontend/static/pair-file.js` (new) | Read the `.xls`, edit the Same? cells, compare before saving |
| `frontend/static/pair-rules.js` (new) | Constants, comparison, suggestions, thresholds, accuracy |
| `frontend/static/pair-review.js` (new) | The screen |
| `index.html`, `styles.css`, `app.js` | Menu item, view, styles |
| `tools/pair_file.js` (new) | Check a file (counts only) or save decisions into a copy, from the command line. Uses the app's own `pair-file.js`. For the MDM test before the screen exists |
| `tools/make_pair_file.py` (new, made) | Synthetic `.xls` generator. Needs `xlwt` 1.3.0 (BSD) on the developer's laptop only; not in `requirements.txt` |
| `tests/fixtures/pair_review_*.xls` (new, made) | Your 16-column layout undecided and reviewed, and a second layout partly reviewed |

No new library in the app, no backend change. The profiling engines are not touched.

## 10. Build steps
Each step is one commit, with failing tests first. Before step 1, two small commits: the GitHub Actions trigger and the sidebar.

| Step | Content | Main tests |
|---|---|---|
| 1 | Generator, fixtures, read and write the file | No decisions gives identical bytes. After setting Yes, No, Maybe and blank, every other cell is equal, checked by a second reader (`xlrd`). Large files, non-Latin names, bad files. |
| 2 | Comparison rules | Each row of section 4, and each placeholder |
| 3 | Review screen, filters, keys, labels | Filter and navigation logic, rows that disagree, no input field for attribute values |
| 4 | Save to the same file or download, Save every N, reminder, warnings | Changed file, blocked save, unsaved decisions after login expiry |
| 5 | Thresholds and report | Each case in section 6, with hand-worked counts |
| 6 | Suggestions, accuracy, review report | Each rule in section 5; nothing written without an accept; no values in reports |

After step 1, please import one saved file into MDM before the rest is built on it. The other check is yours too: open and save a real file without decisions, and confirm the app reports no change.

## 11. Testing and release
- `.github/workflows/tests.yml` runs for `feature/advanced-profiling` and `feature/pair-review`.
- Render deploys only `feature/advanced-profiling`, and the office network blocks the database that login needs. To try this branch with login: use the home laptop, or add a second Render service for it. There will be no login bypass.

## 12. Decisions made (2026-12-22)
1. Same? is written on both rows by default, and can be configured.
2. A different passport number is weaker than a different PAN (rule 7).
3. Strong evidence that disagrees gives Maybe, Low.
4. "Save every N decisions" is optional and writes only to the user's own file. Reminder after 25 unsaved decisions.
5. Threshold defaults 95% / 95% / 10 pairs, all configurable. The Frequency assumption is shown.
6. GitHub Actions runs on `feature/pair-review`.

## 13. Borrowed ideas
Added 2026-12-22, after trying another pair review tool with synthetic data only. Ideas were taken, not code. **None of this is built:** Pair review is paused after step 1. Where each idea goes in section 10 is decided when work resumes.

### What we will adopt
| Idea | How it works here | Why |
|---|---|---|
| Highlight the characters that differ | Inside a Similar, Conflict or Different value, the differing characters are marked with a background and an underline, so colour is not the only sign. Placeholders are not marked. | One wrong digit in a PAN or phone number is easy to miss. |
| Bulk rules with a preview | See below. | Clears the obvious pairs in one pass. |
| Table view with multi-select | One row per pair: pair number, score, the key-field results and the decision. Tick pairs, then mark them Yes, No or Maybe. **Select-all covers every pair in the current filter, also those not drawn on screen, and shows the count** ("Mark 49 pairs as No"). One Undo reverts the whole action. | Quick for runs of similar pairs. The other tool ticked 33 of 49 filtered pairs, because it only counted the rows on screen. |
| "Differences first" order | A choice beside the file order and the reviewer's own label order. Conflict comes first, then Different, Similar, Exact match and Not evidence. | What decides the pair is at the top. |
| Key-field chips | One chip each for name, PAN, passport, birth date, phone and email, with the icon and word from section 4. **Placeholders and blanks are grey**, never green. Record number and source get no chip. | A summary before reading the rows. The other tool showed two equal 1900-01-01 dates as agreement. |
| Speed and time left | Pairs per hour in this session, and the time left for the undecided pairs. Only decisions made one by one count. Kept in memory only. | Helps to plan a large batch. Counting bulk decisions would make the estimate too short. |
| Shortcuts never change filters | Y, N, M, U, Left and Right never change the decision filter, even just after it was used. It changes only by mouse, or by Tab and then Enter, Space, Up or Down. In a box for typing, such as the score range, the keys type as normal (section 3). | In the other tool, pressing Y after choosing a filter changed the filter and decided nothing. |

### Bulk rules
Example: "PAN is an exact match and score is at least 12, mark as Yes".
- **Conditions:** a field result from section 4 (exact match, similar, conflict, different, not evidence), or a score limit. All conditions must hold. Fields show their full column name, because PAN and passport both end in `idNumber`.
- **Preview first:** the number of pairs that will change, their pair numbers, and how many matching pairs are skipped because they are already decided. Nothing changes until the reviewer applies the rule.
- **Decided pairs are never touched**, whoever or whatever decided them.
- **Own Undo:** each applied rule is listed with its own Undo. It clears only the pairs that still have that rule's decision; a pair changed by hand since then keeps the new decision. The normal Undo also treats a rule as one step, in order with the other decisions.
- **Always marked:**
  - Review report: "Decided by" gets a fourth value, "Bulk rule", with the rule's text.
  - Thresholds tab: "N of M decisions came from bulk rules", beside the count of accepted suggestions.
  - Filter: "Decided by a rule".
- Rules and marks are kept in memory only. After saving and reopening, these pairs show "Already in the file", as accepted suggestions do.

**To decide before building:** whether pairs decided by a rule with a score condition count for the thresholds. A rule such as "score is at least 12, mark as Yes" puts the answer into the figures that are meant to find it.

### What we will not adopt
| Not adopted | Why |
|---|---|
| Uploading the file to a server | The pairs are customers' personal data. Section "Where it runs" says the file is not uploaded, and a server copy would need its own access rules, retention and deletion. |
| A copy of the pair data in the browser | It stays on the laptop after the review. In our test, the pairs and decisions were still in the browser after the project was deleted on the server. |

**The cost:** no list of past projects, and no resuming on another computer. To continue later, the reviewer saves to their own file and opens it again; "Save every N decisions" (section 2) limits what can be lost.
