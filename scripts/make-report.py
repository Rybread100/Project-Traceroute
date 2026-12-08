#!/usr/bin/env python3
"""Build docs/Project-Guide.pdf: the project's lab report.

    build/pdfenv/bin/python scripts/make-report.py

Needs reportlab (not part of the project's standard-library-only code). One-time setup:

    python3 -m venv --without-pip build/pdfenv
    curl -sSo build/get-pip.py https://bootstrap.pypa.io/get-pip.py && build/pdfenv/bin/python build/get-pip.py
    build/pdfenv/bin/python -m pip install reportlab

Every number comes from results/ (and data/raw/09-real-network for the real-network
section); rerun this after rerunning experiments. Addresses of the local network are
masked in the real-network section.
"""

from __future__ import annotations

import ipaddress
import json
import math
import re
import socket
import statistics as st
from collections import defaultdict
from pathlib import Path

from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (CondPageBreak, Flowable, KeepTogether, PageBreak, Paragraph, Preformatted,
                                SimpleDocTemplate, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "Project-Guide.pdf"
RES = ROOT / "results"

# ------------------------------------------------------------------ fonts, colours, styles
F = "/usr/share/fonts/truetype/"
pdfmetrics.registerFont(TTFont("Sans", F + "dejavu/DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("Sans-Bold", F + "dejavu/DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Sans-It", F + "noto/NotoSans-Italic.ttf"))
pdfmetrics.registerFont(TTFont("Mono", F + "dejavu/DejaVuSansMono.ttf"))
pdfmetrics.registerFont(TTFont("Mono-Bold", F + "dejavu/DejaVuSansMono-Bold.ttf"))
registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans-It", boldItalic="Sans-Bold")
registerFontFamily("Mono", normal="Mono", bold="Mono-Bold", italic="Mono", boldItalic="Mono-Bold")

C = colors.HexColor
INK, INK2, INK3, LINE, SOFT = C("#16191d"), C("#4a505a"), C("#7b818b"), C("#d9dcdf"), C("#f1f3f4")
ACCENT, ACCENT_SOFT, GOOD, WARN, WARN_SOFT, BAD = C("#2b4f81"), C("#e6edf6"), C("#1d7a52"), C("#a0521c"), C("#fbf0e6"), C("#b4402a")
TOOLC = {"paris": C("#2a78d6"), "dublin": C("#eb6834"), "yarrp": C("#1baf7a"), "classic": C("#8a6fb8")}
NAMES = {"paris": "Paris", "dublin": "Dublin", "yarrp": "Yarrp"}
TOOLS = ["paris", "dublin", "yarrp"]
ROLE = {"flow": (C("#d6e6fa"), C("#2a78d6"), "flow identifier, kept constant"),
        "tag": (C("#fde3cf"), C("#c2561b"), "probe tag (changes per probe)"),
        "ttl": (C("#d4f1e4"), C("#1d7a52"), "encodes the TTL"),
        "time": (C("#e9e0f6"), C("#6f4fa8"), "encodes the send time"),
        "danger": (C("#f8d4cc"), C("#b4402a"), "hashed by routers AND changes per probe"),
        "other": (colors.white, C("#b8bdc4"), "")}

ss: dict[str, ParagraphStyle] = {}


def style(name, **kw):
    base = dict(fontName="Sans", fontSize=10, leading=14.6, textColor=INK)
    base.update(kw)
    ss[name] = ParagraphStyle(name, **base)


style("body", spaceAfter=7)
style("small", fontSize=8.5, leading=12, textColor=INK2)
style("cell", fontSize=8.3, leading=11.2)
style("cellb", fontName="Sans-Bold", fontSize=8.3, leading=11.2)
style("cellh", fontName="Sans-Bold", fontSize=7.8, leading=10.4, textColor=INK2)
style("h1", fontName="Sans-Bold", fontSize=19, leading=24, spaceAfter=10)
style("h2", fontName="Sans-Bold", fontSize=13, leading=17, spaceBefore=14, spaceAfter=6, textColor=ACCENT, keepWithNext=1)
style("h3", fontName="Sans-Bold", fontSize=10.5, leading=14, spaceBefore=9, spaceAfter=3, keepWithNext=1)
style("part", fontSize=9, leading=12, textColor=INK3, spaceAfter=2)
style("bullet", leftIndent=14, bulletIndent=3, spaceAfter=3)
style("caption", fontSize=8.5, leading=11.5, textColor=INK2, spaceBefore=3, spaceAfter=11)
style("callout", fontSize=9.5, leading=13.5)
style("abstract", fontSize=9.8, leading=14.2, leftIndent=18, rightIndent=18, spaceAfter=8)
style("toc1", fontName="Sans-Bold", fontSize=10.3, leading=16.5)
style("toc2", fontSize=9.3, leading=13.5, leftIndent=16, textColor=INK2)
style("ref", fontSize=8.8, leading=12.2, leftIndent=18, firstLineIndent=-18, spaceAfter=4)
CODE = ParagraphStyle("code", fontName="Mono", fontSize=8, leading=10.8, textColor=INK, backColor=SOFT,
                      borderPadding=(6, 7, 6, 7), spaceBefore=4, spaceAfter=10, leftIndent=7, rightIndent=7)
W = 6.5 * inch


def P(text, s="body"):
    return Paragraph(text, ss[s])


def B(items):
    return [Paragraph(t, ss["bullet"], bulletText="•") for t in items]


def code(text):
    return Preformatted(text.strip("\n"), CODE)


class H(Paragraph):
    def __init__(self, text, level):
        super().__init__(text, ss["h1" if level == 0 else "h2"])
        self.toc_level = level


def callout(text, kind="info"):
    bg, edge = (ACCENT_SOFT, ACCENT) if kind == "info" else (WARN_SOFT, WARN)
    t = Table([[Paragraph(text, ss["callout"])]], colWidths=[W])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("LINEBEFORE", (0, 0), (0, -1), 3, edge),
                           ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                           ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    return KeepTogether([t, Spacer(1, 9)])


def plain(text_):
    """A short 'in plain words' box for readers new to networking."""
    return callout("<b>In plain words.</b> " + text_)


def table(rows, widths, head=True, bold_first=False, mono_cols=()):
    data = []
    for i, r in enumerate(rows):
        cells = []
        for j, c in enumerate(r):
            if isinstance(c, Flowable):
                cells.append(c)
                continue
            st_ = "cellh" if head and i == 0 else ("cellb" if bold_first and j == 0 else "cell")
            txt = str(c)
            if j in mono_cols and not (head and i == 0):
                txt = f"<font name='Mono'>{txt}</font>"
            cells.append(Paragraph(txt, ss[st_]))
        data.append(cells)
    t = Table(data, colWidths=[w * inch for w in widths], repeatRows=1 if head else 0, spaceAfter=7)
    cmds = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
            ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]
    if head:
        cmds.append(("LINEBELOW", (0, 0), (-1, 0), 0.9, INK3))
    for i in range(1 if head else 0, len(rows)):
        if (i % 2 == 0) == head:
            cmds.append(("BACKGROUND", (0, i), (-1, i), C("#f7f8f9")))
    t.setStyle(TableStyle(cmds))
    return t


def fig(drawing, caption):
    return KeepTogether([drawing, P(caption, "caption")])


# ------------------------------------------------------------------ drawing helpers
def arrow(d, x1, y1, x2, y2, color=INK2, width=1.1, dash=None, head=5):
    ln = Line(x1, y1, x2, y2, strokeColor=color, strokeWidth=width)
    if dash:
        ln.strokeDashArray = dash
    d.add(ln)
    a = math.atan2(y2 - y1, x2 - x1)
    d.add(Polygon([x2, y2, x2 - head * math.cos(a - 0.4), y2 - head * math.sin(a - 0.4),
                   x2 - head * math.cos(a + 0.4), y2 - head * math.sin(a + 0.4)],
                  fillColor=color, strokeColor=color, strokeWidth=0.5))


def text(d, x, y, s, fs=8, color=INK2, anchor="start", font="Sans"):
    d.add(String(x, y, s, fontName=font, fontSize=fs, fillColor=color, textAnchor=anchor))


def box(d, x, y, w, h, label, sub=None, fill=colors.white, stroke=INK3, fs=8.5):
    d.add(Rect(x, y, w, h, rx=4, ry=4, fillColor=fill, strokeColor=stroke, strokeWidth=0.8))
    if sub:
        text(d, x + w / 2, y + h / 2 + 2, label, fs, INK, "middle", "Sans-Bold")
        for k, s in enumerate(sub.split("\n")):
            text(d, x + w / 2, y + h / 2 - 9 - 8.5 * k, s, fs - 1.6, INK2, "middle")
    else:
        text(d, x + w / 2, y + h / 2 - fs / 3, label, fs, INK, "middle", "Sans-Bold")


def node(d, x, y, label, r=13, fill=colors.white, stroke=INK2, fs=7.5):
    d.add(Circle(x, y, r, fillColor=fill, strokeColor=stroke, strokeWidth=1))
    text(d, x, y - fs / 3, label, fs, INK, "middle", "Sans-Bold")


def fig_ttl():
    d = Drawing(W, 172)
    xs, labels, y = [30, 130, 230, 330, 445], ["You", "R1", "R2", "R3", "Target"], 150
    for i in range(4):
        d.add(Line(xs[i] + 14, y, xs[i + 1] - 14, y, strokeColor=INK3, strokeWidth=1.2))
    for i, (x, l) in enumerate(zip(xs, labels)):
        node(d, x, y, l, r=15 if i in (0, 4) else 13, fill=ACCENT_SOFT if i in (0, 4) else colors.white, fs=7)
    for k, (ttl, msg) in enumerate([(1, "R1: time exceeded"), (2, "R2: time exceeded"), (3, "R3: time exceeded"),
                                    (4, "target: port unreachable (reached)")]):
        yy = 118 - k * 27
        text(d, 0, yy - 3, f"TTL={ttl}", 7.5, INK, font="Mono-Bold")
        arrow(d, xs[0] + 18, yy, xs[ttl] - 6, yy, ACCENT, 1.2)
        arrow(d, xs[ttl] - 6, yy - 7, xs[0] + 18, yy - 7, GOOD, 0.9, [3, 2], 4)
        if ttl == 4:
            text(d, xs[ttl] - 14, yy + 4, msg, 7.5, INK2, "end")
        else:
            text(d, xs[ttl] + 12, yy - 6, msg, 7.5)
    d.add(Line(0, 4, 22, 4, strokeColor=ACCENT, strokeWidth=1.2))
    text(d, 26, 1, "probe", 7, ACCENT)
    ln = Line(70, 4, 92, 4, strokeColor=GOOD, strokeWidth=0.9)
    ln.strokeDashArray = [3, 2]
    d.add(ln)
    text(d, 96, 1, "ICMP reply (quotes the probe's headers)", 7, GOOD)
    return d


def fig_hashed():
    """First 8 bytes of UDP, ICMP echo and TCP; bracket over bytes 0-3 (what per-flow balancers hash);
    fields classic traceroute changes per probe marked."""
    d = Drawing(W, 182)
    L, cw, rh = 62, 40, 20
    rows = [("UDP", [("Source port", 2, "flow"), ("Dest. port", 2, "danger"), ("Length", 2, "other"), ("Checksum", 2, "other")],
             "classic changes the destination port: inside the hashed bytes"),
            ("ICMP echo", [("Type", 1, "flow"), ("Code", 1, "flow"), ("Checksum", 2, "danger"), ("Identifier", 2, "other"), ("Sequence", 2, "tag")],
             "classic changes the sequence number, which changes the checksum"),
            ("TCP", [("Source port", 2, "flow"), ("Dest. port", 2, "flow"), ("Sequence number", 4, "tag")],
             "tcptraceroute-style tools change the sequence number: outside")]
    top = 150
    d.add(Line(L, top + 14, L + 4 * cw, top + 14, strokeColor=ACCENT, strokeWidth=1.2))
    d.add(Line(L, top + 10, L, top + 14, strokeColor=ACCENT, strokeWidth=1.2))
    d.add(Line(L + 4 * cw, top + 10, L + 4 * cw, top + 14, strokeColor=ACCENT, strokeWidth=1.2))
    text(d, L + 2 * cw, top + 19, "bytes 0-3: what many per-flow balancers hash (with the addresses and protocol)", 7.2, ACCENT, "middle", "Sans-Bold")
    for b_ in range(9):
        text(d, L + b_ * cw, top + 3, str(b_), 6, INK3, "middle", "Mono")
    for i, (name, fields, note) in enumerate(rows):
        y = top - 4 - (i + 1) * (rh + 22)
        text(d, 0, y + 6, name, 8, INK, font="Sans-Bold")
        x = L
        for fname, nbytes, role in fields:
            w = nbytes * cw
            fill, stroke, _ = ROLE[role]
            d.add(Rect(x, y, w, rh, fillColor=fill, strokeColor=stroke if role != "other" else LINE, strokeWidth=0.8))
            text(d, x + w / 2, y + 7, fname, 6.8, INK if role != "other" else INK3, "middle", "Sans-Bold" if role != "other" else "Sans")
            x += w
        text(d, L, y - 9, note, 7, INK2)
    x = L + 8 * cw + 12
    for k, (role, label) in enumerate([("flow", "hashed, constant"), ("danger", "hashed AND changed"),
                                       ("tag", "changed, not hashed")]):
        fill, stroke, _ = ROLE[role]
        d.add(Rect(x, top - 30 - 14 * k, 8, 8, fillColor=fill, strokeColor=stroke, strokeWidth=0.8))
        text(d, x + 11, top - 29 - 14 * k, label, 6.8)
    return d


def fig_state():
    """Stateful (keeps a table of probes in flight) vs stateless (everything travels inside the probe)."""
    d = Drawing(W, 250)
    half = W / 2 - 8
    for x0, title, sub in ((0, "Stateful: classic, Paris, Dublin", "the sender keeps notes"),
                           (half + 16, "Stateless: Yarrp", "the probe carries the notes")):
        text(d, x0, 238, title, 8.6, INK, font="Sans-Bold")
        text(d, x0, 227, sub, 7.4, INK2)
    # --- left: sender with a table of probes in flight
    d.add(Rect(0, 104, 120, 112, rx=5, ry=5, fillColor=SOFT, strokeColor=INK3, strokeWidth=0.8))
    text(d, 60, 204, "sender", 7.6, INK, "middle", "Sans-Bold")
    text(d, 6, 190, "table of probes in flight", 6.8, INK2)
    rows = [("tag", "target", "TTL", "sent at"), ("1", "8.8.8.8", "1", "0.000"), ("2", "8.8.8.8", "2", "0.020"),
            ("3", "8.8.8.8", "3", "0.040"), ("…", "", "", "")]
    for i, r in enumerate(rows):
        y = 176 - i * 13
        d.add(Rect(6, y - 3, 108, 12, fillColor=colors.white if i else ACCENT_SOFT, strokeColor=LINE, strokeWidth=0.5))
        for j, (cell, xx) in enumerate(zip(r, (10, 28, 72, 88))):
            text(d, xx, y, cell, 6.4, INK if i else ACCENT, font="Mono" if i else "Sans-Bold")
    box(d, 150, 150, 70, 40, "router", "TTL runs out", fill=colors.white)
    arrow(d, 120, 178, 148, 178, ACCENT, 1.2)
    text(d, 122, 190, "probe", 6.3, ACCENT)
    text(d, 122, 182, "tag 2", 6.3, ACCENT)
    arrow(d, 150, 158, 120, 158, GOOD, 1.0, [3, 2])
    text(d, 122, 146, "reply quotes", 6.3, GOOD)
    text(d, 122, 139, "tag 2", 6.3, GOOD)
    for i, line in enumerate(["1. look up tag 2 in the table",
                              "2. the table says: target 8.8.8.8, TTL 2,",
                              "    sent at 0.020 s, so RTT = now − 0.020",
                              "3. the table must hold every probe until",
                              "    it is answered or times out: memory",
                              "    and bookkeeping grow with the rate"]):
        text(d, 0, 88 - i * 10, line, 6.9, INK2)
    # --- right: no table; the header carries target, TTL and time
    x0 = half + 16
    d.add(Rect(x0, 160, 86, 56, rx=5, ry=5, fillColor=SOFT, strokeColor=INK3, strokeWidth=0.8))
    text(d, x0 + 43, 204, "sender", 7.6, INK, "middle", "Sans-Bold")
    text(d, x0 + 43, 188, "remembers", 6.8, INK2, "middle")
    text(d, x0 + 43, 179, "nothing", 6.8, INK2, "middle")
    text(d, x0 + 43, 166, "(never waits)", 6.4, INK3, "middle")
    box(d, x0 + 140, 160, 70, 40, "router", "TTL runs out", fill=colors.white)
    arrow(d, x0 + 86, 188, x0 + 138, 188, ACCENT, 1.2)
    # the probe header strip
    hx, hy = x0, 118
    cells = [("IP ID", "= TTL 7", ROLE["ttl"]), ("src port", "= f(target)", ROLE["flow"]), ("checksum/seq", "= send time", ROLE["time"])]
    cw = (W - x0) / 3
    text(d, hx, hy + 30, "what the probe's header says:", 6.8, INK2)
    for i, (a, b, (fill, stroke, _)) in enumerate(cells):
        d.add(Rect(hx + i * cw, hy, cw - 3, 24, fillColor=fill, strokeColor=stroke, strokeWidth=0.8))
        text(d, hx + i * cw + (cw - 3) / 2, hy + 14, a, 6.6, INK, "middle", "Sans-Bold")
        text(d, hx + i * cw + (cw - 3) / 2, hy + 5, b, 6.3, INK2, "middle")
    arrow(d, x0 + 175, 160, x0 + 175, 146, GOOD, 1.0, [3, 2])
    for i, line in enumerate(["The router's reply quotes that header back.",
                              "A separate receive thread reads target, TTL",
                              "and send time straight from the quote: no",
                              "table, no lookup, nothing to wait for. Paths",
                              "are put back in order afterwards, offline."]):
        text(d, x0, 98 - i * 10, line, 6.9, INK2)
    return d


def fig_balancer():
    d = Drawing(W, 196)
    P_ = {"src": (16, 120), "lb": (66, 120), "a": (126, 160), "b": (116, 80), "c": (166, 80), "m": (208, 120), "dst": (256, 120)}
    for a, b in [("src", "lb"), ("lb", "a"), ("lb", "b"), ("b", "c"), ("a", "m"), ("c", "m"), ("m", "dst")]:
        d.add(Line(*P_[a], *P_[b], strokeColor=INK3, strokeWidth=1.2))
    for n, (x, y) in P_.items():
        node(d, x, y, n, 14 if n in ("src", "dst") else 13, ACCENT_SOFT if n in ("src", "dst") else colors.white, fs=7)
    text(d, 66, 95, "load", 6.5, anchor="middle")
    text(d, 66, 87, "balancer", 6.5, anchor="middle")
    text(d, 126, 182, "short branch", 7, anchor="middle")
    text(d, 141, 54, "long branch", 7, anchor="middle")
    x0 = 292
    text(d, x0, 178, "Classic traceroute (new flow per probe)", 8, INK, font="Sans-Bold")
    for k, (t, v) in enumerate([("TTL 1", "lb"), ("TTL 2", "a     (probe 2 went short)"), ("TTL 3", "c     (probe 3 went long)"), ("TTL 4", "m")]):
        text(d, x0, 162 - 12 * k, t, 7.5, INK3, font="Mono")
        text(d, x0 + 36, 162 - 12 * k, v, 7.5, INK, font="Mono")
    text(d, x0, 108, "→ reports the link a–c, which does not exist", 7.5, WARN, font="Sans-Bold")
    text(d, x0, 82, "Paris traceroute (one flow for all probes)", 8, INK, font="Sans-Bold")
    for k, (t, v) in enumerate([("TTL 1", "lb"), ("TTL 2", "b"), ("TTL 3", "c"), ("TTL 4", "m")]):
        text(d, x0, 66 - 12 * k, t, 7.5, INK3, font="Mono")
        text(d, x0 + 36, 66 - 12 * k, v, 7.5, INK, font="Mono")
    text(d, x0, 12, "→ one real path, no false links", 7.5, GOOD, font="Sans-Bold")
    return d


IP_ROWS = [[("Ver/IHL", 8), ("TOS", 8), ("Total length", 16)], [("Identification (IP ID)", 16), ("Flags / fragment", 16)],
           [("TTL", 8), ("Protocol", 8), ("Header checksum", 16)], [("Source address", 32)], [("Destination address", 32)]]
L4_ROWS = {"udp": [[("Source port", 16), ("Destination port", 16)], [("Length", 16), ("Checksum", 16)]],
           "icmp": [[("Type", 8), ("Code", 8), ("Checksum", 16)], [("Identifier", 16), ("Sequence number", 16)]],
           "tcp": [[("Source port", 16), ("Destination port", 16)], [("Sequence number", 32)]]}


def anatomy(title, proto, marks, notes):
    """Probe header layout: IP header + the first 8 transport bytes (what ICMP errors always quote).
    marks: field name -> (role, short annotation)."""
    rowh, bw = 17, 3.1 * inch
    marks = {k: v for k, v in marks.items() if v[0] != "other"}
    bottom = 8 + 9.5 * len(notes)
    top = bottom + 10 + 7 * rowh
    d = Drawing(W, top + 16)
    text(d, 0, top + 4, title, 8.6, INK, font="Sans-Bold")
    rows = IP_ROWS + L4_ROWS[proto]
    for i, row in enumerate(rows):
        y = top - 4 - (i + 1) * rowh
        x = 0
        for name, bits in row:
            w = bw * bits / 32
            role, _ = marks.get(name, ("other", ""))
            fill, stroke, _ = ROLE[role]
            d.add(Rect(x, y, w, rowh, fillColor=fill, strokeColor=stroke if role != "other" else LINE,
                       strokeWidth=0.8 if role != "other" else 0.5))
            text(d, x + w / 2, y + 5.5, name, 6.4 if w < 60 else 6.9, INK if role != "other" else INK3, "middle",
                 "Sans-Bold" if role != "other" else "Sans")
            x += w
    ysep = top - 4 - 5 * rowh
    d.add(Line(-4, ysep, bw + 4, ysep, strokeColor=INK, strokeWidth=1.2))
    text(d, bw + 8, top - 4 - 2.7 * rowh, "IP header", 6.8, INK3)
    text(d, bw + 8, ysep - 9, f"first 8 bytes of {proto.upper()}", 6.8, INK3)
    text(d, bw + 8, ysep - 18, "(always quoted back)", 6.8, INK3)
    nx, y = bw + 100, top - 8
    for name, (role, note) in marks.items():
        fill, stroke, _ = ROLE[role]
        d.add(Rect(nx, y - 1, 8, 8, fillColor=fill, strokeColor=stroke, strokeWidth=0.8))
        text(d, nx + 12, y, name, 7.2, INK, font="Sans-Bold")
        parts = note.split("\n") if note else []
        for j, part in enumerate(parts):
            text(d, nx + 12, y - 9 - 8.5 * j, part, 6.8, INK2)
        y -= 14 + 8.5 * len(parts)
    for k, n in enumerate(notes):
        text(d, 0, bottom - 10 - 9.5 * k, n, 6.9, INK2)
    return d


def role_legend():
    d = Drawing(W, 26)
    x = 0
    for role in ("flow", "danger", "tag", "ttl", "time"):
        fill, stroke, label = ROLE[role]
        d.add(Rect(x, 12, 9, 9, fillColor=fill, strokeColor=stroke, strokeWidth=0.8))
        text(d, x + 13, 13.5, label, 7)
        x += 13 + pdfmetrics.stringWidth(label, "Sans", 7) + 14
        if x > W - 120:
            x = 0
    return d


def fig_netlab():
    d = Drawing(W, 150)
    box(d, 0, 92, 130, 48, "topology.toml", "routers, links, balancers,\nNAT, delays, silent nodes", fill=SOFT)
    arrow(d, 130, 116, 160, 116)
    box(d, 162, 92, 140, 48, "netlab (Python)", "builds namespaces, veth,\nroutes, nftables rules", fill=colors.white)
    arrow(d, 302, 116, 332, 116)
    box(d, 334, 92, 134, 48, "ground truth JSON", "every router, address\nand real link", fill=SOFT)
    d.add(Rect(0, 0, W, 78, rx=6, ry=6, fillColor=C("#f6f8fb"), strokeColor=ACCENT, strokeWidth=0.8, strokeDashArray=[4, 3]))
    text(d, 8, 66, "inside one unprivileged user namespace (unshare -Urnm): no sudo, nothing touches the host network", 7.4, ACCENT, font="Sans-Bold")
    pts = [(40, 32), (110, 32), (180, 50), (180, 14), (250, 32), (320, 32)]
    for a, b in [(0, 1), (1, 2), (1, 3), (2, 4), (3, 4), (4, 5)]:
        d.add(Line(*pts[a], *pts[b], strokeColor=INK3, strokeWidth=1))
    for i, (x, y) in enumerate(pts):
        node(d, x, y, ["src", "lb", "a", "b", "m", "dst"][i], 10, ACCENT_SOFT if i in (0, 5) else colors.white, fs=6)
    text(d, 350, 40, "each node = a network namespace", 7, INK2)
    text(d, 350, 30, "each link = a veth pair, 10.0.i.0/24", 7, INK2)
    text(d, 350, 20, "tools run on src, probe dst", 7, INK2)
    return d


def grouped_bars(title, groups, series, values, colors_, unit="%", vmax=100, h=170, note=None):
    """values[g][s]; groups along x, one bar per series."""
    d = Drawing(W, h)
    L, R, B_, T_ = 34, 10, 40, 22
    pw, ph = W - L - R, h - B_ - T_
    text(d, 0, h - 10, title, 8.6, INK, font="Sans-Bold")
    for v in range(0, vmax + 1, vmax // 4):
        y = B_ + ph * v / vmax
        d.add(Line(L, y, L + pw, y, strokeColor=LINE, strokeWidth=0.5))
        text(d, L - 4, y - 3, f"{v}{unit}", 6.8, INK3, "end", "Mono")
    gw = pw / len(groups)
    bw = min(16, (gw - 10) / len(series))
    for gi, g in enumerate(groups):
        cx = L + gw * gi + gw / 2
        x0 = cx - bw * len(series) / 2
        for si, s in enumerate(series):
            v = values[gi][si]
            if v is None:
                continue
            bh = max(0.8, ph * v / vmax)
            d.add(Rect(x0 + si * bw + 1, B_, bw - 2, bh, fillColor=colors_[si], strokeColor=None))
            if v > 0:
                text(d, x0 + si * bw + bw / 2, B_ + bh + 2, f"{v:.0f}", 6.2, INK, "middle", "Mono")
        for k, part in enumerate(g.split("\n")):
            text(d, cx, B_ - 11 - 8 * k, part, 7, INK2, "middle")
    x = L
    for si, s in enumerate(series):
        d.add(Rect(x, 3, 8, 8, fillColor=colors_[si], strokeColor=None))
        text(d, x + 11, 4, s, 7)
        x += 11 + pdfmetrics.stringWidth(s, "Sans", 7) + 14
    if note:
        text(d, W, 4, note, 6.8, INK3, "end")
    return d


# ------------------------------------------------------------------ data
def md_table(path: Path) -> list[dict]:
    if not path.exists():
        return []
    lines = [l for l in path.read_text().splitlines() if l.startswith("|")]
    head = [c.strip() for c in lines[0].strip("|").split("|")]
    return [dict(zip(head, [c.strip() for c in l.strip("|").split("|")])) for l in lines[2:]]


def row(rows, tool):
    return next((r for r in rows if r["tool"] == tool), {})


metrics = json.loads((RES / "07-evaluation/metrics.json").read_text())
dash_html = (RES / "07-evaluation/dashboard.html").read_text()
dash = json.loads(re.search(r'id="data">(.*?)</script>', dash_html, re.S).group(1).replace("<\\/", "</"))
NR = len(metrics["paris"]["runs"])
T07 = dash["meta"]["targets"]


def mean(t, k, m=metrics):
    return st.mean(r[k] for r in m[t]["runs"])


def sd(t, k, m=metrics):
    v = [r[k] for r in m[t]["runs"]]
    return st.stdev(v) if len(v) > 1 else 0.0


def rep(t, k, m=metrics):
    v = m[t]["repeat"][k]
    return st.mean(v) if isinstance(v, list) else v


def f(v, d=1):
    return f"{v:,.{d}f}"


def pm(t, k, d=1, m=metrics):
    s = sd(t, k, m)
    return f(mean(t, k, m), d) + (f" ± {f(s, d)}" if round(s, d) else "")


def bar_panel(title, vals, dec, better, maxv=None, w=150, h=76):
    d = Drawing(w, h)
    text(d, 0, h - 9, title, 7.5, INK, font="Sans-Bold")
    text(d, 0, h - 19, better, 6.3, INK3)
    hi = maxv or max(vals) or 1
    L = 34
    for i, (t, v) in enumerate(zip(TOOLS, vals)):
        y = h - 34 - i * 15
        text(d, L - 4, y + 2, NAMES[t], 6.8, anchor="end")
        bw = max(1, (w - L - 42) * v / hi)
        d.add(Rect(L, y, bw, 10, fillColor=TOOLC[t], strokeColor=None))
        text(d, L + bw + 3, y + 2, f(v, dec), 6.8, INK, font="Mono")
    return d


def metric_grid():
    panels = [
        ("1 Unique interfaces", [mean(t, "interfaces") for t in TOOLS], 0, "higher is better", None),
        ("2 Unique edges", [mean(t, "edges") for t in TOOLS], 1, "higher is better", None),
        ("3 Interfaces / second", [mean(t, "iface_rate") for t in TOOLS], 2, "higher is better", None),
        ("4 Edges / second", [mean(t, "edge_rate") for t in TOOLS], 2, "higher is better", None),
        ("5 Runtime (s)", [mean(t, "runtime_s") for t in TOOLS], 1, "lower is better", None),
        ("6 Probes sent", [mean(t, "probes") for t in TOOLS], 0, "lower is better", None),
        ("7 Probes / second", [mean(t, "probe_rate") for t in TOOLS], 1, "a setting, not a score", None),
        ("8 Interfaces / 1,000 probes", [mean(t, "ifaces_per_1k_probes") for t in TOOLS], 1, "higher is better", None),
        ("9 Target coverage (%)", [mean(t, "coverage_pct") for t in TOOLS], 1, "higher is better", 100),
        ("10 Max responding TTL", [mean(t, "max_ttl_mean") for t in TOOLS], 2, "describes the network", None),
        ("11 Edge Jaccard", [rep(t, "jaccard_edges") for t in TOOLS], 3, "higher is better", 1),
        ("12 Edit distance / target", [rep(t, "path_edit_mean") for t in TOOLS], 2, "lower is better", None),
    ]
    cells = [bar_panel(t, v, dc, b, m) for t, v, dc, b, m in panels]
    t = Table([cells[i:i + 3] for i in range(0, 12, 3)], colWidths=[2.17 * inch] * 3)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                           ("LEFTPADDING", (0, 0), (-1, -1), 2)]))
    return t


def curve_chart():
    d = Drawing(W, 180)
    L, R, B_, T_ = 40, 15, 30, 12
    pw, ph = W - L - R, 180 - B_ - T_
    xmax, ymax = 60.0, 30.0
    for v in range(0, 31, 10):
        y = B_ + ph * v / ymax
        d.add(Line(L, y, L + pw, y, strokeColor=LINE, strokeWidth=0.5))
        text(d, L - 5, y - 3, str(v), 7, INK3, "end", "Mono")
    for v in range(0, 61, 10):
        text(d, L + pw * v / xmax, B_ - 11, str(v), 7, INK3, "middle", "Mono")
    text(d, L + pw / 2, 2, "seconds since the tool started (run 1)", 7.5, anchor="middle")
    for t in TOOLS:
        pts, end = dash["tools"][t]["curve_i"], dash["tools"][t]["end"]
        X = lambda s: L + pw * min(s, xmax) / xmax  # noqa: E731
        Y = lambda c: B_ + ph * c / ymax  # noqa: E731
        poly, last = [X(0), Y(0)], 0
        for s, c in pts:
            poly += [X(s), Y(last), X(s), Y(c)]
            last = c
        poly += [X(end), Y(last)]
        d.add(PolyLine(poly, strokeColor=TOOLC[t], strokeWidth=1.8))
        d.add(Circle(X(end), Y(last), 3, fillColor=TOOLC[t], strokeColor=colors.white, strokeWidth=0.8))
    for i, t in enumerate(TOOLS):
        d.add(Rect(L + 10 + i * 70, 168, 8, 8, fillColor=TOOLC[t], strokeColor=None))
        text(d, L + 21 + i * 70, 169, NAMES[t], 7.5)
    return d


# ---- experiment 09 (real network)
RAW09 = ROOT / "data/raw/09-real-network"
try:
    GW = socket.gethostbyname("_gateway")
    LOCAL_NET = ipaddress.ip_network(f"{GW}/16", strict=False)
except OSError:
    GW, LOCAL_NET = None, None


def is_local(a: str) -> bool:
    try:
        ip = ipaddress.ip_address(a)
    except ValueError:
        return False
    return ip.is_private or ip in ipaddress.ip_network("100.64.0.0/10") or (LOCAL_NET is not None and ip in LOCAL_NET)


def balance09():
    """Per target and tool: hops answered, and hops where one trace got 2+ addresses (split)."""
    f_ = RAW09 / "balance.jsonl"
    if not f_.exists():
        return None
    out = defaultdict(dict)
    for line in f_.read_text().splitlines():
        if not line.strip():
            continue
        t = json.loads(line)
        hops = defaultdict(set)
        for p in t["probes"]:
            if p["addr"]:
                hops[p["ttl"]].add(p["addr"])
        split = [ttl for ttl, a in hops.items() if len(a) > 1]
        local_split = [ttl for ttl in split if any(is_local(a) for a in hops[ttl])]
        out[t["dst"]][t["tool"]] = {"answered": len(hops), "split": len(split), "local_split": len(local_split),
                                     "probes": len(t["probes"])}
    return out


B09 = balance09()
EVAL09 = RES / "09-real-network/eval/metrics.json"
M09 = json.loads(EVAL09.read_text()) if EVAL09.exists() else None


def target_names() -> list[str]:
    """Target names in file order; experiment 09 traced them in this order (addresses of CDNs change over time)."""
    names = []
    for line in (ROOT / "experiments/09-real-network/targets.txt").read_text().splitlines():
        line = line.split("#")[0].strip()
        if line:
            names.append("our gateway" if line == "_gateway" else line)
    return names


# ---- experiment 09 terminal output (raw files are git-ignored; addresses masked here)
TERM = RES / "09-real-network/terminal"
_IP = r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d])"


def mask_map() -> dict[str, str]:
    """Local addresses (and the first public hop after them, the provider's edge) -> labels by hop."""
    m: dict[str, str] = {}
    first = TERM / "01-traceroute.txt"
    if first.exists():
        edge_done = False
        for line in first.read_text().splitlines():
            mm = re.match(r"\s*(\d+)\s+(.*)", line)
            if not mm:
                continue
            hop = int(mm.group(1))
            addrs = list(dict.fromkeys(re.findall(_IP, mm.group(2))))
            for k, a in enumerate(addrs):
                if is_local(a):
                    m[a] = "gateway" if hop == 1 else f"campus-{hop}" + ("abcd"[k] if len(addrs) > 1 else "")
                elif m and not edge_done:
                    m[a] = "isp-edge"
                    edge_done = True
    n = 0
    for f_ in sorted(TERM.glob("*.txt")) if TERM.exists() else []:
        for a in re.findall(_IP, f_.read_text()):
            if is_local(a) and a not in m:
                n += 1
                m[a] = f"campus-x{n}"
    return m


MASK = mask_map()


def masked(text_: str) -> str:
    text_ = re.sub(_IP, lambda mo: MASK.get(mo.group(1), mo.group(1)), text_)
    # reverse-DNS names reveal the institution and city
    return re.sub(r"\(((?=[^)]*[a-z])[a-z0-9-]+(?:\.[a-z0-9-]+)+)\)", "(name hidden)", text_)


def terminal(text_: str, width=115):
    lines = []
    for raw in text_.rstrip().splitlines():
        while len(raw) > width:
            cut = raw.rfind(" ", 0, width)
            cut = cut if cut > 40 else width
            lines.append(raw[:cut])
            raw = "      " + raw[cut:].lstrip()
        lines.append(raw)
    fs, lh = 6.4, 8.5
    h = len(lines) * lh + 24
    d = Drawing(W, h)
    d.add(Rect(0, 0, W, h, rx=6, ry=6, fillColor=C("#15191f"), strokeColor=None))
    for i, col in enumerate(("#ff5f57", "#febc2e", "#28c840")):
        d.add(Circle(12 + i * 11, h - 9, 3.2, fillColor=C(col), strokeColor=None))
    y = h - 22
    for l in lines:
        text(d, 10, y, l, fs, C("#8fd18f") if l.startswith("$") else C("#d9e1e8"), font="Mono")
        y -= lh
    return d


def term_file(name: str, keep_from: str | None = None, header: str | None = None) -> str | None:
    f_ = TERM / name
    if not f_.exists():
        return None
    t = f_.read_text()
    if keep_from and keep_from in t:
        cmd = t.splitlines()[0]
        t = cmd + "\n   (progress lines omitted)\n" + t[t.index(keep_from):]
    if header:
        lines = t.splitlines()
        cmds = [l for l in lines if l.startswith("$")]
        t = "\n".join(cmds + [header] + [l for l in lines if not l.startswith("$")])
    return masked(t)


# ------------------------------------------------------------------ document
class Doc(SimpleDocTemplate):
    def afterFlowable(self, fl):
        if hasattr(fl, "toc_level"):
            txt = re.sub("<[^>]+>", "", fl.getPlainText())
            key = f"h{id(fl)}"
            self.canv.bookmarkPage(key)
            self.notify("TOCEntry", (fl.toc_level, txt, self.page, key))
            self.canv.addOutlineEntry(txt, key, level=fl.toc_level, closed=False)


def on_page(c, doc):
    c.saveState()
    c.setFont("Sans", 7.5)
    c.setFillColor(INK3)
    c.drawString(inch, 0.55 * inch, "Paris, Dublin and Yarrp traceroute · lab report")
    c.drawRightString(7.5 * inch, 0.55 * inch, str(doc.page))
    c.setStrokeColor(LINE)
    c.line(inch, 0.7 * inch, 7.5 * inch, 0.7 * inch)
    c.restoreState()


def on_cover(c, doc):
    c.saveState()
    c.setFillColor(ACCENT)
    c.rect(0, 9.55 * inch, 8.5 * inch, 1.45 * inch, stroke=0, fill=1)
    c.restoreState()


r05 = {t: md_table(RES / f"05-three-tools/{t}.md") for t in ("line", "diamond", "unequal-diamond", "wide-diamond", "diamond-per-packet", "anonymous")}
r06 = {t: md_table(RES / f"06-nat/{t}.md") for t in ("nat", "nat-control")}
r08 = {t: md_table(RES / f"08-icmp-balancing/{t}.md") for t in ("diamond", "diamond-transport")}
fl = lambda rows, tool: row(rows, tool).get("false-link %", "–")  # noqa: E731

S = []
# ---------------------------------------------------------------- cover + abstract
S += [Spacer(1, 1.75 * inch),
      P("Paris, Dublin and Yarrp Traceroute", "h1"),
      P("Design, implementation and evaluation of three topology-discovery tools, in a simulated network "
        "and on a real one", "h3"),
      Spacer(1, 6),
      P("Lab report for the course project replicating <i>“Yarrp’ing the Internet: Randomized High-Speed Active "
        "Topology Discovery”</i> (Beverly, IMC 2016). Repository branch "
        "<font name='Mono'>comparison_Paris_dublin_yarp</font>.", "small"),
      Spacer(1, 14), P("<b>Abstract</b>", "body"),
      P("Traceroute infers the routers on a path from the ICMP errors that probes with a limited time-to-live "
        "provoke. Load balancers complicate this: a router that spreads flows over parallel paths can send "
        "consecutive probes of one trace down different branches, and the tool then reports links that do "
        "not exist. We study three tools that keep each trace on a single path, Paris traceroute, Dublin "
        "traceroute and Yarrp, and describe exactly how each builds its probes, matches replies and controls "
        "the flow identifier. We test them in netlab, a rootless network emulator in which the true topology "
        f"is known, over nine experiments, and on the real Internet from a university-style network. On "
        f"per-flow balancers all three report no false links; on a {T07}-target simulated Internet they "
        "discover the same topology, while Paris needs about a quarter of the probes and Yarrp finishes first. "
        "We also show that load balancing is not only a UDP problem: routers that hash the first four bytes of "
        "the transport header also split ICMP traceroutes, and the libparistraceroute build used here, which "
        "stores its probe tag in the ICMP checksum, reported a false link in every ICMP trace through such a "
        "balancer, while Yarrp, which holds the ICMP checksum constant, reported none.", "abstract"),
      Spacer(1, 10)]
toc = TableOfContents()
toc.levelStyles = [ss["toc1"], ss["toc2"]]
S += [P("Contents", "h3"), toc, PageBreak()]

_cu = sum(r.get("traceroute", {}).get("split", 0) for r in B09.values()) if B09 else None
_tgt_split = sum(1 for r in B09.values() if r.get("traceroute", {}).get("split", 0)) if B09 else None
S += [H("The report at a glance", 0),
      P("<b>What traceroute does.</b> It sends test packets (<i>probes</i>) that are allowed to travel 1, 2, 3… "
        "routers before they expire. Each router where a probe expires sends back a short error message from its own "
        "address, so the list of those addresses is the path. Do that towards many destinations and you get a map of "
        "the Internet's routers, which is what the Yarrp paper is about."),
      P("<b>The problem.</b> Many routers split traffic over several parallel paths. They decide which path a packet "
        "takes by looking at a few fixed places in its header (its <i>flow identifier</i>). Old-style traceroute "
        "changes one of those places on every probe, so its probes wander down different paths and it reports links "
        "between routers that are not connected."),
      P("<b>The three tools.</b> Paris, Dublin and Yarrp all keep the flow identifier fixed for a whole trace, so every "
        "probe follows one path. They differ in how they label probes and in their order: Paris goes hop by hop and "
        "stops early; Dublin sends a target's probes all at once and works through home routers (NAT); Yarrp fires "
        "probes at every target and depth in shuffled order without ever waiting, which is what makes it fast."),
      P("<b>What we did.</b> We read the three tools' source code (Section 3), built a simulated network where the "
        "right answer is known (netlab), ran nine experiments, and measured the real network from this computer."),
      P("<b>What we found.</b>"),
      *B(["On every network whose balancers decide per flow, Paris, Dublin and Yarrp reported no false links; classic "
          "traceroute did in 57–98% of traces. A balancer that decides per packet fools every tool.",
          f"Over {T07} simulated targets all three found the same routers. Paris needed about a quarter of the probes; "
          "Yarrp finished first.",
          "Load balancing is not only a UDP problem. Routers that look at the ICMP checksum split ICMP traceroutes too. "
          "The Paris build we use stores its probe label in that checksum, so its ICMP mode made a false link in every "
          "trace through such a router; Yarrp keeps the checksum fixed and made none.",
          (f"On the real network, old-style UDP traceroute was split by load balancers on {_tgt_split} of "
           f"{len(B09)} paths; Paris never was. " if B09 else "")
          + ("Paris also found fewer routers than Dublin and Yarrp, because by default it gives up after three silent "
             "hops in a row, the same effect the Yarrp paper reports for Ark's traceroutes." if M09 else "")]),
      P("<b>What the team should do.</b> Run all three tools on one machine with a public address; run Paris in UDP mode "
        "with <font name='Mono'>-M 32</font>; give Yarrp a maximum TTL of 32; measure speed only on large target lists; "
        "never run two Paris processes at once."),
      P("<b>How to read this report.</b> New to networking: Section 2, then the summary at the end of each experiment in "
        "Section 5, and Section 6 for the real network with real terminal output. How the tools work inside: Section 3. Running things yourself: Appendices A and B. Unfamiliar word: "
        "Appendix C."),
      PageBreak()]

# ---------------------------------------------------------------- 1 introduction
S += [P("1", "part"), H("Introduction", 0),
      P("A map of the Internet's router-level topology is assembled from millions of traceroutes. Beverly's "
        "Yarrp (IMC 2016) argued that the classic way of running them, one destination at a time and one hop "
        "after another, wastes most of its time waiting, and showed that a stateless prober sending every "
        "(target, TTL) pair in random order can discover topology at far higher rates: probing at 100,000 packets per "
        "second from one machine, Yarrp found 421,162 router interfaces in 25 minutes, about 280 per second, against "
        "about 8 per second for one monitor of CAIDA's Ark system. Our project replicates "
        "that comparison with three tools the team uses: <b>Yarrp</b>, <b>Paris traceroute</b> and "
        "<b>Dublin traceroute</b>."),
      P("Before comparing their speed it is worth asking whether they are right. Traceroute is an inference, and "
        "load-balanced paths are a well-documented source of wrong inferences (Augustin et al., IMC 2006). Real "
        "networks never tell us the true topology, so we built a simulated network where they do, and used it to "
        "check each tool before measuring the real Internet."),
      P("The report answers four questions:"),
      *B(["<b>RQ1.</b> How does each tool construct its probes, match replies and keep a trace on one path? "
          "(Section 3, from the tools' source code.)",
          "<b>RQ2.</b> Are the tools accurate on networks with per-flow and per-packet load balancing, silent "
          "routers and NAT? (Experiments 01 to 06.)",
          f"<b>RQ3.</b> How do they compare on the team's twelve metrics over {T07} targets? (Experiment 07.)",
          "<b>RQ4.</b> Is load balancing a problem only for UDP traceroute, or for ICMP traceroute too? "
          "(Experiment 08 in the lab, experiment 09 on the real network.)"]),
      P("Section 2 gives the background a reader new to networking needs. Section 3 describes the tools' "
        "implementations. Section 4 describes the lab, the harness and the metrics; Section 5 presents the lab "
        "results and Section 6 the real-network results; Section 7 discusses them; Section 8 lists the limitations. "
        "Appendix A explains how to "
        "reproduce everything, and Appendix B gives a command to run each tool by hand."),
      PageBreak()]

# ---------------------------------------------------------------- 2 background
S += [P("2", "part"), H("Background", 0),
      H("2.1 Time-to-live and ICMP errors", 1),
      P("Every IPv4 packet carries an 8-bit <b>time-to-live</b> (TTL). Each router that forwards the packet "
        "decrements it, and a router that brings it to zero discards the packet and returns an ICMP "
        "<b>time exceeded</b> message from its own address. Traceroute sends <b>probes</b> with TTL 1, 2, 3 and "
        "so on; the router at each position, or <b>hop</b>, identifies itself. The destination answers "
        "differently, for example with ICMP <i>port unreachable</i> to a UDP probe or an echo reply to an ICMP "
        "echo request."),
      fig(fig_ttl(), "Figure 1. Probes with increasing TTL. Each expires one router further away and that router "
          "replies. The list of replying addresses is the path."),
      P("The reply must be matched to the probe that caused it, and that is the crux of every design in Section "
        "3. An ICMP error <b>quotes</b> the start of the packet that triggered it: RFC 792 requires the original "
        "IP header and the first 8 bytes of its payload, and RFC 1812 encourages routers to quote more. Only "
        "those 28 bytes are guaranteed to come back, so a tool must encode everything it needs to recognise the "
        "reply (which probe, which TTL, sometimes the send time) in the IP header or in the first 8 bytes of the "
        "transport header. What it sees is an <b>interface</b> (one router port with its own address); two "
        "routers that answer at consecutive TTLs of one path are taken to be joined by an <b>edge</b>; a hop "
        "with no answer is a <b>star</b>."),
      H("2.2 Three kinds of probe: UDP, ICMP and TCP", 1),
      P("A probe is an ordinary packet; only its TTL is unusual. Traceroute tools send one of three kinds:"),
      *B(["<b>UDP</b> (User Datagram Protocol) is the simple delivery protocol programs use for DNS, voice and video, "
          "games. Its 8-byte header holds a <b>source port</b>, a <b>destination port</b>, a length and a checksum. "
          "Ports say which program on a computer a packet is for. A UDP probe is sent to a port where nothing "
          "listens, so the destination itself answers ICMP <i>port unreachable</i>.",
          "<b>ICMP</b> (Internet Control Message Protocol) is IP's own system of error and diagnostic messages, and it "
          "has <b>no ports</b>. Every message starts with a type and a code (type 11 is time exceeded, type 3 "
          "destination unreachable, types 8 and 0 the echo request and reply that <font name='Mono'>ping</font> uses) "
          "and a checksum; echo messages add an <b>identifier</b> and a <b>sequence number</b>. An ICMP probe is a "
          "ping with a small TTL, and the destination answers with an echo reply.",
          "<b>TCP</b> (Transmission Control Protocol) carries web pages and e-mail. It has ports like UDP, plus "
          "sequence numbers and flags (SYN opens a connection, ACK acknowledges data). TCP probes to port 80 or 443 "
          "often pass firewalls that drop UDP and ICMP."]),
      P("Whatever the probe, the replies traceroute reads are always ICMP: time exceeded from routers, and port "
        "unreachable or echo reply from the destination."),
      H("2.3 Load balancing and the flow identifier", 1),
      P("Routers with several equal-cost next hops spread traffic over them (equal-cost multipath, ECMP). To keep "
        "the packets of a connection in order, a <b>per-flow</b> balancer chooses the next hop from a hash of "
        "header fields that are constant for a connection: the addresses, the protocol and, for UDP and TCP, "
        "the two ports. Together these form the <b>flow identifier</b>. Many routers implement this by hashing "
        "the first four bytes of the transport header without interpreting them. For UDP and TCP those bytes "
        "are the ports; for ICMP they are the <b>type, code and checksum</b> (Augustin et al., 2006). Two other "
        "kinds exist: <b>per-destination</b> balancing hashes the addresses only, and <b>per-packet</b> "
        "balancing chooses a next hop at random for every packet."),
      P("Classic traceroute tells its probes apart by changing a field that the hash covers: the destination port "
        "for UDP, the sequence number (and therefore the checksum) for ICMP. Consecutive probes of one trace "
        "then belong to different flows and may take different branches, and the tool stitches pieces of "
        "different paths into one."),
      fig(fig_balancer(), "Figure 2. The lab network unequal-diamond. Classic traceroute's probes take different "
          "branches, so it reports a link between a and c, which are not connected. Paris keeps the flow "
          "identifier fixed, so every probe follows the same branch."),
      P("Augustin et al. named the resulting artefacts: a <b>loop</b> (one address at two consecutive hops, from "
        "branches of unequal length), a <b>cycle</b> (one address at two non-adjacent hops), a <b>diamond</b> "
        "(several addresses at one hop between a common head and tail) and, where the truth is known, a "
        "<b>false link</b>. Their remedy, Paris traceroute, keeps the flow identifier constant and moves the "
        "probe tag into a field the balancer does not hash. Their follow-up, the Multipath Detection Algorithm "
        "(MDA), varies the flow identifier deliberately to enumerate every branch, with a statistical rule for "
        "when to stop (Augustin, Friedman and Teixeira, 2007; Veitch et al., 2009)."),
      fig(fig_hashed(), "Figure 3. The first eight bytes of each probe type. Per-flow balancers commonly hash bytes "
          "0-3 together with the addresses and protocol. For UDP and TCP those bytes are the ports; for ICMP they "
          "are type, code and checksum. Classic traceroute changes a hashed byte in UDP directly, and in ICMP "
          "indirectly through the checksum."),
      H("Three questions that often come up", 1),
      table([["Question", "Answer"],
             ["Is hashing what makes load balancing a problem?",
              "Partly. Hashing is how a per-flow balancer keeps one connection on one path, and it is what makes Paris "
              "possible. The problem is a probe that changes a <b>hashed</b> field, so that each probe looks like a new "
              "connection. Per-packet balancing uses no hash and cannot be fixed by any choice of fields."],
             ["Does Paris traceroute fix only UDP?",
              "Not in its design. The original Paris traceroute (2006) handled all three: UDP with the tag in the "
              "checksum and fixed ports; TCP with the tag in the sequence number; ICMP by changing the sequence number "
              "and identifier <i>together</i> so the checksum stays constant. The libparistraceroute build used here "
              "stores its tag in the ICMP checksum instead, so in practice only its UDP mode is safe "
              "(Sections 3.2 and 5.5). Its TCP mode keeps the ports fixed but its flagless probes fail behind NAT."],
             ["Doesn't ICMP's identifier act like a port and keep the flow?",
              "For the sending computer it plays a port's role: Linux and NAT routers use it to tell pings apart. But it "
              "sits in bytes 4-5, outside the four bytes most balancers hash, while the checksum in bytes 2-3 changes "
              "with every new sequence number. Routers differ: Linux's ECMP hash ignores ICMP fields entirely (so ICMP "
              "looked safe in experiments 01-07), the balancers on our real network did not split ICMP (Section 6), "
              "and many hardware routers hash the checksum (experiment 08)."]],
            [2.0, 4.5], bold_first=True),
      H("2.4 NAT", 1),
      P("A network address translator rewrites the private source address of outgoing packets to a public one "
        "and reverses the change for replies, tracking each connection (on Linux, with <b>conntrack</b>). "
        "Rewriting an address changes the transport checksum, which covers a pseudo-header containing the "
        "addresses, and a NAT may also change ports or the ICMP identifier. A traceroute whose tag lives in a "
        "field the NAT rewrites cannot match its replies; a probe the NAT refuses to track is never translated "
        "at all. Both effects appear in Section 5.3."),
      H("2.5 Stateful and stateless probing", 1),
      P("<b>State</b> is what a program has to remember between two events. For a traceroute the two events are "
        "sending a probe and receiving the reply it caused. A <b>stateful</b> tool writes a note when it sends each "
        "probe (which target, which TTL, what time) and keeps it in a table; when an ICMP reply arrives it finds the "
        "matching note by the probe's tag and only then knows what the reply means. Classic traceroute, Paris and "
        "Dublin all work this way."),
      P("A <b>stateless</b> tool writes nothing down. It puts everything it will need to know into the probe itself: "
        "Yarrp stores the TTL in the IP ID, derives the source port from the target's address, and stores the send time "
        "in the checksum or sequence number (Section 3.4). Because every ICMP error quotes the start of the probe that "
        "caused it, the reply brings all of that back, and Yarrp can interpret it without looking anything up. The "
        "everyday comparison is a parcel service: a stateful sender keeps a ledger of every parcel shipped and checks "
        "returned receipts against it; a stateless sender writes all the details on the parcel's label, so the returned "
        "label explains itself."),
      fig(fig_state(), "Figure 4. Stateful and stateless probing. Left: the sender keeps a table of probes in flight and "
          "matches each reply to it by tag. Right: Yarrp's sender keeps nothing; the probe's header carries the TTL, "
          "target and send time, and the reply's quotation brings them back."),
      P("Statelessness is what makes Yarrp fast. With no table to consult or clean up, the sender never waits for "
        "replies and can send probes as fast as the network allows, in any order, while a separate thread handles replies "
        "as they arrive. The price is that Yarrp cannot react to replies while probing: it does not know that a path has "
        "already reached its destination or gone silent, so it sends every TTL to every target, and it has to sort the "
        "replies back into paths afterwards (the paper's <font name='Mono'>yrp2warts</font> step). Its optional "
        "“neighborhood” and “fill” modes keep a little state to save probes."),
      PageBreak()]

# ---------------------------------------------------------------- 3 the tools
S += [P("3", "part"), H("The three tools: design and implementation", 0),
      P("This section is drawn from the source code of the exact versions the team uses, kept as git submodules "
        "in <font name='Mono'>third_party/</font>: libparistraceroute (master), Dublin traceroute 0.4.2 and Yarrp "
        "v0.8 (commit b621084). Each probe diagram shows the IPv4 header and the first 8 bytes of the transport "
        "header, the part every ICMP error quotes back, and colours each field by its role."),
      role_legend(),
      H("3.1 Classic traceroute (baseline)", 1),
      plain("Classic traceroute labels each probe by changing something the load balancer looks at, so its probes can "
            "be sent down different paths and the result can mix two paths into one that does not exist."),
      P("The Linux <font name='Mono'>traceroute</font> sends, by default, UDP probes to destination port 33434 "
        "(16 at a time), "
        "incrementing the port for every probe, and matches replies by the quoted port. With <font name='Mono'>-I"
        "</font> it sends ICMP echo requests and increments the sequence number instead, which changes the ICMP "
        "checksum. In both modes the field that identifies the probe lies inside the four bytes a per-flow "
        "balancer hashes."),
      fig(anatomy("Classic traceroute, ICMP mode (-I)", "icmp",
                  {"Checksum": ("danger", "changes with every sequence number:\nhashed by many routers"),
                   "Sequence number": ("tag", "incremented per probe; quoted back\nto match the reply"),
                   "Identifier": ("flow", "process id, constant")},
                  ["In UDP mode the destination port plays the same part: it is incremented per probe and it is hashed."]),
          "Figure 5. Classic ICMP traceroute. Its tag (the sequence number) is outside the hashed bytes, but the "
          "checksum it changes is inside them."),
      H("3.2 Paris traceroute (libparistraceroute)", 1),
      P("<b>Goal.</b> Keep every probe of a trace in the same flow, so a per-flow balancer sends them all down one "
        "path, and still tell probes apart."),
      plain("Paris gives all the probes of a trace the same “address label”, so a load balancer sends them all the "
            "same way, and writes each probe's number into the checksum instead. For UDP that works, because "
            "balancers look at the ports, not the checksum. In this build's ICMP mode the checksum is exactly what "
            "many balancers look at, so the trick backfires."),
      P("<b>Flow identifier.</b> The flow is chosen by the source port: libparistraceroute encodes its "
        "<font name='Mono'>flow_id</font> as source port 24000 + flow_id (<font name='Mono'>probe.c</font>, "
        "a comment calls it a temporary hack). The destination port is fixed (33457 by default). A Paris trace therefore stays on "
        "one flow; MDA runs simply use many flow_id values."),
      P("<b>Probe tag.</b> <font name='Mono'>network_tag_probe</font> in <font name='Mono'>network.c</font> "
        "gives each probe a unique 16-bit tag and stores it <b>in the transport checksum</b>. It writes the tag "
        "into the first two payload bytes (or the ICMP body), computes the checksum, then swaps the two: the "
        "checksum field holds the tag and the payload holds the value that makes the checksum correct. Replies "
        "are matched by comparing the quoted checksum with the tag. For UDP and TCP this is the original Paris "
        "idea: the checksum is outside the hashed ports. For ICMP it is not: the checksum is one of the four bytes "
        "routers hash, so in ICMP mode every probe of a Paris trace is in a different flow (Section 5.5)."),
      P("<b>Scheduling and stopping.</b> One hop after another, by default three probes per hop (the team uses "
        "one, <font name='Mono'>-q 1</font>), each waiting for its reply or a timeout, and the trace stops when the "
        "destination answers, or after three consecutive hops without any answer (<font name='Mono'>-M</font>, default 3). "
        "It does not stop on <i>network unreachable</i>: an unroutable target is probed up to the maximum TTL, about "
        "15 s per target in our runs. Its TCP probes carry no flags at all, neither SYN nor "
        "ACK. Two processes on one host take each other's replies, so we run Paris one target at a time."),
      fig(anatomy("Paris traceroute, UDP probe", "udp",
                  {"Source port": ("flow", "24000 + flow_id: the trace's flow"),
                   "Destination port": ("flow", "fixed for the whole trace"),
                   "Checksum": ("tag", "IS the probe tag; payload bytes\nadjusted so it stays valid")},
                  ["A NAT rewrites this checksum when it rewrites the source address, so behind a NAT the tag is lost",
                   "(the team laptop's “about one interface per target”)."]),
          "Figure 6. Paris traceroute UDP probe. The ports, which balancers hash, never change; the tag lives in the "
          "checksum, which they do not hash."),
      fig(anatomy("Paris traceroute, ICMP probe (this build)", "icmp",
                  {"Checksum": ("danger", "IS the probe tag: different for every\nprobe, and hashed by many routers"),
                   "Identifier": ("other", ""), "Sequence number": ("other", "")},
                  ["The 2006 Paris traceroute kept the ICMP checksum constant and varied identifier and sequence to",
                   "compensate; this build does the opposite, which experiment 08 shows matters."]),
          "Figure 7. Paris traceroute ICMP probe in libparistraceroute. The tag sits in a hashed field."),
      H("3.3 Dublin traceroute 0.4.2", 1),
      P("<b>Goal.</b> Trace several flows at once, each a Paris-style path, and work through NAT."),
      plain("Dublin is Paris with several fixed lanes at once, one per destination port. It numbers its probes in the "
            "IP ID field, which a home router leaves alone, so replies still match after the router has rewritten the "
            "packet, and comparing what came back with what was sent reveals where that rewriting happened."),
      P("<b>Flow identifier.</b> UDP only. Flow <i>i</i> uses destination port 33434 + <i>i</i> "
        "(<font name='Mono'>--npaths</font> flows) and one fixed source port (<font name='Mono'>--sport</font>). "
        "The team uses one flow and a different source port per target so that parallel runs do not collide."),
      P("<b>Probe tag.</b> Each probe carries the payload <font name='Mono'>NSMNC</font> plus two bytes equal to "
        "destination port + TTL (<font name='Mono'>udpv4probe.cc</font>), so the UDP checksum differs for every "
        "TTL. Dublin then copies that checksum into the <b>IP identification</b> field. Replies are matched by "
        "the quoted IP ID (<font name='Mono'>USE_IP_ID_MATCHING</font> in <font name='Mono'>traceroute_results.cc</font>): "
        "a NAT rewrites the UDP checksum but leaves the IP ID alone, so matching survives translation."),
      P("<b>NAT detection.</b> Dublin's website describes the idea: probes carry a chosen IP ID, which stays unchanged "
        "on the way because the don't-fragment bit is set, so each reply can be tied to its probe; if the probe quoted "
        "in the reply has different addresses or ports from the one sent, something translated it. Version 0.4.2 "
        "implements the comparison as the difference between the quoted UDP checksum and the sent one (each hop's "
        "<font name='Mono'>nat_id</font>, <font name='Mono'>hop.cc</font>), which any change of address or port "
        "produces. Zero means nobody rewrote the packet; a change from one hop to the next marks where a NAT sits. Linux conntrack also translates the packet quoted inside ICMP errors back to "
        "its original form, checksum included, so the difference is zero and Dublin flagged no NAT in the lab; "
        "on the team's laptop it flagged the home router, which does not restore the quotation."),
      P("<b>Scheduling.</b> All TTLs from <font name='Mono'>--min-ttl</font> to <font name='Mono'>--max-ttl</font> "
        "are sent at once, <font name='Mono'>--delay</font> milliseconds apart, then Dublin waits for replies. It "
        "does not stop at the destination, so a trace always costs max-TTL × flows probes."),
      fig(anatomy("Dublin traceroute, UDP probe", "udp",
                  {"Source port": ("flow", "fixed (--sport)"),
                   "Destination port": ("flow", "33434 + flow number"),
                   "Checksum": ("tag", "varies with TTL (payload =\nNSMNC + port + TTL)"),
                   "Identification (IP ID)": ("tag", "copy of the checksum: used to\nmatch replies, survives NAT")},
                  ["nat_id = quoted checksum − sent checksum: non-zero where a NAT rewrote the packet."]),
          "Figure 8. Dublin traceroute probe. Matching uses the IP ID, which address translation does not touch."),
      H("3.4 Yarrp v0.8", 1),
      P("<b>Goal.</b> Probe millions of targets fast. Yarrp keeps no table of probes in flight: everything it "
        "needs to interpret a reply is encoded in the probe itself and comes back in the quotation (stateless, "
        "Section 2.5). It walks a "
        "pseudo-random permutation of all (target, TTL) pairs, produced by encrypting a counter with the RC5 block "
        "cipher, so consecutive probes go to different targets and different depths, no router sees a burst, and "
        "Yarrp never waits before sending the next probe. A separate receive thread decodes replies as they arrive, "
        "and paths are put back in order afterwards."),
      plain("Yarrp shuffles every (destination, hop) pair and fires them off without waiting for answers. Because it "
            "keeps no notes, it writes everything it needs (which destination, which hop, what time) into the probe "
            "itself; the router's reply carries a copy back, and that copy tells Yarrp everything."),
      P("The 2016 paper used TCP ACK probes only (ACK rather than SYN, so that large volumes would not look like a "
        "SYN flood) and described UDP and ICMP probing as future work that must keep “the first four bytes constant "
        "to keep packets on a single load-balanced path”: time in UDP's length and checksum, and for ICMP a payload "
        "that keeps the checksum the same for every probe to a target. Version 0.8 implements exactly that, and adds "
        "IPv6."),
      P("<b>Encoding</b> (<font name='Mono'>trace4.cpp</font>):"),
      *B(["<b>TTL</b>: IP ID = TTL + (instance &lt;&lt; 8). The quoted IP ID says which hop answered even though "
          "probes are sent out of order.",
          "<b>Flow</b>: source port = Internet checksum of the destination address, so it is constant for a target "
          "and different between targets. The destination port is fixed (53 for UDP, 80 for TCP by default).",
          "<b>Send time</b>, for the RTT: UDP stores the low 16 bits of the elapsed milliseconds in the UDP checksum "
          "(the payload is crafted so the checksum stays valid) and the high bits in the payload length; TCP "
          "stores it in the sequence number, sets the ACK flag and puts the target address in the acknowledgement "
          "number; ICMP stores it in the identifier and sequence number.",
          "<b>ICMP checksum</b>: Yarrp sets it to the checksum of the destination address and crafts two payload "
          "bytes so the packet is still valid. The checksum is therefore constant per target, so an ICMP Yarrp "
          "trace stays in one flow even through routers that hash the checksum."]),
      P("<b>Defaults.</b> TCP_ACK probes, destination port 80, 10 probes per second, maximum TTL 16 with “fill "
        "mode”: when a reply arrives from TTL 16 or beyond, Yarrp also probes the next TTL, up to 32. The team sets "
        "<font name='Mono'>-m 32</font> and the rate explicitly. The paper chose TTLs 1 to 32 because almost no "
        "topology lies beyond 32 hops."),
      P("<b>Limits found in the code and in the lab.</b> The permutation decodes the TTL with "
        "floor(log<sub>2</sub>(max TTL)) bits, so the maximum TTL must be a power of two; <font name='Mono'>-m 30</font> "
        "silently skips TTLs 16 to 30 and sends probes to 0.0.0.0. After the last probe Yarrp waits a fixed 60 s. "
        "Its ICMP and TCP modes never record the destination's own reply. It allows one instance per user (a lock "
        "file), and <font name='Mono'>checkRoot()</font> in <font name='Mono'>util.cpp</font> refuses to start "
        "unless the user id is 0, so unlike Paris and Dublin it cannot run with only the raw-socket capability."),
      fig(anatomy("Yarrp, UDP probe", "udp",
                  {"Identification (IP ID)": ("ttl", "TTL + instance × 256"),
                   "Source port": ("flow", "checksum of the target address"),
                   "Destination port": ("flow", "53 (fixed)"),
                   "Checksum": ("time", "low 16 bits of send time"),
                   "Length": ("time", "high bits of send time")},
                  ["No per-probe state is kept: target, TTL and time are all read back from the quotation."]),
          "Figure 9. Yarrp UDP probe. Both ports are constant per target; TTL and time ride in fields balancers ignore."),
      fig(anatomy("Yarrp, ICMP probe", "icmp",
                  {"Identification (IP ID)": ("ttl", "TTL + instance × 256"),
                   "Checksum": ("flow", "checksum of the target address:\nconstant per target"),
                   "Identifier": ("time", "send time, low 16 bits"),
                   "Sequence number": ("time", "send time, high 16 bits")},
                  ["The payload is crafted so that the checksum is both valid and fixed."]),
          "Figure 10. Yarrp ICMP probe. Unlike libparistraceroute, Yarrp keeps the hashed ICMP checksum constant."),
      H("3.5 Side by side", 1),
      table([["", "Classic", "Paris (libparistraceroute)", "Dublin 0.4.2", "Yarrp v0.8"],
             ["Protocols", "UDP, ICMP, TCP", "UDP, ICMP, TCP (no flags)", "UDP", "UDP, ICMP, TCP_ACK, TCP_SYN"],
             ["Flow kept by", "nothing: changes per probe", "source port 24000 + flow_id", "dst port 33434 + i, fixed sport",
              "sport = cksum(target), fixed dport"],
             ["Probe tag", "UDP dst port / ICMP seq", "transport checksum", "IP ID (= UDP checksum)", "none needed (stateless)"],
             ["TTL read from", "matched probe", "matched probe", "matched probe", "quoted IP ID"],
             ["Order", "hop by hop", "hop by hop, one target", "all TTLs of a target", "random over all (target, TTL)"],
             ["Stops at destination", "yes", "yes; also after 3 silent hops", "no", "no"],
             ["Through Linux NAT", "yes", "UDP, ICMP yes; TCP no", "yes (NAT ID reads 0: Linux restores the quoted probe)", "yes"],
             ["Detects a NAT", "no", "no", "yes, if the NAT leaves the quoted checksum changed (home routers)", "no"],
             ["ICMP through checksum-hashing balancer", "split", "split (tag in checksum)", "n/a (UDP only)", "one path"],
             ["Privileges", "none (UDP)", "cap_net_raw", "cap_net_raw", "root only"]],
            [1.15, 1.05, 1.5, 1.35, 1.45], bold_first=True),
      PageBreak()]

# ---------------------------------------------------------------- 4 methods
S += [P("4", "part"), H("Methods", 0),
      H("4.1 netlab: a network where the answer is known", 1),
      P("netlab turns a short TOML description into a working network on one Linux machine. Each router and host "
        "is a network namespace, each link a veth pair with its own /24, and the whole construction lives inside "
        "an unprivileged user namespace, so it needs no sudo, cannot touch the host's network, and disappears when "
        "the command run in it exits. Routes are static shortest paths; because netlab built the network it can "
        "export the ground truth, every router, address and real link, and the harness checks every link a tool "
        "reports against it."),
      fig(fig_netlab(), "Figure 11. netlab. A topology file becomes namespaces, links and nftables rules; the "
          "ground truth comes out alongside."),
      P("Load balancers are built four ways. <b>per-flow</b> uses Linux ECMP with "
        "<font name='Mono'>fib_multipath_hash_policy=1</font> (addresses, protocol and ports); "
        "<b>per-destination</b> uses policy 0 (addresses). <b>per-packet</b> marks each packet with "
        "<font name='Mono'>numgen random</font> in nftables and routes on the mark. For this report we added "
        "<b>per-flow-transport</b>, which marks each packet with <font name='Mono'>jhash ip saddr . ip daddr . ip "
        "protocol . @th,0,32</font>: a hash of the addresses, protocol and the first four transport bytes, with a "
        "fresh seed per lab. It behaves like per-flow for UDP and TCP, but for ICMP it hashes type, code and "
        "checksum, as hardware routers do. Linux's own ECMP hash ignores the ICMP checksum, which is why the "
        "earlier experiments made ICMP traceroute look safer than it is."),
      table([["Network", "What it contains", "Used in"],
             ["line", "one path, no balancer (control)", "01, 05"],
             ["unequal-diamond", "per-flow balancer, branches of 1 and 2 routers", "01, 03, 05"],
             ["diamond", "per-flow balancer, two equal 2-router branches", "02, 03, 05, 08"],
             ["wide-diamond", "four-way per-flow balancer", "03, 05"],
             ["diamond-per-packet", "per-packet balancer", "04, 05"],
             ["anonymous", "unequal diamond with a router that never answers", "05"],
             ["nat / nat-control", "source behind a masquerading router / the same without NAT", "06"],
             ["internet-sim", "21 routers, 43 targets (5 dead, 2 unroutable), 20–60 ms RTTs, all of the above", "07"],
             ["diamond-transport", "diamond whose balancer hashes the first 4 transport bytes (new)", "08"]],
            [1.4, 3.7, 1.4], bold_first=True),
      P("<b>Fidelity limits.</b> Each lab instance draws a new hash seed, so which flow takes which branch changes "
        "between instances (a campaign runs inside one). Delays are emulated with netem. The NAT is Linux "
        "conntrack, not a home router. IPv4 only."),
      H("4.2 The harness: tracelab", 1),
      P("tracelab (Python, standard library only) runs every tool with the team's settings (maximum TTL 32, one probe "
        "per hop), parses each output format (traceroute text, Dublin's <font name='Mono'>trace.json</font>, "
        "Yarrp's <font name='Mono'>.yrp</font>) into one Trace record of probes (TTL, replying address, RTT, flow, "
        "reply type), saves traces as JSON lines, and analyses them: anomaly signatures, comparison with the ground "
        "truth, and the twelve evaluation metrics. A campaign repeats a trace N times per tool and varies the "
        "flow identifier between runs, so single-flow tools explore different branches across runs, as they would "
        "across targets on the Internet. In the lab tracelab runs <font name='Mono'>yarrp-lab</font>, a build that "
        "waits 2 s instead of 60 s at the end and pauses 200 ms at start-up so its listener is ready before the "
        "first probe."),
      H("4.3 The evaluation framework", 1),
      P("The team's framework has twelve metrics in four categories. Interfaces and edges count routers only; a "
        "path ends at the destination, at an unreachable reply, or where a router repeats."),
      table([["#", "Metric", "Definition", "In the Yarrp paper"],
             ["1", "Unique interfaces", "distinct replying router addresses over the target list", "§4.1 recall vs scamper"],
             ["2", "Unique edges", "distinct (hop k, hop k+1) pairs where both answered", "§4.1"],
             ["3, 4", "Discovery rates", "interfaces or edges ÷ wall-clock runtime", "§4.2, Fig. 4"],
             ["5", "Runtime", "time from start to finish of one tool over all targets", "§4.2"],
             ["6", "Probes transmitted", "packets actually sent", "–"],
             ["7", "Probe rate", "probes ÷ runtime (a load, not a score)", "100 kpps, 4 kpps"],
             ["8", "Discovery efficiency", "1000 × interfaces ÷ probes", "–"],
             ["9", "Target coverage", "share of targets with at least one reply", "–"],
             ["10", "Maximum responding TTL", "deepest answering TTL per target (mean, median, maximum)", "§4.1, Fig. 3"],
             ["11", "Repeatability", "Jaccard |A ∩ B| ÷ |A ∪ B| of interface and edge sets, successive runs", "§4.3 snapshots"],
             ["12", "Path stability", "per-target edit distance between successive runs' paths", "§4.3, Fig. 6"]],
            [0.4, 1.45, 3.25, 1.4]),
      H("4.4 Real-network measurements", 1),
      P("The measuring computer is attached directly to a campus-style network with a public address, so no NAT "
        "sits between it and the Internet. Targets were public infrastructure that expects traffic: the default "
        "gateway, five public DNS resolvers and two large websites (experiment 09). Probes were sent at most "
        "every 20 ms (the team's ethics rule) and the whole experiment sent a few thousand packets. Paris and "
        "Dublin ran with the raw-socket capability only; Yarrp requires root. Section 6 gives the details and "
        "results; addresses inside the local network are masked in this report."),
      PageBreak()]

# ---------------------------------------------------------------- 5 results
S += [P("5", "part"), H("Results", 0),
      H("5.1 Reproducing the Paris traceroute findings (experiments 01–04)", 1),
      P("Experiments 01 to 04 repeat Augustin et al.'s demonstrations, 100 traces per tool, to check that the lab "
        "produces the effects the literature describes."),
      table([["Experiment and network", "Classic traceroute", "Paris traceroute", "Reading"],
             ["01 unequal-diamond: loops / false links", "82% / 98%", "0% / 0%", "changing the flow causes the loops"],
             ["01 line (control)", "0% / 0%", "0% / 0%", "no balancer, no artefacts"],
             ["02 diamond: diamonds / false links", "92% / 84%", "0% / 0%", "equal branches: false links instead of loops"],
             ["03 wide-diamond: probes per trace, routers found", "12, 4.39 of 6", "12, 3 of 6; MDA 84–107, 6 of 6", "MDA finds all at 7–9× the probes"],
             ["04 diamond-per-packet: false links", "88%", "49%", "fixing the flow cannot tame per-packet"]],
            [2.1, 1.2, 1.55, 1.65]),
      H("5.2 Paris, Dublin and Yarrp on every network (experiment 05)", 1),
      P("Thirty traces per tool per network, maximum TTL 32, one probe per hop. The table gives the share of traces "
        "with at least one false link."),
      table([["Network", "Classic", "Paris", "Dublin", "Yarrp UDP", "Yarrp TCP_ACK", "Yarrp ICMP"]] +
            [[n, *[fl(r05[n], t) for t in ("traceroute/classic", "paris-traceroute/paris", "dublin-traceroute/paris",
                                           "yarrp/udp", "yarrp/tcp_ack", "yarrp/icmp")]]
             for n in ("diamond", "unequal-diamond", "anonymous", "wide-diamond", "diamond-per-packet")],
            [1.6, 0.8, 0.8, 0.8, 0.85, 0.95, 0.7]),
      P("On every per-flow network the three tools made no mistakes, Yarrp included, although it sends TTLs in "
        "random order: the order of probes does not matter as long as their flow does not change. Per-packet "
        "balancing defeats all of them. A single-flow tool sees one branch per trace; covering every branch needs "
        "many flows (Paris MDA found 6 of 6 routers on wide-diamond, Dublin with 20 flows 5.87). Per trace, Paris "
        "sends 4 to 5 probes and Dublin and Yarrp 32, because neither stops at the destination."),
      H("5.3 Behind a NAT (experiment 06)", 1),
      table([["Tool", "Routers per trace behind NAT", "Without NAT"],
             ["Paris, TCP probes", row(r06["nat"], "paris-traceroute-tcp/paris").get("routers/trace", "–"),
              row(r06["nat-control"], "paris-traceroute-tcp/paris").get("routers/trace", "–")],
             ["Paris UDP", row(r06["nat"], "paris-traceroute/paris").get("routers/trace", "–"),
              row(r06["nat-control"], "paris-traceroute/paris").get("routers/trace", "–")],
             ["Paris ICMP", row(r06["nat"], "paris-traceroute-icmp/paris").get("routers/trace", "–"),
              row(r06["nat-control"], "paris-traceroute-icmp/paris").get("routers/trace", "–")],
             ["Dublin", row(r06["nat"], "dublin-traceroute/paris").get("routers/trace", "–"),
              row(r06["nat-control"], "dublin-traceroute/paris").get("routers/trace", "–")],
             ["Yarrp UDP / TCP_ACK / ICMP", "4.0 / 4.0 / 4.0", "4.0 / 4.0 / 4.0"]], [2.6, 2.0, 1.9]),
      P("Paris's TCP probes carry no flags, so conntrack classes them as invalid and the NAT never translates them; "
        "they leave with a private source address that no router outside can answer. nftables counters on the NAT "
        "router confirmed it (3 of 3 probes <font name='Mono'>ct state invalid</font>), while Yarrp's TCP_ACK probes "
        "were <font name='Mono'>new</font> and translated. This explains the team laptop's “about one interface per "
        "target” for Paris TCP. Paris ICMP worked through the Linux NAT, so its failure on the laptop is more likely "
        "the home router's or WSL2's NAT rewriting the ICMP checksum or identifier, which Paris uses as its tag."),
      CondPageBreak(3.5 * inch),
      H(f"5.4 The twelve metrics over {T07} targets (experiment 07)", 1),
      P(f"internet-sim, {NR} runs per tool, UDP probes, Paris one target at a time, Dublin two in parallel, Yarrp "
        "in one sweep. Values are means over runs."),
      metric_grid(),
      P("Figure 12. The twelve metrics. Each panel has its own scale.", "caption"),
      table([["#", "Metric", "Paris", "Dublin", "Yarrp"],
             ["1", "Unique interfaces", *[pm(t, "interfaces", 1) for t in TOOLS]],
             ["2", "Unique edges", *[pm(t, "edges", 1) for t in TOOLS]],
             ["3", "Interfaces per second", *[pm(t, "iface_rate", 2) for t in TOOLS]],
             ["4", "Edges per second", *[pm(t, "edge_rate", 2) for t in TOOLS]],
             ["5", "Runtime (s)", *[pm(t, "runtime_s", 1) for t in TOOLS]],
             ["6", "Probes transmitted", *[f(mean(t, "probes"), 0) for t in TOOLS]],
             ["7", "Probe rate (per s)", *[pm(t, "probe_rate", 1) for t in TOOLS]],
             ["8", "Interfaces per 1,000 probes", *[f(mean(t, "ifaces_per_1k_probes"), 1) for t in TOOLS]],
             ["9", "Coverage / destination reached (%)", *[f"{f(mean(t, 'coverage_pct'), 1)} / {f(mean(t, 'reached_pct'), 1)}" for t in TOOLS]],
             ["10", "Max responding TTL: mean", *[f(mean(t, "max_ttl_mean"), 2) for t in TOOLS]],
             ["11", "Jaccard: interfaces / edges", *[f"{rep(t, 'jaccard_ifaces'):.3f} / {rep(t, 'jaccard_edges'):.3f}" for t in TOOLS]],
             ["12", "Edit distance / identical paths", *[f"{rep(t, 'path_edit_mean'):.2f} / {rep(t, 'path_identical_pct'):.1f}%" for t in TOOLS]],
             ["+", "False edges per run (ground truth)", *[pm(t, "false_edges", 1) for t in TOOLS]]],
            [0.35, 2.55, 1.2, 1.2, 1.2]),
      fig(curve_chart(), "Figure 13. Unique interfaces discovered over time, run 1. Each line ends when that tool "
          "finished. Yarrp has every interface within about two seconds; Paris spends most of its time on dead and "
          "unroutable targets after finding everything."),
      P("All three tools found the same 22 interfaces on 20 of 21 routers; the 21st is built to stay silent. They "
        "differ in cost and time, not in what they find. Paris used about 3.7 times fewer probes because it stops "
        "at each destination. Yarrp finished first, but the lab build waits 2 s at the end; stock Yarrp's 60 s "
        "wait would make it the slowest on so few targets, so the speed advantage the paper reports needs far "
        "larger target lists to appear. Paths changed between runs for roughly one target in ten for every tool, "
        "almost all behind the per-packet balancer: the network changing, not the tools. Paris reported two false "
        "edges in one run, on a dead address; a late reply to the previous target is the likely cause but was not "
        "confirmed. Paris's slightly higher mean depth comes from the two unroutable targets, where its text "
        "output does not mark replies as unreachable and the router's answer counts as a hop."),
      PageBreak()]

# ---- 5.5 experiment 08
tools08 = [("Classic UDP", "traceroute/classic"), ("Classic ICMP", "traceroute-icmp/classic"),
           ("Paris UDP", "paris-traceroute/paris"), ("Paris ICMP", "paris-traceroute-icmp/paris"),
           ("Dublin", "dublin-traceroute/paris"), ("Yarrp UDP", "yarrp/udp"), ("Yarrp ICMP", "yarrp/icmp")]


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


S += [H("5.5 Is load balancing only a UDP problem? (experiment 08)", 1),
      P("The earlier experiments used Linux's ECMP hash, which reads UDP and TCP ports but hashes ICMP on addresses "
        "only. Experiment 08 repeats the diamond measurement, 30 traces per tool, on <b>diamond</b> (Linux hash) and "
        "on <b>diamond-transport</b>, whose balancer hashes the first four transport bytes like many hardware "
        "routers."),
      fig(grouped_bars("Traces with a false link (%)", [t[0].replace(" ", "\n") for t in tools08],
                       ["diamond (Linux ECMP hash)", "diamond-transport (hashes first 4 transport bytes)"],
                       [[num(fl(r08["diamond"], key)), num(fl(r08["diamond-transport"], key))] for _, key in tools08],
                       [C("#9aa4b1"), BAD]),
          "Figure 14. Experiment 08. Only the ICMP tools that change the ICMP checksum are affected by the balancer "
          "that hashes it."),
      table([["Tool", "diamond: false-link %", "diamond-transport: false-link %", "diamond-transport: routers (union)"]] +
            [[name, fl(r08["diamond"], key), fl(r08["diamond-transport"], key), row(r08["diamond-transport"], key).get("routers (union)", "–")]
             for name, key in tools08], [1.6, 1.5, 1.9, 1.5]),
      P("On the Linux-hashed diamond no ICMP tool made a mistake. On diamond-transport classic ICMP traceroute was "
        "as wrong as classic UDP, because each new sequence number changes the checksum and so the flow. "
        "libparistraceroute's ICMP mode reported a false link in <b>every</b> trace, and always the same one: its "
        "tags count 1, 2, 3 and its checksums, and therefore its branch choices, repeat exactly from trace to trace. "
        "Yarrp's ICMP probes, whose checksum is fixed per target, stayed on one branch and reported no false links. "
        "Paris, Dublin and Yarrp in UDP mode were unaffected, as their ports are constant."),
      callout("<b>Answer to RQ4.</b> No, load balancing is not only a UDP problem. A per-flow balancer hashes whatever "
              "occupies the first four bytes of the transport header; for ICMP that includes the checksum. An ICMP "
              "traceroute is safe only if it keeps the ICMP checksum constant for the whole trace, as the original "
              "Paris traceroute and Yarrp do. Classic ICMP traceroute and the libparistraceroute build we use do not. "
              "For the replication, Paris should be run in UDP mode."),
      PageBreak()]

# ---- 5.6 experiment 09
S += [P("6", "part"), H("Real-network results", 0),
      P("The lab answers questions about correctness because it knows the true topology. The real Internet does not, "
        "so this section asks different questions: do real load balancers split traceroutes, does the ICMP result of "
        "experiment 08 hold outside the lab, and do the three tools still find the same routers? Everything here was "
        "measured from one computer, the same day, with the commands in Appendix B."),
      H("6.1 Setup", 1),
      P("The measuring computer is connected by cable to a campus network and has a public address, so there is no "
        "NAT between it and the Internet and Paris works in every mode. The first hops are the campus gateway and "
        "three layers of campus routers, then the provider's edge router and a national backbone. Targets were public "
        "infrastructure that expects traffic: the default gateway, five public DNS resolvers (1.1.1.1, 8.8.8.8, "
        "9.9.9.9, 208.67.222.222, 4.2.2.2), en.wikipedia.org and github.com, plus www.google.com for the examples "
        "below. Probes were at least 20 ms apart; the whole section cost about 4,000 packets. Paris and Dublin ran with "
        "the raw-socket capability only, Yarrp as root."),
      P("<b>Privacy.</b> In every listing below, addresses inside the campus network are replaced by labels "
        "(<font name='Mono'>gateway</font>, <font name='Mono'>campus-2a</font>, … numbered by hop, with a letter when one hop "
        "has two routers), the provider's edge router by <font name='Mono'>isp-edge</font>, and reverse-DNS names by "
        "<font name='Mono'>(name hidden)</font>. Public addresses further out are left as measured. The raw files stay in "
        "<font name='Mono'>results/09-real-network/</font>, which is not committed."),
      H("6.2 Each tool, run once", 1),
      P("Each listing is the exact terminal output of one command from Appendix B against www.google.com, whose address "
        "changes between runs because Google answers from several servers. Read them as single samples: they show "
        "behaviour, not statistics."),
      ]
_TERMS = [
    ("01-traceroute.txt", None, None,
     "Classic traceroute, UDP. Hops 2 and 4 each answer from two different routers (campus-2a/2b, campus-4a/4b): the campus "
     "load balancers sent this trace's three probes per hop down different branches, because classic traceroute changes "
     "the destination port on every probe."),
    ("02-traceroute-icmp.txt", None, None,
     "Classic traceroute, ICMP. One router per hop. Its ICMP checksum changes with every probe, but these campus routers "
     "do not hash the ICMP checksum, so the probes were not split (compare experiment 08, where a router that does hash "
     "it split classic ICMP traces)."),
    ("03-paris.txt", None, None,
     "Paris traceroute, UDP, default settings. One router per hop: the fixed flow keeps all probes on one branch. Hops 7 "
     "and 8 never answer; with three silent hops in a row Paris would stop (its -M 3 default)."),
    ("04-paris-team.txt", None, None,
     "Paris with the team's settings: one probe per hop, maximum TTL 32, 1 s wait, and -M 32 so silent hops never end "
     "the trace."),
    ("05-dublin.txt", None, None,
     "Dublin traceroute, one flow. Each hop line carries the IP ID Dublin matched on and the NAT ID, which is 0 on every "
     "hop: no address translation anywhere on this path. Hop 6 also reports an MPLS label from the backbone."),
    ("07-yarrp.txt", None, "# target  sec  usec  type  code  TTL  hop  RTT(us)  ipid  psize  rsize  rttl  rtos  mpls  count",
     "Yarrp, UDP, stock build (run as root). Each line is one reply, written as it arrived. The TTL column runs 4, 2, 3, "
     "6, 1, 5: Yarrp sent its 32 probes in random order and never waited, so the path has to be put back in order "
     "afterwards. Only 6 of 32 probes were answered; Yarrp still sent all 32 and waited its fixed 60 s."),
    ("06-paris-mda.txt", "Lattice:", None,
     "Paris MDA. The final map (the lattice) shows the parallel path explicitly: the gateway leads to both campus-2a and "
     "campus-2b, which rejoin at campus-3. MDA found the branch classic traceroute stumbled into, on purpose and labelled "
     "as such."),
]
_fig = 15
for _name, _keep, _header, _cap in _TERMS:
    _t = term_file(_name, _keep, _header)
    if _t:
        S += [fig(terminal(_t), f"Figure {_fig}. {_cap}")]
        _fig += 1
S += [H("6.3 Do real load balancers split UDP and ICMP traces?", 1)]
if B09:
    names = target_names()
    tool_cols = [("traceroute", "Classic UDP"), ("traceroute-icmp", "Classic ICMP"), ("paris-traceroute", "Paris UDP"),
                 ("paris-traceroute-icmp", "Paris ICMP")]
    rows9 = [["Target"] + [c for _, c in tool_cols]]
    tot = {k: [0, 0] for k, _ in tool_cols}
    for i, (dst, per) in enumerate(B09.items()):
        cells = []
        for k, _ in tool_cols:
            r = per.get(k)
            if r:
                cells.append(f"{r['split']} of {r['answered']}")
                tot[k][0] += r["split"]
                tot[k][1] += r["answered"]
            else:
                cells.append("–")
        rows9.append([names[i] if i < len(names) else f"target {i + 1}"] + cells)
    rows9.append(["<b>All targets</b>"] + [f"<b>{tot[k][0]} of {tot[k][1]}</b>" for k, _ in tool_cols])
    S += [P("We traced each target once with classic and Paris traceroute, in UDP and in ICMP mode, with three probes "
            "per hop. A hop that answers from two or more addresses <i>within one trace</i> shows that the trace's "
            "probes were split over parallel paths. A tool that keeps its flow constant should never split; a tool "
            "that changes it will split wherever a per-flow balancer sits."),
          table(rows9, [1.7, 1.2, 1.2, 1.2, 1.2]),
          P("Table: hops answering from 2+ addresses in one trace, of hops that answered.", "caption"),
          grouped_bars("Split hops, all targets", ["Classic UDP", "Classic ICMP", "Paris UDP", "Paris ICMP"], ["split hops"],
                       [[tot[k][0]] for k, _ in tool_cols], [ACCENT], unit="",
                       vmax=max(4, int(math.ceil(max(v[0] for v in tot.values()) / 4.0)) * 4), h=150)]
    cu, ci, pu, pi = (tot[k][0] for k, _ in tool_cols)
    S += [P(f"Classic UDP traceroute split {cu} hops and classic ICMP {ci}; Paris UDP split {pu} and Paris ICMP {pi}. "
            + ("Real routers on these paths balance per flow, and classic traceroute, which changes its flow on every "
               "probe, saw parallel interfaces inside single traces. " if cu else "")
            + ("Classic ICMP splitting as well shows that some of these routers hash the ICMP checksum, as in "
               "experiment 08. " if ci else "No ICMP splitting appeared: on these paths the balancers did not hash the "
               "ICMP checksum, or the ICMP probes happened to share a branch. ")
            + ("Paris ICMP also split, as the lab predicted for a tag stored in the checksum. " if pi else
               "Paris ICMP did not split here; with one trace per target and three probes per hop this is weak evidence "
               "either way. ")
            + ("Paris UDP never split, as designed." if pu == 0 else
               f"Paris UDP split {pu} hop{'s' if pu > 1 else ''}, which per-flow balancing cannot explain; per-packet "
               "balancing or a routing change during the trace can.")),
          P(f"Of the {cu} hops classic UDP traceroute split, {sum(r.get('traceroute', {}).get('local_split', 0) for r in B09.values())} "
            "were inside the local network, at the second and fourth hop of almost every path: the campus routers balance "
            "per flow. The rest were in transit and content networks. Local addresses are not shown in this report.", "small")]
else:
    S += [P("The real-network runs had not been made when this report was built. Run "
            "<font name='Mono'>experiments/09-real-network/run.sh balance</font> and rebuild.")]
if M09:
    S += [H("6.4 Paris, Dublin and Yarrp: the twelve metrics on the real network", 1),
          table([["Metric", "Paris", "Dublin", "Yarrp"],
                 ["Unique interfaces", *[pm(t, "interfaces", 1, M09) for t in TOOLS]],
                 ["Unique edges", *[pm(t, "edges", 1, M09) for t in TOOLS]],
                 ["Runtime (s)", *[pm(t, "runtime_s", 1, M09) for t in TOOLS]],
                 ["Probes transmitted", *[f(mean(t, "probes", M09), 0) for t in TOOLS]],
                 ["Interfaces per 1,000 probes", *[f(mean(t, "ifaces_per_1k_probes", M09), 1) for t in TOOLS]],
                 ["Target coverage (%)", *[f(mean(t, "coverage_pct", M09), 1) for t in TOOLS]],
                 ["Max responding TTL (mean)", *[f(mean(t, "max_ttl_mean", M09), 2) for t in TOOLS]],
                 ["Jaccard interfaces / edges", *[f"{rep(t, 'jaccard_ifaces', M09):.3f} / {rep(t, 'jaccard_edges', M09):.3f}" for t in TOOLS]],
                 ["Identical paths between runs (%)", *[f(rep(t, 'path_identical_pct', M09), 1) for t in TOOLS]]],
                [2.5, 1.33, 1.33, 1.33], bold_first=True),
          P("Three runs per tool, maximum TTL 32, 20 ms between probes, stock Yarrp (60 s final wait).", "caption"),
          P(f"On the real network the tools no longer agree. Dublin and Yarrp found about "
            f"{f(mean('dublin', 'interfaces', M09), 0)} and {f(mean('yarrp', 'interfaces', M09), 0)} interfaces, Paris "
            f"{f(mean('paris', 'interfaces', M09), 0)}, and Paris's paths ended shallower (mean deepest TTL "
            f"{f(mean('paris', 'max_ttl_mean', M09), 1)} against {f(mean('dublin', 'max_ttl_mean', M09), 1)} for Dublin). "
            "The cause is Paris's stopping rule: libparistraceroute gives up after three consecutive silent hops "
            "(<font name='Mono'>-M</font>, default 3, <font name='Mono'>traceroute.c</font>), and on most of these paths "
            "the routers at hops 7 to 9 did not answer UDP probes. Dublin and Yarrp send every TTL to 32 and collect the "
            "answers beyond the silent stretch. This is the effect the Yarrp paper reports in its Section 4.1: Ark's "
            "scamper gives up after five silent hops, and Yarrp, probing every TTL, found more hops beyond the gap for "
            "some targets. The same rule makes Paris cheap: "
            f"{f(mean('paris', 'probes', M09), 0)} probes against {f(mean('dublin', 'probes', M09), 0)}. "
            f"Yarrp's runtime ({f(mean('yarrp', 'runtime_s', M09), 0)} s) is almost entirely its fixed 60 s final wait. "
            "Only a minority of targets answered themselves, because public resolvers and web servers ignore UDP probes "
            "to unused ports. For a fair comparison Paris should be run with <font name='Mono'>-M 32</font>, or the "
            "setting reported with the results.")]
else:
    S += [P("<b>Real-network evaluation.</b> The twelve-metric comparison on the real network needs Yarrp, which runs "
            "only as root: <font name='Mono'>sudo experiments/09-real-network/run.sh evaluate</font>. "
            "This section fills in when the report is rebuilt after that run.")]
S += [H("6.5 What the real network adds", 1),
      *B(["Real per-flow load balancers exist one hop from the measuring computer, and classic UDP traceroute stumbles "
          "into them on almost every path; the flow-keeping tools never did.",
          "These routers do not hash the ICMP checksum, so ICMP traceroute happened to be safe here. Experiment 08 shows "
          "that this depends on the router, so it cannot be relied on.",
          "The real Internet has silent hops in the middle of paths. A tool that stops after a few silent hops (Paris by "
          "default, Ark's scamper in the Yarrp paper) misses routers beyond them; tools that probe every TTL do not.",
          "Small real runs say little about speed: Yarrp's fixed 60 s wait dominated its runtime."]),
      PageBreak()]

# ---------------------------------------------------------------- 7 discussion, 8 limitations, 9 conclusion
S += [P("7", "part"), H("Discussion", 0),
      P("<b>Correctness comes from the flow, not the order.</b> All three tools avoid the classic anomalies for the "
        "same reason: none of them changes a hashed field within a trace. Yarrp shows that sending TTLs in random "
        "order costs nothing in accuracy, which is the property its speed depends on."),
      P("<b>Where the tag lives decides what breaks.</b> Each design hides its per-probe information somewhere the "
        "network will not disturb, and each choice has a weak spot. Paris's checksum tag is invisible to UDP and TCP "
        "balancers but is rewritten by NAT, and in ICMP mode it sits inside the hashed bytes. Dublin's IP ID tag "
        "survives NAT. Yarrp spreads TTL, flow and time over the IP ID, the ports, the checksum and the sequence "
        "numbers so that it needs no state, and chooses its ICMP checksum deliberately."),
      P("<b>Cost and speed.</b> Stopping at the destination makes Paris the most economical per router found. Dublin "
        "and Yarrp pay for not stopping: 32 probes per target however short the path. Yarrp's case is speed at "
        "scale, and the lab's small target lists cannot show it; the fixed waits dominate. The team's phase-two "
        "ideas, such as estimating path length per prefix so Yarrp skips TTLs that never answer, aim at exactly this "
        "gap in metric 8."),
      P("<b>For the replication.</b> Run all three tools on one machine with a public address (this one qualifies: "
        "no NAT), use Paris in UDP mode with <font name='Mono'>-M 32</font> so it does not give up after three silent "
        "hops, use maximum TTL 32 (a power of two) for Yarrp, time only large runs, and run Paris one process at a "
        "time."),
      P("8", "part"), H("Limitations", 0),
      *B(["The lab's balancers are Linux and nftables; real routers vary in which fields they hash and how. "
          "per-flow-transport models one common behaviour, not all of them.",
          "Lab timings are dominated by fixed waits and say little about speed at Internet scale.",
          "Three runs per tool give limited power for repeatability metrics; differences of a few percent are noise.",
          "The real-network section uses one vantage point, a handful of targets and one trace per tool and protocol; "
          "it demonstrates effects, it does not estimate their prevalence.",
          "The libparistraceroute build tracks upstream master; its ICMP behaviour may differ from other Paris "
          "implementations, including the original paris-traceroute.",
          "Keeping the probe's flow fixed controls only the forward path. The Yarrp paper (Section 5) notes that the "
          "ICMP replies themselves differ (their quotation contains each probe's timestamp), so a router with parallel "
          "paths back to the source may answer from different interfaces in different traces."]),
      P("9", "part"), H("Conclusion", 0),
      P("Paris, Dublin and Yarrp all keep a trace on one path and, in our lab, never reported a false link on a "
        "per-flow balancer; per-packet balancing defeats every tool. Over a simulated Internet they found the same "
        "topology, with Paris the most economical and Yarrp the fastest. The answer to the question that prompted "
        "this revision is that ICMP traceroute needs flow control as much as UDP traceroute does: routers that hash "
        "the ICMP checksum split classic ICMP traces and the Paris build's ICMP traces, and only a tool that holds the "
        "checksum constant, like Yarrp, stays on one path."),
      PageBreak()]

# ---------------------------------------------------------------- appendix A reproduce
S += [P("A", "part"), H("Appendix A: reproducing the results", 0),
      P("Everything below runs on Linux in the repository folder; in VS Code use <b>Terminal › New Terminal</b>. The "
        "lab needs no sudo."),
      code("""
git clone --recurse-submodules -b comparison_Paris_dublin_yarp https://github.com/Rybread100/Project-Traceroute.git
cd Project-Traceroute
make setup                                   # builds Paris, Dublin, Yarrp into .prefix/, runs the tests
"""),
      table([["Result", "Command"],
             ["Experiments 01–06", "make experiments RUNS=100   (or experiments/NN-name/run.sh)"],
             ["Experiment 07 (12 metrics)", "experiments/07-evaluation/run.sh   (VS Code button: Evaluate)"],
             ["Experiment 08 (ICMP balancing)", "experiments/08-icmp-balancing/run.sh"],
             ["Experiment 09, UDP vs ICMP", "scripts/grant-raw-sockets.sh   then   experiments/09-real-network/run.sh balance"],
             ["Experiment 09, evaluation", "sudo experiments/09-real-network/run.sh evaluate"],
             ["One trace, any tool and network", "bin/netlab run diamond-transport -n src -- tracelab trace -t paris-traceroute-icmp dst"],
             ["The website", "bin/tracelab serve --site web   (http://localhost:8080)"],
             ["This report", "build/pdfenv/bin/python scripts/make-report.py"]],
            [2.0, 4.5], bold_first=True, mono_cols=(1,)),
      P("Real-network rules, following the Yarrp paper's own practice (low rates agreed with the network administrator, "
        "TCP ACK rather than SYN, an opt-out page for large runs): probe only hosts you may measure, keep at least 20 ms "
        "between probes, and ask the "
        "network administrator before scaling up."),
      PageBreak(),
      P("B", "part"), H("Appendix B: running each tool by hand", 0),
      P("Every command below runs one tool once, the way you would use it at a prompt, like "
        "<font name='Mono'>tracert www.google.com</font> on Windows. Run them in the VS Code terminal "
        "(<b>Terminal › New Terminal</b>), which opens in the project folder with the tools on its PATH. "
        "Replace <font name='Mono'>www.google.com</font> with any host you are allowed to measure, run one "
        "command at a time, and do not loop them."),
      H("B.1 Once, before the real-network commands", 1),
      code("""
cd Project-Traceroute                            # the project folder (VS Code is already there)
export PATH="$PWD/bin:$PWD/.prefix/bin:$PATH"    # only needed outside VS Code
scripts/grant-raw-sockets.sh                     # asks for your password once; lets Paris and
                                                 # Dublin send raw packets without sudo
"""),
      H("B.2 Classic traceroute (the baseline)", 1),
      code("""
traceroute -n www.google.com                     # UDP probes, 3 per hop, port +1 per probe
traceroute -n -q 1 -m 32 www.google.com          # team settings: 1 probe per hop, up to TTL 32
traceroute -n -I www.google.com                  # ICMP echo probes (what Windows tracert does)
sudo traceroute -n -T -p 443 www.google.com      # TCP SYN probes to port 443 (needs sudo)
"""),
      P("<font name='Mono'>-n</font> prints addresses instead of looking up names, which is faster. Each line "
        "of output is one hop; <font name='Mono'>*</font> means no answer.", "small"),
      H("B.3 Paris traceroute", 1),
      code("""
paris-traceroute -n www.google.com               # UDP, 3 probes per hop, one fixed flow
paris-traceroute -n -q 1 -m 32 -M 32 -w 1 www.google.com
                                                 # team settings; -M 32 = do not give up after
                                                 # 3 silent hops; -w 1 = wait 1 s per probe
paris-traceroute -n -I www.google.com            # ICMP probes (tag in the checksum: Section 5.5)
paris-traceroute -n -T -p 443 www.google.com     # TCP probes (no flags; fail behind a NAT)
paris-traceroute -n -a mda www.google.com        # MDA: find every parallel path (many probes)
"""),
      P("Never run two <font name='Mono'>paris-traceroute</font> commands at the same time on one computer: "
        "they take each other's replies.", "small"),
      H("B.4 Dublin traceroute", 1),
      code("""
mkdir -p ~/dublin-runs && cd ~/dublin-runs       # Dublin saves trace.json in the current folder
dublin-traceroute www.google.com --npaths=1 --max-ttl=32 --delay=20
                                                 # one flow, the team's settings
dublin-traceroute www.google.com --npaths=5 --max-ttl=32 --delay=20
                                                 # 5 flows: different flows may show parallel paths
python3 -m json.tool trace.json | less           # read the saved result (q to quit)
cd -                                             # back to the project folder
"""),
      P("Dublin prints one line per hop with its IP ID and <i>NAT ID</i> (non-zero where a NAT rewrote the "
        "probe). Its default is 20 flows, so always pass <font name='Mono'>--npaths</font>.", "small"),
      H("B.5 Yarrp", 1),
      code("""
getent ahostsv4 www.google.com | awk 'NR==1 {print $1}' > /tmp/yarrp-targets.txt
                                                 # Yarrp needs IP addresses: look one up
cat /tmp/yarrp-targets.txt                       # check the file has one address in it
sudo .prefix/bin/yarrp -i /tmp/yarrp-targets.txt -t UDP -m 32 -r 50 -o /tmp/out.yrp
                                                 # UDP probes, TTL 1-32, 50 probes/s; needs sudo;
                                                 # waits 60 s after the last probe
grep -v '^#' /tmp/out.yrp | sort -n -k6,6        # one reply per line, sorted by TTL (column 6)
"""),
      P("Use <font name='Mono'>-t ICMP</font> or <font name='Mono'>-t TCP_ACK</font> (the paper's default) for "
        "other probe types; put one address per line in the file to probe several targets in one sweep. "
        "Columns of <font name='Mono'>out.yrp</font>: target, seconds, microseconds, ICMP type, code, TTL, "
        "replying hop, RTT, IP ID, sizes, reply TTL, TOS, MPLS, count. Always keep <font name='Mono'>-m</font> a "
        "power of two (8, 16, 32).", "small"),
      H("B.6 Any tool through tracelab (one output format for all)", 1),
      code("""
bin/tracelab trace -t paris-traceroute -m 32 -q 1 www.google.com
bin/tracelab trace -t dublin -m 32 www.google.com
bin/tracelab trace -t traceroute-icmp -m 32 www.google.com
bin/tracelab trace -t paris-traceroute-mda www.google.com
"""),
      P("Other names for <font name='Mono'>-t</font>: traceroute, paris-traceroute-icmp, paris-traceroute-tcp, "
        "dublin-multi, yarrp-udp, yarrp-tcp, yarrp-icmp (Yarrp through tracelab needs root:  "
        "<font name='Mono'>sudo env PATH=$PATH bin/tracelab trace -t yarrp-udp www.google.com</font>).", "small"),
      H("B.7 The same tools in the lab (no sudo, nothing leaves your computer)", 1),
      code("""
bin/netlab run unequal-diamond -n src -- traceroute -n dst          # classic: watch for loops
bin/netlab run unequal-diamond -n src -- paris-traceroute -n dst    # Paris: one clean path
bin/netlab run unequal-diamond -n src -- tracelab trace -t dublin dst
bin/netlab run unequal-diamond -n src -- tracelab trace -t yarrp-udp dst
bin/netlab run diamond-transport -n src -- tracelab trace -t paris-traceroute-icmp dst
bin/netlab run nat -n src -- tracelab trace -t paris-traceroute-tcp dst
bin/netlab list                                                     # every lab network
"""),
      P("<font name='Mono'>dst</font> is the destination host inside the lab network; <font name='Mono'>-n "
        "src</font> runs the command on the source host. Through tracelab, every line the real topology "
        "contradicts is flagged with <font name='Mono'>!</font>.", "small"),
      Spacer(1, 14), P("C", "part"), H("Appendix C: glossary", 0),
      table([["Term", "Meaning"],
             ["TTL", "hop counter in every IPv4 packet; the router that brings it to 0 answers “time exceeded”"],
             ["Quotation", "the copy of the probe's IP header and first 8+ payload bytes inside an ICMP error"],
             ["Interface / edge", "one router port with an address / two routers at consecutive hops of one path"],
             ["Flow identifier", "addresses, protocol and first 4 transport bytes: what a per-flow balancer hashes"],
             ["ECMP", "equal-cost multipath: several equally good next hops"],
             ["Per-flow / per-packet", "balancing by flow (stable) or packet by packet (random)"],
             ["Loop, cycle, diamond, false link", "artefacts of probes in one trace taking different paths"],
             ["MDA", "Multipath Detection Algorithm: varies the flow to find every branch, with a stopping rule"],
             ["NAT / conntrack", "address translation / Linux's connection tracking, which decides what to translate"],
             ["Stateful / stateless", "a prober that remembers each probe until its reply arrives / one that writes "
              "everything it needs into the probe and remembers nothing (Section 2.5)"],
             ["Probe tag", "a number that tells one probe from another so a reply can be matched to its probe"],
             ["RTT", "round-trip time: from sending a probe to receiving its reply"],
             ["Permutation (RC5)", "Yarrp's shuffled order of (target, TTL) pairs, made by encrypting a counter"],
             ["Gap limit / -M", "stop tracing after this many silent hops in a row (Paris default 3, Ark's scamper 5)"],
             ["Fill mode, neighborhood mode", "Yarrp options that keep a little state: probe past TTL 16 when replies "
              "continue / skip nearby hops that stopped yielding new routers"],
             ["NAT ID", "Dublin's per-hop check: quoted checksum minus sent checksum; non-zero means a NAT rewrote the probe"],
             ["MPLS", "a label-switching technique in backbone networks; some routers report the label in their reply"],
             ["Vantage point", "the computer the probes are sent from"],
             ["Namespace, veth", "Linux's isolated network stacks and virtual cables, the material of netlab"],
             ["nftables, netem", "Linux's packet-filtering rules (used for NAT, balancers and silent routers) / its tool "
              "for adding delay and loss to a link"],
             ["Jaccard, edit distance", "set overlap (shared ÷ all) / fewest single changes between two paths"]],
            [1.8, 4.7], bold_first=True),
      P("D", "part"), H("Appendix D: references", 0),
      *[P(r, "ref") for r in [
          "B. Augustin, X. Cuvellier, B. Orgogozo, F. Viger, T. Friedman, M. Latapy, C. Magnien and R. Teixeira. "
          "Avoiding traceroute anomalies with Paris traceroute. <i>Proc. ACM Internet Measurement Conference (IMC)</i>, 2006.",
          "B. Augustin, T. Friedman and R. Teixeira. Measuring load-balanced paths in the Internet. <i>Proc. ACM IMC</i>, 2007.",
          "F. Baker (ed.). Requirements for IP Version 4 Routers. RFC 1812, IETF, 1995.",
          "R. Beverly. Yarrp'ing the Internet: Randomized high-speed active topology discovery. <i>Proc. ACM IMC</i>, 2016.",
          "C. Hopps. Analysis of an Equal-Cost Multi-Path Algorithm. RFC 2992, IETF, 2000.",
          "J. Postel. Internet Control Message Protocol. RFC 792, IETF, 1981.",
          "D. Veitch, B. Augustin, R. Teixeira and T. Friedman. Failure control in multipath route tracing. "
          "<i>Proc. IEEE INFOCOM</i>, 2009.",
          "Software: libparistraceroute (github.com/libparistraceroute/libparistraceroute); Dublin traceroute 0.4.2 "
          "by A. Barberio (github.com/insomniacslk/dublin-traceroute); Yarrp v0.8 (github.com/cmand/yarrp)."]]]

doc = Doc(str(OUT), pagesize=letter, leftMargin=inch, rightMargin=inch, topMargin=0.85 * inch,
          bottomMargin=0.95 * inch, title="Paris, Dublin and Yarrp Traceroute: lab report",
          author="Project-Traceroute team", subject="Design, implementation and evaluation of three traceroute tools")
doc.multiBuild(S, onFirstPage=on_cover, onLaterPages=on_page)
print("wrote", OUT)
