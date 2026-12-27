"""Keeps work safe: changes made in two windows, damaged files, backup copies and the Recycle Bin."""
from __future__ import annotations

import copy
import hashlib
import shutil
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

LOCK = threading.RLock()  # one save at a time, whichever window it comes from
MISSING = object()


class Damaged(Exception):
    """A project or settings file whose contents can't be read."""


def stamp(path: Path) -> str | None:
    """Changes whenever the file's contents do; None when there is no file."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


# ------------------------------------------------------------ two windows

def _list_key(lists: list[list]):
    """How the items of these versions of one list are told apart: "" for plain values, the name of a
    field, or None when there's no safe way."""
    items = [i for one in lists for i in one]
    if not any(isinstance(i, (dict, list)) for i in items):
        return "" if all(len(set(one)) == len(one) for one in lists) else None
    if all(isinstance(i, dict) for i in items):
        for k in ("id", "key", "phase", "name", "title", "item", "text"):
            if all(isinstance(i.get(k), str) and i[k] for i in items) and \
                    all(len({i[k] for i in one}) == len(one) for one in lists):
                return k
    return None


def _merge(base, mine, theirs, clashes: list[str], path: str):
    if mine == theirs or theirs == base:
        return mine
    if mine == base:
        return theirs
    if mine is MISSING or theirs is MISSING:  # deleted in one place, changed in the other: keep it
        return theirs if mine is MISSING else mine
    if isinstance(mine, dict) and isinstance(theirs, dict):
        b = base if isinstance(base, dict) else {}
        out = {}
        for k in [*mine, *(k for k in theirs if k not in mine)]:
            v = _merge(b.get(k, MISSING), mine.get(k, MISSING), theirs.get(k, MISSING), clashes, f"{path}{k}.")
            if v is not MISSING:
                out[k] = v
        return out
    if isinstance(mine, list) and isinstance(theirs, list):
        b = base if isinstance(base, list) else []
        key = _list_key([b, mine, theirs])
        if key is not None:
            bm, mm, tm = ({(i[key] if key else i): i for i in one} for one in (b, mine, theirs))
            first, second = (tm, mm) if list(mm) == list(bm) else (mm, tm)  # keep the order that was changed
            out = [_merge(bm.get(k, MISSING), mm.get(k, MISSING), tm.get(k, MISSING), clashes, f"{path}{k}.")
                   for k in [*first, *(k for k in second if k not in first)]]
            return [v for v in out if v is not MISSING]
        if len(b) == len(mine) == len(theirs):
            return [_merge(*v, clashes, f"{path}{i}.") for i, v in enumerate(zip(b, mine, theirs))]
    clashes.append(path.rstrip("."))
    return mine


def merge(base, mine, theirs, clashes: list[str]):
    """Both sets of changes since `base`. Where the same thing was changed in both, `mine` wins and its
    place is added to `clashes`."""
    return copy.deepcopy(_merge(base, mine, theirs, clashes, ""))


# ------------------------------------------------------------ backup copies

STAMP = "%Y-%m-%d_%H%M%S"


def keep_copy(cur: Path, bdir: Path, stem: str, every_min: int, keep: int) -> None:
    """Copy a file into its backups folder, at most every `every_min` minutes, and keep the last `keep`."""
    if keep <= 0 or not cur.exists():
        return
    bdir.mkdir(parents=True, exist_ok=True)
    old = sorted(bdir.glob(f"{stem}-*.yaml"))
    if old and time.time() - old[-1].stat().st_mtime < every_min * 60:
        return
    dst = bdir / f"{stem}-{time.strftime(STAMP)}.yaml"
    while dst.exists():  # two in the same second: keep both, unless they're the same
        if dst.read_bytes() == cur.read_bytes():
            return
        time.sleep(.2)
        dst = bdir / f"{stem}-{time.strftime(STAMP)}.yaml"
    shutil.copy2(cur, dst)
    for f in old[:max(0, len(old) + 1 - keep)]:
        f.unlink(missing_ok=True)


def keep_damaged(cur: Path, bdir: Path) -> Path:
    """Move a damaged file into its backups folder, before it is replaced."""
    bdir.mkdir(parents=True, exist_ok=True)
    dst = bdir / f"damaged-{cur.stem}-{time.strftime(STAMP)}{cur.suffix}"
    cur.replace(dst)
    return dst


def backups(bdir: Path, stem: str) -> list[Path]:
    """Newest first."""
    return sorted(bdir.glob(f"{stem}-*.yaml"), reverse=True) if bdir.is_dir() else []


def backup_label(path: Path) -> str:
    """'project-2026-12-26_144500.yaml' -> 'Dec 26, 2026, 2:45:00 PM'."""
    try:
        t = datetime.strptime(path.stem.split("-", 1)[1], STAMP)
    except (IndexError, ValueError):
        return path.stem
    return f"{t:%b} {t.day}, {t.year}, {t:%I:%M:%S %p}".replace(", 0", ", ")


# ------------------------------------------------------------ Recycle Bin

def recycle(folder: Path) -> bool:
    """Move a folder to the Recycle Bin (Windows). False, with nothing deleted, if that isn't possible."""
    if not sys.platform.startswith("win"):
        return False
    import ctypes
    from ctypes import wintypes

    class Operation(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p),
                    ("pTo", ctypes.c_void_p), ("fFlags", ctypes.c_ushort), ("aborted", wintypes.BOOL),
                    ("mappings", ctypes.c_void_p), ("title", ctypes.c_void_p)]

    names = ctypes.create_unicode_buffer(str(Path(folder).resolve()) + "\0")  # the list ends with two nulls
    # allow undo, no questions, silent, no error boxes, but ask rather than delete for good
    flags = 0x0040 | 0x0010 | 0x0004 | 0x0400 | 0x4000
    op = Operation(None, 3, ctypes.addressof(names), None, flags, False, None, None)
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return code == 0 and not op.aborted and not Path(folder).exists()
