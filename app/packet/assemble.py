"""Puts the whole packet together into one PDF with bookmarks."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path


from . import pages
from .model import output_name, project_title, revision_label


@dataclass
class Part:
    title: str                      # bookmark / contents title
    level: int = 0                  # 0 = section, 1 = item inside a section
    make: object = None             # callable(start, total) -> bytes, for generated pages
    path: Path | None = None        # supplied PDF
    pages: int = 0
    start: int = 0
    data: bytes = b""


@dataclass
class Check:
    problems: list[str] = field(default_factory=list)   # stop the build
    warnings: list[str] = field(default_factory=list)   # worth a look
    optional: list = field(default_factory=list)  # not attached, and fine without


IN_USE_MSG = ("{name} is open in another program (like Acrobat or Word), so it can't be "
              "overwritten. Close it there, then build again.")


def in_use(path: Path) -> bool:
    """True if an existing file can't be opened for writing (Windows locks open files)."""
    path = Path(path)
    if not path.exists():
        return False
    try:
        with open(path, "r+b"):
            return False
    except PermissionError:
        return True
    except OSError:
        return False


class FileInUse(Exception):
    pass


def pdf_problem(path: Path) -> str:
    """Why a PDF can't go into the packet, or ''."""
    from pypdf import PdfReader  # loaded only when needed, for a faster start
    try:
        if not len(PdfReader(str(path)).pages):
            return f"{path.name} has no pages."
    except Exception as e:  # noqa: BLE001
        # the last one: a kind of protection that pypdf can't open even without a password
        if type(e).__name__ in ("FileNotDecryptedError", "WrongPasswordError", "DependencyError"):
            return (f"{path.name} is password-protected, so it can't go into the packet. Open it, print it "
                    "to a new PDF (or remove the password), and attach that one.")
        return f"Can't read {path.name} as a PDF ({e})."
    return ""


def check(folder: Path, data: dict) -> Check:
    """What's missing or worth a second look before building."""
    folder = Path(folder)
    res = Check()
    p = data["project"]
    if not p.get("title", "").strip():
        res.problems.append("Project title is empty (Project tab).")
    out = folder / "output" / output_name(data)
    if in_use(out):
        res.problems.append(IN_USE_MSG.format(name=out.name))
    from .model import rooms_label
    if not rooms_label(data):
        res.warnings.append("No rooms listed (Project tab or Rooms tab).")
    tbd = [m["title"] for ph in data["timeline"]["phases"] for m in ph["milestones"]
           if "TBD" in (m.get("date") or "TBD")]
    if tbd:
        res.warnings.append(f"{len(tbd)} timeline date(s) still TBD: " + ", ".join(tbd))
    s = data["scope"]
    from .model import requirement_blocks, sync_dates
    sync_dates(data)
    from . import dates
    if (data["project"].get("revision") or {}).get("on") and not revision_label(data):
        res.warnings.append("Marked as a revision, but it has no revision number (Project tab > Cover Page).")
    res.warnings += dates.warnings(data["timeline"]["phases"])
    if not requirement_blocks(s, data):
        res.warnings.append("System Requirements are empty (Details tab).")
    from .model import ofe_text
    if not ofe_text(data).strip():
        res.warnings.append("Owner Furnished Equipment is empty (Details tab).")

    f = data["files"]
    if not f["bom"]:
        res.warnings.append("No BOM attached (Files tab).")
    if not f["drawings"]:
        res.warnings.append("No line drawings attached (Files tab).")
    if not f["architectural"]:
        res.optional.append("architectural drawings")
    if not f["product_docs"]:
        res.optional.append("product documentation")
    all_paths = f["bom"] + f["drawings"] + f["architectural"] + [d["path"] for d in f["product_docs"]]
    for rel in all_paths:
        fp = folder / rel
        if not fp.exists():
            res.problems.append(f"File is missing from the project folder: {rel}")
            continue
        if problem := pdf_problem(fp):
            res.problems.append(problem)

    if not data["rooms"]:
        res.warnings.append("No room photo pages (Rooms tab).")
    for room in data["rooms"]:
        n = room.get("name") or "Unnamed room"
        if not room.get("name", "").strip():
            res.problems.append("A room has no name (Rooms tab).")
        if not room["photos"]:
            res.warnings.append(f"{n}: no photos.")
        if not room.get("dimensions", "").strip():
            res.warnings.append(f"{n}: no measurements.")
        if not room.get("ceiling_tiles", "").strip():
            res.warnings.append(f"{n}: no ceiling tile size.")
        for ph in room["photos"]:
            if not (folder / ph["path"]).exists():
                res.problems.append(f"{n}: photo missing from project folder: {ph['path']}")
            elif not ph.get("caption", "").strip():
                res.warnings.append(f"{n}: a photo has no caption.")
    return res


def _parts(folder: Path, data: dict) -> list[Part]:
    folder = Path(folder)
    parts: list[Part] = [
        Part("Cover and Contents", make=None),  # filled in last
        Part("Project Timeline", make=lambda s, t: pages.timeline_pdf(data, s, t)),
        Part("Project Details", make=lambda s, t: pages.scope_pdf(data, s, t)),
    ]
    f = data["files"]

    def supplied(section, paths, labels=None):
        if not paths:
            return
        if len(paths) == 1 and not labels:
            parts.append(Part(section, path=folder / paths[0]))
            return
        parts.append(Part(section))  # header bookmark, no pages of its own
        for i, rel in enumerate(paths):
            label = (labels[i] if labels else "") or Path(rel).stem
            parts.append(Part(label, level=1, path=folder / rel))

    if data["rooms"]:  # existing conditions come before the proposed system
        parts.append(Part("Room Details"))
        n = 1
        for room in data["rooms"]:
            parts.append(Part(room.get("name") or "Room", level=1,
                              make=lambda s, t, r=room, n=n: pages.room_pdf(r, folder, data, s, t, n)))
            n += len(room.get("photos", []))
    supplied("Bill of Materials", f["bom"])
    supplied("Line Drawings", f["drawings"])
    supplied("Architectural Drawings", f["architectural"])
    docs = f["product_docs"]
    supplied("Product Documentation", [d["path"] for d in docs],
             [d.get("label", "") for d in docs] if docs else None)
    return parts


def build(folder: Path, data: dict, out_path: Path | None = None) -> tuple[Path, int]:
    """Build the packet. Returns (output path, page count)."""
    from pypdf import PdfReader, PdfWriter
    folder = Path(folder)
    from .model import sync_dates
    sync_dates(data)
    parts = _parts(folder, data)
    readers = {}

    # Pass 1: count pages (generated pages with dummy numbers).
    for part in parts:
        if part.path:
            readers[id(part)] = PdfReader(str(part.path))
            part.pages = len(readers[id(part)].pages)
        elif part.make:
            part.pages = pages._count_pages(part.make(1, 999))
    parts[0].pages = 1  # cover

    def number():
        n = 1
        for part in parts:
            part.start = n
            n += part.pages
        return n - 1

    total = number()
    # Section bookmarks without pages of their own point at their first child.
    for i, part in enumerate(parts):
        if not part.pages and i + 1 < len(parts):
            part.start = parts[i + 1].start

    # Pass 2: real page numbers.
    for part in parts[1:]:
        if part.make:
            part.data = part.make(part.start, total)
    contents = [(p.title, p.start, p.level) for p in parts[1:]]
    parts[0].data = pages.cover_pdf(data, contents, total)
    if pages._count_pages(parts[0].data) != 1:
        # Very long contents spilled onto a second page: renumber with that in mind.
        parts[0].pages = pages._count_pages(parts[0].data)
        total = number()
        for part in parts[1:]:
            if part.make:
                part.data = part.make(part.start, total)
        contents = [(p.title, p.start, p.level) for p in parts[1:]]
        parts[0].data = pages.cover_pdf(data, contents, total)
    links: list = []  # final cover once more, recording where each contents row is
    parts[0].data = pages.cover_pdf(data, contents, total, links)

    writer = PdfWriter()
    parent = None
    pending_header = None  # section title waiting for its first child's pages
    for part in parts:
        page_index = len(writer.pages)
        if part.data:
            writer.append(PdfReader(io.BytesIO(part.data)), import_outline=False)
        elif part.path:
            writer.append(readers[id(part)], import_outline=False)
        if part.level == 0:
            if part.pages:
                parent = writer.add_outline_item(part.title, page_index)
                pending_header = None
            else:
                pending_header = part.title
        else:
            if pending_header:
                parent = writer.add_outline_item(pending_header, page_index)
                pending_header = None
            writer.add_outline_item(part.title, page_index, parent=parent)

    # Contents rows link to the first page of their section.
    from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject
    for cover_page, x0, y0, target in links:
        if 0 < target <= len(writer.pages):
            rect = [x0 - 2, y0 - 15, x0 + 6.25 * 72, y0 + 2]
            annot = DictionaryObject({
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Link"),
                NameObject("/Rect"): ArrayObject([FloatObject(v) for v in rect]),
                NameObject("/Border"): ArrayObject([NumberObject(0)] * 3),
                NameObject("/Dest"): ArrayObject([writer.pages[target - 1].indirect_reference,
                                                  NameObject("/Fit")]),
            })
            page = writer.pages[cover_page - 1]
            if "/Annots" not in page:
                page[NameObject("/Annots")] = ArrayObject()
            page["/Annots"].get_object().append(writer._add_object(annot))

    writer.page_mode = "/UseOutlines"
    writer.add_metadata({"/Title": f"{project_title(data)} - RFP Packet",
                         "/Author": data["project"].get("org", "")})
    try:
        writer.compress_identical_objects(remove_identicals=True, remove_orphans=True)
    except Exception:  # noqa: BLE001
        pass

    out_path = Path(out_path) if out_path else folder / "output" / output_name(data)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if in_use(out_path):
        raise FileInUse(IN_USE_MSG.format(name=out_path.name))
    tmp = out_path.with_suffix(".tmp")
    with open(tmp, "wb") as fh:
        writer.write(fh)
    try:
        tmp.replace(out_path)
    except PermissionError:
        tmp.unlink(missing_ok=True)
        raise FileInUse(IN_USE_MSG.format(name=out_path.name)) from None
    return out_path, len(writer.pages)
