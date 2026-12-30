"""The form: every tab and page draws, and the main edits work (Streamlit AppTest)."""
import yaml

from conftest import PROJECT, ok, sidebar_page, start_app
from packet import library

TABS = ["1 · Project", "2 · Timeline", "3 · Details", "4 · Rooms", "5 · Files", "6 · Build"]


def test_every_tab_draws(data_root):
    at = start_app(data_root)
    for tab in TABS:
        at.session_state["main_tabs"] = tab
        ok(at)


def test_settings_pages_and_back(data_root):
    at = start_app(data_root)
    at.session_state["main_tabs"] = "3 · Details"
    ok(at)
    for page in ("Defaults", "Pick Lists"):
        sidebar_page(at, page)
    [b for b in at.button if "Back to project" in b.label][0].click().run()
    assert not at.exception
    assert at.session_state["main_tabs"] == "3 · Details"


def test_settings_popup_sections_and_done(data_root):
    at = start_app(data_root)
    at.session_state["main_tabs"] = "3 · Details"
    ok(at)
    sidebar_page(at, "Settings")
    assert at.session_state["settings_open"]
    for sec in ("General", "Packet", "Templates", "Saved files", "Appearance", "Backups", "About"):
        at.radio(key="settings_section").set_value(sec).run()
        assert not at.exception, (sec, at.exception)
    assert any("RFP Builder" in m.value for m in at.markdown)
    at.button(key="settings_done").click().run()
    assert not at.exception
    assert not at.session_state["settings_open"]
    assert at.session_state["main_tabs"] == "3 · Details"  # the project stayed open behind it


def test_version_link_opens_about(data_root):
    at = start_app(data_root)
    at.button(key="version_about").click().run()
    assert not at.exception
    assert at.session_state["settings_open"]
    assert at.session_state["settings_section"] == "About"


def test_about_offers_an_update_and_hands_it_over(data_root, monkeypatch, tmp_path):
    import quit_app
    import updates
    steps = []
    new = {"newest": "99.0.0", "newer": True, "date": "2027-01-02", "notes": "- **New:** Something", "versions": 1,
           "page": "https://example.com/", "can_install": True}
    monkeypatch.setattr(quit_app, "stop_soon", lambda: steps.append("stop"))
    monkeypatch.setattr(updates, "latest", None)
    monkeypatch.setattr(updates, "check", lambda root, version: new)
    monkeypatch.setattr(updates, "download", lambda root, version, wanted, told: steps.append(wanted) or tmp_path / "work")
    monkeypatch.setattr(updates, "back_up", lambda root, version: steps.append("backup"))
    monkeypatch.setattr(updates, "hand_over", lambda work: steps.append(work.name))
    at = start_app(data_root)
    assert "update_note" not in [b.key for b in at.button]
    at.button(key="version_about").click().run()
    at.button(key="check_updates").click().run()
    assert not at.exception and any("99.0.0 is available" in m.value for m in at.markdown)
    at.button(key="install_update").click().run()
    assert not steps  # it asks first
    at.button(key="install_no").click().run()
    assert not steps and "install_yes" not in [b.key for b in at.button]
    at.button(key="install_update").click().run()
    at.button(key="install_yes").click().run()
    assert not at.exception and steps == ["99.0.0", "backup", "work", "stop"]
    assert at.session_state["installing"] == "99.0.0"


def test_a_failed_check_says_why(data_root, monkeypatch):
    import updates

    def fail(root, version):
        raise updates.UpdateError("Couldn't reach GitHub")
    monkeypatch.setattr(updates, "latest", None)
    monkeypatch.setattr(updates, "check", fail)
    at = start_app(data_root)
    at.button(key="version_about").click().run()
    at.button(key="check_updates").click().run()
    assert not at.exception and any("Couldn't reach GitHub" in c.value for c in at.caption)


def test_links_open_the_place_they_name(data_root):
    at = start_app(data_root)
    at.session_state["main_tabs"] = "2 · Timeline"
    ok(at)
    at.button(key="golink.tl_note").click().run()
    assert not at.exception
    assert (at.session_state["page"], at.session_state["defaults_tab"]) == ("defaults", "Timeline")
    [b for b in at.button if "Back to project" in b.label][0].click().run()
    assert at.session_state["main_tabs"] == "2 · Timeline"
    at.session_state["main_tabs"] = "1 · Project"
    ok(at)
    at.button(key="golink.buildings").click().run()
    assert not at.exception
    assert (at.session_state["page"], at.session_state["pl_tabs"]) == ("picklists", "Buildings")
    [b for b in at.button if "Back to project" in b.label][0].click().run()
    at.session_state["main_tabs"] = "6 · Build"
    ok(at)
    at.button(key="golink.pattern").click().run()
    assert not at.exception
    assert at.session_state["settings_open"]
    assert at.session_state["settings_section"] == "Packet"


def test_pick_list_buildings_short_names(data_root):
    at = start_app(data_root)
    sidebar_page(at, "Pick Lists")
    for sec in ("Video", "OFE", "Buildings"):
        at.session_state["pl_tabs"] = sec
        ok(at)
    [t for t in at.text_area if t.label == "Add to the Buildings list"][0].input(
        "Science Building | SCI\nArts Center (TC)\nArts Building")
    [b for b in at.button if b.label == "Add to list"][0].click().run()
    assert not at.exception
    lib = at.session_state["lib"]
    assert "Science Building" in lib["picklists"]["Buildings"]
    assert lib["building_short"]["Science Building"] == "SCI"
    assert lib["building_short"]["Arts Center"] == "TC"


def test_include_toggles_hide_sections(data_root):
    from conftest import pdf_text
    from packet import assemble
    import yaml as _y
    f = data_root / PROJECT / "project.yaml"
    raw = _y.safe_load(f.read_text())
    raw["scope"]["deinstallation"] = [{"qty": None, "item": "Old projector ZZQ"}]
    raw["scope"]["include_deinstallation"] = True
    f.write_text(_y.safe_dump(raw, sort_keys=False))
    at = start_app(data_root)
    at.session_state["main_tabs"] = "3 · Details"
    ok(at)

    def text():
        out, _ = assemble.build(data_root / PROJECT, at.session_state["data"],
                                data_root / PROJECT / "t.pdf")
        return " ".join(pdf_text(out))
    assert "ZZQ" in text()
    [c for c in at.checkbox if c.label == "Include Deinstallation section"][0].uncheck().run()
    assert not at.exception
    assert "ZZQ" not in text()
    [c for c in at.checkbox if c.label == "Include Furniture section"][0].uncheck().run()
    assert at.session_state["data"]["scope"]["include_furniture"] is False


def test_photo_nudge_uses_step_setting(data_root):
    at = start_app(data_root)
    sidebar_page(at, "Settings")
    at.radio(key="settings_section").set_value("General").run()
    [n for n in at.number_input if n.label == "Position arrow step"][0].set_value(5).run()
    at.button(key="settings_done").click().run()
    at.session_state["main_tabs"] = "4 · Rooms"
    ok(at)
    before = at.session_state["data"]["rooms"][0]["photos"][0].get("pos", 50)
    [b for b in at.button if b.label == "›"][0].click().run()
    assert not at.exception
    assert at.session_state["data"]["rooms"][0]["photos"][0]["pos"] == before + 5


def test_reset_defaults_and_pick_lists(data_root):
    at = start_app(data_root)
    lib = at.session_state["lib"]
    lib["general"]["org"] = "X Org"
    lib["picklists"]["Video"].append("ZZ test")
    ok(at)
    for page, kind in (("Defaults", "wording"), ("Pick Lists", "picklists")):
        sidebar_page(at, page)
        [b for b in at.button if b.key == f"reset_{kind}"][0].click().run()
        [b for b in at.button if b.key == f"reset_{kind}_yes"][0].click().run()
        assert not at.exception
    assert "ZZ test" not in at.session_state["lib"]["picklists"]["Video"]


def test_library_saves_and_loads(data_root):
    at = start_app(data_root)
    at.session_state["lib"]["general"]["contact_notes"] = "Test note"
    library.save(data_root, at.session_state["lib"])
    raw = yaml.safe_load((data_root / library.LIB_FILE).read_text())
    assert {"general", "picklists", "timeline"} <= set(raw)
    assert library.load(data_root)["general"]["contact_notes"] == "Test note"


def test_review_flag_listed_on_build(data_root):
    at = start_app(data_root)
    at.session_state["data"].setdefault("review", {})["Video"] = "3 · Details"
    at.session_state["main_tabs"] = "6 · Build"
    ok(at)
    assert any("Video" in b.label for b in at.button)


def test_appearance_saves_for_this_pc(data_root):
    import json
    at = start_app(data_root)
    sidebar_page(at, "Settings")
    at.radio(key="settings_section").set_value("Appearance").run()
    at.radio(key="cfg_theme").set_value("Dark").run()
    at.radio(key="cfg_theme_color").set_value("Teal").run()
    assert not at.exception
    # a dev checkout has no python\\ or data\\ folder, so settings go to the (test) home folder
    sett = json.loads((data_root.parent / "home" / ".rfp_packet_builder.json").read_text())
    assert sett["theme"] == "dark" and sett["theme_color"] == "Teal"


def test_quit_saves_the_last_edit_first(data_root, monkeypatch):
    import quit_app
    stopped = []
    monkeypatch.setattr(quit_app, "_exit", lambda: stopped.append(True))
    monkeypatch.setattr(quit_app, "_started", False)
    at = start_app(data_root)
    at.session_state["main_tabs"] = "1 · Project"
    ok(at)
    [t for t in at.text_input if t.label == "Organization"][0].input("Quit Test Org")
    at.button(key="quit").click().run()
    assert not at.exception
    raw = yaml.safe_load((data_root / PROJECT / "project.yaml").read_text())
    assert "Quit Test Org" in yaml.safe_dump(raw)
    import time
    time.sleep(2)
    assert stopped


def test_switch_data_folder_in_settings(data_root, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    at = start_app(data_root)
    sidebar_page(at, "Settings")
    [t for t in at.text_input if t.label == "Folder in use now"][0].set_value(str(other)).run()
    assert not at.exception, at.exception
    assert at.session_state["lib_root"] == str(other)
    assert not [s for s in at.selectbox if s.label == "Open a project"]  # no projects there


def test_new_project_from_the_plus_menu(data_root):
    at = start_app(data_root)
    [t for t in at.text_input if t.label == "Folder name"][0].set_value("Plus Menu Test").run()
    [b for b in at.button if b.label == "Create project"][0].click().run()
    assert not at.exception, at.exception
    assert (data_root / "Plus Menu Test" / "project.yaml").exists()
    assert at.session_state["folder"] == str(data_root / "Plus Menu Test")


def test_project_actions_menu(data_root):
    at = start_app(data_root)
    labels = [b.label for b in at.button]
    for word in ("Move project", "Save template", "Open project folder"):
        assert any(word in x for x in labels), word


def _read_only(folder):  # what OneDrive does to folders
    for p in [*folder.rglob("*"), folder]:
        if p.is_dir():
            p.chmod(0o555)


def test_delete_template_removes_read_only_folder(data_root):
    folder = data_root / "Templates" / "Conference Room"
    _read_only(folder)
    at = start_app(data_root)
    sidebar_page(at, "Settings")
    at.radio(key="settings_section").set_value("Templates").run()
    at.button(key="tpl_del.Conference Room").click().run()
    assert not at.exception
    assert not folder.exists()
    assert (data_root / "Templates" / "Hyflex Classroom" / "project.yaml").exists()


def test_start_clears_only_empty_template_folders(data_root):
    empty = data_root / "Templates" / "Deleted One"
    (empty / "files" / "bom").mkdir(parents=True)
    _read_only(empty)
    kept = data_root / "Templates" / "Has A File"
    (kept / "files").mkdir(parents=True)
    (kept / "files" / "note.txt").write_text("keep me")
    start_app(data_root)
    assert not empty.exists()
    assert (kept / "files" / "note.txt").exists()
    assert (data_root / "Templates" / "Hyflex Classroom" / "project.yaml").exists()


def test_replace_template_in_read_only_folder(data_root):
    folder = data_root / "Templates" / "Conference Room"
    _read_only(folder)
    at = start_app(data_root)
    at.text_input(key="tpl_name").set_value("Conference Room").run()
    at.checkbox(key="tpl_replace").check().run()
    [b for b in at.button if b.label == "Save template"][0].click().run()
    assert not at.exception
    assert "Example" in (folder / "project.yaml").read_text(encoding="utf-8")


def test_settings_reset_buttons_grey_until_changed(data_root):
    def button(label):
        return [b for b in at.button if b.label.startswith(label)][0]

    at = start_app(data_root)
    sidebar_page(at, "Settings")
    at.text_input(key="settings_default_root").set_value(str(data_root)).run()
    assert button("Use current folder").disabled
    at.text_input(key="settings_default_root").set_value(str(data_root / "Elsewhere")).run()
    assert not button("Use current folder").disabled
    button("Use current folder").click().run()
    assert button("Use current folder").disabled
    at.radio(key="settings_section").set_value("Packet").run()
    assert button("Back to navy").disabled
    at.color_picker[0].set_value("#aa0000").run()
    assert not button("Back to navy").disabled
    button("Back to navy").click().run()
    assert button("Back to navy").disabled
    assert not at.exception


def test_logo_settings(data_root):
    from PIL import Image
    from packet import model

    def packet_tab():
        at = start_app(data_root)
        sidebar_page(at, "Settings")
        at.radio(key="settings_section").set_value("Packet").run()
        assert not at.exception, at.exception
        return at

    def toggle():
        return [t for t in at.toggle if t.label == "Show logo on the cover"][0]

    def position():
        return [s for s in at.selectbox if s.label == "Position"][0]

    at = packet_tab()
    assert toggle().disabled and position().disabled and at.button(key="logo_remove").disabled
    logo = data_root / model.LOGO_FILE
    Image.new("RGB", (600, 200), (10, 80, 160)).save(logo)
    at = packet_tab()
    assert not toggle().disabled and not at.button(key="logo_remove").disabled
    assert model.SETTINGS["logo"] == str(logo) and model.SETTINGS["logo_pos"] == "center"
    position().select("right").run()
    assert library.load(data_root)["general"]["logo_pos"] == "right"
    at.run()  # as when the popup closes: the cover follows
    toggle().set_value(False).run()
    assert library.load(data_root)["general"]["logo_on"] is False
    at.run()  # hidden, not deleted
    at.button(key="logo_remove").click().run()
    assert not logo.exists() and not at.exception


def test_template_rows_pick_default_and_edit(data_root):
    def templates_tab():
        at = start_app(data_root)
        sidebar_page(at, "Settings")
        at.radio(key="settings_section").set_value("Templates").run()
        assert not at.exception, at.exception
        return at

    at = templates_tab()
    keys = [b.key for b in at.button if b.key]
    assert "tpl_edit." not in keys and "tpl_del." not in keys  # Blank can only be picked
    at.button(key="tpl_pick.Conference Room").click().run()
    assert library.load(data_root)["default_template"] == "Conference Room"
    at.button(key="tpl_pick.").click().run()
    assert library.load(data_root)["default_template"] == ""
    at.button(key="tpl_pick.Conference Room").click().run()
    at.button(key="tpl_del.Conference Room").click().run()  # deleting the default clears it
    assert library.load(data_root)["default_template"] == ""
    at = templates_tab()
    at.button(key="tpl_edit.Hyflex Classroom").click().run()
    assert not at.exception, at.exception
    assert at.session_state["folder"].endswith("Hyflex Classroom")


def test_file_names_open_the_file(data_root, monkeypatch):
    import os
    import subprocess
    import sys
    from packet import model
    opened = []
    if sys.platform.startswith("win"):
        monkeypatch.setattr(os, "startfile", lambda p: opened.append(str(p)))
    else:
        monkeypatch.setattr(subprocess, "Popen", lambda args: opened.append(args[-1]))
    at = start_app(data_root)
    at.session_state["main_tabs"] = "5 · Files"
    ok(at)
    [b for b in at.button if b.label.replace("\\", "") == "BOM.pdf"][0].click().run()
    assert not at.exception, at.exception
    assert opened == [str(data_root / PROJECT / "files" / "BOM.pdf")]
    saved = data_root / model.SAVED_FILES / "bom" / "Cable list.pdf"
    saved.parent.mkdir(parents=True, exist_ok=True)
    saved.write_bytes((data_root / PROJECT / "files" / "BOM.pdf").read_bytes())
    sidebar_page(at, "Settings")
    at.radio(key="settings_section").set_value("Saved files").run()
    links = [b for b in at.button if b.label.replace("\\", "") == "Cable list.pdf"]
    links[0].click().run()
    assert not at.exception, at.exception
    assert opened[1:] == [str(saved)]
