"""Keeping work safe: two windows, damaged files, backups, rename and delete; and revisions and dates."""
import shutil
from datetime import date

import pytest
import yaml
from conftest import PROJECT, ok, pdf_text, start_app

from packet import assemble, dates, library, model, pages, safety


def change(folder, fn):
    """Edit a project the way another window would."""
    data = model.load(folder)
    fn(data)
    model.save(folder, data)


def button(at, label):
    return [b for b in at.button if b.label == label][0]


def text(at):
    return " ".join(str(e.value) for kind in (at.error, at.warning, at.header) for e in kind)


# ------------------------------------------------------------ two windows

def test_merge_keeps_both_sides():
    base = {"title": "A", "year": "1", "rooms": [{"id": "a", "n": 1}, {"id": "b", "n": 1}], "tags": ["x", "y"]}
    mine = {"title": "B", "year": "1", "rooms": [{"id": "a", "n": 2}, {"id": "b", "n": 1}], "tags": ["x"]}
    theirs = {"title": "A", "year": "2", "rooms": [{"id": "b", "n": 1}, {"id": "a", "n": 1}, {"id": "c", "n": 1}],
              "tags": ["x", "y", "z"]}
    clashes = []
    out = safety.merge(base, mine, theirs, clashes)
    assert out == {"title": "B", "year": "2", "tags": ["x", "z"],
                   "rooms": [{"id": "b", "n": 1}, {"id": "a", "n": 2}, {"id": "c", "n": 1}]}
    assert clashes == []


def test_merge_reports_a_clash_and_never_drops_a_changed_item():
    clashes = []
    assert safety.merge({"t": "A"}, {"t": "B"}, {"t": "C"}, clashes) == {"t": "B"}
    assert clashes == ["t"]
    base = [{"id": "a", "n": 1}]
    assert safety.merge(base, [], [{"id": "a", "n": 2}], []) == [{"id": "a", "n": 2}]


def test_change_in_another_window_is_kept(data_root):
    folder = data_root / PROJECT
    at = start_app(data_root)
    change(folder, lambda d: d["project"].update(cover_line="Typed in the other window"))
    [t for t in at.text_input if t.label == "Project title"][0].input("Typed here").run()
    assert not at.exception, at.exception
    p = model.load(folder)["project"]
    assert (p["title"], p["cover_line"]) == ("Typed here", "Typed in the other window")
    assert [t for t in at.text_input if t.label == "Cover page title line"][0].value == "Typed in the other window"


def test_same_field_in_two_windows_warns_and_backs_up(data_root):
    folder = data_root / PROJECT
    at = start_app(data_root)
    change(folder, lambda d: d["project"].update(title="Other title"))
    [t for t in at.text_input if t.label == "Project title"][0].input("My title").run()
    assert not at.exception, at.exception
    assert model.load(folder)["project"]["title"] == "My title"
    assert "two windows" in text(at) and "Project\\: title" in text(at)  # shown as Project: title
    assert any(model.load_file(b)["project"]["title"] == "Other title" for b in model.project_backups(folder))


def test_settings_from_two_windows_are_both_kept(data_root):
    at = start_app(data_root)
    lib = library.load(data_root)
    lib["picklists"]["Buildings"].append("Science Building")
    library.save(data_root, lib)
    at.session_state["lib"]["general"]["org"] = "Typed here"
    ok(at)
    lib = library.load(data_root)
    assert lib["general"]["org"] == "Typed here" and "Science Building" in lib["picklists"]["Buildings"]


def test_project_moved_elsewhere_is_not_recreated(data_root):
    at = start_app(data_root)
    (data_root / PROJECT).rename(data_root / "Moved")
    ok(at)
    assert "any more" in text(at) and not (data_root / PROJECT).exists()
    at.button(key="lost.close").click().run()
    assert not at.exception and at.session_state["folder"] is None


# ------------------------------------------------------------ damaged files

@pytest.mark.parametrize("junk", [b"", b"project: [unclosed", bytes(3), b"just text"])
def test_damaged_project_offers_a_backup(data_root, junk):
    folder = data_root / PROJECT
    model.backup_now(folder)
    (folder / model.PROJECT_FILE).write_bytes(junk)
    at = start_app(data_root)
    assert "damaged" in text(at)
    assert (folder / model.PROJECT_FILE).read_bytes() == junk  # nothing changed until asked
    button(at, "Restore this backup").click().run()
    assert not at.exception, at.exception
    assert model.load(folder)["project"]["title"] == "Example Hyflex Upgrade"
    assert [f.read_bytes() for f in (folder / "backups").glob("damaged-*")] == [junk]


def test_damaged_settings_offer_a_backup(data_root):
    lib = library.load(data_root)
    lib["general"]["org"] = "Before the damage"
    library.save(data_root, lib)
    start_app(data_root, open_project=False)  # the first start makes a backup
    (data_root / library.LIB_FILE).write_text("general: [")
    at = start_app(data_root, open_project=False)
    assert "damaged" in text(at)
    at.button(key="lib_fix.backup").click().run()
    assert not at.exception, at.exception
    assert library.load(data_root)["general"]["org"] == "Before the damage"
    assert list((data_root / model.LIB_BACKUPS).glob("damaged-*"))
    assert "damaged" not in text(at)


# ------------------------------------------------------------ backups, rename, delete

def test_restore_a_backup_saves_the_current_version_first(data_root):
    folder = data_root / PROJECT
    old = folder / "backups" / "project-2026-01-02_030405.yaml"
    old.parent.mkdir(exist_ok=True)
    shutil.copy2(folder / model.PROJECT_FILE, old)
    change(folder, lambda d: d["project"].update(title="Newer"))
    assert safety.backup_label(old) == "Jan 2, 2026, 3:04:05 AM"
    model.restore_backup(folder, old)
    assert model.load(folder)["project"]["title"] == "Example Hyflex Upgrade"
    assert any(model.load_file(b)["project"]["title"] == "Newer" for b in model.project_backups(folder))


def test_rename_project(data_root):
    at = start_app(data_root)
    [t for t in at.text_input if t.label == "New name"][0].input("Renamed").run()
    at.button(key="ren_proj_go").click().run()
    assert not at.exception, at.exception
    assert (data_root / "Renamed" / model.PROJECT_FILE).exists() and not (data_root / PROJECT).exists()
    assert at.session_state["folder"] == str(data_root / "Renamed")


def test_delete_project_goes_through_the_recycle_bin(data_root, monkeypatch):
    seen = []
    monkeypatch.setattr(safety, "recycle", lambda f: seen.append(f.name) or shutil.rmtree(f) or True)
    at = start_app(data_root)
    assert at.button(key="del_proj_go").disabled
    [c for c in at.checkbox if c.label == "Yes, delete this project"][0].check().run()
    at.button(key="del_proj_go").click().run()
    assert not at.exception, at.exception
    assert seen == [PROJECT] and at.session_state["folder"] is None


# ------------------------------------------------------------ files, rooms, ticks, photos

def test_password_protected_pdf_is_a_problem(data_root):
    from pypdf import PdfReader, PdfWriter
    folder = data_root / PROJECT
    w = PdfWriter(clone_from=PdfReader(str(folder / "files" / "BOM.pdf")))
    w.encrypt("secret", algorithm="RC4-128")
    w.write(str(folder / "files" / "BOM.pdf"))
    assert any("password" in p for p in assemble.check(folder, model.load(folder)).problems)


@pytest.mark.parametrize("typed, name", [
    ("Phase 1: AV/IT?", "Phase 1 - AV-IT.pdf"), ("My packet.pdf", "My packet.pdf"),
    ("con", "con_.pdf"), ("???", "2027 - ")])
def test_typed_file_name_is_made_safe(data_root, typed, name):
    data = model.load(data_root / PROJECT)
    data["project"]["output_name"] = typed
    assert model.output_name(data).startswith(name)


def test_missing_optional_files_are_not_warnings(data_root):
    result = assemble.check(data_root / PROJECT, model.load(data_root / PROJECT))
    assert result.optional == ["architectural drawings", "product documentation"]
    assert not any("architectural" in w or "documentation" in w for w in result.warnings)


def test_deleted_room_stays_deleted(data_root):
    data = model.load(data_root / PROJECT)
    rid = data["rooms"][0]["id"]
    data["review"] = {f"room:{rid}": "4 · Rooms", "Video": "3 · Details"}
    model.delete_room(data, 0)
    model.sync_rooms(data, lambda: "new")
    assert [room["name"] for room in data["rooms"]] == ["R102"] and data["project"]["room_list"] == ["R102"]
    assert data["review"] == {"Video": "3 · Details"}


def test_old_room_ticks_follow_the_room_or_go(data_root):
    data = model.load(data_root / PROJECT)
    data["review"] = {"Room R101": "4 · Rooms", "Room Gone": "4 · Rooms", "Audio": "3 · Details"}
    model.tidy_review(data)
    key = f"room:{data['rooms'][0]['id']}"
    assert set(data["review"]) == {key, "Audio"}
    data["rooms"][0]["name"] = "R909"
    assert model.review_label(data, key) == "Room R909"


def test_unreadable_photo_raises(tmp_path):
    bad = tmp_path / "bad.jpg"
    bad.write_bytes(b"not a photo")
    with pytest.raises(OSError):
        pages.prepare_photo(bad, tmp_path / "out.jpg")


# ------------------------------------------------------------ dates

@pytest.mark.parametrize("typed, first, last", [
    ("8/1/2027", (2027, 8, 1), (2027, 8, 1)), ("By 8/1/27", (2027, 8, 1), (2027, 8, 1)),
    ("Post Aug. 5th, 2027", (2027, 8, 5), (2027, 8, 5)), ("October 2026", (2026, 10, 1), (2026, 10, 31)),
    ("2027-02-03", (2027, 2, 3), (2027, 2, 3)), ("Friday, May 7, 2027 at 5 PM", (2027, 5, 7), (2027, 5, 7))])
def test_dates_are_read(typed, first, last):
    assert dates.span(typed) == (date(*first), date(*last))


@pytest.mark.parametrize("typed", ["", "TBD", "Post-Selection", "August 5", "13/45/2027", "Summer 2027", None])
def test_unclear_dates_are_left_alone(typed):
    assert dates.span(typed) is None


def test_date_warnings():
    def phases(quote, start, end, hand):
        return [{"phase": "x", "milestones": [
            {"key": "quote", "title": "Quote due", "date": quote},
            {"key": "install", "title": "Installation", "start": start, "end": end},
            {"key": "handover", "title": "Handover", "date": hand}]}]

    now = date(2027, 1, 1)
    assert dates.warnings(phases("3/1/2027", "6/1/2027", "8/1/2027", "By 8/1/2027"), now) == []
    assert "before Quote due" in dates.warnings(phases("7/1/2027", "6/1/2027", "8/1/2027", "TBD"), now)[0]
    assert "before it starts" in dates.warnings(phases("TBD", "6/1/2027", "5/1/2027", "TBD"), now)[0]
    assert "before the installation ends" in dates.warnings(phases("TBD", "6/1/2027", "8/1/2027", "7/1/2027"), now)[0]
    assert "already past: Quote due (3/1/2026)" in dates.warnings(phases("3/1/2026", "", "", ""), now)[0]


# ------------------------------------------------------------ revisions

def test_revision_is_off_until_ticked(data_root):
    folder = data_root / PROJECT
    data = model.load(folder)
    before = model.output_name(data)
    assert "Rev" not in before
    data["project"]["revision"].update(on=True, number="3", date="1/2/2027", changes="Added a display\nNew due date")
    assert model.output_name(data) == before.replace(".pdf", " - Rev 3.pdf")
    data["project"]["output_name"] = "Mine"
    assert model.output_name(data) == "Mine - Rev 3.pdf"
    out, _ = assemble.build(folder, data)
    cover, second = pdf_text(out)[:2]
    for words in ("Rev 3", "1/2/2027", "Changes in Rev 3", "Added a display", "New due date"):
        assert words in cover
    assert "Rev 3" in second  # the footer
    model.save(folder, data)
    copy = model.copy_project(folder, data_root / "Next year")
    assert copy["project"]["revision"]["on"] is False


def test_revision_place_in_the_name_pattern(data_root):
    data = model.load(data_root / PROJECT)
    assert model.default_output_name(data, "{rev} - {title}") == "Example Hyflex Upgrade.pdf"
    data["project"]["revision"]["on"] = True
    assert model.default_output_name(data, "{rev} - {title}") == "Rev 2 - Example Hyflex Upgrade.pdf"


def test_revision_boxes(data_root):
    at = start_app(data_root)
    [c for c in at.checkbox if c.label == "Add revision number"][0].check().run()
    assert not at.exception, at.exception
    rev = yaml.safe_load((data_root / PROJECT / model.PROJECT_FILE).read_text(encoding="utf-8"))["project"]["revision"]
    assert rev["on"] is True and rev["number"] == "2" and rev["date"]
