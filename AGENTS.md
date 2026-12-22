# AGENTS.md

Instructions for any AI agent (Claude, Codex, Cursor, Copilot) working in this repo.

## Project
Kitzur Hub: an EASS (HIT) course product, grown over three assignments.

| Service | Stack | Rules |
|---|---|---|
| `backend/` | FastAPI, SQLModel, SQLite, pypdf (EX1) | `backend/AGENTS.md` |
| `frontend/` | React 19, TypeScript, Mantine (RTL), TanStack Query, i18next, nginx (EX2) | `frontend/AGENTS.md` |
| `ai-service/` | Pydantic AI on OpenRouter (EX3) | `ai-service/AGENTS.md` |
| `contracts/` | Shared Python enums, limits and AI stream models | root rules below |

Read the folder `AGENTS.md` only for services you touch.

## Project memory (lazy-load only what your task needs)
| Source | Holds | How to use |
|---|---|---|
| `python3 scripts/progress.py` | Stage status (`next` for next stage) | Run the script; never read `docs/progress.json` directly |
| `docs/map.md` | Which files own each feature, per service | Read before searching; `scripts/impact.sh <name>` before a contract change |
| `docs/plan.md` | Next stages with "done when", backlog, open questions | Read only your stage's row |
| `docs/decisions.md` | Append-only decision log | Search with grep; never read full file; append new decisions |
| `docs/lessons.md` | Past mistakes behind rules | Append when adding a new rule; do not read at startup |
| `README.md` | Run/test guide, API, evidence for graders | Update when behavior or commands change; do not read at startup |

`docs/guide.html` is the owner's local course guide (gitignored); it mirrors the tracker but is not needed by agents.

## Hard rules
1. Clean, minimal code. No filler comments, no speculative abstractions, no unused exports or props.
   <!-- enforced-by: manual: judgment, checked in /review -->
2. No em dashes anywhere (code, comments, docs, commit messages). Use a colon, comma or hyphen.
   <!-- enforced-by: scripts/check_no_em_dash.py, scripts/hooks/commit-msg, scripts/check_pr.py -->
3. Every function, method, component and module has a short docstring (Google style in Python,
   JSDoc in TypeScript). Ruff rule set `D` enforces it in Python.
   <!-- enforced-by: backend/pyproject.toml; manual: Ruff D covers Python, JSDoc in TypeScript is not checked -->
4. Complex logic gets a short developer note explaining WHY, not what.
   <!-- enforced-by: manual: judgment, checked in /review -->
5. Anything not already in `docs/decisions.md` or `docs/plan.md` must be asked to the owner (Gitam) before implementing.
   <!-- enforced-by: manual: judgment -->
6. Tests never call a paid API or the network.
   <!-- enforced-by: ai-service/tests/conftest.py, backend/pyproject.toml, frontend/playwright.config.ts; manual: Playwright's `request` fixture is not blocked -->
7. Never commit secrets, real course PDFs or `.db` files. A real transcript is committed only after
   `backend/scripts/anonymize_transcript.py` (speaker roles, names in text, contact details).
   Raw files and the names list stay in `private/` (gitignored).
   <!-- enforced-by: .gitignore; manual: it keeps .env, .db files and private/ out, nothing catches a committed PDF or secret -->
8. Never claim a check you did not run. If something could not be verified (for example a Docker
   build without registry access), say so in the stage summary.
   <!-- enforced-by: manual: judgment -->
9. No AI attribution anywhere in Git: no co-author lines, session links or "generated with" footers in
   commits or PRs. The `commit-msg` hook rejects them (enable once per clone:
   `git config core.hooksPath scripts/hooks`).
   <!-- enforced-by: scripts/hooks/commit-msg, scripts/check_pr.py -->
10. Standards belong to the owner. An agent never relaxes, narrows or reinterprets a rule in this
    file, a lint config, a Biome plugin, a check script or the suppression budget, and never declares
    an exception on its own ("local unions may stay literals", "tests are exempt", "this cast is
    fine"). When a rule looks wrong or costly, stop and ask the owner: the rule, the code it blocks,
    the options. Until he answers, the code follows the rule. Edits to gate files, to these Hard rules
    or the Code standards, and every new suppression go through the owner's permission prompt (the
    PreToolUse hook in `.claude/hooks/guard_tool_use.py` asks).
    <!-- enforced-by: .claude/hooks/guard_tool_use.py; manual: scripts/check_pr.py lists changed gate files on the PR, it does not fail -->
11. "Done" means `scripts/check_all.sh` passed, run exactly as written (plus `scripts/check_all.sh e2e`
    when `frontend/` changed). A different command (`tsc -p`, one test file, `uvx ...`) is not a
    check. The stage summary quotes the script's last line.
    <!-- enforced-by: .claude/hooks/stop_check.py, .claude/hooks/guard_tool_use.py -->

## Code standards (all services, no exceptions)
Set by the owner after the 2026-12-13 review (`docs/reviews/2026-12-13-code-review.md`).
Code that breaks one of these is not done, even when tests pass.

1. **No magic strings.** A string that names a state, kind, event, reason, code, route, query
   param, header, model name, prompt or message is a named constant or an enum member, defined
   once. Python: `StrEnum` or a module constant. TypeScript: the generated schema type, or a
   constant in `config/constants.ts`. Comparing against a bare literal (`== "done"`,
   `status === "queued"`) is a bug.
   <!-- enforced-by: frontend/biome-plugins/no-string-compare.grit, frontend/biome-plugins/no-string-case.grit, frontend/biome-plugins/no-http-method-literal.grit, backend/pyproject.toml, scripts/check_python_standards.py; manual: catches literals in comparisons and exception texts, not every named string -->
2. **No magic numbers.** Limits, timeouts, sizes, retries, ratios and thresholds are named
   constants with a one-line why. Only `0`, `1`, `-1` may appear bare. CSS uses tokens from
   `tokens.css` or the Mantine theme, not raw `px`.
   <!-- enforced-by: frontend/biome.json, frontend/biome-plugins/no-raw-px.grit, frontend/biome-plugins/no-raw-z-index.grit, backend/pyproject.toml; manual: Ruff PLR2004 sees numbers in comparisons only -->
3. **One source of truth per contract.** A value or schema shared by two services or by backend
   and frontend is defined once and generated or imported on the other side. A hand copy with a
   "mirrors X" comment is only allowed with a test that fails on drift.
   <!-- enforced-by: scripts/tests/test_single_source.py, scripts/check_all.sh; manual: a new hand copy needs its own drift test -->
4. **Typed data, not dicts.** JSON columns, job input and result, event data and HTTP payloads are
   Pydantic models (Python) or generated types (TypeScript). No `dict[str, Any]` across a module
   boundary, no `as` casts to silence the compiler (write a type guard).
   <!-- enforced-by: backend/pyproject.toml, scripts/check_python_standards.py, frontend/biome.json -->
5. **Store values, not display text.** Enums and database values are stable English identifiers;
   every label lives in `i18n/locales/he.ts`.
   <!-- enforced-by: manual: checked in /review -->
6. **Small files, one job each.** Source files at most 300 lines, React component files at most
   200, test files at most 400. One exported React component per file. When a file mixes concerns
   (settings, prompts, models, logic), split it before adding to it.
   <!-- enforced-by: scripts/check_file_length.py, frontend/biome.json; manual: one component per file and one job per file -->
7. **Prompts and canned texts live in a prompts module**, never inline in agent or endpoint code.
   <!-- enforced-by: scripts/check_python_standards.py; manual: it catches exception texts, not prompts -->
8. **No `assert` in application code.** Raise a typed exception or make the type non-optional.
   <!-- enforced-by: backend/pyproject.toml -->
9. **No copy-paste.** Logic repeated in two places becomes one function, dependency or exception
   handler (for example the AI health check and the `QueueFull` to 429 mapping).
   <!-- enforced-by: manual: checked in /review -->
10. **Consistent HTTP layer.** `fastapi.status` constants, never raw status integers; error messages
    come from one errors module.
    <!-- enforced-by: scripts/check_python_standards.py; manual: raw status integers are not checked -->
11. **Settings in one place.** Each service reads its environment through one settings class, not
    `os.getenv` scattered across modules.
    <!-- enforced-by: manual: checked in /review -->
12. **No inline styles** in React (`style={{...}}`): use a CSS class or Mantine props.
    <!-- enforced-by: frontend/biome.json, frontend/biome-plugins/no-inline-style-props.grit -->

## Workflow, git and PRs
- **Sync before coding:** check `git fetch origin` against `origin/main` at session start; merge or
  rebase before editing or spawning workers so nothing is built against a stale shell or locale.
  Before creating a branch, check its base PR with `gh pr list --state all`; the owner merges fast.
- **Iterate with targeted tests:** `scripts/test.sh <test files>` picks the runner and folder, prints
  one line on pass and a trimmed report on fail. Grep `frontend/tests/` and `frontend/e2e/` for
  changed labels, roles or routes. Run `scripts/check_all.sh fast` before each `git commit`, and
  `scripts/check_all.sh push` (all of CI, e2e and pr included; pre-push runs it) once at the end.
- **Guards:** every new guard gets a "break it on purpose" check (remove it once, confirm the
  targeted test fails, restore it) and is proven on the old code it should catch.
- **Git and PRs:** one stage = one branch (`ex<N>/<stage>-<topic>`) = one small PR, one `git worktree`
  per task; never commit with conflict markers.
- **Commit and push:** done by the owner unless he asks otherwise. Standing request (2026-12-06):
  `/finish-stage` commits, pushes the stage branch and opens its PR.
- **Coordinating workers** (parallel subagents, worktrees, visual checks, stacked PRs): read
  `.claude/skills/coordinate-workers/SKILL.md` first.
- **Claude Code commands:** `/stage <id>`, `/review`, `/finish-stage <id>`. Other agents follow the same
  steps; finishing a stage means the steps in `.claude/commands/finish-stage.md`.

## Commands
- Whole stack: `AI_MODEL=test docker compose up --build --wait` (http://localhost:8501, API on :8000).
- All CI checks (quiet on pass locally; `VERBOSE=1` for full output): `scripts/check_all.sh`
  (about 25 s), one section with `scripts/check_all.sh backend|ai-service|contracts|frontend|repo|e2e|pr`,
  or `scripts/check_all.sh fast` (scoped lint, types and repo checks; run by Stop and pre-commit hooks).
- Helpers: `scripts/worktree_setup.sh` (wired in `orca.yaml`), `scripts/sync_api.sh`, `scripts/visual_check.sh`.
- Lookups (short output, use before grep or reading big files): `scripts/where.sh <name>` (definition
  first, generated and recorded files skipped), `python3 scripts/outline.py <folder|file>` (files with
  their first doc line, or symbols with line ranges: read only the range you need),
  `scripts/api_shape.py <Schema|/path>` (one API model or route from `openapi.json`; never read
  `openapi.json` or `schema.d.ts` whole), `scripts/impact.sh <name>` (every file a contract change hits).
- Service commands live in `backend/AGENTS.md`, `frontend/AGENTS.md` and `ai-service/AGENTS.md`.
