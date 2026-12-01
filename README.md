# Job Collector

A nightly pipeline that gathers Canadian software and data engineering jobs, filters them, scores each one against your profile with Claude, and emails you a ranked digest.

```
collect -> dedupe -> filter -> score with claude -p -> email digest
```

- **Collect:** unread LinkedIn and Indeed job-alert emails from your Gmail inbox, plus the Adzuna API (Canada), plus one Google X-ray search for postings on company ATS boards (Workday, SmartRecruiters, Greenhouse, Lever, Ashby), run through [SerpApi](https://serpapi.com).
- **Dedupe:** postings already in `data/jobs.db` are skipped.
- **Filter:** rules in `config.yaml` drop postings before they reach Claude, which saves your usage limits.
- **Score:** the Claude Code CLI (`claude -p`) gives each posting a score from 0 to 100, with reasons and red flags. It uses your Claude Pro login, not an API key.
- **Digest:** an HTML email that groups postings into score tiers, followed by a health section for each source and for scoring.

The build plan this project started from is in [doc/build_guide.md](doc/build_guide.md).

## Requirements

- Python 3.11 or newer
- [Claude Code](https://claude.com/claude-code), logged in with your Pro subscription (`claude` must be on your PATH)
- A Gmail account with 2-Step Verification and an [app password](https://myaccount.google.com/apppasswords)
- Adzuna API keys (free at developer.adzuna.com)
- A SerpApi key for the Google X-ray search (the free plan at serpapi.com gives 250 searches a month). Optional: remove the `xray` section from `config.yaml` to turn that source off.

> **Never set `ANTHROPIC_API_KEY`**, whether in your shell, in `.env` or in CI. An API key takes priority over your subscription login, and scoring would then be billed to the API.

## Setup

Run these from the repo root in PowerShell.

### 1. Install

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

### 2. Create `.env`

`.env` is gitignored. Never commit it.

```dotenv
GMAIL_USER=you@gmail.com
GMAIL_APP_PASSWORD=abcdabcdabcdabcd
ADZUNA_APP_ID=...
ADZUNA_APP_KEY=...
SERPAPI_API_KEY=...
CLAUDE_CODE_OAUTH_TOKEN=...
```

| Key | Used for |
| --- | --- |
| `GMAIL_USER` | Gmail address: reading alerts (IMAP) and sending the digest (SMTP). The digest is sent to this address. |
| `GMAIL_APP_PASSWORD` | Gmail app password |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | Adzuna API |
| `SERPAPI_API_KEY` | SerpApi, for the Google X-ray search |
| `CLAUDE_CODE_OAUTH_TOKEN` | Needed only on GitHub Actions. Local runs use the `claude` CLI's own login. |

Values set in your shell environment override the ones in `.env`.

### 3. Set up job alerts

1. Create daily job alerts on LinkedIn and Indeed (for example "Data Engineer" or "Software Engineer", with location Canada or Remote).
2. Leave the alerts in your **inbox** and **unread**. The collector reads unread mail from these senders only:
   - `jobalerts-noreply@linkedin.com`
   - `donotreply@jobalert.indeed.com`
3. Alerts older than `email.max_age_days` (14 by default) are ignored.

### 4. Describe yourself in `profile.md`

Claude scores every posting against this file. Include your target roles and seniority, your tech stack, the domains you prefer, your compensation floor and your deal-breakers. The more specific it is, the better the scores.

### 5. Check that Claude works

```powershell
claude -p "reply OK" --model haiku
```

If this fails, run `claude` and log in before you go further.

## Running

Always run from the repo root, because the paths to `.env`, `config.yaml`, `profile.md` and `data/` are relative to it.

| Command | What it does |
| --- | --- |
| `.venv\Scripts\python -m jobcollector.main --dry-run` | Collects and filters, then prints the postings that would be scored and the ones dropped, with the reason. Changes nothing. |
| `... --dry-run --preview` | Same, and also writes `digest.html` so you can open it in a browser. Changes nothing else. |
| `... --preview` | Full run, including scoring and database writes, but writes `digest.html` instead of sending the email. |
| `... --limit N` | Scores at most N postings (newest first). Use it with any of the commands above to protect your usage limits. |
| `... --preview --rescore N` | Also scores the N newest already-scored postings again, for example after you change the `rubric` or `profile.md`. Needs `--preview`, so postings already emailed are not sent again. `--limit 0 --rescore N` scores only those. |
| `.venv\Scripts\python -m jobcollector.main` | **Full run:** marks the parsed alerts as read in Gmail, scores with Claude, sends the digest and updates `data/jobs.db`. |

Start with `--dry-run --preview`, then try a small real run, such as `--preview --limit 10`.

A full run prints a summary like `42 collected, 12 new, 8 to score`. It exits with **0** if everything worked, or **1** if a source, the scoring or the email failed. When one part fails, the rest still run.

## Configuration (`config.yaml`)

`config.yaml` is committed, so it must never contain secrets.

| Key | Meaning |
| --- | --- |
| `keywords`, `locations` | Adzuna searches: one query for each keyword and location pair |
| `exclusions` | Not read by the code at the moment. To drop postings, use `exclude_title_any` and `exclude_any`. |
| `model` | Not read by the code at the moment. The model used for scoring is `scoring.model`. |
| `adzuna.max_days_old` | Only Adzuna postings at most this many days old |
| `adzuna.max_pages` | Pages per query (50 results per page) |
| `email.max_age_days` | Ignore unread alerts older than this |
| `xray.query` | Your Google X-ray search: a raw query string, or a Google search URL pasted from the browser (its `q=` and `tbs=` are used). Remove the `xray` section to turn this source off. |
| `xray.recency` | Google time filter (`qdr:d` day, `qdr:w` week, `qdr:m` month) when the query has no `tbs=` of its own |
| `xray.results` | How many top results to fetch (1 to 100). Google returns 10 per page and each page is one SerpApi search, so 20 is at most 2 searches per run. Paging stops early when Google has fewer results. |
| `include_any` | Keep a posting only if its title or description has at least one of these terms |
| `exclude_title_any` | Drop a posting if its **title** has one of these terms (for example "director" or "intern") |
| `exclude_any` | Drop a posting if its title or description has one of these terms (for example "security clearance") |
| `locations_ok` | Drop a posting whose location matches none of these. Postings with no location are kept, and Claude judges them. |
| `rubric` | Scoring criteria passed to Claude. The parts should add up to 100. |
| `scoring.model` | Model passed to `claude -p --model`. `haiku` uses the least of your Pro limits. |
| `scoring.batch_size` | Postings per Claude call |
| `scoring.timeout_seconds` | How long to wait for each Claude call |
| `digest.strong`, `digest.good`, `digest.maybe` | Lowest score in each tier. Postings below `maybe` are listed briefly. |
| `digest.max_jobs` | Most postings in one email. The rest wait for the next digest. |

Filter terms match whole words, ignore case, and also match a plural "s" ("engineer" matches "Engineers"). An empty or missing list filters nothing.

**Google X-ray:** edit `xray.query` by hand. Build and test the search in your browser, then paste the URL. Only results that link to a posting on a recognized ATS are kept, and the digest's health line counts the rest. If that count is high, your `site:` terms point at a site the parser does not know yet (see `src/jobcollector/sources/ats_urls.py`). X-ray postings have no location, so `locations_ok` cannot drop them and Claude judges the location from the snippet. Budget: at most 2 searches a night, about 60 a month, within the free plan's 250. Autocorrect is turned off (`nfpr=1`): otherwise Google may "correct" the query, drop its `site:` terms and return job boards instead of ATS postings.

A bad value, such as a missing rubric or a batch size of 0, stops the run with an error before any work starts.

**Tuning:** run `--dry-run` and read the "Dropped" list to see why postings were filtered out. If the scores look wrong, edit `profile.md` and the `rubric`. Expect a few rounds of changes before the top results look right.

## Nightly runs on GitHub Actions

`.github/workflows/nightly.yml` runs the full pipeline every day at 10:00 UTC (5 a.m. Eastern in winter). You can also start it by hand from the **Actions** tab with **Run workflow**. Use a **private** repository, because the workflow commits your job database to it.

1. On your machine, run `claude setup-token` and copy the token. It lasts about a year, so set a reminder to renew it.
2. In the repo, go to **Settings → Secrets and variables → Actions** and add these six secrets: `CLAUDE_CODE_OAUTH_TOKEN`, `GMAIL_USER`, `GMAIL_APP_PASSWORD`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` and `SERPAPI_API_KEY`. Do not add `ANTHROPIC_API_KEY`.

Each run:

1. checks that all six secrets are set;
2. runs a short Claude smoke test, so an expired token or a used-up limit stops the run with a clear error;
3. runs the pipeline;
4. commits `data/jobs.db` back to the repo if it changed. This happens even if the pipeline failed, because alerts may already be marked as read and only the database records that.

## State and reruns

All state lives in `data/jobs.db` (SQLite): which postings have been seen, their scores, and which ones have been emailed.

- **Reruns are safe.** A posting is never scored twice. Postings that could not be scored, for example because of a usage limit, are retried on the next run. A posting is marked as emailed only after the email is sent.
- **Alerts with no readable postings stay unread**, so a later run can retry them once the parser is fixed.
- **Local runs and the nightly job share the database.** The workflow commits `jobs.db` every night, and git cannot merge two changed copies of a binary file. Locally, stick to `--dry-run`. If you did a full or `--preview` run, discard your copy before pulling:

  ```powershell
  git checkout data/jobs.db
  git pull
  ```

## Troubleshooting

The health section at the bottom of each digest shows what went wrong, and the subject line ends in "(problems)" when something failed.

| Symptom | Likely cause and fix |
| --- | --- |
| Scoring reason **auth** | The Claude login or token expired. Locally, run `claude` and log in again. On CI, run `claude setup-token` and update `CLAUDE_CODE_OAUTH_TOKEN`. |
| Scoring reason **usage limit** | Your Pro limits ran out. Unscored postings are retried on the next run. Lower `--limit` or `scoring.batch_size` if this keeps happening. |
| Scoring reason **timeout** | Raise `scoring.timeout_seconds` or lower `scoring.batch_size`. |
| Scoring reason **invalid output** | Claude's answer did not match the expected format twice in a row. The batch is skipped and retried next run. |
| Scoring reason **claude not found** | `claude` is not on your PATH. |
| An email source shows "with no readable postings" | LinkedIn or Indeed changed their email layout. Save the email as a fixture and update its parser in `src/jobcollector/sources/email_alerts.py`. |
| Gmail login fails | Check `GMAIL_USER` and the app password, and that 2-Step Verification is on. |
| Adzuna shows "N queries failed" | Check the Adzuna keys, or try again later. |
| Google X-ray shows "SerpApi request failed" | The message after the status says why, for example an invalid key or no searches left this month. Check `SERPAPI_API_KEY` and your account at serpapi.com. Anything else: try again later. |
| Google X-ray shows "KeyError: 'SERPAPI_API_KEY'" | Add the key to `.env` (or the repo secrets), or remove the `xray` section from `config.yaml`. |
| No email arrives | Check the exit code and log output. The run may have failed before sending, or the email went to spam. |

## Development

```powershell
.venv\Scripts\python -m pytest                                # all tests
.venv\Scripts\python -m pytest tests/test_filters.py::test_x  # one test
```

- Tests make no network, Gmail or `claude` calls. Those are replaced at the module boundary.
- Sample alert emails live in `tests/fixtures/`. Remove personal data before you commit new ones.
- See [CLAUDE.md](CLAUDE.md) for the design rules and the constraints on how `claude -p` is called.
