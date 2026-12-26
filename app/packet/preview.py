"""Page previews for the form: renders pages to images and highlights text."""
from __future__ import annotations


import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageOps

import copy

from .model import deinst_text, fill, furniture_text, ofe_text, parse_bullets, split_qty

HIGHLIGHT = (255, 214, 0, 110)
OUTLINE = (230, 160, 0, 255)


def _find(textpage, needle: str):
    """Boxes (in PDF points) for needle, falling back to shorter word prefixes
    when the text wraps onto a second line in the PDF."""
    words = needle.split()
    for n in range(len(words), min(2, len(words)) - 1, -1):
        probe = " ".join(words[:n])
        if len(probe) < 2:
            break
        searcher = textpage.search(probe, match_case=True)
        hits = []
        while (hit := searcher.get_next()) is not None:
            start, count = hit
            hits.append(_boxes(textpage, start, count))
        searcher.close()
        if hits:
            return [b for h in hits for b in h]
    return []


def _boxes(textpage, start, count):
    n = textpage.count_rects(start, count)
    return [textpage.get_rect(i) for i in range(n)]


def render(pdf_bytes: bytes, needles: list[str] | None = None, width_px: int = 820):
    """Returns (images, highlighted page indexes)."""
    doc = pdfium.PdfDocument(pdf_bytes)
    images, marked = [], []
    try:
        for i in range(len(doc)):
            page = doc[i]
            pw, ph = page.get_size()
            scale = width_px / pw
            img = page.render(scale=scale).to_pil().convert("RGBA")
            boxes = []
            if needles:
                tp = page.get_textpage()
                for nd in needles:
                    boxes += _find(tp, nd)
                tp.close()
            if boxes:
                overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
                d = ImageDraw.Draw(overlay)
                for (l, b, r, t) in boxes:
                    box = (l * scale - 2, (ph - t) * scale - 2, r * scale + 2, (ph - b) * scale + 2)
                    d.rectangle(box, fill=HIGHLIGHT, outline=OUTLINE, width=1)
                img = Image.alpha_composite(img, overlay)
                marked.append(i)
            images.append(ImageOps.expand(img.convert("RGB"), border=1, fill=(170, 170, 170)))
            page.close()
    finally:
        doc.close()
    return images, marked


def thumbnail(path: str, width_px: int = 260, first_only: bool = True):
    doc = pdfium.PdfDocument(path)
    try:
        out = []
        for i in range(1 if first_only else len(doc)):
            page = doc[i]
            img = page.render(scale=width_px / page.get_size()[0]).to_pil().convert("RGB")
            out.append(ImageOps.expand(img, border=1, fill=(170, 170, 170)))
            page.close()
        return out, len(doc)
    finally:
        doc.close()


# ------------------------------------------------------------ change finder

def _flatten(obj, prefix=""):
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "id":
                continue
            out.update(_flatten(v, f"{prefix}{k}."))
    elif isinstance(obj, list):
        if all(isinstance(x, str) for x in obj):
            out[prefix.rstrip(".")] = "\n".join(obj)
        else:
            for i, v in enumerate(obj):
                key = v.get("id", i) if isinstance(v, dict) else i
                out.update(_flatten(v, f"{prefix}{key}."))
    elif isinstance(obj, str):
        out[prefix.rstrip(".")] = obj
    return out


def changes(old: dict, new: dict) -> dict[str, list[str]]:
    """Text that was added or changed, grouped by where it shows up:
    'cover', 'timeline', 'scope' or 'room:<id>'."""
    if not old:
        return {}

    def as_text(d):  # quantity tables compare by their printed lines
        d = copy.deepcopy(d)
        d["scope"]["ofe"] = ofe_text(d) if isinstance(d["scope"].get("ofe"), list) else d["scope"].get("ofe", "")
        d["scope"]["deinstallation"] = (deinst_text(d) if isinstance(d["scope"].get("deinstallation"), list)
                                        else d["scope"].get("deinstallation", ""))
        if isinstance(d["scope"].get("furniture"), list):
            d["scope"]["furniture"] = furniture_text(d)
        return d

    a, b = _flatten(as_text(old)), _flatten(as_text(new))
    out: dict[str, list[str]] = {}
    for path, val in b.items():
        if a.get(path, None) == val:
            continue
        old_lines = {ln.strip() for ln in (a.get(path) or "").splitlines()}
        new_lines = [ln for ln in val.splitlines() if ln.strip() and ln.strip() not in old_lines]
        needles = []
        for ln in new_lines:
            for _, text in parse_bullets(ln) or [(0, ln.strip())]:
                needles.append(fill(text, new).strip())
        if path in ("scope.ofe", "scope.deinstallation", "scope.furniture"):  # tables: find the item
            needles = [split_qty(n)[1].replace(" (OFE)", "") for n in needles]
        if not needles:
            continue
        root = path.split(".")[0]
        if root == "rooms":
            groups = ["room:" + path.split(".")[1]]
        elif root in ("project", "submission"):
            groups = ["cover", "timeline", "scope"]
        elif root == "timeline":
            groups = ["timeline", "cover", "scope"]  # dates feed the cover and deliverables
            if path.endswith(".date"):
                # the line on the page reads "<date>: <title>"
                needles = [fill(val, new).strip()]
        else:
            groups = [root]
        for g in groups:
            out.setdefault(g, []).extend(n for n in needles if n)
    return out
