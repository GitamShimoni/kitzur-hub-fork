# Development

How to run Kitzur Hub without Docker, configure it, test it and check it by hand.
The quick start with Docker Compose is in the [README](../README.md#quick-start).

## Requirements

Docker Desktop. For local development also [uv](https://docs.astral.sh/uv/) (installs Python 3.14 itself) and Node.js 22.

## Run locally (three terminals)

```bash
cd ai-service && uv sync && uv run fastapi dev --port 8001   # AI service (AI_MODEL=test by default)
cd backend && uv sync && uv run fastapi dev    # API on http://localhost:8000, docs at /docs
cd frontend && npm ci && npm run dev           # app on http://localhost:5173 (proxies /api to :8000)
```

The database is created at `backend/data/app.db` and seeded on first start with the EASS course itself: its first two real lectures (anonymized), 15 practice questions (12 on the lectures and 3 course-level showcase questions that use every stimulus kind and answer type) and its four deadlines. It also gets a fully synthetic "אלגוריתמים 1 (דמו)" course (`backend/app/seed_data/algorithms1/`): three short Hebrew lectures (dynamic programming and knapsack, graphs and MST, Huffman and KMP), one synthetic past exam (2026, semester B, moed A) and its confirmed exam template, so the template page works without uploading anything. No real exam text is used.

The git hooks (`scripts/hooks`: commit message guard, fast checks before a commit, the push gate before a push) turn on the first time any `scripts/check_all.sh` runs in a clone, or by hand with `git config core.hooksPath scripts/hooks`.

## Backend container alone

```bash
docker build -f backend/Dockerfile -t kitzur-hub-backend .   # from the repo root
docker run -d --name backend -p 127.0.0.1:8000:8000 -v backend-data:/app/data kitzur-hub-backend
```

## Docker Compose notes

- **Data** lives in the `backend-data` volume. `docker compose down` keeps it; `docker compose down -v` deletes it, and the seed runs again on the next start.
- **Ports** can be changed with `FRONTEND_PORT` and `BACKEND_PORT` (see `.env.example`).
- **How the browser reaches the API:** nginx in the frontend container serves the app and forwards `/api/*` to the backend, so the browser only ever talks to one origin (no CORS).
- **Backups:** see [runbook.md](runbook.md#backup-and-restore).

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./data/app.db` (Docker: `sqlite:////app/data/app.db`) | SQLAlchemy URL of the database |
| `BACKEND_PORT` | `8000` | Host port of the API in Compose |
| `FRONTEND_PORT` | `8501` | Host port of the app in Compose |
| `BACKEND_URL` | `http://localhost:8000` | Where the Vite dev server proxies `/api` (local development only) |
| `AI_SERVICE_URL` | `http://localhost:8001` (Compose: `http://ai-service:8001`) | Where the backend reaches the AI service |
| `AI_MODEL` | `test` | Model of the AI service. `test` = offline demo answers (no key, no network); a real run uses e.g. `openrouter:meta/muse-ember-1.1` |
| `OPENROUTER_API_KEY` | empty | Only for a real OpenRouter model; keep it in the git-ignored `.env` |
| `JOB_WORKERS` | `2` | Number of background job worker threads in the backend |
| `JOB_QUEUE_MAX` | `20` | Maximum queued jobs before `POST` returns `429` |
| `JOB_LEASE_SECONDS` | `90` | Seconds before an idle running job's lease expires |
| `JOB_MAX_ATTEMPTS` | `3` | Maximum attempts for retry-safe jobs before failing with `max_attempts` |
| `JOB_POLL_SECONDS` | `1.0` | Worker idle poll interval in seconds |
| `JOB_RECOVER_ON_STARTUP` | `true` | Immediately recover prior-boot running jobs on backend startup |
| `JOB_RATE_LIMIT_WINDOW_SECONDS` | `3600` | Sliding window duration in seconds for global AI throttling |
| `JOB_AI_CALLS_PER_WINDOW` | `60` | Maximum AI jobs allowed across all routes per window (`429` `resource_exhausted`) |
| `JOB_SUMMARIES_PER_WINDOW` | `5` | Maximum lecture summary jobs allowed per window (`429` `resource_exhausted`) |

All settings are listed in [`.env.example`](../.env.example). With the default `AI_MODEL=test` no secret is needed. The AI service has no published port: only the backend calls it.

## Tests

All CI checks in one command (quiet on pass; `VERBOSE=1` for full output):

```bash
scripts/check_all.sh            # backend, ai-service, contracts, frontend, repo checks and offline evals
scripts/check_all.sh e2e        # Playwright end-to-end run
scripts/check_all.sh push       # the push gate: every CI and pr check at once (pre-push hook)
scripts/check_all.sh drills     # failure drills on a throwaway stack (see runbook.md)
scripts/worktree_setup.sh       # fast worktree bootstrap (hooks, cloned node_modules, offline uv sync)
scripts/sync_api.sh             # export openapi.json, regenerate frontend API types/constants, stage all 3
scripts/visual_check.sh         # offline desktop/phone screenshots + overflow/console JSON report (--analyze, --capture, --clip)
scripts/impact.sh <name>        # every file that mentions a contract field or limit, grouped by area
```

## Backend
```bash
cd backend
uv run pytest                                 # each test uses its own temporary database
uv run ruff check . && uv run ruff format --check .
python3 ../scripts/check_no_em_dash.py        # repo style rule
```

## AI service
```bash
cd ai-service
uv run pytest                                 # fake models only; a real model request raises
uv run ruff check . && uv run ruff format --check .
```

## Frontend
```bash
cd frontend
npm ci
npm test                    # component tests: Vitest + Testing Library, backend mocked with MSW
npm run lint && npm run typecheck
```

## End to end (real browser, real backend)
```bash
cd frontend
npx playwright install chromium   # once
npm run e2e                       # starts a fresh backend (own SQLite file) and the dev server
```
`npm run e2e` replays the operational principle: create a course, drop `samples/lecture-03.transcript.md`, reload, open it and search it. It also adds, completes and deletes a task, and answers a graded practice question. To test a running stack instead (for example Docker Compose), set `E2E_BASE_URL=http://localhost:8501`.

## Continuous integration
[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs on every pull request and on pushes to `main`. Each job runs one section of `scripts/check_all.sh`, the same script used locally:
**backend**, **ai-service** and **contracts** (pytest, Ruff), **frontend** (Biome, typecheck, Vitest, build), **repo** (style and standards checks, offline evals) and **e2e** (Playwright).
It also fails when `frontend/openapi.json` or `src/api/schema.d.ts` is out of date with the backend code. CI uses no secrets and no real model (`AI_MODEL` stays `test`).
The Docker build is not in CI.

The pre-push hook runs `scripts/check_all.sh push` and blocks the push when it fails. The gate runs a locked `uv sync` per project as CI does, then every section of both workflows at once, e2e and pr included (the load brings out timing races the slower CI runner hits), runs each new or changed unit test file two more times, and stamps a passing clean tree in `.git/kitzur-gate/`, so pushing the same tree again is instant. The Claude Code Stop hook will not let an agent finish while commits that are not on the remote lack that stamp.


Every guard in the code was removed once to prove a test catches it: see [guards.md](guards.md).

## Manual checks

API (from the repo root, stack running):
```bash
curl -s -F file=@samples/lecture-03.transcript.md localhost:8000/courses/1/lectures/import   # 201
curl -s -o /dev/null -w "%{http_code}\n" -F file=@samples/lecture-03.transcript.md localhost:8000/courses/1/lectures/import  # 409
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/courses/999                          # 404
curl -s -o /dev/null -w "%{http_code}\n" --json '{"name": ""}' localhost:8000/courses       # 422
```

Browser (http://localhost:8501), with what the user sees:

| Check | Expected |
| --- | --- |
| Create a course with an empty name | "שדה חובה." under each required field, no request sent |
| Lectures page "הוספת הרצאה": drop `samples/lecture-03.transcript.md`, reload | The lecture is still listed on the lectures page |
| Drop the same file again | "הפריט כבר קיים." with a link to the existing lecture |
| Lectures page "הוספת הרצאה": drop `samples/eass-syllabus.md` | "לא הצלחנו לעבד את התוכן..." (it is not a transcript) |
| `docker compose stop backend`, then reload | "השרת לא זמין כרגע. בדקו שהוא רץ ונסו שוב." with a retry button, no stack trace |
| `docker compose start backend`, then press retry | The page loads again with all data |
| Practice: answer a multiple choice question | The correct option gets a bright outline and "נכון" for screen readers, a wrong pick turns red, the explanation appears |
| Practice, type "הכל": open a showcase question (graph, table, formula, string) | The graph is drawn with its weights, the table and the KaTeX formula render, no model solution is visible before "בדיקה" |
| Type an edge list with extra text, such as `(A,B) X-Y`, and press "בדיקה" | "לא הצלחנו לקרוא את הצלעות..." under that part only; typing again clears it |
| Press "בדיקה" on a question with a rubric part, tick items, press "שמירת הסימון" | The model solution and rubric appear only after "בדיקה"; the score updates after saving and the ticks lock |
| Lecture page "תרגל הרצאה זו", then "סיום מוקדם" and reload | A session on that lecture starts; after reload the setup shows, not another session |

## Repository layout

```text
contracts/      shared Pydantic contracts, limits, enums and speaker labels used by backend and ai-service
backend/        FastAPI app (app/), tests/, scripts/ (anonymizer, OpenAPI export), Dockerfile, uv.lock
frontend/       React app (src/), tests/ (Vitest), e2e/ (Playwright), Dockerfile, nginx.conf
ai-service/     Pydantic AI agents behind a streaming NDJSON contract (app/), tests/, Dockerfile
evals/          offline-replay and live AI evaluation suites, datasets, recordings and tests
compose.yaml    backend + frontend + ai-service with health checks and the data volume
samples/        transcripts and a syllabus for upload demos
scripts/        progress.py (stage tracker), check_all.sh, worktree_setup.sh, sync_api.sh, visual_check.sh, visual_check.mjs, impact.sh, run_evals.sh, style/standards checks, hooks/
orca.yaml       Orca worktree setup hook running scripts/worktree_setup.sh
docs/           plan.md (what is left), decisions.md (decision log), progress.json (stage status), progress.html (its dashboard)
.claude/        Claude Code settings and commands (/stage, /finish-stage, /review)
AGENTS.md       rules, workflow and lessons learned for AI coding agents working in this repo
```
