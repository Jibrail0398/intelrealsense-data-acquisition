"""Moving a set of dataset files at once: checked first, rolled back on failure."""

from pathlib import Path

from app.core.exceptions import AppError, ConflictError


def move_all(moves: list[tuple[Path, Path]]) -> None:
    """Rename every (src, dst); refuse if any dst exists, undo all if one move fails."""
    targets = [dst for _, dst in moves]
    clashes = [dst for dst in targets if dst.exists()]
    if clashes:
        raise ConflictError(f"Cannot rename: {clashes[0]} already exists")
    if len(set(targets)) != len(targets):
        raise ConflictError("Cannot rename: two files would get the same name")

    done: list[tuple[Path, Path]] = []
    try:
        for src, dst in moves:
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.rename(dst)
            done.append((src, dst))
    except OSError as exc:
        for src, dst in reversed(done):
            dst.rename(src)
        raise AppError(f"Could not rename files on disk: {exc}") from exc


def prune_empty(directories: set[Path], stop_at: Path) -> int:
    """Remove each directory and its parents while empty, never at or above ``stop_at``."""
    stop_at = stop_at.resolve()
    candidates: set[Path] = set()
    for directory in directories:
        current = directory.resolve()
        while current != stop_at and stop_at in current.parents:
            candidates.add(current)
            current = current.parent
    removed = 0
    for directory in sorted(candidates, key=lambda p: len(p.parts), reverse=True):
        try:
            directory.rmdir()  # only succeeds when empty
            removed += 1
        except OSError:
            pass
    return removed
