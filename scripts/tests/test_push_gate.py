"""The pre-push hook, the push gate's pass stamps, and the Stop hook's check for ungated commits."""

import importlib.util
import os
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
PRE_PUSH = ROOT / "scripts" / "hooks" / "pre-push"
CHECK_ALL = ROOT / "scripts" / "check_all.sh"
STOP_HOOK = ROOT / ".claude" / "hooks" / "stop_check.py"
GIT_ENV_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
BLOCK = 2
# Stands in for check_all.sh: `verified T` looks for a stamp, `push` records the call, then
# passes and stamps HEAD's tree, or fails like a real gate when STUB_FAIL is set.
STUB = """#!/bin/sh
case "$1" in
  verified) [ -n "$2" ] && [ -f "$STUB_DIR/pass-$2" ]; exit ;;
  push)
    echo push >>"$STUB_DIR/calls"
    if [ -n "$STUB_FAIL" ]; then
      printf 'PASS  backend: pytest (1s)\\nFAIL  frontend: unit tests (2s)\\nboom\\n'
      exit 1
    fi
    : >"$STUB_DIR/pass-$(git rev-parse 'HEAD^{tree}')"
    echo 'All push checks passed.' ;;
esac
"""


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run git with a fixed identity, without raising on failure.

    Args:
        cwd: Folder to run in.
        args: Git arguments.

    Returns:
        The completed process.
    """
    command = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args]
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a clone with the real pre-push hook, the stub gate and a bare remote.

    Args:
        tmp_path: Pytest temporary folder.
        monkeypatch: Pytest monkeypatch.

    Returns:
        The clone's folder.
    """
    for var in GIT_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    stamps = tmp_path / "stamps"
    stamps.mkdir()
    monkeypatch.setenv("STUB_DIR", str(stamps))
    monkeypatch.delenv("STUB_FAIL", raising=False)
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    clone = tmp_path / "clone"
    (clone / "scripts" / "hooks").mkdir(parents=True)
    shutil.copy2(PRE_PUSH, clone / "scripts" / "hooks" / "pre-push")
    (clone / "scripts" / "check_all.sh").write_text(STUB)
    (clone / "scripts" / "check_all.sh").chmod(0o755)
    git(clone, "init", "-q", "-b", "main")
    git(clone, "config", "core.hooksPath", "scripts/hooks")
    git(clone, "remote", "add", "origin", str(remote))
    git(clone, "add", ".")
    git(clone, "commit", "-q", "-m", "init")
    return clone


def gate_runs(repo: Path) -> int:
    """Count how many times the push gate ran.

    Args:
        repo: The clone from the fixture.

    Returns:
        Number of ``check_all.sh push`` calls.
    """
    calls = Path(os.environ["STUB_DIR"]) / "calls"
    return len(calls.read_text().splitlines()) if calls.is_file() else 0


def test_a_clean_push_runs_the_gate_once_and_a_passed_tree_pushes_at_once(repo: Path) -> None:
    """The gate runs for a new tree; the same tree on another branch is not checked twice."""
    assert git(repo, "push", "-q", "origin", "main").returncode == 0
    git(repo, "branch", "copy")
    assert git(repo, "push", "-q", "origin", "copy").returncode == 0
    assert gate_runs(repo) == 1


def test_a_failing_gate_blocks_the_push_and_prints_only_the_failures(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A red gate keeps the branch off the remote and shows failures, not passing steps."""
    monkeypatch.setenv("STUB_FAIL", "1")
    result = git(repo, "push", "origin", "main")
    assert result.returncode != 0
    assert "FAIL  frontend: unit tests" in result.stderr
    assert "PASS  backend" not in result.stderr
    assert git(repo, "ls-remote", "origin", "main").stdout == ""


def test_a_dirty_tree_is_refused_without_running_the_gate(repo: Path) -> None:
    """Checks of a working tree prove nothing about a commit that differs from it."""
    (repo / "draft.txt").write_text("not committed\n")
    result = git(repo, "push", "origin", "main")
    assert result.returncode != 0
    assert "never passed the gate" in result.stderr
    assert gate_runs(repo) == 0


def test_deleting_a_branch_needs_no_gate(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A delete pushes no code, so even a red gate does not stop it."""
    assert git(repo, "push", "-q", "origin", "main", "main:old").returncode == 0
    monkeypatch.setenv("STUB_FAIL", "1")
    assert git(repo, "push", "-q", "origin", "--delete", "old").returncode == 0


def test_verified_reads_the_pass_stamp_of_one_tree(tmp_path: Path) -> None:
    """``check_all.sh verified`` passes only for a tree with a stamp, never for an empty name."""
    (tmp_path / "scripts").mkdir()
    shutil.copy2(CHECK_ALL, tmp_path / "scripts" / "check_all.sh")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "init")
    tree = git(tmp_path, "rev-parse", "HEAD^{tree}").stdout.strip()

    def verified(name: str) -> int:
        """Run ``check_all.sh verified`` for one tree name and return its exit code."""
        script = tmp_path / "scripts" / "check_all.sh"
        return subprocess.run(["bash", script, "verified", name], check=False).returncode

    assert verified(tree) != 0
    (tmp_path / ".git" / "kitzur-gate").mkdir()
    (tmp_path / ".git" / "kitzur-gate" / f"pass-{tree}").touch()
    assert verified(tree) == 0
    assert verified("") != 0


def load_stop_hook(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Import the Stop hook as a module.

    Args:
        monkeypatch: Pytest monkeypatch, to put the hooks folder on the import path.

    Returns:
        The loaded ``stop_check`` module.
    """
    # The hook imports its sibling ``checkout`` module, as it does when Claude Code runs it.
    monkeypatch.syspath_prepend(str(STOP_HOOK.parent))
    spec = importlib.util.spec_from_file_location("stop_check", STOP_HOOK)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("unpushed", "passed", "active", "expected"),
    [
        (2, False, False, BLOCK),
        (2, True, False, 0),
        (0, False, False, 0),
        (2, False, True, 0),
    ],
)
def test_stop_hook_sends_ungated_commits_back(
    monkeypatch: pytest.MonkeyPatch, unpushed: int, passed: bool, active: bool, expected: int
) -> None:
    """Unpushed commits without a gate pass block the stop once; then the agent must report."""
    stop_check = load_stop_hook(monkeypatch)
    monkeypatch.setattr(stop_check, "unpushed_commits", lambda _root: unpushed)
    monkeypatch.setattr(stop_check, "gate_passed", lambda _root: passed)
    assert stop_check.ungated_commits(Path("."), {"stop_hook_active": active}) == expected
