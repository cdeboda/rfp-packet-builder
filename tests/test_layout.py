"""v2.0.0 folder layout: Projects\\ moves to data\\, settings move into data\\."""
import json
import shutil
from pathlib import Path

from streamlit.testing.v1 import AppTest

from conftest import APP, REPO, make_sample


def builder(tmp: Path) -> Path:
    """A copy of the builder folder: launcher, app\\, a stand-in python\\ folder."""
    home = tmp / "RFP Builder"
    shutil.copytree(APP, home / "app", ignore=shutil.ignore_patterns("__pycache__"))
    (home / "python").mkdir()
    shutil.copy(REPO / "RFP Builder.bat", home / "RFP Builder.bat")
    return home


def run(home: Path):
    at = AppTest.from_file(str(home / "app" / "app.py"), default_timeout=180)
    at.run()
    assert not at.exception, at.exception
    return at


def test_old_projects_folder_moves_to_data(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))  # the home folder on Windows
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / ".rfp_packet_builder.json").write_text(json.dumps({"root": "Projects"}))
    home = builder(tmp_path)
    make_sample(home / "Projects")
    (home / "Start RFP Builder.bat").write_text("old launcher")
    at = run(home)
    assert not (home / "Projects").exists()
    assert (home / "data" / "Example Project" / "project.yaml").exists()
    assert not (home / "Start RFP Builder.bat").exists()
    assert Path(at.session_state["root_input"]) == (home / "data").resolve()
    assert json.loads((home / "data" / "settings.json").read_text())["root"] == "data"
    names = [s.options for s in at.selectbox if s.label == "Open a project"]
    assert names and any("Example Project" in o for o in names[0])


def test_new_install_gets_data_folder_and_templates(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))  # the home folder on Windows
    (tmp_path / "home").mkdir()
    home = builder(tmp_path)
    run(home)
    assert (home / "data").is_dir()
    assert {p.name for p in (home / "data" / "Templates").iterdir()} == {
        "Hyflex Classroom", "Conference Room"}


def test_version_shows_in_sidebar(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))  # the home folder on Windows
    (tmp_path / "home").mkdir()
    at = run(builder(tmp_path))
    version = (APP / "VERSION.txt").read_text().split()[0]
    assert at.button(key="version_about").label == f"RFP Builder v{version}"  # a link that opens About
