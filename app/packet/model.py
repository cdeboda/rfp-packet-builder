"""Project data: a folder holding project.yaml plus the files you add.

Layout of a project folder:
    project.yaml          all answers from the form
    files/bom/            BOM PDF(s)
    files/drawings/       line drawing PDF(s)
    files/architectural/  architectural drawing PDF(s)
    files/product_docs/   product documentation PDFs
    files/photos/         room photos (already resized)
    output/               finished packets
"""
from __future__ import annotations

import copy
import re
import shutil
from datetime import date
from pathlib import Path

import yaml

from . import defaults as D
from . import safety
from .safety import Damaged

PROJECT_FILE = "project.yaml"
FILE_DIRS = ["bom", "drawings", "architectural", "product_docs", "photos"]


def new_project(title: str = "", rooms: str = "") -> dict:
    return {
        "project": {
            "title": title,
            "rooms": rooms,
            "org": D.ORG_NAME,
            "year": str(date.today().year),
            "output_name": "",
            "cover_line": "Request for Proposal: AV Contractor",
            "room_list": [],
            "buildings": [],  # all the project's buildings; rooms pick one (blank = the first)
            "building_short": {},  # short names for the buildings above (from Settings)
            "revision": {"on": False, "number": "2", "date": "", "changes": ""},  # a packet sent again
        },
        "timeline": {
            "phases": copy.deepcopy(D.TIMELINE),
            "firm_install": False,
            "note_rough": D.TIMELINE_NOTE_ROUGH,
            "note_firm": D.TIMELINE_NOTE_FIRM_INSTALL,
        },
        "scope": {
            "design_intent": "",
            "requirements": {
                "Video": "",
                "Audio": "",
                "Conferencing": "",
                "Control": D.CONTROL_BASELINE,
            },
            "furniture": [],       # list of {"qty", "item", "details", "ofe"}
            "furniture_note": "",
            "ofe": [],             # list of {"qty", "item", "installed"}
            "deinstallation": [],  # list of {"qty" (optional), "item"}
            "av_sources": "",
            "include_control": True,
            "include_conferencing": True,
            "include_furniture": True,
            "include_deinstallation": True,
            "include_design_intent": False,  # off unless ticked on the Details tab
            "per_room_line": True,    # "Requirements apply to each room..." when 2+ rooms
            "deliverables": "\n".join(D.DELIVERABLES),
            "notes_on": [D.STANDARD_NOTES[i] for i in D.DEFAULT_NOTES_ON],
            "extra_notes": "",
        },
        "submission": {
            "enabled": False,
            "name": "",   # the cover's Contact block
            "title": "",
            "email": "",
            "phone": "",
            "notes": "",
            "site_walk": False,  # printed under Key Dates, whatever the Contact toggle
        },
        "files": {
            "bom": [],
            "drawings": [],
            "architectural": [],
            "product_docs": [],  # list of {"path", "label"}
        },
        "rooms": [],  # list of room dicts, see new_room()
    }


def new_room(name: str = "") -> dict:
    return {
        "name": name,
        "dimensions": "",
        "height": "",
        "ceiling_tiles": "",
        "notes": "",
        "specific": "",  # room-specific requirements (bullets), optional
        "ceiling_type": "",
        "floor": "",
        "seating": "",
        "building": "",  # blank = the project's first building
        "layout": str(SETTINGS.get("photos_per_page") or "4"),  # photos per page: "2", "4" or "6"
        "layout_rest": "",  # photos per page after the first ("" = same as the first)
        "photos": [],  # list of {"path", "caption", "note", "crop" ("center"/"fit"), "pos" 0-100}
    }


CONTACT_FIELDS = ("name", "title", "email", "phone", "notes")


def split_contact(text: str) -> dict:
    """'Jane Doe, jdoe@example.edu, 410-555-0100' -> {'name', 'email', 'phone'} (best effort)."""
    text = (text or "").strip()
    out = {"name": "", "email": "", "phone": ""}
    m = re.search(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", text)
    if m:
        out["email"], text = m.group(0), text.replace(m.group(0), " ")
    m = re.search(r"\(?\d{3}\)?[\s.-]*\d{3}[\s.-]*\d{4}(\s*(x|ext\.?)\s*\d+)?", text)
    if m:
        out["phone"], text = m.group(0).strip(), text.replace(m.group(0), " ")
    out["name"] = re.sub(r"[\s,;()<>|]+", " ", text).strip(" -")
    return out


def migrate_contact(sub: dict, prefix: str = "") -> None:
    """Older 'Submit quotes to' / 'Questions to' / 'Other' text -> separate contact fields.
    prefix='contact_' for Settings' defaults."""
    send, q = (sub.pop(prefix + "send_to" if prefix else "send_to", None) or "").strip(), \
        (sub.pop(prefix + "questions_to" if prefix else "questions_to", None) or "").strip()
    if prefix:  # Settings used plain send_to / questions_to keys
        send = send or (sub.pop("send_to", None) or "").strip()
        q = q or (sub.pop("questions_to", None) or "").strip()
    other = (sub.pop("other", None) or "").strip() if not prefix else ""
    for k in CONTACT_FIELDS:
        sub.setdefault(prefix + k, "")
    if not any((sub.get(prefix + k) or "").strip() for k in ("name", "email", "phone")):
        first = send or q
        if first:
            for k, v in split_contact(first).items():
                sub[prefix + k] = v
    notes = [n for n in [(sub.get(prefix + "notes") or "").strip(), other] if n]
    if send and q and send != q:
        notes.append(f"Questions to: {q}")
    sub[prefix + "notes"] = "\n".join(dict.fromkeys(notes))


def fill_missing(data: dict) -> dict:
    """Add any keys a newer version of the tool expects to an older project."""
    base = new_project()

    def merge(dst, src):
        for k, v in src.items():
            if k not in dst:
                dst[k] = copy.deepcopy(v)
            elif isinstance(v, dict) and isinstance(dst[k], dict) and k != "requirements":
                merge(dst[k], v)

    sc = data.get("scope")
    if isinstance(sc, dict) and "include_design_intent" not in sc:  # older projects keep any
        sc["include_design_intent"] = bool((sc.get("design_intent") or "").strip())  # text on
    merge(data, base)
    P = data["project"]
    if isinstance(P.get("building"), str):  # 12-17 test version had a single building field
        old = P.pop("building").strip()
        if old and old not in P["buildings"]:
            P["buildings"].insert(0, old)
    renamed = {"Drop ceiling (acoustic tile)": "Suspended (acoustic ceiling tile)",
               "Hard ceiling (drywall)": "Hard ceiling", "Open / exposed structure": "Open structure",
               "Carpet tile": "Carpet", "Broadloom carpet": "Carpet", "Sealed concrete": "Concrete"}
    for room in data["rooms"]:
        merge(room, new_room())
        for k in ("ceiling_type", "floor"):
            room[k] = renamed.get(room.get(k), room.get(k))
        mm = re.fullmatch(r"\s*([12])\s*'?\s*[xX\u00d7]\s*([124])\s*'?\s*(?:tiles?)?\s*",
                          room.get("ceiling_tiles") or "")
        if mm:  # '2x4' -> "2' x 4'" to match the dropdown
            room["ceiling_tiles"] = f"{mm.group(1)}' x {mm.group(2)}'"
        for ph in room["photos"]:
            ph.setdefault("crop", "center")
            if "pos" not in ph:  # fixed framings became a 0-100 position (50 = centered)
                ph["pos"] = {"left": 0, "top": 0, "right": 100, "bottom": 100}.get(ph["crop"], 50)
                if ph["crop"] != "fit":
                    ph["crop"] = "center"
    data["timeline"].pop("extra_note", None)
    migrate_milestones(data["timeline"]["phases"])
    sync_dates(data)
    sub = data["submission"]
    migrate_contact(sub)
    if not isinstance(sub.get("site_walk"), bool):
        sub["site_walk"] = bool(str(sub.get("site_walk") or "").strip())
    p = data["project"]
    if not p.get("room_list") and p.get("rooms"):  # older projects: "R101, R102" becomes tags
        parts = [x.strip() for x in re.split(r"[,;/&]|\band\b", p["rooms"]) if x.strip()]
        if parts and all(re.fullmatch(r"[A-Za-z]{0,4}-?\d{2,4}[A-Za-z]?", x) for x in parts):
            p["room_list"], p["rooms"] = parts, ""
    if p.get("rooms", "").strip():  # the separate header label is gone: it becomes a tag
        if p["rooms"].strip() not in (p.get("room_list") or []):
            p["room_list"] = [p["rooms"].strip()] + list(p.get("room_list") or [])
        p["rooms"] = ""
    s = data["scope"]
    if not data.get("_dash"):  # sub-bullets now use '-' instead of leading spaces
        for k in list(s["requirements"]):
            s["requirements"][k] = to_dash(s["requirements"][k])
        s["furniture"] = to_dash(s.get("furniture", ""))
        data["_dash"] = True
    if not data.get("_av_sources"):  # an 'AV Sources:' block typed in Video moves to its own box
        vid = s["requirements"].get("Video", "") or ""
        lines = vid.splitlines()
        for i, ln in enumerate(lines):
            if re.match(r"^\s*(?:[-*•]\s*)?AV Sources:?\s*$", ln, re.I):
                j = i + 1
                while j < len(lines) and lines[j].strip() and parse_bullets(lines[j])[0][0] > 0:
                    j += 1
                block = [t for lvl, t in parse_bullets("\n".join(lines[i + 1:j]))]
                if block and not s.get("av_sources"):
                    s["av_sources"] = "\n".join(block)
                    s["requirements"]["Video"] = "\n".join(lines[:i] + lines[j:]).strip("\n")
                break
        data["_av_sources"] = True
    if isinstance(s.get("furniture"), str):
        rows, notes = furniture_from_text(s["furniture"])
        s["furniture"] = rows
        if notes and not s.get("furniture_note"):
            s["furniture_note"] = " ".join(notes)
    if isinstance(s.get("ofe"), str):
        s["ofe"] = [{"qty": q or 1, "item": t, "installed": inst}
                    for q, t, inst in (split_qty(x) for x in _top_lines(s["ofe"]))]
    if isinstance(s.get("deinstallation"), str):
        s["deinstallation"] = [{"qty": q, "item": t + (" (installed)" if inst else "")}
                               for q, t, inst in (split_qty(x) for x in _top_lines(s["deinstallation"]))]
    return data


# ------------------------------------------------------------ quantities

def _top_lines(text: str) -> list[str]:
    return [t for _, t in parse_bullets(text or "")]


def split_qty(line: str) -> tuple[int | None, str, bool]:
    """'2X Extron ... (installed)' -> (2, 'Extron ...', True). Understands
    2X, X2, x4, 2x, 'Two (2)' and '(2)' at the start of a line."""
    s = line.strip()
    qty = None
    pats = [r"^[xX]\s*(\d+)\s+", r"^(\d+)\s*[xX]\s+",
            r"^(?:[A-Za-z]+\s+)?\((\d+)\)\s+"]
    for p in pats:
        mm = re.match(p, s)
        if mm:
            qty, s = int(mm.group(1)), s[mm.end():]
            break
    if qty is not None and s[:1].islower():
        s = s[0].upper() + s[1:]
    installed = bool(re.search(r"\s*\(installed\)\s*$", s, re.I))
    s = re.sub(r"\s*\(installed\)\s*$", "", s, flags=re.I)
    return qty, s.strip(), installed


def qty_lines(rows: list[dict], installed_col: bool = True) -> list[str]:
    """Rows -> printed lines, e.g. 'x2 Extron DTP HDMI 4K 230 Tx (installed)'."""
    out = []
    for r in rows or []:
        item = (r.get("item") or "").strip()
        if not item:
            continue
        q = r.get("qty")
        try:
            q = int(q) if q not in (None, "") else None
        except (TypeError, ValueError):
            q = None
        line = f"x{q} {item}" if q else item
        if installed_col and r.get("installed"):
            line += " (installed)"
        out.append(line)
    return out


PER_ROOM_LINE = "Requirements apply to each room unless noted otherwise."


def room_count(data: dict) -> int:
    tags = [t for t in data["project"].get("room_list") or [] if t.strip()]
    return max(len(data.get("rooms", [])), len(tags))


def requirements_intro(data: dict) -> str:
    s = data["scope"]
    if room_count(data) >= 2 and s.get("per_room_line", True):
        return PER_ROOM_LINE
    return ""


OPTIONAL_CATS = {"Conferencing": "include_conferencing", "Control": "include_control"}


def requirement_blocks(scope: dict, data: dict | None = None) -> list[tuple[str, str]]:
    """System Requirements as printed: (heading, bullet text). AV Sources come
    first under their own heading; Control is left out when switched off; rooms
    with their own requirements are listed last under Room Differences."""
    reqs = scope.get("requirements", {})
    order = list(D.REQUIREMENT_CATEGORIES) + [c for c in reqs if c not in D.REQUIREMENT_CATEGORIES]
    out = []
    src = (scope.get("av_sources") or "").strip()
    if src:
        out.append(("AV Sources", src))
    for cat in order:
        text = (reqs.get(cat) or "").strip()
        if cat in OPTIONAL_CATS and not scope.get(OPTIONAL_CATS[cat], True):
            continue
        if text:
            out.append((cat, text))
    diff = room_differences(data) if data else ""
    if diff:
        out.append(("Room Differences", diff))
    return out


def room_differences(data: dict) -> str:
    """'R103' with its own requirements as sub-bullets, for each room that has some."""
    lines = []
    for r in data.get("rooms", []):
        spec = parse_bullets(r.get("specific", ""))
        if spec and (r.get("name") or "").strip():
            lines.append(r["name"].strip())
            lines += ["-" * min(lvl + 1, 2) + " " + t for lvl, t in spec]
    return "\n".join(lines)


NOTE_LINE = r"^(see|refer|note|all|please)\b"


def furniture_row(item_text: str) -> dict:
    """'OFE Standing Desk\n- option' (one pick list item) -> a table row."""
    lines = parse_bullets(item_text)
    head = lines[0][1] if lines else ""
    q, head, _ = split_qty(head)
    ofe = bool(re.match(r"^OFE\s+", head))
    head = re.sub(r"^OFE\s+", "", head)
    head = re.sub(r"\s*\(OFE\)\s*$", "", head)
    if re.search(r"\(OFE\)", item_text.splitlines()[0] if item_text else ""):
        ofe = True
    return {"qty": q, "item": head, "details": "; ".join(t for _, t in lines[1:]), "ofe": ofe}


def furniture_from_text(text: str) -> tuple[list[dict], list[str]]:
    """Old bullet-box furniture -> (rows, note lines)."""
    rows, notes, block = [], [], []

    def flush():
        if block:
            rows.append(furniture_row("\n".join(block)))
            block.clear()

    for raw in (text or "").splitlines():
        if not raw.strip():
            continue
        lvl, t = parse_bullets(raw)[0]
        if lvl == 0 and re.match(NOTE_LINE, t, re.I):
            flush()
            notes.append(t)
        elif lvl == 0 or not block:
            flush()
            block.append(t)
        else:
            block.append("-" * lvl + " " + t)
    flush()
    return rows, notes


def furniture_item_text(row: dict) -> str:
    """A row back to pick-list text: 'Item' plus '- detail' lines (no qty)."""
    out = [row.get("item", "").strip()]
    out += ["- " + d.strip() for d in str(row.get("details") or "").split(";") if d.strip()]
    return "\n".join(out)


def furniture_text(data: dict) -> str:
    """Furniture as bullet text (Word copy, previews); blank when the section is switched off."""
    out = []
    if not data["scope"].get("include_furniture", True):
        return ""
    for r in data["scope"].get("furniture") or []:
        if not isinstance(r, dict) or not (r.get("item") or "").strip():
            continue
        q = r.get("qty")
        line = (f"x{q} " if q else "") + r["item"].strip() + (" (OFE)" if r.get("ofe") else "")
        out.append(line)
        out += ["- " + d.strip() for d in str(r.get("details") or "").split(";") if d.strip()]
    note = (data["scope"].get("furniture_note") or "").strip()
    if note:
        out.append(note)
    return "\n".join(out)


def ofe_text(data: dict) -> str:
    return "\n".join(qty_lines(data["scope"].get("ofe", [])))


def deinst_text(data: dict) -> str:
    if not data["scope"].get("include_deinstallation", True):
        return ""
    return "\n".join(qty_lines(data["scope"].get("deinstallation", []), installed_col=False))


# ------------------------------------------------------------ room data

def parse_feet(text: str) -> float | None:
    mm = re.match(r"^\s*(\d+(?:\.\d+)?)\s*'?\s*(?:(\d+(?:\.\d+)?)\s*(?:\"|''|in)?)?\s*$", text or "")
    if not mm:
        return None
    return float(mm.group(1)) + (float(mm.group(2)) / 12 if mm.group(2) else 0)


def room_area(dimensions: str) -> int | None:
    parts = re.split(r"\s*[xX\u00d7]\s*", (dimensions or "").strip())
    if len(parts) != 2:
        return None
    a, b = parse_feet(parts[0]), parse_feet(parts[1])
    return round(a * b) if a and b else None


def load_file(path: Path) -> dict:
    """A project file (or a backup of one). Raises Damaged when its contents can't be read."""
    raw = Path(path).read_bytes()
    try:
        data = yaml.safe_load(raw.decode("utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("project"), dict):
            raise ValueError("it has no project in it")
        return fill_missing(data)
    except (yaml.YAMLError, ValueError, TypeError, KeyError, AttributeError) as e:
        raise Damaged(f"{Path(path).name}: {e}") from e


def load(folder: Path) -> dict:
    return load_file(Path(folder) / PROJECT_FILE)


def save(folder: Path, data: dict) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / (PROJECT_FILE + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False, allow_unicode=True, width=100)
    _backup(folder)
    replace_file(tmp, folder / PROJECT_FILE)


def replace_file(tmp: Path, dst: Path) -> None:
    """OneDrive can hold a file for a moment while it syncs, so try a few times."""
    import time
    for wait in (.1, .2, .4, .8, 0):
        try:
            tmp.replace(dst)
            return
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


# App-wide settings from Settings > Packet and Backups, set by the app before each run.
SETTINGS = {"accent": "#1F3864", "name_pattern": "{year} - {title} - {rooms}",
            "backup_every": 10, "backup_keep": 30,
            "cover_line": "Request for Proposal: AV Contractor",
            "logo": "", "logo_pos": "center"}  # logo: the picture's path, blank for none
NAME_PATTERN_DEFAULT = SETTINGS["name_pattern"]


def _backup(folder: Path, every_min: int | None = None, keep: int | None = None) -> None:
    """Keep a copy of project.yaml in backups/ at most every 10 minutes (last 30 kept),
    so an accidental change can be undone (Project actions > Restore a backup)."""
    every_min = SETTINGS.get("backup_every", 10) if every_min is None else every_min
    keep = SETTINGS.get("backup_keep", 30) if keep is None else keep
    safety.keep_copy(folder / PROJECT_FILE, folder / "backups", "project", every_min, keep)


def backup_now(folder: Path) -> None:
    """Before something is overwritten on purpose: a backup whatever the settings say."""
    _backup(Path(folder), every_min=0, keep=max(SETTINGS.get("backup_keep", 30), 1))


def project_backups(folder: Path) -> list[Path]:
    return safety.backups(Path(folder) / "backups", "project")


def restore_backup(folder: Path, backup: Path) -> None:
    """Put a backup back as the project file. What's there now is kept in the backups folder first."""
    data = load_file(backup)  # read first: making room for the new backup can delete the oldest one
    cur = Path(folder) / PROJECT_FILE
    with safety.LOCK:
        if cur.exists():
            try:
                load_file(cur)
                backup_now(folder)
            except Damaged:
                safety.keep_damaged(cur, Path(folder) / "backups")
        save(folder, data)


def create(folder: Path, data: dict | None = None) -> dict:
    folder = Path(folder)
    if (folder / PROJECT_FILE).exists():
        raise FileExistsError(f"A project already exists in {folder}")
    for d in FILE_DIRS:
        (folder / "files" / d).mkdir(parents=True, exist_ok=True)
    data = data or new_project()
    save(folder, data)
    return data


def copy_project(src: Path, dst: Path, keep_files: bool = False) -> dict:
    """Start a new project from an old one: keeps all the text, and the
    attached files only if keep_files is True (rooms and photos are dropped
    unless files are kept, since they belong to the old rooms)."""
    data = load(src)
    if keep_files:
        if (Path(src) / "files").is_dir():
            shutil.copytree(Path(src) / "files", Path(dst) / "files", dirs_exist_ok=True)
    else:
        data["files"] = new_project()["files"]
        data["rooms"] = []
        data["project"]["room_list"] = []  # the new project's rooms are typed fresh
    data["project"]["output_name"] = ""
    data["project"]["revision"] = new_project()["project"]["revision"]
    data.pop("review", None)  # review ticks belong to the old project
    if not str(data["project"].get("year") or "").strip():
        data["project"]["year"] = str(date.today().year)
    create(dst, data)
    return data


USER_TEMPLATES = "Templates"  # folder inside the data folder
LOGO_FILE = "Cover Logo.png"  # the logo on every cover, inside the data folder
SAVED_FILES = "Saved Files"   # files you reuse, inside the data folder
LIB_BACKUPS = "Settings Backups"  # copies of library.yaml, inside the data folder
OWN_FOLDERS = (USER_TEMPLATES, SAVED_FILES, LIB_BACKUPS)  # not projects or fiscal years


TEMPLATE_PARTS = [  # (key, label, saved by default)
    ("cover", "Title, organization and cover title line", True),
    ("submission", "Contact details", True),
    ("timeline", "Timeline milestones and bullets", True),
    ("dates", "Timeline dates", False),
    ("requirements", "Design intent, AV sources and system requirements", True),
    ("furniture", "Furniture", True),
    ("ofe", "Owner furnished equipment", True),
    ("deinstallation", "Deinstallation", True),
    ("deliverables", "Deliverables", True),
    ("notes", "Notes", True),
    ("rooms", "Rooms and room data (no photos)", False),
    ("product_docs", "Product documentation files", False),
    ("other_files", "BOM and drawings files", False),
]
DEFAULT_TEMPLATE_PARTS = {k for k, _, on in TEMPLATE_PARTS if on}


def _reset_dates(phases: list) -> None:
    default = copy.deepcopy(D.TIMELINE)
    migrate_milestones(default)
    sync_dates(default)
    by_key = {m["key"]: m for ph in default for m in ph["milestones"]}
    for ph in phases:
        for m in ph["milestones"]:
            d = by_key.get(m.get("key"), {"date": "TBD"})
            for k in ("start", "end", "date"):
                if k in d:
                    m[k] = d[k]
            if m.get("key") in LINKED:
                m["linked"] = True


def make_template(data: dict, include: set | None = None, blank: dict | None = None) -> dict:
    """A template from a project, keeping only the chosen parts (see
    TEMPLATE_PARTS). Parts left out get what a Blank project would start with.
    The year and output name are never kept."""
    inc = DEFAULT_TEMPLATE_PARTS if include is None else set(include)
    t, b = copy.deepcopy(data), copy.deepcopy(blank or new_project())
    P, BP, S, BS = t["project"], b["project"], t["scope"], b["scope"]
    P.update(output_name="", year="", rooms="", buildings=[], building_short={}, revision=BP["revision"])
    t.pop("review", None)  # review marks belong to the project, not the template
    if "cover" not in inc:
        for k in ("title", "org", "cover_line"):
            P[k] = BP.get(k, "")
    if "submission" not in inc:
        t["submission"] = b["submission"]
    if "timeline" not in inc:
        keep = {m["key"]: m for ph in t["timeline"]["phases"] for m in ph["milestones"]}
        t["timeline"] = b["timeline"]
        if "dates" in inc:  # dates without the wording: carry them onto the blank milestones
            for ph in t["timeline"]["phases"]:
                for m in ph["milestones"]:
                    for k in ("date", "start", "end", "linked"):
                        if k in keep.get(m["key"], {}):
                            m[k] = keep[m["key"]][k]
    if "dates" not in inc:
        _reset_dates(t["timeline"]["phases"])
    if "requirements" not in inc:
        for k in ("design_intent", "include_design_intent", "av_sources", "requirements", "include_control", "include_conferencing", "per_room_line"):
            S[k] = BS.get(k)
    if "furniture" not in inc:
        S["furniture"], S["furniture_note"] = [], ""
        S["include_furniture"] = True
    for k in ("ofe", "deinstallation", "deliverables"):
        if k not in inc:
            S[k] = BS.get(k)
    if "deinstallation" not in inc:
        S["include_deinstallation"] = True
    if "notes" not in inc:
        S["notes_on"], S["extra_notes"] = BS.get("notes_on", []), ""
    if "rooms" in inc:
        for r in t["rooms"]:
            r["photos"] = []
    else:
        t["rooms"], P["room_list"] = [], []
    if "product_docs" not in inc:
        t["files"]["product_docs"] = []
    if "other_files" not in inc:
        for k in ("bom", "drawings", "architectural"):
            t["files"][k] = []
    sync_dates(t)
    return t


def restore_part(data: dict, tdata: dict, part: str) -> None:
    """Replace one section of a project with the template's version.
    part: cover, submission, phase:<n>, design_intent, av_sources, req:<category>,
    furniture, ofe, deinstallation, deliverables or notes. Timeline dates are kept."""
    P, TP, S, TS = data["project"], tdata["project"], data["scope"], tdata["scope"]
    if part == "cover":
        for k in ("org", "cover_line"):
            P[k] = TP.get(k, "")
    elif part == "submission":
        walk = data["submission"].get("site_walk")  # the site walk lives under Key Dates now
        data["submission"] = copy.deepcopy(tdata["submission"])
        data["submission"]["site_walk"] = walk
    elif part.startswith("phase:"):
        i = int(part.split(":")[1])
        tph = tdata["timeline"]["phases"]
        if i >= len(tph):
            return
        keep = ("date", "start", "end", "linked")
        old = {m["key"]: {k: m[k] for k in keep if k in m}
               for ph in data["timeline"]["phases"] for m in ph["milestones"]}
        ph = copy.deepcopy(tph[i])
        for m in ph["milestones"]:
            m.update(old.get(m["key"], {}))
        data["timeline"]["phases"][i] = ph
        sync_dates(data)
    elif part in ("design_intent", "av_sources", "deliverables"):
        S[part] = TS.get(part, "")
        if part == "design_intent":
            S["include_design_intent"] = TS.get("include_design_intent",
                                                bool((TS.get(part) or "").strip()))
    elif part.startswith("req:"):
        cat = part[4:]
        S["requirements"][cat] = TS.get("requirements", {}).get(cat, "")
        if cat in OPTIONAL_CATS:
            S[OPTIONAL_CATS[cat]] = TS.get(OPTIONAL_CATS[cat], True)
    elif part == "furniture":
        S["furniture"] = copy.deepcopy(TS.get("furniture", []))
        S["furniture_note"] = TS.get("furniture_note", "")
        S["include_furniture"] = TS.get("include_furniture", True)
    elif part in ("ofe", "deinstallation"):
        S[part] = copy.deepcopy(TS.get(part, []))
        if part == "deinstallation":
            S["include_deinstallation"] = TS.get("include_deinstallation", True)
    elif part == "notes":
        S["notes_on"], S["extra_notes"] = list(TS.get("notes_on", [])), TS.get("extra_notes", "")


def template_file_paths(tdata: dict) -> list[str]:
    """Files (relative paths) a template refers to, to copy along with it."""
    f = tdata["files"]
    out = [d["path"] for d in f.get("product_docs", []) if d.get("path")]
    for k in ("bom", "drawings", "architectural"):
        out += [x["path"] if isinstance(x, dict) else x for x in f.get(k, [])]
    return [p for p in out if p]


def slug(text: str) -> str:
    text = re.sub(r"[^\w\-, ]+", "", text).strip()
    return re.sub(r"\s+", " ", text) or "Untitled"


def short_building(name: str, data: dict | None = None) -> str:
    """The building's short name (Settings > Pick lists > Buildings, copied into the project),
    else a code in brackets at the end of its name, else the whole name."""
    short = ((data or {}).get("project", {}).get("building_short") or {}).get(name)
    if short:
        return short
    m = re.search(r"\(([^)]+)\)\s*$", name or "")
    return m.group(1).strip() if m else (name or "").strip()


def sync_building_short(data: dict, lib_shorts: dict) -> None:
    """Keep the project's short names for exactly the buildings it uses: Settings' value
    when it has one, else what the project already had (e.g. a building since renamed)."""
    old = data["project"].get("building_short") or {}
    new = {}
    for b in buildings(data):
        s = (lib_shorts or {}).get(b) or old.get(b)
        if s:
            new[b] = s
    data["project"]["building_short"] = new


def buildings(data: dict) -> list[str]:
    """The project's buildings (Project tab), plus any a room names that isn't listed."""
    out = [b.strip() for b in data["project"].get("buildings") or [] if b and b.strip()]
    for r in data.get("rooms", []):
        b = (r.get("building") or "").strip()
        if b and b not in out:
            out.append(b)
    return out


def room_building(data: dict, room: dict) -> str:
    """The room's own building, else the project's first one."""
    first = next((b.strip() for b in data["project"].get("buildings") or [] if b and b.strip()), "")
    return (room.get("building") or "").strip() or first


def revision_label(data: dict) -> str:
    """'Rev 2' when the packet is marked as a revision, else ''."""
    r = data["project"].get("revision") or {}
    n = str(r.get("number") or "").strip()
    if not r.get("on") or not n:
        return ""
    return n if re.match(r"rev", n, re.I) else f"Rev {n}"


def clean_file_name(name: str) -> str:
    """A name Windows accepts, without .pdf: 'Phase 1: AV/IT' -> 'Phase 1 - AV-IT'."""
    name = re.sub(r"\.pdf$", "", (name or "").strip(), flags=re.I)
    name = re.sub(r"\s*:\s*", " - ", name)
    name = re.sub(r"\s*[/\\|]+\s*", "-", name)
    name = re.sub(r'[<>"?*\x00-\x1f]+', "", name)
    name = re.sub(r"\s{2,}", " ", name).strip(" .")[:150].strip(" .-")
    return name + "_" if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)", name, re.I) else name


def default_output_name(data: dict, pattern: str | None = None) -> str:
    """File name from the Settings pattern: {year}, {title}, {rooms}, {fy}, {building} (short names;
    {building_short} is the same), {rev}. Separators around an empty part are dropped. A revision goes
    at the end when the pattern doesn't place it, so it never overwrites the packet sent before."""
    p = data["project"]
    pattern = (pattern or SETTINGS.get("name_pattern") or NAME_PATTERN_DEFAULT).strip()
    vals = {"year": p.get("year", ""), "title": project_title(data), "rooms": rooms_label(data),
            "fy": p.get("fy", ""), "building": ", ".join(short_building(b, data) for b in buildings(data))}
    vals["building_short"] = vals["building"]
    rev = clean_file_name(revision_label(data))
    pattern = pattern.replace("{rev}", rev) if "{rev}" in pattern else pattern + (f" - {rev}" if rev else "")
    name = re.sub(r"\{(\w+)\}", lambda m: slug(vals[m.group(1)]) if (vals.get(m.group(1)) or "").strip()
                  else ("" if m.group(1) in vals else m.group(0)), pattern)
    name = re.sub(r"[<>:\"/\\|?*{}]+", "", name)
    name = re.sub(r"(\s*[-_]\s*){2,}", " - ", name)       # collapse separators left by empties
    name = re.sub(r"^[\s\-_]+|[\s\-_.]+$", "", name)
    name = re.sub(r"\s{2,}", " ", name)
    return (name or "Packet") + ".pdf"


def output_name(data: dict) -> str:
    """The packet's file name: the one typed on the Build tab (made safe for Windows), else the default."""
    name = clean_file_name(data["project"].get("output_name") or "")
    if not name:
        return default_output_name(data)
    rev = clean_file_name(revision_label(data))
    if rev and not re.search(r"\brev", name, re.I):
        name += f" - {rev}"
    return name + ".pdf"


# ---------------------------------------------------------------- text helpers

def parse_bullets(text: str) -> list[tuple[int, str]]:
    """Turn the text typed in a box into (level, text) bullets.

    One bullet per line. Start a line with '-' to make it a sub-bullet of
    the line above ('--' for a third level). Indenting with spaces also
    works, and '•', '*' or Word's 'o' markers from pasted text are handled."""
    out = []
    for raw in (text or "").splitlines():
        if not raw.strip():
            continue
        expanded = raw.replace("\t", "    ")
        indent = len(expanded) - len(expanded.lstrip(" "))
        level = 0 if indent == 0 else (1 if indent < 6 else 2)
        line = expanded.strip()
        dashes = re.match(r"^(-{1,3}|[\u2013\u2014])\s*(?=\S)", line)
        if dashes:
            d = dashes.group(1)
            n = 2 if d in ("\u2013", "\u2014") else min(len(d), 2)  # Word turns '--' into a long dash
            level = max(level, n)
            line = line[dashes.end():]
        else:
            mk = re.match(r"^(?:[*•▪]|o(?=\s))\s+", line)
            if mk:
                if line.startswith("o ") and level == 0:
                    level = 1  # Word's "o" sub-bullet
                line = line[mk.end():]
        out.append((level, line))
    return out


def to_dash(text: str) -> str:
    """Rewrite a bullet box in the dash style ('- sub-bullet')."""
    if not isinstance(text, str) or not text.strip():
        return text
    return "\n".join(("-" * lvl + " " if lvl else "") + t for lvl, t in parse_bullets(text))


def milestone(data: dict, key: str) -> dict | None:
    for phase in data["timeline"]["phases"]:
        for m in phase["milestones"]:
            if m.get("key") == key:
                return m
    return None


# ------------------------------------------------------------ linked dates

RANGE_KEYS = ("assessment", "planning", "install")   # typed as start and end
LINKED = {  # milestone -> (source range, wording); follows the source until typed over
    "quote": ("assessment", "{end}"),
    "handover": ("install", "By {end}"),
    "closure": ("install", "Post {end}"),
}
LINK_HELP = {"quote": "the end of Initial Project Assessment",
             "handover": "the end of the installation window",
             "closure": "the end of the installation window"}


def _blank(v) -> bool:
    return not str(v or "").strip() or str(v).strip().upper() == "TBD"


def join_range(start: str, end: str) -> str:
    start, end = str(start or "").strip(), str(end or "").strip()
    if _blank(start) and _blank(end):
        return "TBD"
    if _blank(start):
        return end
    return f"{start} - {end or 'TBD'}"


def _find(phases: list, key: str) -> dict | None:
    for ph in phases:
        for m in ph["milestones"]:
            if m.get("key") == key:
                return m
    return None


def range_end(m: dict | None) -> str:
    """The end date of a range milestone ('' while it is TBD)."""
    end = str((m or {}).get("end") or "").strip()
    if _blank(end):
        return ""
    return re.sub(r"^(by|post)\s+", "", end, flags=re.I).strip()  # never 'Post By ...'


def linked_value(phases: list, key: str) -> str:
    src, fmt = LINKED[key]
    end = range_end(_find(phases, src))
    if not end:
        return "Post Handover" if key == "closure" else "TBD"
    return fmt.format(end=end)


def migrate_milestones(phases: list) -> None:
    """Older projects stored one date string per milestone."""
    for ph in phases:
        for m in ph["milestones"]:
            if m.get("key") in RANGE_KEYS and "start" not in m:
                d = str(m.get("date") or "").strip()
                parts = re.split(r"\s+(?:to|-|\u2013|\u2014)\s+", d, maxsplit=1)
                if _blank(d):
                    m["start"], m["end"] = "", ""
                elif len(parts) == 2:
                    m["start"], m["end"] = parts[0].strip(), parts[1].strip()
                else:
                    m["start"], m["end"] = d, ""
    for ph in phases:
        for m in ph["milestones"]:
            if m.get("key") in LINKED and "linked" not in m:
                d = str(m.get("date") or "").strip()
                m["linked"] = _blank(d) or d == linked_value(phases, m["key"]) \
                    or d.lower() == "post handover"


def sync_dates(data_or_phases) -> None:
    """Write each milestone's printed date from its start/end or its link."""
    phases = data_or_phases["timeline"]["phases"] if isinstance(data_or_phases, dict) else data_or_phases
    for ph in phases:
        for m in ph["milestones"]:
            if m.get("key") in RANGE_KEYS and "start" in m:
                m["date"] = join_range(m.get("start"), m.get("end"))
    for ph in phases:
        for m in ph["milestones"]:
            if m.get("key") in LINKED and m.get("linked", True):
                m["date"] = linked_value(phases, m["key"])


ROOM_ID = r"[A-Za-z]{0,4}-?\d{2,4}[A-Za-z]?"


ROOM_DATA_KEYS = ("dimensions", "height", "ceiling_tiles", "notes", "specific", "ceiling_type",
                  "floor", "seating")


def room_is_empty(room: dict) -> bool:
    return not room.get("photos") and not any(str(room.get(k) or "").strip() for k in ROOM_DATA_KEYS)


def sync_rooms(data: dict, new_id) -> None:
    """Keep the Rooms tab in step with the room tags on the Project tab:
    each room-number tag gets a room; a room made from a tag that has since
    been removed goes away too, unless you've already filled it in."""
    all_tags = [t.strip() for t in data["project"].get("room_list") or [] if t.strip()]
    tags = [t for t in all_tags if looks_like_room(t)]
    low = {t.lower() for t in all_tags}
    rooms = data["rooms"]
    # one room per name: drop empty duplicates (older versions could make them)
    seen = {}
    for r in list(rooms):
        n = (r.get("name") or "").strip().lower()
        if not n:
            continue
        if n in seen:
            other = seen[n]
            drop = r if room_is_empty(r) else (other if room_is_empty(other) else None)
            if drop is not None:
                rooms.remove(drop)
                if drop is other:
                    seen[n] = r
        else:
            seen[n] = r
    for r in list(rooms):
        tag = (r.get("tag") or "").lower()
        if tag and tag not in low and room_is_empty(r):
            rooms.remove(r)
    have = {(r.get("name") or "").strip().lower() for r in rooms}
    for t in tags:
        if t.lower() not in have:
            nr = new_room(t)
            nr["id"], nr["tag"] = new_id(), t
            rooms.append(nr)
            have.add(t.lower())


def delete_room(data: dict, i: int) -> None:
    """Take a room out, with its tag on the Project tab (which would bring it back) and its review tick."""
    room = data["rooms"].pop(i)
    left = {(r.get("name") or "").strip().lower() for r in data["rooms"]}
    gone = {(room.get(k) or "").strip().lower() for k in ("name", "tag")} - left - {""}
    p = data["project"]
    p["room_list"] = [t for t in p.get("room_list") or [] if t.strip().lower() not in gone]
    (data.get("review") or {}).pop(f"room:{room.get('id')}", None)


def tidy_review(data: dict) -> None:
    """Review ticks for rooms go by the room's id. Older projects used its name, which left a tick nobody
    could clear when the room was renamed or deleted."""
    rv = data.get("review")
    if not rv:
        return
    ids = set()
    for r in data["rooms"]:
        ids.add(f"room:{r.get('id')}")
        old = rv.pop(f"Room {r.get('name') or 'New room'}", None)
        if old:
            rv[f"room:{r.get('id')}"] = old
    for k in [k for k in rv if k.startswith("Room ") or (k.startswith("room:") and k not in ids)]:
        del rv[k]


def review_label(data: dict, key: str) -> str:
    """How a review tick is listed: a room by its name now, a section by its title."""
    for r in data["rooms"]:
        if key == f"room:{r.get('id')}":
            return f"Room {r.get('name') or 'New room'}"
    return key


def looks_like_room(tag: str) -> bool:
    """'R101', 'SCI-110' or '2134' -> True; 'SCI - 2 Rooms TBD' -> False."""
    return bool(re.fullmatch(ROOM_ID, (tag or "").strip()))


def rooms_label(data: dict) -> str:
    """How the rooms are written in headers: the room tags from the Project
    tab, else the room names from the Rooms tab."""
    p = data["project"]
    label = (p.get("rooms") or "").strip()
    if not label and p.get("room_list"):
        label = ", ".join(r.strip() for r in p["room_list"] if r and r.strip())
    if not label:
        label = ", ".join(r["name"].strip() for r in data.get("rooms", []) if r.get("name", "").strip())
    return label


def project_title(data: dict) -> str:
    """The project title with its fill-ins (e.g. {building_short}) replaced."""
    t = (data["project"].get("title") or "").strip()
    return fill(t.replace("{title}", ""), data).strip() if "{" in t else t


def fill(text: str, data: dict) -> str:
    """Replace {rooms}, {quote}, {handover}, {install}, {fy}, {year}, {title}, {building},
    {building_short}."""
    def date_of(key):
        m = milestone(data, key)
        return (m or {}).get("date", "").strip() or "TBD"

    values = {
        "rooms": rooms_label(data) or "the project rooms",
        "quote": date_of("quote"),
        "handover": date_of("handover"),
        "install": date_of("install"),
        "fy": (data["project"].get("fy") or "").strip(),          # blank when not in an FY folder
        "year": (data["project"].get("year") or "").strip(),
        "title": project_title(data) if "{title}" in text else "",
        "building": ", ".join(buildings(data)),
        "building_short": ", ".join(short_building(b, data) for b in buildings(data)),
    }
    return re.sub(r"\{(rooms|quote|handover|install|fy|year|title|building_short|building)\}", lambda m: values[m.group(1)], text)
