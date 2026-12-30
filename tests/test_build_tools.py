"""The build tools: the private word check, and how install.py treats the data, the backups and a failed update."""
import argparse
import json
import os
import stat
import subprocess
import sys
import zipfile

import pytest
from conftest import REPO

sys.path.insert(0, str(REPO / "build"))
import install as tool  # noqa: E402
import privacy_scan  # noqa: E402

OLD = {"app/VERSION.txt": b"1.0.0\n", "app/app.py": b"old", "app/gone/x.py": b"x", "CHANGELOG.md": b"old",
       "README.md": b"old", "RFP Builder.bat": b"old\r\n"}
NEW = {"app/VERSION.txt": b"1.0.1\n", "app/app.py": b"new", "CHANGELOG.md": b"new", "README.md": b"old",
       "RFP Builder.bat": b"old\r\n"}


@pytest.fixture
def pretend(tmp_path, monkeypatch):
    """A pretend install of 1.0.0 with two data files, and a zip of 1.0.1 ready to install."""
    folder = tmp_path / "RFP Builder"
    tool.write_files(OLD, folder)
    tool.write_files({"data/library.yaml": b"a: 1\n", "data/FY28/Example/project.yaml": b"b: 2\n"}, folder)
    monkeypatch.setattr(tool, "HOME", tmp_path / "build")
    monkeypatch.setattr(tool, "ZIPS", tmp_path / "zips")
    tool.ZIPS.mkdir()
    with zipfile.ZipFile(tool.app_zip("1.0.1"), "w") as z:
        for n, c in NEW.items():
            z.writestr(n, c)
    monkeypatch.setattr(tool, "commit_files", lambda commit: dict(NEW))
    monkeypatch.setattr(tool, "git", lambda *a: b"app/app.py\n")
    monkeypatch.setattr(tool, "running", lambda folder: False)
    monkeypatch.setattr(tool, "start_check", lambda files, folder: None)
    return folder


def test_python_mark_is_current():
    """app/PYTHON.txt tells the updater when an update also needs a new python folder."""
    mark = tool.python_mark({n: (REPO / n).read_bytes() for n in tool.PYTHON_FILES})
    assert (REPO / "app" / "PYTHON.txt").read_text().strip() == mark


def run_install(folder):
    tool.cmd_install(argparse.Namespace(install=folder, commit="HEAD"))


def test_install_replaces_the_app_and_keeps_the_data(pretend):
    data = tool.folder_hashes(pretend / "data")
    (pretend / "app" / "app.py").chmod(stat.S_IREAD)  # as OneDrive does
    run_install(pretend)
    assert tool.installed(pretend) == NEW and not (pretend / "app" / "gone").exists()
    assert tool.folder_hashes(pretend / "data") == data
    backup, = tool.data_backups(pretend / "backups")
    assert tool.zip_hashes(backup) == data


@pytest.mark.parametrize("fails_at", [1, 2])  # before and after the files are replaced
def test_failed_check_puts_the_old_version_back(pretend, monkeypatch, fails_at):
    calls = []

    def check(files, folder):
        calls.append(tool.installed(folder)["app/app.py"])
        tool.need(len(calls) < fails_at, "broken")
    monkeypatch.setattr(tool, "start_check", check)
    with pytest.raises(tool.Failed, match="broken"):
        run_install(pretend)
    assert calls == [b"old", b"new"][:fails_at]
    assert tool.installed(pretend) == OLD


def test_changed_data_puts_the_old_version_back_and_is_left_alone(pretend, monkeypatch):
    monkeypatch.setattr(tool, "start_check", lambda files, folder: (folder / "data" / "new.txt").write_text("mine"))
    with pytest.raises(tool.Failed, match="new.txt"):
        run_install(pretend)
    assert tool.installed(pretend) == OLD and (pretend / "data" / "new.txt").read_text() == "mine"


def test_nothing_changes_while_the_app_is_open(pretend, monkeypatch):
    monkeypatch.setattr(tool, "running", lambda folder: True)
    with pytest.raises(tool.Failed, match="is running"):
        run_install(pretend)
    assert tool.installed(pretend) == OLD and not (pretend / "backups").exists()


@pytest.mark.parametrize("version, message", [("1.0.2", "newer"), ("1.0.0", "full zip")])
def test_wrong_updates_are_refused(pretend, monkeypatch, version, message):
    (pretend / "app" / "VERSION.txt").write_text(version)
    monkeypatch.setattr(tool, "git", lambda *a: b"build/constraints.txt\n")  # a library changed
    with pytest.raises(tool.Failed, match=message):
        run_install(pretend)
    assert (pretend / "app" / "app.py").read_bytes() == b"old"


def test_backup_is_skipped_only_when_the_data_is_the_same(pretend):
    data, backups = pretend / "data", pretend / "backups"
    backups.mkdir()
    with zipfile.ZipFile(backups / "data before v0.9.0 2026-01-01.zip", "w") as z:  # an older backup, with data\ inside
        for p in data.rglob("*"):
            if p.is_file():
                z.write(p, "data/" + p.relative_to(data).as_posix())
    tool.back_up(pretend, "1.0.1", tool.folder_hashes(data))
    assert len(tool.data_backups(backups)) == 1
    (data / "library.yaml").write_text("a: 2\n")
    tool.back_up(pretend, "1.0.1", tool.folder_hashes(data))
    assert len(tool.data_backups(backups)) == 2
    (data / "library.yaml").write_text("a: 3\n")
    tool.back_up(pretend, "1.0.1", tool.folder_hashes(data))  # the same day and version: both are kept
    assert len(tool.data_backups(backups)) == 3 and not list(backups.glob("*.part"))


def test_only_the_oldest_data_backups_are_deleted(tmp_path):
    for i in range(8):
        p = tmp_path / f"data before v1.0.{i} 2026-01-01.zip"
        p.write_bytes(b"")
        os.utime(p, (i, i))
    (tmp_path / "old install.zip").write_bytes(b"")
    tool.prune_backups(tmp_path)
    assert sorted(p.name[13:18] for p in tool.data_backups(tmp_path)) == [f"1.0.{i}" for i in range(3, 8)]
    assert (tmp_path / "old install.zip").exists()


def test_a_copy_of_the_data_never_points_at_the_real_data(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"root": "D:\\Real data", "font_size": "Small"}))
    tool.use_own_data(tmp_path)
    assert json.loads((tmp_path / "settings.json").read_text()) == {"root": "data", "font_size": "Small"}


def scan(tmp_path, text, words):
    (tmp_path / "repo").mkdir(exist_ok=True)
    (tmp_path / "repo" / "a.md").write_text(text)
    if words is not None:
        (tmp_path / "words.txt").write_text(words, "utf-8-sig")  # as Notepad can save it
    return subprocess.run([sys.executable, str(REPO / "build" / "privacy_scan.py"), str(tmp_path / "repo"), "--words",
                           str(tmp_path / "words.txt")], capture_output=True, text=True)


def test_private_words(tmp_path):
    words = "Example College\n# a note\nLee\n"
    assert scan(tmp_path, "for example college", words).returncode == 1
    assert scan(tmp_path, "ask Lee.", words).returncode == 1
    assert scan(tmp_path, "asleep, a note", words).returncode == 0  # a short word inside another one


def test_a_missing_word_list_fails(tmp_path):
    r = scan(tmp_path, "nothing", None)
    assert r.returncode == 1 and "no private word list" in r.stdout


def test_scan_finds_words_in_file_names(tmp_path):
    (tmp_path / "Example College.md").write_text("")
    assert privacy_scan.scan(tmp_path, ["Example College"])


def test_update_check_runs_only_what_changed():
    import update_check
    app = 'ABOUT_CSS = "a"\ndef confirm_update():\n    return 1\ndef other():\n    return 1\n'
    assert update_check.groups_for({"app/app.py"}, app, app.replace("other", "changed")) == []
    assert update_check.groups_for({"app/app.py"}, app, app.replace('"a"', '"b"')) == ["real", "app"]
    assert update_check.groups_for({"build/constraints.txt"}, app, app) == ["real", "app"]
    for name in ("app/updates.py", "app/run.py", "app/open_browser.py", "RFP Builder.bat"):
        assert update_check.groups_for({name}, app, app) == ["real", "app", "python"]
    # every part it looks for is still in app.py
    source = (REPO / "app" / "app.py").read_text("utf-8")
    assert set(update_check._parts(source)) == update_check.SCREENS
