"""The built PDF and the build checks."""
from pathlib import Path

from conftest import PROJECT, ok, pdf_text, start_app
from packet import assemble, model


def test_build_packet(data_root):
    folder = data_root / PROJECT
    data = model.load(folder)
    assert not assemble.check(folder, data).problems
    out, n = assemble.build(folder, data)
    pages = pdf_text(out)
    assert n == len(pages) >= 8
    joined = " ".join(pages)
    for part in ("Project Timeline", "Project Details", "R101", "R102", "Bill of Materials"):
        assert part in joined


def test_section_heading_never_alone_at_page_bottom(data_root):
    folder = data_root / PROJECT
    data = model.load(folder)
    data["scope"]["include_design_intent"] = True
    heads = ("Owner Furnished Equipment", "Deliverables", "Furniture", "Deinstallation", "Notes")
    for k in range(1, 45, 2):  # push the sections across the page break many ways
        data["scope"]["design_intent"] = "\n".join(["Design intent line"] * k)
        out, _ = assemble.build(folder, data, folder / "h.pdf")
        for page in pdf_text(out):
            assert not page.rstrip().endswith(heads), (k, page[-80:])


def test_contact_migration():
    assert model.split_contact("Jane Doe, jdoe@example.edu, (410) 555-0100")["email"] == "jdoe@example.edu"
    sub = {"enabled": True, "send_to": "Jane Doe, jdoe@example.edu", "questions_to": "", "other": ""}
    model.migrate_contact(sub)
    assert sub["name"] == "Jane Doe"


def test_open_pdf_blocks_build(data_root, monkeypatch):
    folder = data_root / PROJECT
    data = model.load(folder)
    out = folder / "output" / model.output_name(data)
    real = assemble.in_use
    monkeypatch.setattr(assemble, "in_use", lambda p: Path(p).name == out.name)
    assert any("open in another program" in p for p in assemble.check(folder, data).problems)
    try:
        assemble.build(folder, data)
        raise AssertionError("build should stop")
    except assemble.FileInUse:
        pass
    at = start_app(data_root)
    at.session_state["main_tabs"] = "6 · Build"
    ok(at)
    assert [b for b in at.button if "Build packet" in b.label][0].disabled
    monkeypatch.setattr(assemble, "in_use", real)
    assert real(folder / "nope.pdf") is False


def _logo(path, size=(1200, 300)):
    from PIL import Image
    Image.new("RGBA", size, (200, 30, 30, 128)).save(path)
    return path


def _cover_images(data):
    """Position (left, bottom, right, top) in points of each picture on the cover."""
    import pypdfium2 as pdfium
    from packet import pages
    pdf = pages.cover_pdf(data, [("Project Timeline", 2, 0)], 2)
    page = pdfium.PdfDocument(pdf)[0]
    return [o.get_bounds() for o in page.get_objects() if o.type == 3], page.get_size()


def test_cover_logo_position_and_size(data_root, tmp_path, monkeypatch):
    from packet import pages
    data = model.load(data_root / PROJECT)
    assert _cover_images(data)[0] == []  # no logo: the cover has no picture
    logo = pages.prepare_logo(_logo(tmp_path / "in.png"), tmp_path / "Cover Logo.png")
    monkeypatch.setitem(model.SETTINGS, "logo", str(logo))
    left = {}
    for pos in ("left", "center", "right"):
        monkeypatch.setitem(model.SETTINGS, "logo_pos", pos)
        (box,), (w, h) = _cover_images(data)
        assert abs((box[2] - box[0]) - 216) < 1 and abs((box[3] - box[1]) - 54) < 1  # 3 x 0.75 in
        assert box[3] > h - 1.5 * 72  # at the top of the page
        left[pos] = box[0]
        if pos == "center":
            assert abs((box[0] + box[2]) / 2 - w / 2) < 1
    assert left["left"] < left["center"] < left["right"]


def test_tall_and_damaged_logo(data_root, tmp_path, monkeypatch):
    from packet import pages
    data = model.load(data_root / PROJECT)
    logo = pages.prepare_logo(_logo(tmp_path / "in.png", (300, 600)), tmp_path / "Cover Logo.png")
    monkeypatch.setitem(model.SETTINGS, "logo", str(logo))
    (box,), _ = _cover_images(data)
    assert abs((box[3] - box[1]) - 72) < 1 and abs((box[2] - box[0]) - 36) < 1  # 1 in tall
    logo.write_bytes(b"not a picture")
    assert _cover_images(data)[0] == []  # the packet still builds


def test_cover_fits_itself_on_one_page(data_root, tmp_path, monkeypatch):
    from packet import pages
    data = model.load(data_root / PROJECT)
    logo = pages.prepare_logo(_logo(tmp_path / "in.png", (600, 600)), tmp_path / "Cover Logo.png")
    monkeypatch.setitem(model.SETTINGS, "logo", str(logo))

    def rows(n):
        return [(f"Section {i}", i + 2, 0) for i in range(n)]

    def fits_plain(n):
        return pages._count_pages(pages._cover(data, rows(n), 99, [], 1, 72)) == 1

    n = 1
    while fits_plain(n):
        n += 1
    for extra in range(4):  # the first lists that used to spill now fit
        links: list = []
        pdf = pages.cover_pdf(data, rows(n + extra), 99, links)
        assert pages._count_pages(pdf) == 1
        assert len(links) == n + extra  # one link per row, from the layout that was used
    assert pages._count_pages(pages.cover_pdf(data, rows(60), 99)) > 1  # really long: a second page
