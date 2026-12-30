"""Updates from Settings > About, against a pretend GitHub and a pretend install."""
import hashlib
import io
import json
import signal
import socket
import stat
import urllib.error
import zipfile
from pathlib import Path

import pytest

import updates

# Stands in for run.py: answers as the app does until it has been asked twice, then stops.
RUN = """
import http.server, os, sys
if "--check" in sys.argv: sys.exit(CHECK)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
    def log_message(self, *a): pass
s = http.server.HTTPServer(("127.0.0.1", int(os.environ["STREAMLIT_SERVER_PORT"])), H)
s.timeout = 3
s.handle_request(); s.handle_request()
"""


def files(version, check=0, python="3.13.1 aaa"):
    return {"app/VERSION.txt": f"{version}\n2027-01-01\n", "app/PYTHON.txt": python + "\n", "app/app.py": version,
            "app/run.py": RUN.replace("CHECK", str(check)), "CHANGELOG.md": version, "README.md": version,
            updates.LAUNCHER: version}


def write(folder, content):
    for name, text in content.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(text.encode())


def read(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes().decode() for p in folder.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts}


def zipped(content, top=""):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        for name, text in content.items():
            z.writestr(top + name, text)
    return raw.getvalue()


@pytest.fixture
def root(tmp_path, monkeypatch):
    """A pretend install of 1.0.0, started by run.py, with its own temporary folder."""
    folder = tmp_path / "RFP Builder"
    write(folder, {**files("1.0.0"), "app/gone/x.py": "x", "data/library.yaml": "a: 1", "python/lib.py": "old"})
    (tmp_path / "temp").mkdir()
    monkeypatch.setattr(updates, "_temp", lambda: tmp_path / "temp")
    monkeypatch.setattr(updates, "START_SECONDS", 20)
    monkeypatch.setenv(updates.HANDOFF, str(tmp_path / "handoff.txt"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        monkeypatch.setenv("STREAMLIT_SERVER_PORT", str(s.getsockname()[1]))
    before = signal.getsignal(signal.SIGINT)
    yield folder
    signal.signal(signal.SIGINT, before)


@pytest.fixture
def github(monkeypatch):
    """add(version, {kind: zip bytes}) publishes a release on the pretend GitHub."""
    releases, pages = [], {}

    def add(version, zips, **more):
        assets = []
        for kind, raw in zips.items():
            name = updates.zip_name(version, kind)
            pages[updates.DOWNLOAD % (updates.PROJECT, version, name)] = raw
            assets.append({"name": name, "size": len(raw), "digest": "sha256:" + hashlib.sha256(raw).hexdigest()})
        releases.append({"tag_name": "v" + version, "assets": assets, "published_at": "2027-01-02T03:04:05Z",
                         "body": f"- **New:** in {version}\n\nFor GitHub only", **more})

    def fetch(url, headers, limit, seconds, told=lambda size: None):
        assert "1.0.0" not in str(headers)  # the version in use isn't sent
        if url == updates.RECENT:
            return json.dumps(releases).encode()
        return pages[url]
    monkeypatch.setattr(updates.winhttp, "fetch", fetch)
    add.pages = pages
    return add


def test_check_lists_every_newer_version(root, github):
    for v in ("1.0.0", "1.2.0", "1.10.0"):
        github(v, {"app.only": b"x"})
    github("2.0.0", {}, prerelease=True)
    new = updates.check(root, "1.0.0")
    assert (new["newest"], new["newer"], new["versions"], new["can_install"]) == ("1.10.0", True, 2, True)
    assert new["notes"].index("in 1.10.0") < new["notes"].index("in 1.2.0") and "GitHub only" not in new["notes"]
    assert not updates.check(root, "1.10.0")["newer"]
    (root / ".git").mkdir()
    assert not updates.check(root, "1.0.0")["can_install"]


def test_no_answer_is_explained(root, monkeypatch):
    def fetch(*a):
        raise urllib.error.URLError("no internet")
    monkeypatch.setattr(updates.winhttp, "fetch", fetch)
    with pytest.raises(updates.UpdateError, match="no internet"):
        updates.check(root, "1.0.0")
    monkeypatch.setattr(updates.winhttp, "fetch", lambda *a: b"<html>")
    with pytest.raises(updates.UpdateError, match="couldn't be read"):
        updates.check(root, "1.0.0")


def test_update_replaces_the_program_and_keeps_the_data(root, github):
    github("1.1.0", {"app.only": zipped(files("1.1.0"))})
    work = updates.download(root, "1.0.0", "1.1.0")
    updates.hand_over(work)
    assert (root.parent / "handoff.txt").read_text() == str(work)
    assert updates.install(root, work) == 0
    assert read(root) == {**files("1.1.0"), "data/library.yaml": "a: 1", "python/lib.py": "old"}
    assert not work.exists()


@pytest.mark.parametrize("check", [3, 0])
def test_a_version_that_does_not_start_is_undone(root, github, check):
    before = read(root)
    new = files("1.1.0", check=check)
    new["app/extra.py"] = "x"
    if not check:
        new["app/run.py"] = "import sys; sys.exit('--check' not in sys.argv)"  # loads, but stops at once
    github("1.1.0", {"app.only": zipped(new)})
    updates.install(root, updates.download(root, "1.0.0", "1.1.0"))
    assert read(root) == before


def test_a_newer_python_comes_from_the_full_zip(root, github):
    new = files("1.1.0", python="3.13.2 bbb")
    github("1.1.0", {"app.only": zipped(new)})
    with pytest.raises(updates.UpdateError, match="newer Python"):
        updates.download(root, "1.0.0", "1.1.0")
    github("1.0.5", {"full": zipped({**files("1.0.5", python="3.13.2 bbb"), "python/python.exe": "new"}, updates.TOP)})
    got = read(updates.download(root, "1.0.0", "1.1.0") / "new")
    assert got == {**new, "python/python.exe": "new"}


def test_no_empty_folders_are_left(root, github):
    """Python takes an empty library-version.dist-info folder for the library."""
    lib = "python/Lib/site-packages/"
    write(root, {lib + "a-1.dist-info/METADATA": "1", lib + "a-1.dist-info/licenses/x": "x", lib + "b/__init__.py": ""})
    work = root.parent / "work"
    write(work / "new", {**files("1.1.0"), lib + "a-2.dist-info/METADATA": "2"})
    updates._put(work / "new", root)
    assert not [p for ours in updates.OURS for p in (root / ours).rglob("*") if p.is_dir() and not any(p.iterdir())]

    site = root / lib  # left by an earlier version's update
    (site / "a-1.dist-info" / "licenses").mkdir(parents=True)
    (site / "a-1.dist-info").chmod(stat.S_IREAD)
    write(root, {lib + "c-1.dist-info/keep": "not empty"})
    updates.clean_python(root)
    assert sorted(p.name for p in site.iterdir()) == ["a-2.dist-info", "c-1.dist-info"]


def test_progress_is_told(root, github, monkeypatch, capsys):
    new = files("1.1.0", python="3.13.2 bbb")
    full = zipped({**new, "python/python.exe": "3" * 2_000_000}, updates.TOP)
    github("1.1.0", {"app.only": zipped(new), "full": full})
    plain = updates.winhttp.fetch

    def fetch(url, headers, limit, seconds, told=lambda size: None):
        raw = plain(url, headers, limit, seconds)
        told(len(raw) // 2)
        told(len(raw))
        return raw
    monkeypatch.setattr(updates.winhttp, "fetch", fetch)
    said = []
    work = updates.download(root, "1.0.0", "1.1.0", lambda *a: said.append(a))
    assert [t for t, _ in said if "with a newer" in t] == [
        f"Downloading version 1.1.0 with a newer Python: {n} of 2 MB ({p}%)" for n, p in ((0, 0), (1, 49), (2, 100))]
    assert said[0][1] == 0 and "Downloading version 1.1.0: 0 of" in said[0][0]
    assert said[-1] == ("Preparing the update: 100%", 1) and all(0 <= share <= 1 for _, share in said)

    def cancel(text, share):
        if text.startswith("Preparing"):
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        updates.download(root, "1.0.0", "1.1.0", cancel)
    assert list((root.parent / "temp").iterdir()) == [work]  # what the stopped one unpacked is gone

    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    updates._put(work / "new", root, text="Copying")
    out = capsys.readouterr().out
    assert out.startswith("Copying\n\r  [") and out.endswith("] 100%\n") and out.count("100%") == 1
    monkeypatch.setattr("sys.stdout", None)  # a window that can't be written to doesn't stop an update
    updates._put(work / "new", root, text="Copying")


def test_changed_downloads_are_refused(root, github):
    github("1.1.0", {"app.only": zipped(files("1.1.0"))})
    for url in github.pages:
        github.pages[url] = zipped(files("1.1.0", check=1))
    with pytest.raises(updates.UpdateError, match="changed on the way"):
        updates.download(root, "1.0.0", "1.1.0")
    with pytest.raises(updates.UpdateError, match="has changed"):
        updates.download(root, "1.0.0", "1.0.9")


@pytest.mark.parametrize("name", ["data/library.yaml", "backups/x.zip", "../x.txt", "app/../../x", "APP/app.py", "x.txt",
                                  "app/con.txt", "app/a:b"])
def test_zips_with_other_files_are_refused(name):
    with pytest.raises(updates.UpdateError):
        updates.entries_of(zipped({**files("1.1.0"), name: "x"}), "")


def test_backups_before_updates(root):
    folder = root / "backups"
    for i in range(7):
        (root / "data" / "library.yaml").write_text(f"a: {i}")
        updates.back_up(root, "1.1.0")
        updates.back_up(root, "1.1.0")  # the same data: no second one
    assert len(updates.data_backups(folder)) == updates.KEEP_BACKUPS and not list(folder.glob("*.part"))
    assert updates._zip_tree(updates.data_backups(folder)[0]) == updates._tree(root / "data")


def test_old_temporary_folders_are_deleted(root):
    temp = updates._temp()
    for name, done in (("a", True), ("b", False)):
        write(temp / (updates.OLD + name), {"old/app/app.py": "x", **({"done": ""} if done else {})})
    updates.clean()
    assert [p.name for p in Path(temp).iterdir()] == [updates.OLD + "b"]
