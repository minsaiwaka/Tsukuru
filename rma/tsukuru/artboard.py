"""Free placement in game coordinates, with a separate, non-exported reference plane."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QColor, QFont, QPen
from PySide6.QtWidgets import QWidget
from .composition import defaults, INTERACTIVE


def regions(im):
    """Find enclosed light regions on a high-contrast wireframe. Only suggests boxes."""
    from PIL import Image, ImageFilter

    im = im.copy()
    im.thumbnail((408, 312))
    bg = Image.new("L", im.size, 255)
    bg.paste(im.convert("L"), mask=im.getchannel("A"))
    w, h = bg.size
    levels = bg.histogram()
    if sum(levels[:125]) > w * h / 2:
        bg = bg.point(lambda v: 255 - v)
    pixels = bytearray(
        bg.filter(ImageFilter.MinFilter(3))
        .point(lambda v: 255 if v > 165 else 0)
        .tobytes()
    )
    ans = []
    for i, value in enumerate(pixels):
        if not value:
            continue
        pixels[i] = 0
        stack = [i]
        left = right = i % w
        top = bottom = i // w
        n = 0
        while stack:
            j = stack.pop()
            x = j % w
            y = j // w
            n += 1
            if x < left:
                left = x
            if x > right:
                right = x
            if y < top:
                top = y
            if y > bottom:
                bottom = y
            for k in (j - 1, j + 1, j - w, j + w):
                if 0 <= k < len(pixels) and pixels[k]:
                    pixels[k] = 0
                    stack.append(k)
        dx = right - left + 1
        dy = bottom - top + 1
        if (
            left
            and top
            and right < w - 1
            and bottom < h - 1
            and dx >= w * 0.07
            and dy >= h * 0.038
            and 1.3 < dx / dy < 14
            and dx * dy < w * h * 0.18
            and n > 0.58 * dx * dy
        ):
            ans.append((left, top, dx, dy))
    return sorted(ans, key=lambda r: r[1])[:24]


def bounds(row):
    return QRectF(row["x"], row["y"], row["w"], row["h"])


class Artboard(QWidget):
    def __init__(self, d):
        super().__init__()
        self.d = d
        self.setMinimumSize(334, 260)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.drag = None
        self.hit = None
        self.drawing = None
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.d.import_file(event.mimeData().urls()[0].toLocalFile(), reference=True)
        event.acceptProposedAction()

    def coords(self):
        z = min((self.width() - 24) / 816, (self.height() - 24) / 624)
        return z, QPointF((self.width() - 816 * z) / 2, (self.height() - 624 * z) / 2)

    def point(self, event):
        z, origin = self.coords()
        at = (event.position() - origin) / z
        return QPointF(max(0, min(816, at.x())), max(0, min(624, at.y())))

    def pick(self, at, buttons=False):
        for i in reversed(range(len(self.d.rows))):
            v = self.d.rows[i]
            if buttons and v["kind"] not in INTERACTIVE:
                continue
            if bounds(v).contains(at):
                return i
        return -1

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            self.paint(p)
        finally:
            p.end()

    def paint(self, p):
        d = self.d
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#efeee9"))
        p.drawRoundedRect(self.rect(), 10, 10)
        z, origin = self.coords()
        p.translate(origin)
        p.scale(z, z)
        full = QRectF(0, 0, 816, 624)
        p.setClipRect(full)
        p.fillRect(full, QColor("#141b20") if d.scene == "start" else QColor("#484a46"))
        preview = d.preview.isChecked()
        for i, r in enumerate(d.rows):
            v = defaults(r)
            kind = v["kind"]
            box = bounds(v)
            p.save()
            p.setOpacity(v["alpha"] / 255)
            p.setPen(Qt.NoPen)
            on = preview and self.hit == i
            image = d.image((v.get("focusPicture") if on else None) or v.get("picture"))
            if image is not None:
                p.drawPixmap(box, image, QRectF(image.rect()))
            elif kind in ("button", "panel", "message"):
                p.setBrush(QColor(v["focus"] if on else v["fill"]))
                p.drawRoundedRect(box, v["radius"], v["radius"])
            if kind in ("text", "button", "message"):
                font = QFont(self.font())
                font.setPixelSize(v["size"])
                font.setBold(v["bold"])
                p.setFont(font)
                p.setPen(QColor(v["ink"]))
                if kind == "message":
                    p.drawText(
                        box.adjusted(18, 18, -18, -12),
                        Qt.AlignLeft | Qt.AlignTop,
                        d.example.text(),
                    )
                else:
                    label = (v["text"] or d.names.get(v.get("action"), "")).replace(
                        "{title}", d.p.title
                    )
                    for tag, val in (
                        ("{gold}", "1,260"),
                        ("{hp}", "248 / 320"),
                        ("{actor}", d.L("主角", "Hero")),
                        ("{map}", d.L("港口", "Harbor")),
                    ):
                        label = label.replace(tag, val)
                    align = {
                        "left": Qt.AlignLeft,
                        "right": Qt.AlignRight,
                        "center": Qt.AlignHCenter,
                    }[v["align"]]
                    p.drawText(box, align | Qt.AlignVCenter, label)
            if kind == "hotspot" or on and image is not None:
                if not preview or (on and not v.get("focusPicture")):
                    p.setPen(
                        QPen(
                            QColor(v["focus"] if on else "#5ee7c4"),
                            3 if on else 1.5 / z,
                            Qt.SolidLine if on else Qt.DashLine,
                        )
                    )
                    p.setBrush(Qt.NoBrush if preview else QColor(103, 237, 188, 34))
                    p.drawRoundedRect(box, v["radius"], v["radius"])
            p.restore()
        if not preview:
            ref = d.refs.get(d.scene)
            if ref:
                pm = d.image(ref["picture"])
                if pm:
                    p.save()
                    p.setOpacity(ref["alpha"] / 100)
                    p.drawPixmap(bounds(ref), pm, QRectF(pm.rect()))
                    p.restore()
            if d.grid.isChecked():
                p.setPen(QPen(QColor(145, 158, 164, 75), 0))
                for x in range(0, 817, 24):
                    p.drawLine(x, 0, x, 624)
                for y in range(0, 625, 24):
                    p.drawLine(0, y, 816, y)
            if self.drawing is not None or d.selected is not None:
                box = self.drawing if self.drawing is not None else bounds(d.selected)
                p.setPen(QPen(QColor("#69d6bf"), 1.7 / z))
                p.setBrush(Qt.NoBrush)
                p.drawRect(box)
                n = 8 / z
                p.fillRect(
                    QRectF(box.right() - n, box.bottom() - n, n, n), QColor("#fdfcf7")
                )
            if not d.rows and not ref:
                p.setPen(QColor("#c8c8c0"))
                font = QFont(self.font())
                font.setPixelSize(22)
                p.setFont(font)
                p.drawText(
                    full,
                    Qt.AlignCenter,
                    d.L("拖入参考图，或添加图层", "Drop a reference or add a layer"),
                )

    def mousePressEvent(self, e):
        d = self.d
        if e.button() != Qt.LeftButton:
            return
        point = self.point(e)
        self.setFocus()
        if d.preview.isChecked():
            self.hit = self.pick(point, True)
            d.message.setText(
                d.names[d.rows[self.hit]["action"]] if self.hit >= 0 else ""
            )
            self.update()
            return
        if d.draw.isChecked():
            self.drag = ("draw", point, None)
            self.drawing = QRectF(point, point)
            return
        v = d.selected
        if (
            v
            and (point - bounds(v).bottomRight()).manhattanLength()
            < 18 / self.coords()[0]
        ):
            self.drag = ("resize", point, v.copy())
            return
        i = self.pick(point)
        d.select(i)
        if i >= 0:
            self.drag = ("move", point, d.selected.copy())

    def mouseMoveEvent(self, e):
        d = self.d
        at = self.point(e)
        if d.preview.isChecked():
            self.hit = self.pick(at, True)
            self.setCursor(Qt.PointingHandCursor if self.hit >= 0 else Qt.ArrowCursor)
            self.update()
            return
        if not self.drag:
            resize = (
                d.selected
                and (at - bounds(d.selected).bottomRight()).manhattanLength()
                < 18 / self.coords()[0]
            )
            self.setCursor(
                Qt.CrossCursor
                if d.draw.isChecked()
                else Qt.SizeFDiagCursor
                if resize
                else Qt.OpenHandCursor
                if self.pick(at) >= 0
                else Qt.ArrowCursor
            )
            return
        action, start, base = self.drag
        if action == "draw":
            self.drawing = QRectF(start, at).normalized()
            self.update()
            return
        if not d.selected:
            return
        dx, dy = round(at.x() - start.x()), round(at.y() - start.y())
        k, l = ("x", "y") if action == "move" else ("w", "h")
        snap = 8 if d.grid.isChecked() else 1
        if dx or dy:
            d.remember("drag")
            d.selected.update(
                {
                    k: round((base[k] + dx) / snap) * snap,
                    l: round((base[l] + dy) / snap) * snap,
                }
            )
            d.clamp(action == "resize")
            d.sync_geometry()
            self.update()

    def mouseReleaseEvent(self, e):
        if self.drawing is not None:
            b = self.drawing.toAlignedRect()
            self.drawing = None
            if b.width() >= 16 and b.height() >= 16:
                self.d.add("hotspot", x=b.x(), y=b.y(), w=b.width(), h=b.height())
                self.d.draw.setChecked(False)
        self.drag = None
        self.d.coalesce = None
        self.update()

    def keyPressEvent(self, e):
        d = self.d
        delta = {
            Qt.Key_Left: (-1, 0),
            Qt.Key_Right: (1, 0),
            Qt.Key_Up: (0, -1),
            Qt.Key_Down: (0, 1),
        }
        if e.key() == Qt.Key_Delete:
            d.remove()
            return
        if e.key() in delta and d.selected:
            step = 10 if e.modifiers() & Qt.ShiftModifier else 1
            d.remember("nudge")
            dx, dy = delta[e.key()]
            d.selected["x"] += dx * step
            d.selected["y"] += dy * step
            d.clamp()
            d.sync_geometry()
            self.update()
            return
        super().keyPressEvent(e)
