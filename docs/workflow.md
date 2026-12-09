# Workflow

## How changes are made
- **Small, separate commits,** each with tests.
- **Bugs:** write a failing test first and show it fails, then fix.
- **Explain each change:** which files change, why, how to test it, and the expected result.
- **List the verification:** every test (name or input, and expected result) and any other check run.
- **Frontend edits:** work from the current file in the repo, never from older copies. In chat, exact find-and-replace blocks were requested. **[GUESS]** In Claude Code, editing the file directly is fine.
- **Before shipping a new analysis:** try it on a realistic file and look at what it reports (column names and counts only for real data).

## Packaging (as used so far)
- Changes were delivered as zip packages with a PowerShell apply script. Each package holds `step1/`, `step2/`, … folders that mirror the repo.
- **For each step, the script:**
  - checks the HEAD subject and that the tree is clean;
  - copies the step's files into the repo;
  - runs the whole test suite;
  - commits only that step's files.
- **Files:** CRLF with no lone CR (otherwise git treats a file as binary and rewrites it entirely). JS files stay ASCII-only.
- **Before sending:** simulate the script on a clean copy of HEAD.
- The skill **`openprofile-release`** walks through this.

## Git
- **Stage explicitly;** never `git add .` blindly.
- **Line endings:** the repo uses `core.autocrlf=true`. Files stored with CRLF in the index are added with `git -c core.autocrlf=false add`. Compare `git diff --stat` with `git diff --stat --ignore-cr-at-eol` before pushing.
- **New folders:** create them before `Copy-Item`.
- **Push only when the user says so.** Render then auto-deploys.

## Verifying live
- The user checks on the live site and sends screenshots.
- Since `acf9db7`, deploys no longer need Ctrl+F5: the page and static files are sent `no-cache`.

## Data and dependencies
- **Secrets:** never ask for or repeat them.
- **Real data:** the MDM extract (doctors' names, mobiles, emails) and the bank profiling workbook are for verification only. Never commit them, print their values, or send files built from them. Column names may be inspected.
- **Dependencies:** no upgrades without a compatibility check. Keep every pin.

## Docs
Update `docs/status.md` (and the affected doc) at milestones only, not after every change.
