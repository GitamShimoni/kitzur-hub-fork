#!/usr/bin/env bash
# The one entry point for every check. CI runs each section in its own job; agents and people run
# the same script, so "done" always means "the CI commands passed", never a hand-picked subset.
#
#   scripts/check_all.sh              every section (what /finish-stage requires)
#   scripts/check_all.sh fast         scoped lint, types and repo scripts (Stop and pre-commit hooks)
#   scripts/check_all.sh backend      one section: backend | ai-service | contracts | frontend | repo | e2e
#   scripts/check_all.sh pr           commit messages; in CI also PR title and body, and gate files listed
#   scripts/check_all.sh drills       failure drills on a throwaway Compose stack (not part of "all")
#   scripts/check_all.sh push         everything CI runs, e2e and pr included (the pre-push hook)
#   scripts/check_all.sh verified T   exit 0 when tree T already passed the push gate
#
# Local runs stay quiet on pass (one line per step) and print full output on failure.
# Set VERBOSE=1 (or CI=true) to stream every step's output.
# Exit code is non-zero when any step fails; every step still runs so one run shows all failures.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FAILED=()
CHANGED_FILES=""
# Extra runs each new or changed unit test file must pass in the push gate: an order or timing
# dependence that a single run hides shows up on the second run (seconds, unlike e2e repeats).
UNIT_REPEAT=2
# More changed unit test files than this means a wide change: the suite already ran each once.
UNIT_REPEAT_MAX_FILES=8
# Pass stamps live in the git dir (shared by every worktree), never in the tree.
GATE_DIR="$(git -C "$ROOT" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)/kitzur-gate"
if [[ -z "${CI:-}" && -z "${VERBOSE:-}" ]]; then
  # Local output is read by people and agents: short pytest tracebacks, and summary lines wide
  # enough to keep the error message (pytest cuts them to 80 columns when not on a terminal).
  export PYTEST_ADDOPTS="${PYTEST_ADDOPTS:---tb=short}" COLUMNS="${COLUMNS:-200}"
fi

step() {
  # Run one named command from a folder and record a failure without stopping.
  local dir="$1" name="$2"
  shift 2
  if [[ -n "${CI:-}" || -n "${VERBOSE:-}" ]]; then
    printf '\n== %s: %s\n' "$dir" "$name"
    if ! (cd "$ROOT/$dir" && "$@"); then
      FAILED+=("$dir: $name")
    fi
    return
  fi
  local log started elapsed
  log="$(mktemp)"
  started=$SECONDS
  if (cd "$ROOT/$dir" && "$@") >"$log" 2>&1; then
    elapsed=$((SECONDS - started))
    printf 'PASS  %s: %s (%ds)\n' "$dir" "$name" "$elapsed"
  else
    elapsed=$((SECONDS - started))
    printf 'FAIL  %s: %s (%ds)\n' "$dir" "$name" "$elapsed"
    show_failure "$log" "$dir: $name"
    printf '\n'
    FAILED+=("$dir: $name")
  fi
  rm -f "$log"
}

show_failure() {
  # Print a failed step's log without color codes, progress lines or passing files, bounded in
  # length (scripts/trim_log.py), and keep the full log under .git/check-logs for a closer look.
  local log="$1" label="$2" logs full
  logs="$(git -C "$ROOT" rev-parse --path-format=absolute --git-path check-logs 2>/dev/null || true)"
  if [[ -n "$logs" ]] && mkdir -p "$logs"; then
    full="$logs/$(printf '%s' "$label" | tr -c 'A-Za-z0-9.-' '_').log"
    cp "$log" "$full"
  fi
  python3 "$ROOT/scripts/trim_log.py" "$log" "${full:-}" || cat "$log"
}

needs_uv_sync() {
  # Skip redundant uv sync locally when the venv exists and dependency files did not change.
  # The push gate already ran a locked sync for every project before its sections started.
  local svc="$1"
  [[ "$MODE" == push ]] && return 1
  [[ -n "${CI:-}" ]] && return 0
  [[ ! -d "$ROOT/$svc/.venv" && -z "${UV_PROJECT_ENVIRONMENT:-}" ]] && return 0
  git -C "$ROOT" status --porcelain -- "$svc/pyproject.toml" "$svc/uv.lock" contracts/pyproject.toml 2>/dev/null | grep -q .
}

has_service_change() {
  # Return 0 if CHANGED_FILES has a checkable change under the given service folder.
  # Biome formats frontend Markdown too, so only Python services skip doc-only files.
  local svc="$1" path base
  while IFS= read -r path; do
    [[ -z "$path" ]] && continue
    case "$path" in
      "$svc"/*)
        if [[ "$svc" != frontend ]]; then
          base="${path##*/}"
          case "$base" in
            AGENTS.md | CLAUDE.md | README.md) continue ;;
          esac
        fi
        return 0
        ;;
    esac
  done <<< "$CHANGED_FILES"
  return 1
}

python_lint() {
  # Ruff lint and format for one Python project.
  step "$1" "ruff check" uv run ruff check .
  step "$1" "ruff format" uv run ruff format --check .
}

python_service() {
  # A Python project: locked install (skipped in fast mode when already synced), tests, lint.
  if needs_uv_sync "$1"; then
    step "$1" "uv sync" uv sync --locked
  fi
  [[ "$MODE" == fast ]] || step "$1" "pytest" uv run pytest
  python_lint "$1"
}

backend() {
  python_service backend
  [[ "$MODE" == fast ]] || step backend "openapi.json matches the code" \
    bash -c 'uv run python -m scripts.export_openapi && git diff --exit-code ../frontend/openapi.json'
}

node_modules_stale() {
  # npm writes node_modules/.package-lock.json on install; an older copy means the lock changed
  # since (a pull or a merge), and checks would run against packages CI does not use.
  local installed="$ROOT/frontend/node_modules/.package-lock.json"
  [[ ! -f "$installed" || "$ROOT/frontend/package-lock.json" -nt "$installed" ]]
}

warn_node_version() {
  # CI and the Docker image use the Node major in frontend/.nvmrc; another one locally can pass
  # here and fail there, so say so (a warning: switching Node is the owner's call).
  local want have
  want="$(<"$ROOT/frontend/.nvmrc")"
  have="$(node --version 2>/dev/null)"
  have="${have#v}"
  [[ "${have%%.*}" == "$want" ]] || printf 'WARN  frontend: Node %s here, CI uses %s (frontend/.nvmrc)\n' "$have" "$want"
}

frontend() {
  [[ -n "${CI:-}" ]] || warn_node_version
  if [[ -n "${CI:-}" ]] || node_modules_stale; then
    step frontend "npm ci" npm ci
  fi
  step frontend "lint (biome check)" npm run lint
  step frontend "typecheck (tsc -b)" npm run typecheck
  [[ "$MODE" == fast ]] && return
  step frontend "unit tests" npm test
  [[ "$MODE" == push ]] && changed_unit_tests
  step frontend "build" npm run build
  step frontend "generated API types match openapi.json" \
    bash -c 'npm run gen:api && git diff --exit-code src/api/schema.d.ts src/api/generated.ts'
}

changed_unit_tests() {
  # Run each new or changed unit test file UNIT_REPEAT more times (the push gate's flake guard).
  local base file files=()
  base="$(git -C "$ROOT" merge-base HEAD origin/main 2>/dev/null)" || return 0
  while IFS= read -r file; do
    files+=("${file#frontend/}")
  done < <({
    git -C "$ROOT" diff --name-only "$base" -- frontend/tests
    git -C "$ROOT" ls-files --others --exclude-standard -- frontend/tests
  } | grep -E '\.test\.tsx?$' | sort -u)
  ((${#files[@]})) || return 0
  if ((${#files[@]} > UNIT_REPEAT_MAX_FILES)); then
    printf 'SKIP  frontend: unit test flake guard (%d changed files, over %d)\n' \
      "${#files[@]}" "$UNIT_REPEAT_MAX_FILES"
    return 0
  fi
  step frontend "changed unit tests x$((UNIT_REPEAT + 1)) (flake guard)" \
    npx vitest run "${files[@]}" --repeats "$UNIT_REPEAT" --bail 1
}

repo() {
  # Repo-wide rules that no single service owns. Runs on the backend's locked Python, Ruff and
  # pytest, so CI's system python3 version never matters.
  local py=(uv run --project backend python)
  step . "no em dash" "${py[@]}" scripts/check_no_em_dash.py
  step . "file length" "${py[@]}" scripts/check_file_length.py
  step . "python standards (messages, typed dicts)" "${py[@]}" scripts/check_python_standards.py
  step . "suppressions have reasons and fit the budget" "${py[@]}" scripts/check_suppressions.py
  step . "docs name code that exists" "${py[@]}" scripts/check_doc_refs.py
  step . "agent instructions fit budgets and name their enforcers" "${py[@]}" scripts/check_agent_config.py
  step backend "ruff on scripts/ and hooks" uv run ruff check ../scripts ../.claude/hooks
  step backend "ruff format on scripts/ and hooks" uv run ruff format --check ../scripts ../.claude/hooks
  # -c: pytest looks for its config beside the tests, so outside backend/ it would silently drop
  # the network ban (hard rule 6) and the timeout.
  step backend "tests of scripts/" uv run pytest -c pyproject.toml ../scripts/tests -p no:cacheprovider -W error
  step backend "ruff on evals/" uv run ruff check ../evals
  step backend "ruff format on evals/" uv run ruff format --check ../evals
  [[ "$MODE" == fast ]] && return
  step backend "tests of evals/" uv run pytest -c pyproject.toml ../evals/tests -p no:cacheprovider -W error
  # Offline replay of the recorded model outputs: no key, no network (hard rule 6).
  step . "offline evals meet their thresholds" "${py[@]}" -m evals --mode offline
}

e2e() {
  # Real browser against a fresh backend; AI_MODEL=test so no paid model is called (hard rule 6).
  step frontend "e2e (playwright)" env AI_MODEL=test npm run e2e
}

pr() {
  # Commit messages since origin/main; in CI (.github/workflows/pr.yml) also the PR title, body
  # and a list of changed gate files. Standard library only, so no uv sync is needed.
  step . "commit messages and PR title" python3 scripts/check_pr.py
}

drills() {
  # Breaks a separate Compose project from outside and checks it heals; needs Docker, takes minutes.
  step . "failure drills (docker)" uv run --project backend python scripts/run_drills.py
}

fast() {
  # Scope fast checks to services with uncommitted changes (plus repo always); clean tree checks all.
  CHANGED_FILES="$(git -C "$ROOT" status --porcelain --untracked-files=all 2>/dev/null | sed 's/^...//; s/.* -> //')"
  if [[ -z "$CHANGED_FILES" ]]; then
    python_service backend
    python_service ai-service
    python_service contracts
    frontend
    repo
    return
  fi
  local contracts_changed=0
  has_service_change contracts && contracts_changed=1
  if ((contracts_changed)) || has_service_change backend; then
    python_service backend
  fi
  if ((contracts_changed)) || has_service_change ai-service; then
    python_service ai-service
  fi
  if ((contracts_changed)); then
    python_service contracts
  fi
  if has_service_change frontend; then
    frontend
  fi
  repo
}

run_parallel() {
  # Run independent sections concurrently in local mode so full check_all.sh is bounded by the
  # slowest section instead of the sum of all five. Each subshell writes its own log and failure
  # list; output prints in section order once every section finishes.
  local dir
  dir="$(mktemp -d)"
  local pids=() names=()
  local sec
  for sec in "$@"; do
    names+=("$sec")
    (
      FAILED=()
      "$sec" >"$dir/$sec.out" 2>&1
      if ((${#FAILED[@]})); then
        printf '%s\n' "${FAILED[@]}" >"$dir/$sec.fail"
      fi
    ) &
    pids+=($!)
  done
  local i
  for i in "${!pids[@]}"; do
    wait "${pids[$i]}" || true
    sec="${names[$i]}"
    [[ -s "$dir/$sec.out" ]] && cat "$dir/$sec.out"
    if [[ -s "$dir/$sec.fail" ]]; then
      while IFS= read -r line; do
        [[ -n "$line" ]] && FAILED+=("$line")
      done <"$dir/$sec.fail"
    fi
  done
  rm -rf "$dir"
}

all_sections() {
  # Sync Python venvs up front only if missing, so parallel backend + repo never race on uv sync.
  if [[ -n "${CI:-}" || -n "${VERBOSE:-}" ]]; then
    backend; python_service ai-service; python_service contracts; frontend; repo
    return
  fi
  local svc
  for svc in backend ai-service contracts; do
    if [[ ! -d "$ROOT/$svc/.venv" && -z "${UV_PROJECT_ENVIRONMENT:-}" ]]; then
      step "$svc" "uv sync" uv sync --locked
    fi
  done
  run_parallel backend ai_service_only contracts_only frontend repo
}

tree_if_clean() {
  # Print HEAD's tree when the working tree has no changes at all, else print nothing.
  [[ -z "$(git -C "$ROOT" status --porcelain --untracked-files=all)" ]] || return 0
  git -C "$ROOT" rev-parse 'HEAD^{tree}'
}

push_gate() {
  # Everything CI runs (the ci and pr workflows), with a locked uv sync per project as CI does
  # (about 0.1 s when nothing changed, and it fails when uv.lock no longer matches pyproject.toml),
  # and every section at once: the load brings out timing races that the slower CI runner hits.
  # A pass on a clean tree is stamped, so pushing the same tree again costs nothing.
  local tree svc
  tree="$(tree_if_clean)"
  for svc in backend ai-service contracts; do
    step "$svc" "uv sync --locked" uv sync --locked
  done
  run_parallel backend ai_service_only contracts_only frontend repo e2e pr
  ((${#FAILED[@]})) && return
  if [[ -n "$tree" && "$(tree_if_clean)" == "$tree" ]]; then
    mkdir -p "$GATE_DIR"
    : >"$GATE_DIR/pass-$tree"
    printf 'Stamped tree %s: a push of this tree skips the gate.\n' "${tree:0:12}"
  else
    printf 'Not stamped: the tree had uncommitted changes, so the push runs the gate again.\n'
  fi
}

ai_service_only() { python_service ai-service; }
contracts_only() { python_service contracts; }

MODE="${1:-all}"
if [[ "$MODE" == verified ]]; then
  [[ -n "${2:-}" && -f "$GATE_DIR/pass-$2" ]]
  exit
fi
# The hooks are the gate: a clone or worktree that runs any check gets them, so an agent in a
# fresh checkout cannot push without the pre-push gate.
if [[ -z "${CI:-}" && "$(git -C "$ROOT" config core.hooksPath)" != scripts/hooks ]]; then
  git -C "$ROOT" config core.hooksPath scripts/hooks
  printf 'hooks: enabled scripts/hooks (pre-commit, commit-msg, pre-push)\n'
fi
case "$MODE" in
  all) all_sections ;;
  fast) fast ;;
  backend) backend ;;
  ai-service | contracts) python_service "$MODE" ;;
  frontend) frontend ;;
  repo) repo ;;
  e2e) e2e ;;
  pr) pr ;;
  push) push_gate ;;
  drills) drills ;;
  *) echo "unknown section: $MODE" >&2; exit 2 ;;
esac

if ((${#FAILED[@]})); then
  printf '\nFAILED (%d):\n' "${#FAILED[@]}"
  printf '  - %s\n' "${FAILED[@]}"
  exit 1
fi
[[ "$MODE" == all ]] && printf '\nAll checks passed.\n' || printf '\nAll %s checks passed.\n' "$MODE"
