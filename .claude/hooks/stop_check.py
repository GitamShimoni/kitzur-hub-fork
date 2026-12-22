"""Stop hook: Claude may not end a turn on a failing tree or on commits that never passed the gate.

- Uncommitted changes: runs ``scripts/check_all.sh fast`` (lint, types and repo checks, no test
  suites). On failure it exits 2, so Claude keeps working with the failure list.
- Clean tree with commits that are not on the remote yet: HEAD's tree must carry a push gate
  stamp (``scripts/check_all.sh verified <tree>``). Without one it exits 2 and tells Claude to
  run ``scripts/check_all.sh push``, so a commit is not reported done before CI's checks passed.

Loop guard: when Claude was already sent back once (``stop_hook_active``) and the failures are
exactly the same, it may stop, and the message tells it to report the failing checks to the owner
instead of claiming success.

The tree is the one the session works in (the payload's ``cwd``), which may be a linked worktree.
"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from checkout import checkout_of, git_path

BLOCK = 2
TAIL_LINES = 60
LAST_FAILURE = "claude-stop-last-failure"
FAILED_MARKER = "FAILED ("
UPSTREAMS = ("@{upstream}", "origin/main")
NOT_GATED = (
    "{count} commit(s) not on the remote yet never passed the push gate. Run "
    "`scripts/check_all.sh push` (everything CI runs, about 3 minutes) and fix what fails before "
    "you finish; the pre-push hook runs the same gate."
)


def tree_changed(root: Path) -> bool:
    """Return True when git shows uncommitted or untracked changes.

    Args:
        root: The checkout to look at.

    Returns:
        Whether there is anything this turn could have broken.
    """
    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True, check=False
    )
    return bool(status.stdout.strip())


def git(root: Path, *args: str) -> str:
    """Run a git command in a checkout and return its output.

    Args:
        root: The checkout to run in.
        args: Git arguments.

    Returns:
        Stripped stdout, empty when the command fails.
    """
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else ""


def unpushed_commits(root: Path) -> int:
    """Count commits on HEAD that the upstream branch (or origin/main) does not have.

    Args:
        root: The checkout to look at.

    Returns:
        The count, 0 when no upstream or origin/main is known.
    """
    for upstream in UPSTREAMS:
        count = git(root, "rev-list", "--count", f"{upstream}..HEAD")
        if count:
            return int(count)
    return 0


def gate_passed(root: Path) -> bool:
    """Return True when HEAD's tree carries a pass stamp from ``scripts/check_all.sh push``.

    Args:
        root: The checkout to look at.

    Returns:
        Whether the push gate already passed on exactly this tree.
    """
    tree = git(root, "rev-parse", "HEAD^{tree}")
    check = subprocess.run(
        ["scripts/check_all.sh", "verified", tree], cwd=root, capture_output=True, check=False
    )
    return check.returncode == 0


def ungated_commits(root: Path, payload: dict[str, object]) -> int:
    """Decide for a clean tree: block while unpushed commits lack a push gate pass.

    Args:
        root: The checkout to look at.
        payload: The Stop hook input.

    Returns:
        0 to allow stopping, 2 to send Claude back to run the gate.
    """
    count = unpushed_commits(root)
    if count == 0 or gate_passed(root):
        return 0
    message = NOT_GATED.format(count=count)
    if payload.get("stop_hook_active"):
        print(f"{message} If it cannot pass, tell the owner which checks fail.", file=sys.stderr)
        return 0
    print(message, file=sys.stderr)
    return BLOCK


def main() -> int:
    """Run the fast checks and decide whether Claude may stop.

    Returns:
        0 to allow stopping, 2 to send Claude back with the failures.
    """
    payload = json.load(sys.stdin)
    root = checkout_of(Path(payload.get("cwd", "")))
    if not tree_changed(root):
        return ungated_commits(root, payload)
    # Asked from git: in a linked worktree `.git` is a file, not a folder.
    last_failure = Path(git_path(root, "--git-path", LAST_FAILURE))
    result = subprocess.run(
        ["scripts/check_all.sh", "fast"],
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        last_failure.unlink(missing_ok=True)
        return 0
    output = result.stdout
    summary = output[output.rfind(FAILED_MARKER) :] if FAILED_MARKER in output else output
    digest = hashlib.sha256(summary.encode()).hexdigest()
    repeated = last_failure.is_file() and last_failure.read_text() == digest
    last_failure.write_text(digest)
    tail = "\n".join(output.splitlines()[-TAIL_LINES:])
    if payload.get("stop_hook_active") and repeated:
        print(
            "Checks still fail and nothing changed. Do not call the work done: tell the owner "
            f"which checks fail and why.\n{summary}",
            file=sys.stderr,
        )
        return 0
    print(f"scripts/check_all.sh fast fails. Fix these before finishing:\n{tail}", file=sys.stderr)
    return BLOCK


if __name__ == "__main__":
    sys.exit(main())
