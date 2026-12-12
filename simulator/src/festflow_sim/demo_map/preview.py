"""To-scale SVG drawing of the demo map, for review and for the docs.

Drawn in the local frame (metres); the north arrow shows the anchor bearing.
"""

from __future__ import annotations

import math
from xml.sax.saxutils import escape

from .model import (
    POI_CATEGORIES,
    DemoMap,
    Poi,
    Point,
    Ring,
    Zone,
    bounds,
    centroid,
    point_in_ring,
)

_MARGIN = 48.0
_TOP = 78.0
_BOTTOM = 112.0
_POI_ROW = 26.0  # extra legend row when the map has points of interest

_GROUND = "#f4ead6"
_WALKWAY = "#e3d2ad"
_ZONE_FILL = {
    "stage": "#d7c3ee",
    "bar": "#f7cd9c",
    "stand": "#c3e3c1",
    "attraction": "#bcdcf3",
}
_ZONE_LABEL = {
    "stage": "scenă",
    "bar": "bar",
    "stand": "standuri",
    "attraction": "atracție",
}
_TICKET_STROKE = "#7b1fa2"
_POI_FILL = {
    "toilet": "#1565c0",
    "food": "#e65100",
    "drink": "#00897b",
    "shop": "#8e24aa",
    "activation": "#d50000",
    "attraction": "#2e7d32",
    "service": "#607d8b",
    "medical": "#ffffff",
}
_POI_LABEL = {
    "toilet": "toaletă",
    "food": "mâncare",
    "drink": "bar, cafenea",
    "shop": "magazin",
    "activation": "activare de partener",
    "attraction": "atracție mică",
    "service": "serviciu",
    "medical": "medical",
}
_MEDICAL_STROKE = "#c62828"
_PANEL_LINE = 11.6
_SENSOR = "#d32f2f"
_FONT = "font-family=\"'Inter','Segoe UI',Helvetica,Arial,sans-serif\""


def _num(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _thousands(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def _count(n: int, one: str, many: str) -> str:
    """Romanian count: 1 zonă, 9 zone, 177 de puncte."""
    if n == 1:
        return f"1 {one}"
    return f"{n} {many}" if n == 0 or 1 <= n % 100 <= 19 else f"{n} de {many}"


def to_svg(m: DemoMap, scale: float = 2.0) -> str:
    map_width = m.width_m * scale + 2 * _MARGIN
    height = _TOP + m.height_m * scale + _BOTTOM + (_POI_ROW if m.pois else 0.0)
    panel, panel_width = _poi_panel(m, map_width, _TOP, m.height_m * scale)
    width = map_width + panel_width

    def sx(x: float) -> float:
        return _MARGIN + x * scale

    def sy(y: float) -> float:
        return _TOP + (m.height_m - y) * scale

    def pts(ring: Ring) -> str:
        return " ".join(f"{_num(sx(x))},{_num(sy(y))}" for x, y in ring)

    def text(x: float, y: float, content: str, size: int = 11, **attrs: str) -> str:
        extra = "".join(f' {k.replace("_", "-")}="{v}"' for k, v in attrs.items())
        return (
            f'<text x="{_num(x)}" y="{_num(y)}" font-size="{size}"{extra}>{escape(content)}</text>'
        )

    def line(a: Point, b: Point, style: str) -> str:
        return (
            f'<line x1="{_num(sx(a[0]))}" y1="{_num(sy(a[1]))}" '
            f'x2="{_num(sx(b[0]))}" y2="{_num(sy(b[1]))}" {style}/>'
        )

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_num(width)} {_num(height)}" '
        f'width="{_num(width)}" height="{_num(height)}" {_FONT} fill="#222">',
        f'<rect width="{_num(width)}" height="{_num(height)}" fill="#ffffff"/>',
    ]

    # Title block.
    parts = [f"{len(m.zones)} zone"]
    if m.pois:
        parts.append(_count(len(m.pois), "punct de interes", "puncte de interes"))
    parts.append(f"{len(m.sensors)} senzori")
    title = f"Harta demo · {', '.join(parts)}, la scară"
    lat_hemi = "N" if m.anchor.lat >= 0 else "S"
    lon_hemi = "E" if m.anchor.lon >= 0 else "V"
    subtitle = (
        f"{_num(m.width_m)} × {_num(m.height_m)} m · ancoră {abs(m.anchor.lat):.5f}° {lat_hemi}, "
        f"{abs(m.anchor.lon):.5f}° {lon_hemi} · date simulate, nu planul oficial"
    )
    out.append(text(_MARGIN, 32, title, 18, font_weight="700"))
    out.append(text(_MARGIN, 52, subtitle, 12, fill="#555"))

    # The site: everything inside the perimeter that is not a zone is promenade.
    out.append(
        f'<polygon points="{pts(m.perimeter)}" fill="{_GROUND}" stroke="#333" '
        f'stroke-width="1.6" stroke-dasharray="7 5"/>'
    )

    # Walkways first, zones on top.
    for path in m.paths:
        ends = m.node(path.from_id).position, m.node(path.to_id).position
        style = f'stroke="{_WALKWAY}" stroke-width="{_num(path.width_m * scale)}"'
        out.append(line(*ends, style + ' stroke-linecap="round"'))
    for path in m.paths:
        ends = m.node(path.from_id).position, m.node(path.to_id).position
        out.append(line(*ends, 'stroke="#8a7f66" stroke-width="1" stroke-dasharray="2 4"'))

    for zone in m.zones:
        stroke, stroke_width = ("#555", "1")
        if zone.requires_ticket:
            stroke, stroke_width = (_TICKET_STROKE, "2.6")
        out.append(
            f'<polygon points="{pts(zone.polygon)}" fill="{_ZONE_FILL[zone.type]}" '
            f'stroke="{stroke}" stroke-width="{stroke_width}" stroke-linejoin="round"/>'
        )
    for node in m.nodes:
        if node.kind != "gate":
            x, y = node.position
            out.append(f'<circle cx="{_num(sx(x))}" cy="{_num(sy(y))}" r="2.4" fill="#6f664f"/>')

    # Points of interest: small markers, under the zone names.
    markers = [(sx(poi.position[0]), sy(poi.position[1])) for poi in m.pois]
    for poi, (x, y) in zip(m.pois, markers, strict=True):
        out += _poi_marker(poi, x, y)

    for zone in m.zones:
        out += _zone_label(zone, sx, sy, scale, text, markers)

    # Gates (diamonds) with their sensors (red rings).
    sensor_gates = {s.gate_id for s in m.sensors}
    for gate in m.gates:
        gx, gy = sx(gate.position[0]), sy(gate.position[1])
        if gate.id in sensor_gates:
            out.append(
                f'<circle cx="{_num(gx)}" cy="{_num(gy)}" r="10" fill="#ffffff" '
                f'fill-opacity="0.75" stroke="{_SENSOR}" stroke-width="2.4"/>'
            )
        out.append(_diamond(gx, gy, 6))
        out.append(_gate_label(m, gate.position, gate.name, sx, sy, text))

    out += _scale_bar(sx, sy, scale, text)
    out += _north_arrow(m, map_width, text)
    out += _legend(m, sy, text)
    out += panel
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _zone_label(zone: Zone, sx, sy, scale: float, text, markers=()) -> list[str]:
    """The name of a zone and its figures, centred where they hide the fewest markers.

    `markers` are the drawn positions of the points of interest. With none, the label
    sits on the centroid of the zone.
    """
    min_x, min_y, max_x, max_y = bounds(zone.polygon)
    access = "cu bilet" if zone.requires_ticket else "acces liber"
    capacity = f"cap. {_thousands(zone.capacity)}"
    size = f"{_num(max_x - min_x)} × {_num(max_y - min_y)} m"
    grey = {"text_anchor": "middle", "fill": "#444"}
    bold = {"text_anchor": "middle", "font_weight": "700"}
    if (max_x - min_x) * scale < 140:  # a narrow zone: short lines
        rows = [(-10, zone.name, 12, bold), (5, access, 10, grey), (18, capacity, 10, grey)]
    elif (max_y - min_y) * scale < 100:  # a low zone: two lines
        rows = [(-3, zone.name, 13, bold), (13, f"{access} · {capacity}", 11, grey)]
    else:
        rows = [
            (-12, zone.name, 14, bold),
            (5, size, 11, grey),
            (20, f"{access} · {capacity}", 11, grey),
        ]

    cx, cy = centroid(zone.polygon)
    x, y = sx(cx), sy(cy)
    if markers:
        half = max(0.3 * font * len(content) for _dy, content, font, _attrs in rows) + 4
        top, bottom = rows[0][0] - rows[0][2], rows[-1][0] + 4
        outline = tuple((sx(px), sy(py)) for px, py in zone.polygon)

        def hidden(at: Point) -> int:
            return sum(
                abs(mx - at[0]) < half + 5 and top - 5 < my - at[1] < bottom + 5
                for mx, my in markers
            )

        def fits(at: Point) -> bool:
            corners = [(at[0] + dx, at[1] + dy) for dx in (-half, half) for dy in (top, bottom)]
            return all(point_in_ring(corner, outline) for corner in corners)

        shifts = [(dx, dy) for dy in range(-90, 91, 6) for dx in range(-90, 91, 6)]
        places = [(x + dx, y + dy) for dx, dy in shifts if fits((x + dx, y + dy))]
        if places and hidden((x, y)):
            x, y = min(places, key=lambda at: (hidden(at), math.dist(at, (x, y))))

    out = []
    for dy, content, font, attrs in rows:
        if markers:  # a white halo keeps the name readable next to the markers
            halo = {"stroke": "#ffffff", "stroke_width": "3.2", "stroke_linejoin": "round"}
            out.append(text(x, y + dy, content, font, **{**attrs, "fill": "#ffffff"}, **halo))
        out.append(text(x, y + dy, content, font, **attrs))
    return out


def _poi_glyph(poi: Poi) -> str:
    """What is written on the marker: the mark from the official legend, where there is one."""
    if poi.legend:
        return poi.legend
    return {"toilet": "WC", "medical": "+"}.get(poi.category, "")


def _poi_marker(poi: Poi, x: float, y: float, r: float | None = None) -> list[str]:
    fill = _POI_FILL[poi.category]
    glyph = _poi_glyph(poi)
    ink = _MEDICAL_STROKE if poi.category == "medical" else "#ffffff"
    stroke = _MEDICAL_STROKE if poi.category == "medical" else "#ffffff"
    if r is None:
        r = 4.8 if glyph else 3.2
    if poi.category == "toilet":
        shape = (
            f'<rect x="{_num(x - 7)}" y="{_num(y - 4.6)}" width="14" height="9.2" rx="2.2" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="0.8"/>'
        )
    else:
        shape = (
            f'<circle cx="{_num(x)}" cy="{_num(y)}" r="{_num(r)}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="0.8"/>'
        )
    if not glyph:
        return [shape]
    size = "5.6" if len(glyph) < 3 else "4.6"
    if glyph == "+":
        size = "8"
    return [
        shape,
        f'<text x="{_num(x)}" y="{_num(y + (2.8 if glyph == "+" else 2))}" font-size="{size}" '
        f'font-weight="700" text-anchor="middle" fill="{ink}">{escape(glyph)}</text>',
    ]


def _poi_panel(m: DemoMap, x0: float, y0: float, height: float) -> tuple[list[str], float]:
    """The list of points of interest beside the map, by section of the official legend.

    Returns the SVG elements and the width they take; nothing for a map without points.
    """
    if not m.pois:
        return [], 0.0

    # One line per distinct (mark, name) of a section, with how many times it appears.
    sections: dict[str, dict[tuple[str, str, str], list[Poi]]] = {}
    for poi in m.pois:
        entries = sections.setdefault(poi.legend_section or "Altele", {})
        entries.setdefault((poi.legend or "", poi.name, poi.category), []).append(poi)

    def order(item):
        (mark, _name, _category), _pois = item
        return (0, int(mark), "") if mark.isdigit() else (1 if mark else 2, 0, mark)

    max_lines = int(height // _PANEL_LINE)
    columns: list[list[tuple[str, object]]] = [[]]
    for title, entries in sections.items():
        lines = [("title", title)]
        lines += [("entry", item) for item in sorted(entries.items(), key=order)]
        used = len(columns[-1]) + (1 if columns[-1] else 0)
        if columns[-1] and used + len(lines) > max_lines:
            columns.append([])
        elif columns[-1]:
            columns[-1].append(("gap", None))
        columns[-1] += lines

    out = []
    x = x0
    for column in columns:
        widest = 0.0
        y = y0 + 10
        for what, value in column:
            if what == "title":
                out.append(
                    f'<text x="{_num(x)}" y="{_num(y)}" font-size="10.5" font-weight="700">'
                    f"{escape(str(value))}</text>"
                )
                widest = max(widest, 6.2 * len(str(value)))
            elif what == "entry":
                (_mark, name, _category), pois = value
                label = name if len(pois) == 1 else f"{name} ×{len(pois)}"
                out += _poi_marker(pois[0], x + 7, y - 3.2, r=4.8)
                out.append(
                    f'<text x="{_num(x + 18)}" y="{_num(y)}" font-size="9.5" fill="#333">'
                    f"{escape(label)}</text>"
                )
                widest = max(widest, 18 + 5.1 * len(label))
            y += _PANEL_LINE
        x += widest + 22
    return out, x - x0 + _MARGIN - 22


def _diamond(x: float, y: float, r: float) -> str:
    corners = [(x, y - r), (x + r, y), (x, y + r), (x - r, y)]
    points = " ".join(f"{_num(px)},{_num(py)}" for px, py in corners)
    return f'<polygon points="{points}" fill="#111"/>'


def _gate_label(m: DemoMap, position: Point, name: str, sx, sy, text) -> str:
    """Gate names sit beside the gate, on the side that keeps them on the drawing."""
    x, y = sx(position[0]), sy(position[1])
    if position[0] > m.width_m / 2:
        return text(x - 14, y + 22, name, 11, text_anchor="end", font_weight="600")
    return text(x + 14, y - 12, name, 11, font_weight="600")


def _scale_bar(sx, sy, scale: float, text) -> list[str]:
    x, y = sx(0), sy(0) + 22
    length = 100 * scale
    return [
        f'<path d="M{_num(x)} {_num(y - 5)} V{_num(y)} H{_num(x + length)} V{_num(y - 5)}" '
        f'fill="none" stroke="#222" stroke-width="1.4"/>',
        text(x + length / 2, y + 14, "100 m", 11, text_anchor="middle"),
    ]


def _north_arrow(m: DemoMap, width: float, text) -> list[str]:
    x, y = width - _MARGIN - 14, 40.0
    return [
        f'<g transform="rotate({_num(-m.anchor.bearing_deg)} {_num(x)} {_num(y)})">',
        f'<path d="M{_num(x)} {_num(y - 22)} L{_num(x + 8)} {_num(y + 8)} L{_num(x)} {_num(y + 2)} '
        f'L{_num(x - 8)} {_num(y + 8)} Z" fill="#222"/>',
        "</g>",
        text(x - 22, y + 6, "N", 13, text_anchor="end", font_weight="700"),
    ]


def _legend(m: DemoMap, sy, text) -> list[str]:
    out = []
    y = sy(0) + 62
    x = _MARGIN
    swatches = [(_ZONE_FILL[t], _ZONE_LABEL[t]) for t in dict.fromkeys(z.type for z in m.zones)]
    swatches.append((_GROUND, "promenadă (acces liber)"))
    for fill, label in swatches:
        out.append(
            f'<rect x="{_num(x)}" y="{_num(y - 11)}" width="16" height="14" '
            f'fill="{fill}" stroke="#555"/>'
        )
        out.append(text(x + 22, y, label, 11))
        x += 46 + 6.6 * len(label)
    y += 26
    x = _MARGIN
    out.append(
        f'<rect x="{_num(x)}" y="{_num(y - 11)}" width="16" height="14" fill="none" '
        f'stroke="{_TICKET_STROKE}" stroke-width="2.6"/>'
    )
    out.append(text(x + 22, y, "zonă cu bilet", 11))
    x += 116
    out.append(
        f'<line x1="{_num(x)}" y1="{_num(y - 4)}" x2="{_num(x + 26)}" y2="{_num(y - 4)}" '
        f'stroke="#333" stroke-width="1.6" stroke-dasharray="7 5"/>'
    )
    out.append(text(x + 32, y, "perimetru (geofence)", 11))
    x += 164
    out.append(
        f'<line x1="{_num(x)}" y1="{_num(y - 4)}" x2="{_num(x + 26)}" y2="{_num(y - 4)}" '
        f'stroke="{_WALKWAY}" stroke-width="9"/>'
    )
    out.append(
        f'<line x1="{_num(x)}" y1="{_num(y - 4)}" x2="{_num(x + 26)}" y2="{_num(y - 4)}" '
        f'stroke="#8a7f66" stroke-width="1" stroke-dasharray="2 4"/>'
    )
    out.append(text(x + 32, y, "alee", 11))
    x += 76
    out.append(_diamond(x + 7, y - 4, 6))
    out.append(text(x + 20, y, "poartă", 11))
    x += 76
    out.append(
        f'<circle cx="{_num(x + 9)}" cy="{_num(y - 4)}" r="8" fill="none" '
        f'stroke="{_SENSOR}" stroke-width="2.4"/>'
    )
    out.append(text(x + 24, y, "senzor de prezență", 11))
    if not m.pois:
        return out

    # Points of interest, by category, with how many there are.
    y += _POI_ROW
    x = _MARGIN
    out.append(text(x, y, "puncte de interes:", 11, font_weight="600"))
    x += 122
    counts = {c: sum(p.category == c for p in m.pois) for c in POI_CATEGORIES}
    for category, count in counts.items():
        if not count:
            continue
        label = f"{_POI_LABEL[category]} ({count})"
        sample = Poi(id="", name="", category=category, position=(0.0, 0.0), zone_id="")
        out += _poi_marker(sample, x + 7, y - 4, r=4.8)
        out.append(text(x + 18, y, label, 11))
        x += 34 + 6.2 * len(label)
    return out
