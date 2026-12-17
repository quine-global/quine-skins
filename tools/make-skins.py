#!/usr/bin/env python3
"""Generates the bundled skins (skins/<id>/) from code: each one's window
borders (an Aurorae theme), taskbar and popups (a Plasma theme), colors and
wallpaper. Run it, then tools/render.py (wallpaper.jpg, preview.png); commit
both outputs. README "The bundled skins".

Everything is drawn with what Qt's SVG renderer (QtSvg, which KDE draws
themes with) supports: paths, rects, circles, gradients, opacity, dashes.
No filters, masks, clip paths or patterns. Each theme element is a group
whose first child is an unfilled rect: the element's exact bounds.
"""
import json
import math
import random
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "skins"
WALL_W, WALL_H = 2560, 1440


# --- SVG plumbing ------------------------------------------------------------

def rgb(c):
    return "#%02x%02x%02x" % c if isinstance(c, tuple) else c


class Svg:
    def __init__(self):
        self.defs, self.body, self.n = [], [], 0

    def _id(self):
        self.n += 1
        return f"g{self.n}"

    def lin(self, stops, x1=0, y1=0, x2=0, y2=1, user=False):
        """A linear gradient, by default top to bottom over the shape."""
        i = self._id()
        units = ' gradientUnits="userSpaceOnUse"' if user else ""
        self.defs.append(f'<linearGradient id="{i}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"{units}>'
                         + _stops(stops) + "</linearGradient>")
        return f"url(#{i})"

    def rad(self, stops, cx=.5, cy=.5, r=.5, fx=None, fy=None, user=False):
        i = self._id()
        f = f' fx="{fx if fx is not None else cx}" fy="{fy if fy is not None else cy}"'
        units = ' gradientUnits="userSpaceOnUse"' if user else ""
        self.defs.append(f'<radialGradient id="{i}" cx="{cx}" cy="{cy}" r="{r}"{f}{units}>'
                         + _stops(stops) + "</radialGradient>")
        return f"url(#{i})"

    def element(self, eid, x, y, w, h, content):
        self.body.append(f'<g id="{eid}"><rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none"/>'
                         f"{content}</g>")

    def text(self, w, h):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
                f"<defs>{''.join(self.defs)}</defs>\n" + "\n".join(self.body) + "\n</svg>\n")


def _stops(stops):
    out = []
    for s in stops:
        off, col = s[0], rgb(s[1])
        op = s[2] if len(s) > 2 else 1
        out.append(f'<stop offset="{off}" stop-color="{col}" stop-opacity="{op}"/>')
    return "".join(out)


def rect(x, y, w, h, fill, rx=0, extra=""):
    r = f' rx="{rx}"' if rx else ""
    return f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}"{r} fill="{fill}"{extra}/>'


def circle(cx, cy, r, fill, extra=""):
    return f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{fill}"{extra}/>'


def path(d, fill="none", stroke=None, width=1, extra=""):
    s = f' stroke="{rgb(stroke)}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"' if stroke else ""
    return f'<path d="{d}" fill="{fill}"{s}{extra}/>'


def line(x1, y1, x2, y2, stroke, width=1, op=1):
    # Straight lines as thin rects: Qt counts a stroke's width past both
    # ends, which would make the element bigger than its rect.
    if y1 == y2:
        return rect(min(x1, x2), y1 - width / 2, abs(x2 - x1), width, rgb(stroke), extra=f' fill-opacity="{op}"')
    if x1 == x2:
        return rect(x1 - width / 2, min(y1, y2), width, abs(y2 - y1), rgb(stroke), extra=f' fill-opacity="{op}"')
    return (f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{rgb(stroke)}" '
            f'stroke-width="{width}" stroke-opacity="{op}"/>')  # butt caps: no wider than the element


def rounded_top(x, y, w, h, r, left):
    """A w×h box with its outer top corner (left or right) rounded."""
    if left:
        return f"M{x},{y+h} L{x},{y+r} Q{x},{y} {x+r},{y} L{x+w},{y} L{x+w},{y+h} Z"
    return f"M{x},{y} L{x+w-r},{y} Q{x+w},{y} {x+w},{y+r} L{x+w},{y+h} L{x},{y+h} Z"


# --- glyphs: button symbols, in a unit box, drawn as strokes ---------------

def glyph_paths(kind, x, y, s):
    """Stroke paths (d strings) for a button's symbol in the box (x, y, s)."""
    P = lambda u, v: f"{x + u * s:.2f},{y + v * s:.2f}"
    a, b = .34, .66
    if kind == "close":
        return [f"M{P(a, a)} L{P(b, b)}", f"M{P(b, a)} L{P(a, b)}"]
    if kind == "maximize":
        return [f"M{P(a, a)} L{P(b, a)} L{P(b, b)} L{P(a, b)} Z"]
    if kind == "restore":
        return [f"M{P(.40, .30)} L{P(.70, .30)} L{P(.70, .60)}",
                f"M{P(.30, .40)} L{P(.60, .40)} L{P(.60, .70)} L{P(.30, .70)} Z"]
    if kind == "minimize":
        return [f"M{P(a, .62)} L{P(b, .62)}"]
    if kind == "keepabove":
        return [f"M{P(a, .58)} L{P(.5, .40)} L{P(b, .58)}"]
    if kind == "keepbelow":
        return [f"M{P(a, .42)} L{P(.5, .60)} L{P(b, .42)}"]
    if kind == "shade":
        return [f"M{P(a, .38)} L{P(b, .38)}", f"M{P(a, .5)} L{P(b, .5)}"]
    if kind == "help":
        return [f"M{P(.38, .40)} Q{P(.38, .30)} {P(.5, .30)} Q{P(.62, .30)} {P(.62, .42)} "
                f"Q{P(.62, .50)} {P(.5, .54)} L{P(.5, .60)}", f"M{P(.5, .69)} L{P(.5, .70)}"]
    if kind == "alldesktops":
        return [f"M{P(.5, .44)} L{P(.5, .56)}", f"M{P(.44, .5)} L{P(.56, .5)}"]
    raise ValueError(kind)


def trefoil(cx, cy, r, fill, opacity=1):
    """The radiation sign: three blades and a hub."""
    fill = f'{fill}" fill-opacity="{opacity}' 
    out = []
    for ang in (90, 210, 330):
        a0, a1 = math.radians(ang - 30), math.radians(ang + 30)
        r0, r1 = r * .32, r
        p = lambda rr, aa: f"{cx + rr * math.cos(aa):.2f},{cy - rr * math.sin(aa):.2f}"
        out.append(f'<path d="M{p(r0, a0)} L{p(r1, a0)} A{r1},{r1} 0 0 0 {p(r1, a1)} '
                   f'L{p(r0, a1)} A{r0},{r0} 0 0 1 {p(r0, a0)} Z" fill="{fill}"/>')
    out.append(circle(cx, cy, r * .2, fill))
    return "".join(out)


BUTTONS = ("close", "maximize", "restore", "minimize", "keepabove", "keepbelow", "shade", "help", "alldesktops")
STATES = ("active", "hover", "pressed", "inactive", "hover-inactive", "pressed-inactive")


# --- the skins ---------------------------------------------------------------

class Skin:
    """One bundled skin. Subclasses draw; this class writes the files."""
    id = name = description = ""
    band = 30          # title band height: TitleEdgeTop + TitleHeight + TitleEdgeBottom
    edge_top, edge_bottom = 4, 4
    border = 6         # left, right and bottom border width
    button = 22
    tile = 64          # width of the title band's tile (the top edge repeats it)
    text_active = text_inactive = (0, 0, 0)
    title_align = "Center"
    panel_edge = 6     # the taskbar's border width
    tile_panel_center = False

    # Subclasses: band_art(svg, x, y, w, h, active), corner(...), side(...),
    # button_art(svg, x, y, s, kind, state), panel_art(svg, eid, x, y, w, h),
    # wallpaper(svg), colors (dict), plasma_colors (dict or None).

    def corner(self, svg, x, y, w, h, active, left):
        return self.band_art(svg, x, y, w, h, active)

    def write(self):
        d = OUT / self.id
        if d.exists():
            shutil.rmtree(d)
        (d / "colors").mkdir(parents=True)
        (d / "skin.json").write_text(json.dumps({
            "name": self.name, "author": "Quine Linux", "version": "1",
            "description": self.description, "license": "CC0-1.0"}, indent=2) + "\n")
        theme = f"quine-{self.id}"
        (d / "colors" / f"Quine{self.camel()}.colors").write_text(colors_file(f"Quine{self.camel()}", self.name, self.colors))
        self.write_aurorae(d / "aurorae" / theme, theme)
        self.write_plasma(d / "plasma" / theme, theme)
        svg = Svg()
        self.wallpaper(svg)
        (d / "wallpaper.svg").write_text(svg.text(WALL_W, WALL_H))

    def camel(self):
        return "".join(p.capitalize() for p in self.id.split("-"))

    # Window borders: decoration.svg, a file per button, the rc file.
    def write_aurorae(self, d, theme):
        d.mkdir(parents=True)
        (d / "metadata.desktop").write_text(
            "[Desktop Entry]\n"
            f"Name={self.name}\n"
            f"Comment={self.description}\n"
            "X-KDE-PluginInfo-Author=Quine Linux\n"
            f"X-KDE-PluginInfo-Name={theme}\n"
            "X-KDE-PluginInfo-Version=1\n"
            "X-KDE-PluginInfo-License=CC0-1.0\n")
        H, B, T = self.band, self.border, self.tile
        svg, y = Svg(), 0
        for prefix, active in (("decoration", True), ("decoration-inactive", False)):
            p = prefix
            svg.element(f"{p}-topleft", 0, y, B, H, self.corner(svg, 0, y, B, H, active, True))
            svg.element(f"{p}-top", B + 4, y, T, H, self.band_art(svg, B + 4, y, T, H, active))
            svg.element(f"{p}-topright", B + T + 8, y, B, H, self.corner(svg, B + T + 8, y, B, H, active, False))
            y += H + 4
            S = 16
            svg.element(f"{p}-left", 0, y, B, S, self.side(svg, 0, y, B, S, active, "left"))
            svg.element(f"{p}-center", B + 4, y, S, S, rect(B + 4, y, S, S, rgb(self.colors["window"])))
            svg.element(f"{p}-right", B + S + 8, y, B, S, self.side(svg, B + S + 8, y, B, S, active, "right"))
            y += S + 4
            svg.element(f"{p}-bottomleft", 0, y, B, B, self.side(svg, 0, y, B, B, active, "bottomleft"))
            svg.element(f"{p}-bottom", B + 4, y, S, B, self.side(svg, B + 4, y, S, B, active, "bottom"))
            svg.element(f"{p}-bottomright", B + S + 8, y, B, B, self.side(svg, B + S + 8, y, B, B, active, "bottomright"))
            y += B + 8
        # Maximized windows: no borders, the center alone is the title bar.
        for prefix, active in (("decoration-maximized", True), ("decoration-maximized-inactive", False)):
            svg.element(f"{prefix}-center", 0, y, T, H, self.band_art(svg, 0, y, T, H, active))
            y += H + 4
        (d / "decoration.svg").write_text(svg.text(B * 2 + T + 16, y))

        s = self.button
        for kind in BUTTONS:
            bsvg, by = Svg(), 0
            for state in STATES:
                bsvg.element(f"{state}-center", 0, by, s, s, self.button_art(bsvg, 0, by, s, kind, state))
                by += s + 4
            (d / f"{kind}.svg").write_text(bsvg.text(s, by))

        title_h = H - self.edge_top - self.edge_bottom
        margin = (title_h - s) // 2
        (d / f"{theme}rc").write_text(
            "[General]\n"
            f"ActiveTextColor={','.join(map(str, self.text_active))}\n"
            f"InactiveTextColor={','.join(map(str, self.text_inactive))}\n"
            f"TitleAlignment={self.title_align}\n"
            "TitleVerticalAlignment=Center\n"
            "Animation=120\n"
            "\n[Layout]\n"
            f"BorderLeft={B}\nBorderRight={B}\nBorderBottom={B}\nBorderTop=0\n"
            f"TitleEdgeTop={self.edge_top}\nTitleEdgeBottom={self.edge_bottom}\n"
            "TitleEdgeLeft=4\nTitleEdgeRight=4\n"
            f"TitleEdgeTopMaximized={self.edge_top}\nTitleEdgeBottomMaximized={self.edge_bottom}\n"
            "TitleEdgeLeftMaximized=4\nTitleEdgeRightMaximized=4\n"
            "TitleBorderLeft=8\nTitleBorderRight=8\n"
            f"TitleHeight={title_h}\n"
            f"ButtonWidth={s}\nButtonHeight={s}\nButtonSpacing=4\n"
            f"ButtonMarginTop={margin}\nButtonMarginTopMaximized={margin}\n"
            "ExplicitButtonSpacer=10\n"
            "PaddingTop=0\nPaddingBottom=0\nPaddingLeft=0\nPaddingRight=0\n")

    # Taskbar and popups: a Plasma theme with the panel's background (the rest
    # falls back to Breeze, in this theme's colors).
    def write_plasma(self, d, theme):
        (d / "widgets").mkdir(parents=True)
        (d / "metadata.json").write_text(json.dumps({
            "KPlugin": {"Id": theme, "Name": self.name, "Description": self.description,
                        "Authors": [{"Name": "Quine Linux"}], "License": "CC0-1.0",
                        "Version": "1", "Website": "https://forge.in.quineglobal.com/quine-global/quine-skins"},
            "X-Plasma-API-Minimum-Version": "6.0"}, indent=2) + "\n")
        (d / "colors").write_text(colors_file(f"Quine{self.camel()}Plasma", self.name,
                                              self.plasma_colors or self.colors))
        E, S = self.panel_edge, 48
        svg, y = Svg(), 0
        rows = [("topleft", E, E, "top", S, E, "topright", E, E),
                ("left", E, S, "center", S, S, "right", E, S),
                ("bottomleft", E, E, "bottom", S, E, "bottomright", E, E)]
        for row in rows:
            x = 0
            for i in range(3):
                eid, w, h = row[i * 3:(i + 1) * 3]
                svg.element(eid, x, y, w, h, self.panel_art(svg, eid, x, y, w, h))
                x += w + 4
            y += max(row[2], row[5], row[8]) + 4
        if self.tile_panel_center:
            svg.element("hint-tile-center", 0, y, 4, 4, "")
            y += 8
        text = svg.text(S + 2 * E + 16, y)
        (d / "widgets" / "panel-background.svg").write_text(text)
        (d / "translucent" / "widgets").mkdir(parents=True)
        (d / "translucent" / "widgets" / "panel-background.svg").write_text(text)


def colors_file(scheme, name, c):
    """A KDE color scheme (also a Plasma theme's colors file)."""
    def C(v):
        return ",".join(map(str, v))
    fg, bg = c["fg"], c["window"]
    sets = {
        "Window": (bg, c.get("window_alt", bg), fg),
        "View": (c["view"], c.get("view_alt", c["view"]), c.get("view_fg", fg)),
        "Button": (c["button"], c.get("button_alt", c["button"]), c.get("button_fg", fg)),
        "Selection": (c["sel"], c["sel"], c["sel_fg"]),
        "Tooltip": (c.get("tooltip", bg), c.get("tooltip", bg), c.get("tooltip_fg", fg)),
        "Complementary": (c.get("comp", bg), c.get("comp", bg), c.get("comp_fg", fg)),
        "Header": (c.get("header", bg), c.get("header", bg), c.get("header_fg", fg)),
    }
    out = []
    for group, (back, alt, fore) in sets.items():
        out.append(f"[Colors:{group}]\n"
                   f"BackgroundNormal={C(back)}\nBackgroundAlternate={C(alt)}\n"
                   f"ForegroundNormal={C(fore)}\nForegroundInactive={C(c['inactive'])}\n"
                   f"ForegroundActive={C(c['link'])}\nForegroundLink={C(c['link'])}\n"
                   f"ForegroundVisited={C(c.get('visited', c['link']))}\n"
                   f"ForegroundNegative={C(c.get('negative', (218, 68, 83)))}\n"
                   f"ForegroundNeutral={C(c.get('neutral', (246, 116, 0)))}\n"
                   f"ForegroundPositive={C(c.get('positive', (39, 174, 96)))}\n"
                   f"DecorationFocus={C(c['sel'])}\nDecorationHover={C(c['sel'])}\n")
    out.append("[Colors:Header][Inactive]\n"
               f"BackgroundNormal={C(c.get('header', bg))}\nBackgroundAlternate={C(c.get('header', bg))}\n"
               f"ForegroundNormal={C(c['inactive'])}\n")
    out.append(f"[General]\nColorScheme={scheme}\nName={name}\nshadeSortColumn=true\n")
    out.append("[KDE]\ncontrast=4\n")
    out.append("[WM]\n"
               f"activeBackground={C(c['wm_bg'])}\nactiveBlend={C(c['wm_bg'])}\n"
               f"activeForeground={C(c['wm_fg'])}\n"
               f"inactiveBackground={C(c['wm_bg_inactive'])}\ninactiveBlend={C(c['wm_bg_inactive'])}\n"
               f"inactiveForeground={C(c['wm_fg_inactive'])}\n")
    return "\n".join(out)


# Molten Chrome: liquid-metal title bars and jewel buttons.
class MoltenChrome(Skin):
    id, name = "molten-chrome", "Molten Chrome"
    description = "Liquid-metal title bars, gemstone buttons and a pool of molten chrome."
    band, border, edge_top, edge_bottom, button = 34, 6, 5, 5, 24
    text_active, text_inactive = (16, 22, 30), (110, 118, 128)
    colors = dict(window=(223, 228, 234), view=(247, 249, 251), view_alt=(236, 240, 245),
                  button=(233, 237, 242), fg=(27, 36, 48), inactive=(95, 105, 118),
                  sel=(47, 111, 214), sel_fg=(255, 255, 255), link=(32, 90, 200),
                  tooltip=(250, 251, 252), comp=(40, 46, 54), comp_fg=(236, 240, 245),
                  header=(214, 220, 228),
                  wm_bg=(154, 166, 178), wm_fg=(16, 22, 28),
                  wm_bg_inactive=(200, 205, 210), wm_fg_inactive=(90, 96, 104))
    plasma_colors = None

    CHROME = [(0, "#fdfeff"), (.30, "#cfd8e2"), (.48, "#7f8b99"), (.52, "#eef3f8"),
              (.78, "#b2bcc7"), (1, "#5d6876")]
    DULL = [(0, "#f2f3f4"), (.5, "#d3d6da"), (.52, "#e4e6e8"), (1, "#b4b9be")]

    def band_art(self, svg, x, y, w, h, active):
        g = svg.lin(self.CHROME if active else self.DULL)
        out = rect(x, y, w, h, g)
        out += line(x, y + .5, x + w, y + .5, "#ffffff", 1, .9)
        out += line(x, y + h - .5, x + w, y + h - .5, "#3a4450" if active else "#8a9096", 1)
        if active:  # a sky reflection across the horizon line
            out += rect(x, y + h * .5, w, 1.5, "#bfe3ff", extra=' fill-opacity="0.55"')
        return out

    def corner(self, svg, x, y, w, h, active, left):
        g = svg.lin(self.CHROME if active else self.DULL)
        out = path(rounded_top(x, y, w, h, w, left), fill=g)
        out += line(x + (w if left else 0), y + h - .5, x + (0 if left else w), y + h - .5,
                    "#3a4450" if active else "#8a9096", 1)
        return out

    def side(self, svg, x, y, w, h, active, which):
        stops = [(0, "#5d6876"), (.35, "#e9eef3"), (.65, "#b9c3cd"), (1, "#4a5562")] if active else \
                [(0, "#9aa0a6"), (.5, "#e1e4e7"), (1, "#9aa0a6")]
        horizontal = which in ("left", "right")
        g = svg.lin(stops, 0, 0, 1, 0) if horizontal else svg.lin(stops)
        return rect(x, y, w, h, g)

    GEMS = {"close": ("#ff8a8a", "#d10f0f", "#4d0000"), "maximize": ("#8cc4ff", "#0b5bd3", "#001a4d"),
            "restore": ("#8cc4ff", "#0b5bd3", "#001a4d"), "minimize": ("#8affb0", "#00a83c", "#00401a")}

    def button_art(self, svg, x, y, s, kind, state):
        light, mid, dark = self.GEMS.get(kind, ("#e2b8ff", "#7a1fd0", "#2c0050"))
        if "inactive" in state:
            light, mid, dark = "#f4f5f6", "#aab0b7", "#5f666e"
        if state.startswith("hover"):
            light, mid = "#ffffff", light
        cx, cy, r = x + s / 2, y + s / 2, s * .42
        out = ""
        if state.startswith("hover"):
            out += circle(cx, cy, s * .49, mid, ' fill-opacity="0.35"')
        pressed = state.startswith("pressed")
        g = svg.rad([(0, light), (.55, mid), (1, dark)], .5, .72 if pressed else .32, .7)
        out += circle(cx, cy, r, g, ' stroke="#1d232b" stroke-width="0.8" stroke-opacity="0.7"')
        hi = svg.lin([(0, "#ffffff", .95), (1, "#ffffff", 0)])
        out += (f'<ellipse cx="{cx:.2f}" cy="{cy - r * (.25 if pressed else .45):.2f}" rx="{r * .62:.2f}" '
                f'ry="{r * .38:.2f}" fill="{hi}"/>')
        for d in glyph_paths(kind, x, y, s):
            out += path(d, stroke="#ffffff", width=3.2, extra=' stroke-opacity="0.35"')
            out += path(d, stroke=dark, width=1.6)
        return out

    def panel_art(self, svg, eid, x, y, w, h):
        if eid == "center":
            return rect(x, y, w, h, svg.lin([(0, "#f4f7fa"), (.5, "#ccd5de"), (.52, "#e2e8ee"), (1, "#aeb8c3")]))
        if "top" in eid:
            return rect(x, y, w, h, svg.lin([(0, "#6d7987"), (.2, "#ffffff"), (1, "#dfe6ec")]))
        if "bottom" in eid:
            return rect(x, y, w, h, svg.lin([(0, "#9aa5b1"), (1, "#4e5865")]))
        return rect(x, y, w, h, svg.lin([(0, "#6d7987"), (.4, "#ffffff"), (1, "#b9c3cd")],
                                        0, 0, 1, 0) if eid == "left" else
                    svg.lin([(0, "#b9c3cd"), (.6, "#ffffff"), (1, "#6d7987")], 0, 0, 1, 0))

    def wallpaper(self, svg):
        W, H = WALL_W, WALL_H
        svg.body.append(rect(0, 0, W, H, svg.lin([(0, "#020b1f"), (.55, "#0a3f7a"), (1, "#3fb0e6")])))
        svg.body.append(rect(0, H * .62, W, H * .38, svg.lin([(0, "#ffffff", .0), (1, "#bfe9ff", .25)])))
        rnd = random.Random(7)
        blobs = [(780, 760, 330), (1080, 640, 250), (1320, 820, 290), (1580, 700, 200),
                 (1760, 860, 230), (560, 900, 170), (2050, 760, 150), (940, 980, 160)]
        for cx, cy, r in blobs:
            # Dark rim, mirror body, a bright sky highlight: liquid chrome.
            g = svg.rad([(0, "#ffffff"), (.18, "#dbe6f1"), (.45, "#7d8a99"), (.62, "#e9f1f8"),
                         (.85, "#55616f"), (1, "#1a222c")], .5, .5, .5, .38, .3)
            svg.body.append(circle(cx, cy, r, g))
        for cx, cy, r in blobs:
            svg.body.append(f'<ellipse cx="{cx - r * .18:.1f}" cy="{cy - r * .5:.1f}" rx="{r * .42:.1f}" '
                            f'ry="{r * .16:.1f}" fill="#ffffff" fill-opacity="0.55"/>')
        for _ in range(60):
            cx, cy, r = rnd.uniform(200, 2400), rnd.uniform(380, 1300), rnd.uniform(6, 34)
            g = svg.rad([(0, "#ffffff"), (.4, "#aab6c3"), (1, "#28313c")], .5, .5, .5, .38, .3)
            svg.body.append(circle(cx, cy, r, g))
        svg.body.append(rect(0, 0, W, H, svg.rad([(0, "#000000", 0), (1, "#000000", .55)], .5, .45, .75)))


# Neon Arcade: synthwave, glowing tubes and scanlines.
class NeonArcade(Skin):
    id, name = "neon-arcade", "Neon Arcade"
    description = "Glowing magenta and cyan tubes on midnight glass, over a synthwave sunset."
    band, border, edge_top, edge_bottom = 32, 4, 5, 5
    text_active, text_inactive = (255, 120, 235), (130, 105, 170)
    colors = dict(window=(18, 10, 36), view=(11, 6, 24), view_alt=(20, 11, 40), button=(34, 18, 62),
                  fg=(233, 227, 255), inactive=(150, 130, 190), sel=(255, 43, 214), sel_fg=(16, 4, 24),
                  link=(0, 240, 255), visited=(190, 120, 255), tooltip=(26, 12, 52),
                  comp=(8, 2, 20), header=(24, 10, 48),
                  wm_bg=(26, 6, 56), wm_fg=(255, 120, 235),
                  wm_bg_inactive=(18, 10, 36), wm_fg_inactive=(130, 105, 170))
    plasma_colors = None
    tile_panel_center = True
    PINK, CYAN, GOLD = "#ff2bd6", "#00f0ff", "#ffe94a"

    def glow_line(self, x1, y1, x2, y2, color, on=True):
        if not on:
            return line(x1, y1, x2, y2, "#4a3a6a", 1)
        return (line(x1, y1, x2, y2, color, 6, .12) + line(x1, y1, x2, y2, color, 3, .3)
                + line(x1, y1, x2, y2, color, 1.4) + line(x1, y1, x2, y2, "#ffffff", .5, .7))

    def band_art(self, svg, x, y, w, h, active):
        out = rect(x, y, w, h, svg.lin([(0, "#05010f"), (1, "#1c0640" if active else "#120a24")]))
        for k in range(1, int(h), 3):  # scanlines
            out += line(x, y + k + .5, x + w, y + k + .5, "#ffffff", .6, .05)
        out += self.glow_line(x, y + 3, x + w, y + 3, self.CYAN, active)
        out += self.glow_line(x, y + h - 3, x + w, y + h - 3, self.PINK, active)
        return out

    def corner(self, svg, x, y, w, h, active, left):
        return self.band_art(svg, x, y, w, h, active)

    def side(self, svg, x, y, w, h, active, which):
        out = rect(x, y, w, h, "#05010f")
        c = self.PINK if active else "#4a3a6a"
        op = .9 if active else .6
        if which == "left":
            out += line(x + w - 1, y, x + w - 1, y + h, c, 1, op)
        elif which == "right":
            out += line(x + 1, y, x + 1, y + h, c, 1, op)
        elif which == "bottom":
            out += line(x, y + 1, x + w, y + 1, c, 1, op)
        return out

    COL = {"close": "#ff2bd6", "maximize": "#00f0ff", "restore": "#00f0ff", "minimize": "#ffe94a"}

    def button_art(self, svg, x, y, s, kind, state):
        c = self.COL.get(kind, "#b98cff")
        box = (x + 2.5, y + 2.5, s - 5, s - 5)
        out = ""
        if "inactive" in state and not state.startswith(("hover", "pressed")):
            out += rect(*box, "none", 4, ' stroke="#4a3a6a" stroke-width="1"')
            for d in glyph_paths(kind, x, y, s):
                out += path(d, stroke="#6a5a8a", width=1.4)
            return out
        fill, glyph = "none", c
        if state.startswith("hover"):
            fill = c
        if state.startswith("pressed"):
            fill, glyph = c, "#12062a"
        if fill != "none":
            op = "0.25" if state.startswith("hover") else "1"
            out += rect(*box, fill, 4, f' fill-opacity="{op}"')
        for wdt, op in ((5, .12), (3, .3), (1.3, 1)):
            out += rect(*box, "none", 4, f' stroke="{c}" stroke-width="{wdt}" stroke-opacity="{op}"')
        for d in glyph_paths(kind, x, y, s):
            if glyph == c:
                out += path(d, stroke=c, width=4, extra=' stroke-opacity="0.25"')
            out += path(d, stroke=glyph, width=1.6)
        return out

    def panel_art(self, svg, eid, x, y, w, h):
        if eid == "center":
            out = rect(x, y, w, h, "#0b0420")
            for k in range(0, int(h), 3):
                out += line(x, y + k + .5, x + w, y + k + .5, "#ffffff", .6, .05)
            return out
        out = rect(x, y, w, h, "#05010f")
        if eid == "top":
            out += line(x, y + h - 2, x + w, y + h - 2, self.PINK, 4, .25) + line(x, y + h - 2, x + w, y + h - 2, self.PINK, 1.5)
        if eid == "bottom":
            out += line(x, y + 2, x + w, y + 2, self.CYAN, 4, .25) + line(x, y + 2, x + w, y + 2, self.CYAN, 1.5)
        return out

    def wallpaper(self, svg):
        W, H = WALL_W, WALL_H
        hz = 900
        svg.body.append(rect(0, 0, W, hz, svg.lin([(0, "#050112"), (.55, "#2a0a4a"), (1, "#8a1472")])))
        rnd = random.Random(3)
        for _ in range(220):
            svg.body.append(circle(rnd.uniform(0, W), rnd.uniform(0, hz * .6), rnd.uniform(.6, 2.2),
                                   "#ffffff", f' fill-opacity="{rnd.uniform(.3, .9):.2f}"'))
        sx, sy, sr = W / 2, 700, 330
        svg.body.append(circle(sx, sy, sr + 60, svg.rad([(0, "#ff2bd6", .45), (1, "#ff2bd6", 0)])))
        svg.body.append(circle(sx, sy, sr, svg.lin([(0, "#ffe94a"), (.55, "#ff8a3a"), (1, "#ff2bd6")])))
        for k in range(7):  # the sun's stripes, thicker toward the horizon
            yy, gap = sy + 30 + k * 46, 5 + k * 3
            svg.body.append(rect(sx - sr - 2, yy, 2 * sr + 4, gap, "#4a0d5a"))
        mts = [(0, hz), (180, 760), (360, 840), (560, 700), (760, 850), (900, hz)]
        for off in (0, 1660):
            d = "M" + " L".join(f"{px + off},{py}" for px, py in mts) + " Z"
            svg.body.append(path(d, fill="#12002a", stroke=self.PINK, width=3))
        svg.body.append(rect(0, hz, W, H - hz, svg.lin([(0, "#1a0030"), (1, "#05000c")])))
        vx = W / 2
        for k in range(-24, 25):
            svg.body.append(line(vx + k * 18, hz, vx + k * 260, H, self.CYAN, 2, .7))
        z = 1.0
        while True:
            yy = hz + 22 * z * z
            if yy > H:
                break
            svg.body.append(line(0, yy, W, yy, self.CYAN, 2 + z * .2, .75))
            z += .8
        svg.body.append(line(0, hz, W, hz, self.PINK, 4))


# Toxic Slime: dripping goo, hazard stripes, radioactive buttons.
class ToxicSlime(Skin):
    id, name = "toxic-slime", "Toxic Slime"
    description = "Dripping radioactive goo, hazard stripes and glowing waste-barrel buttons."
    band, border, edge_top, edge_bottom = 36, 6, 4, 10
    tile = 64
    text_active, text_inactive = (12, 24, 4), (150, 175, 120)
    colors = dict(window=(28, 38, 20), view=(18, 26, 12), view_alt=(24, 34, 16), button=(42, 58, 26),
                  fg=(217, 255, 176), inactive=(140, 170, 110), sel=(124, 255, 0), sel_fg=(11, 18, 5),
                  link=(190, 255, 60), visited=(160, 220, 80), neutral=(255, 214, 0),
                  tooltip=(36, 50, 22), comp=(12, 18, 6), header=(34, 46, 22),
                  wm_bg=(124, 255, 0), wm_fg=(12, 24, 4),
                  wm_bg_inactive=(40, 54, 28), wm_fg_inactive=(150, 175, 120))
    plasma_colors = None
    GOO = [(0, "#e4ff7a"), (.35, "#8dff1a"), (1, "#3c9a00")]
    MURK = [(0, "#5a6b44"), (1, "#2c3a1e")]

    def drips(self, x, y, w, top, active):
        """Goo along y=top, with drips hanging into the dark strip below."""
        h = self.edge_bottom
        col = "#5fd400" if active else "#34431f"
        d = f"M{x},{y} L{x + w},{y} L{x + w},{y + top} "
        for cx, length, width in ((54, h - 1, 7), (36, h * .45, 5), (18, h * .8, 6), (6, h * .3, 4)):
            px = x + cx * w / 64
            d += (f"L{px + width / 2:.1f},{y + top} Q{px + width / 2:.1f},{y + top + length:.1f} "
                  f"{px:.1f},{y + top + length:.1f} Q{px - width / 2:.1f},{y + top + length:.1f} "
                  f"{px - width / 2:.1f},{y + top} ")
        d += f"L{x},{y + top} Z"
        return path(d, fill=col)

    def band_art(self, svg, x, y, w, h, active):
        top = h - self.edge_bottom
        out = rect(x, y, w, h, "#121a0a")
        out += self.drips(x, y, w, top, active)
        out += rect(x, y, w, top, svg.lin(self.GOO if active else self.MURK))
        if active:
            out += rect(x, y + 2, w, top * .3, "#ffffff", extra=' fill-opacity="0.35"')
            for bx, by, br in ((12, .45, 2.2), (40, .6, 1.6), (52, .35, 1.2)):
                out += circle(x + bx * w / 64, y + top * by, br, "#f4ffb0", ' fill-opacity="0.8"')
        return out

    def corner(self, svg, x, y, w, h, active, left):
        top = h - self.edge_bottom
        out = rect(x, y + top, w, h - top, "#121a0a")
        out += path(rounded_top(x, y, w, top, w, left), fill=svg.lin(self.GOO if active else self.MURK))
        return out

    def hazard(self, x, y, w, h, vertical, active):
        yellow = "#ffd600" if active else "#5a5530"
        out = rect(x, y, w, h, "#141414")
        length = h if vertical else w
        step = length / max(1, round(length / 12))  # whole stripes per tile: it repeats cleanly
        if vertical:  # stripes slanting down the side; the element repeats every h
            for k in range(-2, int(h / step) + 2):
                y0 = y + k * step
                out += path(f"M{x},{y0} L{x + w},{y0 + w} L{x + w},{y0 + w + step / 2} L{x},{y0 + step / 2} Z",
                            fill=yellow)
        else:
            for k in range(-1, int(w / step) + 2):
                x0 = x + k * step
                out += path(f"M{x0},{y} L{x0 + step / 2},{y} L{x0 + step / 2 + h},{y + h} L{x0 + h},{y + h} Z",
                            fill=yellow)
        return out

    def side(self, svg, x, y, w, h, active, which):
        return self.hazard(x, y, w, h, which in ("left", "right"), active)

    BARREL = {"close": ("#ffe08a", "#ff6a00", "#5a1a00"), "minimize": ("#fff6a0", "#ffd600", "#5a4a00"),
              "maximize": ("#f0ffb0", "#7cff00", "#1f4a00"), "restore": ("#f0ffb0", "#7cff00", "#1f4a00")}

    def button_art(self, svg, x, y, s, kind, state):
        light, mid, dark = self.BARREL.get(kind, ("#d8ffd0", "#3fd17a", "#0b3a1a"))
        if "inactive" in state and not state.startswith(("hover", "pressed")):
            light, mid, dark = "#7a8a62", "#4a5a3a", "#1e2614"
        cx, cy, r = x + s / 2, y + s / 2, s * .43
        out = ""
        if state.startswith("hover"):
            out += circle(cx, cy, s * .5, mid, ' fill-opacity="0.45"')
            light = "#ffffff"
        pressed = state.startswith("pressed")
        out += circle(cx, cy, r, svg.rad([(0, light), (.6, mid), (1, dark)], .5, .62 if pressed else .35, .65),
                      ' stroke="#0b1205" stroke-width="1"')
        out += (f'<ellipse cx="{cx:.1f}" cy="{cy - r * .5:.1f}" rx="{r * .55:.1f}" ry="{r * .25:.1f}" '
                f'fill="#ffffff" fill-opacity="0.45"/>')
        if kind == "close":
            out += trefoil(cx, cy + .5, r * .62, "#1a0800")
        else:
            for dd in glyph_paths(kind, x, y, s):
                out += path(dd, stroke="#0b1205", width=2)
        return out

    def panel_art(self, svg, eid, x, y, w, h):
        if eid == "top":
            out = rect(x, y, w, h, "#121a0a") + rect(x, y, w, h * .55, svg.lin(self.GOO))
            for cx in (.2, .65):
                px = x + cx * w
                out += path(f"M{px - 3:.1f},{y + h * .5:.1f} Q{px - 3:.1f},{y + h:.1f} {px:.1f},{y + h:.1f} "
                            f"Q{px + 3:.1f},{y + h:.1f} {px + 3:.1f},{y + h * .5:.1f} Z", fill="#5fd400")
            return out
        if eid in ("topleft", "topright"):
            return rect(x, y, w, h, "#121a0a") + rect(x, y, w, h * .55, svg.lin(self.GOO))
        if eid == "center":
            return rect(x, y, w, h, svg.lin([(0, "#1c2a10"), (1, "#0d1407")]))
        return rect(x, y, w, h, "#0d1407")

    def wallpaper(self, svg):
        W, H = WALL_W, WALL_H
        svg.body.append(rect(0, 0, W, H, svg.rad([(0, "#2c5212"), (.6, "#0f1f06"), (1, "#040802")], .5, .55, .8)))
        svg.body.append(trefoil(W / 2, H * .55, 520, "#7cff00", .07))
        rnd = random.Random(11)
        for _ in range(140):
            cx, cy, r = rnd.uniform(0, W), rnd.uniform(200, H), rnd.uniform(8, 70)
            g = svg.rad([(0, "#eaff9a", .95), (.5, "#7cff00", .55), (1, "#2c6a00", .1)], .5, .5, .5, .4, .35)
            svg.body.append(circle(cx, cy, r, g))
            svg.body.append(circle(cx - r * .3, cy - r * .35, r * .18, "#ffffff", ' fill-opacity="0.55"'))
        # Goo pouring over the top edge.
        d = f"M0,0 L{W},0 L{W},90 "
        x = W
        while x > 0:
            wdt = rnd.uniform(40, 140)
            length = rnd.choice([0, 0, 40, 90, 180, 320])
            px = x - wdt / 2
            d += (f"L{x:.0f},90 L{px + 14:.0f},90 Q{px + 14:.0f},{90 + length:.0f} {px:.0f},{90 + length:.0f} "
                  f"Q{px - 14:.0f},{90 + length:.0f} {px - 14:.0f},90 ")
            x -= wdt
        d += "L0,90 Z"
        svg.body.append(path(d, fill=svg.lin([(0, "#c8ff4a"), (1, "#4fae00")])))
        svg.body.append(rect(0, 0, W, 34, "#ffffff", extra=' fill-opacity="0.25"'))


# Rich Mahogany: 1970s wood paneling and brass.
class RichMahogany(Skin):
    id, name = "rich-mahogany", "Rich Mahogany"
    description = "Polished 1970s wood paneling, brass knobs and a groovy sunset stripe."
    band, border = 30, 6
    tile = 200
    text_active, text_inactive = (250, 232, 196), (238, 222, 196)
    title_align = "Left"
    colors = dict(window=(239, 226, 200), window_alt=(232, 216, 186), view=(251, 245, 232),
                  view_alt=(244, 235, 216), button=(230, 214, 184), fg=(58, 36, 20),
                  inactive=(130, 100, 70), sel=(184, 134, 43), sel_fg=(255, 250, 235),
                  link=(140, 60, 20), visited=(110, 50, 70), tooltip=(74, 34, 16), tooltip_fg=(247, 231, 196),
                  comp=(74, 34, 16), comp_fg=(247, 231, 196), header=(226, 208, 174),
                  wm_bg=(106, 50, 25), wm_fg=(250, 232, 196),
                  wm_bg_inactive=(150, 110, 80), wm_fg_inactive=(230, 210, 180))
    # The taskbar is dark wood, so its text is light.
    plasma_colors = dict(colors, window=(84, 40, 18), window_alt=(84, 40, 18), fg=(247, 231, 196),
                         inactive=(200, 170, 130), view=(70, 32, 14), view_alt=(76, 36, 16),
                         button=(110, 56, 26), header=(84, 40, 18), link=(240, 190, 90),
                         tooltip=(70, 32, 14))
    tile_panel_center = True
    BRASS = [(0, "#fff1b8"), (.45, "#d9a93e"), (1, "#7a5212")]

    def wood(self, svg, x, y, w, h, active, horizontal=True, seed=1):
        base = [(0, "#6e3317"), (.5, "#8a4220"), (1, "#4d2210")] if active else \
               [(0, "#8a6a55"), (.5, "#9c7c66"), (1, "#6e5444")]
        out = rect(x, y, w, h, svg.lin(base) if horizontal else svg.lin(base, 0, 0, 1, 0))
        rnd = random.Random(seed)
        span, depth = (w, h) if horizontal else (h, w)
        for k in range(int(depth / 2.2)):
            amp, ph = rnd.uniform(.3, 1.4), rnd.uniform(0, 6.28)
            # Strokes stay inside the element (Qt counts their width in its size).
            off = min(max(1 + k * 2.2 + rnd.uniform(-.4, .4), amp + .5), depth - amp - .5)
            pts = []
            for i in range(0, 9):
                t = i / 8
                along = .8 + t * (span - 1.6)
                across = off + amp * math.sin(ph + t * 6.28)  # one full wave per tile: seamless
                pts.append((x + along, y + across) if horizontal else (x + across, y + along))
            d = "M" + " L".join(f"{px:.1f},{py:.1f}" for px, py in pts)
            col = "#2e1206" if k % 2 else "#b0602e"
            out += path(d, stroke=col, width=.7, extra=f' stroke-opacity="{.45 if k % 2 else .25}"')
        return out

    def band_art(self, svg, x, y, w, h, active):
        out = self.wood(svg, x, y, w, h - 3, active)
        out += rect(x, y + h - 3, w, 3, svg.lin(self.BRASS if active else [(0, "#c8b89a"), (1, "#7a6a50")]))
        out += line(x, y + .5, x + w, y + .5, "#ffd7a8", 1, .35)
        return out

    def corner(self, svg, x, y, w, h, active, left):
        g = svg.lin([(0, "#6e3317"), (1, "#4d2210")] if active else [(0, "#8a6a55"), (1, "#6e5444")])
        out = path(rounded_top(x, y, w, h - 3, w, left), fill=g)
        out += rect(x, y + h - 3, w, 3, svg.lin(self.BRASS if active else [(0, "#c8b89a"), (1, "#7a6a50")]))
        return out

    def side(self, svg, x, y, w, h, active, which):
        vertical = which in ("left", "right")
        out = self.wood(svg, x, y, w, h, active, horizontal=not vertical, seed=5)
        stops = self.BRASS if active else [(0, "#c8b89a"), (1, "#7a6a50")]
        trim = svg.lin(stops, 0, 0, 1, 0) if vertical else svg.lin(stops)
        if which == "left":
            out += rect(x + w - 2, y, 2, h, trim)
        elif which == "right":
            out += rect(x, y, 2, h, trim)
        elif which == "bottom":
            out += rect(x, y, w, 2, trim)
        return out

    def button_art(self, svg, x, y, s, kind, state):
        cx, cy = x + s / 2, y + s / 2
        dull = "inactive" in state and not state.startswith(("hover", "pressed"))
        stops = [(0, "#e6d6b0"), (.5, "#a8946a"), (1, "#5a4a30")] if dull else self.BRASS
        if state.startswith("hover"):
            stops = [(0, "#ffffff"), (.4, "#f2c552"), (1, "#8a5e14")]
        pressed = state.startswith("pressed")
        out = circle(cx, cy, s * .46, "#3a2408", ' fill-opacity="0.5"')
        out += circle(cx, cy, s * .42, svg.rad(stops, .5, .3, .7),
                      ' stroke="#5a3a08" stroke-width="1.6" stroke-dasharray="1.2,1.2"')
        out += circle(cx, cy, s * .3, svg.lin(list(reversed(stops)) if pressed else stops),
                      ' stroke="#5a3a08" stroke-width="0.6"')
        for dd in glyph_paths(kind, x, y + .3, s):
            out += path(dd, stroke="#fff6d8", width=1.6, extra=' stroke-opacity="0.6"')
        for dd in glyph_paths(kind, x, y - .4, s):
            out += path(dd, stroke="#3a2408", width=1.5)
        return out

    def panel_art(self, svg, eid, x, y, w, h):
        if eid == "center":
            return self.wood(svg, x, y, w, h, True, seed=9)
        vertical = eid in ("left", "right")
        return rect(x, y, w, h, svg.lin(self.BRASS, 0, 0, 1, 0) if vertical else svg.lin(self.BRASS))

    def wallpaper(self, svg):
        W, H = WALL_W, WALL_H
        board = 320
        for i in range(W // board + 1):
            x = i * board
            svg.body.append(self.wood(svg, x, 0, board, H, True, horizontal=False, seed=20 + i))
            svg.body.append(rect(x, 0, 4, H, "#1e0a02", extra=' fill-opacity="0.8"'))
            svg.body.append(rect(x + 4, 0, 2, H, "#c8763e", extra=' fill-opacity="0.35"'))
        # A sunset stripe sweeping across: four bands, '70s style.
        for k, col in enumerate(("#f2e3c0", "#e0a526", "#d9641e", "#8a3b12")):
            off = k * 70
            d = (f"M-50,{1050 + off} C700,{1050 + off} 900,{520 + off} 1500,{520 + off} "
                 f"S2300,{230 + off} 2700,{230 + off}")
            svg.body.append(path(d, stroke=col, width=62))
        svg.body.append(rect(0, 0, W, H, svg.rad([(0, "#000000", 0), (1, "#000000", .45)], .5, .5, .75)))


SKINS = [MoltenChrome(), NeonArcade(), ToxicSlime(), RichMahogany()]

if __name__ == "__main__":
    for skin in SKINS:
        skin.write()
        print("wrote", OUT / skin.id)
