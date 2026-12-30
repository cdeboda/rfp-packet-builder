"""RFP Builder: the browser form.

Start it with "RFP Builder.bat" (Windows) or:  python -m streamlit run app.py
"""
from __future__ import annotations

import copy
import html
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import date
from pathlib import Path
from urllib.parse import quote

import streamlit as st
import yaml
from PIL import Image, ImageOps

import quit_app
import updates
from packet import assemble, defaults as D, library, model, pages, preview, safety

try:  # iPhone HEIC photos, if pillow-heif is installed
    from pillow_heif import register_heif_opener
    register_heif_opener()
    PHOTO_TYPES = ["jpg", "jpeg", "png", "heic", "heif"]
except ImportError:
    PHOTO_TYPES = ["jpg", "jpeg", "png"]

APP_DIR = Path(__file__).resolve().parent
APP_HOME = APP_DIR.parent  # the builder folder: launcher, app, data, python, backups
STARTER_TEMPLATES = APP_DIR / "defaults" / "templates"  # copied into a data folder once
DATA_DIR = APP_HOME / "data"            # your projects, templates, library.yaml, settings
LEGACY_PROJECTS = APP_HOME / "Projects"  # where data lived before v2.0.0
OLD_SETTINGS_FILE = Path.home() / ".rfp_packet_builder.json"


def app_version() -> tuple[str, str]:
    """(version, build date) from app/VERSION.txt."""
    try:
        lines = (APP_DIR / "VERSION.txt").read_text().splitlines()
        return lines[0].strip(), (lines[1].strip() if len(lines) > 1 else "")
    except (OSError, IndexError):
        return "", ""


def migrate_layout() -> None:
    """v2.0.0: the Projects folder became data, settings moved into data, the launcher lost 'Start'."""
    try:
        if LEGACY_PROJECTS.is_dir() and not DATA_DIR.exists():
            LEGACY_PROJECTS.rename(DATA_DIR)
            note = DATA_DIR / "Your projects are saved here.txt"
            if note.exists():
                note.unlink()
        new_launcher, old_launcher = APP_HOME / "RFP Builder.bat", APP_HOME / "Start RFP Builder.bat"
        if new_launcher.exists() and old_launcher.exists():
            old_launcher.unlink()
    except OSError:
        pass


PORTABLE = (APP_HOME / "python").is_dir() or DATA_DIR.is_dir() or LEGACY_PROJECTS.is_dir()
if PORTABLE:
    migrate_layout()
    DATA_DIR.mkdir(exist_ok=True)
# In the portable folder everything you make lives in its data folder, so it travels with
# it and updates never touch it; otherwise in Documents.
DEFAULT_ROOT = DATA_DIR if PORTABLE else Path.home() / "Documents" / "RFP Builder"
SETTINGS_FILE = DATA_DIR / "settings.json" if PORTABLE else OLD_SETTINGS_FILE

st.set_page_config(page_title=f"RFP Builder v{app_version()[0]}" if app_version()[0] else "RFP Builder",
                   page_icon="📄", layout="wide")


# ------------------------------------------------------------------ helpers

def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text())
    except Exception:  # noqa: BLE001
        pass
    if SETTINGS_FILE != OLD_SETTINGS_FILE and OLD_SETTINGS_FILE.exists():
        try:  # settings from before v2.0.0 lived in the Windows user folder
            s = json.loads(OLD_SETTINGS_FILE.read_text())
        except Exception:  # noqa: BLE001
            return {}
        root = s.get("root")
        if root:
            s["root"] = root = stored_folder(root)  # a full path inside the builder becomes relative
        if root and not Path(root).expanduser().is_absolute():
            parts = Path(root).parts
            if parts and parts[0] == "Projects":  # the old Projects folder is now data
                s["root"] = str(Path("data", *parts[1:]))
        save_settings(s)
        return s
    return {}


def stored_folder(path: str) -> str:
    """A folder inside the builder's own folder is saved relative to it (e.g. 'Projects'),
    so the setting still works after the whole builder is moved. Others are kept in full."""
    p = Path(path).expanduser()
    if p.is_absolute():
        try:
            return str(p.resolve().relative_to(APP_HOME.resolve())) or "."
        except (ValueError, OSError):
            return str(p)
    return str(path)


def real_folder(stored: str) -> Path:
    """The folder a saved setting points to on this PC (relative = inside the builder)."""
    p = Path(stored).expanduser()
    return p if p.is_absolute() else (APP_HOME / p).resolve()


def save_settings(s: dict) -> None:
    try:
        SETTINGS_FILE.write_text(json.dumps(s, indent=2))
    except Exception:  # noqa: BLE001
        pass


def fy_folders(root: Path) -> list[str]:
    """Folders inside Projects that group projects (e.g. FY28): any folder that
    isn't itself a project or the Templates folder."""
    if not root.is_dir():
        return []
    return sorted((p.name for p in root.iterdir()
                   if p.is_dir() and not p.name.startswith(".")
                   and p.name not in model.OWN_FOLDERS
                   and not (p / model.PROJECT_FILE).exists()), reverse=True)


def list_projects(root: Path) -> list[Path]:
    """Projects directly in the data folder and one level down (FY folders)."""
    if not root.exists():
        return []
    found = [p for p in root.iterdir() if (p / model.PROJECT_FILE).exists()]
    for fy in fy_folders(root):
        found += [p for p in (root / fy).iterdir() if (p / model.PROJECT_FILE).exists()]
    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)


def project_label(root: Path, p: Path) -> str:
    """'FY28 › SCI Classroom Upgrades', or just the name when not in an FY folder."""
    p = Path(p)
    return f"{p.parent.name} › {p.name}" if p.parent != Path(root) else p.name


def templates_dir(root: Path) -> Path:
    return Path(root) / model.USER_TEMPLATES


def list_templates(root: Path) -> list[Path]:
    """All templates: the Templates folder inside the data folder."""
    tdir = templates_dir(root)
    if not tdir.is_dir():
        return []
    return sorted(p for p in tdir.iterdir() if (p / model.PROJECT_FILE).exists())


def remove_folder(folder: Path) -> bool:
    """Delete a folder and everything in it; False if any of its files are still there.
    OneDrive marks folders read-only, which stops Windows deleting them, so that is cleared
    first. A folder in use for a moment (e.g. syncing) is tried again."""
    def unlock(fn, path, _err):
        os.chmod(path, stat.S_IWRITE)
        fn(path)

    for wait in (0, .3, .6, 1):
        time.sleep(wait)
        try:
            shutil.rmtree(folder, onexc=unlock)
        except OSError:
            pass
        if not folder.exists():
            return True
    return not any(not p.is_dir() for p in folder.rglob("*"))


def clear_empty_templates(root: Path) -> None:
    """Remove folders left behind by deleted templates: only ones with no files in them."""
    tdir = templates_dir(root)
    for p in list(tdir.iterdir()) if tdir.is_dir() else []:
        try:
            inside = list(p.rglob("*")) if p.is_dir() else [p]
            if any(not q.is_dir() for q in inside):
                continue
            for d in sorted(inside, key=lambda q: len(q.parts), reverse=True) + [p]:
                os.chmod(d, stat.S_IWRITE)
                d.rmdir()  # never deletes a file: it fails if the folder isn't empty
        except OSError:
            pass  # still in use: tried again at the next start


def ensure_templates(root: Path) -> None:
    """A data folder with no Templates folder gets the starter templates.
    Once the folder exists it is yours: nothing is re-added."""
    tdir = templates_dir(root)
    if tdir.exists() or not STARTER_TEMPLATES.is_dir():
        return
    try:
        shutil.copytree(STARTER_TEMPLATES, tdir)
    except OSError:
        pass


def uid() -> str:
    return uuid.uuid4().hex[:8]


def ensure_ids(data: dict) -> None:
    for room in data["rooms"]:
        room.setdefault("id", uid())
        if "tag" not in room and model.looks_like_room(room.get("name", "")):
            room["tag"] = room["name"].strip()  # rooms older versions made from tags
        for ph in room["photos"]:
            ph.setdefault("id", uid())
    for doc in data["files"]["product_docs"]:
        doc.setdefault("id", uid())


def move_folder(src: Path, dst: Path) -> str:
    """Rename or move a project's folder. '' when it worked, else what to tell the user."""
    for wait in (0, .3, .6, 1):  # OneDrive can hold a folder for a moment while it syncs
        time.sleep(wait)
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.rename(dst)
            return ""
        except OSError:
            pass
    return ("Windows wouldn't move the folder. One of its files may be open in another program: close it "
            "and try again.")


def close_project() -> None:
    st.session_state.folder = None
    st.session_state.data = None
    st.session_state.last_build = None


def open_project(folder: Path) -> bool:
    """Load a project. If its file can't be read, nothing is opened and damaged_page() takes over."""
    file = Path(folder) / model.PROJECT_FILE
    try:
        with safety.LOCK:
            data = model.load(folder)
            before = yaml.safe_dump(data, sort_keys=False)
            ensure_ids(data)
            model.tidy_review(data)
            saved = yaml.safe_dump(data, sort_keys=False)
            if saved != before:  # save new ids now, so every window uses the same ones
                model.save(folder, data)
            disk = safety.stamp(file)
    except (safety.Damaged, OSError) as e:
        close_project()
        st.session_state.unreadable = {"folder": str(folder), "why": str(e),
                                       "damaged": isinstance(e, safety.Damaged)}
        return False
    st.session_state.unreadable = None
    st.session_state.lost = None
    st.session_state.clashes = []
    st.session_state.folder = str(folder)
    st.session_state.data = data
    st.session_state.saved = saved
    st.session_state.disk = disk  # to notice changes made in another window
    st.session_state.gen = st.session_state.get("gen", 0) + 1  # fresh widget keys
    st.session_state.last_build = None
    st.session_state.prev_data = None
    st.session_state.highlights = {}
    return True


def restore_picker(folder: Path, key: str) -> None:
    """Choose one of the project's backups and put it back."""
    found = model.project_backups(folder)
    if not found:
        st.caption("This project has no backups yet.")
        return
    pick = st.selectbox("Backup from", found, format_func=safety.backup_label, key=f"{key}.pick")
    if st.button("Restore this backup", key=f"{key}.go"):
        try:
            model.restore_backup(folder, pick)
        except safety.Damaged:
            st.error("That backup can't be read either. Try an older one.")
        except OSError as e:
            st.error(f"Couldn't restore it: {e}")
        else:
            open_project(folder)
            st.session_state.page = "project"
            st.session_state.close_menus = True
            st.session_state.toast = f"Restored the backup from {safety.backup_label(pick)}."
            st.rerun()


def damaged_page() -> None:
    """Shown in place of a project whose file can't be read."""
    bad = st.session_state.unreadable
    folder = Path(bad["folder"])
    st.header(folder.name)
    if bad["damaged"]:
        st.error("This project's file is damaged, so it can't be opened. Its photos and PDFs aren't affected. "
                 "Pick a backup to go back to; the damaged file is kept in the project's backups folder.")
        restore_picker(folder, "damaged")
    else:
        st.error("This project's file couldn't be opened just now. OneDrive or another program may be using it.")
        if st.button("Try again", key="damaged.retry"):
            open_project(folder)
            st.rerun()
    if st.button("📂 Open project folder", key="damaged.folder"):
        open_in_explorer(folder)
    st.caption(md_escape(bad["why"]))


def lost_page(folder: Path) -> None:
    """Shown when the open project's file has gone from its folder."""
    st.header(folder.name)
    st.error("This project isn't in its folder any more. It may have been renamed, moved or deleted in another "
             "window or in File Explorer. Nothing you typed has been lost yet.")
    st.caption(f"It was in `{folder}`. If it was renamed or moved, close it here and open it again under "
               "**Open a project**.")
    c1, c2, _ = st.columns([2, 3, 3])
    c1.button("Close this project", type="primary", key="lost.close", width="stretch", on_click=close_project)
    if c2.button("Save it here again", key="lost.save", width="stretch",
                 help="Saves the text again in the same place. Photos and PDFs that went with the folder "
                      "aren't brought back."):
        try:
            model.save(folder, st.session_state.data)
        except OSError as e:
            st.error(f"Couldn't save it: {e}")
        else:
            open_project(folder)
            st.rerun()


def clash_label(data: dict, path: str) -> str:
    """'rooms.ab12.notes' -> 'Room R101: notes'."""
    parts = [q for q in path.split(".") if q]
    where, what = parts[0] if parts else "", (parts[-1] if parts else "").replace("_", " ")
    if where == "rooms" and len(parts) > 2:
        return f"{model.review_label(data, 'room:' + parts[1])}: {what}"
    names = {"project": "Project", "timeline": "Timeline", "scope": "Details", "files": "Files",
             "submission": "Contact"}
    return f"{names.get(where, where)}: {what}" if len(parts) > 1 else names.get(where, where)


def K(name: str) -> str:
    """Widget key, unique per opened project."""
    return f"{st.session_state.gen}:{name}"


def _bound(k, label, get, set_, area=False, height=None, help=None, placeholder=None,
           on_change=None, args=None, label_visibility="visible"):
    if k not in st.session_state:
        st.session_state[k] = get() or ""
    if area:
        val = st.text_area(label, key=k, height=height, help=help, placeholder=placeholder,
                           on_change=on_change, args=args, label_visibility=label_visibility)
    else:
        val = st.text_input(label, key=k, help=help, placeholder=placeholder,
                            on_change=on_change, args=args, label_visibility=label_visibility)
    set_(val)
    return val


def field(obj: dict, key: str, label: str, wkey: str, area=False, height=None, help=None,
          placeholder=None, **kw):
    return _bound(K(wkey), label, lambda: obj.get(key, ""), lambda v: obj.__setitem__(key, v),
                  area, height, help, placeholder, **kw)


BULLET_HINT = "One bullet per line. Start a line with - to make it a sub-bullet of the line above."

CEILING_TYPES = ["Suspended (acoustic ceiling tile)", "Hard ceiling", "Open structure"]  # AVIXA terms
TILE_SIZES = ["2' x 2'", "2' x 4'"]
FLOOR_TYPES = ["Carpet", "Tile", "Raised access floor", "Concrete"]


def choice_field(obj: dict, key: str, label: str, options: list[str], wkey: str,
                 blank_label: str = "Not specified", help: str | None = None) -> None:
    """Dropdown of common values, with 'Other' to type your own."""
    other = "Other (type it)"
    cur = (obj.get(key) or "").strip()
    sk, tk = K(wkey), K(wkey + ".other")
    if sk not in st.session_state:
        st.session_state[sk] = cur if cur in options else (other if cur else "")
        st.session_state[tk] = "" if cur in options else cur
    choice = st.selectbox(label, [""] + options + [other], key=sk, help=help,
                          format_func=lambda o: o or blank_label)
    if choice == other:
        obj[key] = st.text_input(f"{label}: other", key=tk, label_visibility="collapsed",
                                 placeholder="Type the type").strip()
    else:
        obj[key] = choice


def date_box(data: dict, m: dict, fld: str, label: str, wkey: str, **kw) -> None:
    """A date field that always shows the project's value, so the same date
    typed on the Project tab or the Timeline tab stays the same in both."""
    k = K(wkey)
    st.session_state[k] = m.get(fld, "") or ""

    def changed():
        v = (st.session_state.get(k) or "").strip()
        if fld == "date" and m.get("key") in model.LINKED:
            m["date"] = v
            m["linked"] = not v or v == model.linked_value(data["timeline"]["phases"], m["key"])
        else:
            m[fld] = v
        model.sync_dates(data)

    st.text_input(label, key=k, on_change=changed, **kw)


def link_note(data: dict, m: dict, wkey: str) -> None:
    """Under a linked date: what it follows, or a button to follow it again."""
    src = model.LINK_HELP[m["key"]]
    if m.get("linked", True):
        st.caption(f"🔗 Follows {src}")
    else:
        def relink():
            m["linked"] = True
            model.sync_dates(data)

        st.button("↺ Link to " + src, key=K(wkey + ".relink"), on_click=relink, type="tertiary",
                  help="Go back to filling this date in automatically.")


def rename_room(room: dict, wkey: str) -> None:
    """A room renamed on the Rooms tab is renamed in the Project tab's room tags too."""
    old, new = (room.get("name") or "").strip(), (st.session_state.get(wkey) or "").strip()
    data = st.session_state.data
    tags = data["project"].get("room_list") or []
    room["name"] = new
    if new:
        room["tag"] = new
    if old and new and old != new:
        tags = [new if t == old else t for t in tags]
        if new not in tags and model.looks_like_room(new):
            tags.append(new)
    data["project"]["room_list"] = tags
    st.session_state[K("p.roomtags")] = list(tags)


def unused_photos(data: dict) -> list[str]:
    """Photos in the project folder that no room uses any more (removed earlier)."""
    pdir = Path(st.session_state.folder) / "files" / "photos"
    if not pdir.is_dir():
        return []
    used = {ph["path"] for r in data["rooms"] for ph in r.get("photos", [])}
    rels = [f"files/photos/{f.name}" for f in sorted(pdir.iterdir()) if f.is_file()]
    return [r for r in rels if r not in used]


def same_photo(new: Path) -> str:
    """If an identical photo is already in the project folder, delete the new copy
    and return the existing one's path; else the new file's path."""
    folder = Path(st.session_state.folder)
    data_ = new.read_bytes()
    for f in new.parent.iterdir():
        if f != new and f.is_file() and f.stat().st_size == len(data_) and f.read_bytes() == data_:
            new.unlink()
            return f.relative_to(folder).as_posix()
    return new.relative_to(folder).as_posix()


def unique_path(folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stem, suffix = Path(name).stem, Path(name).suffix
    p = folder / f"{stem}{suffix}"
    n = 2
    while p.exists():
        p = folder / f"{stem} ({n}){suffix}"
        n += 1
    return p


def save_upload(upload, subdir: str) -> str:
    folder = Path(st.session_state.folder)
    dst = unique_path(folder / "files" / subdir, upload.name)
    dst.write_bytes(upload.getbuffer())
    return dst.relative_to(folder).as_posix()


def bump(name: str) -> None:
    """Reset a file uploader after its files have been taken in."""
    st.session_state[f"up:{name}"] = st.session_state.get(f"up:{name}", 0) + 1


def uploader(label, name, types, multiple=True, help=None):
    key = f"{st.session_state.gen}:up:{name}:{st.session_state.get(f'up:{name}', 0)}"
    return st.file_uploader(label, type=types, accept_multiple_files=multiple, key=key, help=help)


SAVED_SLOTS = [("bom", "Bill of Materials"), ("drawings", "Line Drawings"),
               ("architectural", "Architectural Drawings"), ("product_docs", "Product Documentation")]


def saved_dir(slot: str) -> Path:
    return Path(st.session_state.lib_root) / model.SAVED_FILES / slot


def saved_files(slot: str) -> list[Path]:
    d = saved_dir(slot)
    return sorted((p for p in d.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"),
                  key=lambda p: p.name.lower()) if d.is_dir() else []


def _file_refs(data: dict) -> list[str]:
    f = data["files"]
    return ([r for k in ("bom", "drawings", "architectural") for r in f[k]]
            + [d_["path"] for d_ in f["product_docs"]])


def delete_popover(host, key: str, help: str | None = None):
    """The 🗑️ button that asks first. Each has its own open/closed state: without it, the question
    stayed open after a delete and moved on to the next item in the list."""
    return host.popover("🗑️", help=help, key=key + ".ask", on_change="rerun")


def delete_file(lst: list, i: int, field_name: str | None) -> None:
    """🗑️ popover: take the file out of the project and delete it from the project folder."""
    rel = lst[i] if field_name is None else lst[i][field_name]
    with delete_popover(st, K(f"del.{rel}"), "Delete this file"):
        st.write(f"Delete **{Path(rel).name}**? It comes out of the packet and is deleted from "
                 "the project folder. Your original file elsewhere is not touched.")
        if st.button("Yes, delete", key=K(f"del.{rel}"), type="primary"):
            folder = Path(st.session_state.folder)
            lst.pop(i)
            p = (folder / rel).resolve()
            if (rel not in _file_refs(st.session_state.data) and p.is_file()
                    and folder.resolve() in p.parents):
                p.unlink()
            st.session_state.toast = f"Deleted {Path(rel).name}."
            st.rerun()


def star_file(rel: str, slot: str) -> None:
    """⭐ copies a project file into Saved Files so other projects can pick it."""
    def save():
        src = Path(st.session_state.folder) / rel
        dst = saved_dir(slot) / Path(rel).name
        if dst.exists():
            st.session_state.toast = f"{dst.name} is already in your saved files."
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            st.session_state.toast = f"Saved {dst.name} for reuse (⚙️ Settings > Saved files)."
    st.button("⭐", key=K(f"star.{rel}"), on_click=save,
              disabled=not (Path(st.session_state.folder) / rel).exists(),
              help="Save a copy to your saved files, so you can add it to other projects "
                   "without searching for it")


def add_from_saved(slot: str, subdir: str, lst: list, docs: bool = False) -> None:
    """Pick files from Saved Files and copy them into this project."""
    avail = saved_files(slot)
    if not avail:
        return
    ck = f"sv:{slot}"
    a1, a2 = st.columns([5, 1], vertical_alignment="bottom")
    pick = a1.multiselect("Add from your saved files", [p.name for p in avail],
                          key=K(f"sv.{slot}.{st.session_state.get(ck, 0)}"),
                          placeholder="Choose saved files")
    if a2.button("Add", key=K(f"sv.{slot}.add"), disabled=not pick):
        folder = Path(st.session_state.folder)
        for name in pick:
            dst = unique_path(folder / "files" / subdir, name)
            shutil.copy2(saved_dir(slot) / name, dst)
            rel = dst.relative_to(folder).as_posix()
            lst.append({"id": uid(), "path": rel, "label": Path(name).stem} if docs else rel)
        st.session_state[ck] = st.session_state.get(ck, 0) + 1
        st.rerun()


def render_saved_files() -> None:
    """Settings > Saved files: the files you reuse across projects."""
    st.caption(f"Files you use often, saved in `{Path(st.session_state.lib_root) / model.SAVED_FILES}` "
               "so they travel with your projects. Add them to a project from the Files tab "
               "with **Add from your saved files**, or save a project's file here with its ⭐ "
               "button.")
    for slot, label in SAVED_SLOTS:
        files = saved_files(slot)
        note = count_note([p.stat().st_size for p in files])
        with st.container(border=True):
            st.markdown(f"##### {label}" + (f" :gray[{note}]" if note else ""))
            for p in files:
                c1, c2 = st.columns([8, 1], vertical_alignment="center")
                file_link(c1, p, p.stat().st_size, f"svopen.{slot}.{p.name}")
                with delete_popover(c2, f"svdel.{slot}.{p.name}", "Delete this saved file"):
                    st.write(f"Delete **{p.name}** from your saved files? Projects that already "
                             "use it keep their own copy.")
                    if st.button("Yes, delete", key=f"svdel.{slot}.{p.name}", type="primary"):
                        p.unlink(missing_ok=True)
                        st.session_state.toast = f"Deleted {p.name} from your saved files."
                        st.rerun()
            uk = f"svup.{slot}.{st.session_state.get(f'svup:{slot}', 0)}"
            ups = st.file_uploader(f"Add {label} PDF(s)", type=["pdf"], accept_multiple_files=True,
                                   key=uk)
            if ups:
                for up in ups:
                    unique_path(saved_dir(slot), up.name).write_bytes(up.getbuffer())
                st.session_state[f"svup:{slot}"] = st.session_state.get(f"svup:{slot}", 0) + 1
                st.rerun()


def pick_df(items: list, sel: list, shorts: dict | None = None):
    """Pick-list table rows; typed so an empty list (e.g. a new Buildings list) still edits.
    With shorts (the Buildings list), a Short name column too."""
    import pandas as pd
    df = pd.DataFrame({"item": pd.array([str(i) for i in items], dtype="string"),
                       "delete": pd.array([bool(x) for x in sel], dtype="bool")})
    if shorts is not None:
        df["short"] = pd.array([shorts.get(str(i), "") for i in items], dtype="string")
    return df


def fsize(n: int) -> str:
    """File size the way Windows shows it, e.g. 2.4 MB."""
    for unit in ("bytes", "KB", "MB"):
        if n < 1024 or unit == "MB":
            return f"{n:,} bytes" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def _size(rel: str) -> int:
    p = Path(st.session_state.folder) / rel
    return p.stat().st_size if p.is_file() else 0


def md_escape(t: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|~<>$:])", r"\\\1", t)


def count_note(sizes: list[int]) -> str:
    n = len(sizes)
    return f"({n} file{'s' if n != 1 else ''}, {fsize(sum(sizes))})" if n else ""


def rename_file(lst: list, i: int, field_name: str | None, exists: bool) -> None:
    """✏️ popover to rename an uploaded file (in the project folder) and its entry."""
    rel = lst[i] if field_name is None else lst[i][field_name]
    cur = Path(rel)
    with st.popover("✏️", help="Rename this file", disabled=not exists):
        nk = K(f"ren.{rel}")
        new = st.text_input("New file name", value=cur.stem, key=nk)
        stem = re.sub(r'[<>:"/\\|?*]+', "", new.strip())
        stem = stem[:-4] if stem.lower().endswith(".pdf") else stem
        stem = stem.strip(" .")
        target = cur.with_name(stem + cur.suffix) if stem else None
        folder_ = Path(st.session_state.folder)
        clash = target is not None and target != cur and (folder_ / target).exists()
        if clash:
            st.warning("A file with that name is already here.")

        def do():
            try:
                (folder_ / cur).rename(folder_ / target)
            except OSError as e:
                st.session_state.toast = f"Couldn't rename (is the file open somewhere?): {e}"
                return
            if field_name is None:
                lst[i] = target.as_posix()
            else:
                lst[i][field_name] = target.as_posix()
            st.session_state.toast = f"Renamed to {target.name}."

        st.button("Rename", key=K(f"ren.{rel}.go"), on_click=do,
                  disabled=target is None or target == cur or clash)


@st.fragment(run_every=10)
def last_saved(folder: Path) -> None:
    """'Saved 11:52 AM (3 minutes ago)', refreshed every few seconds."""
    import datetime as _dt
    f = folder / model.PROJECT_FILE
    if not f.exists():
        return
    t = _dt.datetime.fromtimestamp(f.stat().st_mtime)
    now = _dt.datetime.now()
    clock = t.strftime("%I:%M %p").lstrip("0")
    when = clock if t.date() == now.date() else f"{t.strftime('%b')} {t.day}, {clock}"
    mins = int((now - t).total_seconds() // 60)
    if mins < 1:
        ago = "just now"
    elif mins < 60:
        ago = f"{mins} minute{'s' if mins != 1 else ''} ago"
    elif mins < 60 * 24:
        h = mins // 60
        ago = f"{h} hour{'s' if h != 1 else ''} ago"
    else:
        d = mins // (60 * 24)
        ago = f"{d} day{'s' if d != 1 else ''} ago"
    st.caption(f"Saved {when} ({ago})")


def move_selected(items: list, sel: list, delta: int) -> tuple[list, list]:
    """Move the ticked items one step up (-1) or down (+1), keeping their order."""
    items, sel = list(items), list(sel)
    rng = range(1, len(items)) if delta < 0 else range(len(items) - 2, -1, -1)
    for i in rng:
        j = i + delta
        if sel[i] and not sel[j]:
            items[i], items[j] = items[j], items[i]
            sel[i], sel[j] = sel[j], sel[i]
    return items, sel


def move(lst: list, i: int, delta: int) -> None:
    j = i + delta
    if 0 <= j < len(lst):
        lst[i], lst[j] = lst[j], lst[i]


def open_in_explorer(path: Path) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as e:  # noqa: BLE001
        st.error(f"Couldn't open {path}: {e}")


def file_link(host, path: Path, size: int, key: str) -> None:
    """A file's name as a link that opens it in the computer's own program, with its size."""
    st.html("""<style>
[class*="st-key-flink_"] button { text-align: left; }
[class*="st-key-flink_"] button p { font-weight: 500; text-decoration: underline;
  overflow-wrap: anywhere; }
</style>""")
    with host.container(key=f"flink_{key}", horizontal=True, gap="xsmall", vertical_alignment="center"):
        st.button(md_escape(path.name), key=key, type="tertiary", icon="📄", help="Open this file",
                  wrap=True, on_click=open_in_explorer, args=(path,))
        st.caption(f"· {fsize(size)}", width="content")


TAB_LABELS = ["1 · Project", "2 · Timeline", "3 · Details", "4 · Rooms", "5 · Files", "6 · Build"]


def go_tab(label: str) -> None:
    st.session_state.main_tabs = label
    st.session_state.gen = st.session_state.get("gen", 0) + 1  # see _tab_switched
    st.session_state.scroll_top = True


def link_line(key: str, before: str, link: str, **kw) -> None:
    """A caption where only the place it names (link) is a link; kw goes to the button."""
    st.html("""<style>
[class*="st-key-lnk_"] { gap: 0 !important; }
[class*="st-key-lnk_"] > :first-child { margin-right: .25rem; }
[class*="st-key-lnk_"] button { padding: 0; min-height: 0; border: 0; }
[class*="st-key-lnk_"] button p { font-size: .875rem; text-decoration: underline; }
</style>""")
    with st.container(key=f"lnk_{key}", horizontal=True, gap=None, vertical_alignment="center"):
        st.caption(before, width="content")
        st.button(link, key=f"golink.{key}", type="tertiary", **kw)


def nav(i: int) -> None:
    """Back / Next buttons, pinned to the bottom of the window (styled in STICKY_JS)."""
    b, _, n = st.container(key=f"navbar_{i}").columns([2, 1, 2])
    if i > 0:
        b.button(f"← Back: {TAB_LABELS[i - 1].split(' · ')[1]}", key=f"nav.back.{i}",
                 on_click=go_tab, args=(TAB_LABELS[i - 1],), width="stretch")
    if i < len(TAB_LABELS) - 1:
        n.button(f"Next: {TAB_LABELS[i + 1].split(' · ')[1]} →", key=f"nav.next.{i}",
                 on_click=go_tab, args=(TAB_LABELS[i + 1],), type="primary", width="stretch")


SCROLL_MEMORY_JS = """<script>
  // Remember how far down the project page is scrolled (only while a project's tabs are on
  // screen), so coming back from Settings can return to the same spot.
  const doc = window.parent.document, win = doc.defaultView;
  // A listener stops working when the frame it came from is removed (as when Defaults opens),
  // so put in a fresh one each time.
  if (win.__rfpScrollSave) doc.removeEventListener('scroll', win.__rfpScrollSave, true);
  win.__rfpScrollSave = (e) => {
    const m = doc.querySelector('[data-testid="stMain"]');
    if (m && e.target === m && doc.querySelector('.st-key-main_tabs'))
      win.sessionStorage.setItem('rfpProjectScroll', String(m.scrollTop));
  };
  doc.addEventListener('scroll', win.__rfpScrollSave, true);
</script>"""

RESTORE_SCROLL_JS = """<script>
  const doc = window.parent.document, win = doc.defaultView;
  const want = Number(win.sessionStorage.getItem('rfpProjectScroll') || 0);
  let tries = 0, settled = 0, mine = false;
  // the moment you scroll, click or type yourself, leave the page alone
  for (const ev of ['wheel', 'mousedown', 'keydown', 'touchstart'])
    doc.addEventListener(ev, () => { mine = true; }, {capture: true, once: true, passive: true});
  (function go() {  // the page fills in over a moment and can shift, so hold the spot until it's steady
    if (mine) return;
    const m = doc.querySelector('[data-testid="stMain"]');
    if (m && Math.abs(m.scrollTop - want) >= 5) { settled = 0; m.scrollTo({top: want, behavior: 'instant'}); }
    if (m && Math.abs(m.scrollTop - want) < 5) settled++;
    if (settled < 12 && ++tries < 60) setTimeout(go, 100);
  })();
</script>"""


SHOW_RESULT_JS = """<script>
  // STAMP (so that it runs again for each build)
  // Scroll to the end of the Build tab, and stay there while the message and buttons fill in.
  const doc = window.parent.document;
  let tries = 0, mine = false;
  for (const ev of ['wheel', 'mousedown', 'keydown', 'touchstart'])
    doc.addEventListener(ev, () => { mine = true; }, {capture: true, once: true, passive: true});
  (function go() {
    const m = doc.querySelector('[data-testid="stMain"]');
    if (mine || !m) return;
    m.scrollTo({top: m.scrollHeight, behavior: 'instant'});
    if (++tries < 12) setTimeout(go, 100);
  })();
</script>"""


OUTER_BOX_JS = """<script>
  // Boxes that are not inside another box get a darker border (CSS class rfp-outer);
  // boxes inside boxes keep the light one.
  const doc = window.parent.document, win = doc.defaultView;
  {
    // a fresh watcher each time: one from a removed frame no longer works
    if (win.__rfpOuterWatch) win.__rfpOuterWatch.disconnect();
    let queued = false;
    const mark = () => {
      queued = false;
      const boxes = [...doc.querySelectorAll('details, [data-testid="stVerticalBlock"]')]
        .filter(e => parseFloat(win.getComputedStyle(e).borderTopWidth) > 0);
      for (const e of boxes)
        e.classList.toggle('rfp-outer', !boxes.some(o => o !== e && o.contains(e)));
    };
    const later = () => { if (!queued) { queued = true; win.setTimeout(mark, 150); } };
    win.__rfpOuterWatch = new win.MutationObserver(later);
    win.__rfpOuterWatch.observe(doc.body, {childList: true, subtree: true});
    later();
  }
</script>"""


JUMP_JS = """<script>
  // Scroll to a section (by its Review tick), opening it if collapsed; the tab fills in
  // over a moment, so keep trying until the section is there.
  const doc = window.parent.document, win = doc.defaultView;
  let tries = 0, settled = 0;
  (function go() {
    const flag = doc.querySelector('.st-key-revflag_SLUG, .st-key-revinl_SLUG');
    const m = doc.querySelector('[data-testid="stMain"]');
    if (flag && m) {
      let box = flag.closest('[data-testid="stExpander"]') || flag;
      if (flag.className.includes('revinl_')) {  // a sub-section: its own bordered box
        let e = flag.parentElement;
        while (e && !(e.getAttribute('data-testid') === 'stVerticalBlock'
                      && parseFloat(win.getComputedStyle(e).borderTopWidth) > 0)) e = e.parentElement;
        if (e) box = e;
      }
      const det = flag.closest('details');
      if (det && !det.open) det.querySelector('summary').click();
      const cs = win.getComputedStyle(doc.documentElement);
      const pinned = parseFloat(cs.getPropertyValue('--projhead-h') || 0)
                   + parseFloat(cs.getPropertyValue('--tabbar-h') || 0) + 80;
      const off = box.getBoundingClientRect().top - pinned;
      if (Math.abs(off) >= 5) { settled = 0; m.scrollTo({top: m.scrollTop + off, behavior: 'instant'}); }
      // the tab keeps filling in for a moment (and can jump back to the top), so keep the
      // section in place for about 3 seconds
      if (Math.abs(box.getBoundingClientRect().top - pinned) < 5) settled++;
      if (settled >= 12 || ++tries >= 60) return;
      win.setTimeout(go, 100);
      return;
    }
    if (++tries < 50) win.setTimeout(go, 100);
  })();
</script>"""


def review_slug(label: str) -> str:
    return re.sub(r"\W", "_", label)


def scroll_to_top_if_asked() -> None:
    st.iframe(OUTER_BOX_JS, height=1)
    jump = st.session_state.pop("jump_to", None)
    if jump:
        st.iframe(JUMP_JS.replace("SLUG", jump), height=1)
        st.iframe(SCROLL_MEMORY_JS, height=1)
        return
    if st.session_state.pop("restore_scroll", False):
        st.iframe(RESTORE_SCROLL_JS, height=1)
        st.iframe(SCROLL_MEMORY_JS, height=1)
        return
    st.iframe(SCROLL_MEMORY_JS, height=1)
    if st.session_state.pop("scroll_top", False):
        st.iframe("""<script>
          const doc = window.parent.document;
          for (const el of [doc.querySelector('[data-testid="stMain"]'),
                            doc.querySelector('section.main'), doc.scrollingElement]) {
            if (el) el.scrollTo({top: 0, behavior: 'instant'});
          }
        </script>""", height=1)


def item_label(item: str) -> str:
    lines = item.splitlines()
    extra = f"  (+{len(lines) - 1} sub-bullet{'s' if len(lines) > 2 else ''})" if len(lines) > 1 else ""
    return lines[0] + extra


def picker(lib: dict, section: str, widget_key: str) -> None:
    """'Add from your list' and 'Save new lines to library' under a Scope box."""
    items = lib["picklists"].setdefault(section, [])
    pk = K(f"pick.{section}")
    c1, c2, c3 = st.columns([4, 1, 2], vertical_alignment="bottom")
    with c1:
        st.multiselect(f"Add from your {section} list", items, key=pk, format_func=item_label,
                       placeholder="Choose items")

    def add():
        cur = st.session_state.get(widget_key, "").rstrip()
        have = {library._norm(i) for i in library.split_items(cur)}
        new = [i for i in st.session_state.get(pk, []) if library._norm(i) not in have]
        st.session_state[widget_key] = (cur + "\n" if cur and new else cur) + "\n".join(new)
        st.session_state[pk] = []

    def save_back():
        new_items = library.split_items(st.session_state.get(widget_key, ""))
        lib["picklists"][section], added = library.merge_items(items, new_items)
        st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1
        st.session_state.toast = (f"Added {added} item{'s' if added != 1 else ''} to your "
                                  f"{section} list." if added else
                                  f"Everything in this box is already in your {section} list.")

    c2.button("Add", key=K(f"pick.{section}.add"), on_click=add,
              disabled=not st.session_state.get(pk))
    c3.button("Save to my list", key=K(f"pick.{section}.save"), on_click=save_back,
              help=f"Adds any lines in this box that aren't in your {section} list yet.")


@st.cache_data(max_entries=300, show_spinner=False)
def photo_view(path: str, mtime: float, fit: bool, pos: int) -> tuple[bytes, str]:
    """The photo as it prints (cropped to 4:3, small), and which way it is trimmed."""
    del mtime  # only part of the cache key, so a replaced photo gets a fresh view
    im = pages._cropped(Path(path), "fit" if fit else "center", pos=pos)
    with Image.open(path) as raw:
        w, h = ImageOps.exif_transpose(raw).size
    im.thumbnail((640, 640))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue(), pages.crop_direction(w, h)


def qty_table(rows: list, name: str, lib: dict, section: str, installed: bool,
              qty_required: bool, furniture: bool = False) -> None:
    """Editable Qty | Item | Installed table (or Qty | Item | Details | OFE for
    furniture), with the pick list underneath."""
    import pandas as pd

    vk = K(f"tbl.{name}.v")
    v = st.session_state.get(vk, 0)
    base_key = K(f"tbl.{name}.base.{v}")
    if base_key not in st.session_state:  # the editor must start from the same rows each run
        df = pd.DataFrame({
            # text, not a number column: an empty number cell shows a grey "None"
            "qty": pd.array([str(r["qty"]) if r.get("qty") else "" for r in rows], dtype="string"),
            "item": pd.array([r.get("item", "") for r in rows], dtype="string"),
        })
        if installed:
            df["installed"] = pd.array([bool(r.get("installed")) for r in rows], dtype="boolean")
        if furniture:
            df["details"] = pd.array([r.get("details", "") or "" for r in rows], dtype="string")
            df["ofe"] = pd.array([bool(r.get("ofe")) for r in rows], dtype="boolean")
        st.session_state[base_key] = df
    cfg = {"qty": st.column_config.TextColumn("Qty", width=55, validate=r"^\s*\d*\s*$",
                                              help="A whole number" + ("" if qty_required else " (optional)")),
           "item": st.column_config.TextColumn("Item", width="large")}
    if installed:
        cfg["installed"] = st.column_config.CheckboxColumn("Installed?", width=80,
                                                           help="Adds '(installed)' after the item")
    if furniture:
        cfg["details"] = st.column_config.TextColumn(
            "Details", width="large", help="Options, finish, accessories. Separate them with ; "
                                           "and each prints on its own line.")
        cfg["ofe"] = st.column_config.CheckboxColumn("OFE", width=55,
                                                     help="Owner furnished (provided by the college)")
    edited = st.data_editor(st.session_state[base_key], key=K(f"tbl.{name}.ed.{v}"),
                            num_rows="dynamic", width="stretch", column_config=cfg,
                            hide_index=True)
    new_rows = []
    for rec in edited.to_dict("records"):
        item = rec.get("item")
        if item is None or pd.isna(item) or not str(item).strip():
            continue
        q = rec.get("qty")
        q = None if q is None or pd.isna(q) else str(q).strip()
        q = int(q) if q and q.isdigit() and int(q) > 0 else None
        if qty_required and not q:
            q = 1
        row = {"qty": q, "item": str(item).strip()}
        if installed:
            inst = rec.get("installed")
            row["installed"] = False if inst is None or pd.isna(inst) else bool(inst)
        if furniture:
            det, ofe = rec.get("details"), rec.get("ofe")
            row["details"] = "" if det is None or pd.isna(det) else str(det).strip()
            row["ofe"] = False if ofe is None or pd.isna(ofe) else bool(ofe)
        new_rows.append(row)
    rows[:] = new_rows
    if not qty_required:
        st.caption("Qty is optional here.")

    items = lib["picklists"].setdefault(section, [])
    pk = K(f"pick.{section}")
    c1, c2, c3 = st.columns([4, 1, 2], vertical_alignment="bottom")
    c1.multiselect(f"Add from your {section} list", items, key=pk, placeholder="Choose items",
                   format_func=item_label)

    def add():
        have = {r["item"].lower() for r in rows}
        for it in st.session_state.get(pk, []):
            new = model.furniture_row(it) if furniture else {
                "qty": 1 if qty_required else None, "item": it,
                **({"installed": False} if installed else {})}
            if new["item"].lower() not in have:
                rows.append(new)
        st.session_state[pk] = []
        st.session_state[vk] = v + 1  # rebuild the table with the new rows

    def save_back():
        new = ([model.furniture_item_text(r) for r in rows] if furniture
               else library.strip_qty([r["item"] for r in rows]))
        lib["picklists"][section], added = library.merge_items(items, new)
        st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1
        st.session_state.toast = (f"Added {added} item{'s' if added != 1 else ''} to your "
                                  f"{section} list." if added else
                                  f"Everything in this table is already in your {section} list.")

    c2.button("Add", key=K(f"pick.{section}.add"), on_click=add, disabled=not st.session_state.get(pk))
    c3.button("Save to my list", key=K(f"pick.{section}.save"), on_click=save_back,
              help=f"Adds any items in this table that aren't in your {section} list yet "
                   "(without quantities).")


def render_templates(lib: dict, root: Path) -> None:
    """Settings > Templates: one row per template, to make it the default, edit it or delete it."""
    tpls = list_templates(root)
    st.caption("The default is chosen automatically for new projects. To save a new template, open "
               "a project and use **Project actions > 💾 Save as template** in the sidebar.",
               help=f"Templates are saved in `{templates_dir(root)}`.")
    if st.session_state.get("tpl_left"):
        st.warning(st.session_state.pop("tpl_left"))
    if not tpls:
        st.info("No templates yet. New projects start from Blank.")
        return
    names = [p.name for p in tpls]
    if (lib.get("default_template") or "") not in names:
        lib["default_template"] = ""

    def pick(name):
        lib["default_template"] = name

    def start_edit(name):
        open_project(templates_dir(root) / name)
        st.session_state.page = "project"
        st.session_state.main_tabs = TAB_LABELS[0]
        close_settings()
        st.session_state.settings_rerun_app = True  # the popup alone reruns otherwise

    def do_delete(name):
        st.session_state[f"tpl_del.{name}.ask"] = False  # close the question
        folder = templates_dir(root) / name
        if remove_folder(folder):
            st.session_state.toast = f"Deleted template '{name}'."
        else:
            st.session_state.tpl_left = (
                f"Some files of the template '{name}' couldn't be deleted; one may be open "
                f"in another program. Close it, then delete the folder `{folder}`.")
        if lib.get("default_template") == name and not (folder / model.PROJECT_FILE).exists():
            lib["default_template"] = ""

    with st.container(border=True):
        cols = [7, 1, 1, 1]
        st.html("""<style>
.st-key-tpl_head { border-bottom: 1px solid rgba(128, 128, 128, .25); padding-bottom: .35rem; }
.st-key-tpl_head [data-testid="stCaptionContainer"] p { white-space: nowrap; }
</style>""")
        with st.container(key="tpl_head"):  # column headings, with a thin line under them
            c1, *heads = st.columns(cols, vertical_alignment="bottom")
            c1.markdown(f"##### Templates :gray[({len(names)})]")
            for col, text in zip(heads, ("Default", "Edit", "Delete")):
                col.caption(text, text_alignment="center")
        for name in ["", *names]:  # "" is Blank: no default template
            on = lib["default_template"] == name
            c1, *rest = st.columns(cols, vertical_alignment="center")
            cd, c2, c3 = (c.container(horizontal_alignment="center") for c in rest)
            label = md_escape(name) or "Blank"
            c1.markdown(f"**{label}**" if on else label)
            with cd:
                st.button("", key=f"tpl_pick.{name}", type="tertiary",
                          icon=f":material/radio_button_{'checked' if on else 'unchecked'}:",
                          on_click=pick, args=(name,))
            if not name:
                continue
            # no hover tips on these rows: they covered the row above, and the headings name them
            c2.button("✏️", key=f"tpl_edit.{name}", on_click=start_edit, args=(name,))
            with delete_popover(c3, f"tpl_del.{name}"):
                st.write(f"Delete the template **{md_escape(name)}**? Projects already made from it are "
                         "not affected. This can't be undone.")
                st.button("Yes, delete", key=f"tpl_del.{name}", type="primary",
                          on_click=do_delete, args=(name,))


STICKY_JS = """
<style>
  [data-testid="stLayoutWrapper"]:has(> .st-key-projhead),
  [data-testid="stLayoutWrapper"]:has(> .st-key-libhead) {
    position: sticky; top: 3.75rem; z-index: 90;
    background: var(--app-bg, #fff); padding-bottom: .4rem;
    box-shadow: 0 -3.75rem 0 var(--app-bg, #fff);  /* covers the strip above it too */
  }
  /* smaller tips on the Timeline and Details tabs */
  .st-key-main_tabs [role="tabpanel"][id$="-tabpanel-1"] [data-testid="stAlert"] p,
  .st-key-main_tabs [role="tabpanel"][id$="-tabpanel-2"] [data-testid="stAlert"] p {
    font-size: 0.85rem !important; }
  /* photo cards: small nudge/move buttons that fit narrow columns */
  [class*="st-key-photocard_"] button { padding: 0 .35rem !important; min-width: 0 !important; }
  [class*="st-key-photocard_"] button p { font-size: 1.1rem; line-height: 1; }
  [class*="st-key-photocard_"] [data-testid="stHorizontalBlock"]:has(.stSlider) { gap: .3rem !important; }
  [class*="st-key-photocard_"] [data-testid="stHorizontalBlock"]:has(.stSlider) > [data-testid="stColumn"]:nth-child(2) {
    flex: 1 1 auto !important; width: auto !important; min-width: 0 !important; }
  [class*="st-key-photocard_"] [data-testid="stHorizontalBlock"]:has(.stSlider) > [data-testid="stColumn"]:not(:nth-child(2)) {
    flex: 0 0 auto !important; width: auto !important; }
  [class*="st-key-photocard_"] .stSlider [data-baseweb="slider"] { padding-left: .4rem; padding-right: .4rem; }
  /* a photo's and a room's move and delete buttons, side by side; a line above the room's */
  [class*="st-key-phbtns_"] button { min-width: 2.25rem !important; }
  [class*="st-key-roombtns_"] { border-top: 1px solid rgba(128, 128, 128, .25); padding-top: .9rem; margin-top: .25rem; }
  /* room fields: two to a row when the form is narrow */
  [class*="st-key-roomrow_"] { container-type: inline-size; }
  @container (max-width: 450px) {
    [class*="st-key-roomrow_"] [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; }
    [class*="st-key-roomrow_"] [data-testid="stColumn"] {
      flex: 1 1 40% !important; width: auto !important; min-width: 0 !important; } }
  /* file rows: each button as wide as its icon; the name (and label) take the rest */
  [class*="st-key-frow_"] [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"]) { gap: .35rem !important; }
  [class*="st-key-frow_"] [data-testid="stColumn"] {
    flex: 0 0 auto !important; width: auto !important; min-width: 0 !important; }
  [class*="st-key-frow_"] [data-testid="stColumn"]:first-child,
  [class*="st-key-frow_"] [data-testid="stColumn"]:has(input) { flex: 1 1 7rem !important; }
  [class*="st-key-frow_"] [data-testid="stColumn"]:not(:first-child) button {
    padding: 0 .5rem !important; min-width: 2.25rem !important; }
  /* narrow: the name (and label) on their own lines, the buttons together below */
  [class*="st-key-frow_"] { container-type: inline-size; }
  @container (max-width: 370px) { [class*="st-key-frow_"] [data-testid="stColumn"]:first-child { flex-basis: 100% !important; } }
  @container (max-width: 500px) { [class*="st-key-frow_"] [data-testid="stHorizontalBlock"]:has(input) > [data-testid="stColumn"]:is(:first-child, :has(input)) {
    flex-basis: 100% !important; } }
  /* Back / Next: always at the bottom of the form's side, above the page's scroll area */
  [data-testid="stLayoutWrapper"]:has(> [class*="st-key-navbar_"]) {
    position: fixed !important; bottom: 0; left: var(--nav-left, 0); width: var(--nav-width, 100%) !important;
    z-index: 88; background: var(--app-bg, #fff); border-top: 1px solid rgba(128, 128, 128, .35);
    padding: .6rem var(--nav-pad-right, 1.5rem) .6rem var(--nav-pad-left, 5rem);
  }
  /* just enough room below the last section for that bar, also when tabbing from field to field */
  [data-testid="stMainBlockContainer"]:has([class*="st-key-navbar_"]) { padding-bottom: 5rem !important; }
  [data-testid="stMain"]:has([class*="st-key-navbar_"]) { scroll-padding-bottom: 5rem; }
  .st-key-projhead { gap: .2rem !important; }
  .st-key-projhead h2 { font-size: 1.75rem !important; padding: .4rem 0 .1rem !important; }
  .st-key-projhead [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
  .st-key-projhead [data-testid="stMarkdownContainer"] p { margin: 0; line-height: 1.5; }
  .st-key-main_tabs [role="tablist"], .st-key-libtabs [role="tablist"],
  .st-key-pl_tabs [role="tablist"] {
    position: sticky; top: calc(3.75rem + var(--projhead-h, 0px)); z-index: 89;
    background: var(--app-bg, #fff);
  }
  .st-key-libhead { gap: .2rem !important; }
  .st-key-libhead h2 { font-size: 1.75rem !important; padding: .4rem 0 .6rem !important; }
  /* invisible helper scripts and styles take no room (else each adds a gap) */
  [data-testid="stElementContainer"]:has(> iframe.stIFrame),
  [data-testid="stElementContainer"]:has(> .stHtml):not(:has(> .stHtml > :not(style, script))) {
    display: none !important; }
  /* boxed tabs: each tab a light outlined tab, the open one outlined in the accent color */
  [data-testid="stTabs"] [role="tablist"] { gap: .4rem !important; }
  [data-testid="stTabs"] [role="tab"] {
    border: 1px solid rgba(128,128,128,.4) !important; border-bottom: none !important;
    border-radius: .5rem .5rem 0 0; padding: .35rem 1rem !important;
    background: rgba(128,128,128,.07);
  }
  [data-testid="stTabs"] [role="tab"][aria-selected="true"] {
    background: var(--rfp-primary, #1F3864); border-color: var(--rfp-primary, #1F3864) !important;
    color: #fff !important;
  }
  [data-testid="stTabs"] [role="tab"][aria-selected="true"] p { color: #fff !important; }
  [data-testid="stTabs"] [data-baseweb="tab-highlight"] { display: none !important; }
  [data-testid="stTabs"] [role="tab"][aria-selected="true"] p { font-weight: 700; }
  /* the six project tabs shrink a little, then wrap, rather than being cut off when the form is narrow */
  .st-key-main_tabs [role="tablist"] { container-type: inline-size; flex-wrap: wrap; height: auto !important; overflow: visible !important; gap: min(.4rem, .8cqi) !important; }
  .st-key-main_tabs [role="tab"] { padding: .35rem min(1rem, 1.2cqi) !important; min-width: 0; }
  .st-key-main_tabs [role="tab"] p { font-size: clamp(.75rem, 2.8cqi, .875rem) !important; white-space: nowrap; }
</style>
<script>
(function () {
  const doc = window.parent && window.parent.document ? window.parent.document : document;
  if (doc.defaultView.__projheadWatch) return;
  doc.defaultView.__projheadWatch = true;
  const root = doc.documentElement, win = doc.defaultView;
  // The space the form and the preview share: from the sidebar to the right edge of the window.
  function split() {
    const main = doc.querySelector('[data-testid="stMain"]');
    if (!main || !main.parentElement) return null;
    const edge = main.getBoundingClientRect().left, right = main.parentElement.getBoundingClientRect().right;
    return right - edge > 400 ? {edge, right, left: edge + 80, width: right - edge - 160} : null;
  }
  function update() {
    const app = doc.querySelector('.stApp');
    if (app) {
      const bg = getComputedStyle(app).backgroundColor;
      root.style.setProperty('--app-bg', bg);
      const m = bg.match(/\\d+/g) || [255, 255, 255];
      const lum = 0.299 * m[0] + 0.587 * m[1] + 0.114 * m[2];
      // dimmed background behind the Defaults / Pick Lists / Settings card
      root.style.setProperty('--rfp-backdrop', lum > 128 ? '#C9CFD8' : '#05070A');
      // open tab fill = the theme's primary color (as config.toml), like a selected button
      const cs = getComputedStyle(root);  // Settings > Appearance sets these two
      const pl = cs.getPropertyValue('--rfp-pri-light').trim() || '#1F3864';
      const pd = cs.getPropertyValue('--rfp-pri-dark').trim() || '#4A74B8';
      root.style.setProperty('--rfp-primary', lum > 128 ? pl : pd);
      root.style.setProperty('--rfp-red', lum > 128 ? '#C62828' : '#FF8A80');
    }
    let h = doc.querySelector('.st-key-projhead, .st-key-libhead');
    h = h && (h.closest('[data-testid="stLayoutWrapper"]') || h);  // the pinned part, with the space below the title
    const t = doc.querySelector('.st-key-main_tabs [role="tablist"], .st-key-libtabs [role="tablist"]');
    root.style.setProperty('--projhead-h', (h ? h.offsetHeight : 0) + 'px');
    const sp = doc.querySelector('.pv-anchor') ? split() : null;
    const handle = doc.getElementById('rfp-pv-handle');
    if (sp) {
      // a width you dragged the divider to (fraction of the row for the form), if any
      const frac = parseFloat(win.localStorage.getItem('rfpPvFrac') || '0') || 5 / 9;
      const x = Math.round(sp.left + frac * sp.width);
      root.style.setProperty('--pv-main-w', (x - sp.edge) + 'px');
      root.style.setProperty('--pv-left', x + 'px');
      root.style.setProperty('--pv-width', (sp.right - x) + 'px');
      if (handle) { handle.style.display = 'block'; handle.style.left = x + 'px'; }
    } else if (handle) {
      handle.style.display = 'none';
    }
    root.style.setProperty('--tabbar-h', (t ? t.offsetHeight : 0) + 'px');
    // the Back / Next bar: as wide as the form's side (without its scroll bar), its buttons in line with the form
    const main = doc.querySelector('[data-testid="stMain"]'), form = doc.querySelector('.st-key-main_tabs');
    if (main && form) {
      const m = main.getBoundingClientRect(), f = form.getBoundingClientRect();
      root.style.setProperty('--nav-left', m.left + 'px');
      root.style.setProperty('--nav-width', main.clientWidth + 'px');
      root.style.setProperty('--nav-pad-left', Math.max(0, f.left - m.left) + 'px');
      root.style.setProperty('--nav-pad-right', Math.max(0, m.left + main.clientWidth - f.right) + 'px');
    }
  }
  // Drag the line between the form and the preview to resize them; double-click to reset.
  const handle = doc.createElement('div');
  handle.id = 'rfp-pv-handle';
  handle.title = 'Drag to resize; double-click to reset';
  handle.style.cssText = 'position:fixed;top:3.75rem;bottom:0;width:8px;cursor:col-resize;' +
                         'z-index:96;display:none;';
  doc.body.appendChild(handle);
  handle.addEventListener('mousedown', (e) => {
    e.preventDefault();
    doc.body.style.userSelect = 'none';
    const move = (ev) => {
      const sp = split();
      if (!sp) return;
      const f = Math.min(0.7, Math.max(0.3, (ev.clientX - sp.left) / sp.width));
      win.localStorage.setItem('rfpPvFrac', f.toFixed(3));
      update();
    };
    const up = () => {
      doc.removeEventListener('mousemove', move);
      doc.removeEventListener('mouseup', up);
      doc.body.style.userSelect = '';
    };
    doc.addEventListener('mousemove', move);
    doc.addEventListener('mouseup', up);
  });
  handle.addEventListener('dblclick', () => { win.localStorage.removeItem('rfpPvFrac'); update(); });
  // A tab switch changes thousands of elements; measure at most once per screen refresh.
  let queued = false;
  const schedule = () => {
    if (queued) return;
    queued = true;
    win.requestAnimationFrame(() => { queued = false; update(); });
  };
  new MutationObserver(schedule).observe(doc.body, {childList: true, subtree: true});
  doc.defaultView.addEventListener('resize', schedule);
  doc.defaultView.setInterval(schedule, 700);  // a light/dark switch changes no elements, so poll too
  update();
})();
</script>
"""


PANEL_CSS = """<style>
  /* boxes that hold other boxes: a slightly darker border (marked by OUTER_BOX_JS) */
  .rfp-outer { border-color: color-mix(in srgb, currentColor 42%, transparent) !important; }
  div[data-testid="stExpander"]:has(.room-anchor) > details > summary p {
    font-size: 1.25rem; font-weight: 700;
  }
  /* one size for every section header (subheaders, box headers, panel headers) */
  [data-testid="stMainBlockContainer"] h3, [data-testid="stMainBlockContainer"] h5 {
    font-size: 1.25rem !important; font-weight: 600 !important;
  }
  /* section restore buttons: small, and in the panel's header bar */
  div[data-testid="stExpander"]:has(.room-anchor) { position: relative; }
  div[data-testid="stElementContainer"]:has(> div .room-anchor),
  div[data-testid="stElementContainer"]:has(.room-anchor) { display: none; }
  div[class*="st-key-rsthead_"],
  div[data-testid="stLayoutWrapper"]:has(> div[class*="st-key-rsthead_"]) {
    position: absolute !important; top: 7px; right: 12px; width: auto !important; z-index: 5;
  }
  div[data-testid="stLayoutWrapper"]:has(> div[class*="st-key-rsthead_"]) > div { position: static !important; }
  /* 'Review' tick: small, in the panel's header bar left of the restore button */
  div[class*="st-key-revflag_"],
  div[data-testid="stLayoutWrapper"]:has(> div[class*="st-key-revflag_"]) {
    position: absolute !important; top: 10px; right: 72px; width: auto !important; z-index: 5;
  }
  div[data-testid="stLayoutWrapper"]:has(> div[class*="st-key-revflag_"]) > div { position: static !important; }
  /* no restore button in the panel: the tick goes at the right edge, where that button would be */
  div[data-testid="stExpander"]:not(:has(div[class*="st-key-rsthead_"])) div[class*="st-key-revflag_"],
  div[data-testid="stExpander"]:not(:has(div[class*="st-key-rsthead_"])) div[data-testid="stLayoutWrapper"]:has(> div[class*="st-key-revflag_"]) {
    right: 12px; }
  /* a long header wraps before it reaches the tick (and the restore button) */
  div[data-testid="stExpander"]:has(div[class*="st-key-revflag_"]) > details > summary { padding-right: 6rem; }
  div[data-testid="stExpander"]:has(div[class*="st-key-rsthead_"]) > details > summary { padding-right: 9.5rem; }
  div[class*="st-key-revflag_"] label p, div[class*="st-key-revinl_"] label p {
    font-size: .8rem; color: var(--rfp-red, #C62828); }
  div[class*="st-key-revinl_"] { align-items: flex-end; }
  div[class*="st-key-revinl_"] label p { white-space: nowrap; }
  .st-key-reviewbox { background: rgba(255, 43, 43, .09); border-radius: .5rem;
    padding: .9rem 1rem .6rem; gap: .1rem !important; color: var(--rfp-red, #C62828); }
  .st-key-reviewbox button { color: var(--rfp-red, #C62828) !important; justify-content: flex-start; min-height: 1.8rem; }
  .st-key-reviewbox button:hover { text-decoration: underline; }
  div[class*="st-key-rstbtn_"] button {
    min-height: 1.75rem; height: 1.75rem; padding: 0 0.45rem; font-size: 0.8rem;
  }
</style>"""


BULLETS_TIP = ("**How bullets work:** each line is one bullet; you don't type the bullet "
                "symbol. Start a line with **-** to make it a sub-bullet of the line above "
                "(**--** for a third level). Empty sections are left out of the packet.  \n"
                "**Fill-ins:** {rooms}, {title}, {year}, {fy}, {building}, {building_short}, {quote}, {install} and {handover} "
                "are replaced with this project's details ({fy} is the fiscal-year folder, "
                "blank if none).")
TABLE_TIP = ("**Tables (Furniture, OFE, Deinstallation):** click a cell to edit. Add a row at "
             "the bottom; to delete, select rows on the left and press Delete (or the trash icon).")
DATES_TIP = ("**Dates:** type any wording (e.g. October 2026, 5/17/2027), or leave TBD. Linked "
             "dates fill in from the date they follow until you type over them. Turn on "
             "'Edit bullets' to change a milestone's text.")
DATE_HELP = "Type any wording, e.g. May 17, 2027 or Summer 2027."


def tip(text: str, icon: str = "💡") -> None:
    """A blue how-to box, hidden when tips are turned off in Settings > General."""
    if LIB["general"].get("show_tips", True):
        st.info(text, icon=icon)


LIB_CARD_CSS = """<style>
  .stMain, header[data-testid="stHeader"] { background: var(--rfp-backdrop, #C9CFD8) !important; }
  .stMain .block-container {
    background: var(--app-bg, #fff); border-radius: 14px;
    box-shadow: 0 10px 40px rgba(0, 0, 0, .3);
    max-width: 1100px !important; margin: calc(3.75rem + 1rem) auto 2rem !important;
    padding: 1.25rem 2.5rem 3rem !important;
  }
  [data-testid="stLayoutWrapper"]:has(> .st-key-libhead) {
    box-shadow: none !important; padding: .6rem 0 1rem !important; }
  /* tabs sit just under the pinned title line (incl. its bottom padding), not under it */
  .st-key-libtabs [role="tablist"], .st-key-pl_tabs [role="tablist"] {
    top: calc(3.75rem + var(--projhead-h, 0px) + 1.6rem) !important; }
  .st-key-libhead [data-testid="stColumn"]:last-child { display: flex; justify-content: flex-end; }
  .st-key-libhead [data-testid="stColumn"]:last-child [data-testid="stElementContainer"] { width: auto !important; }
</style>"""


def render_logo(g: dict, root: Path, LK) -> None:
    """Settings > Packet > Logo: one logo for the cover of every project."""
    st.markdown("##### Logo")
    st.caption("Printed at the top of the cover page of every project, up to 3 inches wide and 1 inch "
               "tall. A PNG with a clear background looks best.")
    logo = root / model.LOGO_FILE
    has = logo.is_file()
    if has:
        try:
            st.image(pages.logo_on_paper(logo), width=260)
        except Exception:  # noqa: BLE001
            st.warning("The logo file can't be read. Upload it again.")
    on_key, pos_key = LK("g.logo_on"), LK("g.logo_pos")
    if on_key not in st.session_state:
        st.session_state[on_key] = bool(g.get("logo_on", True))
    if pos_key not in st.session_state:
        st.session_state[pos_key] = g.get("logo_pos") if g.get("logo_pos") in LOGO_POS else "center"
    n = st.session_state.get("logo_up", 0)

    # These run before the popup redraws. The cover preview behind it follows when the popup closes;
    # redrawing the whole app here would scroll the popup back to the top.
    def upload():
        up = st.session_state.get(f"logo_up.{n}")
        if not up:
            return
        try:
            pages.prepare_logo(up, logo)
        except Exception:  # noqa: BLE001
            st.session_state.toast = "That picture couldn't be used. Try another PNG or JPG."
        else:
            g["logo_on"] = st.session_state[on_key] = True
            st.session_state.toast = "Logo saved."
        st.session_state.logo_up = n + 1  # an empty upload box again

    def remove():
        try:
            logo.unlink(missing_ok=True)
            st.session_state.toast = "Logo removed."
        except OSError:
            st.session_state.toast = "The logo couldn't be removed; it may be open in another program."

    def changed():
        g["logo_on"], g["logo_pos"] = st.session_state[on_key], st.session_state[pos_key]

    st.file_uploader("Replace the logo" if has else "Upload a logo", type=["png", "jpg", "jpeg"],
                     key=f"logo_up.{n}", on_change=upload)
    st.toggle("Show logo on the cover", key=on_key, disabled=not has, on_change=changed)
    c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
    c1.selectbox("Position", list(LOGO_POS), key=pos_key, format_func=LOGO_POS.get,
                 disabled=not has or not st.session_state[on_key], on_change=changed)
    c2.button("Remove logo", key="logo_remove", disabled=not has, on_click=remove, width="stretch")


LOGO_POS = {"center": "Top center", "left": "Top left", "right": "Top right"}


def render_library(lib: dict, root: Path, mode: str = "settings", section: str = "") -> None:
    """📝 Defaults / 📋 Pick Lists pages, or one section of the ⚙️ Settings popup (mode
    "settings", section General/Packet/Templates/Saved files/Backups); all edit library.yaml."""
    import pandas as pd
    st.html(PANEL_CSS)
    if mode == "defaults":
        title = "📝 Defaults"
        cap = (f"The wording new projects start with, saved automatically to "
               f"`{root / library.LIB_FILE}` so it travels with your projects. To pull it into "
               "an existing project, use a section's ↩️ button and pick Defaults.")
    elif mode == "picklists":
        title = "📋 Pick Lists"
        cap = (f"Saved automatically to `{root / library.LIB_FILE}`. Changes show up in "
               "every project right away.")
    else:
        title = "⚙️ Settings"
        cap = (f"How the builder works on this PC and for your projects, saved automatically "
               f"to `{root / library.LIB_FILE}`.")
    back = False
    if mode != "settings":  # Settings is a popup with its own title; these two are pages
        # shown as a card over a dimmed background, so these pages read as separate windows
        st.html(LIB_CARD_CSS)
        # title and Back button (one line) stay pinned at the top while scrolling, with the tabs
        with st.container(key="libhead"):
            h1, h2 = st.columns([4, 1], vertical_alignment="center")
            h1.header(title)
            back = h2.button("← Back to project" if st.session_state.get("folder") else "← Back")
        st.html(STICKY_JS, unsafe_allow_javascript=True)
        scroll_to_top_if_asked()
        st.caption(cap)
    if back:
        st.session_state.page = "project"
        if st.session_state.get("return_tab") in TAB_LABELS:  # same tab and spot as before
            st.session_state.main_tabs = st.session_state.return_tab
            st.session_state.restore_scroll = True
        # The project's boxes weren't on screen here, so Streamlit dropped their state;
        # fresh keys make them reload from the project instead of coming back empty.
        st.session_state.gen = st.session_state.get("gen", 0) + 1
        st.rerun()
    LK = lambda n: f"lib{st.session_state.get('lib_gen', 0)}:{n}"  # noqa: E731

    def lfield(obj, key, label, name, area=False, height=None, help=None):
        return _bound(LK(name), label, lambda: obj.get(key, ""),
                      lambda v: obj.__setitem__(key, v), area, height, help)

    def restructure(fn, *args):
        fn(*args)
        st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1

    PICK_KEYS = ("picklists", "building_short")

    def reset_box(kind: str) -> None:
        """Reset the default wording (kind "wording") or the pick lists (kind "picklists")."""
        what = "pick lists" if kind == "picklists" else "default wording"
        ck = f"confirm_reset_{kind}"

        def do_reset():
            fresh = library.default_library(templates_dir(root))
            for k, v in fresh.items():
                if (k in PICK_KEYS) == (kind == "picklists") and k != "default_template":
                    if k == "general":  # only the wording part of general; app settings stay
                        for gk in ("org", "cover_line", "site_walk", "submission_on",
                                   "timeline_note_rough", "timeline_note_firm") + tuple(
                                       f"contact_{f}" for f in ("name", "title", "email", "phone", "notes")):
                            lib["general"][gk] = v.get(gk, "")
                    else:
                        lib[k] = v
            st.session_state[ck] = False
            st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1
            st.session_state.toast = f"The {what} were reset to the built-in starting versions."

        with st.container(border=True):
            st.markdown("##### Reset " + ("Pick Lists" if kind == "picklists" else "Defaults"))
            st.caption(f"Replaces all your {what} with the built-in starting versions. "
                       "Your projects are not changed.")
            if not st.session_state.get(ck):
                st.button(f"Reset {what} to built-in", key=f"reset_{kind}",
                          on_click=lambda: st.session_state.__setitem__(ck, True))
            else:
                st.warning(f"Are you sure? Everything you've added or changed in the {what} will "
                           "be replaced. This can't be undone.")
                a, b, _ = st.columns([2, 1, 3])
                a.button("Yes, reset", type="primary", key=f"reset_{kind}_yes", on_click=do_reset)
                b.button("Cancel", key=f"reset_{kind}_no",
                         on_click=lambda: st.session_state.__setitem__(ck, False))

    # grouped like the project tabs: Project (cover), Timeline, Details
    if mode == "defaults":  # what new projects start with
        with st.container(key="libtabs"):
            tP, t4, tD = st.tabs(["Project", "Timeline", "Details"],
                                 default=st.session_state.get("defaults_tab", "Project"))
        t5 = t6 = tF = t1 = None
    elif mode == "picklists":
        t1 = st.container()
        t5 = t6 = tF = tP = t4 = tD = None
    else:  # how the app works: one section of the Settings popup at a time
        t5, tK, t6, tF, tB = (st.container() if section == name else None
                              for name in ("General", "Packet", "Templates", "Saved files", "Backups"))
        tP = t4 = tD = t1 = None
    if mode != "settings":
        tB = tK = None

    def spanel(title):  # a plain bordered box with a small header, like the rest of these pages
        box = st.container(border=True)
        box.markdown(f"##### {title}")
        return box
    if t6 is not None:
        with t6:
            render_templates(lib, root)
    if tF is not None:
        with tF:
            render_saved_files()
    if t1 is not None:
        with t1:

            def _pl_switched():  # rebuild the table from the saved list, so no edit is lost
                st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1
            pl_tabs = st.tabs(library.PICK_SECTIONS, key="pl_tabs", on_change=_pl_switched)
            sec = next((s_ for s_, t_ in zip(library.PICK_SECTIONS, pl_tabs) if t_.open),
                       library.PICK_SECTIONS[0])
            with pl_tabs[library.PICK_SECTIONS.index(sec)]:  # only the open list is drawn
                tip("These feed the 'Add from your list' pickers on the Details tab (Buildings feeds "
                    "the Building dropdowns on the Project and Rooms tabs). Click an item "
                    "to fix its wording, or type a new one in the empty row at the bottom. Tick items "
                    "to move them up or down or to delete them.")
                items = lib["picklists"].setdefault(sec, [])
                is_bld = sec == "Buildings"
                shorts = lib.setdefault("building_short", {}) if is_bld else None
                base_key = LK(f"pl.{sec}.base")
                if base_key not in st.session_state:
                    st.session_state[base_key] = pick_df(items, [False] * len(items), shorts)
                cfg = {"item": st.column_config.TextColumn("Building" if is_bld else f"{sec} item",
                                                           width="large"),
                       "delete": st.column_config.CheckboxColumn("Select", width=84, pinned=True)}
                if is_bld:
                    cfg["short"] = st.column_config.TextColumn(
                        "Short name (optional)", width="small",
                        help="Used in the page headers and {building}, e.g. SCI. Blank uses the full name.")
                edited = st.data_editor(
                    st.session_state[base_key], key=LK(f"pl.{sec}.ed"), num_rows="dynamic",
                    hide_index=True, width="stretch",
                    height="content",
                    column_order=("delete", "item", "short") if is_bld else ("delete", "item"),
                    column_config=cfg)

                def _txt(v):
                    return "" if v is None or (not isinstance(v, str) and pd.isna(v)) else str(v)
                # the empty row at the bottom adds an item, like the tables on the Details tab
                recs = [{"item": _txt(r.get("item")).strip(), "delete": _txt(r.get("delete")) == "True",
                         "short": _txt(r.get("short")).strip()} for r in edited.to_dict("records")]
                new_items = [r["item"] for r in recs if r["item"]]
                if sec in library.QTY_SECTIONS:
                    new_items = library.strip_qty(new_items)
                lib["picklists"][sec] = new_items
                if is_bld:
                    lib["building_short"] = {r["item"]: r["short"] for r in recs if r["item"] and r["short"]}
                chosen = [r for r in recs if r["delete"]]

                def pl_move(delta, sec=sec, recs=recs):
                    its, sel = move_selected([str(r["item"]) for r in recs],
                                             [bool(r["delete"]) for r in recs], delta)
                    lib["picklists"][sec] = [x for x in its if x.strip()]
                    st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1
                    st.session_state[LK(f"pl.{sec}.base")] = pick_df(
                        its, sel, lib.get("building_short", {}) if sec == "Buildings" else None)

                b1, b2, b3, _ = st.columns([1, 1, 2, 3])
                b1.button("↑", disabled=not chosen, on_click=pl_move, args=(-1,),
                          help="Move the ticked items up one place")
                b2.button("↓", disabled=not chosen, on_click=pl_move, args=(1,),
                          help="Move the ticked items down one place")
                if b3.button(f"🗑 Delete selected ({len(chosen)})", disabled=not chosen, type="primary"):
                    lib["picklists"][sec] = [str(r["item"]) for r in recs if not r["delete"] and r["item"]]
                    st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1
                    st.session_state.toast = f"Deleted {len(chosen)} item(s) from your {sec} list."
                    save_library_if_changed()
                    st.rerun()
                with st.expander("Paste several at once"), \
                        st.form(LK(f"pl.{sec}.addform"), clear_on_submit=True, border=False):
                    hint = ("One item per line, without quantities." if sec in library.QTY_SECTIONS else
                            "One building per line. Add its short name after a |, like "
                            "Science Building | SCI, or fill it in the table." if sec == "Buildings"
                            else "One item per line. Lines starting with - under an item become its "
                            "sub-bullets.")
                    st.caption(hint)
                    new_text = st.text_area(f"Add to the {sec} list", height=100)
                    if st.form_submit_button("Add to list"):
                        new = library.split_items(new_text)
                        if sec in library.QTY_SECTIONS:
                            new = library.strip_qty(new)
                        lib["picklists"][sec], added = library.merge_items(lib["picklists"][sec], new)
                        if sec == "Buildings":
                            library.split_buildings(lib)  # 'Name | SCI' -> name + short name
                        st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1
                        st.session_state.toast = f"Added {added} item(s) to your {sec} list."
                        save_library_if_changed()
                        st.rerun()
    if tD is not None:
        with tD:
            st.caption("Wording for the Details tab of new projects.")
            with spanel("Control Wording"):
                st.caption("Named versions of the Control box. New projects start with the first one; "
                           "the Details tab lets you swap to any of them.")
                presets = lib["control_presets"]
                for i, pr in enumerate(list(presets)):
                    with st.container(border=True):
                        lfield(pr, "name", "Name", f"cp.{i}.name")
                        lfield(pr, "text", "Wording", f"cp.{i}.text", area=True, height=170)
                        a, d, b, c = st.columns([1, 1, 1, 3])
                        a.button("↑", key=LK(f"cp.{i}.up"), on_click=restructure,
                                 args=(move, presets, i, -1), help="Move up (the top one is the default)")
                        d.button("↓", key=LK(f"cp.{i}.dn"), on_click=restructure,
                                 args=(move, presets, i, 1), help="Move down")
                        b.button("✕", key=LK(f"cp.{i}.rm"), on_click=restructure,
                                 args=(lambda lst, j: lst.pop(j), presets, i), help="Delete")

                def add_preset():
                    presets.append({"name": "New wording", "text": ""})
                    st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1

                st.button("➕ Add wording", on_click=add_preset)
            with spanel("Default Deliverables"):
                tip("**Fill-ins:** {rooms}, {title}, {year}, {fy}, {building}, {building_short}, "
                    "{quote}, {install} and {handover} are replaced with each project's details.",
                    icon="✏️")
                lfield(lib, "deliverables", "Deliverables", "deliv", area=True, height=200)
            with spanel("Standard Notes"):
                tip("Tick 'On by default' for notes new projects should start with. Add rows at "
                    "the bottom; tick Select to move notes up or down, or select rows on the left "
                    "and press Delete to remove them.")
                base_key = LK("notes_base")
                if base_key not in st.session_state:  # the table must start from the same rows each run
                    st.session_state[base_key] = pd.DataFrame(
                        [dict(n, sel=False) for n in lib["notes"]] or
                        [{"text": "", "default_on": False, "sel": False}])
                edited = st.data_editor(st.session_state[base_key], num_rows="dynamic", key=LK("notes"),
                                        width="stretch", column_order=("sel", "text", "default_on"),
                                        column_config={
                                            "sel": st.column_config.CheckboxColumn("Select", width=84,
                                                                                   pinned=True),
                                            "text": st.column_config.TextColumn("Note", width="large"),
                                            "default_on": st.column_config.CheckboxColumn("On by default",
                                                                                          width=110)})
                nrecs = [r for r in edited.to_dict("records")
                         if r.get("text") is not None and str(r["text"]).strip() and str(r["text"]) != "nan"]
                lib["notes"] = [{"text": str(r["text"]).strip(), "default_on": bool(r["default_on"])}
                                for r in nrecs]
                nsel = [bool(r.get("sel")) for r in nrecs]

                def notes_move(delta, nrecs=nrecs, nsel=nsel):
                    rows, sel = move_selected([{"text": str(r["text"]).strip(),
                                                "default_on": bool(r["default_on"])} for r in nrecs],
                                              nsel, delta)
                    lib["notes"] = rows
                    st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1
                    st.session_state[LK("notes_base")] = pd.DataFrame(
                        [dict(r, sel=x) for r, x in zip(rows, sel)])

                b1, b2, _ = st.columns([1, 1, 5])
                b1.button("↑", key="notes_up", disabled=not any(nsel), on_click=notes_move, args=(-1,),
                           help="Move the ticked notes up one place")
                b2.button("↓", key="notes_dn", disabled=not any(nsel), on_click=notes_move, args=(1,),
                           help="Move the ticked notes down one place")
    if t4 is not None:
        with t4:
            tip("Milestone names and bullets new projects start with. Dates you type here "
                "become the starting dates (usually leave TBD). Linked dates (quote, "
                "handover, closure) follow the date they come from.")
            with st.container(border=True):
                st.markdown("##### Timeline Notes")
                st.caption("Printed under the timeline; used by every project.")
                lfield(lib["general"], "timeline_note_rough", "Note when all dates are estimates",
                       "g.nr")
                lfield(lib["general"], "timeline_note_firm",
                       "Note when the installation window is firm", "g.nf")
            for pi, ph in enumerate(lib["timeline"]):
                with spanel(ph["phase"]):
                    for mi, m in enumerate(ph["milestones"]):
                        with st.container(border=True):
                            c1, c2 = st.columns([3, 2], vertical_alignment="bottom")
                            with c1:
                                lfield(m, "title", "Milestone name", f"tl.{pi}.{mi}.title")
                            with c2:
                                if m.get("key") in model.RANGE_KEYS:
                                    a_, b_ = st.columns(2)
                                    with a_:
                                        lfield(m, "start", "Starts", f"tl.{pi}.{mi}.start")
                                    with b_:
                                        lfield(m, "end", "Ends", f"tl.{pi}.{mi}.end")
                                elif m.get("key") in model.LINKED:
                                    st.caption(f"🔗 Date follows {model.LINK_HELP[m['key']]}.")
                                else:
                                    lfield(m, "date", "Starting date", f"tl.{pi}.{mi}.date")
                            if m.get("key"):
                                hints = lib.setdefault("timeline_hints", {})
                                _bound(LK(f"tl.{pi}.{mi}.hint"), "Typical-time hint (shown under the date)",
                                       lambda k=m["key"]: hints.get(k, ""),
                                       lambda v, k=m["key"]: hints.__setitem__(k, v))
                            if st.toggle(f"Edit bullets ({len(m.get('bullets', []))})",
                                         key=LK(f"tl.{pi}.{mi}.bt")):
                                _bound(LK(f"tl.{pi}.{mi}.b"), "Bullets",
                                       lambda m=m: "\n".join(m.get("bullets", [])),
                                       lambda v, m=m: m.__setitem__(
                                           "bullets", [x for x in v.splitlines() if x.strip()]),
                                       area=True, height=120, label_visibility="collapsed")
    if t5 is not None:
        with t5:
            g = lib["general"]
            with st.container(border=True):
                st.markdown("##### Default data folder")
                st.caption("The folder the builder opens when it starts on this PC. Leave blank to use "
                           "the data folder inside the builder. A folder inside the builder's own "
                           "folder is saved as a relative location (e.g. data), so it still works "
                           "if the builder is moved; other folders are saved in full.")
                sett = load_settings()
                dk = "settings_default_root"
                if dk not in st.session_state:
                    st.session_state[dk] = sett.get("root") or ""
                c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
                c1.text_input("Default data folder", key=dk, placeholder=str(DEFAULT_ROOT),
                              label_visibility="collapsed")

                def use_current():
                    st.session_state[dk] = stored_folder(str(root))

                typed = st.session_state[dk].strip()
                same = (real_folder(typed) if typed else DEFAULT_ROOT).resolve() == root.resolve()
                c2.button("Use current folder", on_click=use_current, disabled=same)  # nothing to change
                val = st.session_state[dk].strip()
                if val and stored_folder(val) != val:  # typed a full path inside the builder
                    val = stored_folder(val)
                if val and not Path(val).expanduser().is_absolute():
                    st.caption(f"Inside the builder: `{real_folder(val)}`")
                if val and not real_folder(val).is_dir():
                    st.warning("That folder doesn't exist on this PC yet; it will be created when used.")
                if (val or None) != sett.get("root"):
                    sett["root"] = val or None
                    save_settings(sett)
                nk = LK("g.root_now")
                if nk not in st.session_state:
                    st.session_state[nk] = str(root)

                def switch_now():
                    st.session_state.root_input = st.session_state[nk].strip() or str(DEFAULT_ROOT)
                    st.session_state.settings_rerun_app = True  # the sidebar lists its projects

                st.text_input("Folder in use now", key=nk, on_change=switch_now,
                              help="Switch folders until you close the builder. The next start "
                                   "opens the default folder above.")
                if not root.is_dir():
                    st.warning("The folder in use now doesn't exist yet; it will be created when "
                               "you create a project.")
            with st.container(border=True):
                st.markdown("##### Tips")
                tk = LK("g.show_tips")
                if tk not in st.session_state:
                    st.session_state[tk] = bool(g.get("show_tips", True))
                g["show_tips"] = st.toggle(
                    "Show the blue how-to tips", key=tk,
                    help="The blue how-to boxes on the project tabs, Defaults and Pick Lists. "
                         "Hover tips (ⓘ) always stay.")
            with st.container(border=True):
                st.markdown("##### Rooms tab")
                k = LK("g.nudge_step")
                if k not in st.session_state:
                    st.session_state[k] = int(g.get("nudge_step", 1))
                c1, _ = st.columns(2)
                g["nudge_step"] = int(c1.number_input(
                    "Position arrow step", min_value=1, max_value=25, step=1, key=k,
                    help="How far one click of the ‹ › arrows beside a photo's Position slider "
                         "moves it (the slider runs 0 to 100)."))
    if tK is not None:  # what vendors see
        with tK:
            g = lib["general"]
            with st.container(border=True):
                st.markdown("##### Packet look")
                ak = LK("g.accent")
                if ak not in st.session_state:
                    st.session_state[ak] = g.get("accent") or "#1F3864"
                c1, c2 = st.columns([1, 3], vertical_alignment="bottom")
                g["accent"] = c1.color_picker("Accent color", key=ak,
                                              help="Headings, header lines and table header bands.")

                def reset_accent():
                    st.session_state[ak] = "#1F3864"

                c2.button("Back to navy (#1F3864)", on_click=reset_accent,
                          disabled=(g["accent"] or "#1F3864").upper() == "#1F3864")
                acc = html.escape(g["accent"] or "#1F3864")
                st.markdown(  # a sample of how headings look in the packet, following the picker
                    f'<div style="border:1px solid rgba(128,128,128,.35);border-radius:6px;'
                    f'overflow:hidden;max-width:360px;margin:.2rem 0 .8rem 0;">'
                    f'<div style="height:12px;background:{acc};"></div>'
                    f'<div style="padding:.5rem .8rem .6rem .8rem;font-weight:700;font-size:20px;'
                    f'color:{acc};">Project Timeline</div></div>', unsafe_allow_html=True)
                lfield(g, "name_pattern", "Output file name pattern", "g.pattern",
                       help="Use {year}, {title}, {rooms}, {building} (short codes), {fy} (the fiscal-year folder) and {rev} (Rev 2, for a "
                            "revision; it goes at the end if you leave it out). Parts that "
                            "are empty are left out along with their dash. A project's own file name "
                            "on the Build tab still wins.")
                if not (g.get("name_pattern") or "").strip():
                    g["name_pattern"] = model.NAME_PATTERN_DEFAULT
                st.caption("Example with this pattern: " + model.default_output_name(
                    {"project": {"year": "2027", "title": "Hyflex Classroom Upgrade", "fy": "FY28",
                                 "room_list": ["R101"]}, "rooms": []}, g["name_pattern"]))
            with st.container(border=True):
                render_logo(g, root, LK)
            with st.container(border=True):
                st.markdown("##### Room photos")
                c1, _ = st.columns(2)
                pk_ = LK("g.photos_per_page")
                if pk_ not in st.session_state:
                    st.session_state[pk_] = str(g.get("photos_per_page") or "4")
                g["photos_per_page"] = c1.selectbox(
                    "Photos per page for new rooms", ["4", "6", "2"], key=pk_,
                    format_func={"4": "4 (2 x 2)", "6": "6 (2 x 3, smaller)",
                                 "2": "2 (large, for details)"}.get,
                    help="What a new room starts with. Each room can still be changed on the "
                         "Rooms tab.")
    if tB is not None:
        with tB:
            g = lib["general"]
            with st.container(border=True):
                st.markdown("##### Project backups")
                st.caption("Each project keeps copies of its project file in a backups folder, so a "
                           "mistake can be undone with **Project actions > ↩️ Restore a backup** in the "
                           "sidebar. Your lists, wording and settings are backed up the same way, in the "
                           f"{model.LIB_BACKUPS} folder in your data folder.")
                c1, c2 = st.columns(2)
                for col, key, label, lo, hi, dflt, hlp in (
                        (c1, "backup_every", "Minutes between backups", 0, 1440, 10,
                         "0 saves a backup on every change."),
                        (c2, "backup_keep", "Backups to keep per project", 0, 500, 30,
                         "0 turns backups off (restoring something still saves one first).")):
                    k = LK("g." + key)
                    if k not in st.session_state:
                        st.session_state[k] = int(g.get(key, dflt))
                    g[key] = int(col.number_input(label, min_value=lo, max_value=hi, step=1, key=k,
                                                  help=hlp))
    if tP is not None:
        with tP:
            g = lib["general"]
            st.caption("Wording for the cover page of new projects.")
            with st.container(border=True):
                st.markdown("##### Cover Page")

                def gbool(key, label, name):
                    k = LK(name)
                    if k not in st.session_state:
                        st.session_state[k] = bool(g.get(key))
                    g[key] = st.checkbox(label, key=k)

                lfield(g, "org", "Organization", "g.org")
                lfield(g, "cover_line", "Cover page title line", "g.cover")
                gbool("site_walk", "Site walk available on request (new projects start ticked)", "g.walk")
            with st.container(border=True):
                st.markdown("##### Contact")
                st.caption("Used by new projects. The contact also fills in when a new project's "
                           "template has none.")
                gbool("submission_on", "Show contact details on the cover page", "g.subon")
                c1, c2 = st.columns(2)
                with c1:
                    lfield(g, "contact_name", "Name", "g.cname")
                with c2:
                    lfield(g, "contact_title", "Title (optional)", "g.ctitle")
                c1, c2 = st.columns(2)
                with c1:
                    lfield(g, "contact_email", "Email", "g.cemail")
                with c2:
                    lfield(g, "contact_phone", "Phone (optional)", "g.cphone")
                lfield(g, "contact_notes", "Notes (optional)", "g.cnotes", area=True, height=70)

    if tP is not None:
        with tP:
            reset_box("wording")
    if mode == "picklists":
        reset_box("picklists")



# ------------------------------------------------------------------ Settings popup

SETTINGS_SECTIONS = ["General", "Packet", "Templates", "Saved files", "Appearance", "Backups", "About"]
SETTINGS_DIVIDERS = ("Templates", "Appearance", "About")  # a faint line above each
SETTINGS_CSS = """<style>
/* the left-hand section list looks like a menu, not a set of radio buttons */
.st-key-settings_nav [data-testid="stRadio"] [role="radiogroup"] { gap: 0.15rem; flex-direction: column; }
.st-key-settings_nav [data-testid="stRadio"], .st-key-settings_nav [role="radiogroup"] { width: 100%; }
.st-key-settings_nav [data-testid="stRadio"] [role="radiogroup"] > * { align-self: stretch; width: 100%; }
.st-key-settings_nav [data-testid="stRadio"] label {
    width: 100%; margin: 0; padding: 0.45rem 0.75rem; border-radius: 0.5rem; cursor: pointer; }
.st-key-settings_nav [data-testid="stRadioOption"] > div > div:not([data-testid="stMarkdownContainer"]) {
    display: none; }  /* the circle */
.st-key-settings_nav [data-testid="stRadio"] label:hover { background: rgba(128, 128, 128, 0.12); }
.st-key-settings_nav [data-testid="stRadio"] label:has(input:checked) {
    background: rgba(128, 128, 128, 0.22); font-weight: 600; }
.st-key-settings_nav { border-right: 1px solid rgba(128, 128, 128, 0.28); padding-right: 0.75rem;
    min-height: 100%; }
</style>"""


SETTINGS_CSS += "<style>" + "".join(
    f'.st-key-settings_nav [role="radiogroup"] > :nth-child({SETTINGS_SECTIONS.index(n) + 1}) '
    "{ margin-top: 0.9rem; position: relative; }"
    f'.st-key-settings_nav [role="radiogroup"] > :nth-child({SETTINGS_SECTIONS.index(n) + 1})::before '
    '{ content: ""; position: absolute; left: 0.75rem; right: 0.75rem; top: -0.5rem; '
    "border-top: 1px solid rgba(128, 128, 128, 0.25); }"
    for n in SETTINGS_DIVIDERS) + "</style>"

# ---- Settings > Appearance: the app's own look on this PC (the packet's accent is under Packet)
FONT_SIZES = {"Small": 14, "Default": 16, "Large": 18, "Extra large": 20}
# (light mode shade, dark mode shade). White button text has a contrast of 4.5 or more on each.
THEME_COLORS = {
    "Navy": ("#1F3864", "#4A74B8"),
    "Blue": ("#1f6feb", "#3571dc"),
    "Teal": ("#0e7c86", "#14808a"),
    "Green": ("#1a7f37", "#23863d"),
    "Purple": ("#7c4dcc", "#8457d9"),
    "Orange": ("#c2560c", "#c2560c"),
    "Gray": ("#57606a", "#6b7580"),
}
THEMES = {"Use system default": "system", "Light": "light", "Dark": "dark"}


def apply_appearance() -> None:
    """Theme, theme color and text size from settings.json. Streamlit picks up a theme change on the
    next run, so if the browser isn't showing the chosen theme yet, rerun once. Going back to the
    system default needs a page reload, because the browser keeps the last forced theme until then."""
    from streamlit import config as st_config
    if st.query_params.get("open") == "appearance":  # reopened after the reload below
        del st.query_params["open"]
        st.session_state.update(settings_open=True, settings_section="Appearance")
    sett = load_settings()
    want = sett.get("theme") or "system"
    shades = THEME_COLORS.get(sett.get("theme_color"), THEME_COLORS["Navy"])  # "Default" before v2.4.1
    size = FONT_SIZES.get(sett.get("font_size") or "Default", 16)
    changed = False
    if want in ("light", "dark"):
        if st_config.get_option("theme.base") != want:
            st_config.set_option("theme.base", want)
            changed = True
    elif st_config.get_option("theme.base") is not None:
        st_config.set_option("theme.base", None)
    # With "Use system default" the color is set per mode so the app still follows the computer;
    # per-mode colors override theme.base, so a forced Light or Dark uses the plain one instead.
    if want == "system":
        wanted = {"theme.primaryColor": None, "theme.light.primaryColor": shades[0],
                  "theme.dark.primaryColor": shades[1]}
    else:
        wanted = {"theme.primaryColor": shades[1] if want == "dark" else shades[0],
                  "theme.light.primaryColor": None, "theme.dark.primaryColor": None}
    for opt, val in wanted.items():
        if st_config.get_option(opt) != val:
            st_config.set_option(opt, val)
            changed = True
    # the open tab fill and other highlights in this app's own CSS follow the same color
    css = f":root {{ --rfp-pri-light: {shades[0]}; --rfp-pri-dark: {shades[1]}; }}"
    if size != 16:  # CSS, not theme.baseFontSize, which would stop "system" following the computer
        css += f" html {{ font-size: {size}px !important; }}"
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    if st.session_state.pop("reload_for_theme", False):
        st.query_params["open"] = "appearance"
        if st.session_state.get("folder"):  # a reload starts afresh: reopen this project after it
            st.query_params["reopen"] = st.session_state.folder
        st.html("<script>setTimeout(() => window.location.reload(), 150);</script>",
                unsafe_allow_javascript=True)
        st.stop()
    shown = getattr(getattr(st.context, "theme", None), "type", None)
    if ((changed or (want != "system" and shown and shown != want))
            and not st.session_state.get("appearance_retry")):
        st.session_state.appearance_retry = True
        st.rerun()
    st.session_state.appearance_retry = False


def settings_appearance() -> None:
    st.markdown("##### Appearance")
    sett = load_settings()

    def save(key: str, wkey: str, table: dict | None = None) -> None:
        s = load_settings()
        old = s.get("theme") or "system"
        s[key] = table[st.session_state[wkey]] if table else st.session_state[wkey]
        save_settings(s)
        if key == "theme" and s[key] == "system" and old != "system":
            st.session_state.reload_for_theme = True  # the page reloads once to follow the computer
        st.session_state.settings_rerun_app = True  # redraw the page behind the popup

    if "cfg_theme" not in st.session_state:
        cur = sett.get("theme") or "system"
        st.session_state.cfg_theme = next(k for k, v in THEMES.items() if v == cur)
    with st.container(border=True):
        st.radio("Theme", list(THEMES), key="cfg_theme", horizontal=True,
                 on_change=save, args=("theme", "cfg_theme", THEMES),
                 help="Use system default follows your computer's light or dark setting.")
        if "cfg_theme_color" not in st.session_state:
            st.session_state.cfg_theme_color = (sett.get("theme_color") if sett.get("theme_color")
                                                in THEME_COLORS else "Navy")
        st.radio("Theme color", list(THEME_COLORS), key="cfg_theme_color", horizontal=True,
                 on_change=save, args=("theme_color", "cfg_theme_color"),
                 help="Buttons, the open tab, checkboxes and other highlights in the builder. "
                      "The packet's own accent color is under Packet > Packet look.")
        dark = getattr(getattr(st.context, "theme", None), "type", None) == "dark"
        st.markdown("<style>" + "".join(  # a color dot in front of each choice
            f".st-key-cfg_theme_color [role=radiogroup] > :nth-child({n}) "
            "[data-testid=stMarkdownContainer] p::before"
            '{content:"";display:inline-block;width:.75rem;height:.75rem;border-radius:50%;'
            f"margin-right:.35rem;vertical-align:-.05rem;background:{v[1 if dark else 0]}}}"
            for n, v in enumerate(THEME_COLORS.values(), 1)) + "</style>", unsafe_allow_html=True)
        if "cfg_font_size" not in st.session_state:
            st.session_state.cfg_font_size = (sett.get("font_size") if sett.get("font_size")
                                              in FONT_SIZES else "Default")
        st.select_slider("Text size", options=list(FONT_SIZES), key="cfg_font_size",
                         on_change=save, args=("font_size", "cfg_font_size"),
                         help="Makes all text and controls in the builder larger or smaller.")
    st.caption("Saved for this PC in your data folder, so it carries over to updates. "
               "The packet itself isn't changed.")


def quit_if_asked() -> None:
    """At the end of a run, when everything is saved: after Quit, show a stopped page, then stop."""
    redraw = st.session_state.pop("redraw", False)
    if not st.session_state.get("quitting"):
        if redraw:  # changes from another window came in while saving
            st.session_state.gen = st.session_state.get("gen", 0) + 1
            st.rerun()
        return
    installing = st.session_state.get("installing")  # the version run.py installs once the app has stopped
    folder = str(st.session_state.get("folder") or "")
    shades = THEME_COLORS.get(load_settings().get("theme_color"), THEME_COLORS["Navy"])
    st.iframe("""<script>
const d = window.parent.document, newVersion = "NEW_VERSION";  // set while an update is installed
const rgb = getComputedStyle(d.body).backgroundColor.match(/[0-9]+/g) || [255, 255, 255];
const color = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2] > 128 ? "BAR_LIGHT" : "BAR_DARK";
const s = d.createElement("style");  // hide Streamlit's "Connection error" box once the server is gone
s.textContent = '[data-testid="stDialog"],[role="dialog"]{display:none!important}'
  + '.rfp-bar{width:min(24rem,80%);height:.5rem;margin-top:.75rem;border-radius:.25rem;overflow:hidden;'
  + 'background:rgba(128,128,128,.25)}'
  + '.rfp-bar i{display:block;width:30%;height:100%;border-radius:.25rem;'
  + 'background:' + color + ';'
  + 'animation:rfp-move 1.6s ease-in-out infinite alternate}'
  + '@keyframes rfp-move{from{margin-left:0}to{margin-left:70%}}'
  + '@media (prefers-reduced-motion:reduce){.rfp-bar i{width:100%;'
  + 'animation:rfp-fade 2s ease-in-out infinite alternate}}'
  + '@keyframes rfp-fade{from{opacity:.35}to{opacity:.8}}';
d.head.appendChild(s);
const o = d.createElement("div");
o.style.cssText = "position:fixed;inset:0;z-index:2147483647;display:flex;align-items:center;"
  + "justify-content:center;flex-direction:column;gap:.5rem;font-family:sans-serif;text-align:center;"
  + "padding:2rem;background:" + getComputedStyle(d.body).backgroundColor + ";color:"
  + getComputedStyle(d.body).color;
o.innerHTML = "<h2 style='margin:0'>RFP Builder has stopped</h2>"
  + "<p style='margin:0;opacity:.75'>You can close this tab. Your work is saved. "
  + "To start again, open RFP Builder.bat.</p>";
if (newVersion) o.innerHTML = "<h2 style='margin:0'>Installing version " + newVersion + "</h2>"
  + "<p id='rfp-updating' style='margin:0;opacity:.75;max-width:34rem'>This takes a moment. Keep the black window "
  + "open: it shows the progress. If this version has a newer Python, a new black window takes over.</p>"
  + "<div id='rfp-bar' class='rfp-bar' aria-hidden='true'><i></i></div>"
  + "<div id='rfp-time' aria-hidden='true' style='opacity:.75;font-variant-numeric:tabular-nums'>0:00</div>";
d.body.appendChild(o);
// The page has to close itself: browsers ignore a close that comes from this embedded frame. If the
// browser still refuses (a tab that was used for something else first), the message above stays.
const c = d.createElement("script");
c.textContent = newVersion ? `(async () => {  // wait until the app has stopped and answers again, then load it
  const begin = Date.now(), bar = document.getElementById("rfp-bar"), time = document.getElementById("rfp-time");
  const tick = setInterval(() => {  // the app can't say how far it is while it's stopped, so only the time
    const seconds = Math.floor((Date.now() - begin) / 1000);
    time.textContent = Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  }, 500);
  let stopped = false;
  while (Date.now() - begin < 900000) {
    await new Promise(done => setTimeout(done, 700));
    let up = false;
    try { up = (await fetch("/_stcore/health", { cache: "no-store" })).ok; } catch { }
    if (!up) stopped = true;
    else if (stopped) return location.assign("/?updated=${newVersion}REOPEN");
  }
  clearInterval(tick);
  bar.remove();
  time.remove();
  document.getElementById("rfp-updating").textContent =
    "The app hasn't started again. The black window says what happened.";
})()` : "setTimeout(() => window.close(), 50)";
d.body.appendChild(c);
</script>""".replace("NEW_VERSION", installing or "").replace("BAR_LIGHT", shades[0]).replace("BAR_DARK", shades[1]).replace(
        "REOPEN", "&reopen=" + quote(folder, safe="") if folder else ""), height=1)
    quit_app.stop_soon()
    st.stop()


def open_settings(section: str = "General") -> None:
    st.session_state.settings_open = True
    st.session_state.settings_section = section
    # fresh keys so its boxes load from the library (they weren't on screen while it was shut)
    st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1


def close_settings() -> None:
    st.session_state.settings_open = False
    st.session_state.pop("confirm_update", None)


def _doc_text(name: str) -> str:
    """README.md or CHANGELOG.md, one level above app\\ (empty when missing)."""
    try:
        return (APP_HOME / name).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def latest_changes(ver: str) -> tuple[str, str]:
    """(heading, entries) of this version's changelog section, else the newest one."""
    parts = re.split(r"^## +(.+)$", _doc_text("CHANGELOG.md"), flags=re.M)
    sections = [(parts[i].strip(), parts[i + 1].strip()) for i in range(1, len(parts) - 1, 2)]
    for head, body in sections:
        if ver and head.split()[0] in (ver, "v" + ver):
            return head.split()[0], body
    return sections[0] if sections else ("", "")


def _lib_version(name: str) -> str:
    from importlib import metadata
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "?"


def nice_date(text: str) -> str:
    """'2026-12-29' -> 'Dec 29, 2026'; anything else stays as it is."""
    try:
        d = date.fromisoformat(text)
    except ValueError:
        return text
    return f"{d:%b} {d.day}, {d.year}"


ABOUT_CSS = """<style>
.st-key-about_result { border-top: 1px solid rgba(128, 128, 128, .25); padding-top: .75rem; }
.st-key-about_details button { min-height: 0; padding: .1rem .6rem; }
.st-key-about_details button p { font-size: .8rem; }
/* The question before an update: a popup over Settings, in the dialog's own background color */
[role="dialog"]:has(.st-key-update_ask), [role="dialog"] *:has(.st-key-update_ask) { background-color: inherit; }
.st-key-update_ask { position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%); z-index: 1000;
    width: min(30rem, 90%); padding: 1.25rem 1.5rem 1.5rem; background-color: inherit; border-radius: .75rem;
    border: 1px solid rgba(128, 128, 128, .35); box-shadow: 0 0 0 200vmax rgba(0, 0, 0, .5); }
.st-key-update_ask::before { content: ""; position: fixed; inset: -200vmax; z-index: -1; }  /* nothing behind it can be clicked */
</style>"""


def about_updates(ver: str, built: str) -> None:
    """The version, "Check for updates", and what the check found."""
    ss = st.session_state
    with st.container(border=True):
        c1, c2 = st.columns([3, 1.3], vertical_alignment="center")
        when = f":gray[Built {nice_date(built)} ·] " if built else ""
        c1.markdown(f"**RFP Builder {ver}**  \n:small[{when}[View on GitHub]({updates.HOME})]")
        if c2.button("Check for updates", key="check_updates", width="stretch"):
            ss.pop("confirm_update", None)
            ss.update_message = ""
            try:
                with st.spinner("Checking"):
                    updates.check_now(APP_HOME, ver)
                ss.update_checked = True
            except updates.UpdateError as e:
                ss.update_message = str(e)

        def save_choice() -> None:
            save_settings({**load_settings(), "check_updates": ss.cfg_check_updates})
        if "cfg_check_updates" not in ss:
            ss.cfg_check_updates = load_settings().get("check_updates") is True
        st.checkbox("Check when the app starts", key="cfg_check_updates", on_change=save_choice)

        new = updates.latest
        if not (ss.get("update_message") or new and (new["newer"] or ss.get("update_checked"))):
            return
        with st.container(key="about_result"):
            if ss.get("update_message"):
                st.caption(ss.update_message)
                return
            if not new["newer"]:
                st.caption("You have the newest version." if new["newest"] == ver else
                           f"You have {ver}. The newest release is {new['newest']}.")
                return
            st.markdown(f"**RFP Builder {new['newest']} is available**"
                        + (f" · released {nice_date(new['date'])}" if new["date"] else ""))
            if new["notes"].strip():
                with st.expander(f"What's new since {ver}" if new["versions"] > 1 else f"What's new in {new['newest']}"):
                    st.markdown(new["notes"])
            with st.container(horizontal=True, vertical_alignment="center"):
                if new["can_install"]:
                    st.button("Install update", type="primary", key="install_update",
                              on_click=lambda: ss.update(confirm_update=new["newest"]))
                st.link_button("Open the download page", new["page"], type="tertiary")
            if ss.get("confirm_update") == new["newest"]:
                with st.container(key="update_ask"):
                    confirm_update(ver, new["newest"])
            if not new["can_install"]:
                st.caption("This one can't be installed from here. The steps are under Updating in the readme below.")


def confirm_update(ver: str, newest: str) -> None:
    """The question in a popup over Settings. Streamlit can't open a second dialog, so ABOUT_CSS lifts its box out
    (as in Portfolio Manager)."""
    ss = st.session_state
    st.markdown(f"#### Install version {newest}?")
    st.markdown(f"The app downloads it from GitHub, backs up your data and starts "
                f"again. Your data stays as it is. If the new version doesn't start, {ver} is put back. "
                "Finish anything open in other windows first.")
    slot = st.empty()  # the progress takes the buttons' place: Streamlit can't act on a click while this works
    with slot.container(horizontal=True, horizontal_alignment="right"):
        st.button("Cancel", key="install_no", on_click=lambda: ss.pop("confirm_update", None))
        go = st.button("Install", type="primary", key="install_yes")
    if not go:
        return
    work, bar, last = None, slot.progress(0.0, "Asking GitHub"), {"kind": "", "time": 0.0}

    def told(text: str, share: float) -> None:
        now, kind = time.monotonic(), text.split(":")[0]
        if kind != last["kind"] or share >= 1 or now - last["time"] > 0.15:  # a few times a second is enough
            last.update(kind=kind, time=now)
            bar.progress(share, text)

    try:
        work = updates.download(APP_HOME, ver, newest, told)
        told("Backing up your data", 1)
        updates.back_up(APP_HOME, newest)
        told("Closing the app to install it", 1)
        updates.hand_over(work)
    except (updates.UpdateError, OSError) as e:
        if work:
            shutil.rmtree(work, ignore_errors=True)
        ss.pop("confirm_update", None)
        ss.update_message = str(e) if isinstance(e, updates.UpdateError) else (
            f"Your data couldn't be backed up ({e}), so nothing was installed.")
        st.rerun(scope="fragment")
    except BaseException:  # Settings or the page was closed meanwhile
        if work:
            shutil.rmtree(work, ignore_errors=True)
        raise
    ss.update(installing=newest, quitting=True, settings_open=False)
    st.rerun()


def settings_about() -> None:
    import platform
    ver, built = app_version()
    st.markdown(ABOUT_CSS, unsafe_allow_html=True)
    st.markdown("##### About")
    st.caption("Builds project information packets for requesting vendor proposals and quotes. "
               "It runs only on this computer, and nothing about your projects is ever sent anywhere.")
    about_updates(ver, built)
    head, changes = latest_changes(ver)
    if changes:
        with st.expander(f"What's new in {head.removeprefix('v')}"):
            st.markdown(changes)
    about_file("Changelog", "CHANGELOG.md")

    data_root = Path(st.session_state.get("lib_root") or DEFAULT_ROOT)
    projects = len(list_projects(data_root))
    templates = len(list_templates(data_root))
    backups = updates.data_backups(APP_HOME / "backups")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Your files**")
        st.caption(f"Data: `{data_root}`  \nApp: `{APP_DIR}`")
        if st.button("Open data folder", help="Opens the folder in File Explorer."):
            open_in_explorer(data_root)
    saved = [f"{projects} project{'' if projects == 1 else 's'}", f"{templates} template{'' if templates == 1 else 's'}"]
    with c2:
        st.markdown("**Saved**")
        st.caption("  \n".join(saved + [
            f"Last backup before an update: {nice_date(date.fromtimestamp(backups[0].stat().st_mtime).isoformat())}"
            if backups else "No backup before an update yet"]))

    versions = [f"Python {platform.python_version()}", *(f"{n} {_lib_version(n.lower())}" for n in
                ("Streamlit", "ReportLab", "pypdf")), f"{platform.system()} {platform.release()}"]
    with st.container(horizontal=True, vertical_alignment="center", key="about_details"):
        st.caption(" · ".join(versions), width="content")
        if st.button("Copy details", key="copy_details", help="Copies the versions and folders, for a problem report"):
            text = "\n".join([f"RFP Builder {ver}", f"Data: {data_root}", f"App: {APP_DIR}",
                              "Saved: " + ", ".join(saved), *versions])
            st.html(f"<script>navigator.clipboard.writeText({json.dumps(text).replace('<', chr(92) + 'u003c')})"
                    "</script>", unsafe_allow_javascript=True)
            st.toast("Copied these details.")
    st.markdown("###### Help")
    about_file("Readme", "README.md")


def about_file(label: str, name: str) -> None:
    with st.expander(label):
        txt = _doc_text(name)
        if not txt:
            st.caption(f"{name} wasn't found next to the app folder.")
            return
        with st.container(height=420, border=False):
            st.markdown(re.sub(r"\A\s*# [^\n]*\n", "", txt))  # the expander names the file


@st.dialog("Settings", width=980, on_dismiss=close_settings)
def settings_dialog() -> None:
    st.markdown(SETTINGS_CSS, unsafe_allow_html=True)
    if "toast" in st.session_state:  # a change in here reruns only the popup
        st.toast(st.session_state.pop("toast"))
    if st.session_state.get("settings_section") not in SETTINGS_SECTIONS:
        st.session_state.settings_section = "General"
    nav, main = st.columns([1, 4], gap="medium")
    with nav.container(key="settings_nav"):
        section = st.radio("Section", SETTINGS_SECTIONS, key="settings_section",
                           label_visibility="collapsed")
    with main:
        if section == "About":
            settings_about()
        elif section == "Appearance":
            settings_appearance()
        else:
            render_library(LIB, root, "settings", section)
            save_library_if_changed()
            if st.session_state.pop("redraw", False):  # changed in another window too: load that
                st.session_state.settings_rerun_app = True
    st.divider()
    c1, c2 = st.columns([1, 5], vertical_alignment="center")
    if c1.button("Done", type="primary", key="settings_done", width="stretch"):
        close_settings()
        st.rerun()
    c2.caption("Changes save automatically.")
    if st.session_state.pop("settings_rerun_app", False):  # e.g. a template was opened to edit
        st.rerun(scope="app")


def update_note(check: bool) -> None:
    """"Update available" beside the version. With "Check when the app starts" on, it looks once in the background."""
    ver = app_version()[0]
    busy = check and updates.check_at_start(APP_HOME, ver)

    @st.fragment(run_every=1 if busy else None)  # only this button waits for the answer
    def note() -> None:
        if updates.latest and updates.latest["newer"]:
            if st.button("Update available", key="update_note", help="Shows what's new and lets you install it"):
                open_settings("About")
                st.rerun()
        elif busy and not updates.check_at_start(APP_HOME, ver):
            st.rerun()  # nothing newer: stop looking
    note()


# ------------------------------------------------------------------ sidebar

apply_appearance()
if "updated" in st.query_params:  # the page loaded again after an update
    _wanted, _now = st.query_params.pop("updated"), app_version()[0]
    if _wanted == _now:
        st.session_state.toast = f"RFP Builder is updated to version {_now}."
    else:
        open_settings("About")
        st.session_state.update_message = (f"The update couldn't be installed, so you still have version {_now}. "
                                           "The black window says what happened.")
if "reopen" in st.query_params:  # the project that was open before Appearance reloaded the page
    _reopen = Path(st.query_params.pop("reopen"))
    if (_reopen / model.PROJECT_FILE).exists() and not st.session_state.get("folder"):
        open_project(_reopen)
        st.session_state.page = "project"
settings = load_settings()
with st.sidebar:
    st.markdown(  # title on one line at every text size (shrinks with the sidebar)
        "<style>.st-key-sb_title { container-type: inline-size; padding-bottom: .6rem; }"
        ".st-key-sb_title h1 { padding: 0; white-space: nowrap;"
        " font-size: min(28px, calc(100cqi / 6.6)) !important; }</style>",
        unsafe_allow_html=True)
    with st.container(key="sb_title"):
        st.title("📄 RFP Builder")
    if "root_input" not in st.session_state:  # startup folder comes from Settings
        saved_root = settings.get("root")
        if saved_root and stored_folder(saved_root) != saved_root:  # older full path inside
            settings["root"] = saved_root = stored_folder(saved_root)  # the builder: make it
            save_settings(settings)                                  # relative so it moves along
        if saved_root and not real_folder(saved_root).is_dir():
            saved_root = None  # e.g. a USB drive with a different letter on this PC
        st.session_state.root_input = str(real_folder(saved_root)) if saved_root else str(DEFAULT_ROOT)
    root_str = st.session_state.root_input  # switched in Settings > General
    root = real_folder(root_str.strip()) if root_str.strip() else DEFAULT_ROOT  # relative = inside the builder

    if st.session_state.get("lib_root") != str(root):
        if root.is_dir():
            ensure_templates(root)
            clear_empty_templates(root)
        lib_problem = None
        try:
            st.session_state.lib = library.load(root, templates_dir(root))
            if root.is_dir() and not safety.backups(root / model.LIB_BACKUPS, "library"):
                safety.keep_copy(root / library.LIB_FILE, root / model.LIB_BACKUPS, "library", 0, 1)
        except (safety.Damaged, OSError) as e:
            lib_problem = e  # library_problem_page() takes over below
            st.session_state.lib = library.load_newest_backup(root, templates_dir(root))[0]
        st.session_state.lib.setdefault("default_template", "")
        st.session_state.lib_root = None if lib_problem else str(root)
        st.session_state.lib_disk = safety.stamp(root / library.LIB_FILE) if not lib_problem else None
        # an older or missing library.yaml: leave 'saved' blank so it is rewritten in the new layout
        rewrite = not lib_problem and root.is_dir() and not library.file_is_current(root, st.session_state.lib)
        st.session_state.lib_saved = "" if rewrite else yaml.safe_dump(
            st.session_state.lib, sort_keys=False)
        st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1
    else:
        lib_problem = None
    LIB = st.session_state.lib
    _g = LIB["general"]
    model.SETTINGS.update(
        accent=_g.get("accent") or "#1F3864",
        name_pattern=_g.get("name_pattern") or model.NAME_PATTERN_DEFAULT,
        backup_every=int(_g.get("backup_every", 10) or 0),
        backup_keep=int(_g.get("backup_keep", 30) or 0),
        cover_line=_g.get("cover_line") or "Request for Proposal: AV Contractor",
        photos_per_page=str(_g.get("photos_per_page") or "4"),
        logo=str(root / model.LOGO_FILE)
        if _g.get("logo_on", True) and (root / model.LOGO_FILE).is_file() else "",
        logo_pos=_g.get("logo_pos") or "center")
    pages.set_accent(model.SETTINGS["accent"])

    if st.session_state.pop("close_menus", False):  # after creating, moving or saving a template
        st.session_state.new_project_menu = False
        st.session_state.project_menu = False
    projects = list_projects(root)
    current = st.session_state.get("folder")
    if projects:
        paths = [str(p) for p in projects]
        idx = paths.index(current) if current in paths else None
        with st.container(key="sb_open", horizontal=True, gap="small", wrap=False,
                          vertical_alignment="bottom"):
            choice = st.selectbox("Open a project", paths, index=idx,
                                  placeholder="Choose a project",
                                  format_func=lambda p_: project_label(root, Path(p_)))
            new_box = st.popover(":material/add:", key="new_project_menu", help="New project",
                                 on_change="rerun")  # tracked, so it can be closed after Create
        if choice and choice != current and \
                choice != (st.session_state.get("unreadable") or {}).get("folder"):
            open_project(Path(choice))
            st.session_state.page = "project"
            st.rerun()
    else:
        st.caption("No projects yet in this folder.")
        new_box = st.container(border=True)

    with new_box:
        st.markdown("**New project**")
        new_name = st.text_input("Folder name", placeholder="e.g. R101 Hyflex 2026")
        sources = {"Blank": None}
        templates = list_templates(root)
        sources.update({f"Template: {p.name}": p for p in templates})
        sources.update({f"Copy of: {project_label(root, p)}": p for p in projects})
        labels = list(sources)
        dflt = f"Template: {LIB.get('default_template')}"
        src_label = st.selectbox("Start from", labels,
                                 index=labels.index(dflt) if dflt in labels else 0,
                                 help="Your default template is chosen here automatically "
                                      "(set it in Settings > Templates).")
        keep = st.checkbox("Also copy attached files and rooms", value=False,
                           help="Usually off: a new project has its own BOM, drawings and photos.",
                           disabled=sources[src_label] is None or sources[src_label] in templates)
        fy_new = st.selectbox("Fiscal year folder (optional)", fy_folders(root), index=None,
                              accept_new_options=True, key="new_fy",
                              placeholder="None, or type one like FY28",
                              help="Puts the project in a subfolder of the data folder, e.g. "
                                   "data > FY28 > SCI Classroom Upgrades.")
        if st.button("Create project", type="primary", disabled=not new_name.strip()):
            base_dir = root / model.slug(fy_new) if fy_new and fy_new.strip() else root
            dst = base_dir / model.slug(new_name)
            if dst.exists():
                st.error("A folder with that name already exists.")
            else:
                src = sources[src_label]
                readable = True
                if src is None:
                    model.create(dst, library.apply_to_new_project(model.new_project(), LIB))
                else:
                    try:
                        model.load(src)
                    except safety.Damaged:
                        readable = False
                        st.error(f"{src.name} is damaged and can't be copied. Open it to restore a backup.")
                if readable and src is not None:
                    model.copy_project(src, dst, keep_files=(src in templates) or keep)
                    d_ = model.load(dst)
                    library.fill_contacts(d_, LIB)
                    model.save(dst, d_)
                if readable:
                    open_project(dst)
                    st.session_state.page = "project"
                    st.session_state.close_menus = True
                    go_tab(TAB_LABELS[0])
                    st.rerun()

    if "show_preview" not in st.session_state:
        st.session_state.show_preview = settings.get("show_preview", True)
    st.toggle("Show page preview", key="show_preview",
              help="Shows the pages each tab creates, with your latest change highlighted.")
    if settings.get("show_preview", True) != st.session_state.show_preview:
        settings["show_preview"] = st.session_state.show_preview
        save_settings(settings)

    editing_tpl = bool(current) and Path(current).parent == templates_dir(root)
    if current:
        with st.popover("Project actions", key="project_menu", width="stretch",
                        on_change="rerun"):  # tracked, so it can be closed after Move or Save
            if not editing_tpl:
                with st.expander("📁 Move to FY"):
                    cur_p = Path(current)
                    here = cur_p.parent.name if cur_p.parent != root else "(not in an FY folder)"
                    st.caption(f"Now in: {here}")
                    fy_to = st.selectbox("Move to", fy_folders(root), index=None, accept_new_options=True,
                                         key="move_fy", placeholder="Pick or type one like FY28")
                    target = (root / model.slug(fy_to) / cur_p.name) if fy_to and fy_to.strip() else None
                    if target is not None and target.exists() and target != cur_p:
                        st.warning(f"{model.slug(fy_to)} already has a project named {cur_p.name}.")
                    if st.button("Move project", disabled=target is None or target == cur_p or target.exists()):
                        if problem := move_folder(cur_p, target):
                            st.error(problem)
                        else:
                            open_project(target)
                            st.session_state.close_menus = True
                            st.session_state.toast = f"Moved to {project_label(root, target)}."
                            st.rerun()
                with st.expander("✏️ Rename project"):
                    new_dir = st.text_input("New name", value=cur_p.name, key=f"ren_proj.{current}",
                                            help="The name in Open a project, which is also its folder's name. "
                                                 "The title on the cover is on the Project tab.")
                    renamed = cur_p.with_name(model.slug(new_dir)) if new_dir.strip() else cur_p
                    taken = renamed.exists() and not (  # a change of capitals is fine
                        cur_p.exists() and renamed.samefile(cur_p))
                    if taken:
                        st.warning("A folder with that name already exists.")
                    if st.button("Rename", key="ren_proj_go", disabled=renamed.name == cur_p.name or taken):
                        if problem := move_folder(cur_p, renamed):
                            st.error(problem)
                        else:
                            open_project(renamed)
                            st.session_state.close_menus = True
                            st.session_state.toast = f"Renamed to {renamed.name}."
                            st.rerun()
                with st.expander("💾 Save as template"):
                    tname = st.text_input("Template name", value=Path(current).name, key="tpl_name")
                    st.caption("What to save:")
                    include = set()
                    for k, label, on in model.TEMPLATE_PARTS:
                        ck = f"tpl_inc_{k}"
                        if ck not in st.session_state:
                            st.session_state[ck] = on
                        if st.checkbox(label, key=ck):
                            include.add(k)
                    tdir = root / model.USER_TEMPLATES / model.slug(tname or "Template")
                    replace = False
                    if tdir.exists():
                        replace = st.checkbox("A template with this name exists. Replace it?",
                                              key="tpl_replace")
                    if st.button("Save template", help="Left-out parts start the way a Blank "
                                 "project does. The year and file name are never saved.", disabled=not tname.strip() or (tdir.exists() and not replace)):
                        blank = library.apply_to_new_project(model.new_project(), LIB)
                        tdata = model.make_template(st.session_state.data, include, blank)
                        if tdir.exists() and not remove_folder(tdir):
                            st.error("The old template couldn't be replaced; one of its files may be open "
                                     "in another program. Close it and try again.")
                        else:
                            model.create(tdir, tdata)
                            for rel in model.template_file_paths(tdata):
                                srcf = Path(current) / rel
                                if srcf.exists():
                                    (tdir / rel).parent.mkdir(parents=True, exist_ok=True)
                                    shutil.copy2(srcf, tdir / rel)
                            st.session_state.close_menus = True
                            st.session_state.toast = f"Saved template '{tdir.name}'. Use it from New project."
                            st.rerun()
            with st.expander("↩️ Restore a backup"):
                st.caption("Puts everything typed in this project back the way it was then. The way it is now "
                           "is saved as a backup first. Photos and PDFs aren't changed.")
                restore_picker(Path(current), f"restore.{current}")
            if not editing_tpl:
                with st.expander("🗑️ Delete project"):
                    st.caption(f"Moves **{md_escape(Path(current).name)}** to the Recycle Bin with everything in "
                               "it: photos, PDFs, built packets and backups.")
                    sure = st.checkbox("Yes, delete this project", key=f"del_proj.{current}")
                    if st.button("Delete project", key="del_proj_go", disabled=not sure, type="primary"):
                        if safety.recycle(Path(current)):
                            st.session_state.toast = (f"Deleted {Path(current).name}. To get it back, restore it "
                                                      "from the Recycle Bin.")
                            close_project()
                            st.session_state.close_menus = True
                            st.rerun()
                        st.error("Windows couldn't move it to the Recycle Bin. One of its files may be open in "
                                 "another program: close it and try again, or delete the folder in File Explorer.")
            if st.button("📂 Open project folder", width="stretch", help=f"`{current}`"):
                open_in_explorer(Path(current))
        last_saved(Path(current))

    def open_page(name: str, tab: str | None = None) -> None:
        if name == "picklists" and tab:
            st.session_state.pl_tabs = tab  # the list Pick Lists opens on
        elif name == "defaults" and st.session_state.get("page") != "defaults":
            st.session_state.defaults_tab = tab or "Project"  # the tab Defaults opens on
        if st.session_state.get("page") not in ("defaults", "picklists"):
            st.session_state.return_tab = st.session_state.get("main_tabs")
        st.session_state.page = name
        st.session_state.lib_gen = st.session_state.get("lib_gen", 0) + 1  # same, for Settings
        st.session_state.scroll_top = True

    d1, d2 = st.container(key="sb_pages").columns(2, gap="small")
    d1.button("📝 Defaults", width="stretch", on_click=open_page, args=("defaults",),
              type="primary" if st.session_state.get("page") == "defaults" else "secondary",
              help="The wording new projects start with")
    d2.button("📋 Pick Lists", width="stretch", on_click=open_page, args=("picklists",),
              type="primary" if st.session_state.get("page") == "picklists" else "secondary",
              help="The items behind 'Add from your list' in projects")

    # Footer at the bottom of the sidebar (or right after the rest when the sidebar scrolls)
    st.markdown("""<style>
[data-testid="stSidebarContent"] { display: flex; flex-direction: column; }
/* the two page buttons share a row at every text size (fixed size text) */
/* faint line above them: these are for all projects, the rest above is for the open one */
.st-key-sb_pages { border-top: 1px solid rgba(128, 128, 128, .25); padding-top: .9rem; }
.st-key-sb_pages button { padding: 0 6px; }
.st-key-sb_pages button p { font-size: 15px; white-space: nowrap; }
[data-testid="stSidebarUserContent"] { flex: 1 0 auto; display: flex; flex-direction: column;
    padding-bottom: 1rem !important; }
[data-testid="stSidebarUserContent"] > div { flex: 1 0 auto; display: flex; flex-direction: column; }
[data-testid="stSidebarUserContent"] > div > [data-testid="stVerticalBlock"] { flex: 1 0 auto; }
[data-testid="stSidebar"] [data-testid="stLayoutWrapper"]:has(> .st-key-sb_footer),
[data-testid="stSidebar"] .st-key-sb_footer { margin-top: auto; }
.st-key-sb_footer { border-top: 1px solid rgba(128, 128, 128, .25); padding-top: .6rem; gap: .2rem; }
.st-key-sb_footer button { min-height: 0; padding: 0; opacity: .55; }
.st-key-sb_footer button p, .st-key-sb_footer button span { font-size: .75rem; }
/* Settings and Quit are slightly bigger than the version line (same size as in Portfolio Manager) */
.st-key-open_settings button p, .st-key-open_settings button span,
.st-key-quit button p, .st-key-quit button span { font-size: .875rem !important; }
.st-key-sb_footer button:hover { opacity: .9; }
.st-key-sb_footer .st-key-update_note button { opacity: 1; padding: 0 .5rem; }
</style>""", unsafe_allow_html=True)
    with st.container(key="sb_footer"):
        _ver, _built = app_version()
        if _ver:  # opens Settings on About
            with st.container(horizontal=True, gap="small", vertical_alignment="center", key="sb_version"):
                st.button(f"RFP Builder v{_ver}", type="tertiary", key="version_about", width="content",
                          help="About this version", on_click=open_settings, args=("About",))
                update_note(settings.get("check_updates") is True)
        st.button("Settings", icon=":material/settings:", key="open_settings", type="tertiary",
                  help="How the builder works, looks and saves", on_click=open_settings)
        st.button("Quit", icon=":material/power_settings_new:", key="quit", type="tertiary",
                  help="Stop the builder and close its window. Your work is saved.",
                  on_click=lambda: st.session_state.__setitem__("quitting", True))

def save_library_if_changed() -> None:
    """Save the lists, wording and settings. Changes made in another window since are added in first."""
    ss, file = st.session_state, root / library.LIB_FILE
    try:
        with safety.LOCK:
            now = safety.stamp(file)
            if now is not None and now != ss.get("lib_disk"):
                try:
                    theirs = library.load(root, templates_dir(root))
                except safety.Damaged:  # this window still has a good copy
                    safety.keep_damaged(file, root / model.LIB_BACKUPS)
                    ss.lib_saved = ""
                else:
                    theirs.setdefault("default_template", "")
                    mine = yaml.safe_load(yaml.safe_dump(LIB, sort_keys=False))
                    merged = safety.merge(yaml.safe_load(ss.get("lib_saved") or "") or {}, mine, theirs, [])
                    if merged != mine:
                        LIB.clear()
                        LIB.update(merged)
                        ss.lib_gen = ss.get("lib_gen", 0) + 1
                        ss.redraw = True
                    ss.lib_saved = yaml.safe_dump(theirs, sort_keys=False)
                ss.lib_disk = now
            dump = yaml.safe_dump(LIB, sort_keys=False)
            if dump != ss.get("lib_saved"):
                library.save(root, LIB)
                ss.lib_saved = dump
                ss.lib_disk = safety.stamp(file)
    except OSError as e:
        st.error(f"Couldn't save your lists and settings: {e}. The builder tries again at your next change.")


def save_project() -> bool:
    """Save the open project. Changes made in another window since are added in first; where both changed the
    same thing, this window's version is kept and the other one goes into the backups."""
    ss, file = st.session_state, folder / model.PROJECT_FILE
    try:
        with safety.LOCK:
            now = safety.stamp(file)
            if now is None:  # renamed, moved or deleted elsewhere: lost_page() asks what to do
                ss.lost = str(folder)
                ss.redraw = True
                return False
            if now != ss.get("disk"):
                try:
                    theirs = model.load(folder)
                except safety.Damaged:  # this window still has a good copy
                    safety.keep_damaged(file, folder / "backups")
                    ss.saved = ""
                else:
                    clashes: list[str] = []
                    mine = yaml.safe_load(yaml.safe_dump(data, sort_keys=False))
                    merged = safety.merge(yaml.safe_load(ss.get("saved") or "") or {}, mine, theirs, clashes)
                    if clashes:
                        model.backup_now(folder)
                        ss.clashes = [clash_label(merged, c) for c in clashes]
                    if merged != mine:
                        data.clear()
                        data.update(merged)
                        ss.toast = "Added the changes made to this project in another window."
                    if clashes or merged != mine:
                        ss.redraw = True
                    ss.saved = yaml.safe_dump(theirs, sort_keys=False)
                ss.disk = now
            dump = yaml.safe_dump(data, sort_keys=False)
            if dump != ss.get("saved"):
                model.save(folder, data)
                ss.saved = dump
                ss.disk = safety.stamp(file)
        return True
    except OSError as e:
        st.error(f"Couldn't save this project: {e}. Your changes are still here, and the builder tries again at "
                 "your next change.")
        return False


def library_problem_page(problem: Exception) -> None:
    """Shown when library.yaml can't be read."""
    st.header("Your lists and settings can't be opened")
    if not isinstance(problem, safety.Damaged):
        st.error("OneDrive or another program may be using the file.")
        st.button("Try again")
        st.caption(md_escape(str(problem)))
        return
    good, backup = library.load_newest_backup(root, templates_dir(root))
    st.error("The file that holds your pick lists, default wording and settings (library.yaml in the data "
             "folder) is damaged. Your projects aren't affected.")

    def use(lib: dict) -> None:
        try:
            safety.keep_damaged(root / library.LIB_FILE, root / model.LIB_BACKUPS)
            library.save(root, lib)
            st.session_state.toast = "Your lists and settings are working again."
        except OSError as e:
            st.session_state.toast = f"Couldn't replace the damaged file: {e}"

    with st.container(horizontal=True):
        if backup:
            st.button(f"Use the backup from {safety.backup_label(backup)}", type="primary", key="lib_fix.backup",
                      on_click=use, args=(good,))
        st.button("Start again with the built-in lists and wording", key="lib_fix.builtin", on_click=use,
                  args=(library.default_library(templates_dir(root)),))
    st.caption(f"The damaged file is kept in the {model.LIB_BACKUPS} folder either way.")
    st.caption(md_escape(str(problem)))


if lib_problem:
    if "toast" in st.session_state:
        st.toast(st.session_state.pop("toast"))
    library_problem_page(lib_problem)
    quit_if_asked()
    st.stop()


if st.session_state.get("page") == "library":  # Settings was a page before v2.1.0
    st.session_state.page = "project"
if st.session_state.get("settings_open"):
    settings_dialog()

if "toast" in st.session_state:
    st.toast(st.session_state.pop("toast"))

if st.session_state.get("page") in ("defaults", "picklists"):
    render_library(LIB, root, st.session_state.page)
    save_library_if_changed()
    quit_if_asked()
    st.stop()

if not st.session_state.get("folder"):
    if root.is_dir():
        save_library_if_changed()
    if st.session_state.get("unreadable"):
        damaged_page()
        quit_if_asked()
        st.stop()
    st.header("Welcome")
    st.write("Create a new project in the sidebar, or open an existing one. "
             "Tip: start from a template or copy your last similar project so you "
             "only change what's different.")
    quit_if_asked()
    st.stop()

folder = Path(st.session_state.folder)
if st.session_state.get("lost") == str(folder):
    if (folder / model.PROJECT_FILE).exists():  # it's back
        st.session_state.lost = None
    else:
        lost_page(folder)
        quit_if_asked()
        st.stop()
data = st.session_state.data
model.tidy_review(data)
P, T, S = data["project"], data["timeline"], data["scope"]
EDITING_TPL = folder.parent == templates_dir(root)
# For the file name pattern. A template has no FY (its parent folder is Templates).
P["fy"] = folder.parent.name if folder.parent not in (root, templates_dir(root)) else ""
# The timeline notes are standard wording with no project field, so they always follow Settings.
for _k, _g in (("note_rough", "timeline_note_rough"), ("note_firm", "timeline_note_firm")):
    if (LIB["general"].get(_g) or "").strip():
        T[_k] = LIB["general"][_g]
model.sync_building_short(data, LIB.get("building_short", {}))

# Title, year and rooms stay pinned at the top while scrolling (with the tab bar under them).
_projhead = st.container(key="projhead")
with _projhead:
    if EDITING_TPL:
        with st.container(border=True):
            b1, b2 = st.columns([4, 1.4], vertical_alignment="center")
            b1.markdown(f"✏️ **Editing template: {folder.name}**  \n:gray[Changes save straight "
                        "into the template. Projects already made from it are not affected.]")

            def done_editing():
                st.session_state.folder = None
                st.session_state.data = None
                st.session_state.page = "project"
                open_settings("Templates")  # back where the edit started

            b2.button("Done editing", type="primary", on_click=done_editing, width="stretch")
    st.header(model.project_title(data) or folder.name)
    _yr, _rm = str(P.get("year") or "").strip(), model.rooms_label(data)
    st.markdown(" &nbsp;·&nbsp; ".join(
        [f"**Year:** {_yr}" if _yr else "**Year:** :gray[not set]",
         f"**Rooms:** {_rm}" if _rm else "**Rooms:** :gray[none yet]"]))
st.html(STICKY_JS, unsafe_allow_javascript=True)
PANES: dict = {}


# The preview fills the right side from the top bar to the bottom of the window. The page's own scrolling area
# ends at the line between them, so its scroll bar sits beside the form. STICKY_JS works out the sizes.
PREVIEW_CSS = """<style>
  [data-testid="stMain"] { max-width: var(--pv-main-w, 56%) !important; }
  [data-testid="stMainBlockContainer"] { padding-right: 1.5rem !important; }
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .pv-anchor) {
    gap: 0 !important; flex-wrap: nowrap !important; }
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .pv-anchor) > [data-testid="stColumn"]:not(:has(.pv-anchor)) {
    flex: 1 1 100% !important; width: 100% !important; min-width: 0 !important; }
  [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has(.pv-anchor) {
    flex: 0 0 0 !important; width: 0 !important; }
  div[data-testid="stColumn"]:has(.pv-anchor) > div {
    position: fixed !important; top: 3.75rem; bottom: 0; z-index: 95;
    left: var(--pv-left, 60%); width: var(--pv-width, 38%) !important;
    /* keep room for the scrollbar: a page that only just fits made it flicker on and off */
    overflow-y: auto; scrollbar-gutter: stable; padding: 1rem 1.75rem 1.5rem 1.75rem;
    border-left: 1px solid rgba(128, 128, 128, .35); background: var(--app-bg, #fff);
  }
  #rfp-pv-handle:hover { background: rgba(128, 128, 128, .25); }
  div[data-testid="stColumn"]:has(.pv-anchor) [data-testid="stMarkdownContainer"]:has(.pv-anchor) p {
    font-size: 1.35rem; font-weight: 700; }
</style>"""


def clash_notice() -> None:
    """Until OK is clicked: what was changed in two windows at once."""
    if not st.session_state.get("clashes"):
        return
    with st.container(border=True):
        st.warning("**This project was changed in two windows at once.** Changes from both were kept, except "
                   "where both changed the same thing. Those have this window's version:\n\n"
                   + "\n".join(f"- {md_escape(c)}" for c in dict.fromkeys(st.session_state.clashes))
                   + "\n\nThe other version is the newest one under **Project actions > ↩️ Restore a backup**.")
        st.button("OK", key="clashes.ok", on_click=lambda: st.session_state.__setitem__("clashes", []))


def panes():
    """Form on the left, page preview on the right (when the preview is on)."""
    if st.session_state.get("show_preview", True):
        st.html(PREVIEW_CSS)
        left, right = st.columns([5, 4], gap="large")
        right.markdown("Preview<span class='pv-anchor'></span>", unsafe_allow_html=True,
                       help="Page numbers are filled in when the packet is built.")
    else:
        left, right = st.container(), None
    with left:
        clash_notice()
    return left, right

st.html(PANEL_CSS)
SETTINGS_SRC = "📝 Defaults"


def _from_settings(part: str) -> bool:
    """Parts that Settings has standard wording for."""
    return (part in ("cover", "submission", "deliverables", "notes", "req:Control")
            or part.startswith("phase:"))


def restore_button(part: str, what: str) -> None:
    """Small ↩️ button: put this section back the way a template (or Settings) has it."""
    srcs = ([SETTINGS_SRC] if _from_settings(part) else []) + TEMPLATE_NAMES
    with st.container(key="rstbtn_" + re.sub(r"\W", "_", part)), \
            st.popover("↩️", help=f"Restore {what} from a template or Settings"):
        if not srcs:
            st.caption("No templates yet. Save one with 💾 Save as template.")
            return
        st.markdown(f"**Restore {what}**")
        d_ = LIB.get("default_template")
        name = st.selectbox("From", srcs, key=f"rs.{part}.tpl",
                            index=srcs.index(d_) if d_ in srcs else 0)
        ck = f"rs.{part}.ask"
        if not st.session_state.get(ck):
            st.button("Restore", key=f"rs.{part}.go",
                      on_click=lambda: st.session_state.__setitem__(ck, True))
            return
        src_txt = "your Defaults" if name == SETTINGS_SRC else f"'{name}'"
        st.warning(f"Replace {what} with the version from {src_txt}? What's there now is "
                   "overwritten (a backup of the project is kept in its backups folder).")

        def do(name=name, src_txt=src_txt):
            if name == SETTINGS_SRC:
                tdata = library.apply_to_new_project(model.new_project(), LIB)
            else:
                try:
                    tdata = model.load(templates_dir(root) / name)
                except (safety.Damaged, OSError):
                    st.session_state.toast = f"The template '{name}' can't be read, so nothing was changed."
                    return
            model.backup_now(Path(st.session_state.folder))
            model.restore_part(st.session_state.data, tdata, part)
            st.session_state.gen += 1  # redraw the boxes with the restored text
            st.session_state[ck] = False
            st.session_state.toast = f"Restored {what} from {src_txt}."

        c1, c2 = st.columns(2)
        c1.button("Yes, restore", key=f"rs.{part}.yes", type="primary", on_click=do)
        c2.button("Cancel", key=f"rs.{part}.no",
                  on_click=lambda: st.session_state.__setitem__(ck, False))


def section_head(title: str, part: str, what: str | None = None, small: bool = False,
                 review: bool = False) -> None:
    """A section heading with its restore button (and optional Review tick) at the right."""
    if review:
        c1, c3, c2 = st.columns([8, 3, 1], vertical_alignment="center")
        with c3:
            review_flag(title, inline=True)
    else:
        c1, c2 = st.columns([12, 1], vertical_alignment="center")
    with c1:
        if small:
            st.markdown(f"##### {title}")
        else:
            st.subheader(title)
    with c2:
        restore_button(part, what or title)




def dsec(title: str, key: str | None = None, note: str = "", review: bool = True):
    """A main section that can be collapsed, styled like the room panels."""
    exp = st.expander(f"**{title}**" + (f" :gray[{note}]" if note else ""), expanded=True,
                      key=f"dsec.{key or title}")
    exp.markdown("<span class='room-anchor'></span>", unsafe_allow_html=True)
    if review and not (key or "").startswith("b."):  # Build tab panels don't get one
        with exp:
            review_flag(title)
    return exp


def review_flag(label: str, inline: bool = False) -> None:
    """Small 'Review' tick in a panel's header bar: marks the section to come back to.
    Marked sections are listed in red on the Build tab."""
    rv = data.setdefault("review", {})
    k = K("rev." + label)
    tab = st.session_state.get("main_tabs") or TAB_LABELS[0]  # only the open tab is drawn
    if k not in st.session_state:
        st.session_state[k] = bool(rv.get(label))
    if rv.get(label) and rv[label] != tab:  # remember the tab, for the Build tab's links
        rv[label] = tab

    def changed():
        if st.session_state[k]:
            rv[label] = tab
        else:
            rv.pop(label, None)

    with st.container(key=("revinl_" if inline else "revflag_") + review_slug(label)):
        st.checkbox("Review", key=k, on_change=changed)


def restore_row(part: str, what: str, caption: str = "") -> None:
    """The section's ↩️ restore button, drawn in the panel's header bar (CSS below),
    and an optional caption at the top of the panel."""
    with st.container(key="rsthead_" + re.sub(r"\W", "_", part)):
        restore_button(part, what)
    if caption:
        st.caption(caption)


TEMPLATE_NAMES = [p_.name for p_ in list_templates(root)]  # read once per refresh


def _tab_switched() -> None:
    # Only the open tab is drawn. Boxes on the other tabs weren't on screen, so fresh keys make
    # them reload from the project when you come back (same fix as for the Settings page).
    st.session_state.gen = st.session_state.get("gen", 0) + 1


tabs = st.tabs(TAB_LABELS, key="main_tabs", on_change=_tab_switched)
scroll_to_top_if_asked()

# ------------------------------------------------------------------ project

if tabs[0].open:  # only the open tab is drawn (faster)
    with tabs[0]:
        fc, PANES['cover'] = panes()
        with fc:
            with dsec("Project Info", key="p.info"):
                c1, c2 = st.columns(2)
                with c1:
                    field(P, "title", "Project title", "p.title",
                          placeholder="Standard Hyflex Classroom Upgrade")
                with c2:
                    field(P, "year", "Year", "p.year", help="Shown on the cover and at the start of the file name.")

                rk = K("p.roomtags")
                known = [r.get("name", "").strip() for r in data["rooms"] if r.get("name", "").strip()]
                if rk not in st.session_state:
                    st.session_state[rk] = list(P.get("room_list") or [])
                opts = list(dict.fromkeys(st.session_state[rk] + known))
                tags = st.multiselect("Rooms", opts, key=rk, accept_new_options=True,
                                      placeholder="Type a room number and press Enter (e.g. R101)",
                                      help="Add one or more rooms. Room numbers (like R101) also get an "
                                           "entry on the Rooms tab for their photos. You can also type "
                                           "other text, like 'SCI - 2 Rooms TBD'; it's printed as typed.")
                P["room_list"] = [t.strip() for t in tags if t.strip()]
                model.sync_rooms(data, uid)
                bk = K("p.buildings")
                if bk not in st.session_state:
                    st.session_state[bk] = list(P.get("buildings") or [])
                bopts = list(dict.fromkeys(st.session_state[bk] + LIB["picklists"].get("Buildings", [])))
                P["buildings"] = [b.strip() for b in st.multiselect(
                    "Buildings (optional)", bopts, key=bk, accept_new_options=True,
                    placeholder="Pick from your list or type a building and press Enter",
                    help="Printed on the cover, in the page headers and on each room page. With more "
                         "than one, each room picks its building on the Rooms tab (rooms start in the "
                         "first one).") if b.strip()]
                link_line("buildings", "Edit your buildings and their short names in",
                          "📋 Pick Lists > Buildings", on_click=open_page, args=("picklists", "Buildings"))
                model.sync_building_short(data, LIB.get("building_short", {}))
            with dsec("Cover Page", key="p.cover"):
                restore_row("cover", "the organization and cover title line")
                c1, c2 = st.columns(2)
                with c1:
                    field(P, "org", "Organization", "p.org")
                with c2:
                    field(P, "cover_line", "Cover page title line", "p.cover",
                          placeholder=model.SETTINGS["cover_line"],
                          help="Leave blank to use the default from 📝 Defaults > Project.")
                rev = P["revision"]
                vk = K("p.rev.on")
                if vk not in st.session_state:
                    st.session_state[vk] = bool(rev.get("on"))

                def rev_ticked(rev=rev, vk=vk, dk=K("p.rev.date")):
                    if st.session_state[vk] and not rev.get("date"):  # today, until you change it
                        now_ = time.localtime()
                        rev["date"] = st.session_state[dk] = f"{now_.tm_mon}/{now_.tm_mday}/{now_.tm_year}"

                rev["on"] = st.checkbox(
                    "Add revision number", key=vk, on_change=rev_ticked,
                    help="For a packet you already sent. Prints the revision, its date and what changed on the cover, and adds it to the page "
                         "footers and the file name, so the packet you sent before isn't replaced.")
                if rev["on"]:
                    c1, c2 = st.columns(2)
                    with c1:
                        field(rev, "number", "Revision", "p.rev.n", placeholder="2",
                              help="2 prints as Rev 2.")
                    with c2:
                        field(rev, "date", "Revision date", "p.rev.date", placeholder="12/1/2027")
                    field(rev, "changes", "What changed (optional, one per line)", "p.rev.changes", area=True,
                          height=90, placeholder="Added a second display in R101\nQuote due date moved to 8/15/2027")
                link_line("logo", "Add or change the logo in", "⚙️ Settings > Packet",
                          on_click=open_settings, args=("Packet",))
            with dsec("Key Dates", key="p.dates"):
                st.caption("These are the same dates as on the Timeline tab; changing one changes both.")
                dc = st.columns(4)
                mq, mi_, mh = (model.milestone(data, k) for k in ("quote", "install", "handover"))
                if mq:
                    with dc[0]:
                        date_box(data, mq, "date", "Quote due", "p.quote", help=DATE_HELP)
                        link_note(data, mq, "p.quote")
                if mi_:
                    with dc[1]:
                        date_box(data, mi_, "start", "Installation starts", "p.inst.s", placeholder="TBD", help=DATE_HELP)
                    with dc[2]:
                        date_box(data, mi_, "end", "Installation ends", "p.inst.e", placeholder="TBD", help=DATE_HELP)
                if mh:
                    with dc[3]:
                        date_box(data, mh, "date", "Final testing and handover", "p.hand", help=DATE_HELP)
                        link_note(data, mh, "p.hand")
                sub = data["submission"]
                wk = K("sub.walk")
                if wk not in st.session_state:
                    st.session_state[wk] = bool(sub.get("site_walk"))
                sub["site_walk"] = st.checkbox("Site walk available on request", key=wk,
                                               help="Adds a Site walk row to Key Dates on the cover.")
            with dsec("Contact", key="p.sub"):
                restore_row("submission", "the contact details")
                k = K("sub.on")
                if k not in st.session_state:
                    st.session_state[k] = bool(sub.get("enabled"))
                sub["enabled"] = st.checkbox("Show contact details on the cover page", key=k)
                if sub["enabled"]:
                    c1, c2 = st.columns(2)  # row by row, so Tab goes Name > Title > Email > Phone
                    with c1:
                        field(sub, "name", "Name", "sub.name", placeholder="Jane Doe")
                    with c2:
                        field(sub, "title", "Title (optional)", "sub.title",
                              placeholder="AV Services Manager")
                    c1, c2 = st.columns(2)
                    with c1:
                        field(sub, "email", "Email", "sub.email", placeholder="jdoe@example.edu")
                    with c2:
                        field(sub, "phone", "Phone (optional)", "sub.phone", placeholder="410-555-0100")
                    field(sub, "notes", "Notes (optional)", "sub.notes", area=True, height=70,
                          placeholder="e.g. Submit quotes as a PDF. Questions by email only.")

        with fc:
            nav(0)

# ------------------------------------------------------------------ timeline

if tabs[1].open:  # only the open tab is drawn (faster)
    with tabs[1]:
        fc, PANES['timeline'] = panes()
        with fc:
            tip(BULLETS_TIP + "  \n" + DATES_TIP, icon="✏️")
            for pi, phase in enumerate(T["phases"]):
                with dsec(phase["phase"], key=f"phase{pi}"):
                    restore_row(f"phase:{pi}",
                                f"the {phase['phase']} milestones and bullets (dates are kept)")
                    for mi, m in enumerate(phase["milestones"]):
                        with st.container(border=True):
                            c1, c2 = st.columns([3, 2], vertical_alignment="top")
                            c1.markdown(f"<div style='padding-top:0.45rem'><b>{html.escape(m['title'])}</b></div>",
                                        unsafe_allow_html=True)
                            hint = (LIB.get("timeline_hints") or {}).get(m.get("key"), "")
                            if hint:
                                c1.caption(hint)
                            with c2:
                                wk = f"t.{pi}.{mi}"
                                if m.get("key") in model.RANGE_KEYS:
                                    a, dash, b = st.columns([10, 1, 10], vertical_alignment="center")
                                    with a:
                                        date_box(data, m, "start", "Start", wk + ".s", placeholder="Start",
                                                 label_visibility="collapsed")
                                    dash.markdown("–")
                                    with b:
                                        date_box(data, m, "end", "End", wk + ".e", placeholder="End",
                                                 label_visibility="collapsed")
                                else:
                                    date_box(data, m, "date", m["title"], wk + ".d",
                                             label_visibility="collapsed", placeholder="TBD")
                                    if m.get("key") in model.LINKED:
                                        link_note(data, m, wk)
                            # a toggle, since panels can't hold another expander
                            if st.toggle(f"Edit bullets ({len(m.get('bullets', []))})",
                                         key=K(f"t.{pi}.{mi}.bt")):
                                _bound(K(f"t.{pi}.{mi}.b"), "Bullets",
                                       lambda m=m: "\n".join(m.get("bullets", [])),
                                       lambda v, m=m: m.__setitem__(
                                           "bullets", [x for x in v.splitlines() if x.strip()]),
                                       area=True, height=110, label_visibility="collapsed")
            k = K("t.firm")
            if k not in st.session_state:
                st.session_state[k] = bool(T.get("firm_install"))
            T["firm_install"] = st.checkbox(
                "Installation window is firm (note says all dates are estimates *except* installation)", key=k)
            st.caption(f"Note printed under the timeline: {T['note_firm' if T['firm_install'] else 'note_rough']}")
            link_line("tl_note", "Change this wording in", "📝 Defaults > Timeline",
                      on_click=open_page, args=("defaults", "Timeline"))

        with fc:
            nav(1)

# ------------------------------------------------------------------ scope


def requirement_box(cat: str, req: dict) -> None:
    """One System Requirements category in its own bordered box."""
    if cat in model.OPTIONAL_CATS:
        sk = model.OPTIONAL_CATS[cat]
        ck = K(f"s.{cat}.on")
        if ck not in st.session_state:
            st.session_state[ck] = bool(S.get(sk, True))

        def redraw(ck=ck, sk=sk):
            S[sk] = st.session_state[ck]
            st.session_state.gen += 1  # boxes reload from the saved text when shown again

        S[sk] = st.checkbox(f"Include {cat} section", key=ck, on_change=redraw,
                            help=f"Untick to leave {cat} out of the packet and hide it here. "
                                 "The text is kept for if you tick it again.")
        if not S[sk]:
            return
    field(req, cat, f"{cat} requirements",
          f"s.req.{cat}", area=True, height=160)
    picker(LIB, cat, K(f"s.req.{cat}"))
    if cat == "Control" and LIB["control_presets"]:
        names = [p["name"] for p in LIB["control_presets"]]
        c1, c2 = st.columns([4, 3], vertical_alignment="bottom")
        c1.selectbox("Standard Control wording", names, key=K("s.ctrl.preset"))

        def use_preset():
            pr = next(p for p in LIB["control_presets"]
                      if p["name"] == st.session_state[K("s.ctrl.preset")])
            st.session_state[K("s.req.Control")] = pr["text"]

        c2.button("Replace Control box with this", on_click=use_preset)


if tabs[2].open:  # only the open tab is drawn (faster)
    with tabs[2]:
        fc, PANES['scope'] = panes()
        with fc:
            tip(BULLETS_TIP + "  \n" + TABLE_TIP, icon="✏️")
            with dsec("Design Intent"):
                restore_row("design_intent", "the Design Intent")
                ik = K("s.Intent.on")
                if ik not in st.session_state:
                    st.session_state[ik] = bool(S.get("include_design_intent", False))

                def intent_redraw(ik=ik):
                    S["include_design_intent"] = st.session_state[ik]
                    st.session_state.gen += 1  # the box reloads from the saved text when shown again

                S["include_design_intent"] = st.checkbox(
                    "Include Design Intent section", key=ik, on_change=intent_redraw,
                    help="Tick to add a short paragraph on what the room should achieve, printed "
                         "first in Project Details. The text is kept if you untick it again.")
                if S["include_design_intent"]:
                    field(S, "design_intent", "Design Intent (paragraph)", "s.intent", area=True,
                          height=100, label_visibility="collapsed")

            with dsec("System Requirements", review=False):  # its sub-sections have the ticks
                data.get("review", {}).pop("System Requirements", None)
                req = S["requirements"]
                for cat in D.REQUIREMENT_CATEGORIES:
                    req.setdefault(cat, "")
                if model.room_count(data) >= 2:
                    pk = K("s.perroom")
                    if pk not in st.session_state:
                        st.session_state[pk] = bool(S.get("per_room_line", True))
                    S["per_room_line"] = st.checkbox(
                        f'Start with "{model.PER_ROOM_LINE}"', key=pk,
                        help="Shown because this project has 2 or more rooms. List each system once; "
                             "put small differences under a line like 'Main display (one per room):' "
                             "with '- R103: ...' sub-bullets, or use Room-specific requirements on the "
                             "Rooms tab.")
                with st.container(border=True):
                    section_head("AV Sources", "av_sources", small=True, review=True)
                    field(S, "av_sources", "AV Sources", "s.avsrc", area=True, height=110,
                          label_visibility="collapsed", placeholder="OFE Room PC (Default)\nHDMI Input",
                          help="Printed first in System Requirements as a numbered list.")
                    picker(LIB, "AV Sources", K("s.avsrc"))
                for cat in D.REQUIREMENT_CATEGORIES:
                    with st.container(border=True):
                        section_head(cat, f"req:{cat}", f"the {cat} requirements", small=True, review=True)
                        requirement_box(cat, req)

            with dsec("Furniture"):
                restore_row("furniture", "the furniture list and note")
                fk = K("s.Furniture.on")
                if fk not in st.session_state:
                    st.session_state[fk] = bool(S.get("include_furniture", True))

                def furn_redraw(fk=fk):
                    S["include_furniture"] = st.session_state[fk]
                    st.session_state.gen += 1  # the table reloads from the saved rows when shown again

                S["include_furniture"] = st.checkbox(
                    "Include Furniture section", key=fk, on_change=furn_redraw,
                    help="Untick to leave Furniture out of the packet and hide it here. "
                         "The list is kept for if you tick it again.")
                if S["include_furniture"]:
                    qty_table(S["furniture"], "furn", LIB, "Furniture", installed=False,
                              qty_required=False, furniture=True)
                    field(S, "furniture_note", "Furniture note (optional, printed under the table)",
                          "s.furn.note", placeholder="See attached documents for more information")
            with dsec("Owner Furnished Equipment"):
                restore_row("ofe", "the OFE list")
                qty_table(S["ofe"], "ofe", LIB, "OFE", installed=True, qty_required=True)
            with dsec("Deinstallation"):
                restore_row("deinstallation", "the deinstallation list")
                dk_ = K("s.Deinst.on")
                if dk_ not in st.session_state:
                    st.session_state[dk_] = bool(S.get("include_deinstallation", True))

                def deinst_redraw(dk_=dk_):
                    S["include_deinstallation"] = st.session_state[dk_]
                    st.session_state.gen += 1  # the table reloads from the saved rows when shown again

                S["include_deinstallation"] = st.checkbox(
                    "Include Deinstallation section", key=dk_, on_change=deinst_redraw,
                    help="Untick to leave Deinstallation out of the packet and hide it here. "
                         "The list is kept for if you tick it again.")
                if S["include_deinstallation"]:
                    qty_table(S["deinstallation"], "deinst", LIB, "Deinstallation", installed=False,
                              qty_required=False)

            with dsec("Deliverables"):
                restore_row("deliverables", "the deliverables")
                field(S, "deliverables", "Deliverables", "s.deliv", area=True, height=170,
                      label_visibility="collapsed")

            with dsec("Notes"):
                restore_row("notes", "the notes")
                lib_notes = [n["text"] for n in LIB["notes"]]
                all_notes = lib_notes + [n for n in S.get("notes_on", []) if n not in lib_notes]
                on = []
                for note in all_notes:
                    k = K("s.note." + note)
                    if k not in st.session_state:
                        st.session_state[k] = note in S.get("notes_on", [])
                    if st.checkbox(note, key=k):
                        on.append(note)
                S["notes_on"] = on
                field(S, "extra_notes", "Other notes (one per line)", "s.notes", area=True, height=80)

        with fc:
            nav(2)

# ------------------------------------------------------------------ files

FILE_SLOTS = [
    ("bom", "Bill of Materials", "bom"),
    ("drawings", "Line Drawings", "drawings"),
    ("architectural", "Architectural Drawings (optional)", "architectural"),
]

if tabs[4].open:  # only the open tab is drawn (faster)
    with tabs[4]:
        fc, PANES['files'] = panes()
        with fc:
            tip("PDFs are copied into the project folder, so the originals can move or change "
                "without breaking the project. Pages go into the packet exactly as exported.")
            _pdf_total = sum(_size(r) for k_, _l, _s in FILE_SLOTS for r in data["files"][k_]) + \
                sum(_size(d_["path"]) for d_ in data["files"]["product_docs"])
            _photo_total = sum(_size(ph["path"]) for r_ in data["rooms"] for ph in r_.get("photos", []))
            st.markdown(f"**Attached files: {fsize(_pdf_total + _photo_total)}** :gray[(PDFs "
                        f"{fsize(_pdf_total)} + room photos {fsize(_photo_total)}. Photos are "
                        "shrunk when the packet is built, so the PDF usually comes out smaller.)]")
            for key, label, subdir in FILE_SLOTS:
                lst = data["files"][key]
                with dsec(label, key=f"files.{key}", note=count_note([_size(r) for r in lst])):
                    for i, rel in enumerate(list(lst)):
                        c1, c0, c5, c2, c3, c4 = st.container(key=f"frow_{key}_{i}").columns(
                            [6, 1, 1, 1, 1, 1])
                        exists = (folder / rel).exists()
                        if exists:
                            file_link(c1, folder / rel, _size(rel), K(f"f.{key}.{i}.open"))
                        else:
                            c1.markdown("⚠️ missing: " + Path(rel).name)
                        with c0:
                            rename_file(lst, i, None, exists)
                        c2.button("↑", key=K(f"f.{key}.{i}.up"), on_click=move, args=(lst, i, -1), help="Move up")
                        c3.button("↓", key=K(f"f.{key}.{i}.dn"), on_click=move, args=(lst, i, 1), help="Move down")
                        with c5:
                            star_file(rel, key)
                        with c4:
                            delete_file(lst, i, None)
                    add_from_saved(key, subdir, lst)
                    ups = uploader(f"Add {label.split(' (')[0]} PDF(s)", key, ["pdf"])
                    if ups:
                        for up in ups:
                            lst.append(save_upload(up, subdir))
                        bump(key)
                        st.rerun()

            with dsec("Product Documentation (optional)", key="files.product_docs",
                      note=count_note([_size(d_["path"]) for d_ in data["files"]["product_docs"]])):
                docs = data["files"]["product_docs"]
                for i, doc in enumerate(list(docs)):
                    c1, c2, c0, c6, c3, c4, c5 = st.container(key=f"frow_{doc['id']}").columns(
                        [3, 3, 1, 1, 1, 1, 1], vertical_alignment="bottom")
                    exists = (folder / doc["path"]).exists()
                    if exists:
                        file_link(c1, folder / doc["path"], _size(doc["path"]), K(f"pd.{doc['id']}.open"))
                    else:
                        c1.markdown("⚠️ missing: " + Path(doc["path"]).name)
                    with c2:
                        field(doc, "label", "Label", f"pd.{doc['id']}.label",
                              help="Desk/rack, podium, OFE hardware, furniture specs. The label is "
                                   "used in the contents and bookmarks.")
                    with c0:
                        rename_file(docs, i, "path", exists)
                    c3.button("↑", key=K(f"pd.{doc['id']}.up"), on_click=move, args=(docs, i, -1), help="Move up")
                    c4.button("↓", key=K(f"pd.{doc['id']}.dn"), on_click=move, args=(docs, i, 1), help="Move down")
                    with c6:
                        star_file(doc["path"], "product_docs")
                    with c5:
                        delete_file(docs, i, "path")
                add_from_saved("product_docs", "product_docs", docs, docs=True)
                ups = uploader("Add product documentation PDF(s)", "product_docs", ["pdf"])
                if ups:
                    for up in ups:
                        docs.append({"id": uid(), "path": save_upload(up, "product_docs"),
                                     "label": Path(up.name).stem})
                    bump("product_docs")
                    st.rerun()

        with fc:
            nav(4)

# ------------------------------------------------------------------ rooms

if tabs[3].open:  # only the open tab is drawn (faster)
    with tabs[3]:
        fc, PANES['rooms'] = panes()
        with fc:
            tip("One photo page per room, with a Room Data table at the top. Photos are "
                "numbered through the whole packet, printed the same size, and rotated "
                "upright automatically. Extra photos continue on the next page.")
            rooms = data["rooms"]
            for ri, room in enumerate(list(rooms)):
                rid = room["id"]
                with st.expander(f"**🏫 {room.get('name') or 'New room'}**", expanded=True,
                                 key=K(f"r.{rid}.exp")):
                    st.markdown("<span class='room-anchor'></span>", unsafe_allow_html=True)
                    review_flag(f"room:{rid}")  # by id, so renaming the room keeps its tick
                    c1, c2, c3, c4 = st.container(key=f"roomrow_a_{rid}").columns([2, 2, 1, 2])
                    with c1:
                        field(room, "name", "Room name", f"r.{rid}.name", placeholder="R101",
                              on_change=rename_room, args=(room, K(f"r.{rid}.name")))
                    with c2:
                        field(room, "dimensions", "Measurements (L x W)", f"r.{rid}.dim",
                              placeholder="28'10\" x 25'",
                              help="Type measurements like 28'10\" x 25' to have the area worked out.")
                    with c3:
                        field(room, "height", "Ceiling height", f"r.{rid}.h", placeholder="9'")
                    with c4:
                        choice_field(room, "ceiling_tiles", "Ceiling tiles", TILE_SIZES,
                                     f"r.{rid}.tiles2")
                    area = model.room_area(room.get("dimensions", ""))
                    if area:
                        st.caption(f"Area: {area:,} sq ft (worked out from the measurements)")
                    c1, c2, c3, c4 = st.container(key=f"roomrow_b_{rid}").columns([2, 2, 1, 2])
                    with c1:
                        choice_field(room, "ceiling_type", "Ceiling type", CEILING_TYPES,
                                     f"r.{rid}.ctype")
                    with c2:
                        choice_field(room, "floor", "Floor type", FLOOR_TYPES, f"r.{rid}.floor")
                    with c3:
                        field(room, "seating", "Seating (optional)", f"r.{rid}.seat", placeholder="40")
                    with c4:
                        lk = K(f"r.{rid}.layout")
                        if lk not in st.session_state:
                            st.session_state[lk] = str(room.get("layout") or "4")
                        room["layout"] = st.selectbox(
                            "Photos per page", ["4", "6", "2"], key=lk,
                            format_func={"4": "4 (2 x 2)", "6": "6 (2 x 3, smaller)",
                                         "2": "2 (large, for details)"}.get)
                        if len(room["photos"]) > int(room["layout"]):  # only when there's a 2nd page
                            rk2 = K(f"r.{rid}.layout2")
                            if rk2 not in st.session_state:
                                st.session_state[rk2] = str(room.get("layout_rest") or "")
                            room["layout_rest"] = st.selectbox(
                                "Photos per page after the first", ["", "2", "4", "6"], key=rk2,
                                format_func={"": "Same", "2": "2 (large)", "4": "4 (2 x 2)",
                                             "6": "6 (2 x 3)"}.get,
                                help="e.g. 2 makes the leftover photos print larger on the next page.")
                    pbs = list(P.get("buildings") or [])
                    own = (room.get("building") or "").strip()
                    if own and own not in pbs:
                        pbs.append(own)  # a building since taken off the Project tab
                    if len(pbs) > 1:
                        bk = K(f"r.{rid}.bld")
                        if bk not in st.session_state:
                            st.session_state[bk] = own if own in pbs else pbs[0]
                        b1, _ = st.columns([4, 3])
                        bsel = b1.selectbox("Building", pbs, key=bk,
                                            help="Choose from the buildings on the Project tab.")
                        room["building"] = "" if bsel == (P.get("buildings") or [""])[0] else bsel
                    field(room, "notes", "Notes",
                          f"r.{rid}.notes",
                          placeholder="Current lectern and rack will be removed prior to install.")
                    field(room, "specific", "Room-specific requirements (optional)", f"r.{rid}.spec",
                          area=True, height=90,
                          help="Only what's different about this room. Printed under 'Room "
                               "Differences' in System Requirements and in a box on this room's "
                               "page. Leave empty if the room matches the others. " + BULLET_HINT,
                          placeholder="Epson L520U projector and screen instead of the Clear Touch")

                    photos = room["photos"]
                    per_row = 2 if st.session_state.get("show_preview", True) else 4
                    for row_start in range(0, len(photos), per_row):
                        cols = st.columns(per_row)
                        for j, ph in enumerate(photos[row_start:row_start + per_row]):
                            pi = row_start + j
                            with cols[j].container(border=True, key=f"photocard_{ph['id']}"):
                                p = folder / ph["path"]
                                direction = ""
                                if p.exists():
                                    try:
                                        img, direction = photo_view(
                                            str(p), p.stat().st_mtime, ph.get("crop") == "fit",
                                            int(ph.get("pos", 50)))
                                        st.image(img, width="stretch")
                                    except Exception:  # noqa: BLE001
                                        st.image(str(p), width="stretch")
                                else:
                                    st.warning(f"Missing: {ph['path']}")
                                field(ph, "caption", "Caption", f"ph.{ph['id']}.cap",
                                      placeholder="Front Left")
                                field(ph, "note", "Note under photo (optional)",
                                      f"ph.{ph['id']}.note")
                                fk = K(f"ph.{ph['id']}.fit")
                                if fk not in st.session_state:
                                    st.session_state[fk] = ph.get("crop") == "fit"
                                fit = st.checkbox("No crop (fit whole photo)", key=fk,
                                                  help="All photos print the same size (4:3). "
                                                       "Untick to fill the frame and trim the rest.")
                                ph["crop"] = "fit" if fit else "center"
                                if not fit and direction:
                                    sk = K(f"ph.{ph['id']}.pos")
                                    # the slider moves the view (right = see more of the right side)
                                    if sk not in st.session_state:
                                        st.session_state[sk] = int(ph.get("pos", 50))

                                    def nudge(sk=sk, ph=ph, step=1):
                                        step *= int(LIB["general"].get("nudge_step", 1) or 1)
                                        st.session_state[sk] = min(100, max(0, int(st.session_state[sk]) + step))
                                        ph["pos"] = st.session_state[sk]

                                    a1, a2, a3 = st.columns([1, 5, 1], vertical_alignment="bottom",
                                                            gap="small")
                                    ph["pos"] = a2.slider(
                                        "Position ↔" if direction == "x" else "Position ↕",
                                        0, 100, key=sk,
                                        help="Slide to move the view across the photo (right shows more of its right side). 50 is "
                                             "centered; use ‹ › to nudge it (step size in Settings > General).")
                                    a1.button("‹", key=K(f"ph.{ph['id']}.nl"), on_click=nudge,
                                              kwargs={"step": -1})
                                    a3.button("›", key=K(f"ph.{ph['id']}.nr"), on_click=nudge,
                                              kwargs={"step": 1})
                                with st.container(key=f"phbtns_{ph['id']}", horizontal=True, gap="small"):
                                    st.button("←", key=K(f"ph.{ph['id']}.up"), on_click=move,
                                              args=(photos, pi, -1))
                                    st.button("→", key=K(f"ph.{ph['id']}.dn"), on_click=move,
                                              args=(photos, pi, 1))
                                    st.button("✕", key=K(f"ph.{ph['id']}.rm"), on_click=photos.pop,
                                              args=(pi,))
                    unused = unused_photos(data)
                    if unused:
                        c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
                        rk = K(f"r.{rid}.readd")
                        c1.multiselect("Add back a photo removed earlier", unused, key=rk,
                                       format_func=lambda p_: Path(p_).name,
                                       help="Photos you removed are kept in the project folder. "
                                            "Pick them here instead of uploading them again.")

                        def readd(room=room, rk=rk):
                            for p_ in st.session_state.get(rk, []):
                                room["photos"].append({"id": uid(), "path": p_, "caption": "",
                                                       "note": "", "crop": "center", "pos": 50})
                            st.session_state[rk] = []

                        c2.button("Add back", key=K(f"r.{rid}.readd.go"), on_click=readd,
                                  disabled=not st.session_state.get(rk))
                    ups = uploader("Add photos", f"photos.{rid}", PHOTO_TYPES)
                    if bad_photos := st.session_state.get("bad_photos", {}).get(rid):
                        st.warning("Couldn't read " + ", ".join(md_escape(n) for n in bad_photos) + " as a photo, "
                                   "so it wasn't added. Open it on your computer, save it as a JPG and add that.")
                    if ups:
                        st.session_state.bad_photos = {rid: []}
                        with st.spinner("Preparing photos..."):
                            for up in ups:
                                with tempfile.TemporaryDirectory() as td:
                                    tmp = Path(td) / up.name
                                    tmp.write_bytes(up.getbuffer())
                                    base = model.slug(room.get("name") or "room").replace(" ", "_")
                                    dst = unique_path(folder / "files" / "photos",
                                                      f"{base}_{Path(up.name).stem}.jpg")
                                    try:
                                        out = pages.prepare_photo(tmp, dst)
                                    except Exception:  # noqa: BLE001 (damaged, or not really a photo)
                                        dst.unlink(missing_ok=True)
                                        st.session_state.bad_photos[rid].append(up.name)
                                        continue
                                rel = same_photo(out)  # uploaded before? reuse that file
                                if rel in {p_["path"] for p_ in photos}:
                                    st.session_state.toast = f"{up.name} is already in this room."
                                    continue
                                photos.append({"id": uid(), "path": rel,
                                               "caption": "", "note": "", "crop": "center", "pos": 50})
                        bump(f"photos.{rid}")
                        st.rerun()
                    btns = st.container(key=f"roombtns_{rid}", horizontal=True, gap="small")
                    btns.button("↑", key=K(f"r.{rid}.up"), on_click=move, args=(rooms, ri, -1),
                                help="Move room up")
                    btns.button("↓", key=K(f"r.{rid}.dn"), on_click=move, args=(rooms, ri, 1),
                                help="Move room down")
                    with delete_popover(btns, K(f"r.{rid}.rm"), "Delete this room"):
                        st.write(f"Delete **{room.get('name') or 'this room'}** and its photo list? "
                                 "The photo files stay in the project folder.")

                        def delete_room(ri=ri):
                            model.delete_room(data, ri)
                            st.session_state[K("p.roomtags")] = list(P["room_list"])

                        st.button("Yes, delete", key=K(f"r.{rid}.rm"), type="primary", on_click=delete_room)

            def add_room():
                r = model.new_room()
                r["id"] = uid()
                rooms.append(r)

            st.button("➕ Add room", on_click=add_room, type="primary")

        with fc:
            nav(3)

# ------------------------------------------------------------------ build

if tabs[5].open:  # only the open tab is drawn (faster)
    with tabs[5]:
        fc, PANES['build'] = panes()
        with fc:
            with dsec("Checks", key="b.checks"):
                result = assemble.check(folder, data)
                if result.problems:
                    st.error("Fix these before building:\n\n" + "\n".join(f"- {p}" for p in result.problems))
                marked = [(k_, v_) for k_, v_ in data.get("review", {}).items() if v_]
                if marked:
                    def go_review(label, tab):
                        go_tab(tab if tab in TAB_LABELS else TAB_LABELS[0])
                        st.session_state.scroll_top = False
                        st.session_state.jump_to = review_slug(label)

                    with st.container(key="reviewbox"):
                        st.markdown("🚩 **Marked for review**")
                        for m_, tab_ in marked:
                            where = f"  ·  {tab_.split(' · ')[-1]}" if isinstance(tab_, str) else ""
                            with st.container(horizontal=True, gap="small", vertical_alignment="center"):
                                st.button(f"{model.review_label(data, m_)}{where}",
                                          key=f"revgo.{review_slug(m_)}", type="tertiary",
                                          icon=":material/arrow_forward:", on_click=go_review,
                                          args=(m_, tab_ if isinstance(tab_, str) else ""))
                                st.button("Clear", key=f"revdone.{review_slug(m_)}", type="tertiary",
                                          on_click=data["review"].pop, args=(m_, None))
                if result.warnings:
                    st.warning("Worth a look (you can still build):\n\n"
                               + "\n".join(f"- {w}" for w in result.warnings))
                if not result.problems and not result.warnings and not marked:
                    st.success("Everything looks complete.")
                if result.optional:
                    st.caption("Not attached (optional): " + ", ".join(result.optional) + ".")
            with dsec("Output", key="b.output"):
                field(P, "output_name", "Output file name (leave blank for the default)", "p.out",
                      placeholder=model.default_output_name(data))
                link_line("pattern", "The default comes from the file name pattern in",
                          "⚙️ Settings > Packet", on_click=open_settings, args=("Packet",))
                st.caption(f"Saves to `{folder / 'output' / model.output_name(data)}`")
                ok_ = "build_open_pdf"
                if ok_ not in st.session_state:
                    st.session_state[ok_] = bool(settings.get("open_after_build", False))
                open_after = st.checkbox("Open the PDF after building", key=ok_,
                                         help="Remembered on this PC.")
                if open_after != bool(settings.get("open_after_build", False)):
                    settings["open_after_build"] = open_after
                    save_settings(settings)
                if EDITING_TPL:
                    st.info("Building is off while editing a template. Make a project from it "
                            "(+ beside Open a project) to build a packet.")
                c1, c2 = st.columns(2)
                clicked = False
                if c1.button("📄 Build packet PDF", type="primary",
                             disabled=bool(result.problems) or EDITING_TPL):
                    clicked = True
                    if save_project():
                        with st.spinner("Building..."):
                            try:
                                out, n = assemble.build(folder, data)
                                st.session_state.last_build = (str(out), n)
                                if open_after:
                                    open_in_explorer(Path(out))
                            except assemble.FileInUse as e:
                                st.session_state.last_build = None
                                st.error(str(e))
                            except Exception as e:  # noqa: BLE001
                                st.session_state.last_build = None
                                st.exception(e)
                    elif st.session_state.get("lost"):
                        st.rerun()  # lost_page() asks what to do
                if c2.button("📝 Word copy", disabled=EDITING_TPL,
                             help="An editable .docx of the Timeline and Project Details pages."):
                    clicked = True
                    out = folder / "output" / (Path(model.output_name(data)).stem + " - Timeline and Project Details.docx")
                    try:
                        if assemble.in_use(out):
                            raise PermissionError
                        from packet import docx_export  # only when needed, for a faster start
                        docx_export.export(data, out)
                    except PermissionError:
                        st.error(assemble.IN_USE_MSG.format(name=out.name))
                    else:
                        st.success(f"Saved {out.name} in the output folder. The packet is built from this "
                               "form, so copy any wording changes back here too.")

                lb = st.session_state.get("last_build")
                if lb and Path(lb[0]).exists():
                    out = Path(lb[0])
                    size = out.stat().st_size / 1024 / 1024
                    st.success(f"Built **{out.name}**: {lb[1]} pages, {size:.1f} MB")
                    d1, d3, d2 = st.columns(3)
                    d1.download_button("Download PDF", lambda out=out: out.read_bytes(), file_name=out.name,
                                       mime="application/pdf")
                    if d3.button("Open PDF"):
                        open_in_explorer(out)
                    if d2.button("Open output folder"):
                        open_in_explorer(out.parent)
                if clicked:  # the message is at the end of the tab, maybe below the window
                    st.iframe(SHOW_RESULT_JS.replace("STAMP", str(time.time())), height=1)

        with fc:
            nav(5)

# ------------------------------------------------------------------ previews
# Drawn last, after every field has been read, so each preview reflects the
# latest edit even when it was made on another tab.

@st.cache_data(max_entries=40, show_spinner=False)
def render_section(kind: str, data_yaml: str, folder_str: str, room_id: str,
                   needles: tuple, look: tuple, _mtimes: tuple):
    del look  # only part of the cache key: accent, logo etc. are read from model.SETTINGS
    d = yaml.safe_load(data_yaml)
    if kind == "cover":
        parts = assemble._parts(Path(folder_str), d)  # section list only, nothing rendered
        contents = [(p.title, "-", p.level) for p in parts[1:]]
        pdf = pages.cover_pdf(d, contents, 0)
    elif kind == "timeline":
        pdf = pages.timeline_pdf(d, 1, 0)
    elif kind == "scope":
        pdf = pages.scope_pdf(d, 1, 0)
    else:
        room = next(r for r in d["rooms"] if r.get("id") == room_id)
        pdf = pages.room_pdf(room, Path(folder_str), d, 1, 0)
    return preview.render(pdf, list(needles))


@st.cache_data(max_entries=200, show_spinner=False)
def thumb(path: str, mtime: float, all_pages: bool = False):
    del mtime  # only part of the cache key, so a changed file gets a fresh thumbnail
    return preview.thumbnail(path, width_px=260, first_only=not all_pages)


prev_data = st.session_state.get("prev_data")
new_changes = preview.changes(prev_data, data) if prev_data else {}
if new_changes:
    st.session_state.highlights = new_changes
    st.session_state.fresh = set(new_changes)  # groups whose page should jump to the change
else:
    st.session_state.fresh = set()
st.session_state.prev_data = copy.deepcopy(data)
HL = st.session_state.get("highlights", {})
data_yaml = yaml.safe_dump(data, sort_keys=False)


def show_pages(pane, group: str, kind: str, room_id: str = ""):
    needles = tuple(HL.get(group, []))
    try:
        s_ = model.SETTINGS
        look = (s_["accent"], s_["cover_line"], s_["logo"], s_["logo_pos"],
                Path(s_["logo"]).stat().st_mtime_ns if s_["logo"] else 0)
        images, marked = render_section(kind, data_yaml, str(folder), room_id, needles, look, ())
    except Exception as e:  # noqa: BLE001
        pane.error(f"Preview failed: {e}")
        return
    key = K(f"pv.{group}")
    options = list(range(1, len(images) + 1))
    if group in st.session_state.fresh and marked:
        st.session_state[key] = marked[0] + 1
    if st.session_state.get(key) not in options:
        st.session_state[key] = 1
    with pane:
        if len(images) > 1:
            # labels must stay the same between runs, or the control resets to page 1
            st.segmented_control("Page", options, key=key, format_func=lambda n: f"Page {n}")
        page = st.session_state.get(key) or 1
        st.image(images[page - 1], width="stretch")
        if marked:
            st.caption("Your latest change is highlighted in yellow"
                       + (f" (page {', '.join(str(m + 1) for m in marked)})." if len(images) > 1 else "."))


if st.session_state.get("show_preview", True):
    for _kind in ("cover", "timeline", "scope"):
        if PANES.get(_kind) is not None:
            show_pages(PANES[_kind], _kind, _kind)

    if PANES.get("rooms") is not None:
        with PANES["rooms"]:
            if data["rooms"]:
                ids = [r["id"] for r in data["rooms"]]
                names = {r["id"]: r.get("name") or "New room" for r in data["rooms"]}
                rkey = K("pv.room")
                changed = [g.split(":", 1)[1] for g in st.session_state.fresh if g.startswith("room:")]
                if changed and changed[0] in ids:
                    st.session_state[rkey] = changed[0]
                if st.session_state.get(rkey) not in ids:
                    st.session_state[rkey] = ids[0]
                if len(ids) > 1:
                    st.selectbox("Room", ids, key=rkey, format_func=lambda i: names[i])
                rid = st.session_state[rkey]
        if data["rooms"]:
            show_pages(PANES["rooms"], f"room:{rid}", "room", rid)
        else:
            PANES["rooms"].caption("Add a room to see its photo page.")

    if PANES.get("files") is not None:
        with PANES["files"]:
            st.caption("First page of each attached PDF, in packet order.")
            f = data["files"]
            items = ([("Bill of Materials", p) for p in f["bom"]]
                     + [("Line Drawings", p) for p in f["drawings"]]
                     + [("Architectural Drawings", p) for p in f["architectural"]]
                     + [(d.get("label") or Path(d["path"]).stem, d["path"]) for d in f["product_docs"]])
            if not items:
                st.caption("Nothing attached yet.")
            for i, (label, rel) in enumerate(items):
                p = folder / rel
                if i % 2 == 0:
                    cols = st.columns(2)
                with cols[i % 2]:
                    if p.exists():
                        try:
                            imgs, n = thumb(str(p), p.stat().st_mtime)
                            st.image(imgs[0], width="stretch")
                            st.caption(f"{label} · {n} page{'s' if n != 1 else ''}")
                        except Exception:  # noqa: BLE001
                            st.caption(f"{label}: can't preview this PDF")
                    else:
                        st.caption(f"{label}: file missing")

    if PANES.get("build") is not None:
        with PANES["build"]:
            lb = st.session_state.get("last_build")
            if lb and Path(lb[0]).exists():
                out = Path(lb[0])
                st.caption(f"Every page of the last build ({lb[1]} pages).")
                imgs, _ = thumb(str(out), out.stat().st_mtime, all_pages=True)
                for i, im in enumerate(imgs):
                    if i % 3 == 0:
                        cols = st.columns(3)
                    with cols[i % 3]:
                        st.image(im, width="stretch")
                        st.caption(str(i + 1))
            else:
                st.caption("Build the packet to see every page here.")

# ------------------------------------------------------------------ autosave

save_library_if_changed()
save_project()
quit_if_asked()
