"""Installs updates for real, from Settings > About, on pretend installs with made-up data and a pretend GitHub.

    python build/update_check.py --install DIR                    only what this commit's changes can affect,
                                                                  which is nothing for most versions
    python build/update_check.py --install DIR --groups python    only these: real, app, python (or all)

real     the installed version updates to this commit's version. Run with either of the others.
app      from this commit's version: Cancel, closing Settings during the download, a normal update, a broken one that
         is undone, and one that was cut off. Run when the updater, the launcher, Python or the update's part of the
         screens changed.
python   from this commit's version: an update with a newer Python. Run when the updater or the launcher changed. When
         only Python changed, "real" already installs one, with the same updater.

The groups run at the same time, each in its own folder. When one fails, fix it and run only that one again.
When Python or a library changed, add --full with the new full zip (make_zips.py).

DIR is the installed "RFP Builder" folder. It is only read: its version number, and its python folder. Versions come
from there and from the commit (--commit, default HEAD), so nothing here has to be edited for a new version. Try it on
old releases with --from and --commit. The python folder is kept as one zip in the test folder's cache, for the next
time. Needs Playwright (install.py setup) and a browser, as browser_check.py does.
"""
import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
import zlib
from pathlib import Path

import install as tool
from install import LAUNCHER, PYTHON_FILES, Failed, need

GROUPS = ("real", "app", "python")
UPDATER = {"app/updates.py", "app/run.py", "app/winhttp.py", "app/quit_app.py", LAUNCHER,
           "app/open_browser.py", "build/update_check.py"}
SCREENS = {"ABOUT_CSS", "about_updates", "confirm_update", "close_settings", "quit_if_asked"}  # in app.py
CACHE = tool.HOME / "cache"
PORTS = {"real": 8665, "app": 8666, "python": 8667}

# Added to winhttp.py: a GitHub that is a folder on this PC, with a download slow enough to watch.
PRETEND_GITHUB = '''
def fetch(url, headers, limit, seconds=60, told=lambda size: None):
    import pathlib, time
    d = pathlib.Path(%r)
    raw = (d / ("releases.json" if url.endswith("/releases") else url.rsplit("/", 1)[1])).read_bytes()
    if not url.endswith("/releases"):
        for k in range(1, 21):
            time.sleep(.15)
            told(len(raw) * k // 20)
    return raw
'''


# ---- what to run ----
def _parts(source: str) -> dict[str, str]:
    """The code of app.py that belongs to an update."""
    found = {}
    for node in ast.parse(source).body:
        names = [node.name] if isinstance(node, ast.FunctionDef) else \
            [t.id for t in node.targets if isinstance(t, ast.Name)] if isinstance(node, ast.Assign) else []
        found.update({n: ast.unparse(node) for n in names if n in SCREENS})
    return found


def groups_for(changed: set[str], old_app: str, new_app: str) -> list[str]:
    if changed & UPDATER:
        return list(GROUPS)
    return ["real", "app"] if changed & PYTHON_FILES or _parts(old_app) != _parts(new_app) else []


# ---- the python folder, as one uncompressed zip ----
def python_zip(mark: str, folder: Path | None, full: Path | None) -> Path:
    path = CACHE / f"python {mark}.zip"
    if path.exists():
        return path
    CACHE.mkdir(parents=True, exist_ok=True)
    for old in CACHE.glob("python *"):
        old.unlink()
    part = path.with_suffix(".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED, strict_timestamps=False) as out:
        if full:
            with zipfile.ZipFile(full) as z:
                for i in z.infolist():
                    name = i.filename.removeprefix("RFP Builder/")
                    if name.startswith("python/") and not i.is_dir():
                        out.writestr(name, z.read(i))
        else:
            for p in sorted(folder.rglob("*")):
                if p.is_file():
                    out.write(p, "python/" + p.relative_to(folder).as_posix())
    part.rename(path)
    return path


NEWER = "python/Lib/site-packages/streamlit-999.dist-info/"  # in the made-up newer Python


def newer_library(name: str) -> str:
    """The made-up newer Python has a "newer" Streamlit: the same files, but its details are in another folder."""
    return re.sub(r"^python/Lib/site-packages/streamlit-[\d.]+\.dist-info/", NEWER, name)


def empty_folders(folder: Path) -> bool:
    return any(not folders and not files for _, folders, files in os.walk(folder))


def same_python(folder: Path, archive: Path, name=lambda n: n) -> bool:
    """Whether python\\ holds exactly the files in the zip, and no empty folders."""
    with zipfile.ZipFile(archive) as z:
        wanted = {name(i.filename): i.CRC for i in z.infolist() if i.filename.startswith("python/")}
    found = {p.relative_to(folder).as_posix(): zlib.crc32(p.read_bytes())
             for p in (folder / "python").rglob("*") if p.is_file()}
    if empty_folders(folder / "python"):
        return False
    # A Python that ran without -B may add caches of its own.
    return {n: c for n, c in found.items() if n in wanted or "/__pycache__/" not in n} == wanted


# ---- one pretend install ----
class Install:
    def __init__(self, a, group: str):
        self.group, self.t0, self.bad = group, time.time(), []
        self.base = tool.HOME / "tmp" / f"update-{group}"
        self.root, self.github, self.temp = (self.base / n for n in ("RFP Builder", "github", "temp"))
        self.port, self.releases, self.bat = PORTS[group], [], None
        self.new = self.pretend(tool.commit_files(a.commit))
        self.version = tool.version_of(self.new)
        self.python = CACHE / f"python {a.mark}.zip"
        self.stop()
        if self.base.exists():
            tool.remove(self.base)
        for d in (self.root, self.github, self.temp, self.base / "home"):
            d.mkdir(parents=True)

    def log(self, *what) -> None:
        print(f"{time.time() - self.t0:6.1f}s", *what, flush=True)

    def check(self, ok, name: str) -> None:
        self.log("OK  " if ok else "FAIL", name)
        if not ok:
            self.bad.append(name)

    def pretend(self, files: dict[str, bytes]) -> dict[str, bytes]:
        """The same files with the pretend GitHub, and without opening the PC's browser."""
        return {**files, "app/open_browser.py": b"pass\n",
                "app/winhttp.py": files["app/winhttp.py"] + (PRETEND_GITHUB % str(self.github)).encode()}

    def later(self, k: int, **changes: bytes) -> tuple[str, dict[str, bytes]]:
        """A made-up version after this one, with a longer launcher, as an update can replace a running one."""
        first, _, last = self.version.rpartition(".")
        v = f"{first}.{int(last) + k}"
        bat = self.new[LAUNCHER].replace(b"title RFP Builder", b"title RFP Builder\r\n" + b"rem longer\r\n" * 20 * k)
        return v, {**self.new, "app/VERSION.txt": f"{v}\n2027-01-01\n".encode(), LAUNCHER: bat,
                   "CHANGELOG.md": f"# x\n\n## v{v} (2027-01-01)\n- **New:** thing {v}\n".encode(),
                   **{n.replace("__", "/").replace("_dot_", "."): c for n, c in changes.items()}}

    def publish(self, version: str, files: dict[str, bytes], full: bool = False, newer: bool = False) -> None:
        zips = [self.github / f"RFP.Builder.v{version}.app.only.zip"]
        with zipfile.ZipFile(zips[0], "w", zipfile.ZIP_DEFLATED) as z:
            for n, c in files.items():
                z.writestr(n, c)
        if full:
            zips.append(self.github / f"RFP.Builder.v{version}.full.zip")
            with zipfile.ZipFile(self.python) as source, zipfile.ZipFile(zips[1], "w", zipfile.ZIP_STORED) as z:
                z.writestr("RFP Builder/data/", "")
                for n, c in files.items():
                    z.writestr("RFP Builder/" + n, c)
                for i in source.infolist():
                    z.writestr("RFP Builder/" + (newer_library(i.filename) if newer else i.filename), source.read(i))
        assets = []
        for p in zips:
            with open(p, "rb") as f:
                assets.append({"name": p.name, "size": p.stat().st_size,
                               "digest": "sha256:" + hashlib.file_digest(f, "sha256").hexdigest()})
        self.releases.insert(0, {"tag_name": "v" + version, "published_at": "2027-01-01T00:00:00Z",
                                 "body": f"- **New:** thing {version}", "assets": assets})
        (self.github / "releases.json").write_text(json.dumps(self.releases))

    def set_up(self, files: dict[str, bytes], python: Path | None = None) -> None:
        """These files, the sample data, and the cached python or a copy of a folder."""
        if python:
            code = subprocess.run(["robocopy", str(python), str(self.root / "python"), "/E", "/MT:8", "/A-:R", "/NFL",
                                   "/NDL", "/NJH", "/NJS", "/NP"], capture_output=True).returncode
            need(code < 8, "Couldn't copy the python folder")
        else:
            with zipfile.ZipFile(self.python) as z:
                z.extractall(self.root)
        tool.write_files(files, self.root)
        sys.path.insert(0, str(tool.REPO / "tests"))
        from conftest import make_sample
        make_sample(self.root / "data")
        path = self.root / "data" / "settings.json"
        settings = json.loads(path.read_text("utf-8")) if path.exists() else {}
        settings["theme_color"] = "Purple" if self.group == "python" else "Teal"
        path.write_text(json.dumps(settings), "utf-8")
        self.data = tool.folder_hashes(self.root / "data")
        self.log("set up")

    def exactly(self, files: dict[str, bytes]) -> bool:
        found = {n: c for n, c in tool.installed(self.root).items() if "/__pycache__/" not in n}
        now = tool.folder_hashes(self.root / "data")
        return found == files and all(now.get(n) == h for n, h in self.data.items())

    # -- the app --
    def launch(self) -> None:
        env = {**tool.app_env(self.base / "home"), "TEMP": str(self.temp), "TMP": str(self.temp),
               "STREAMLIT_SERVER_PORT": str(self.port)}
        for name in ("PYTHONDONTWRITEBYTECODE", "PYTHONNOUSERSITE"):  # the launcher and run.py take care of these
            env.pop(name)
        hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
        self.bat = subprocess.Popen(f'cmd /s /c "".\\{LAUNCHER}""', cwd=self.root, env=env, startupinfo=hidden,
                                    creationflags=subprocess.CREATE_NEW_CONSOLE)
        self.wait()

    def wait(self, running: bool = True, seconds: int = 90) -> None:
        end = time.time() + seconds
        while time.time() < end:
            try:
                answers = urllib.request.urlopen(f"http://127.0.0.1:{self.port}/_stcore/health", timeout=2).status == 200
            except OSError:
                answers = False
            if answers == running:
                return
            time.sleep(0.3)
        raise Failed(f"The app never {'started' if running else 'stopped'}")

    def window(self) -> list[str]:
        """The last lines in the window the app runs in now."""
        script = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*streamlit run app.py*' -and "
                  "$_.ExecutablePath -and $_.ExecutablePath.StartsWith($env:PRETEND) } | "
                  "Select-Object -First 1 -Expand ProcessId")
        pid = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True,
                             env={**os.environ, "PRETEND": str(self.base) + os.sep}).stdout.strip()
        file = self.base / "window.txt"
        subprocess.run([sys.executable, __file__, "--read-window", pid, str(file)], check=True)
        return file.read_text("utf-8").splitlines()

    def stop(self) -> None:
        """Stop only what was started from this pretend install."""
        if self.bat and self.bat.poll() is None:
            subprocess.run(["taskkill", "/PID", str(self.bat.pid), "/T", "/F"], capture_output=True)
        script = ("Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and "
                  "$_.ExecutablePath.StartsWith($env:PRETEND) } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
        subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                       env={**os.environ, "PRETEND": str(self.base) + os.sep})


# ---- the black windows ----
def read_window(pid: int, file: str) -> int:
    """Write the last lines shown in another console window to a file. A process of its own, as it joins that window."""
    import ctypes
    from ctypes import wintypes as w

    class Info(ctypes.Structure):
        _fields_ = [("size", w._COORD), ("cursor", w._COORD), ("attributes", w.WORD), ("window", w.SMALL_RECT),
                    ("largest", w._COORD)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.FreeConsole()
    if not k.AttachConsole(pid):
        return 1
    k.CreateFileW.restype = w.HANDLE
    screen, info, lines = w.HANDLE(k.CreateFileW("CONOUT$", 0xC0000000, 3, None, 3, 0, None)), Info(), []
    k.GetConsoleScreenBufferInfo(screen, ctypes.byref(info))
    for y in range(max(0, info.cursor.Y - 14), info.cursor.Y + 1):
        text, n = ctypes.create_unicode_buffer(info.size.X + 1), w.DWORD()
        k.ReadConsoleOutputCharacterW(screen, text, info.size.X, w._COORD(0, y), ctypes.byref(n))
        lines.append(text.value.rstrip())
    Path(file).write_text("\n".join(lines), "utf-8")
    return 0


class Watch(threading.Thread):
    """Reads the black windows while an update runs, also the second one an update of Python opens."""
    def __init__(self, i: Install):
        super().__init__(daemon=True)
        self.i, self.go, self.seen = i, True, []
        self.start()

    def _second(self) -> str | None:
        script = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*--finish-update*' -and "
                  "$_.ExecutablePath -and $_.ExecutablePath.StartsWith($env:PRETEND) } | "
                  "Select-Object -Expand ProcessId")
        found = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True,
                               env={**os.environ, "PRETEND": str(self.i.base) + os.sep}).stdout.split()
        return found[0] if found else None

    def run(self) -> None:
        second, n = None, 0
        while self.go:
            n += 1
            if self.i.group == "python" and not second and n % 4 == 0:
                second = self._second()
            for pid in filter(None, (self.i.bat.pid, second)):
                file = self.i.base / f"window-{pid}.txt"
                subprocess.run([sys.executable, __file__, "--read-window", str(pid), str(file)], capture_output=True)
                for line in file.read_text("utf-8").splitlines() if file.exists() else []:
                    if line.strip() and line not in self.seen:
                        self.seen.append(line)
            time.sleep(0.15)

    def report(self) -> tuple[str, int]:
        """What the windows said, and how many different bars they showed."""
        self.go = False
        self.join(10)
        return "\n".join(self.seen), len([x for x in self.seen if re.match(r"  \[[#.]{40}\] +\d+%", x)])


# ---- the page ----
class Page:
    def __init__(self, i: Install, page, shots: Path | None):
        self.i, self.p, self.shots = i, page, shots

    def open(self) -> None:
        self.p.goto(f"http://localhost:{self.i.port}")

    def button(self, key: str):
        return self.p.locator(f".st-key-{key} button").first

    def shows(self, version: str, seconds: int = 150) -> None:
        self.p.locator(".st-key-version_about button", has_text=re.compile(rf"v{re.escape(version)}(?!\d)")).first.wait_for(
            timeout=seconds * 1000)

    def ask(self, version: str) -> None:
        """Settings > About, Check for updates, Install update. The question is open after this."""
        self.button("version_about").click()
        self.button("check_updates").click()
        self.p.get_by_text(f"RFP Builder {version} is available").wait_for(timeout=20000)
        self.button("install_update").click()
        self.button("install_yes").wait_for()

    def shot(self, name: str) -> None:
        if self.shots:
            self.p.screenshot(path=self.shots / f"{self.i.group}-{name}.png")

    def update(self, version: str) -> None:
        self.ask(version)
        self.button("install_yes").click()
        if self.shots:
            self.p.wait_for_timeout(1300)
            self.shot("download")
        self.p.get_by_text(f"Installing version {version}").first.wait_for(timeout=60000)
        self.i.log("installing", version)
        if self.shots:
            self.p.wait_for_timeout(2500)
            self.shot("installing")

    def quit(self, version: str, expected: str = "ConnectionResetError") -> None:
        """Before it quits: a page opened now works too, and the app reported no errors in its window. The page that
        was open during an update can look fine when a new one doesn't."""
        self.open()
        self.shows(version, 60)
        self.p.wait_for_timeout(1000)
        found = [x for x in self.i.window() if re.search(r"\w(Error|Exception)\b|Traceback|Exception in", x)
                 and not re.search(expected, x)]  # by default only what a page that closed can cause
        self.i.check(not found, "no errors in the black window" + "".join(f"\n          {x}" for x in found[:3]))
        self.button("quit").click()
        self.i.wait(False, 30)


# ---- the groups ----
def group_real(i: Install, page: Page, a) -> None:
    old = i.pretend(tool.commit_files(a.old))
    was, newer = tool.version_of(old), a.old_mark != a.mark
    i.set_up(old, a.install / "python" if newer else None)
    i.publish(i.version, i.new, full=newer)
    i.launch()
    page.open()
    page.shows(was, 60)
    page.update(i.version)
    page.shows(i.version, 300)
    i.check(i.exactly(i.new), f"{was} updates to exactly {i.version}, data unchanged")
    if newer:  # otherwise the updater leaves the folder alone
        i.check(same_python(i.root, i.python), "the python folder is the new one, exactly")
    page.quit(i.version)


def group_app(i: Install, page: Page, a) -> None:
    i.set_up(i.new)
    v1, files1 = i.later(1)
    i.publish(v1, files1)
    i.launch()
    page.open()
    page.shows(i.version, 60)

    page.ask(v1)
    page.button("install_no").click()
    page.p.locator(".st-key-update_ask").wait_for(state="detached")
    i.check(page.button("install_update").is_visible(), "Cancel goes back to About")
    page.button("install_update").click()
    page.button("install_yes").click()
    page.p.locator("[data-testid=stProgress]").first.wait_for()
    page.p.wait_for_timeout(700)
    i.check(not page.p.locator(".st-key-install_no").count(), "no Cancel button while it works")
    page.p.keyboard.press("Escape")
    page.p.wait_for_timeout(6000)  # longer than the download would take
    i.check(i.exactly(i.new) and not list(i.temp.glob("rfp-builder-old-*")) and i.bat.poll() is None,
            "closing Settings during the download: nothing installed, nothing left, the app still open")

    page.p.reload()
    page.shows(i.version, 60)
    watch = Watch(i)
    page.update(v1)
    page.shows(v1)
    said, bars = watch.report()
    i.check(all(f"Step {k} of 4" in said for k in (1, 2, 3, 4)) and bars, "the black window shows four steps and bars")
    i.check(i.exactly(files1), "a normal update is exact, data unchanged")

    v2, files2 = i.later(2, app__app_dot_py=b"def broken(:\n")
    i.publish(v2, files2)
    page.p.wait_for_timeout(1500)
    watch = Watch(i)
    page.update(v2)
    page.p.get_by_text(f"couldn't be installed, so you still have version {v1}").wait_for(timeout=150000)
    said, _ = watch.report()
    i.check("Putting the old files back" in said, "the black window shows the undo")
    i.check(i.exactly(files1), "a broken version is undone, data unchanged")
    page.quit(v1, "ConnectionResetError|SyntaxError: invalid syntax")  # the broken version's own
    time.sleep(2)

    # As after a power loss halfway through copying: the launcher puts the old files back.
    unfinished, work = i.root / "update-unfinished.txt", i.temp / "rfp-builder-old-cut"
    tool.write_files(files1, work / "old")
    unfinished.write_text(work.name)
    (work / "busy").write_bytes(b"")
    (i.root / "app" / "app.py").write_bytes(b"half")
    (i.root / "app" / "packet" / "model.py").unlink()
    (i.root / "python/Lib/site-packages/streamlit-0.dist-info").mkdir()  # as updates before v2.4.6 left them
    i.launch()
    page.open()
    page.shows(v1, 60)
    i.check(i.exactly(files1) and not unfinished.exists(), "a cut-off update is undone at the next start")
    i.check(not empty_folders(i.root / "python"), "an empty library folder is cleared at the next start")
    page.quit(v1)


def group_python(i: Install, page: Page, a) -> None:
    i.set_up(i.new)
    v3, files3 = i.later(3, app__PYTHON_dot_txt=b"9.9.9 abc\n")
    i.publish(v3, files3, full=True, newer=True)
    i.launch()
    page.open()
    page.shows(i.version, 60)
    watch = Watch(i)
    page.update(v3)
    page.shows(v3, 300)
    said, bars = watch.report()
    i.check(all(f"Step {k} of 4" in said for k in (1, 2, 4)) and bars > 10, "both black windows show steps and bars")
    i.check((i.root / NEWER).is_dir(), "a newer Python is installed")
    i.check(i.exactly(files3) and same_python(i.root, i.python, newer_library), "app and python are exact, data unchanged")
    unfinished, end = i.root / "update-unfinished.txt", time.time() + 15
    while unfinished.exists() and time.time() < end:
        time.sleep(0.1)
    i.check(not unfinished.exists(), "the update is marked as finished")
    page.quit(v3)


def run_group(a) -> int:
    from playwright.sync_api import sync_playwright
    i = Install(a, a.group)
    try:
        with sync_playwright() as pw:
            how = {"channel": a.browser} if a.browser in ("chrome", "msedge") else \
                {"executable_path": a.browser} if a.browser else {}
            browser = pw.chromium.launch(**how)
            tab = browser.new_page(viewport={"width": 1300, "height": 850},
                                   color_scheme="dark" if a.group == "python" else "light")
            {"real": group_real, "app": group_app, "python": group_python}[a.group](i, Page(i, tab, a.shots), a)
            browser.close()
    except Exception as e:  # noqa: BLE001 - also Playwright's
        i.check(False, f"stopped: {type(e).__name__}: {e}")
    finally:
        i.stop()
        i.log("FAILED: " + "; ".join(i.bad) if i.bad else "passed")
        tool.remove(i.base)
    return bool(i.bad)


def main() -> int:
    if sys.argv[1:2] == ["--read-window"]:
        return read_window(int(sys.argv[2]), sys.argv[3])
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", line_buffering=True)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=lambda x: Path(x).resolve(), required=True, help="the installed RFP Builder folder")
    ap.add_argument("--groups", default="auto", help="real, app, python, with commas between them; auto or all")
    ap.add_argument("--full", type=lambda x: Path(x).resolve(), help="the new full zip, when Python or a library changed")
    ap.add_argument("--commit", default="HEAD")
    ap.add_argument("--from", dest="old", default="", help="the tag to update from (default: the installed version)")
    ap.add_argument("--browser", default="", help='"chrome", "msedge" or the path of a browser')
    ap.add_argument("--shots", type=lambda x: Path(x).resolve(), help="save pictures of the update pages here")
    ap.add_argument("--group", choices=GROUPS, help=argparse.SUPPRESS)  # one group, in a process of its own
    a = ap.parse_args()
    try:
        a.commit = tool.git("rev-parse", "--verify", a.commit + "^{commit}").decode().strip()
        a.old = a.old or "v" + (a.install / "app" / "VERSION.txt").read_text("utf-8").split()[0]
        old, new = tool.commit_files(a.old), tool.commit_files(a.commit)
        need(tool.version_key(tool.version_of(old)) < tool.version_key(tool.version_of(new)),
             f"{tool.version_of(new)} isn't newer than {tool.version_of(old)}")
        a.old_mark, a.mark = (f["app/PYTHON.txt"].decode().strip() for f in (old, new))
        if a.group:
            return run_group(a)
        changed = set(tool.git("diff", "--name-only", a.old, a.commit).decode().splitlines())
        if a.groups == "auto":
            groups = groups_for(changed, old["app/app.py"].decode("utf-8"), new["app/app.py"].decode("utf-8"))
            if not groups:
                print(f"No update tests needed: nothing that updates use changed since {a.old}")
                return 0
        else:
            groups = list(GROUPS) if a.groups == "all" else [g.strip() for g in a.groups.split(",") if g.strip()]
        need(groups and set(groups) <= set(GROUPS), f"--groups takes {', '.join(GROUPS)}, auto or all")
        print(f"{tool.version_of(old)} to {tool.version_of(new)}: {', '.join(groups)}")
        if a.full:
            with zipfile.ZipFile(a.full) as z:
                mark = z.read("RFP Builder/app/PYTHON.txt").decode().strip()
            need(mark == a.mark, f"{a.full.name} holds Python {mark}, and this version needs {a.mark}")
        installed_mark = (a.install / "app" / "PYTHON.txt").read_text("utf-8").strip()
        need(a.full or a.mark == installed_mark or (CACHE / f"python {a.mark}.zip").exists(),
             "Python or a library changed: add --full with the new full zip")
        python_zip(a.mark, a.install / "python", a.full)
        if a.shots:
            a.shots.mkdir(parents=True, exist_ok=True)
        again = [x for x in sys.argv[1:] if not x.startswith("--groups=")]
        if "--groups" in again:
            del again[again.index("--groups"):again.index("--groups") + 2]
        running = {}
        for g in groups:  # their output is shown one after the other
            running[g] = subprocess.Popen([sys.executable, __file__, *again, "--group", g], stdout=subprocess.PIPE,
                                          stderr=subprocess.STDOUT, text=True, encoding="utf-8")
        output = {}
        readers = [threading.Thread(target=lambda g=g, p=p: output.update({g: p.communicate()[0]}))
                   for g, p in running.items()]
        for r in readers:
            r.start()
        for r in readers:
            r.join()
        for g in groups:
            print(f"\n== {g}\n{output[g].rstrip()}")
        failed = [g for g in groups if running[g].returncode]
        print(f"\nFAILED: {', '.join(failed)}. Run only this again with --groups {','.join(failed)}" if failed
              else "\nAll update checks passed")
        return bool(failed)
    except (Failed, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as e:
        print(f"FAILED: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
