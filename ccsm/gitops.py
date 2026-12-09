"""Git - hidden per-turn checkpoints, diffs, revert, worktrees, commit / push / PR.

A checkpoint is the whole working tree (tracked + untracked, .gitignore respected) as a
commit object, built through a throwaway index so the user's staging area is never
touched, and pinned under refs/ccsm/ so gc keeps it. Diffing two checkpoints shows
exactly what one turn changed, including files nobody staged.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

REF_PREFIX = "refs/ccsm/checkpoints"
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


class GitError(RuntimeError):
    pass


def _git(cwd, *args, env=None, check=True) -> str:
    try:
        proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env,
                              stdin=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        raise GitError(str(exc))
    if check and proc.returncode:
        raise GitError((proc.stderr or proc.stdout).strip() or f"git {args[0]} failed")
    return proc.stdout


def is_repo(cwd) -> bool:
    if not shutil.which("git"):
        return False
    try:
        return _git(cwd, "rev-parse", "--is-inside-work-tree").strip() == "true"
    except GitError:
        return False


def branch(cwd) -> str | None:
    try:
        return _git(cwd, "rev-parse", "--abbrev-ref", "HEAD").strip() or None
    except GitError:
        return None


def _with_index(cwd, fn):
    """Run fn(env) with a private index file, so the real staging area stays as it is."""
    fd, index = tempfile.mkstemp(prefix="ccsm-index-")
    os.close(fd)
    os.unlink(index)            # git wants to create it itself
    env = {**os.environ, "GIT_INDEX_FILE": index}
    try:
        return fn(env)
    finally:
        Path(index).unlink(missing_ok=True)


def checkpoint(cwd, name: str) -> str | None:
    """Snapshot the working tree as a commit pinned at refs/ccsm/checkpoints/<name>."""
    if not is_repo(cwd):
        return None

    def snap(env):
        _git(cwd, "add", "-A", ".", env=env)
        tree = _git(cwd, "write-tree", env=env).strip()
        head = _git(cwd, "rev-parse", "--verify", "-q", "HEAD", check=False).strip()
        parent = ["-p", head] if head else []
        sha = _git(cwd, "commit-tree", tree, *parent, "-m", f"ccsm checkpoint {name}",
                   env=env).strip()
        _git(cwd, "update-ref", f"{REF_PREFIX}/{name}", sha)
        return sha
    return _with_index(cwd, snap)


def diff(cwd, old: str, new: str | None = None) -> str:
    """Unified diff between two checkpoints, or from a checkpoint to the tree right now."""
    if new is None:
        new = _with_index(cwd, lambda env: (_git(cwd, "add", "-A", ".", env=env),
                                            _git(cwd, "write-tree", env=env).strip())[1])
    return _git(cwd, "diff", "--no-color", "--find-renames", old, new)


def uncommitted(cwd) -> str:
    """Everything not yet committed, untracked files included."""
    head = _git(cwd, "rev-parse", "--verify", "-q", "HEAD", check=False).strip()
    return diff(cwd, head or EMPTY_TREE)


def stat(diff_text: str) -> tuple[int, int, int]:
    """(files, added, removed) from a unified diff."""
    files = len(re.findall(r"^diff --git ", diff_text, re.M))
    added = len(re.findall(r"^\+(?!\+\+ )", diff_text, re.M))
    removed = len(re.findall(r"^-(?!-- )", diff_text, re.M))
    return files, added, removed


def restore(cwd, sha: str) -> None:
    """Put the working tree back to a checkpoint: rewrite changed files, delete new ones.

    Ignored files are never touched, because checkpoints never contained them.
    """
    def put_back(env):
        _git(cwd, "add", "-A", ".", env=env)
        now = _git(cwd, "write-tree", env=env).strip()
        added = _git(cwd, "diff", "--name-only", "--no-renames", "--diff-filter=A",
                     sha, now).splitlines()
        _git(cwd, "read-tree", sha, env=env)
        _git(cwd, "checkout-index", "-a", "-f", env=env)
        for rel in added:
            (Path(cwd) / rel).unlink(missing_ok=True)
    _with_index(cwd, put_back)


def files(cwd, limit: int = 20000) -> list[str]:
    """Paths an @ mention can name: tracked and untracked, ignored ones left out."""
    if is_repo(cwd):
        return _git(cwd, "ls-files", "--cached", "--others", "--exclude-standard"
                    ).splitlines()[:limit]
    out = []
    for root, dirs, names in os.walk(cwd):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "node_modules"]
        out += [os.path.relpath(os.path.join(root, n), cwd).replace(os.sep, "/") for n in names]
        if len(out) >= limit:
            break
    return out[:limit]


def add_worktree(project, name: str, home) -> tuple[str, str]:
    """A new worktree on a new branch, for one thread. Returns (path, branch)."""
    slug = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:40] or "thread"
    branch_name = f"ccsm/{slug}"
    path = Path(home) / "worktrees" / f"{Path(project).name}-{slug}"
    n = 1
    while path.exists() or _git(project, "rev-parse", "--verify", "-q", branch_name,
                                check=False).strip():
        n += 1
        branch_name, path = f"ccsm/{slug}-{n}", path.with_name(f"{Path(project).name}-{slug}-{n}")
    _git(project, "worktree", "add", "-b", branch_name, str(path))
    return str(path), branch_name


def commit(cwd, message: str) -> str:
    _git(cwd, "add", "-A")
    if not _git(cwd, "diff", "--cached", "--name-only").strip():
        raise GitError("nothing to commit")
    _git(cwd, "commit", "-m", message)
    return _git(cwd, "log", "-1", "--format=%h %s").strip()


def push(cwd) -> str:
    out = _git(cwd, "push", "-u", "origin", "HEAD", check=False)
    return out.strip() or "pushed"


def pull_request(cwd) -> str:
    if not shutil.which("gh"):
        raise GitError("the GitHub CLI (gh) is not installed")
    proc = subprocess.run(["gh", "pr", "create", "--fill"], cwd=str(cwd), capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, timeout=120)
    if proc.returncode:
        raise GitError((proc.stderr or proc.stdout).strip())
    return proc.stdout.strip()
