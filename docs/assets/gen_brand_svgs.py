"""Generate the freestudio brand SVGs (logo / badges / star history), zero deps.

Usage::

    python docs/assets/gen_brand_svgs.py

Writes ``docs/assets/logo.svg``, ``docs/assets/logo-mark.svg``,
``docs/assets/badges.svg`` and ``docs/assets/star-history.svg`` next to this
script.  The palette (deep space blue + cyan) and the motif follow the family
tradition: the Chinese name IS the visual metaphor — 飞球 = a winged ball.
"""

from __future__ import annotations

from pathlib import Path

OUT_DIR = Path(__file__).parent

# --- palette ---------------------------------------------------------------
SPACE_0 = "#071526"
SPACE_1 = "#123B6E"
SKY = "#38BDF8"
SKY_LIGHT = "#BAE6FD"
ICE = "#E0F2FE"
INDIGO = "#2563eb"
GREEN = "#059669"
CYAN = "#0ea5e9"
VIOLET = "#7c3aed"

FONT = "-apple-system,Segoe UI,Helvetica,Arial,sans-serif"

# --- star history snapshot (date, stars) ----------------------------------
STARS: list[tuple[str, int]] = [
    ("2026-12-24", 0),
    ("2027-01-02", 0),
]


def _text_width(s: str, font_size: float) -> float:
    w = 0.0
    for ch in s:
        w += font_size * (1.0 if ord(ch) > 0x2E7F else 0.62)
    return w


def _icon_defs() -> str:
    return "\n".join(
        [
            "  <defs>",
            '    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">',
            f'      <stop offset="0" stop-color="{SPACE_0}"/>',
            f'      <stop offset="1" stop-color="{SPACE_1}"/>',
            "    </linearGradient>",
            '    <radialGradient id="ball" cx="0.34" cy="0.28" r="0.9">',
            f'      <stop offset="0" stop-color="#FFFFFF"/>',
            f'      <stop offset="0.35" stop-color="{ICE}"/>',
            f'      <stop offset="0.72" stop-color="{SKY}"/>',
            '      <stop offset="1" stop-color="#0369A1"/>',
            "    </radialGradient>",
            '    <linearGradient id="wing" x1="0" y1="1" x2="1" y2="0">',
            f'      <stop offset="0" stop-color="{SKY}"/>',
            f'      <stop offset="1" stop-color="{ICE}"/>',
            "    </linearGradient>",
            '    <linearGradient id="wingSoft" x1="0" y1="1" x2="1" y2="0">',
            f'      <stop offset="0" stop-color="#0EA5E9"/>',
            f'      <stop offset="1" stop-color="{SKY_LIGHT}"/>',
            "    </linearGradient>",
            '    <style>',
            f'      .wm {{ font-family: "{FONT}"; }}',
            "    </style>",
            "  </defs>",
        ]
    )


def _icon_group() -> str:
    """A 144x140 icon: a shining ball with many layered wings around it."""
    wing_paths = [
        # upper long wing
        ("M 86,58 C 104,45 123,30 140,20 C 134,36 125,50 111,60 "
         "C 103,65 94,64 86,58 Z", "url(#wing)", "0.96"),
        # upper inner feather
        ("M 85,54 C 94,45 105,38 118,33 C 111,44 100,53 90,58 Z",
         "url(#wingSoft)", "0.68"),
        # middle wing
        ("M 86,68 C 105,61 126,56 146,50 C 136,64 120,74 101,79 "
         "C 94,80 88,75 86,68 Z", "url(#wing)", "0.82"),
        # lower wing
        ("M 85,82 C 103,83 122,88 141,98 C 124,100 107,96 93,89 "
         "C 89,87 86,85 85,82 Z", "url(#wingSoft)", "0.72"),
        # lower inner feather
        ("M 84,77 C 96,78 108,82 117,89 C 104,90 92,88 84,83 Z",
         "url(#wing)", "0.55"),
    ]
    parts: list[str] = []
    for path, fill, opacity in wing_paths:
        opacity_attr = f' opacity="{opacity}"'
        parts.append(f'  <path d="{path}" fill="{fill}"{opacity_attr}/>')
        parts.append(
            f'  <path d="{path}" transform="translate(144,0) scale(-1,1)" '
            f'fill="{fill}"{opacity_attr}/>'
        )
    parts.extend(
        [
            '  <!-- orbit ring behind the ball -->',
            '  <ellipse cx="72" cy="70" rx="33" ry="8" fill="none" '
            f'stroke="{SKY_LIGHT}" stroke-width="1.7" opacity="0.55" '
            'transform="rotate(-24 72 70)"/>',
            '  <circle cx="101" cy="54" r="2.1" fill="#FFFFFF" opacity="0.9"/>',
            '  <!-- the shining ball -->',
            '  <circle cx="72" cy="70" r="22" fill="url(#ball)" stroke="#FFFFFF" '
            'stroke-opacity="0.35" stroke-width="1.2"/>',
            '  <ellipse cx="64.5" cy="61.5" rx="8.5" ry="5.4" fill="#FFFFFF" '
            'opacity="0.5" transform="rotate(-28 64.5 61.5)"/>',
            '  <text x="72" y="75.5" class="wm" font-size="15" font-weight="800" '
            'text-anchor="middle" fill="#FFFFFF" opacity="0.96">&lt;/&gt;</text>',
            '  <!-- sparkles -->',
            '  <g fill="#FFFFFF" opacity="0.85">',
            '    <circle cx="23" cy="27" r="1.4"/>',
            '    <circle cx="126" cy="108" r="1.2"/>',
            '    <circle cx="34" cy="113" r="1.1"/>',
            '    <circle cx="114" cy="24" r="1.3"/>',
            "  </g>",
        ]
    )
    return "\n".join(parts)


def gen_logo() -> str:
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="520" height="140" '
        'viewBox="0 0 520 140" role="img" aria-label="freestudio 飞球 logo">',
        _icon_defs(),
        '  <rect x="0" y="0" width="520" height="140" rx="20" fill="url(#bg)"/>',
        '  <rect x="0.75" y="0.75" width="518.5" height="138.5" rx="19.25" '
        'fill="none" stroke="#FFFFFF" stroke-opacity="0.16" stroke-width="1.5"/>',
        '  <g transform="translate(2,0)">',
        _icon_group(),
        "  </g>",
        "  <!-- wordmark -->",
        f'  <text x="164" y="72" class="wm" font-size="42" font-weight="800" '
        'letter-spacing="0.3" fill="#FFFFFF">freestudio</text>',
        '  <rect x="412" y="34" width="66" height="32" rx="16" fill="#38BDF8"/>',
        f'  <text x="445" y="57" class="wm" font-size="18" font-weight="700" '
        'text-anchor="middle" fill="#071526">飞球</text>',
        f'  <text x="166" y="103" class="wm" font-size="15.5" fill="{SKY_LIGHT}">'
        "飞球 · 轻量级 React 编程智能体</text>",
        "</svg>",
        "",
    ]
    return "\n".join(parts)


def gen_logo_mark() -> str:
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" '
        'viewBox="0 0 128 128" role="img" aria-label="freestudio 飞球 标志">',
        _icon_defs(),
        '  <rect x="4" y="4" width="120" height="120" rx="28" fill="url(#bg)"/>',
        '  <rect x="4.75" y="4.75" width="118.5" height="118.5" rx="27.25" '
        'fill="none" stroke="#FFFFFF" stroke-opacity="0.16" stroke-width="1.5"/>',
        '  <g transform="translate(64,64) scale(0.86) translate(-72,-70)">',
        _icon_group(),
        "  </g>",
        "</svg>",
        "",
    ]
    return "\n".join(parts)


def _badge(label: str, value: str, color: str) -> tuple[str, float]:
    lw = _text_width(label, 11)
    vw = _text_width(value, 11)
    pad = 9
    lw_box = lw + pad * 2
    vw_box = vw + pad * 2
    total = lw_box + vw_box + 3
    mid_l = lw_box / 2
    mid_r = lw_box + 3 + vw_box / 2
    parts = [
        f'<rect x="0" y="0" width="{total:.2f}" height="20" rx="3" fill="{color}"/>',
        f'<rect x="0" y="0" width="{lw_box:.2f}" height="20" rx="3" fill="#555555"/>',
        f'<rect x="{lw_box - 3:.2f}" y="0" width="3" height="20" fill="#555555"/>',
        f'<text x="{mid_l:.2f}" y="14" text-anchor="middle" font-size="11" '
        f'font-family="{FONT}" fill="#ffffff">{label}</text>',
        f'<text x="{mid_r:.2f}" y="14" text-anchor="middle" font-size="11" '
        f'font-family="{FONT}" fill="#ffffff">{value}</text>',
    ]
    return "".join(parts), total


def gen_badges() -> str:
    badges = [
        ("Python", ">=3.11", "#007ec6"),
        ("Node", ">=24", GREEN),
        ("release", "0.2.0-preview.2", CYAN),
        ("platform", "Web + Electron", VIOLET),
        ("license", "MIT", INDIGO),
    ]
    pieces = []
    x = 0.0
    for label, value, color in badges:
        svg, w = _badge(label, value, color)
        pieces.append(f'<g transform="translate({x:.2f},0)">{svg}</g>')
        x += w + 6
    total = x - 6
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total:.0f}" '
        f'height="20" viewBox="0 0 {total:.0f} 20" role="img" '
        'aria-label="freestudio badges">'
    )
    return head + "".join(pieces) + "</svg>\n"


def gen_star_history() -> str:
    w, h = 640, 240
    left, right, top, bottom = 46, w - 16, 56, h - 34
    n = len(STARS)
    ymax = max(4, max(s for _, s in STARS) + 1)

    def px(i: int) -> float:
        return left + (right - left) * (i / max(1, n - 1))

    def py(v: int) -> float:
        return bottom - (bottom - top) * (v / ymax)

    pts = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, (_, v) in enumerate(STARS))
    grid: list[str] = []
    for g in range(0, ymax + 1, max(1, ymax // 4)):
        y = py(g)
        grid.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" '
            'stroke="#E2E8F0" stroke-width="1"/>'
        )
        grid.append(
            f'<text x="{left - 8}" y="{y + 3:.1f}" text-anchor="end" '
            f'font-size="9" fill="#94A3B8" font-family="{FONT}">{g}</text>'
        )
    labels: list[str] = []
    for i, (_d, v) in enumerate(STARS):
        labels.append(
            f'<text x="{px(i):.1f}" y="{bottom + 16}" text-anchor="middle" '
            f'font-size="9" fill="#94A3B8" font-family="{FONT}">{_d[5:]}</text>'
        )
        labels.append(
            f'<circle cx="{px(i):.1f}" cy="{py(v):.1f}" r="3.5" fill="{SKY}"/>'
        )
    latest_x = px(n - 1)
    latest_y = py(STARS[-1][1])
    labels.append(
        f'<circle cx="{latest_x:.1f}" cy="{latest_y:.1f}" r="5" fill="#b45309" opacity="0.25"/>'
    )
    labels.append(
        f'<text x="{latest_x - 8:.1f}" y="{latest_y - 10:.1f}" font-size="11" '
        f'font-weight="700" fill="#b45309" text-anchor="end" font-family="{FONT}">'
        f"★ {STARS[-1][1]}</text>"
    )
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}" role="img" '
        'aria-label="freestudio star history chart">'
    )
    card = (
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" '
        'fill="#FFFFFF" stroke="#E2E8F0" stroke-width="1.5"/>'
    )
    title = (
        f'<text x="20" y="30" font-size="13" font-weight="700" '
        f'fill="#0F2A4A" font-family="{FONT}">freestudio · star history</text>'
    )
    sub = (
        f'<text x="20" y="46" font-size="9.5" fill="#94A3B8" '
        f'font-family="{FONT}">daily observations · snapshot '
        f"{STARS[-1][0]}</text>"
    )
    line = (
        f'<polyline points="{pts}" fill="none" stroke="{SKY}" '
        'stroke-width="2.5" stroke-linejoin="round"/>'
    )
    body = head + card + title + sub
    body += "".join(grid) + line + "".join(labels) + "</svg>\n"
    return body


def main() -> None:
    (OUT_DIR / "logo.svg").write_text(gen_logo(), encoding="utf-8")
    (OUT_DIR / "logo-mark.svg").write_text(gen_logo_mark(), encoding="utf-8")
    (OUT_DIR / "badges.svg").write_text(gen_badges(), encoding="utf-8")
    (OUT_DIR / "star-history.svg").write_text(gen_star_history(), encoding="utf-8")
    print("wrote logo.svg, logo-mark.svg, badges.svg, star-history.svg")


if __name__ == "__main__":
    main()
