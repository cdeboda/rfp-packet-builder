"""Settings > About: "Check for updates" and "Install update". Modeled on Network Scanner's updater.

Both go online only when they're chosen (or at the start, when "Check when the app starts" is ticked).
The app-only zip of the newest release is downloaded and checked while the app runs, and unpacked in a
temporary folder. The app then stops, and run.py, which started it, swaps the files and starts the new
version in the same window. Files are replaced one by one and folders are never renamed, as OneDrive
marks folders read-only. If anything fails, the old files go back.

When the python folder changes too, it comes from the newest full zip. Windows won't replace a program
that runs, so a copy of the old app and Python in the temporary folder finishes the update, in a window
of its own.

data is only read, for the backup made before each update. When the swap is cut off, as by a power
loss, UNFINISHED stays behind, and the launcher puts the old files back at the next start.

Standard library only: run.py uses this without the app's libraries.
"""
from __future__ import annotations

import datetime as dt
import glob
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import winhttp

PROJECT = "cdeboda/rfp-packet-builder"
RECENT = f"https://api.github.com/repos/{PROJECT}/releases"
# The links are made here, so an answer from GitHub can't send anyone to another website.
HOME = f"https://github.com/{PROJECT}"
PAGE = "https://github.com/%s/releases/tag/v%s"
DOWNLOAD = "https://github.com/%s/releases/download/v%s/%s"
MAX_ANSWER, MAX_ZIP, MAX_FILES = 5_000_000, 300_000_000, 1_000_000_000
LAUNCHER = "RFP Builder.bat"
OURS = ("app", "python")  # an update makes these folders exactly like the release
BESIDE = ("README.md", "CHANGELOG.md", LAUNCHER)  # the only other files it may hold
TOP = "RFP Builder/"  # the folder inside the full zip
UNSAFE = re.compile(r'^$|[\\:*?"<>|\x00-\x1f]|[. ]$|^(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)', re.I)
NOT_UPDATE = "The download isn't an RFP Builder update, so it wasn't installed."
UNFINISHED = "update-unfinished.txt"  # beside the launcher during the swap: the temporary folder's name
OLD = "rfp-builder-old-"  # temporary folders with the version that is being replaced
HANDOFF = "RFP_BUILDER_HANDOFF"  # set by run.py: the file that tells it which update to install
KEEP_BACKUPS = 5
START_SECONDS = 120


class UpdateError(Exception):
    """Something to show in the app."""


def _parts(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in version.split("."))


def version_in(folder: Path) -> str:
    return (folder / "app" / "VERSION.txt").read_text("utf-8").split()[0]


# ------------------------------------------------------------ asking GitHub

def _fetch(url: str, kind: str, limit: int, seconds: int, told=lambda size: None) -> bytes:
    try:
        # GitHub refuses requests without a name. The version in use is not sent.
        return winhttp.fetch(url, {"User-Agent": "RFP-Builder", "Accept": kind}, limit, seconds, told)
    except winhttp.NotTrusted:
        raise UpdateError("Windows couldn't confirm that this is the real GitHub website, so nothing was "
                          "downloaded. Antivirus software or a network filter can cause this. Check the "
                          "computer's date, or try another network.") from None
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise UpdateError("GitHub isn't answering this network right now, or a network filter blocks "
                              "it. Try again in an hour.") from None
        raise UpdateError(f"GitHub answered with error {e.code}. Try again later.") from None
    except (OSError, http.client.HTTPException) as e:
        raise UpdateError(f"Couldn't reach GitHub ({getattr(e, 'reason', e)}). Check the internet "
                          "connection.") from None


def _version(release: dict) -> str:
    return re.fullmatch(r"v(\d{1,5}\.\d{1,5}\.\d{1,5})", release["tag_name"]).group(1)


def zip_name(version: str, kind: str) -> str:
    """As GitHub names the uploaded zip: it turns spaces and brackets into dots."""
    return f"RFP.Builder.v{version}.{kind}.zip"


def _zip(release: dict, kind: str) -> dict:
    """What GitHub says about a release's "app.only" or "full" zip."""
    name = zip_name(_version(release), kind)
    return next((a for a in release.get("assets") or [] if a.get("name") == name), {})


def _sha(release: dict, kind: str) -> str:
    """The zip's SHA-256, or "" when it has none."""
    found = re.fullmatch(r"sha256:([0-9a-f]{64})", str(_zip(release, kind).get("digest") or ""))
    return found.group(1) if found else ""


def _size(release: dict, kind: str) -> int:
    """The zip's size, only for the progress bar, or 0."""
    size = _zip(release, kind).get("size")
    return size if isinstance(size, int) and size > 0 else 0


def _releases() -> list[tuple[str, dict]]:
    """[(version, release)], newest first, without previews."""
    raw = _fetch(RECENT, "application/vnd.github+json", MAX_ANSWER, 20)
    try:
        found = [(_version(r), r) for r in json.loads(raw) if not r.get("prerelease")]
        found.sort(key=lambda pair: _parts(pair[0]), reverse=True)
        found[0]  # at least one
        return found
    except (ValueError, LookupError, TypeError, AttributeError):
        raise UpdateError("GitHub's answer couldn't be read. Try again later.") from None


def can_install(root: Path) -> bool:
    """Started by run.py, which does the swap, and not a Git copy of the source."""
    return bool(os.environ.get(HANDOFF)) and not (root / ".git").exists()


def check(root: Path, version: str) -> dict:
    """The newest release, whether it's newer than this version, and what changed since. Downloads nothing."""
    found = _releases()
    newest, release = found[0]
    # Only the list of changes. A release can also say something for people who read it on GitHub.
    notes = [(v, "\n".join(x for x in str(r.get("body") or "").splitlines() if x.startswith("- ")))
             for v, r in found if _parts(v) > _parts(version)]
    return {"newest": newest, "newer": bool(notes), "date": str(release.get("published_at") or "")[:10],
            "notes": "\n\n".join(f"**{v}**\n\n{text}" if len(notes) > 1 else text for v, text in notes),
            "versions": len(notes), "page": PAGE % (PROJECT, newest),
            "can_install": bool(_sha(release, "app.only")) and can_install(root)}


# The last answer, kept while the app runs, so every window shows the same.
latest: dict | None = None
_start_check: threading.Thread | None = None


def check_now(root: Path, version: str) -> dict:
    global latest
    latest = check(root, version)
    return latest


def check_at_start(root: Path, version: str) -> bool:
    """Check once in the background while the app runs. True while it's busy. Failures stay quiet: nobody asked."""
    global _start_check

    def work() -> None:
        try:
            check_now(root, version)
        except Exception:  # noqa: BLE001 - e.g. no internet
            pass

    if _start_check is None:
        _start_check = threading.Thread(target=work, daemon=True)
        _start_check.start()
    return _start_check.is_alive()


# ------------------------------------------------------------ downloading

def _quiet(text: str, share: float) -> None:
    """For when nobody watches the progress. share goes from 0 to 1."""


def _get_zip(release: dict, kind: str, told) -> tuple[zipfile.ZipFile, dict[str, zipfile.ZipInfo]]:
    version, sha, size = _version(release), _sha(release, kind), _size(release, kind)
    text = f"Downloading version {version}" + (" with a newer Python" if kind == "full" else "")
    unit, letters = (1e6, "MB") if size >= 1e6 else (1e3, "KB")

    def arrived(done: int) -> None:
        got = min(done, size)
        told(text + (f": {got / unit:.0f} of {size / unit:.0f} {letters} ({got * 100 // size}%)" if size else ""),
             got / size if size else 0)

    arrived(0)
    raw = _fetch(DOWNLOAD % (PROJECT, version, zip_name(version, kind)), "application/octet-stream",
                 MAX_ZIP, 60, arrived)
    told("Checking the download", 1)
    if hashlib.sha256(raw).hexdigest() != sha:
        raise UpdateError("The download is incomplete or was changed on the way, so it wasn't installed. "
                          "Try again.")
    archive, entries = entries_of(raw, TOP if kind == "full" else "")
    if archive.read(entries["app/VERSION.txt"]).split()[:1] != [version.encode()]:
        raise UpdateError(f"The download isn't version {version}, so it wasn't installed.")
    return archive, entries


def entries_of(raw: bytes, top: str) -> tuple[zipfile.ZipFile, dict[str, zipfile.ZipInfo]]:
    """The files in the zip, all inside the folder `top`. Nothing for data, backups or elsewhere can be in it."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
        infos = [i for i in archive.infolist() if not i.is_dir()]
        entries = {i.filename[len(top):]: i for i in infos if i.filename.startswith(top)}
        good = (len({n.lower() for n in entries}) == len(infos)
                and sum(i.file_size for i in infos) <= MAX_FILES
                and {"app/app.py", "app/run.py", "app/VERSION.txt", "app/PYTHON.txt"} <= set(entries)
                and all(n in BESIDE or n.split("/")[0] in OURS and "/" in n for n in entries)
                and not any(UNSAFE.search(p) for n in entries for p in n.split("/")))
    except Exception:  # noqa: BLE001 - damaged in any of many ways
        good = False
    if not good:
        raise UpdateError(NOT_UPDATE)
    return archive, entries


def download(root: Path, version: str, wanted: str, told=_quiet) -> Path:
    """Download and check the release that was shown. Returns a temporary folder with its files in new\\.

    python is in there only when it changed. told(text, share) is called as it goes on."""
    if not can_install(root):
        raise UpdateError("This copy can't update itself. Use the download page.")
    found = _releases()
    newest, release = found[0]
    if newest != wanted or _parts(newest) <= _parts(version):
        raise UpdateError("The newest release has changed. Choose Check for updates again.")
    if not _sha(release, "app.only"):
        raise UpdateError("This release can't be installed from here. Use the download page.")
    archive, entries = _get_zip(release, "app.only", told)
    if any(n.startswith("python/") for n in entries):
        raise UpdateError(NOT_UPDATE)
    mark = archive.read(entries["app/PYTHON.txt"]).split()
    parts = [(archive, entries)]
    if mark != (root / "app" / "PYTHON.txt").read_bytes().split():
        # A release without a full zip uses the same Python as the last one that has it.
        full = next((r for _, r in found if _sha(r, "full")), None)
        archive, entries = _get_zip(full, "full", told) if full else (None, {})
        if not full or archive.read(entries["app/PYTHON.txt"]).split() != mark or "python/python.exe" not in entries:
            raise UpdateError(f"Version {newest} needs a newer Python that isn't in the release. "
                              "Nothing was changed.")
        parts.append((archive, {n: i for n, i in entries.items() if n.startswith("python/")}))
    total, done = sum(len(entries) for _, entries in parts), 0
    work = Path(tempfile.mkdtemp(prefix=OLD, dir=_temp()))
    try:
        for archive, entries in parts:
            for name, info in entries.items():
                path = work / "new" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.read(info))
                done += 1
                told(f"Preparing the update: {done * 100 // total}%", done / total)
    except Exception as e:  # noqa: BLE001 - e.g. the disk is full
        shutil.rmtree(work, ignore_errors=True)
        raise UpdateError(f"The download couldn't be unpacked ({e}). Nothing was changed.") from None
    except BaseException:  # the page was closed or used meanwhile, so it stops here
        shutil.rmtree(work, ignore_errors=True)
        raise
    return work


def hand_over(work: Path) -> None:
    """Tell run.py to install this once the app has stopped."""
    Path(os.environ[HANDOFF]).write_text(str(work), "utf-8")


# ------------------------------------------------------------ the data backup

def _hash(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _no_bar() -> None:
    pass


def _names(folder: Path) -> list[str]:
    """The paths inside the folder. The app's own __pycache__ folders don't count; Python's do."""
    return [n for p in folder.rglob("*") if p.is_file()
            and not ((n := p.relative_to(folder).as_posix()).startswith("app/") and "/__pycache__/" in n)]


def _tree(folder: Path, one=_no_bar) -> dict[str, str]:
    """{path inside the folder: sha256}. one() is called after each file."""
    found = {}
    for name in _names(folder):
        found[name] = _hash(folder / name)
        one()
    return found


def data_backups(backups: Path) -> list[Path]:
    """Newest first. Anything else in backups\\ is left alone."""
    return sorted(backups.glob("data before v*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)


def _zip_tree(path: Path) -> dict[str, str]:
    with zipfile.ZipFile(path) as z:
        return {i.filename: hashlib.sha256(z.read(i)).hexdigest() for i in z.infolist() if not i.is_dir()}


def back_up(root: Path, version: str) -> None:
    """Zip data\\ into backups\\ and check the zip, unless the newest backup already holds exactly this data.
    Keeps the newest KEEP_BACKUPS of these."""
    data, backups = root / "data", root / "backups"
    now = _tree(data)
    backups.mkdir(exist_ok=True)
    for newest in data_backups(backups)[:1]:
        try:
            if _zip_tree(newest) == now:
                return
        except (OSError, zipfile.BadZipFile):
            pass  # damaged: make a new one
    name = f"data before v{version} {dt.date.today()}"
    path, n = backups / f"{name}.zip", 1
    while path.exists():
        n += 1
        path = backups / f"{name} ({n}).zip"
    part = path.with_suffix(".part")  # never leave a half-made backup under a real name
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
            for file in sorted(now):
                z.write(data / file, file)
        if _zip_tree(part) != now:
            raise OSError("the backup doesn't match the data")
        part.rename(path)
    finally:
        part.unlink(missing_ok=True)
    for old in data_backups(backups)[KEEP_BACKUPS:]:
        try:
            _patiently(os.remove, old)
        except OSError:
            pass


# ------------------------------------------------------------ swapping the files, after the app has stopped

class _Bar:
    """A line of text in the black window, and a bar under it that moves with every call. Showing it never stops
    an update."""
    def __init__(self, text: str, total: int):
        self.total, self.done, self.shown = max(total, 1), 0, -1
        self._print(text + "\n")

    def __call__(self) -> None:
        self.done = min(self.done + 1, self.total)
        percent = self.done * 100 // self.total
        if percent == self.shown:
            return
        self.shown = percent
        try:
            live = sys.stdout.isatty()  # in a file it would be a hundred lines
        except (AttributeError, ValueError):
            live = False
        if live:
            bar = ("#" * (percent * 40 // 100)).ljust(40, ".")
            self._print(f"\r  [{bar}] {percent:3d}%" + "\n" * (percent == 100))

    @staticmethod
    def _print(text: str) -> None:
        try:
            print(text, end="", flush=True)
        except (OSError, ValueError, AttributeError):
            pass


def _patiently(work, path: Path):
    """Do work(path). A read-only file is made writable, and one held by a virus scanner or OneDrive gets a moment."""
    for wait in (0.1, 0.3, 0.6, 1, 2, 0):
        try:
            return work(path)
        except PermissionError:
            if not wait:
                raise
            if path.is_file():
                try:
                    os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
                except OSError:
                    pass
            time.sleep(wait)


def _replaced(root: Path, new) -> list[str]:
    """The files here that `new` replaces: whole folders of ours, and single files anywhere else."""
    found = [n for n in new if "/" not in n and (root / n).is_file()]
    for ours in {n.split("/")[0] for n in new} & set(OURS):
        for p in (root / ours).rglob("*"):
            n = p.relative_to(root).as_posix()
            if p.is_file() and not (ours == "app" and "/__pycache__/" in n):
                found.append(n)
    return found


def _installed(root: Path, new, one=_no_bar) -> dict[str, str]:
    """{path: sha256} of _replaced()."""
    found = {}
    for name in _replaced(root, new):
        found[name] = _patiently(_hash, root / name)
        one()
    return found


def _copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    _patiently(lambda t: shutil.copyfile(source, t), target)


def _drop_empty(folder: Path) -> None:
    """Delete the empty folders in here, and this one if that leaves it empty."""
    for path, _, _ in os.walk(folder, topdown=False):
        try:
            if not os.listdir(path):
                os.chmod(path, stat.S_IREAD | stat.S_IWRITE)  # OneDrive marks folders read-only
                os.rmdir(path)
        except OSError:
            pass  # clean_python() tries the ones that matter again at the next start


def clean_python(root: Path) -> None:
    """Delete what updates before v2.4.6 left of replaced libraries: empty name-version.dist-info folders. Python
    can take one for the library itself, which then has no version, and Streamlit fails without one."""
    for info in (root / "python" / "Lib" / "site-packages").glob("*.dist-info"):
        if not (info / "METADATA").exists():
            _drop_empty(info)


def _put(source: Path, root: Path, remove=(), text: str = "") -> None:
    """Copy the files in, and make the folders of ours that they're in exactly like them. The text is shown with
    a bar."""
    names = _names(source)
    one = _Bar(text, 3 * len(names) + len(_replaced(root, names))) if text else _no_bar
    new = _tree(source, one)
    now = _installed(root, new, one)
    for name in new:
        if now.get(name) != new[name]:
            _copy(source / name, root / name)
        one()
    for name in (now.keys() - new.keys()) | {n for n in remove if (root / n).is_file()}:
        _patiently(os.remove, root / name)
    for ours in {n.split("/")[0] for n in new} & set(OURS):
        _drop_empty(root / ours)
    if _installed(root, new, one) != new:
        raise OSError("the files in the folder don't match the update")


def _temp() -> Path:
    """Where the launcher looks too."""
    folder = os.environ.get("TEMP", "")
    return Path(folder if os.name == "nt" and os.path.isdir(folder) else tempfile.gettempdir())


def clean() -> None:
    """Delete temporary folders of finished updates, and very old ones. One whose Python still runs stays."""
    for name in glob.glob(os.path.join(glob.escape(str(_temp())), OLD + "*")):
        folder = Path(name)
        try:
            if not (folder / "done").exists() and time.time() - folder.stat().st_mtime < 14 * 86400:
                continue
            (folder / "old" / "python" / "python.exe").unlink(missing_ok=True)  # refused while it runs
        except OSError:
            continue
        for part in (folder / "new", folder / "old"):
            shutil.rmtree(part, ignore_errors=True)
        if not (folder / "new").exists() and not (folder / "old").exists():
            shutil.rmtree(folder, ignore_errors=True)  # else "done" stays, and the next start tries again


def _python(root: Path) -> str:
    """The Python in this folder. Outside Windows there is none, and the one in use does."""
    path = root / "python" / "python.exe"
    return str(path) if os.name == "nt" and path.exists() else sys.executable


def _command(root: Path, *arguments: str) -> list[str]:
    return [_python(root), "-X", "utf8", str(root / "app" / "run.py"), *arguments]


def port() -> int:
    return int(os.environ.get("STREAMLIT_SERVER_PORT") or 8501)  # as in .streamlit/config.toml


def _answers() -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port()}/_stcore/health", timeout=2) as r:
            return r.status == 200
    except (OSError, http.client.HTTPException):
        return False


def _start(root: Path, say=lambda text: None) -> tuple[subprocess.Popen | None, bool]:
    """Start the app that is in the folder now, in this window. (process, whether it works)."""
    say("Step 3 of 4: checking that the new version loads")
    # The server starts even when the app itself is broken, so check that first.
    if subprocess.run(_command(root, "--check"), cwd=root, timeout=START_SECONDS).returncode:
        return None, False
    say("Step 4 of 4: starting the new version")
    process, end = subprocess.Popen(_command(root), cwd=root), time.time() + START_SECONDS
    while time.time() < end and process.poll() is None:
        if _answers():
            time.sleep(1)
            if process.poll() is None:  # it wasn't another program that answered
                return process, True
            break
        time.sleep(0.3)
    if process.poll() is None:  # only the one started here
        _stop(process)
    return process, process.returncode == 0  # 0: it started, and was closed right away


def _stop(process: subprocess.Popen) -> None:
    """Stop a started run.py and the server it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
    else:
        process.kill()
    process.wait()


def install(root: Path, work: Path) -> int:
    """Install the update in work\\new and start the new version. The app must have stopped.

    Returns when the app that was started stops, or when another window has taken over."""
    signal.signal(signal.SIGINT, lambda *_: None)  # Ctrl+C can't stop this halfway
    new = work / "new"
    try:
        print(f"\nInstalling version {version_in(new)}. Keep this window open.", flush=True)
        old = _replaced(root, _names(new))
        one = _Bar("Step 1 of 4: saving a copy of the version you have", len(old))
        for name in old:
            _copy(root / name, work / "old" / name)  # on disk, in case this is interrupted
            one()
        if (new / "python").is_dir():
            _finish_in_new_window(root, work)
            print("This version has a newer Python. Another window finishes the update, and this one closes.",
                  flush=True)
            return 0
    except Exception as e:  # noqa: BLE001
        return _go_back(root, work, e, touched=False)
    return _swap(root, work)


def _finish_in_new_window(root: Path, work: Path) -> None:
    """Start the copy of the old version. It waits until this Python has stopped, then runs finish()."""
    (work / "root.txt").write_text(str(root), "utf-8")
    process = subprocess.Popen(_command(work / "old", "--finish-update"), cwd=work,
                               creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    end = time.time() + 60
    while not (work / "ready").exists():
        if process.poll() is not None or time.time() > end:
            if process.poll() is None:
                _stop(process)
            raise OSError("the window that finishes the update didn't open")
        time.sleep(0.1)


def finish(copy: Path) -> int:
    """Finish an update of the python folder. Runs from the copy of the old version, in a window of its own."""
    signal.signal(signal.SIGINT, lambda *_: None)
    work = copy.parent
    root = Path((work / "root.txt").read_text("utf-8"))
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW("RFP Builder")
    print(f"Installing version {version_in(work / 'new')} with a newer Python. Keep this window open.", flush=True)
    (work / "ready").write_bytes(b"")
    try:
        _wait_until_free(root / "python" / "python.exe")
    except OSError:
        code = _go_back(root, work, OSError("the old Python is still in use"), touched=False)
    else:
        code = _swap(root, work)
    if code:
        try:
            input("\nPress Enter to close this window.")
        except EOFError:
            pass
    return code


def _wait_until_free(path: Path) -> None:
    """Windows refuses to open a program for writing while it runs."""
    end = time.time() + 60
    while path.exists():
        try:
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
            with open(path, "r+b"):
                return
        except OSError:
            if time.time() > end:
                raise
            time.sleep(0.2)


_held = []  # the open file that says this update is running


def _swap(root: Path, work: Path) -> int:
    """Put the files in place and start the new version. If either fails, the old version goes back."""
    try:
        # Windows can't delete a file that is open, so the launcher sees that an update is running.
        _held.append(open(work / "busy", "wb"))
        (root / UNFINISHED).write_text(work.name, "utf-8")
        _put(work / "new", root, text="Step 2 of 4: copying the new files")
        process, works = _start(root, lambda text: print(text, flush=True))
        if not works:
            raise OSError("the new version didn't start")
    except Exception as e:  # noqa: BLE001
        return _go_back(root, work, e, touched=True)
    return _stay(root, work, process)


def _go_back(root: Path, work: Path, error: Exception, touched: bool) -> int:
    """Put the old files back, if any were replaced, and start the old version."""
    print(f"\nThe update couldn't be installed: {error}.", flush=True)
    if touched:
        try:
            _put(work / "old", root, remove=set(_names(work / "new")) - set(_names(work / "old")),
                 text="Putting the old files back")
        except Exception as problem:  # noqa: BLE001
            print(f"The old version couldn't be put back either: {problem}.\nIts files are in {work / 'old'}\n"
                  "Your data wasn't changed. Start RFP Builder again to try once more.", flush=True)
            return 1
    print("The version you had is still installed. Starting it again.", flush=True)
    process, _ = _start(root)
    return _stay(root, work, process)


def _stay(root: Path, work: Path, process: subprocess.Popen | None) -> int:
    """Clean up, and keep this window until the app that runs in it stops."""
    if _held:
        try:
            (root / UNFINISHED).unlink(missing_ok=True)
        except OSError:
            pass  # the launcher then puts the old version back at the next start
        _held.pop().close()
    if (work / "root.txt").exists():
        (work / "done").write_bytes(b"")  # this Python may run from there, so a later start deletes it
    else:
        shutil.rmtree(work, ignore_errors=True)
    return process.wait() if process else 1
