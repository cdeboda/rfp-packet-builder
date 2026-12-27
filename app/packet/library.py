"""Your library: pick lists and standard wording shared by all projects.

Saved as library.yaml in the data folder, so it travels with your
projects. The first time, it is filled from packet/defaults.py and the
templates in the data folder.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

import yaml

from . import defaults as D
from . import safety
from .model import LIB_BACKUPS, SETTINGS, replace_file
from .model import CONTACT_FIELDS, LINKED, RANGE_KEYS, migrate_contact, furniture_item_text, migrate_milestones, parse_bullets, split_qty, sync_dates, to_dash

QTY_SECTIONS = ("OFE", "Deinstallation")


def strip_qty(items: list[str]) -> list[str]:
    """Pick list items for OFE/Deinstallation are stored without quantities."""
    out = []
    for it in items:
        _, text, _ = split_qty(it.splitlines()[0] if it else "")
        if text and text not in out:
            out.append(text)
    return out

LIB_FILE = "library.yaml"
# In the order they're used: Buildings (Project tab), then the Details tab boxes top to bottom.
PICK_SECTIONS = ["Buildings", "AV Sources", "Video", "Audio", "Conferencing", "Control", "Furniture",
                 "OFE", "Deinstallation"]


def split_items(text: str) -> list[str]:
    """Split a bullet box into items: each top-level line together with the
    indented sub-bullet lines under it."""
    items: list[list[str]] = []
    for raw in (text or "").splitlines():
        if not raw.strip():
            continue
        level = parse_bullets(raw)[0][0] if parse_bullets(raw) else 0
        if level == 0 or not items:
            items.append([raw.strip()])
        else:
            items[-1].append(raw.rstrip())
    return ["\n".join(i) for i in items]


def _norm(item: str) -> str:
    return " ".join(t for _, t in parse_bullets(item)).lower()


def merge_items(existing: list[str], new: list[str]) -> tuple[list[str], int]:
    seen = {_norm(i) for i in existing}
    out, added = list(existing), 0
    for item in new:
        if _norm(item) not in seen:
            out.append(item)
            seen.add(_norm(item))
            added += 1
    return out, added


def split_building(text: str) -> tuple[str, str]:
    """'Science Building | SCI' or '... (SCI)' -> (name, short)."""
    text = (text or "").strip()
    if "|" in text:
        name, _, short = text.partition("|")
        return name.strip(), short.strip()
    m = re.match(r"^(.*?)\s*\(([^()]{1,12})\)$", text)
    return (m.group(1).strip(), m.group(2).strip()) if m else (text, "")


def split_buildings(lib: dict) -> None:
    """Move short names typed into building names, '(SCI)' or '| SCI', into building_short."""
    shorts = lib.setdefault("building_short", {})
    out = []
    for item in lib["picklists"].get("Buildings", []):
        name, short = split_building(item)
        if name and name not in out:
            out.append(name)
            if short:
                shorts[name] = short
    lib["picklists"]["Buildings"] = out
    for k in [k for k in shorts if k not in out]:
        del shorts[k]


def default_library(templates_dir: Path | None = None) -> dict:
    picks = {s: [] for s in PICK_SECTIONS}
    picks["OFE"] = list(D.OFE_LIBRARY)
    picks["AV Sources"] = list(D.AV_SOURCES)
    if templates_dir and Path(templates_dir).is_dir():
        for t in sorted(Path(templates_dir).iterdir()):
            f = t / "project.yaml"
            if not f.exists():
                continue
            try:
                scope = (yaml.safe_load(f.read_bytes().decode("utf-8")) or {}).get("scope", {})
            except (yaml.YAMLError, ValueError, AttributeError):
                continue  # a damaged template: opening it says so
            boxes = dict(scope.get("requirements", {}))
            ofe, de = scope.get("ofe", ""), scope.get("deinstallation", "")
            if isinstance(ofe, list):
                ofe = "\n".join(r.get("item", "") for r in ofe)
            if isinstance(de, list):
                de = "\n".join(r.get("item", "") for r in de)
            furn = scope.get("furniture", "")
            if isinstance(furn, list):
                furn = "\n".join(furniture_item_text(r) for r in furn)
            boxes.update(Furniture=furn, OFE=ofe, Deinstallation=de)
            boxes["AV Sources"] = scope.get("av_sources", "")
            for sec, text in boxes.items():
                if sec in picks:
                    picks[sec], _ = merge_items(picks[sec], split_items(text or ""))
    for sec in QTY_SECTIONS:
        picks[sec] = strip_qty(picks[sec])
    for sec in picks:
        if sec not in QTY_SECTIONS:
            picks[sec] = [to_dash(i) for i in picks[sec]]
    timeline = copy.deepcopy(D.TIMELINE)
    migrate_milestones(timeline)
    sync_dates(timeline)
    return {
        "general": {
            "org": D.ORG_NAME,
            "cover_line": "Request for Proposal: AV Contractor",
            "timeline_note_rough": D.TIMELINE_NOTE_ROUGH,
            "timeline_note_firm": D.TIMELINE_NOTE_FIRM_INSTALL,
            "contact_name": "",
            "contact_title": "",
            "contact_email": "",
            "contact_phone": "",
            "contact_notes": "",
            "submission_on": False,
            "site_walk": False,
            "accent": "#1F3864",
            "name_pattern": "{year} - {title} - {rooms}",
            "logo_on": True,  # show the logo on the cover, once one is uploaded
            "logo_pos": "center",  # or "left" / "right"
            "backup_every": 10,
            "backup_keep": 30,
            "photos_per_page": "4",  # what a new room starts with
            "nudge_step": 1,  # photo Position arrows: how far one click moves the slider
            "show_tips": True,  # the blue how-to boxes on the Timeline and Details tabs
        },
        "picklists": picks,
        "building_short": {},  # Buildings list: full name -> short name for headers
        "control_presets": [
            {"name": "Baseline code (no wholesale rewrites)", "text": D.CONTROL_BASELINE},
            {"name": "Custom implementation (code as reference)", "text": D.CONTROL_CUSTOM},
        ],
        "notes": [{"text": n, "default_on": i in D.DEFAULT_NOTES_ON}
                  for i, n in enumerate(D.STANDARD_NOTES)],
        "deliverables": "\n".join(D.DELIVERABLES),
        "timeline": timeline,
        "timeline_hints": dict(D.TIMELINE_HINTS),
    }


def load(root: Path, templates_dir: Path | None = None, file: Path | None = None) -> dict:
    """library.yaml (or `file`, a backup of it). Raises Damaged when its contents can't be read."""
    base = default_library(templates_dir)
    f = file or Path(root) / LIB_FILE
    if not f.exists():
        return base
    raw = f.read_bytes()
    try:
        lib = yaml.safe_load(raw.decode("utf-8"))
        if not isinstance(lib, dict):
            raise ValueError("it's empty")
        return _complete(lib, base)
    except (yaml.YAMLError, ValueError, TypeError, KeyError, AttributeError) as e:
        raise safety.Damaged(f"{f.name}: {e}") from e


def load_newest_backup(root: Path, templates_dir: Path | None = None) -> tuple[dict, Path | None]:
    """The newest backup that can be read, else the built-in wording."""
    for f in safety.backups(Path(root) / LIB_BACKUPS, "library"):
        try:
            return load(root, templates_dir, f), f
        except (safety.Damaged, OSError):
            continue
    return default_library(templates_dir), None


def _complete(raw: dict, base: dict) -> dict:
    """Read any layout, and add what a newer version expects."""
    lib = _from_file(raw)
    for k, v in base.items():
        if k not in lib:
            lib[k] = v
        elif isinstance(v, dict) and isinstance(lib[k], dict):
            for kk, vv in v.items():
                lib[k].setdefault(kk, vv)
    for sec in PICK_SECTIONS:
        lib["picklists"].setdefault(sec, base["picklists"].get(sec, []))
    migrate_milestones(lib["timeline"])
    sync_dates(lib["timeline"])
    for ph in lib["timeline"]:  # the review meeting (and others) are no longer linked
        for m in ph["milestones"]:
            if m.get("key") not in LINKED:
                m.pop("linked", None)
    for sec in QTY_SECTIONS:
        lib["picklists"][sec] = strip_qty(lib["picklists"].get(sec, []))
    for sec, items in lib["picklists"].items():
        if sec not in QTY_SECTIONS:
            lib["picklists"][sec] = [to_dash(i) for i in items]
    split_buildings(lib)
    migrate_contact(lib["general"], prefix="contact_")
    lib["deliverables"] = lib["deliverables"].replace(
        ", with warranty periods starting at final acceptance", "")
    for pr in lib["control_presets"]:
        pr["text"] = to_dash(pr.get("text", ""))
    return lib


# library.yaml is laid out like the Settings tabs. In memory the app keeps the older flat
# layout (general holds everything); the conversion happens only when the file is read or
# written, and older files are converted the first time they are read.
_FILE_GENERAL = ["accent", "name_pattern", "logo_on", "logo_pos", "photos_per_page", "nudge_step", "show_tips",
                 "backup_every", "backup_keep"]
_FILE_PROJECT = ["org", "cover_line", "site_walk"]
_FILE_CONTACT = {"show_on_cover": "submission_on", "name": "contact_name",
                 "title": "contact_title", "email": "contact_email",
                 "phone": "contact_phone", "notes": "contact_notes"}
_FILE_TIMELINE_NOTES = {"note_rough": "timeline_note_rough", "note_firm": "timeline_note_firm"}
_FILE_SECTIONS = ("general", "templates", "project", "contact", "timeline", "details", "picklists")
_OLD_MARKERS = ("templates_moved", "_added_warranty_code")  # one-time flags, no longer used


def _from_file(raw: dict) -> dict:
    """library.yaml as written (either layout) -> the flat layout the app uses."""
    raw = dict(raw or {})
    for k in _OLD_MARKERS:
        raw.pop(k, None)
    if not isinstance(raw.get("timeline"), dict):  # older flat file: already the app's layout
        return raw
    lib = {k: v for k, v in raw.items() if k not in _FILE_SECTIONS}
    g = dict(raw.get("general") or {})
    g.update(raw.get("project") or {})
    for fk, k in _FILE_CONTACT.items():
        if fk in (raw.get("contact") or {}):
            g[k] = raw["contact"][fk]
    tl = raw.get("timeline") or {}
    for fk, k in _FILE_TIMELINE_NOTES.items():
        if fk in tl:
            g[k] = tl[fk]
    lib["general"] = g
    if "default" in (raw.get("templates") or {}):
        lib["default_template"] = raw["templates"]["default"] or ""
    if "phases" in tl:
        lib["timeline"] = tl["phases"]
    if "typical" in tl:
        lib["timeline_hints"] = tl["typical"]
    det = raw.get("details") or {}
    for k in ("control_presets", "deliverables", "notes"):
        if k in det:
            lib[k] = det[k]
    picks = dict(raw.get("picklists") or {})
    if "Buildings" in picks:
        names, shorts = [], {}
        for b in picks["Buildings"] or []:
            if isinstance(b, dict):
                name, short = str(b.get("name") or "").strip(), str(b.get("short") or "").strip()
            else:
                name, short = split_building(str(b))
            if name and name not in names:
                names.append(name)
                if short:
                    shorts[name] = short
        picks["Buildings"] = names
        lib["building_short"] = shorts
    lib["picklists"] = picks
    return lib


def _to_file(lib: dict) -> dict:
    """The app's flat layout -> library.yaml, in the order of the Settings tabs."""
    g = dict(lib.get("general") or {})
    used = set(_FILE_GENERAL) | set(_FILE_PROJECT) | set(_FILE_CONTACT.values()) \
        | set(_FILE_TIMELINE_NOTES.values())
    general = {k: g[k] for k in _FILE_GENERAL if k in g}
    general.update({k: v for k, v in g.items() if k not in used})  # anything newer stays here
    phases = copy.deepcopy(lib.get("timeline") or [])
    for ph in phases:  # printed dates that the app rebuilds are left out of the file
        for m in ph.get("milestones", []):
            if (m.get("key") in RANGE_KEYS and "start" in m) or \
                    (m.get("key") in LINKED and m.get("linked", True)):
                m.pop("date", None)
    shorts = lib.get("building_short") or {}
    picks = dict(lib.get("picklists") or {})
    picks = {**{s: picks[s] for s in PICK_SECTIONS if s in picks},
             **{s: v for s, v in picks.items() if s not in PICK_SECTIONS}}
    if "Buildings" in picks:
        picks["Buildings"] = [{"name": b, "short": shorts[b]} if shorts.get(b) else {"name": b}
                              for b in picks["Buildings"]]
    out = {
        "general": general,
        "templates": {"default": lib.get("default_template", "")},
        "project": {k: g[k] for k in _FILE_PROJECT if k in g},
        "contact": {fk: g[k] for fk, k in _FILE_CONTACT.items() if k in g},
        "timeline": {**{fk: g[k] for fk, k in _FILE_TIMELINE_NOTES.items() if k in g},
                     "phases": phases, "typical": lib.get("timeline_hints", {})},
        "details": {k: lib[k] for k in ("control_presets", "deliverables", "notes") if k in lib},
        "picklists": picks,
    }
    skip = {"general", "default_template", "timeline", "timeline_hints", "control_presets",
            "deliverables", "notes", "picklists", "building_short", *_OLD_MARKERS}
    out.update({k: v for k, v in lib.items() if k not in skip})
    return out


def dump(lib: dict) -> str:
    return yaml.safe_dump(_to_file(lib), sort_keys=False, allow_unicode=True, width=100)


def save(root: Path, lib: dict) -> None:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / (LIB_FILE + ".tmp")
    tmp.write_text(dump(lib), encoding="utf-8")
    safety.keep_copy(root / LIB_FILE, root / LIB_BACKUPS, "library", SETTINGS.get("backup_every", 10),
                     SETTINGS.get("backup_keep", 30))
    replace_file(tmp, root / LIB_FILE)


def file_is_current(root: Path, lib: dict) -> bool:
    """False when library.yaml is missing or in an older layout, so it should be rewritten."""
    f = Path(root) / LIB_FILE
    try:
        return f.read_text(encoding="utf-8") == dump(lib)
    except (OSError, ValueError):
        return False


def apply_to_new_project(data: dict, lib: dict) -> dict:
    """Fill a brand-new project's standard wording from the library."""
    g = lib["general"]
    data["project"]["org"] = g.get("org") or D.ORG_NAME
    data["project"]["cover_line"] = g.get("cover_line", "")
    data["timeline"]["phases"] = copy.deepcopy(lib["timeline"])
    sync_dates(data)
    data["timeline"]["note_rough"] = g.get("timeline_note_rough", D.TIMELINE_NOTE_ROUGH)
    data["timeline"]["note_firm"] = g.get("timeline_note_firm", D.TIMELINE_NOTE_FIRM_INSTALL)
    data["scope"]["deliverables"] = lib["deliverables"]
    data["scope"]["notes_on"] = [n["text"] for n in lib["notes"] if n.get("default_on")]
    if lib["control_presets"]:
        data["scope"]["requirements"]["Control"] = lib["control_presets"][0]["text"]
    data["submission"]["enabled"] = bool(g.get("submission_on"))
    data["submission"]["site_walk"] = bool(g.get("site_walk"))
    fill_contacts(data, lib)
    return data


def fill_contacts(data: dict, lib: dict) -> None:
    """Default contact details, where the project has none."""
    g, sub = lib["general"], data["submission"]
    if any((sub.get(k) or "").strip() for k in ("name", "email", "phone")):
        return  # the project (or its template) has its own contact
    for k in CONTACT_FIELDS:
        if not (sub.get(k) or "").strip() and (g.get("contact_" + k) or "").strip():
            sub[k] = g["contact_" + k]
