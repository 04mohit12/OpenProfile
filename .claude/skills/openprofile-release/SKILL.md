---
name: openprofile-release
description: Apply an OpenProfile change as one or more step commits. Checks for a clean tree, copies each step's files, runs the full test suite, and commits only that step's files. Use when applying a step package or committing finished work in the OpenProfile repo.
---

# OpenProfile release: apply and commit step by step

Use this when applying a step package (folders `step1/`, `step2/`, … that mirror the repo), or when committing changes you made directly in steps. Work in Windows PowerShell in the repo root, with the venv active. **Stop at the first failure**; never commit a step whose tests fail.

## 0. Gather inputs
- The **expected HEAD subject** (the subject line of the commit the package was built on).
- For each step: its **folder** (or file list) and its **commit message**.
- **[GUESS]** For changes Claude made directly in Claude Code, there is no package. "Step files" means the files edited for that step; skip step 2 below.

## 1. Pre-flight (once)
```powershell
cd C:\Users\Mohit\OpenProfile
.\.venv\Scripts\Activate.ps1
git rev-parse --abbrev-ref HEAD        # expect feature/advanced-profiling
git log -1 --format=%s                 # must equal the expected HEAD subject
git status --porcelain                 # must print nothing (clean tree)
```
- If HEAD differs: stop and say which commit is expected. The package was built on another base.
- If the tree isn't clean: stop and list the files. Never stash or discard the user's work without asking.

## 2. For each step, copy its files
```powershell
$src = "$env:TEMP\op-pkg\<package>\step1"
Get-ChildItem $src -Recurse -File | ForEach-Object {
  $rel = $_.FullName.Substring($src.Length + 1)
  New-Item -ItemType Directory -Force -Path (Split-Path $rel) | Out-Null   # new folders first
  Copy-Item $_.FullName $rel -Force
}
git diff --stat --ignore-cr-at-eol
git status --porcelain                 # new files show as ??
```
- **File checks:** CRLF with no lone CR, and JS files ASCII-only. If a file shows as fully rewritten in `git diff --stat` but not with `--ignore-cr-at-eol`, line endings are wrong: stop.

## 3. Run the full test suite
```powershell
python -m pytest -q tests
```
- **Expect** the count given for this step, e.g. `573 passed, 20 skipped`. The 20 skipped are the PostgreSQL login tests.
- **On failure:** do not commit. Undo this step's files:
  - `git checkout -- <changed files>`;
  - remove the new files it added (only those).
- Then report the failing test names.

## 4. Commit only this step's files
- Stage each file by name. Never use `git add .` or `-A`.
- For a file stored with CRLF in the index (`git ls-files --eol <file>` shows `i/crlf`), use `git -c core.autocrlf=false add <file>`. Otherwise use plain `git add <file>`.
```powershell
git add <file1> <file2> ...
git diff --cached --stat               # only this step's files
git commit -m "<step message>"
git log -1 --oneline
```
- **[GUESS]** Commit trailers: earlier commits carried Co-Authored-By/session trailers added by the chat tooling. In Claude Code, use its default attribution unless the user says otherwise.

## 5. Repeat 2–4 for the next step
Each step starts from a clean tree: `git status --porcelain` must print nothing.

## 6. Finish
- Show `git log --oneline -<number of steps>` and `git show --shortstat` for each commit. The stats should match the package's per-step summaries (within a line or two).
- **Do not push** unless the user asks. After a push, Render auto-deploys from `feature/advanced-profiling`. Remind the user what to check on the live site.
- If the step changed `requirements.txt`, run `python -m pip install -r requirements.txt` before the tests. A new binary package must import on the office laptop (see `docs/environment.md`).
