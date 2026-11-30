# Publication audit

This repository was audited with the course audit prompt, run by an AI
coding assistant (Claude) from the repository root. The audit itself was
read-only: it did not change files, run project code, commit or push. Fixes
were made afterwards; the audit file was added through a pull request.
Secret values and personal details are not reproduced here.

## Run 1 — before fixes (2026-11-30)

### What was checked

- All 19 tracked files on `main`, the branches `version-1` and
  `discovery-features`, and every file version in the Git history
  (12 commits).
- Git status, untracked and ignored files, commit author and committer
  emails.
- Secrets: API keys, tokens, passwords, private keys, and the permissions of
  the GitHub Actions workflow.
- Personal data: name, email, phone number, school, employer, local file
  paths, CV details, and metadata inside the screenshot.
- Files that should be excluded, `.gitignore` rules, setup instructions and
  dependencies, and the README against the seven required topics.

### Issues found

| # | Type | Finding | Location |
|---|---|---|---|
| C1 | Confirmed | A personal email address was the author of one merge commit (created when pull request #1 was merged through the GitHub API) | Git history of `main` |
| C2 | Confirmed | The Learning section of the README was a placeholder | `README.md` |
| C3 | Confirmed | No audit record | `AUDIT.md` |
| R1 | Improvement | `data/books.db` is a generated file; explain why it is committed | `data/books.db` |
| R2 | Improvement | Workflow actions are pinned to major versions (`@v4`, `@v5`), not commit SHAs | `.github/workflows/scrape.yml` |

### Checked, no action needed

- Personal-data matches appeared only inside book descriptions in
  `data/books.db` (for example a town name or a school grade in a novel's blurb).
  That is public sandbox data from books.toscrape.com, not about the owner.
- No secrets. The workflow uses GitHub's built-in token with only
  `contents: write`, which it needs to commit the database.
- `.gitignore` covers Python caches, virtual environments, SQLite temporary
  files and OS/editor files.
- The screenshot holds only a colour profile, no text metadata.
- All other commits use GitHub noreply addresses (the owner and
  `github-actions[bot]`).

## Fixes made

| Finding | Fix |
|---|---|
| C1 | The merge commit was recreated with the same files, parents, date and message, but with the GitHub noreply address, and `main` was updated to it. Later merges are done locally so they always use the noreply address. |
| C2 | The Learning section was filled in after run 2, through separate pull requests, from the author's own points, worded with help from the AI assistant. All seven README sections are now filled in. |
| C3 | This file, added through a pull request. |
| R1 | Already covered: the README (Data persistence) and a comment in `.gitignore` explain that the website reads `books.db`, so it is committed on purpose. |
| R2 | Accepted for a course project: the versions are GitHub's own official actions. |

## Run 2 — after fixes (2026-11-30)

Same prompt and checks on the `audit` branch.

- Commit authors and committers on all branches: GitHub noreply addresses
  only.
- Secrets and personal-data scans over all files and every file version in
  the history: no new findings (only the book descriptions noted above).
- Working tree clean, no generated or local files tracked except
  `data/books.db` (intentional).
- README contains all seven sections; the Learning text was still to be
  written by the author at this point (done afterwards, see C2).

In addition (outside the read-only audit): the 10 scraper tests pass on the
saved copy of the site, the database holds 1,000 books in 50 categories, the
"Scrape books" workflow last ran successfully on 2026-11-26, and the GitHub
Pages deployment after the history fix succeeded.

## Remaining limitations

- GitHub may keep old, unreferenced commits on its servers after history is
  changed. That is outside this repository's history.
- The database is only as fresh as the last workflow run (see README,
  Limitations).
- Finding no issues does not prove the project is safe.
