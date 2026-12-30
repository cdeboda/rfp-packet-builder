"""Test, package and install a release on Windows. Standard library only; needs git, gh and Python 3.14
(the portable one from NuGet, like the one in python\\, is enough; it adds nothing to Windows).

    python build/install.py setup                      make the test folder (once, or when a library changes)
    python build/install.py test                       unit tests and ruff on this checkout
    python build/install.py start-check --install DIR  start this commit's app on a copy of the data
    python build/install.py zips        --install DIR  make and check the app-only zip
    python build/install.py install     --install DIR  back up the data, install, check, undo if anything fails

DIR is the installed "RFP Builder" folder. Files always come from a commit (--commit, default HEAD), never from the
working folder. Merging, tagging and publishing are done by hand:
  test, start-check and zips, then merge, tag and publish, then install.
When Python or its libraries change, build the full zip with make_python.py and make_zips.py instead; install stops
in that case, because it doesn't replace python\\.

The data is a folder of files. It is only ever read here: checks run on a temporary copy, and the backup is a zip in
backups\\, skipped when nothing changed since the newest one. The private word list for the privacy check is
data\\private-words.txt (or --words FILE); the names in your projects are added to it each time.
The test folder is Claude\\rfp-builder-build in the user's home folder: the test tools, the zips, and tmp\\ for the
temporary copies, which are deleted at the end of each run.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOME = Path.home() / "Claude" / "rfp-builder-build"
ZIPS = HOME / "zips"
VENV_PYTHON = HOME / "venv" / "Scripts" / "python.exe"
LAUNCHER = "RFP Builder.bat"
TOP_FILES = ["CHANGELOG.md", "README.md", LAUNCHER]
PYTHON_FILES = {"build/constraints.txt", "build/make_python.py", "build/python-version.txt", "build/requirements.txt"}
WORDS_FILE = "private-words.txt"
APP_PORT = 8501
KEEP_BACKUPS = 5


class Failed(Exception):
    pass


def need(ok, message: str) -> None:
    if not ok:
        raise Failed(message)


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, check=True).stdout


# ---- what's in the commit ----
def commit_files(commit: str, *paths: str) -> dict[str, bytes]:
    """The app and the top-level files of a commit (or other `paths`): {path: exact content}."""
    names = git("ls-tree", "-r", "-z", "--name-only", commit, "--", *(paths or ("app", *TOP_FILES))).decode().split("\0")
    return {n: git("cat-file", "blob", f"{commit}:{n}") for n in names if n}


def version_of(files: dict[str, bytes]) -> str:
    return files["app/VERSION.txt"].decode().split()[0]


def version_key(version: str) -> tuple:
    return tuple(int(x) for x in version.split("."))


def last_tag(commit: str, version: str) -> str:
    """The newest version tag before `version` that the commit contains."""
    tags = [t[1:] for t in git("tag", "--merged", commit).decode().split() if re.fullmatch(r"v\d+\.\d+\.\d+", t)]
    older = [t for t in tags if version_key(t) < version_key(version)]
    need(older, f"No release tag older than {version} found (run git fetch --tags)")
    return "v" + max(older, key=version_key)


def python_mark(files: dict[str, bytes]) -> str:
    """What app\\PYTHON.txt must say: Python's version, and a hash that changes when python\\ has to be rebuilt. The
    app's updater compares it to see whether an update also needs the new python folder from the full zip."""
    text = b"".join(files[n].replace(b"\r\n", b"\n") for n in sorted(PYTHON_FILES))
    return f"{files['build/python-version.txt'].decode().strip()} {hashlib.sha256(text).hexdigest()[:12]}"


def app_zip(version: str) -> Path:
    return ZIPS / f"RFP Builder v{version} (app only).zip"  # the name make_zips.py gives it


# ---- folders of files ----
def temp_folder(prefix: str) -> str:
    (HOME / "tmp").mkdir(parents=True, exist_ok=True)
    return tempfile.mkdtemp(prefix=prefix, dir=HOME / "tmp")


def writable(path: Path) -> None:
    """OneDrive marks folders and files read-only, which stops Windows from replacing or deleting them."""
    if path.exists():
        path.chmod(stat.S_IWRITE | stat.S_IREAD)


def remove(folder: Path) -> None:
    def retry(func, path, _error):
        try:
            writable(Path(path))
            func(path)
        except OSError:
            pass  # tried again below
    for _ in range(10):  # Windows can hold files for a moment after a program stops
        shutil.rmtree(folder, onexc=retry)
        if not folder.exists():
            return
        time.sleep(0.5)
    raise Failed(f"Couldn't delete the temporary folder {folder}: delete it by hand")


def write_files(files: dict[str, bytes], folder: Path) -> None:
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        writable(path)
        path.write_bytes(content)


def folder_hashes(folder: Path) -> dict[str, str]:
    """{path inside the folder: sha256} for every file."""
    found = {}
    for p in folder.rglob("*"):
        if p.is_file():
            with open(p, "rb") as f:
                found[p.relative_to(folder).as_posix()] = hashlib.file_digest(f, "sha256").hexdigest()
    return found


def zip_hashes(path: Path) -> dict[str, str]:
    """The same for a data backup. Older backups hold the data folder itself, newer ones only its contents."""
    with zipfile.ZipFile(path) as z:
        files = {i.filename.replace("\\", "/"): i for i in z.infolist() if not i.is_dir()}
        inside = "data/" if files and all(n.startswith("data/") for n in files) else ""
        return {n.removeprefix(inside): hashlib.sha256(z.read(i)).hexdigest() for n, i in files.items()}


# ---- the data backup ----
def data_backups(backups: Path) -> list[Path]:
    """Newest first. Anything else in backups\\ is left alone."""
    return sorted(backups.glob("data before v*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)


def back_up(install: Path, version: str, now: dict[str, str]) -> None:
    """Zip data\\ into backups\\ and check the zip, unless the newest backup already holds exactly this data."""
    backups = install / "backups"
    backups.mkdir(exist_ok=True)
    for newest in data_backups(backups)[:1]:
        try:
            same = zip_hashes(newest) == now
        except (OSError, zipfile.BadZipFile):
            same = False  # damaged: make a new one
        if same:
            print(f"Backup: not needed, the data matches {newest.name}")
            return
    name = f"data before v{version} {dt.date.today()}"
    path, n = backups / f"{name}.zip", 1
    while path.exists():  # an earlier try today: keep that one too
        n += 1
        path = backups / f"{name} ({n}).zip"
    part = path.with_suffix(".part")  # never leave a half-made backup under a real name
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
            for file in sorted(now):
                z.write(install / "data" / file, file)
        need(zip_hashes(part) == now, "The data backup doesn't match the data. Nothing was replaced")
        part.rename(path)
    finally:
        part.unlink(missing_ok=True)
    print(f"Backup: {path.name} ({len(now)} files, checked)")


def prune_backups(backups: Path) -> None:
    for p in data_backups(backups)[KEEP_BACKUPS:]:
        writable(p)
        p.unlink()
        print(f"Deleted the old backup {p.name}")


# ---- the start check ----
# Runs app.py as a page would and opens every project. Prints errors, button labels and the data folder it used.
RUN_ONCE = """
import json, sys
from streamlit.testing.v1 import AppTest
at = AppTest.from_file(sys.argv[1], default_timeout=60).run()
errors = [e.message for e in at.exception]
labels = [b.label for b in at.button]
box = [s for s in at.selectbox if s.label == "Open a project"]
projects = json.loads(sys.argv[2])
for p in projects if box and not errors else []:
    [s for s in at.selectbox if s.label == "Open a project"][0].select(p).run()
    errors += [f"{p}: {e.message}" for e in at.exception]
print("RESULT" + json.dumps({"errors": errors, "labels": labels, "picker": bool(box),
                             "root": at.session_state["root_input"] if "root_input" in at.session_state else ""}))
"""


def project_folders(data: Path) -> list[Path]:
    """Every project: a folder with a project.yaml, except templates and the projects' own backups."""
    return sorted(p.parent for p in data.rglob("project.yaml")
                  if not {"Templates", "backups"} & set(p.relative_to(data).parts))


def use_own_data(data: Path) -> None:
    """Point a copy at itself: its settings can name another data folder in full, which must not be touched."""
    path = data / "settings.json"
    try:
        settings = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        settings = {}
    writable(path)
    path.write_text(json.dumps({**settings, "root": "data"}, indent=2), "utf-8")


def app_env(home: Path) -> dict[str, str]:
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "PYTHONUTF8": "1",
           "HOME": str(home), "USERPROFILE": str(home)}  # so no settings are read from the user folder
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    return env


def start_server(python: Path, app: Path, env: dict[str, str], log) -> tuple[subprocess.Popen, int]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    return subprocess.Popen([str(python), "-m", "streamlit", "run", "app.py", "--server.port", str(port)], cwd=app,
                            env=env, stdout=log, stderr=subprocess.STDOUT), port


def healthy(server: subprocess.Popen, port: int) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    end = time.time() + 60
    while time.time() < end and server.poll() is None:
        try:
            if opener.open(f"http://127.0.0.1:{port}/_stcore/health", timeout=3).read() == b"ok":
                return True
        except OSError:
            pass
        time.sleep(0.3)
    return False


def start_check(files: dict[str, bytes], install: Path) -> None:
    """Start these files in a temporary builder folder with a copy of the data and the installed Python."""
    version = version_of(files)
    python = install / "python" / "python.exe"
    stage = Path(temp_folder("rfp-check-")).resolve()
    try:
        write_files(files, stage)
        shutil.copytree(install / "data", stage / "data", copy_function=shutil.copyfile)
        use_own_data(stage / "data")
        (stage / "home").mkdir()
        env, app = app_env(stage / "home"), stage / "app"
        log = stage / "server.log"
        projects = [str(p) for p in project_folders(stage / "data")]
        with open(log, "wb") as out:
            server, port = start_server(python, app, env, out)
            try:
                need(healthy(server, port), "The app didn't start:\n" + log.read_text("utf-8", "replace"))
                r = subprocess.run([str(python), "-c", RUN_ONCE, str(app / "app.py"), json.dumps(projects)], cwd=app,
                                   env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   timeout=180)
            finally:
                server.kill()  # only the one started here
                server.wait()
        found = re.search(r"^RESULT(.*)$", r.stdout, re.M)
        need(found, "app.py didn't finish:\n" + r.stderr[-2000:])
        page = json.loads(found[1])
        need(not page["errors"], f"The app shows errors: {page['errors']}")
        need(Path(page["root"]).resolve() == stage / "data", "The start check didn't use the copy of the data")
        need(page["picker"] or not projects, "The app doesn't list the projects")
        need(f"RFP Builder v{version}" in page["labels"], f"The app doesn't show version {version}")
        text = log.read_text("utf-8", "replace")
        need("Traceback" not in text, "Errors in the app's log:\n" + text)
    finally:
        remove(stage)
    print(f"Start check: healthy, no errors, shows {version}, opened {len(projects)} project(s) in a copy of the data")


# ---- the private words and the zip ----
# Needs PyYAML, so it runs with the installed Python. Prints the names in the data as JSON.
FIND_WORDS = """
import json, pathlib, sys, yaml
data, words = pathlib.Path(sys.argv[1]), set()
def read(p):
    try: return yaml.safe_load(p.read_text("utf-8")) or {}
    except (OSError, yaml.YAMLError): return {}
def person(c):
    words.update(str((c or {}).get(k) or "") for k in ("name", "email", "phone"))
library = read(data / "library.yaml")
person(library.get("contact"))
words.add(str((library.get("project") or {}).get("org") or ""))
for b in (library.get("picklists") or {}).get("buildings") or []:
    words.add(str(b.get("name") or "") if isinstance(b, dict) else str(b))
for folder in json.loads(sys.argv[2]):
    project = read(pathlib.Path(folder) / "project.yaml")
    person(project.get("contact"))
    p = project.get("project") or {}
    words.update([str(p.get("org") or ""), str(p.get("title") or ""), pathlib.Path(folder).name])
print(json.dumps(sorted(words)))
"""


def private_words(install: Path, words_file: Path) -> list[str]:
    """The private word list plus the names in the data now and this PC's names (looked up, never stored here)."""
    need(words_file.exists(), f"No private word list at {words_file}. Make one: a plain text file, one word or name "
                              "per line (your organization, people, clients). Keep it out of the repo")
    listed = [w.strip() for w in words_file.read_text("utf-8-sig").splitlines()]
    listed = [w for w in listed if w and not w.startswith("#")]
    need(listed, f"{words_file} is empty")
    projects = [str(p) for p in project_folders(install / "data")]
    out = subprocess.run([str(install / "python" / "python.exe"), "-B", "-X", "utf8", "-c", FIND_WORDS,
                          str(install / "data"), json.dumps(projects)], capture_output=True, check=True).stdout
    found = [w.strip() for w in json.loads(out)] + [os.environ.get("USERNAME", ""), os.environ.get("COMPUTERNAME", "")]
    return sorted({*listed, *(w for w in found if len(w) > 2 and "\n" not in w)})


def cmd_zips(a) -> None:
    files = commit_files(a.commit)
    version = version_of(files)
    tag = last_tag(a.commit, version)
    changed = set(git("diff", "--name-only", tag, a.commit).decode().splitlines())
    rebuild = PYTHON_FILES & changed
    need(not rebuild, f"{', '.join(sorted(rebuild))} changed since {tag}: build the full zip with make_python.py and "
                      "make_zips.py")
    mark = python_mark(commit_files(a.commit, *PYTHON_FILES))
    need(files["app/PYTHON.txt"].decode().strip() == mark, f"app/PYTHON.txt must say: {mark}")
    words = private_words(a.install, a.words or a.install / "data" / WORDS_FILE)
    ZIPS.mkdir(parents=True, exist_ok=True)
    stage = Path(temp_folder("rfp-zips-"))
    try:
        repo = commit_files(a.commit, ".")
        write_files(repo, stage / "repo")  # exactly the commit, whatever is in the working folder
        (stage / "words.txt").write_text("\n".join(words), "utf-8")
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "PRIVACY_WORDS": str(stage / "words.txt")}
        subprocess.run([sys.executable, str(stage / "repo" / "build" / "make_zips.py"), "--app-only", "--out",
                        str(stage / "out")], env=env, check=True)
        subprocess.run([sys.executable, str(stage / "repo" / "build" / "privacy_scan.py"), str(stage / "repo")],
                       env=env, check=True)
        made = stage / "out" / app_zip(version).name
        check_zip(made, files)
        shutil.copyfile(made, app_zip(version))
    finally:
        remove(stage)
    path = app_zip(version)
    print(f"Zip for {version} ({a.commit}) checked against the commit; no personal data ({len(words)} private words)")
    print(f"{path}  {path.stat().st_size:,} bytes  sha256 {hashlib.sha256(path.read_bytes()).hexdigest()}")


def check_zip(path: Path, files: dict[str, bytes]) -> None:
    """The zip holds exactly the commit's app, changelog, readme and launcher."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        inside = {n: z.read(n) for n in names}
    need(len(inside) == len(names), f"{path.name} has a file twice")
    need(inside == files, f"{path.name} doesn't match the commit")


# ---- install ----
def running(install: Path) -> bool:
    """Is the app open: its port answers, or a program from its folder is running."""
    with socket.socket() as s:
        s.settimeout(1)
        if s.connect_ex(("127.0.0.1", APP_PORT)) == 0:
            return True
    script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; (Get-CimInstance Win32_Process).ExecutablePath"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, check=True).stdout
    folder = str(install).lower() + "\\"
    return any(p.strip().lower().startswith(folder) for p in out.decode("utf-8", "replace").splitlines())


def installed(install: Path) -> dict[str, bytes]:
    paths = [p for p in (install / "app").rglob("*") if p.is_file()] + [install / n for n in TOP_FILES]
    return {p.relative_to(install).as_posix(): p.read_bytes() for p in paths if p.exists()}


def put(files: dict[str, bytes], install: Path) -> None:
    """Make app\\ and the top-level files exactly `files`. Every file is written, whatever its date and size."""
    for n in installed(install):
        if n not in files:
            writable(install / n)
            (install / n).unlink()
    write_files(files, install)
    for folder in sorted((p for p in (install / "app").rglob("*") if p.is_dir()), reverse=True):
        if not any(folder.iterdir()):
            writable(folder)
            folder.rmdir()
    need(installed(install) == files, "The installed files don't match")


def cmd_install(a) -> None:
    install = a.install
    files = commit_files(a.commit)
    version = version_of(files)
    need(app_zip(version).exists(), f"{app_zip(version)} is missing: run zips first")
    check_zip(app_zip(version), files)
    old = installed(install)
    need("app/VERSION.txt" in old, f"{install} has no app\\VERSION.txt")
    was = version_of(old)
    need(version_key(was) <= version_key(version), f"{was} is installed, which is newer than {version}")
    if was != version:  # python\ isn't replaced here, so it must be the same since the installed version
        need(git("tag", "-l", "v" + was).strip(), f"No tag v{was} for the installed version (run git fetch --tags)")
        rebuild = PYTHON_FILES & set(git("diff", "--name-only", "v" + was, a.commit).decode().splitlines())
        need(not rebuild, f"{', '.join(sorted(rebuild))} changed since {was}: this update needs the full zip")
    need(not running(install), "RFP Builder is running. Ask for it to be closed; nothing was changed")

    before = folder_hashes(install / "data")
    back_up(install, version, before)
    start_check(files, install)  # nothing is replaced yet, so nothing to undo
    safe = Path(temp_folder("rfp-old-app-"))  # on disk too, in case this is interrupted
    write_files(old, safe)
    try:
        need(not running(install), "RFP Builder was opened. Nothing was replaced")
        put(files, install)
        print(f"Installed {len(files)} files, all identical to the commit")
        start_check(installed(install), install)
        need(installed(install) == files, "The start check changed the installed files")
        after = folder_hashes(install / "data")
        need(after == before, "The data changed during the install: "
             + ", ".join(sorted(n for n in {*before, *after} if before.get(n) != after.get(n))[:10]))
    except BaseException:
        print("Failed: putting the old version back", file=sys.stderr)
        try:
            put(old, install)
        except BaseException:
            print(f"COULDN'T PUT IT BACK. The old files are in {safe}", file=sys.stderr)
            raise
        remove(safe)
        print(f"The old version ({was}) is back", file=sys.stderr)
        raise
    remove(safe)
    prune_backups(install / "backups")
    for p in ZIPS.glob("*.zip"):  # published by now: keep only this one
        if p != app_zip(version):
            p.unlink()
    print(f"{version} is installed; all {len(before)} data files are unchanged")


# ---- the other commands ----
def cmd_start_check(a) -> None:
    start_check(commit_files(a.commit), a.install)


def cmd_setup(a) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    if not VENV_PYTHON.exists():
        subprocess.run([sys.executable, "-m", "venv", str(HOME / "venv")], check=True)
    subprocess.run([str(VENV_PYTHON), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                    "-r", str(REPO / "build" / "requirements.txt"),  # the exact libraries the app ships with
                    "-c", str(REPO / "build" / "constraints.txt"),
                    "pytest", "pytest-xdist", "ruff", "playwright"], check=True)
    print(f"Test folder ready: {HOME}")


def cmd_test(a) -> None:
    need(VENV_PYTHON.exists(), "Run setup first")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    tests = subprocess.run([str(VENV_PYTHON), "-m", "pytest", "tests", "-q", "-n", "6", "-p", "no:cacheprovider",
                            "-W", "ignore"], cwd=REPO, env=env).returncode
    lint = subprocess.run([str(VENV_PYTHON), "-m", "ruff", "check", "--no-cache", "--select", "E9,F", "app", "build",
                           "tests"], cwd=REPO, env=env).returncode
    need(tests == 0 and lint == 0, "Unit tests failed" if tests else "ruff found problems")
    print("Unit tests and ruff passed")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, run in (("setup", cmd_setup), ("test", cmd_test), ("start-check", cmd_start_check), ("zips", cmd_zips),
                      ("install", cmd_install)):
        p = commands.add_parser(name)
        p.set_defaults(run=run)
        if name not in ("setup", "test"):
            p.add_argument("--install", type=lambda x: Path(x).resolve(), required=True,
                           help="the installed RFP Builder folder")
            p.add_argument("--commit", default="HEAD")
        if name == "zips":
            p.add_argument("--words", type=Path, help=f"the private word list (default: data\\{WORDS_FILE} in DIR)")
    a = parser.parse_args()
    try:
        if "install" in a:
            need((a.install / "data").is_dir() and (a.install / "python" / "python.exe").exists(),
                 f"{a.install} isn't an installed RFP Builder with data")
        if "commit" in a:  # a tag or branch works too
            a.commit = git("rev-parse", "--verify", a.commit + "^{commit}").decode().strip()
        a.run(a)
    except (Failed, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as e:
        detail = getattr(e, "stderr", None)
        print(f"FAILED: {e}" + (f"\n{detail.decode('utf-8', 'replace')}" if isinstance(detail, bytes) else ""),
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
