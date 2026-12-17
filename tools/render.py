#!/usr/bin/env python3
"""Renders each bundled skin's wallpaper.svg to wallpaper.jpg, and its
preview.png: a desktop with a window and the taskbar, drawn from the skin's
own theme files with Qt's SVG renderer, cut into frames the way KDE does.
Needs PyQt6 (any machine: `uv run --with PyQt6 tools/render.py`).

Also checks the themes: every element KDE asks for is there, with the size
the theme's layout expects. README "The bundled skins".
"""
import configparser
import sys
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter
from PyQt6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parent.parent
PW, PH = 960, 600
FRAME = ("topleft", "top", "topright", "left", "center", "right", "bottomleft", "bottom", "bottomright")


def color(text):
    return QColor(*[int(v) for v in text.split(",")[:3]])


class Frame:
    """A KDE frame SVG (FrameSvg): corners, repeating edges, a center."""

    def __init__(self, path, prefix=""):
        self.r = QSvgRenderer(str(path))
        self.p = prefix + "-" if prefix else ""
        missing = [e for e in FRAME if not self.r.elementExists(self.p + e)]
        if missing:
            raise SystemExit(f"{path}: missing {', '.join(self.p + m for m in missing)}")
        self.size = {e: self.r.boundsOnElement(self.p + e).size() for e in FRAME}
        odd = [f"{self.p}{e} {s.width()}x{s.height()}" for e, s in self.size.items()
               if s.width() != int(s.width()) or s.height() != int(s.height())]
        if odd:  # something drawn past the element's rect: KDE would squeeze it
            raise SystemExit(f"{path}: elements not a whole size: {', '.join(odd)}")
        self.tile_center = self.r.elementExists("hint-tile-center")

    def draw(self, qp, rect, borders=("left", "top", "right", "bottom")):
        s = self.size
        L = s["left"].width() if "left" in borders else 0
        R = s["right"].width() if "right" in borders else 0
        T = s["top"].height() if "top" in borders else 0
        B = s["bottom"].height() if "bottom" in borders else 0
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        self.fill(qp, "center", QRectF(x + L, y + T, w - L - R, h - T - B), self.tile_center)
        if T:
            self.fill(qp, "top", QRectF(x + L, y, w - L - R, T), True)
            if L:
                self.el(qp, "topleft", QRectF(x, y, L, T))
            if R:
                self.el(qp, "topright", QRectF(x + w - R, y, R, T))
        if B:
            self.fill(qp, "bottom", QRectF(x + L, y + h - B, w - L - R, B), True)
            if L:
                self.el(qp, "bottomleft", QRectF(x, y + h - B, L, B))
            if R:
                self.el(qp, "bottomright", QRectF(x + w - R, y + h - B, R, B))
        if L:
            self.fill(qp, "left", QRectF(x, y + T, L, h - T - B), True)
        if R:
            self.fill(qp, "right", QRectF(x + w - R, y + T, R, h - T - B), True)

    def el(self, qp, name, rect):
        self.r.render(qp, self.p + name, rect)

    def fill(self, qp, name, rect, tile):
        if rect.width() <= 0 or rect.height() <= 0:
            return
        if not tile:
            self.el(qp, name, rect)
            return
        tw, th = self.size[name].width(), self.size[name].height()
        qp.save()
        qp.setClipRect(rect)
        horizontal = name in ("top", "bottom")
        vertical = name in ("left", "right")
        y = rect.y()
        while y < rect.bottom():
            x = rect.x()
            while x < rect.right():
                w = rect.width() if vertical else tw
                h = rect.height() if horizontal else th
                self.el(qp, name, QRectF(x, y, w, h))
                x += w
            y += rect.height() if horizontal else th
        qp.restore()


def check_buttons(theme):
    for f in sorted(theme.glob("*.svg")):
        if f.name == "decoration.svg":
            continue
        r = QSvgRenderer(str(f))
        for state in ("active", "hover", "pressed", "inactive"):
            if not r.elementExists(f"{state}-center"):
                raise SystemExit(f"{f}: no {state}-center")


def render(skin):
    d = ROOT / "skins" / skin
    theme = next((d / "aurorae").iterdir())
    plasma = next((d / "plasma").iterdir())
    rc = configparser.ConfigParser()
    rc.read(theme / f"{theme.name}rc")
    lay, gen = rc["Layout"], rc["General"]
    band = int(lay["TitleEdgeTop"]) + int(lay["TitleHeight"]) + int(lay["TitleEdgeBottom"])
    deco = Frame(theme / "decoration.svg", "decoration")
    deco_inactive = Frame(theme / "decoration.svg", "decoration-inactive")
    for f in (deco, deco_inactive):
        want = {"top": ("height", band), "left": ("width", int(lay["BorderLeft"])),
                "right": ("width", int(lay["BorderRight"])), "bottom": ("height", int(lay["BorderBottom"]))}
        for el, (dim, value) in want.items():
            got = getattr(f.size[el], dim)()
            if got != value:
                raise SystemExit(f"{theme}: {f.p}{el} {dim} {got}, the layout says {value}")
    check_buttons(theme)
    panel = Frame(plasma / "widgets" / "panel-background.svg")
    scheme = configparser.ConfigParser(interpolation=None)
    scheme.read(next((d / "colors").glob("*.colors")))
    pcolors = configparser.ConfigParser(interpolation=None)
    pcolors.read(plasma / "colors")

    wall = d / "wallpaper.svg"
    if wall.exists():
        img = QImage(2560, 1440, QImage.Format.Format_RGB32)
        qp = QPainter(img)
        qp.setRenderHint(QPainter.RenderHint.Antialiasing)
        QSvgRenderer(str(wall)).render(qp)
        qp.end()
        img.save(str(d / "wallpaper.jpg"), "JPG", 90)
        wall.unlink()

    out = QImage(PW, PH, QImage.Format.Format_ARGB32)
    qp = QPainter(out)
    qp.setRenderHint(QPainter.RenderHint.Antialiasing)
    qp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    qp.drawImage(QRectF(0, 0, PW, PH), QImage(str(d / "wallpaper.jpg")))

    def window(x, y, w, h, frame, active, title):
        B = int(lay["BorderLeft"])
        frame.draw(qp, QRectF(x, y, w, h))
        client = QRectF(x + B, y + band, w - 2 * B, h - band - int(lay["BorderBottom"]))
        win = scheme["Colors:Window"]
        view = scheme["Colors:View"]
        qp.fillRect(client, color(win["BackgroundNormal"]))
        side = QRectF(client.x(), client.y(), client.width() * .3, client.height())
        qp.fillRect(side, color(win["BackgroundAlternate"]))
        main = QRectF(side.right() + 8, client.y() + 8, client.right() - side.right() - 16, client.height() - 16)
        qp.fillRect(main, color(view["BackgroundNormal"]))
        sel = scheme["Colors:Selection"]
        qp.fillRect(QRectF(main.x() + 6, main.y() + 34, main.width() - 12, 22), color(sel["BackgroundNormal"]))
        qp.setFont(QFont("Helvetica", 11))
        for i in range(6):
            row = QRectF(main.x() + 14, main.y() + 10 + i * 24, main.width() - 28, 20)
            qp.setPen(color(sel["ForegroundNormal"] if i == 1 else view["ForegroundNormal"]))
            qp.drawText(row, Qt.AlignmentFlag.AlignVCenter, ["Groovy.mp3", "Selected file.txt", "Notes",
                                                              "Photos", "Taxes 1979", "README"][i])
        qp.setPen(color(win["ForegroundNormal"]))
        for i, label in enumerate(("Home", "Desktop", "Music", "Trash")):
            qp.drawText(QRectF(side.x() + 12, side.y() + 12 + i * 24, side.width() - 20, 20),
                        Qt.AlignmentFlag.AlignVCenter, label)
        # Title and buttons.
        bw, bh = int(lay["ButtonWidth"]), int(lay["ButtonHeight"])
        by = y + int(lay["TitleEdgeTop"]) + int(lay["ButtonMarginTop"])
        bx = x + w - B - int(lay["TitleEdgeRight"]) - bw
        state = "active" if active else "inactive"
        for kind in ("close", "maximize", "minimize"):
            QSvgRenderer(str(theme / f"{kind}.svg")).render(qp, f"{state}-center", QRectF(bx, by, bw, bh))
            bx -= bw + int(lay["ButtonSpacing"])
        qp.setPen(color(gen["ActiveTextColor" if active else "InactiveTextColor"]))
        f = QFont("Helvetica", 11)
        f.setBold(True)
        qp.setFont(f)
        align = Qt.AlignmentFlag.AlignLeft if gen.get("TitleAlignment") == "Left" else Qt.AlignmentFlag.AlignHCenter
        qp.drawText(QRectF(x + B + 12, y + int(lay["TitleEdgeTop"]), w - 2 * B - 3 * (bw + 4) - 24,
                           int(lay["TitleHeight"])), align | Qt.AlignmentFlag.AlignVCenter, title)

    window(60, 70, 470, 300, deco_inactive, False, "Inactive window")
    window(300, 150, 560, 340, deco, True, "Home - Dolphin")

    ph = 44
    panel.draw(qp, QRectF(0, PH - ph, PW, ph), borders=("top",))
    pc = pcolors["Colors:Window"]
    qp.setPen(color(pc["ForegroundNormal"]))
    qp.setFont(QFont("Helvetica", 12))
    qp.drawText(QRectF(PW - 120, PH - ph, 100, ph), Qt.AlignmentFlag.AlignCenter, "4:20 PM")
    for i in range(5):
        qp.setBrush(color(pc["ForegroundNormal"]))
        qp.setOpacity(.8)
        qp.drawRoundedRect(QRectF(16 + i * 46, PH - ph + 10, 28, 28), 6, 6)
        qp.setOpacity(1)
    qp.end()
    out.save(str(d / "preview.png"))
    print("rendered", d)


if __name__ == "__main__":
    app = QGuiApplication(sys.argv[:1] + ["-platform", "offscreen"])
    for skin in sys.argv[1:] or sorted(p.name for p in (ROOT / "skins").iterdir() if p.is_dir()):
        render(skin)
