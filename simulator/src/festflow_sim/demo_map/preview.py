"""To-scale SVG drawing of the demo map, for review and for the docs.

Drawn in the local frame (metres); the north arrow shows the anchor bearing.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

from .model import DemoMap, Point, Ring, Zone, bounds, centroid

_MARGIN = 48.0
_TOP = 78.0
_BOTTOM = 112.0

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
_SENSOR = "#d32f2f"
_FONT = "font-family=\"'Inter','Segoe UI',Helvetica,Arial,sans-serif\""


def _num(value: float) -> str:
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _thousands(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def to_svg(m: DemoMap, scale: float = 2.0) -> str:
    width = m.width_m * scale + 2 * _MARGIN
    height = _TOP + m.height_m * scale + _BOTTOM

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
    title = f"Harta demo · {len(m.zones)} zone, {len(m.sensors)} senzori, la scară"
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

    for zone in m.zones:
        out += _zone_label(zone, sx, sy, scale, text)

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
    out += _north_arrow(m, width, text)
    out += _legend(m, sy, text)
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _zone_label(zone: Zone, sx, sy, scale: float, text) -> list[str]:
    min_x, min_y, max_x, max_y = bounds(zone.polygon)
    cx, cy = centroid(zone.polygon)
    x, y = sx(cx), sy(cy)
    access = "cu bilet" if zone.requires_ticket else "acces liber"
    capacity = f"cap. {_thousands(zone.capacity)}"
    size = f"{_num(max_x - min_x)} × {_num(max_y - min_y)} m"
    if (max_x - min_x) * scale < 140:  # a narrow zone: short lines
        return [
            text(x, y - 10, zone.name, 12, text_anchor="middle", font_weight="700"),
            text(x, y + 5, access, 10, text_anchor="middle", fill="#444"),
            text(x, y + 18, capacity, 10, text_anchor="middle", fill="#444"),
        ]
    if (max_y - min_y) * scale < 100:  # a low zone: two lines
        return [
            text(x, y - 3, zone.name, 13, text_anchor="middle", font_weight="700"),
            text(x, y + 13, f"{access} · {capacity}", 11, text_anchor="middle", fill="#444"),
        ]
    return [
        text(x, y - 12, zone.name, 14, text_anchor="middle", font_weight="700"),
        text(x, y + 5, size, 11, text_anchor="middle", fill="#444"),
        text(x, y + 20, f"{access} · {capacity}", 11, text_anchor="middle", fill="#444"),
    ]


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
    return out
