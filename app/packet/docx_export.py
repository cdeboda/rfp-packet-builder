"""An editable Word copy of the timeline and scope pages, for hand tweaks.

The packet PDF is always built from the form, so if you change wording in
Word and want it in the packet, copy the change back into the form too.
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt

from .model import requirements_intro, deinst_text, fill, furniture_text, ofe_text, parse_bullets, requirement_blocks
from .pages import HEADER_SEP, _headers, timeline_note


def _bullets(doc, text, data, numbered=False):
    for level, line in parse_bullets(fill(text, data)):
        style = ("List Number" if numbered else "List Bullet") if level == 0 else ("List Bullet 2" if level == 1 else "List Bullet 3")
        doc.add_paragraph(line, style=style)


def _section_title(doc, text):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r = p.add_run(text)
    r.bold = True
    r.font.size = Pt(13)


def _page_title(doc, text):
    r = doc.add_paragraph().add_run(text)
    r.bold = True
    r.font.size = Pt(16)


def _header(section, h1, h2):
    hdr = section.header
    hdr.is_linked_to_previous = False
    p = hdr.paragraphs[0]
    p.text = ""
    title, _, section = h1.partition(HEADER_SEP)
    p.add_run(title).bold = True
    if section:
        p.add_run(HEADER_SEP + section)
    from docx.shared import RGBColor
    p2 = hdr.add_paragraph()
    for i, part in enumerate(h2.split(HEADER_SEP)):
        if i:
            p2.add_run(HEADER_SEP).font.color.rgb = RGBColor(0x9A, 0xA5, 0xB1)
        p2.add_run(part).font.color.rgb = RGBColor(0x55, 0x55, 0x55)


def export(data: dict, out_path: Path) -> Path:
    doc = Document()
    doc.styles["Normal"].font.name = "Arial"
    doc.styles["Normal"].font.size = Pt(10.5)

    _header(doc.sections[0], *_headers(data, "Project Timeline"))
    _page_title(doc, "Project Timeline")
    for phase in data["timeline"]["phases"]:
        _section_title(doc, phase["phase"])
        t = doc.add_table(rows=0, cols=2)
        t.style = "Table Grid"
        for m in phase["milestones"]:
            left, right = t.add_row().cells
            left.width, right.width = Inches(1.5), Inches(5.0)
            left.paragraphs[0].add_run(fill(m.get("date") or "TBD", data)).bold = True
            right.paragraphs[0].add_run(m["title"]).bold = True
            for level, line in parse_bullets(fill("\n".join(m.get("bullets", [])), data)):
                style = "List Bullet" if level == 0 else ("List Bullet 2" if level == 1 else "List Bullet 3")
                right.add_paragraph(line, style=style)
    note = timeline_note(data)
    p = doc.add_paragraph()
    p.add_run("Note: ").bold = True
    p.add_run(note)

    from docx.enum.section import WD_SECTION
    sec = doc.add_section(WD_SECTION.NEW_PAGE)
    _header(sec, *_headers(data, "Project Details"))
    _page_title(doc, "Project Details")
    s = data["scope"]
    if s.get("include_design_intent", True) and s.get("design_intent", "").strip():
        _section_title(doc, "Design Intent")
        for para in s["design_intent"].split("\n"):
            if para.strip():
                doc.add_paragraph(fill(para, data))
    if requirement_blocks(s, data):
        _section_title(doc, "System Requirements")
        if requirements_intro(data):
            doc.add_paragraph().add_run(requirements_intro(data)).italic = True
        for cat, text in requirement_blocks(s, data):
            if text.strip():
                doc.add_paragraph().add_run(f"{cat}:").bold = True
                _bullets(doc, text, data, numbered=(cat == "AV Sources"))
    for title, text in [("Furniture", furniture_text(data)), ("Owner Furnished Equipment", ofe_text(data)),
                        ("Deinstallation", deinst_text(data)), ("Deliverables", s.get("deliverables", ""))]:
        if text.strip():
            _section_title(doc, title)
            _bullets(doc, text, data)
    notes = list(s.get("notes_on", [])) + [n for n in s.get("extra_notes", "").splitlines() if n.strip()]
    if notes:
        _section_title(doc, "Notes")
        _bullets(doc, "\n".join(notes), data)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out_path)
    return out_path
