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
