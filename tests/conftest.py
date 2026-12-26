"""Shared test setup: a made-up sample data folder (no real projects) and the app."""
import shutil
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
APP = REPO / "app"
sys.path.insert(0, str(APP))

from packet import model  # noqa: E402

APP_FILE = str(APP / "app.py")
PROJECT = "Example Project"


def _photo(path: Path, color) -> None:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (1600, 900), color)  # wide, so the 4:3 crop slider shows
    d = ImageDraw.Draw(im)
    for i in range(0, 1600, 200):
        d.line([(i, 0), (i, 900)], fill=(255, 255, 255), width=6)
    im.save(path, quality=80)


def _pdf(path: Path, title: str, pages: int = 1, size=(612, 792)) -> None:
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=size)
    for i in range(pages):
        c.setFont("Helvetica", 24)
        c.drawString(72, size[1] - 100, f"{title} page {i + 1}")
        c.showPage()
    c.save()


def make_sample(root: Path) -> Path:
    """A data folder with one sample project (two rooms, photos, BOM, drawing) + templates."""
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(APP / "defaults" / "templates", root / model.USER_TEMPLATES)
    proj = root / PROJECT
    files = proj / "files"
    files.mkdir(parents=True)
    data = yaml.safe_load((APP / "defaults" / "templates" / "Hyflex Classroom" / model.PROJECT_FILE)
                          .read_text())
    p = data["project"]
    p.update(title="Example Hyflex Upgrade", org="Example College", year="2027",
             room_list=["R101", "R102"])
    rooms = []
    for n, (rid, color) in enumerate((("R101", (40, 90, 140)), ("R102", (140, 90, 40)))):
        photos = []
        for k in range(3):
            name = f"{rid}_{k + 1}.jpg"
            _photo(files / name, tuple(min(255, c + 30 * k) for c in color))
            photos.append({"path": f"files/{name}", "caption": f"View {k + 1}"})
        rooms.append({"id": f"room{n}", "name": rid, "dimensions": "30' x 25'", "height": "9'",
                      "ceiling_tiles": "2' x 4'", "photos": photos, "notes": "", "layout": "4"})
    data["rooms"] = rooms
    _pdf(files / "BOM.pdf", "Bill of Materials", 2)
    _pdf(files / "Drawing.pdf", "Line drawing", 1, size=(34 * 72, 22 * 72))
    data.setdefault("files", {})
    data["files"].update(bom=["files/BOM.pdf"], drawings=["files/Drawing.pdf"])
    (proj / model.PROJECT_FILE).write_text(yaml.safe_dump(data, sort_keys=False))
    model.save(proj, model.load(proj))  # normalise through the app's own loader
    return root


@pytest.fixture
def data_root(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    return make_sample(tmp_path / "data")


def start_app(root: Path, open_project: bool = True):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP_FILE, default_timeout=180)
    at.session_state["root_input"] = str(root)
    at.run()
    assert not at.exception, at.exception
    if open_project:
        [s for s in at.selectbox if s.label == "Open a project"][0].select(str(root / PROJECT)).run()
        assert not at.exception, at.exception
    return at


def ok(at):
    at.run()
    assert not at.exception, at.exception
    return at


def sidebar_page(at, word: str):
    if word == "Settings":  # the cog beside the title
        at.button(key="open_settings").click().run()
    else:
        [b for b in at.sidebar.button if word in b.label][0].click().run()
    assert not at.exception, at.exception


def pdf_text(path: Path) -> list[str]:
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(path))
    return [doc[i].get_textpage().get_text_range() for i in range(len(doc))]
