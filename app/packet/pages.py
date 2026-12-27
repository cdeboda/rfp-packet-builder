"""Draws the pages the tool writes itself: cover, timeline, scope, room details."""
from __future__ import annotations

import io
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageOps
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    Flowable,
    Image as PageImage,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from . import defaults as D
from .model import (SETTINGS, buildings, fill, project_title, room_building, short_building, milestone, parse_bullets, requirement_blocks,
                    requirements_intro,
                    revision_label, room_area, rooms_label)

PAGE_W, PAGE_H = letter
MARGIN = 0.75 * inch
FONT = "Helvetica"
BOLD = "Helvetica-Bold"
ACCENT = colors.HexColor("#1F3864")


def set_accent(hex_color: str) -> None:
    """Use the Settings accent color for headings, header lines and table bands."""
    global ACCENT
    try:
        c = colors.HexColor(hex_color)
    except Exception:  # noqa: BLE001 - bad value: keep the current color
        return
    ACCENT = c
    for name in ("phase", "section", "page_title"):
        if name in STYLES:
            STYLES[name].textColor = c

# Characters the built-in PDF fonts can't draw, mapped to ones they can.
_REPLACE = {
    "″": '"', "′": "'", "‑": "-", "−": "-", " ": " ",
    "ﬁ": "fi", "ﬂ": "fl", "→": "->", "▪": "•",
}


def clean(text: str) -> str:
    text = text or ""
    for k, v in _REPLACE.items():
        text = text.replace(k, v)
    return text


def x(text: str) -> str:
    """Escape user text for a reportlab Paragraph."""
    return escape(clean(text))


STYLES = {
    "h_page1": ParagraphStyle("h1", fontName=BOLD, fontSize=12, leading=15),
    "h_page2": ParagraphStyle("h2", fontName=FONT, fontSize=11, leading=14),
    "phase": ParagraphStyle("phase", fontName=BOLD, fontSize=13, leading=16,
                            spaceBefore=14, spaceAfter=8, textColor=ACCENT,
                            keepWithNext=1),
    "section": ParagraphStyle("section", fontName=BOLD, fontSize=13, leading=16,
                              spaceBefore=14, spaceAfter=8, textColor=ACCENT,
                            keepWithNext=1),
    "page_title": ParagraphStyle("pt", fontName=BOLD, fontSize=20, leading=24, textColor=ACCENT,
                                 spaceAfter=8),
    "milestone": ParagraphStyle("ms", fontName=BOLD, fontSize=11, leading=14,
                                spaceBefore=8, spaceAfter=3, keepWithNext=1),
    "sub": ParagraphStyle("sub", fontName=BOLD, fontSize=11, leading=14,
                          spaceBefore=8, spaceAfter=2, keepWithNext=1),
    "body": ParagraphStyle("body", fontName=FONT, fontSize=10.5, leading=14, spaceAfter=4),
    "note": ParagraphStyle("note", fontName=FONT, fontSize=10, leading=13, spaceBefore=4),
}
BULLET_STYLES = [
    ParagraphStyle(f"b{lvl}", fontName=FONT, fontSize=10.5, leading=14,
                   leftIndent=22 + 22 * lvl, bulletIndent=8 + 22 * lvl, spaceAfter=1)
    for lvl in range(3)
]
BULLET_CHARS = ["•", "o", "-"]


def bullets(text: str, data: dict, numbered: bool = False) -> list:
    """Bullet paragraphs; with numbered, top-level lines are 1. 2. 3. instead."""
    out, n = [], 0
    for level, line in parse_bullets(fill(text, data)):
        mark = BULLET_CHARS[level]
        if numbered and level == 0:
            n += 1
            mark = f"{n}."
        out.append(Paragraph(x(line), BULLET_STYLES[level], bulletText=mark))
    return out


class PageNumbers:
    """Header and footer drawn on every generated page."""

    def __init__(self, header1: str, header2: str, footer: str, start: int, total: int):
        self.header1, self.header2, self.footer = header1, header2, footer
        self.start, self.total = start, total

    def __call__(self, c, doc):
        c.saveState()
        if self.header1:
            y1 = PAGE_H - 0.55 * inch
            title, _, section = clean(self.header1).partition(HEADER_SEP)
            c.setFont(BOLD, 11)
            c.drawString(MARGIN, y1, title)
            if section:
                x = MARGIN + c.stringWidth(title, BOLD, 11)
                c.setFont(FONT, 11)
                c.setFillColor(colors.HexColor("#9AA5B1"))
                c.drawString(x, y1, HEADER_SEP)
                c.setFillColor(colors.black)
                c.drawString(x + c.stringWidth(HEADER_SEP, FONT, 11), y1, section)
            x, y2 = MARGIN, PAGE_H - 0.55 * inch - 14
            c.setFont(FONT, 10)
            for i, part in enumerate(clean(self.header2).split(HEADER_SEP)):
                if i:  # lighter bar between the parts
                    c.setFillColor(colors.HexColor("#9AA5B1"))
                    c.drawString(x, y2, HEADER_SEP)
                    x += c.stringWidth(HEADER_SEP, FONT, 10)
                c.setFillColor(HEADER2_GREY)  # the whole line in soft grey, no bold
                c.drawString(x, y2, part)
                x += c.stringWidth(part, FONT, 10)
            c.setFillColor(colors.black)
            c.setStrokeColor(ACCENT)
            c.setLineWidth(0.75)
            c.line(MARGIN, PAGE_H - 0.55 * inch - 22, PAGE_W - MARGIN, PAGE_H - 0.55 * inch - 22)
        self.draw_footer(c, doc.page)
        c.restoreState()

    def draw_footer(self, c, page_in_section):
        c.setFont(FONT, 8.5)
        c.setFillColor(colors.grey)
        c.drawString(MARGIN, 0.45 * inch, clean(self.footer))
        n = self.start + page_in_section - 1
        # total=0 is used by the preview, before the packet's page count is known
        c.drawRightString(PAGE_W - MARGIN, 0.45 * inch,
                          f"Page {n} of {self.total}" if self.total else f"Page {n}")


def _doc(buf, header=True):
    top = MARGIN + (0.45 * inch if header else 0)
    return SimpleDocTemplate(buf, pagesize=letter, leftMargin=MARGIN, rightMargin=MARGIN,
                             topMargin=top, bottomMargin=0.8 * inch)


HEADER_SEP = "  |  "
HEADER2_GREY = colors.HexColor("#555555")


def _headers(data: dict, kind: str) -> tuple[str, str]:
    p = data["project"]
    h1 = f"{project_title(data) or 'Untitled Project'}{HEADER_SEP}{kind}"  # title bold, then the section
    bl = buildings(data)
    parts = [p.get('org') or D.ORG_NAME]
    if bl:
        parts.append(f"Building{'s' if len(bl) > 1 else ''}: {', '.join(short_building(b, data) for b in bl)}")
    parts.append(f"Rooms: {rooms_label(data) or 'TBD'}")
    h2 = HEADER_SEP.join(parts)
    return h1, h2


def footer_text(data: dict) -> str:
    p = data["project"]
    rev = revision_label(data)
    return f"{p.get('org') or D.ORG_NAME} - {project_title(data) or 'Untitled Project'}" + (f" - {rev}" if rev else "")


def _count_pages(pdf_bytes: bytes) -> int:
    from pypdf import PdfReader
    return len(PdfReader(io.BytesIO(pdf_bytes)).pages)


# ------------------------------------------------------------------ timeline

def timeline_note(data: dict) -> str:
    t = data["timeline"]
    if t.get("firm_install"):
        return t.get("note_firm") or D.TIMELINE_NOTE_FIRM_INSTALL
    return t.get("note_rough") or D.TIMELINE_NOTE_ROUGH


def timeline_pdf(data: dict, start: int, total: int) -> bytes:
    """Each phase is a header band over a table: date column | milestone and bullets."""
    W = PAGE_W - 2 * MARGIN - 12
    DW = 1.45 * inch
    band = ParagraphStyle("band", fontName=BOLD, fontSize=11.5, leading=14, textColor=colors.white)
    dst = ParagraphStyle("tdate", fontName=BOLD, fontSize=10, leading=12.5, textColor=ACCENT,
                         embeddedHyphenation=1, splitLongWords=0)  # wraps long dates at a '-'
    tst = ParagraphStyle("ttitle", fontName=BOLD, fontSize=10.5, leading=13, spaceAfter=2)
    bst = [ParagraphStyle(f"tb{lvl}", fontName=FONT, fontSize=10, leading=12.6,
                          leftIndent=12 + 14 * lvl, bulletIndent=2 + 14 * lvl, spaceAfter=0.5)
           for lvl in range(3)]
    line = colors.HexColor("#B4C0D6")
    story = [Paragraph("Project Timeline", STYLES["page_title"])]
    for phase in data["timeline"]["phases"]:
        head = Table([[Paragraph(x(phase["phase"]), band)]], colWidths=[W])
        head.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), ACCENT),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
        rows = []
        for m in phase["milestones"]:
            right = [Paragraph(x(m["title"]), tst)]
            for lvl, text in parse_bullets(fill("\n".join(m.get("bullets", [])), data)):
                right.append(Paragraph(x(text), bst[lvl], bulletText=BULLET_CHARS[lvl]))
            rows.append([Paragraph(x(fill((m.get("date") or "TBD").strip(), data)), dst), right])
        if not rows:
            continue
        t = Table(rows, colWidths=[DW, W - DW])
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -2), 0.4, line),
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#E8EDF5")),
            ("BOX", (0, 0), (-1, -1), 0.5, line),
            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
        # a short phase stays with its header; a long one may split between milestones
        story += [KeepTogether([head, t])] if len(rows) < 3 else [head, t]
        story.append(Spacer(1, 12))
    story.append(Paragraph(f"<b>Note:</b> {x(timeline_note(data))}", STYLES["note"]))
    return _render(story, data, "Project Timeline", start, total)


# --------------------------------------------------------------------- scope

def scope_pdf(data: dict, start: int, total: int) -> bytes:
    s = data["scope"]
    story = [Paragraph("Project Details", STYLES["page_title"])]

    def section(title, flowables):
        if flowables:
            head = section_head(x(title), first=len(story) == 1)
            # The band moves with its first item (past any sub-headings) so it is never
            # left alone at the bottom of a page.
            n = 0
            while n < len(flowables) - 1 and getattr(flowables[n], "keepWithNext", 0):
                n += 1
            story.append(KeepTogether(head + list(flowables[:n + 1])))
            story.extend(flowables[n + 1:])

    intent = s.get("design_intent", "").strip() if s.get("include_design_intent", True) else ""
    if intent:
        paras = [Paragraph(x(fill(p, data)), STYLES["body"])
                 for p in intent.split("\n") if p.strip()]
        section("Design Intent", paras)

    req = []
    intro = requirements_intro(data)
    if intro:
        req.append(Paragraph(f"<i>{x(intro)}</i>", STYLES["body"]))
    for cat, text in requirement_blocks(s, data):
        items = bullets(text, data, numbered=(cat == "AV Sources"))
        if items:
            req.append(Paragraph(f"{x(cat)}:", STYLES["sub"]))
            req.extend(items)
    section("System Requirements", req)

    furn_on = s.get("include_furniture", True)
    furn = furniture_flowable(s.get("furniture") or []) if furn_on else None
    fnote = (s.get("furniture_note") or "").strip() if furn_on else ""
    if furn or fnote:
        section("Furniture", ([furn] if furn else [])
                + ([Paragraph(x(fill(fnote, data)), STYLES["note"])] if fnote else []))
    ofe = qty_table_flowable(s.get("ofe", []), installed=True, item_head="Equipment")
    if ofe:
        section("Owner Furnished Equipment", [ofe])
    de = (qty_table_flowable(s.get("deinstallation", []), installed=False, item_head="Item")
          if s.get("include_deinstallation", True) else None)
    if de:
        section("Deinstallation", [de])
    section("Deliverables", bullets(s.get("deliverables", ""), data))

    notes = list(s.get("notes_on", [])) + [
        n for n in (s.get("extra_notes", "") or "").splitlines() if n.strip()]
    if notes:
        section("Notes", bullets("\n".join(notes), data))
    return _render(story, data, "Project Details", start, total)


def qty_table_flowable(rows, installed: bool, item_head: str):
    """OFE / Deinstallation as a Qty | Item (| Installed) table."""
    rows = [r for r in (rows or []) if isinstance(r, dict) and (r.get("item") or "").strip()]
    if not rows:
        return None
    head = ParagraphStyle("qh", fontName=BOLD, fontSize=9, leading=11, textColor=colors.white)
    cell = ParagraphStyle("qc", fontName=FONT, fontSize=9.5, leading=12)
    num = ParagraphStyle("qn", parent=cell, alignment=TA_CENTER)
    width = PAGE_W - 2 * MARGIN
    hdr = [Paragraph("Qty", ParagraphStyle("qhc", parent=head, alignment=TA_CENTER)),
           Paragraph(item_head, head)]
    widths = [0.6 * inch, width - 0.6 * inch]
    if installed:
        hdr.append(Paragraph("Installed", ParagraphStyle("qhi", parent=head, alignment=TA_CENTER)))
        widths = [0.6 * inch, width - 1.5 * inch, 0.9 * inch]
    data_rows = [hdr]
    for r in rows:
        q = r.get("qty")
        line = [Paragraph(str(q) if q else "", num), Paragraph(x(r["item"]), cell)]
        if installed:
            line.append(Paragraph("Yes" if r.get("installed") else "No", num))
        data_rows.append(line)
    t = Table(data_rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), ACCENT),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F6FA")]),
        ("BOX", (0, 0), (-1, -1), 0.75, ACCENT),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C9D3E0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def furniture_flowable(rows):
    """Furniture as Qty | Item | Details | OFE, matching the OFE table."""
    rows = [r for r in (rows or []) if isinstance(r, dict) and (r.get("item") or "").strip()]
    if not rows:
        return None
    head = ParagraphStyle("fh", fontName=BOLD, fontSize=9, leading=11, textColor=colors.white)
    hc = ParagraphStyle("fhc", parent=head, alignment=TA_CENTER)
    cell = ParagraphStyle("fc", fontName=FONT, fontSize=9.5, leading=12)
    det = ParagraphStyle("fd", fontName=FONT, fontSize=9, leading=11.5)
    num = ParagraphStyle("fn", parent=cell, alignment=TA_CENTER)
    width = PAGE_W - 2 * MARGIN
    widths = [0.6 * inch, 2.45 * inch, width - 3.75 * inch, 0.7 * inch]
    out = [[Paragraph("Qty", hc), Paragraph("Item", head), Paragraph("Details", head),
            Paragraph("OFE", hc)]]
    for r in rows:
        q = r.get("qty")
        details = [d.strip() for d in str(r.get("details") or "").split(";") if d.strip()]
        out.append([Paragraph(str(q) if q else "", num), Paragraph(x(r["item"]), cell),
                    Paragraph("<br/>".join(x(d) for d in details), det),
                    Paragraph("Yes" if r.get("ofe") else "", num)])
    t = Table(out, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), ACCENT),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F6FA")]),
        ("BOX", (0, 0), (-1, -1), 0.75, ACCENT),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C9D3E0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("VALIGN", (1, 1), (2, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


SECTION_TINT = colors.HexColor("#E8EDF5")


def section_head(text: str, first: bool = False) -> list:
    """Section heading in a light tinted band (more space above unless right under the title)."""
    st = ParagraphStyle("sband", parent=STYLES["section"], spaceBefore=0, spaceAfter=0)
    t = Table([[Paragraph(text, st)]], colWidths=["100%"])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SECTION_TINT),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    t.keepWithNext = 1
    return ([] if first else [Spacer(1, 16)]) + [t, Spacer(1, 6)]


def _render(story, data, kind, start, total) -> bytes:
    buf = io.BytesIO()
    h1, h2 = _headers(data, kind)
    deco = PageNumbers(h1, h2, footer_text(data), start, total)
    _doc(buf).build(story or [Spacer(1, 1)], onFirstPage=deco, onLaterPages=deco)
    return buf.getvalue()


# --------------------------------------------------------------------- cover

class _Spot(Flowable):
    """Zero-size marker that records where it was drawn (for contents links)."""

    def __init__(self, sink: list, page: int):
        super().__init__()
        self.sink, self.page, self.width, self.height = sink, page, 0, 0

    def draw(self):
        x0, y0 = self.canv.absolutePosition(0, 0)
        self.sink.append((self.canv.getPageNumber(), x0, y0, self.page))


LOGO_MAX = (3 * inch, 1 * inch)  # the logo is fitted inside this, never stretched
COVER_W = 6.2 * inch  # width of the cover's tables; the logo lines up with their edges


def prepare_logo(src, dst: Path) -> Path:
    """Save an uploaded picture as the cover logo: PNG, see-through parts kept, print size."""
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        clear = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
        im = im.convert("RGBA" if clear else "RGB")
        im.thumbnail((1800, 600), Image.LANCZOS)  # 600 dots per inch at the largest size
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".tmp")
        im.save(tmp, "PNG", optimize=True)
        tmp.replace(dst)
    return dst


def logo_on_paper(path: Path) -> Image.Image:
    """The logo on white, as it prints (for Settings, which may be in dark mode)."""
    with Image.open(path) as im:
        im = im.convert("RGBA")
        im.thumbnail((576, 192), Image.LANCZOS)
        paper = Image.new("RGBA", (im.width + 32, im.height + 32), "white")
        paper.alpha_composite(im, (16, 16))
    return paper.convert("RGB")


def _cover_logo(max_h: float = LOGO_MAX[1]) -> list:
    """The logo's own row at the top of the cover; nothing when there's none to show."""
    path = SETTINGS.get("logo")
    if not path:
        return []
    try:
        raw = Path(path).read_bytes()
        w, h = ImageReader(io.BytesIO(raw)).getSize()
        k = min(LOGO_MAX[0] / w, max_h / h)
        pic = PageImage(io.BytesIO(raw), width=w * k, height=h * k, mask="auto")
    except Exception:  # noqa: BLE001 - a damaged or missing logo never stops the packet
        return []
    pos = {"left": "LEFT", "right": "RIGHT"}.get(SETTINGS.get("logo_pos"), "CENTER")
    pic.hAlign = pos
    row = Table([[pic]], colWidths=[COVER_W])
    row.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), pos)]
                            + [(f"{side}PADDING", (0, 0), (-1, -1), 0)
                               for side in ("LEFT", "RIGHT", "TOP", "BOTTOM")]))
    return [row, Spacer(1, 0.2 * inch)]


# How the cover makes itself fit on one page, tried in order: (blank gaps, tallest logo in inches)
COVER_FITS = [(1, 1), (0.5, 1), (0.5, 0.85), (0.5, 0.7), (0.5, 0.5)]


def cover_pdf(data: dict, contents: list[tuple[str, int, int]], total: int,
              links: list | None = None) -> bytes:
    """contents: (section title, first page, level) rows for the table. When they don't fit on one
    page the gaps are tightened, then the logo shrunk; if that isn't enough, the normal layout
    runs onto a second page."""
    first = None
    for gaps, logo_h in COVER_FITS if SETTINGS.get("logo") else COVER_FITS[:2]:
        spots: list = []  # each try records its own places for the contents links
        pdf = _cover(data, contents, total, spots, gaps, logo_h * inch)
        first = first or (pdf, spots)
        if _count_pages(pdf) == 1:
            break
    else:
        pdf, spots = first
    if links is not None:
        links.extend(spots)
    return pdf


def _cover(data: dict, contents: list, total: int, links: list, gaps: float, logo_h: float) -> bytes:
    p = data["project"]
    buf = io.BytesIO()
    big = ParagraphStyle("big", fontName=BOLD, fontSize=24, leading=30,
                         alignment=TA_CENTER, textColor=ACCENT)
    mid = ParagraphStyle("mid", fontName=FONT, fontSize=14, leading=19, alignment=TA_CENTER)
    small = ParagraphStyle("small", fontName=FONT, fontSize=11, leading=15, alignment=TA_CENTER)
    logo = _cover_logo(logo_h)
    story = [
        Spacer(1, (0.2 if logo else 0.4) * gaps * inch),
        *logo,
        Paragraph(x(p.get("cover_line") or SETTINGS.get("cover_line")
                    or "Request for Proposal: AV Contractor"), mid),
        Spacer(1, 8),
        Paragraph(x(project_title(data) or "Untitled Project"), big),
        Spacer(1, 8),
        Paragraph(x(p.get("org") or D.ORG_NAME)
                  + (f" &middot; {x(str(p['year']))}" if str(p.get("year") or "").strip() else ""), mid),
        *([Paragraph(f"Building{'s' if len(buildings(data)) > 1 else ''}: "
                     + x(", ".join(buildings(data))), small)] if buildings(data) else []),
        Paragraph(f"Rooms: {x(rooms_label(data) or 'TBD')}", small),
        Spacer(1, 0.3 * gaps * inch),
    ]
    rev = revision_label(data)
    if rev:  # above the buildings and rooms, right under the organization and year
        when = str(p["revision"].get("date") or "").strip()
        at = next(i for i, f in enumerate(story) if isinstance(f, Paragraph) and f.style is small)
        story.insert(at, Paragraph(f"<b>{x(rev)}</b>" + (f" &middot; {x(when)}" if when else ""), small))

    # key dates (with the site walk), then the optional contact block, each in its own small table
    TW = COVER_W  # tables are centred; headings line up with their left edge
    head_style = ParagraphStyle("ch", fontName=BOLD, fontSize=13, leading=16, textColor=ACCENT,
                                spaceAfter=6, leftIndent=(PAGE_W - 2 * MARGIN - 12 - TW) / 2)
    cell = ParagraphStyle("cell", fontName=FONT, fontSize=10.5, leading=13)

    def block(title, rows):
        if not rows:
            return
        t = Table([[Paragraph(f"<b>{x(a)}</b>", cell), Paragraph(x(b).replace("\n", "<br/>"), cell)]
                   for a, b in rows],
                  colWidths=[2.1 * inch, TW - 2.1 * inch])  # fits "Final testing and handover"
        t.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.75, ACCENT),
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#E8EDF5")),
            ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#B4C0D6")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.extend([Paragraph(x(title), head_style), t, Spacer(1, 0.3 * gaps * inch)])

    dates = []
    sub = data.get("submission", {})
    if sub.get("site_walk") is True:  # its own checkbox under Key Dates, shown either way; first,
        dates.append(["Site walk", "Available on request"])  # since it comes before the quote
    for key, label in [("quote", "Quote due"), ("install", "Installation window"),
                       ("handover", "Final testing and handover")]:
        m = milestone(data, key)
        if m and m.get("date", "").strip():
            dates.append([label, clean(fill(m["date"], data))])
    block("Key Dates", dates)
    if sub.get("enabled"):  # two lines: name and title, then email and phone
        v = {k: clean(fill((sub.get(k) or "").strip(), data)) for k in
             ("name", "title", "email", "phone", "notes")}
        who = ", ".join(q for q in (v["name"], v["title"]) if q)
        reach = " &middot; ".join(x(q) for q in (v["email"], v["phone"]) if q)
        if who or reach or v["notes"]:
            story.append(Paragraph("Contact", head_style))
            cst = ParagraphStyle("ct", fontName=FONT, fontSize=10.5, leading=15,
                                 leftIndent=head_style.leftIndent + 6)  # lines up with the table text
            if who:
                story.append(Paragraph(f"<b>{x(who)}</b>", cst))
            if reach:
                story.append(Paragraph(reach, cst))
            if v["notes"]:
                story.append(Paragraph(x(v["notes"]).replace("\n", "<br/>"), cst))
            story.append(Spacer(1, 0.3 * gaps * inch))

    changed = parse_bullets(fill(str((p.get("revision") or {}).get("changes") or ""), data)) if rev else []
    if changed:
        story.append(Paragraph(f"Changes in {x(rev)}", head_style))
        for level, line in changed:
            story.append(Paragraph(f"&bull; {x(line)}", ParagraphStyle(
                f"rv{level}", fontName=FONT, fontSize=10.5, leading=14,
                leftIndent=head_style.leftIndent + 16 + 12 * level, firstLineIndent=-10)))
        story.append(Spacer(1, 0.3 * gaps * inch))

    story.append(Paragraph("Contents", head_style))
    toc_rows = []
    for title, page, level in contents:
        indent = "&nbsp;" * (6 * level)
        style = ParagraphStyle("tc", fontName=BOLD if level == 0 else FONT,
                               fontSize=10.5 if level == 0 else 9.5, leading=13)
        cell = Paragraph(indent + x(title), style)
        cell = [_Spot(links, page), cell]
        toc_rows.append([cell, Paragraph(str(page), style)])
    if toc_rows:
        t = Table(toc_rows, colWidths=[5.6 * inch, 0.6 * inch])
        t.setStyle(TableStyle([
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#D0D0D0")),
            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        story.append(t)

    deco = PageNumbers("", "", footer_text(data), 1, total)
    _doc(buf, header=False).build(story, onFirstPage=deco, onLaterPages=deco)
    return buf.getvalue()


# --------------------------------------------------------------- room photos

def prepare_photo(src: Path, dst: Path, max_side: int = 1600, quality: int = 82) -> Path:
    """Fix phone rotation, shrink, and save as JPEG. Returns the new path."""
    dst = dst.with_suffix(".jpg")
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side), Image.LANCZOS)
        dst.parent.mkdir(parents=True, exist_ok=True)
        im.save(dst, "JPEG", quality=quality, optimize=True)
    return dst


def _fit(iw, ih, bw, bh):
    scale = min(bw / iw, bh / ih)
    return iw * scale, ih * scale


LAYOUTS = {"2": (1, 2), "4": (2, 2), "6": (2, 3)}  # photos per page -> (columns, rows)
BORDER = colors.HexColor("#9AA5B1")
MUTED = colors.HexColor("#5F6B7A")


def room_fields(room: dict) -> list[tuple[str, str]]:
    """(label, value) pairs for the Room Data table; empty ones left out."""
    dims = clean(room.get("dimensions", "").strip())
    area = room_area(room.get("dimensions", ""))
    h = clean(room.get("height", "").strip())
    if h.upper().startswith("H:"):
        h = h[2:].strip()
    tiles = clean(room.get("ceiling_tiles", "").strip())
    if tiles and "ceiling" not in tiles.lower() and "tile" not in tiles.lower():
        tiles = f"{tiles} tiles"
    rows = [("Dimensions (L x W)", dims), ("Area", f"{area:,} sq ft" if area else ""),
            ("Ceiling Height", h), ("Ceiling Tiles", tiles),
            ("Ceiling Type", clean(room.get("ceiling_type", "").strip())),
            ("Floor", clean(room.get("floor", "").strip())),
            ("Seating", clean(str(room.get("seating", "") or "").strip()))]
    return [(k, v) for k, v in rows if v]


def photo_start(data: dict, room: dict) -> int:
    """Photos are numbered through the whole packet, so 'Photo 7' is unique."""
    n = 1
    for r in data["rooms"]:
        if r is room or (r.get("id") and r.get("id") == room.get("id")):
            return n
        n += len(r.get("photos", []))
    return n


MEASURE_FIELDS = ("Dimensions (L x W)", "Area", "Ceiling Height", "Ceiling Tiles")


def _room_data_table(fields, width, shaded=True):
    per_row = min(4, len(fields))  # no empty filler boxes
    label = ParagraphStyle("rl", fontName=FONT, fontSize=7.5, leading=9, textColor=MUTED)
    value = ParagraphStyle("rv", fontName=BOLD, fontSize=10.5, leading=13)
    cells = [[Paragraph(x(k).upper(), label), Paragraph(x(v), value)] for k, v in fields]
    while len(cells) % per_row:
        cells.append(["", ""])
    rows = [[c for c in cells[i:i + per_row]] for i in range(0, len(cells), per_row)]
    table_rows = []
    for r in rows:
        table_rows.append([c[0] for c in r])
        table_rows.append([c[1] for c in r])
    if not shaded and len(fields) <= 4:  # one row: give longer values more room so they stay on one line
        weights = [max(len(v) * 1.15, len(k) * 0.75, 8) for k, v in fields]
        cols = [width * w_ / sum(weights) for w_ in weights]
    else:
        cols = [width / per_row] * per_row
    t = Table(table_rows, colWidths=cols)
    style = [("BOX", (0, 0), (-1, -1), 0.75, ACCENT),
             ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F3F6FA") if shaded else colors.white),
             ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LEFTPADDING", (0, 0), (-1, -1), 8),
             ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]
    for i in range(0, len(table_rows), 2):
        style += [("TOPPADDING", (0, i), (-1, i), 6), ("BOTTOMPADDING", (0, i + 1), (-1, i + 1), 6)]
        if i:
            style.append(("LINEABOVE", (0, i), (-1, i), 0.25, colors.HexColor("#C9D3E0")))
    for col in range(1, per_row):
        style.append(("LINEBEFORE", (col, 0), (col, -1), 0.25, colors.HexColor("#C9D3E0")))
    t.setStyle(TableStyle(style))
    return t


def _jpeg(im):
    """reportlab stores PIL images uncompressed; hand it a JPEG instead."""
    im = im.copy()
    im.thumbnail((1400, 1400))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85, optimize=True)
    b.seek(0)
    return ImageReader(b)


def crop_direction(w: int, h: int, aspect: float = 4 / 3) -> str:
    """Which way a photo gets trimmed to fit the frame: 'x' (sides), 'y' (top/bottom) or ''."""
    if abs(w / h - aspect) < 0.01:
        return ""
    return "x" if w / h > aspect else "y"


def _cropped(path: Path, mode: str, aspect: float = 4 / 3, pos: float | None = None):
    """Open a photo cropped to the frame's shape. mode: 'fit' (no crop) or a crop; pos is
    0-100 along the trimmed direction (0 = left/top, 50 = centered, 100 = right/bottom).
    The old fixed modes (left/right/top/bottom) still work when pos is not given."""
    im = Image.open(path)
    im = ImageOps.exif_transpose(im).convert("RGB")
    if mode == "fit":
        return im
    if pos is None:
        pos = {"left": 0, "top": 0, "right": 100, "bottom": 100}.get(mode, 50)
    f = min(max(float(pos), 0.0), 100.0) / 100
    w, h = im.size
    if w / h > aspect:  # too wide: trim the sides
        nw = int(h * aspect)
        x0 = round((w - nw) * f)
        return im.crop((x0, 0, x0 + nw, h))
    nh = int(w / aspect)
    y0 = round((h - nh) * f)
    return im.crop((0, y0, w, y0 + nh))


def room_pdf(room: dict, folder: Path, data: dict, start: int, total: int,
             first_photo: int | None = None) -> bytes:
    from types import SimpleNamespace

    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=letter)
    h1, h2 = _headers(data, "Room Details")
    deco = PageNumbers(h1, h2, footer_text(data), start, total)
    photos = room.get("photos", [])
    cols, rows = LAYOUTS.get(str(room.get("layout", "4")), (2, 2))
    per = cols * rows
    rest = str(room.get("layout_rest") or "")  # the pages after the first can use another grid
    cols2, rows2 = LAYOUTS.get(rest, (cols, rows))
    per2 = cols2 * rows2
    pages_ = [photos[:per]] + [photos[i:i + per2] for i in range(per, len(photos), per2)]
    name = clean(room.get("name") or "Room")
    number = first_photo if first_photo is not None else photo_start(data, room)
    content_w = PAGE_W - 2 * MARGIN
    note = clean(room.get("notes", "").strip())

    for pi, group in enumerate(pages_):
        first, last = pi == 0, pi == len(pages_) - 1
        deco(c, SimpleNamespace(page=pi + 1))
        y = PAGE_H - 0.55 * inch - 22 - 30
        c.setFillColor(ACCENT)
        c.setFont(BOLD, 20)
        c.drawString(MARGIN, y, name if first else f"{name} (continued)")
        c.setFillColor(colors.black)
        bld = clean(room_building(data, room))
        if bld:  # the building, in grey under the room name
            y -= 17
            c.setFillColor(colors.HexColor("#444444"))
            c.setFont(FONT, 12)
            c.drawString(MARGIN, y, bld)
            c.setFillColor(colors.black)
        y -= 14
        if first:
            fields = room_fields(room)
            measure = [f for f in fields if f[0] in MEASURE_FIELDS]
            other = [f for f in fields if f[0] not in MEASURE_FIELDS]
            for box, shaded in ((measure, True), (other, False)):  # two separate boxes
                if box:
                    t = _room_data_table(box, content_w, shaded)
                    _, th = t.wrapOn(c, content_w, 300)
                    t.drawOn(c, MARGIN, y - th)
                    y -= th + 10
            if fields:
                y -= 6
            spec = _room_spec_box(room, data, content_w)
            if spec:
                _, sh = spec.wrapOn(c, content_w, 300)
                spec.drawOn(c, MARGIN, y - sh)
                y -= sh + 14
        bottom = 0.8 * inch
        if note and last:
            bottom += 50
        if total == 0 and first and not photos and not room_fields(room):  # preview only
            c.setFillColor(MUTED)
            c.setFont(FONT, 11)
            c.drawString(MARGIN, y - 30, "Add measurements and photos on the Rooms tab to fill this page.")
            c.setFillColor(colors.black)
        gc, gr = (cols, rows) if first else (cols2, rows2)
        y = _draw_photo_grid(c, group, folder, y, bottom, gc, gr, number)
        number += len(group)
        if note and last:
            _draw_room_note(c, note, content_w)
        c.showPage()
    c.save()
    return buf.getvalue()


def _draw_photo_grid(c, photos, folder, top, bottom, cols, rows, number):
    gap_x, gap_y, cap_h = 10, 10, 26
    side = 0.5 * inch  # the photo grid uses narrower side margins than the rest of the page
    content_w = PAGE_W - 2 * side
    cell_w = (content_w - gap_x * (cols - 1)) / cols
    img_h = cell_w * 3 / 4
    max_img_h = (top - bottom - rows * cap_h - gap_y * (rows - 1)) / rows
    if img_h > max_img_h:  # shrink to fit the page, keeping 4:3
        img_h = max_img_h
        cell_w = img_h * 4 / 3
    grid_w = cell_w * cols + gap_x * (cols - 1)
    left = side + (content_w - grid_w) / 2
    y = top
    for i, ph in enumerate(photos):
        r, col = divmod(i, cols)
        in_row = min(cols, len(photos) - r * cols)  # a short last row is centered
        x0 = left + (cols - in_row) * (cell_w + gap_x) / 2 + col * (cell_w + gap_x)
        y_img = top - r * (img_h + cap_h + gap_y) - img_h
        path = Path(folder) / ph["path"]
        mode = ph.get("crop") or "center"
        try:
            im = _cropped(path, mode, pos=ph.get("pos"))
            if mode == "fit":
                c.setFillColor(colors.HexColor("#EEF1F5"))
                c.rect(x0, y_img, cell_w, img_h, stroke=0, fill=1)
                w, h = _fit(im.width, im.height, cell_w, img_h)
                c.drawImage(_jpeg(im), x0 + (cell_w - w) / 2, y_img + (img_h - h) / 2, w, h)
            else:
                c.drawImage(_jpeg(im), x0, y_img, cell_w, img_h)
        except Exception:  # noqa: BLE001
            c.setFillColor(colors.HexColor("#FDECEC"))
            c.rect(x0, y_img, cell_w, img_h, stroke=0, fill=1)
            c.setFillColor(colors.red)
            c.setFont(FONT, 9)
            c.drawCentredString(x0 + cell_w / 2, y_img + img_h / 2, f"Missing photo: {path.name}")
        c.setStrokeColor(BORDER)
        c.setLineWidth(0.6)
        c.rect(x0, y_img, cell_w, img_h, stroke=1, fill=0)
        # caption: "Photo 3  Front left from door"
        c.setFillColor(colors.black)
        label = f"Photo {number + i}"
        cap = clean(ph.get("caption", "").strip())
        c.setFont(BOLD, 9)
        c.drawString(x0, y_img - 11, label)
        if cap:
            from reportlab.pdfbase.pdfmetrics import stringWidth
            lw = stringWidth(label + "   ", BOLD, 9)
            c.setFont(FONT, 9)
            c.drawString(x0 + lw, y_img - 11, _wrap(cap, FONT, 9, cell_w - lw)[0])
        pnote = clean(ph.get("note", "").strip())
        if pnote:
            c.setFont("Helvetica-Oblique", 8)
            c.setFillColor(MUTED)
            c.drawString(x0, y_img - 21, _wrap(pnote, "Helvetica-Oblique", 8, cell_w)[0])
            c.setFillColor(colors.black)
        y = y_img - cap_h
    return y


def _room_spec_box(room, data, width):
    """'Room-specific requirements' box on a room's first page (only if filled in)."""
    spec = parse_bullets(fill(room.get("specific", ""), data))
    if not spec:
        return None
    head = ParagraphStyle("rsh", fontName=BOLD, fontSize=9.5, leading=12, textColor=ACCENT,
                          spaceAfter=2)
    bst = [ParagraphStyle(f"rs{l}", fontName=FONT, fontSize=9.5, leading=12,
                          leftIndent=12 + 14 * l, bulletIndent=2 + 14 * l) for l in range(3)]
    cell = [Paragraph("Room-specific requirements", head)]
    cell += [Paragraph(x(t), bst[l], bulletText=BULLET_CHARS[l]) for l, t in spec]
    t = Table([[cell]], colWidths=[width])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F3F6FA")),
        ("BOX", (0, 0), (-1, -1), 0.5, ACCENT),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    return t


def _draw_room_note(c, note, width):
    lines = _wrap(note, FONT, 9.5, width - 70)[:3]
    h = 14 + 12 * len(lines)
    y0 = 0.8 * inch + 4
    c.setFillColor(colors.HexColor("#F3F6FA"))
    c.setStrokeColor(ACCENT)
    c.setLineWidth(0.5)
    c.rect(MARGIN, y0, width, h, stroke=1, fill=1)
    c.setFillColor(colors.black)
    c.setFont(BOLD, 9.5)
    c.drawString(MARGIN + 8, y0 + h - 15, "Notes:")
    c.setFont(FONT, 9.5)
    for j, line in enumerate(lines):
        c.drawString(MARGIN + 50, y0 + h - 15 - 12 * j, line)


def _wrap(text, font, size, width):
    from reportlab.pdfbase.pdfmetrics import stringWidth
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = f"{cur} {w}".strip()
        if stringWidth(t, font, size) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines
