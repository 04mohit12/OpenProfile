# Design: Sample Pair Manager

**Status:** approved 2026-12-22 with the changes below. Step 1 (read and save the file) is built. The test in the real MDM Pair Manager is still open: that environment does not allow files in or out.
**Second version approved 2026-12-23** with the changes listed under it. Steps 2 onward are being built, one commit per step.
Branch: `feature/pair-review`, made from `feature/advanced-profiling` at `43671c9`.
Mock-up: `docs/mockups/pair-review.html`, on 120 made-up pairs. The comparison, suggestion, bulk rule, threshold and agreement calculations in it really run; opening, saving, splitting and exporting files are only shown. To see it with its styles, open the file in a browser such as Edge. URL options are in its first comment.

**Changes at approval:**
- The sidebar has two items: "Profiling" (its tabs are Overview, Columns, Relationships, Duplicates, Compare) and "Sample Pair Manager". Own commit.
- Customer attribute values are read-only. Only Same? can change (section 2).
- Optional "Save every N decisions" to the user's own file, and a reminder after 25 unsaved decisions (section 2).
- "Accept all" starts at High confidence only (section 5).
- The review report marks accepted suggestions and decisions set by a person; the Thresholds tab counts the accepted ones (sections 6 and 8).
- The Frequency assumption is written on the Thresholds tab (section 6).
- GitHub Actions also runs for `feature/pair-review` (section 11).

**Added later the same day:** ideas borrowed from another tool, and two we will not adopt (section 13).

**Second version (2026-12-23), approved:**
- Screens: table, bulk rules and team tabs, what-if threshold lines, command palette, focus mode, row density, Undo message (section 3).
- Names are compared word by word, with a list of spelling variants (section 4).
- Pairs decided by a score rule are left out of the thresholds by default (section 6).
- The review report says who or what decided each pair, and when (section 8).
- Team review: split, merge, disagreements and Cohen's kappa (section 14).

**Rules of the MDM reviewer and the SOP owner (2026-12-23):** more identifiers, a definite match with an address, placeholders in every field, and joint or spouse names (sections 4, 5 and 8; decisions 16 to 22). The mock-up does not show them.

**Changes at that approval:**
- Maybe has its own shade and no longer shares grey with "Not evidence" (section 3).
- An earlier review report can be opened beside the `.xls`: pair numbers and "Decided by" only (section 8).
- Reviewers get working files with only their pairs. Merge copies the decisions into the original `.xls`, and refuses files that do not match it (section 14).
- The word lists and placeholder values are a client profile that can be saved and loaded; yours are the default (section 4).
- Before any rule runs, the reviewer checks what each column holds and what the pairs are about (section 4).
- `docs/pair-review-rules.md` lists the rules proposed for any client. Built so far: the profile, the rule list with its switches, and the check of the columns. The other entities use the general rules.

The mock-up shows all of this. Files are not really read or written in it.

## Goal
Replace IBM Initiate Pair Manager for reviewing MDM candidate pairs, so that match thresholds can be calibrated.
- **Pair Manager, modernised:** open the MDM `.xls`, decide Yes / No / Maybe, save the same file.
- **Assisted review:** fixed rules suggest a decision with reasons. The reviewer decides.

Not included: other file formats, cloud AI, several people working in the same file at the same time (section 14 gives each reviewer a file), changes to the MDM file beyond the Same? column.

## Where it runs
- Everything runs in the browser. The file is not uploaded and there is no new API route.
- It is a new item, "Sample Pair Manager", in the existing page. It shares the login, theme and styles.
- **Nothing from the file is stored in the browser.** Only display choices are remembered: the label layout (column names, order, shown or hidden), row order, row density and theme.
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
| Another browser, or company policy blocks it | Downloads a copy named `<file>_reviewed.xls`. The original is left alone. |
| File is open in Excel | "Close it in Excel, then save again", with "Download a copy". |
| File changed since it was opened | It is not overwritten. The reviewer can save as a copy. |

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
- Decisions are never kept in browser storage.

## 3. Reviewing a pair
- Title: file name. Then "Pair x of N", score and match status.
- Key-field chips, then the grid: label, member 1, member 2, comparison. Each comparison has an icon and a word, so colour is never the only sign.
- Values are in a monospace font and start at the same position for both members, so characters can be compared by eye.
- Filters: All / Undecided / Yes / No / Maybe, score range, "Has a conflict", "False positive candidates" (section 5), and "Decided by" (a person, accepted suggestion, a rule, already in the file).
- Go to pair number, previous, next, and "Go to the next pair after deciding".
- Undo, including undo of a bulk accept in one step.
- Configure labels: show or hide, drag, or use the up and down buttons from the keyboard.
- **Row order:** file order, own label order, or differences first (section 13).
- **Row density:** comfortable or compact.
- **Focus mode:** only the pair and the decision buttons. Escape leaves it.
- **After each decision** a short message such as "Pair 47 marked Yes" with Undo appears in the decision bar. It never covers values.
- **Command palette (Ctrl+K):** go to a pair, filter, open a bulk rule, save. Opening a rule shows its preview; the palette never applies one.
- **Colours:** green, amber, red and grey describe evidence. Decisions use blue (Yes), the text colour (No: near-black, near-white in dark mode) and orchid (Maybe), each with its letter or word. No decision uses green, amber, red or grey.
- **Contrast of the badge text**, light / dark: Yes 6.0 / 5.4, No 13.3 / 13.8, Maybe 5.2 / 7.0. At least 4.5 is needed. Yes and Maybe also stay apart for colour-blind readers.
- Transitions last 150 ms and are off when the system asks for reduced motion.
- Works in light and dark, and from 375 px wide.

| Tab | Purpose |
|---|---|
| Review | One pair at a time |
| Table | Many pairs, multi-select (section 13) |
| Rules | Bulk rules with a preview (section 13) |
| Suggestions | Section 5 |
| Thresholds | Section 6 |
| Accuracy | Section 7 |
| Team | Section 14 |

| Key | Action |
|---|---|
| Y / N / M / U | Yes / No / Maybe / Undecided |
| Left / Right | Previous / next pair |
| F | Focus mode on or off |
| Ctrl+S | Save |
| Ctrl+Z | Undo |
| Ctrl+K | Command palette |

Keys do nothing while typing in a field or with a dialog open. The letter and arrow keys can be switched off.

## 4. Comparing values
Each column has a field type: full, first, middle or last name, organization name, PAN, Aadhaar, passport, driving licence, voter ID, ID of any kind, birth date, gender, mobile, email, address line, city, district, state, postal code, a number such as the customer or account number, other text, or not used. `pair-fields.js` suggests the type from the column name. The rules read the type only, never the name. A field about another person (father, spouse, nominee) is marked and says nothing about the member.

The type gives the role, which says how values are compared (name, PAN, Aadhaar, passport, driving licence, voter ID, birth date, gender, phone, email, postal code, address, city). In a column for an ID of any kind the shape of each number says which ID it is. Unknown columns are compared as plain text.

### Columns and entity, before any rule runs
A file opens on the screen "Check what the columns hold". No pair is compared until the reviewer presses Continue.
- **One line per column:** its name, the suggested type, a tick for "About another person", and why: suggested from the name, from the client profile, as confirmed before, changed by the reviewer, or "Not recognized: compared as plain text".
- **The entity:** person, organization, vendor, employee, account, credit card, collateral or something else. It is Person unless the profile says otherwise; the app does not guess it.
- **Only Person has a preset today,** the SOP rules. Any other entity uses the general rules (section 5), and the screen says "General rules - not yet confirmed against the SOP". Joint and spouse names are looked for in persons only.
- **"Not used"** leaves a column out. It is not compared and gives no evidence.
- **Close file** goes back without comparing anything.
- **Later:** "Columns and entity" on the Rules tab (also a command) opens the same table. Continue compares all pairs again. No decision changes.
- What the reviewer confirmed is kept for the next files until the page is reloaded. Save profile keeps it for good.

| Result | Colour | When |
|---|---|---|
| Exact match | green | Same value. Case and extra spaces are ignored. |
| Similar | amber | Name: all words of the shorter name find a partner (see "Names, word by word"), or a tag or an S/O part was left out. Phone: same last 10 digits. Birth date: day and month swapped. Address: at least 60% of words shared. |
| Conflict | red | Two valid but different PANs, Aadhaar numbers, passports, driving licences, voter IDs, birth dates or genders. Also a possible joint or spouse name (section 5). |
| Different | none | Different names, phones, emails or addresses. People have several, so this is not a conflict. |
| Not evidence | grey | Blank on either side, a placeholder, or an ID with an invalid format. The same gender too: it is no identifier. **Two equal placeholders are grey, never green.** |

All values are shown on screen as "How pairs are compared". The word lists and placeholder values come from the client profile (below); these are the ones of the default profile. The shapes and limits that fit any client stay in `pair-rules.js`.
- **Placeholders**, in the named lists `PLACEHOLDERS`, `PLACEHOLDER_EMAILS` and `PLACEHOLDER_SHAPES`:

| Field | Not evidence |
|---|---|
| Any | NA, N/A, NULL, NONE, UNKNOWN, "-", "." |
| Name | every word is NA, UNKNOWN or TEST |
| Birth date | 1900-01-01, 1901-01-01, 1970-01-01, 9999-12-31, however written |
| Mobile | one digit repeated, 1234567890, 0123456789, 123456789, 9876543210, fewer than 10 digits |
| Aadhaar | one digit repeated, 123456789012, or a wrong check digit (Verhoeff) |
| PAN | ABCDE1234F, all letters the same, digits 0000 |
| Passport, driving licence, voter ID | only zeros |
| Email | na@, test@, noemail@, abc@abc.com, and the domains example.com, .org, .net and .in |
| Postal code | 000000, 111111, 999999 |
| Gender | 0, U, UNKNOWN, NA |

- **Aadhaar** is shown with its last 4 digits only. "Show Aadhaar" reveals it until the file is closed; nothing about it is stored.
- **Driving licence:** any value that is not a placeholder counts, compared without spaces and hyphens. Fields beside the number (issuer, type, dates) are not read as a licence. In a KYC column, which can hold any ID, only the 15-character form is read as a licence.
- **Names:** `NAME_RULES`, below.

### Client profile
A profile is a JSON file (`<name>.pair-profile.json`) with the word lists, the placeholder values, the note for MDM, the entity, the rule switches, and the type of each column. It holds no value of a pair and no decision. `pair-profile.js` holds the default one and checks every file it reads.

- **Load, save, use the default:** on the Rules tab. The profile in use stays until the page is reloaded and applies to the next files too. The browser does not store it.
- **Loading with a file open** compares all pairs again and gives new suggestions. No decision changes, and a decided pair keeps its note for MDM.
- **A list the file leaves out** keeps its default. An empty list is empty. A file with an unknown setting, field type or a wrong entry is refused, and nothing changes.
- **A column the profile does not name** keeps the type the reviewer confirmed for it, else gets the type its name suggests. "Use the default" forgets what was confirmed.
- **A file without an entity** leaves the entity as it is.
- **Never committed:** `.gitignore` leaves `*.pair-profile.json` out, because a profile belongs to a client.
- To change a list, save the profile, edit the JSON file and load it. The app has no editor for the lists.

### Names, word by word
Titles, tags and relation parts are taken off first. Each remaining word is then paired with one word of the other name. The strongest kind of pairing goes first:

| Order | Pairing | Example |
|---|---|---|
| 1 | Same word, in any position | KUMAR = KUMAR |
| 2 | Spelling variant from the list | MOHD = MOHAMMED |
| 3 | Similar spelling, in words of at least 5 letters | SRINIVAS = SHRINIVAS |
| 4 | Initial | K = KUMAR |
| - | Optional word without a partner | DEVI in ANITA DEVI and ANITA |
| - | No partner | shown as "only in member 1" or "only in member 2" |

- **The names fit** when every word of the shorter name has a partner, and at least two words are paired. One pair is enough when it is the same word or a listed variant and nothing else is left over except optional words: ANITA DEVI fits ANITA, but not ANITA SHARMA. The result is Similar.
- **Exact match** needs the same words in the same order, and no tag or relation part, unless the two values are completely equal.
- **Shown under the names:** the pairings that are not plain equal words, for example "MOHD = MOHAMMED variant" and "STAFF left out". The characters that differ are marked, but only when at least half of the word is the same; otherwise the marks would cover everything.
- **HUF is more than a suffix:** it is removed for the comparison, but HUF on one side only still leads to No (section 5, rule 1).
- A name that fits never gives Yes alone. What else it needs is in section 5.

```js
const NAME_RULES = {           // the one place to edit: add a word or a row
  titles: ["MR", "MRS", "MS", "SMT", "SHRI", "SH", "KUMARI", "DR"],
  tags: ["STAFF", "STF", "HUF", "CODE"],
  relations: ["S/O", "D/O", "W/O", "H/O", "C/O"],
  variants: [                  // each row is one name
    ["MOHD", "MD", "MOHAMMAD", "MOHAMMED", "MUHAMMAD"],
    ["GH", "GHULAM"],
    ["SK", "SHAIKH", "SHEIKH"],
    ["BHAT", "BHATT", "BUTT"],
    ["KR", "KUMAR"]
  ],
  optional: ["DEVI", "KUMARI"]
};
```
- **Titles** are left out without a note. **Tags** are left out and noted; CODE also takes the number after it.
- **Relations:** the marker and all text after it are left out, also when written "S / O" or "S/O.". Different fathers' names are therefore not evidence.
- **KUMARI is in two lists.** At the front of a name it is a title. Anywhere else it is an optional word, and it is never taken as a misspelling of KUMAR.
- **Optional words** may be missing on one side. As the first word they count: DEVI PRASAD is not PRASAD.
- These are your lists of 2026-12-23. **Different first names mostly lead to No** (section 5, rules 5 and 6), so a missing row can cause a wrong No suggestion. Add rows as you find them.
- The list is shown on screen under "How pairs are compared". It is not learned from files.

### Similar spelling
```js
const SIMILAR_WORDS = { atLeast: 0.90, minLetters: 5 };
const SAME_SOUND = [[/X/g, "KSH"]];
```
- Two name words are similar when their **Jaro-Winkler similarity is at least 0.90**. This replaces the earlier "one letter different" rule.
- **Short words are stricter:** if either word has fewer than 5 letters, the two must be equal or in the variant list. One letter weighs too much in a short word: RAJ and RAJA reach 0.94, AMIT and AMITA 0.96. RAM and RAJ (0.82) stay different either way.
- **X is read as KSH before measuring.** LAXMI and LAKSHMI reach only 0.83 as written. Read this way they are equal, and so are LAXMAN and LAKSHMAN.

| Similar | | Different | |
|---|---|---|---|
| PRASAD, PRASHAD | 0.97 | SUNIL, SUNITA | 0.89 |
| SRINIVAS, SHRINIVAS | 0.97 | VIJAY, VINAY | 0.89 |
| SANTOSH, SANTHOSH | 0.93 | KAVITA, SAVITA | 0.89 |
| PRAVIN, PRAVEEN | 0.91 | SURESH, RAMESH | 0.78 |

### Known different names
```js
const KNOWN_DIFFERENT_NAMES = [
  ["RAMESH", "RAJESH", "RAKESH", "MAHESH", "NARESH", "SURESH", "DINESH", "MUKESH", "RITESH", "HITESH"],
  ["SUNIL", "SUSHIL"], ["ANITA", "ANIKA", "ANKITA"], ["SUDESH", "SURESH"], ["VINOD", "VIJAY"], ["PRIYA", "PRIYANKA"]
];
```
- **Two words in one row are different names, whatever their similarity.** RAMESH and RAJESH reach 0.91, the same as PRAVIN and PRAVEEN, so no limit separates real names from spelling variants. This list does.
- Only the listed words are covered. RAJESH still fits its own misspelling RAJESHA, and the initial R.
- A row says nothing about another row: SUDESH and SURESH are listed as different, SUDESH and RAMESH are left to the similarity.
- A pair of words may not be in this list and in the variants. A test checks it.
- **Remaining weakness:** two real names that are not listed can still count as similar. A similar first name is therefore weak evidence: only a matching PAN or passport can still give Yes (section 5). Add rows as you find them. The list is shown under "How pairs are compared".

### Initials written together
```js
const SHORT_REAL_NAMES = [
  "OM", "JAI", "RAM", "RAJ", "ANU", "SAI", "DEV",
  "ADI", "ALI", "AVI", "BAL", "EVA", "GUL", "HEM", "IRA", "JAY", "JOY", "LAL", "PAL", "RIA", "ROY", "RUP", "SAM", "TEJ", "UMA", "VED", "VIR", "ZIA",
  "DAS", "DEY", "JHA", "RAO", "SEN"
];
```
- **A given name of 2 or 3 letters is split into initials** (RK is read as R K) only when all of these hold:
  - it is not a given name of the other member, as the same word or a listed variant (SK stays whole beside SHAIKH);
  - it is not in the list above;
  - the surnames agree, and every letter then fits a given name of the other member, in order. RK SHARMA fits RAVI KUMAR SHARMA. RK SHARMA does not fit RAVI SHARMA, and KR SHARMA does not fit RAVI KUMAR SHARMA.
- **A word that could be initials is never a different first name.** RK SHARMA and MEENA SHARMA do not fit, but the names alone never give No. It takes a different PAN, passport or birth date, or HUF on one side.
- **A listed name is a full name.** RAM SHARMA and RAVI SHARMA have different first names.
- The last row holds short surnames, because a surname can stand first: RAO ASHA.
- **List only names that stand on their own.** A short form such as RAV is left out on purpose: listed, it would make RAV SHARMA and RAVI SHARMA different first names, so No. Unlisted, they are Maybe.
- The list can be edited and is shown under "How pairs are compared".

### Details settled while building step 2
- **Dates** are read as `YYYY-MM-DD` (also with a time), `YYYYMMDD` and `DD/MM/YYYY`, day before month. The same date in two forms is Similar, "same date, written differently". An impossible date is "not a valid date" and not evidence.
- **Two different valid birth dates** are a conflict with the note "both valid".
- **Placeholders** are recognised in these forms too, and a postal code 000000 stored as the number 0 is also a placeholder.
- **A value without a letter or a digit** (a comma, dashes, a star) is a placeholder in every field.
- **Relation markers** also count when glued to the next word (S/OMOHAN). All text after the marker is left out, so a HUF written there is not seen.
- **Names in other scripts** are compared letter by letter. They are never dropped.
- **"Words shared"** applies to address columns only, and counts repeated words.
- **Column roles:** city, district and state are checked before name, so a column such as "city name" is compared as a place.

## 5. Suggestions
The first rule that applies decides. **The first words of the reason name the SOP rule**, for example "SOP Yes: matching PAN or passport; same PAN; same name". Reasons are fixed words and contain no values.

**An identifier** is a PAN, Aadhaar, passport, driving licence, voter ID, real birth date, mobile or email. Email has the same weight as mobile. Gender is not an identifier; a different gender is only a warning.

**Yes is suggested in five ways only:**

1. **Definite match:** a same, variant or compatible name, any matching identifier, and the same address. The address is the same postal code, the same city and state, or the same address line.
2. The same valid PAN or passport, and the names fit.
3. The same or a variant name, and the same real birth date.
4. The same or a variant name, the same mobile or email, and the same city or postal code.
5. A compatible name (initials, or no middle name on one side), the same real birth date, and the same mobile, email, city or postal code.

The rules are listed in the order they are tried. The numbers are names only, so 16 and 15 stand where they apply.

| # | Evidence | Suggestion | Confidence |
|---|---|---|---|
| 1 | HUF on one side only | No | High with different PANs, else Medium |
| 16 | Joint or spouse name (below) | No | High |
| 2 | Different valid PANs | No | High; Low when the name and Aadhaar agree, or the name, the birth date and a mobile or email |
| 3 | Different real birth dates, but another ID is the same | Maybe | Low |
| 4 | Different real birth dates | No | High; Medium when the name and a mobile or email agree |
| 5 | Different first names, but an ID is the same, or both the real birth date and a mobile or email | Maybe | Low |
| 6 | Different first names, even with only the same birth date, or only the same mobile or email (family). Never for a word that could be initials, such as RK | No | High when gender or a valid ID also conflicts, else Medium |
| 7 | Different valid passports, with no matching ID or birth date | No | Medium |
| 8 | An identifier is the same and the name fits, but the gender differs | Maybe | Low |
| 15 | Way 1: the definite match | Yes | High |
| 9 | Way 2: same PAN or passport, and name fits | Yes | High |
| 10 | An ID is the same, but names do not fit, or a name is missing | Maybe | Low |
| 11 | Way 3: same or variant name, and same real birth date | Yes | High with the same mobile, email or ID, else Medium |
| 12 | Way 4: same or variant name, same mobile or email, and same city or postal code | Yes | Medium |
| 13 | Way 5: compatible name, same real birth date, and same mobile, email, city or postal code | Yes | Medium |
| 14 | Anything else | Maybe | Medium when the names fit with a clear first name and no ID conflicts, else Low |

- **An address alone is never enough**, and neither is a name with an address.
- **Different valid Aadhaar numbers stop every Yes:** a person has one for life. A different passport, driving licence or voter ID stops Yes unless another ID is the same, because these can be issued again.
- **City and state count even when the postal codes differ.** The reason then says "different postal codes".

### Rule list: switches and missing columns
The Rules tab lists every rule in the order it is tried, with its ID ("SOP 8"), a plain description and its result.
- **Each suggestion shows the ID of its rule**, in the list, on the pair and in the review report.
- **A rule can be switched off, except SOP 14** ("anything else"), which every pair needs. All rules start on.
- **A rule that is off never makes a pair Yes.** The pair gets Maybe, Low, or the result of a later No or Maybe rule. Otherwise switching off a No rule would let a later Yes rule decide the pair.
- **A rule whose columns are missing is off by itself, and the list says why:** "Off: this file has no PAN column". It cannot fire in such a file.
- **Switching a rule changes suggestions, never decisions.** A decided pair also keeps the rule and reasons it was accepted with.
- The switches are part of the client profile (section 4).

**Proposed rules** have a list of their own below it. They come from `pair-review-rules.md`, are not confirmed against the SOP, and all start off. With all of them off every suggestion is the one of the SOP rules.
- **Cleaning:** C6 noise phrases in names, C9 numbers without spaces and hyphens, C12 gender O as not known. Switching one compares all pairs again.
- **Suggestions, for persons, all Medium:** S1 wrong entity (it turns some No answers into Maybe), P4 and P5 same customer number, P6 same Aadhaar, licence or voter ID, P8 different passports are Maybe, P11 only name and birth date are Maybe.
- **O5, for entities without a preset only:** two full GSTINs with the same PAN inside count as the same PAN. The reason reads "same PAN, different state registration", or "another registration in the same state".
- Each rule for persons stands just before the SOP rule it replaces: S1 before SOP 3, P5 before SOP 6, P8 before SOP 7, P4 and P6 before SOP 10, P11 before SOP 11. So a joint or spouse name, HUF and different PANs always come first, and different birth dates come before all but S1.
- A proposed Yes is held back to Maybe by an SOP rule that is off, as above. Different Aadhaar numbers or genders stop P4 and P6.

### General rules and layers
The general rules G1 to G11 of `pair-review-rules.md` stand under every preset. They are asked after it and decide only the pairs it leaves undecided. They are on from the start, are not confirmed against the SOP, and the screen says so.
- **The layers never switch each other off.** A preset rule or a cleaning rule that is on leaves every general rule on. One general rule can be switched off on the Rules tab, and is then held like an SOP rule.
- **Person:** SOP 14 gives every pair that is left Maybe, so no pair of persons reaches the general rules. The Rules tab says this.
- **Any other entity** has no preset yet, so the general rules decide. Every result is Medium, except G6, G7 and G8 for an account, card or collateral (Low). When none applies: Maybe, Low, "No rule applies: not enough information".
- **Order:** G4, G3, G2, G1, G11, G9, G10, G5, G6, G7, G8. A conflict between IDs comes first.
- **Strong IDs:** PAN, Aadhaar, GSTIN and the customer, employee, vendor, account, card and collateral numbers. Different customer, employee and vendor numbers are ignored. An account, card or collateral is known by its own number only; every other ID in its file is of the owner. Without that number, a match of the owner on G6 is Maybe, Low, not Yes.
- **GSTIN:** only a full GSTIN counts. Two with the same PAN inside are one company registered twice: neither the same nor different, unless O5 is on.
- **Dates:** birth date or date of incorporation. Different dates or genders stop G1 and G6.
- **Clearly different names (G10):** another first name, or two companies that share no word once the noise words of the profile (`companyNoise`: PVT, LTD, INDIA, M/S, & and others) are left out. When nothing else is left of a name, G10 does not apply. The noise words change no other rule.
- **The layer** ("Person preset", "General rules" or "No rule") stands beside the rule ID in the list, in the strip above a pair and in the review report.

### Joint and spouse names
MDM matches one person with a couple by mistake: RAVI SHARMA and RAVI SHARMA MRS MEENA SHARMA. The SOP owner's decision is **No, High**, with the note "Apply False Positive Filter in MDM". The words are in `JOINT_NAMES`.

A pair is a candidate when exactly one of the two names holds a second person, and the other name is one of the two people:

| Marker | Also needed |
|---|---|
| MRS, MR, SMT, AND or & between two names, JT, or W/O or H/O with a name after it | Nothing. The marker is enough, whatever the genders. |
| W/O or H/O, and the other name is the one before it | Different genders |
| None, but the longer name is the shorter one plus another given name | Different genders |

- **The wife or husband alone is one person:** MEENA W/O RAVI and MEENA is compared as the same name, and is a candidate only when the genders differ. MEENA W/O RAVI and RAVI is always a candidate.
- **Another given name, without a marker:** a surname must stand between the two given names, as in RAVI SHARMA MEENA. The surnames known for this are in `JOINT_NAMES.surnames`; a word that stands twice is one too (RAVI BORKAR MEENA BORKAR). One more surname is never enough: RAVI and RAVI SHARMA, or RAVI KUMAR and RAVI KUMAR SHARMA.
- Words that can be either (KUMAR, SINGH, DEVI, in `JOINT_NAMES.others`) are never read as another person. With a surname that is not listed, a pair without a marker is compared as usual.
- When both names hold two people, they are compared as usual.
- The rule also wins over a matching PAN: a joint record often carries the PAN of its primary holder. The reason says "same PAN - likely the primary holder's". For another matching ID it says which one is the same.
- SHRI, SH and MS between two names are not markers.
- **The note** appears on every candidate that is No, however it was decided. "Remove the note" takes it away; a new decision brings it back.
- The filter "False positive candidates" shows these pairs. The export is in section 8.

Common cases of rule 14:

| Evidence | Reason starts with |
|---|---|
| Name and mobile or email, but the city and postal code differ, are blank or are placeholders | SOP Maybe: name and mobile or email, without the same city or postal code |
| Compatible name and birth date, but not the same mobile, email, city or postal code | SOP Maybe: compatible name and real birth date, without the same mobile, email, city or postal code |
| Compatible name and mobile or email, but the birth date is blank, a placeholder or has day and month swapped, and the address is not the same | SOP Maybe: compatible name and mobile or email, without the same real birth date or address |
| Same Aadhaar, driving licence or voter ID and a name that fits, but not the same address | SOP Maybe: matching Aadhaar, driving licence or voter ID, without the same address |
| First name only similar, with a mobile or email | SOP Maybe: similar first name with only a mobile or email |
| Same name and birth date, but different valid passports (Low) | Not in the SOP, so Maybe: strong evidence disagrees |
| Any other partial match | SOP Maybe: partial match without a PAN or passport |

- **Same or variant name:** every word is the same or a listed variant (section 4). Tags such as STAFF and optional words do not count. A word that is only similar, or a surname on one side only, makes it a partial match.
- **Compatible name:** the surnames are the same or a listed variant, and the given names fit in the same order. One side may hold an initial or leave middle names out: R KUMAR SHARMA, R K SHARMA, RK SHARMA, R SHARMA and RAVI SHARMA all fit RAVI KUMAR SHARMA (for RK see section 4, "Initials written together"). The first names must belong together, so K SHARMA does not fit. Not compatible either: a wrong initial, two different middle names, a similar spelling, a surname that is missing or only an initial, and S DEVI with SITA DEVI, because DEVI is an optional word.
- **Same city or postal code** (rules 12 and 13): one of them must match and be real. A different postal code is another locality, even in the same city.
- **Same address line** (rule 15): the same line, or a similar line in the same city, with the same house numbers and nothing else in the address different.
- **Placeholders never match**, and neither does text in an email column that is not an email address ("none given").
- Columns about relatives (father, mother, spouse, nominee, guardian) are not used at all. First, middle and last name columns are read as one name.
- Columns of one kind count together: a match in any of them wins over a conflict in another.

- Rules 3, 5, 8 and 10 are my addition: the SOP does not say what to do when strong evidence disagrees (decision 3).
- **Without a matching ID, rule 5 needs both the birth date and a mobile or email.** A different gender still leaves it at Maybe. Different valid IDs or HUF on one side still give No.
- Passports are renewed with a new number, so a different passport alone is weaker than a different PAN (decision 2).
- The Suggestions tab lists undecided pairs, most confident first. The reviewer can accept one, accept all of one kind at or above a confidence, or open the pair and decide otherwise. Each accept is one step of Undo, and pairs that have a decision are never changed.
- **Nothing goes into Same? without an explicit accept.** "Accept all" starts at **High confidence only**; Medium or Low must be chosen each time. It first shows how many pairs it will change.
- On the Review tab suggestions are hidden by default, so they do not influence a manual review. The "Suggestion" switch shows them until the file is closed.

On synthetic batch A the rules agree with the intended answer for 114 of 120 pairs. The other 6 are Yes in the file and Maybe here: they have the same mobile but another city, with no real birth date. No suggested Yes or No is wrong. On batch B they agree for all 40 decided pairs. **This proves little, because I made both the data and the rules.** The accuracy tab on your reviewed files is the real test.

## 6. Thresholds
- **Autolink** = the lowest score where the reviewed pairs at or above it are at least X% Yes.
- **Clerical review** = the highest score where the reviewed pairs below it are at least Y% No.
- Defaults: X = 95, Y = 95, and at least 10 reviewed pairs on that side. All three can be changed on screen.
- Maybe counts as neither Yes nor No. Undecided pairs are left out, and their number is shown.

| Case | What is shown |
|---|---|
| No score meets the rule | "No score meets the rule yet" and no number |
| Clerical above autolink | A message that they cross, and no review count |
| Weak scores hidden by strong ones above them | The result within 1.0 score of the line, beside the total |
| The sample does not follow the real score spread | A second percentage, weighted by the Score Counts frequencies |
| Some decisions are accepted suggestions or bulk rules | How many came from each source, always shown: these show what the rules think, not what a reviewer saw |
| Some pairs were decided by a rule with a score condition | They are **left out by default**. A checkbox beside the chart says how many and includes them: "Include 11 pairs decided by rules that use the score" |

| Many pairs were decided in bulk | The counts by hand, in bulk and not known are always shown. A checkbox leaves the bulk ones out; it is off at first |

**Why score rules are left out:** a rule such as "score is at least 12, mark as Yes" would put the answer into the figures that are meant to find it. Bulk rules without a score condition count. The threshold report states which choice was used. For files saved and opened again, see section 8.

### What-if lines
- The chart has two lines, clerical and autolink. They start at the suggested scores and can be dragged, moved with the arrow keys, or typed. They move in steps of 0.5 and cannot cross. "Back to suggested" resets them.
- For each of the three areas (below review, clerical review, autolink) it shows the count and share from Score Counts, and the reviewed Yes, Maybe and No.
- Mistakes are named: a No in the autolink area "would be linked wrongly", a Yes below review "would be lost".
- Moving the lines changes no decision and nothing in the file.

- From Score Counts it also shows how many pairs would autolink, go to review, or fall below review.
- **Assumption, written on the tab:** "Frequency in Score Counts is read as the number of pairs at that score in the whole population."
- Chart: Yes / Maybe / No per half score, with the Score Counts below on the same score axis, details on hover, and the same figures as a table. It uses the decision colours of section 3.

Example, all 120 synthetic pairs with their intended answers: clerical 7.0 (18 of 18 No), autolink 14.0 (38 of 39 Yes, 97.4%; 96.5% weighted). The mock-up changes some decisions on purpose, so its counts differ slightly.

## 7. Accuracy
For a reviewed file: agreement overall and by confidence, and a table of suggestion against decision.
- **Only decisions made by people count.** Those are decisions set by a person since the file was opened, and the decisions already in the file.
- The `.xls` does not say who made the decisions already in it. The tab says so, and a checkbox leaves them out. A review report opened beside the file (section 8) names them, and accepted suggestions and bulk rules among them are then left out.
- Counts only. No names, IDs or pair numbers on screen or in an export, so results from real files can be shared.
- Pairs decided by an accepted suggestion or a bulk rule are left out, because they were not decided independently. Their number is shown. Without a review report, use files reviewed without suggestions or rules.

## 8. Reports
Separate files, `.xlsx` or `.csv`. The MDM file never gets extra columns or sheets.
- **Review report:** pair number, score, suggestion, confidence, reasons, final decision, and the columns below.
- **False positive candidates** (for the MDM team): pair number, both memrecno and the note. No names. It holds the joint and spouse names that are undecided or No, without those marked Yes or Maybe and those whose note was removed.
- **Threshold report:** the rule, both thresholds with their counts, the what-if lines if moved, whether score rules were included, and the table by score.
- **Accuracy report:** the counts of the Accuracy tab.
- **Agreement report** (team review): kappa per two reviewers, and the disagreements by pair number.

| Column | Content |
|---|---|
| Decided by | "Person", "Accepted suggestion", "Bulk rule", "Bulk rule with score", or "Already in the file" (its origin is not known) |
| Rule | The rule's text, for a bulk rule |
| Rule layer | Where the suggestion comes from: "Person preset", "General rules", or "No rule" |
| Suggestion rule | The ID of the rule behind the suggestion, such as "SOP 9" |
| How decided | "By hand" (one pair at a time) or "In bulk" (Accept all, a bulk rule, or several ticked pairs at once). "Not known" for decisions already in the file. |
| Reviewer | The name or initials typed in the report dialog, or the reviewer number from a team file. Optional. |
| Time | Local date and time of the last decision on the pair. "Not known" for decisions already in the file. |
| Note | "Apply False Positive Filter in MDM" for a joint or spouse name that is No, unless the reviewer removed it. Else blank. |

Undo restores the earlier decision with its earlier "Decided by" and time.

### Opening a review report beside the file (optional)
The MDM file can hold only Yes, No or Maybe. After saving and opening it again, every decision reads "Already in the file", and a score rule's pairs would count for the thresholds again. Browser storage is not an option, so the review report can be opened together with the `.xls`.
- **Read are the pair number, "Decided by", and which notes were removed.** A note counts as removed when the report has the pair as a joint name, decided No, with an empty Note. No decision and no text is taken from the report.
- "How decided" is read too, so bulk answers can still be left out of the thresholds.
- It only marks decisions that are "Already in the file". It never sets, changes or removes a decision, and pairs that are undecided now are skipped.
- The screen shows how many entries were used, and how many were not. "Remove these labels" takes them back, with the notes, in case it was the report of another file.
- A note removed or added here by hand stays as it is. A report without a Note column changes no notes.
- Keep the report with its `.xls`. The app cannot tell when a decision was changed elsewhere after the report was made.
- Without a report, the Thresholds tab says that the origin of N decisions is not known, so score rules cannot be left out.

No report contains customer names, IDs or contact values. They reuse `xlsx-writer.js`, which already guards against formulas in text.

## 9. Files
| File | Purpose |
|---|---|
| `frontend/static/pair-file.js` (new) | Read the `.xls`, edit the Same? cells, compare before saving |
| `frontend/static/pair-fields.js` (new) | Field types and entities, and the type suggested for a column name |
| `frontend/static/pair-profile.js` (new) | The default client profile; reads, checks and writes profiles |
| `frontend/static/pair-rules.js` (new) | Constants, comparison, name words, bulk rules |
| `frontend/static/pair-thresholds.js` (new) | Suggested lines, what-if areas, chart and threshold report |
| `frontend/static/pair-suggest.js` (new) | Suggestions, the Suggestions tab, accuracy |
| `frontend/static/pair-report.js` (new) | The review report, and reading one beside its `.xls` |
| `frontend/static/pair-team.js` (new) | Working files, merge, disagreements, kappa |
| `frontend/static/pair-review.js` (new) | The screen |
| `index.html`, `styles.css`, `app.js` | Menu item, view, styles |
| `tools/pair_file.js` (new) | Check a file (counts only) or save decisions into a copy, from the command line. Uses the app's own `pair-file.js`. For the MDM test before the screen exists |
| `tools/make_pair_file.py` (new, made) | Synthetic `.xls` generator. Needs `xlwt` 1.3.0 (BSD) on the developer's laptop only; not in `requirements.txt` |
| `tests/fixtures/pair_review_*.xls` (new, made) | Your 16-column layout undecided and reviewed, and a second layout partly reviewed |

No new library in the app, no backend change. The profiling engines are not touched.

## 10. Build steps
Each step is one commit, with failing tests first. Before step 1, two small commits: the GitHub Actions trigger and the sidebar.

Built so far: steps 1 to 7. Settled while building step 3:

- The browser remembers only the label names, which are shown, their order and the row order. Row spacing and the key switch return to their defaults on every visit.
- Letter and arrow keys can be switched off, in the decision bar or from the commands.

Settled while building step 4:

- "Save every N decisions" is offered in the Save dialog, so it starts with a save that worked. Later automatic saves never ask for permission. When one fails it stops, and a notice stays on the page until a save works.
- A downloaded copy does not count as saved in the opened file. After a copy, Save still writes those decisions to the original.
- When the check after writing fails, the reviewer is told not to use the file. "Try again" recognises what was written, so it is not taken for a change by another program.
- Ctrl+S never opens the browser's own "Save page", which would write the customer values to disk.
- Not tested on a real disk yet: a file that Excel has open. The tests act out the errors the browser gives for it.

Settled while building step 5:

- Marking pairs in the table counts as "A person". Neither these nor pairs marked by a rule count for the speed.
- When some selected pairs already have another decision, the reviewer chooses: mark only the undecided ones, or change all.
- Changing the filter drops the selection, so no pair out of sight can be marked from the table. A rule works on the whole file, whatever the filter shows.
- A rule has at most 4 conditions. The four starter rules only open in the editor with their preview; none is applied by opening it, also not from the commands.
- The table compares names, PAN, passport, birth date, phone and email, where the file has them. It shows 40 pairs at a time.
- Letter and arrow keys decide and move only in the Review tab.
- The marks of a rule are lost when the file is closed, unless the review report of step 7 is kept beside it.

Settled while building step 6:

- A line without a suggestion starts at the end of the scale: clerical review at the lowest score, autolink at the top.
- Percentages are cut, not rounded, so 94.96% never reads as the 95% it does not reach.
- Moved lines, the rule and the checkbox are kept while the file is open and are gone when it is closed. They are not stored in the browser.
- The threshold report (Excel or CSV) holds the rule, the sources, both suggestions, the lines on screen, the assumption, and Yes, Maybe, No and Score Counts per half score. No customer values and no pair numbers.

Settled while building step 7:

- "Accept all" goes back to High only on each visit to the tab and after each use. A double click or a held Enter accepts one suggestion, not two.
- The reviewer's name is written only beside decisions made since the file was opened.
- "Open a review report" is on the Suggestions tab. It reads the `.xlsx` or `.csv` that the app wrote, also after Excel saved it again, up to 20 MB.

| Step | Content | Main tests |
|---|---|---|
| 1 | Generator, fixtures, read and write the file | No decisions gives identical bytes. After setting Yes, No, Maybe and blank, every other cell is equal, checked by a second reader (`xlrd`). Large files, non-Latin names, bad files. |
| 2 | Comparison rules, name words and variants | Each row of section 4, each placeholder, each pairing kind, each title, tag, relation, variant and optional word; the same result with the members swapped |
| 3 | Review screen: chips, difference marks, row order, density, focus, filters, keys, palette, labels | Filter and navigation logic, rows that disagree, no input field for attribute values, keys never change a filter |
| 4 | Save to the same file or download, Save every N, reminder, warnings | Changed file, blocked save, unsaved decisions after login expiry |
| 5 | Table and bulk rules | Select-all covers every filtered pair; the preview equals what is applied; decided pairs untouched; each Undo |
| 6 | Thresholds, what-if lines and report | Each case in section 6, with hand-worked counts; score rules left out and included; the three areas add up to Score Counts |
| 7 | Suggestions, accuracy, review report | Each rule in section 5; nothing written without an accept; each "Decided by" value; no values in reports; a report beside the file relabels and never changes a decision |
| 8 | Team review | Working files hold only the reviewer's pairs; each refusal in section 14; after a merge only Same? differs from the original; kappa against a textbook example and its undefined case |

Please import one saved file into MDM as soon as that is possible. Until then, the later steps rest on a writer that MDM has not confirmed. The other check is yours too: open and save a real file without decisions, and confirm the app reports no change.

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
7. Pairs decided by a bulk rule with a score condition are left out of the thresholds by default, with a visible choice to include them (section 6).

Added 2026-12-23:

8. Maybe has its own shade, apart from the evidence colours.
9. A review report can be opened beside the `.xls`; only pair number, "Decided by" and the removed notes (24) are read.
10. Working files hold only the reviewer's pairs and need not be MDM files. Merge writes into the original.
11. The name word lists in section 4.
12. Suggestions follow the SOP exactly: Yes only in the ways of section 5. Name and email only is Maybe.
13. A compatible name (initials, or no middle name) gives Yes with Medium confidence only with the same real birth date and the same mobile, city or postal code.
14. Initials written together (RK) count as initials when they fit. A word that could be initials never gives No by itself.
15. Different first names with the same real birth date and the same mobile give Maybe, Low, not No.

From the MDM reviewer and the SOP owner, 2026-12-23:

16. Aadhaar, driving licence and voter ID are identifiers. Gender is not one; it is only a conflict signal.
17. Aadhaar is masked by default, and one with a wrong check digit is not evidence.
18. A fitting name, one matching identifier and the same address give Yes, High. A city and state alone never do.
19. A shared email is a matching identifier on its own, with the same weight as the others.
20. Placeholders in every field are named lists and never count as a match.
21. Joint and spouse names give No, High, with the note "Apply False Positive Filter in MDM". This replaces the first idea, Maybe, Low.
22. The note is in the review report and in the export for the MDM team. The reviewer can remove it.
23. A joint or spouse name stays No, High with the same PAN, which is likely the primary holder's. A marker is enough on its own, but MEENA W/O RAVI beside MEENA is one person unless the genders differ. Without a marker, the longer name must add another given name, and the genders must differ.
24. A review report opened beside the file also brings back which notes were removed.
25. Any driving licence value counts, unless it is a placeholder. ABCDE1234F and 9876543210 are placeholders.
26. A value without a letter or a digit is blank in every field. Before, a comma in the city and the state of both members counted as the same address, so a name and a mobile gave Yes, High.
27. A different passport, licence or voter ID never weakens a match on a PAN or Aadhaar, because those documents are issued again with a new number.
28. Client words and placeholder values are in a client profile, not in the rules. Today's values are the default profile. Profiles are never committed and never stored in the browser.
29. How each pair was decided, by hand or in bulk, is stored, shown and written to the reports, so bulk answers can be left out of threshold work.
30. Every rule except SOP 14 can be switched off. A rule that is off never makes a pair Yes, and switching never changes a decision.
31. Every file opens on the column types and the entity, and no rule runs before the reviewer continues. The app suggests a type and never guesses the entity. An entity without rules gets Maybe, Low.

## 13. Borrowed ideas
Added 2026-12-22, after trying another tool for reviewing pairs with synthetic data only. Ideas were taken, not code. The mock-up shows all of it, and section 10 has the build steps.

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
- **Conditions:** a field result from section 4 (exact match, similar, conflict, different, not evidence), or a score limit. All conditions must hold. Fields show their full column name, because the PAN and passport columns can end in the same word.
- **Preview first:** the number of pairs that will change, their pair numbers, and how many matching pairs are skipped because they are already decided. Nothing changes until the reviewer applies the rule.
- **Decided pairs are never touched**, whoever or whatever decided them.
- **Own Undo:** each applied rule is listed with its own Undo. It clears only the pairs that still have that rule's decision; a pair changed by hand since then keeps the new decision. The normal Undo also treats a rule as one step, in order with the other decisions.
- **Always marked:**
  - Review report: "Decided by" gets a fourth value, "Bulk rule", with the rule's text.
  - Thresholds tab: the number from bulk rules, beside the number of accepted suggestions. Score rules are left out by default (section 6).
  - Filter: "Decided by a rule".
- Rules and marks are kept in memory only. After saving and reopening, these pairs show "Already in the file", as accepted suggestions do. A review report opened beside the file brings them back (section 8).

### What we will not adopt
| Not adopted | Why |
|---|---|
| Uploading the file to a server | The pairs are customers' personal data. Section "Where it runs" says the file is not uploaded, and a server copy would need its own access rules, retention and deletion. |
| A copy of the pair data in the browser | It stays on the laptop after the review. In our test, the pairs and decisions were still in the browser after the project was deleted on the server. |

**The cost:** no list of past projects, and no resuming on another computer. To continue later, the reviewer saves to their own file and opens it again; "Save every N decisions" (section 2) limits what can be lost.

## 14. Team review
Several people review one batch, each in their own file. **The app sends nothing.** All files are read and written on the user's computer, and people pass them on in the way your company allows.

### Split
1. Open the original file. Choose the number of reviewers and the number of shared pairs (30 at first).
2. The app proposes ranges by the pairs' position in the file: the shared pairs for everyone, then an equal part of the rest for each reviewer.
3. It writes one working file per reviewer, to a chosen folder in Edge or Chrome, otherwise as downloads.

Example, 120 pairs, 3 reviewers, 30 shared: each decides 60 pairs. The first file is `pair_review_batch_b_R1_shared1-30_own31-60_working.xls`.

- **A working file holds only that reviewer's own and shared pairs.** It has the same columns, so the app opens it like any other pair file.
- **It is not an MDM file.** The name ends in `_working`, and an extra sheet says so. The app shows a notice when one is open, and never offers it for MDM.
- Each reviewer still receives the personal data of their own pairs. The Split screen says so before creating the files.
- Shared pairs are the first ones in the file. If the file is sorted by score, they are not typical of the batch, so the start of the shared range can be changed.
- Pairs already decided in the original keep their decision and are nobody's work. The screen shows how many undecided pairs each range has.

### Merge
Open the original, then add the reviewers' working files. Decisions are copied into the original by pair number.

| Check | When it fails |
|---|---|
| The columns are the same as in the original | The file is refused |
| Every pair number exists in the original | The file is refused, and the message names the pair number |
| Both member records of each pair equal the original in every cell outside Same? | The file is refused, and the message names the pair and column, not the value |
| Each pair has a file, and own pairs are in one file only | A list of missing or repeated pairs; missing pairs stay undecided |
| Decisions of the original are unchanged | Listed as a disagreement; the original's decision stays |

- **Own pairs:** the assigned reviewer's decision is used.
- **Shared pairs:** used when everyone who decided the pair chose the same. Otherwise it is a disagreement.
- **Disagreements** are listed with each reviewer's choice, and the pair number opens the pair. A pair stays undecided until a person picks Yes, No or Maybe. There is no automatic majority.
- Nothing changes until "Copy N decisions into the original". It is one Undo step, then saving works as usual: only Same? changes, with the same checks as section 2.
- Merged decisions count as "Person", with the reviewer and no time, because the `.xls` does not hold more. A settled disagreement gets the name of the person who settled it.

### Agreement score: Cohen's kappa
How far two reviewers agree beyond what chance alone would give.

`kappa = (po - pe) / (1 - pe)`
- `po` is the share of pairs with the same decision. `pe` is the share expected by chance, from how often each of the two used Yes, No and Maybe.
- It uses the shared pairs that both reviewers decided themselves. Pairs already decided in the original are left out.
- With three or more reviewers there is one kappa for each two of them, and their plain average.
- "Not defined" is shown when both gave the same single answer to every pair, because `1 - pe` is then 0.
- Under 30 pairs it says that the figure is uncertain.
- Maybe is a decision like the others: Yes against Maybe counts as a full disagreement.

| Kappa | Wording |
|---|---|
| 0 or below | No better than chance |
| up to 0.20 | Slight |
| 0.21 to 0.40 | Fair |
| 0.41 to 0.60 | Moderate |
| 0.61 to 0.80 | Substantial |
| 0.81 and up | Almost perfect |

These words are a common convention (Landis and Koch), not a pass mark. The number of equal decisions is always shown beside kappa.

**Reviewers should decide the shared pairs without suggestions and bulk rules.** If two people accept the same suggestion, kappa measures the rules and not the people. The app says so while a reviewer is in the shared range.
