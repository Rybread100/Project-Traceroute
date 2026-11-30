"""Minimal, dependency-free SVG charts for the evaluation report.

Each function returns a complete standalone SVG document that follows the
reference data-viz palette (categorical slots 1-3, validated all-pairs in light
and dark), has light and dark colors via ``prefers-color-scheme``, a native
tooltip (<title>) on every data mark, recessive grid lines, and direct labels.
The report also has every number as a table, so color is never the only key.
"""

from __future__ import annotations

import textwrap
from html import escape
from math import ceil, floor, log10

# Fixed series order: color follows the tool, never its rank.
SLOTS = ("--series-1", "--series-2", "--series-3")
STYLE = """<style>
svg { --surface: #fcfcfb; --text-1: #0b0b0b; --text-2: #52514e; --grid: #e4e3df; --axis: #a9a8a2;
      --series-1: #2a78d6; --series-2: #eb6834; --series-3: #1baf7a;
      font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
@media (prefers-color-scheme: dark) {
  svg { --surface: #1a1a19; --text-1: #f0efec; --text-2: #c3c2b7; --grid: #33332f; --axis: #6b6a64;
        --series-1: #3987e5; --series-2: #d95926; --series-3: #199e70; }
}
.bg { fill: var(--surface); }
.title { fill: var(--text-1); font-size: 15px; font-weight: 600; }
.sub { fill: var(--text-2); font-size: 12px; }
.lab { fill: var(--text-1); font-size: 12px; }
.val { fill: var(--text-1); font-size: 12px; font-variant-numeric: tabular-nums; }
.tick { fill: var(--text-2); font-size: 11px; font-variant-numeric: tabular-nums; }
.grid { stroke: var(--grid); stroke-width: 1; }
.axis { stroke: var(--axis); stroke-width: 1; }
.hit { fill: transparent; }
.hit:hover + .mark, .mark:hover { opacity: 0.8; }
</style>"""


def _doc(width: int, height: int, body: list[str], label: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(label)}">\n{STYLE}\n'
            f'<rect class="bg" width="{width}" height="{height}" rx="8"/>\n' + "\n".join(body) + "\n</svg>\n")


def _header(title: str, subtitle: str, width: int) -> tuple[list[str], int]:
    """Title and subtitle (wrapped to the width); returns the elements and the extra height used."""
    lines = textwrap.wrap(subtitle, max(40, int((width - 48) / 6.4))) or [""]
    out = [f'<text class="title" x="24" y="30">{escape(title)}</text>']
    out += [f'<text class="sub" x="24" y="{50 + 16 * i}">{escape(line)}</text>' for i, line in enumerate(lines)]
    return out, 16 * (len(lines) - 1)


_STEPS = ((1, 5), (1.5, 3), (2, 4), (2.5, 5), (3, 6), (4, 4), (5, 5), (6, 6), (8, 4), (10, 5))


def _nice_axis(v: float) -> tuple[float, int]:
    """Smallest round axis maximum >= v, and how many equal divisions read well."""
    if v <= 0:
        return 1.0, 5
    mag = 10 ** floor(log10(v))
    for m, div in _STEPS:
        if v <= m * mag + 1e-9:
            return m * mag, div
    return 10 * mag, 5


def _nice_max(v: float) -> float:
    return _nice_axis(v)[0]


def _fmt(v: float) -> str:
    if v == 0:
        return "0"
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    if abs(v) >= 100:
        return f"{v:.0f}"
    if abs(v) >= 10:
        return f"{v:.1f}".rstrip("0").rstrip(".")
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _bar_path(x0: float, y: float, w: float, h: float, r: float = 4) -> str:
    """Horizontal bar anchored square at the baseline, 4px-rounded at the data end."""
    r = min(r, w / 2, h / 2)
    if w <= 0:
        return ""
    x1 = x0 + w
    return (f"M{x0:.1f},{y:.1f} H{x1 - r:.1f} Q{x1:.1f},{y:.1f} {x1:.1f},{y + r:.1f} "
            f"V{y + h - r:.1f} Q{x1:.1f},{y + h:.1f} {x1 - r:.1f},{y + h:.1f} H{x0:.1f} Z")


def bar_panels(title: str, subtitle: str, names: list[str], panels: list[dict], cols: int = 3) -> str:
    """Small multiples: one horizontal bar panel per metric, one bar per tool.

    panels: [{"title", "unit", "values": [v per name], "note": optional str,
              "better": "higher"|"lower"|None}]. Each panel has its own scale
    starting at zero (one metric per panel, never two y-scales on one axis).
    """
    pw, ph, gap = 300, 40 + 30 * len(names) + 26, 18
    label_w = 64
    rows = ceil(len(panels) / cols)
    width = 24 + cols * pw + (cols - 1) * gap + 24
    body, extra = _header(title, subtitle, width)
    height = 76 + extra + rows * (ph + gap) + 6
    for k, panel in enumerate(panels):
        px = 24 + (k % cols) * (pw + gap)
        py = 72 + extra + (k // cols) * (ph + gap)
        vals = [max(0.0, float(v)) for v in panel["values"]]
        top = _nice_max(max(vals) if vals else 1)
        plot_x, plot_w = px + label_w, pw - label_w - 58
        better = {"higher": "  (higher is better)", "lower": "  (lower is better)"}.get(panel.get("better"), "")
        body.append(f'<text class="lab" x="{px}" y="{py + 14}" font-weight="600">{escape(panel["title"])}</text>')
        body.append(f'<text class="tick" x="{px}" y="{py + 30}">{escape(panel.get("unit", ""))}{better}</text>')
        base_y = py + 42
        for frac in (0, 0.5, 1):
            gx = plot_x + frac * plot_w
            body.append(f'<line class="grid" x1="{gx:.1f}" y1="{base_y - 4}" x2="{gx:.1f}" '
                        f'y2="{base_y + 30 * len(names) - 6}"/>')
            body.append(f'<text class="tick" x="{gx:.1f}" y="{base_y + 30 * len(names) + 8}" '
                        f'text-anchor="middle">{_fmt(top * frac)}</text>')
        for i, (name, v) in enumerate(zip(names, vals)):
            y = base_y + i * 30
            w = plot_w * v / top
            tip = f'{name}: {_fmt(v)} {panel.get("unit", "")}'.strip()
            body.append(f'<text class="lab" x="{plot_x - 8}" y="{y + 13}" text-anchor="end">{escape(name)}</text>')
            body.append(f'<rect class="hit" x="{px}" y="{y - 3}" width="{pw - 10}" height="26"><title>{escape(tip)}</title></rect>')
            if w > 0:
                body.append(f'<path class="mark" d="{_bar_path(plot_x, y, w, 18)}" '
                            f'style="fill: var({SLOTS[i % 3]})"><title>{escape(tip)}</title></path>')
            body.append(f'<text class="val" x="{plot_x + w + 6:.1f}" y="{y + 13}">{_fmt(v)}</text>')
        if panel.get("note"):
            body.append(f'<text class="tick" x="{px}" y="{py + ph - 2}">{escape(panel["note"])}</text>')
    return _doc(width, height, body, title)


def step_lines(title: str, subtitle: str, series: dict[str, list[tuple[float, float]]],
               xlabel: str, ylabel: str, width: int = 760, height: int = 400,
               ends: dict[str, float] | None = None) -> str:
    """Cumulative step lines (e.g. discovery over time), direct-labeled at their ends.

    ``ends`` (x per series) extends a line flat to where its run finished, marked
    with a short tick, so a run that keeps going without new results is visible.
    """
    body, extra = _header(title, subtitle, width)
    height += extra
    left, right, top, bottom = 64, 200, 70 + extra, 52
    ends = ends or {}
    series = {name: sorted(pts) + ([(ends[name], sorted(pts)[-1][1])] if name in ends and pts else [])
              for name, pts in series.items()}
    pw, ph = width - left - right, height - top - bottom
    xmax, xdiv = _nice_axis(max((x for pts in series.values() for x, _ in pts), default=1))
    ymax, ydiv = _nice_axis(max((y for pts in series.values() for _, y in pts), default=1))
    sx = lambda x: left + pw * x / xmax  # noqa: E731
    sy = lambda y: top + ph - ph * y / ymax  # noqa: E731
    for i in range(ydiv + 1):
        gy = ymax * i / ydiv
        body.append(f'<line class="grid" x1="{left}" y1="{sy(gy):.1f}" x2="{left + pw}" y2="{sy(gy):.1f}"/>')
        body.append(f'<text class="tick" x="{left - 8}" y="{sy(gy) + 4:.1f}" text-anchor="end">{_fmt(gy)}</text>')
    for i in range(xdiv + 1):
        gx = xmax * i / xdiv
        body.append(f'<text class="tick" x="{sx(gx):.1f}" y="{top + ph + 18}" text-anchor="middle">{_fmt(gx)}</text>')
    body.append(f'<line class="axis" x1="{left}" y1="{top + ph}" x2="{left + pw}" y2="{top + ph}"/>')
    body.append(f'<text class="tick" x="{left + pw / 2}" y="{height - 12}" text-anchor="middle">{escape(xlabel)}</text>')
    body.append(f'<text class="tick" transform="translate(16,{top + ph / 2}) rotate(-90)" '
                f'text-anchor="middle">{escape(ylabel)}</text>')
    labels = []
    for i, (name, pts) in enumerate(series.items()):
        color = f"var({SLOTS[i % 3]})"
        if not pts:
            continue
        d = [f"M{sx(0):.1f},{sy(0):.1f}"]
        prev_y = 0.0
        for x, y in pts:
            d.append(f"H{sx(x):.1f} V{sy(y):.1f}")
            prev_y = y
        body.append(f'<path d="{" ".join(d)}" fill="none" stroke="{color}" stroke-width="2" '
                    f'stroke-linejoin="round"/>')
        step = max(1, len(pts) // 40)  # hover targets: at most ~40 per series
        for x, y in pts[::step] + [pts[-1]]:
            tip = f"{name}: {_fmt(y)} at {_fmt(x)} s"
            body.append(f'<circle class="hit" cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="9"><title>{escape(tip)}</title></circle>')
        lx, ly = pts[-1]
        if name in ends:  # run finished here: a short vertical tick in the series color
            body.append(f'<line x1="{sx(lx):.1f}" y1="{sy(ly) - 7:.1f}" x2="{sx(lx):.1f}" y2="{sy(ly) + 7:.1f}" '
                        f'stroke="{color}" stroke-width="2"><title>{escape(f"{name}: run finished at {_fmt(lx)} s")}</title></line>')
        else:
            body.append(f'<circle cx="{sx(lx):.1f}" cy="{sy(ly):.1f}" r="4" fill="{color}" '
                        f'stroke="var(--surface)" stroke-width="2"><title>{escape(f"{name}: {_fmt(ly)} at {_fmt(lx)} s")}</title></circle>')
        labels.append([sy(ly), name, ly, lx if name in ends else None, color])
    labels.sort()  # legend at the right edge, nudged apart so entries never collide
    for k in range(1, len(labels)):
        labels[k][0] = max(labels[k][0], labels[k - 1][0] + 16)
    for y, name, v, done, color in labels:
        text = f"{name} {_fmt(v)}" + (f", done {_fmt(done)} s" if done is not None else "")
        body.append(f'<rect x="{left + pw + 12}" y="{y - 5:.1f}" width="10" height="10" rx="2" fill="{color}"/>')
        body.append(f'<text class="lab" x="{left + pw + 28}" y="{y + 4:.1f}">{escape(text)}</text>')
    return _doc(width, height, body, title)


def dot_rows(title: str, subtitle: str, rows: dict[str, list[tuple[int, str]]], xlabel: str,
             width: int = 760) -> str:
    """Dot plot: one row per tool, one dot per target stacked at its integer x value."""
    xs = [x for pts in rows.values() for x, _ in pts] or [0]
    lo, hi = min(0, min(xs)), max(xs) + 1
    left, right = 90, 30
    pw = width - left - right
    r, pitch = 4, 10
    depth = {name: max((sum(1 for x, _ in pts if x == v) for v in set(x for x, _ in pts)), default=1)
             for name, pts in rows.items()}
    row_h = {name: max(40, depth[name] * pitch + 18) for name in rows}
    body, extra = _header(title, subtitle, width)
    height = 72 + extra + sum(row_h.values()) + 50
    sx = lambda x: left + pw * (x - lo) / (hi - lo)  # noqa: E731
    y0 = 72 + extra
    for x in range(lo, hi + 1):
        body.append(f'<line class="grid" x1="{sx(x):.1f}" y1="{y0}" x2="{sx(x):.1f}" y2="{height - 44}"/>')
        body.append(f'<text class="tick" x="{sx(x):.1f}" y="{height - 30}" text-anchor="middle">{x}</text>')
    body.append(f'<text class="tick" x="{left + pw / 2}" y="{height - 10}" text-anchor="middle">{escape(xlabel)}</text>')
    for i, (name, pts) in enumerate(rows.items()):
        base = y0 + row_h[name] - 10
        body.append(f'<text class="lab" x="{left - 12}" y="{base - 2}" text-anchor="end">{escape(name)}</text>')
        body.append(f'<line class="axis" x1="{left}" y1="{base + 6}" x2="{left + pw}" y2="{base + 6}"/>')
        count: dict[int, int] = {}
        for x, label in sorted(pts):
            n = count[x] = count.get(x, 0) + 1
            cy = base - (n - 1) * pitch
            body.append(f'<circle cx="{sx(x):.1f}" cy="{cy:.1f}" r="{r}" style="fill: var({SLOTS[i % 3]})" '
                        f'stroke="var(--surface)" stroke-width="1.5"><title>{escape(f"{name}: {label} = {x}")}</title></circle>')
        y0 += row_h[name]
    return _doc(width, height, body, title)
