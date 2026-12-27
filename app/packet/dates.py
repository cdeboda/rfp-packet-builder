"""Finds timeline dates that are out of order or already past. Dates are typed freely, so anything that isn't
clearly a full date ("TBD", "Post-Selection", "August 5") is left alone."""
from __future__ import annotations

import calendar
import re
from datetime import date

from .model import RANGE_KEYS

MONTHS = {n.lower(): i for names in (calendar.month_name, calendar.month_abbr) for i, n in enumerate(names) if n}
MONTHS["sept"] = 9
LEAD = r"^(?:by|post|after|before|on|from|around|about|approx\.?|early|mid|late|the week of|week of|" \
       r"(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?\.?,?)[\s-]+"


def span(text: str) -> tuple[date, date] | None:
    """The first and last day a typed date can mean ('October 2026' is the whole month), or None."""
    t = re.sub(r"\s+", " ", str(text or "").strip().lower())
    t = re.sub(r",?\s+(?:at\s+)?\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?$", "", t)
    while (shorter := re.sub(LEAD, "", t)) != t:
        t = shorter
    try:
        if m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})", t):
            y = int(m[3])
            d = date(y + 2000 if y < 100 else y, int(m[1]), int(m[2]))
        elif m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t):
            d = date(int(m[1]), int(m[2]), int(m[3]))
        elif m := re.fullmatch(r"([a-z]+)\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})", t):
            d = date(int(m[3]), MONTHS[m[1]], int(m[2]))
        elif m := re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)? ([a-z]+)\.?,? (\d{4})", t):
            d = date(int(m[3]), MONTHS[m[2]], int(m[1]))
        elif m := re.fullmatch(r"([a-z]+)\.?,? (\d{4})", t):
            y, mo = int(m[2]), MONTHS[m[1]]
            return date(y, mo, 1), date(y, mo, calendar.monthrange(y, mo)[1])
        else:
            return None
    except (KeyError, ValueError):
        return None
    return d, d


def warnings(phases: list, today: date | None = None) -> list[str]:
    today = today or date.today()
    out, past, latest, install_end = [], [], None, None
    for m in (m for ph in phases for m in ph["milestones"]):
        title = m["title"]
        if m.get("key") in RANGE_KEYS:
            start, end = span(m.get("start")), span(m.get("end"))
            if start and end and end[1] < start[0]:
                out.append(f"{title} ends ({m['end']}) before it starts ({m['start']}).")
                continue  # one message is enough
        else:
            start = end = span(m.get("date"))
        if start and latest and start[1] < latest[1][0]:
            out.append(f"{title} is dated before {latest[0]}, which comes first in the timeline.")
        elif m.get("key") == "handover" and end and install_end and end[1] < install_end[0]:
            out.append(f"{title} is dated before the installation ends.")
        elif start:
            latest = (title, start)
        if m.get("key") == "install":
            install_end = end
        if end and end[1] < today:
            past.append(f"{title} ({m.get('end') if m.get('key') in RANGE_KEYS else m.get('date')})")
    if past:
        out.append(f"{len(past)} timeline date(s) already past: " + ", ".join(past))
    return out
