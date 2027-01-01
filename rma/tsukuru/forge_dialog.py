"""Optional MV/MZ walk-cycle workshop. No model service or network is used."""

from pathlib import Path

from PySide6.QtCore import QRect, Qt, QTimer, QSize
from PySide6.QtGui import QPainter, QPixmap, QColor, QIcon, QPen
from PySide6.QtWidgets import (
    QWidget,
    QDialog,
    QMenu,
    QFileDialog,
    QColorDialog,
    QVBoxLayout,
    QCheckBox,
)

from .sprite_art import PRESETS, render
from .sprite_forge import (
    WALK,
    filename,
    frame_size,
    normalize,
    png,
    report,
    source,
    split,
    snapshot,
    export_pack,
)
from .store import atomic
from .widgets import label, row, box, btn, line, choose, spin


def pixmap(image):
    p = QPixmap()
    p.loadFromData(png(image), "PNG")
    return p


class WalkBoard(QWidget):
    """Nearest-neighbour playback and a clickable 3 x 4 contact sheet."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(396, 292)
        self.frames = []
        self.cells = []
        self.direction = 0
        self.phase = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.step)
        self.timer.start(150)
        self.setCursor(Qt.PointingHandCursor)

    def load(self, sheet):
        self.frames = [pixmap(im) for im in split(sheet)] if sheet else []
        self.update()

    def step(self):
        self.phase = (self.phase + 1) % 4
        self.update()

    def mousePressEvent(self, event):
        for i, rect in enumerate(self.cells):
            if rect.contains(event.position().toPoint()):
                self.direction = i // 3
                self.phase = WALK.index(i % 3)
                self.update()
                break

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#18232f"))
        p.drawRoundedRect(self.rect(), 14, 14)
        self.cells = []
        if not self.frames:
            return
        w, h = self.width(), self.height()
        k = WALK[self.phase] + 3 * self.direction

        def draw(i, rect):
            im = self.frames[i]
            size = im.size().scaled(rect.size(), Qt.KeepAspectRatio)
            dest = QRect(0, 0, size.width(), size.height())
            dest.moveCenter(rect.center())
            p.drawPixmap(dest, im)

        grid = min((h - 52) // 4, (w - 60) // 6)
        divider = w - 3 * grid - 42
        cx = divider // 2 + 4
        cy = h // 2
        p.setPen(QPen(QColor("#344252"), 1))
        p.drawLine(divider, 22, divider, h - 22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#202f3d"))
        radius = min(divider - 30, h - 85) // 2
        p.drawEllipse(cx - radius, cy - radius, 2 * radius, 2 * radius)
        s = min(divider - 28, h - 98)
        p.setBrush(QColor("#111a24"))
        p.drawEllipse(cx - s // 3, cy + s // 2 - 7, 2 * s // 3, 12)
        draw(k, QRect(cx - s // 2, cy - s // 2 - 3, s, s))
        p.setPen(QColor("#a3bcd2"))
        p.drawText(
            QRect(0, h - 46, divider + 6, 30),
            Qt.AlignCenter,
            ("↓", "←", "→", "↑")[self.direction]
            + "    "
            + str(WALK[self.phase] + 1)
            + " / 3",
        )
        for i in range(12):
            r, c = divmod(i, 3)
            area = QRect(
                divider + 18 + c * grid,
                (h - 4 * grid) // 2 + r * grid,
                grid - 4,
                grid - 4,
            )
            self.cells.append(area)
            p.setBrush(QColor("#354c5b" if k == i else "#23313f"))
            if k == i:
                p.setPen(QPen(QColor("#83dfc6"), 2))
            else:
                p.setPen(Qt.NoPen)
            p.drawRoundedRect(area, 6, 6)
            draw(i, area.adjusted(4, 4, -4, -4))


class ForgeDialog(QDialog):
    def __init__(self, w, fields=None, editor=None):
        super().__init__(editor or w)
        self.w = w
        self.p = w.e.project
        self.rev = self.p.rev
        self.editor = editor
        self.L = L = w.L
        self.setWindowTitle(L("行走图工坊", "Sprite Forge"))
        self.setAcceptDrops(True)
        self.resize(888, 564)
        self.setMinimumSize(790, 494)
        self.board = WalkBoard()
        self.external = None
        self.sheet = None
        self.loading = True
        self.setAttribute(
            Qt.WA_DeleteOnClose, not w.testAttribute(Qt.WA_DontShowOnScreen)
        )
        if w.testAttribute(Qt.WA_DontShowOnScreen):
            self.setAttribute(Qt.WA_DontShowOnScreen)
        fields = fields or {}
        opts = fields.get("forge", {})
        self.name = line(L("文件名", "File name"))
        self.name.setMaxLength(48)
        self.name.setText(fields.get("name") or self.free_name("Walker"))
        self.status = label("", "muted")
        self.status.setWordWrap(True)
        self.meta = label("", "mono")
        self.name.textChanged.connect(self.validate)
        self.buttons = {}
        self.color_buttons = {}
        self.appearance = {}
        self.colors = {}
        self.presets = []
        for key, zh, en in zip(
            PRESETS,
            ("信使", "游侠", "法师", "水手"),
            ("Courier", "Ranger", "Mage", "Sailor"),
        ):
            b = btn("", lambda k=key: self.preset(k), "tab")
            b.setIcon(QIcon(pixmap(render(PRESETS[key], 48, 48).crop((48, 0, 96, 48)))))
            b.setIconSize(QSize(44, 44))
            b.setToolTip(L(zh, en))
            b.setAccessibleName(L(zh, en))
            b.setCheckable(True)
            self.buttons[key] = b
            self.presets.append((b, 1))
        variants = (
            (
                "style",
                L("发型", "Hair"),
                {
                    "short": L("短发", "Short"),
                    "long": L("长发", "Long"),
                    "bob": L("齐耳", "Bob"),
                    "ponytail": L("马尾", "Ponytail"),
                },
            ),
            (
                "outfit",
                L("服装", "Outfit"),
                {
                    "jacket": L("夹克", "Jacket"),
                    "tunic": L("束腰衣", "Tunic"),
                    "cloak": L("斗篷", "Cloak"),
                },
            ),
            (
                "accessory",
                L("配饰", "Accessory"),
                {
                    "scarf": L("围巾", "Scarf"),
                    "satchel": L("挎包", "Satchel"),
                    "cap": L("帽子", "Cap"),
                    "hood": L("兜帽", "Hood"),
                    "none": L("无", "None"),
                },
            ),
        )
        inputs = []
        for key, name, values in variants:
            field = choose(values)
            field.currentIndexChanged.connect(self.refresh)
            self.appearance[key] = field
            k = label(name, "muted")
            k.setFixedWidth(69)
            inputs.append(row(k, (field, 1)))
        for key, zh, en in zip(
            ("hair", "coat", "accent", "skin", "boots"),
            ("发色", "服装", "配饰", "肤色", "靴子"),
            ("Hair", "Outfit", "Accent", "Skin", "Boots"),
        ):
            b = btn("", lambda k=key: self.pick_color(k))
            b.setFixedHeight(28)
            b.setAccessibleName(L(zh, en))
            self.color_buttons[key] = b
        self.design = box(*inputs, row(*[(b, 1) for b in self.color_buttons.values()]))
        self.file = label("", "strong")
        self.align = QCheckBox(L("对齐脚底", "Align feet"))
        self.key = choose(
            {
                "": L("保留透明背景", "Use alpha channel"),
                "#ff00ff": L("去除纯品红", "Remove magenta"),
                "#00ff00": L("去除纯绿", "Remove green"),
                "#0000ff": L("去除纯蓝", "Remove blue"),
            }
        )
        self.columns = spin(3, 3, 32)
        self.cols_row = row(label(L("每行帧数", "Columns"), "muted"), (self.columns, 1))
        self.columns.valueChanged.connect(self.read_sheet)
        self.key.currentIndexChanged.connect(self.refresh)
        self.align.toggled.connect(self.refresh)
        self.settings = box(self.file, self.cols_row, self.key, self.align, None)
        self.settings.hide()
        fw, fh = frame_size(self.p)
        self.fw = spin(opts.get("width", fw), 24, 192)
        self.fh = spin(opts.get("height", fh), 24, 192)
        self.fw.valueChanged.connect(self.refresh)
        self.fh.valueChanged.connect(self.refresh)
        self.speed = choose(
            {200: "5 fps", 150: "6.7 fps", 125: "8 fps", 100: "10 fps", 83: "12 fps"}
        )
        self.speed.setFixedWidth(108)
        self.speed.setCurrentIndex(1)
        self.speed.currentIndexChanged.connect(
            lambda: self.board.timer.setInterval(self.speed.currentData())
        )
        self.pause = btn(L("暂停", "Pause"), self.play)
        self.dirs = []
        for i, arrow in enumerate(("↓", "←", "→", "↑")):
            b = btn(arrow, lambda d=i: self.turn(d), "tab")
            b.setFixedWidth(36)
            b.setStyleSheet("font-size:17px;padding:3px")
            self.dirs.append(b)
        self.save = btn(
            L("使用此图", "Use sprite") if editor else L("加入草稿", "Add to draft"),
            self.submit,
            "go",
        )
        self.placement = btn(L("放到地图", "Place NPC"), self.place)
        self.placement.setVisible(editor is None)
        self.export = btn(L("导出", "Export"), self.export_menu)
        left = box(
            (self.board, 1), row(self.pause, *self.dirs, None, self.speed), space=12
        )
        controls = box(
            self.name,
            row(*self.presets),
            (self.design, 1),
            (self.settings, 1),
            row(
                label(L("单帧", "Frame"), "muted"),
                (self.fw, 1),
                label("×", "muted"),
                (self.fh, 1),
            ),
            space=14,
        )
        controls.setFixedWidth(288)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.addWidget(
            box(
                row(
                    label(self.windowTitle(), "title"),
                    self.meta,
                    None,
                    btn("Aseprite", self.ase_menu),
                    btn(L("导入行走图", "Import sprite"), self.browse),
                ),
                (box((left, 1), controls, h=True, space=22), 1),
                row(
                    (self.status, 1),
                    btn(L("取消", "Cancel"), self.reject),
                    self.export,
                    self.placement,
                    self.save,
                ),
                space=18,
            )
        )
        self.preset(opts.get("preset", "courier"), opts)

    def free_name(self, stem):
        names = {v.casefold() for v in self.p.sheets}
        stem = stem[:42].lstrip("!$") or "Walker"
        if ("$" + stem).casefold() not in names:
            return stem
        n = 2
        while ("$" + stem + str(n)).casefold() in names:
            n += 1
        return stem + str(n)

    def preset(self, key, overrides=None):
        self.loading = True
        self.external = None
        self.settings.hide()
        self.design.show()
        for k, b in self.buttons.items():
            b.setChecked(k == key)
        values = {**PRESETS[key], **(overrides or {})}
        for k, combo in self.appearance.items():
            combo.setCurrentIndex(combo.findData(values[k]))
        self.colors = {k: values[k] for k in self.color_buttons}
        self.loading = False
        self.refresh()

    def pick_color(self, key):
        color = QColorDialog.getColor(
            QColor(self.colors[key]), self, self.color_buttons[key].accessibleName()
        )
        if color.isValid():
            self.colors[key] = color.name()
            self.refresh()

    def turn(self, d):
        self.board.direction = d
        self.board.phase = 0
        self.board.update()

    def play(self):
        timer = self.board.timer
        if timer.isActive():
            timer.stop()
            self.pause.setText(self.L("播放", "Play"))
        else:
            timer.start()
            self.pause.setText(self.L("暂停", "Pause"))

    def ase_menu(self):
        from .aseprite import choose_editor, edit_copy

        menu = QMenu(self)
        edit = menu.addAction(self.L("编辑副本", "Edit a copy"))
        edit.setEnabled(self.sheet is not None)
        reload = menu.addAction(self.L("读回修改", "Reload changes"))
        reload.setEnabled(hasattr(self, "ase_copy"))
        action = menu.exec(self.cursor().pos())
        if not action or not choose_editor(self):
            return
        try:
            if action == edit:
                self.ase_copy = edit_copy(
                    self.sheet, getattr(self, "path", None) if self.external else None
                )
            else:
                old = self.name.text()
                self.open_file(self.ase_copy)
                self.name.setText(old)
        except (ValueError, OSError) as e:
            self.status.setText(str(e))

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            self.L("导入行走图", "Import sprite"),
            "",
            "PNG / JSON / Aseprite (*.png *.json *.ase *.aseprite)",
        )
        if path:
            self.open_file(Path(path))

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if (
            len(urls) == 1
            and urls[0].isLocalFile()
            and Path(urls[0].toLocalFile()).suffix.lower()
            in (".png", ".json", ".ase", ".aseprite")
        ):
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.open_file(Path(event.mimeData().urls()[0].toLocalFile()))
        event.acceptProposedAction()

    def open_file(self, path):
        if path.suffix.lower() in (".ase", ".aseprite"):
            from .aseprite import choose_editor

            if not choose_editor(self):
                return
        if hasattr(self, "ase_copy") and path != self.ase_copy:
            del self.ase_copy
        self.loading = True
        self.path = path
        self.external = []
        self.file.setText(path.name[:29])
        self.file.setToolTip(path.name)
        self.design.hide()
        self.settings.show()
        for b in self.buttons.values():
            b.setChecked(False)
        self.key.setCurrentIndex(0)
        self.columns.setValue(3)
        self.cols_row.setVisible(path.suffix.lower() == ".png")
        self.align.setChecked(False)
        self.name.setText(self.free_name(path.stem))
        self.loading = False
        self.read_sheet()

    def read_sheet(self):
        if self.loading:
            return
        try:
            self.external = source(self.path, self.columns.value())
            w, h = self.external[0].size
            if 24 <= min(w, h) and max(w, h) <= 192:
                self.loading = True
                self.fw.setValue(w)
                self.fh.setValue(h)
                self.loading = False
            self.refresh()
        except (ValueError, OSError) as ex:
            self.external = []
            self.error(ex)

    def error(self, ex):
        self.sheet = None
        self.board.load(None)
        self.meta.clear()
        self.status.setText(str(ex)[:140])
        self.validate()

    def refresh(self):
        if self.loading or self.external == []:
            return
        w, h = self.fw.value(), self.fh.value()
        try:
            if self.external is None:
                for k, b in self.color_buttons.items():
                    color = self.colors[k]
                    b.setToolTip(b.accessibleName() + "  " + color)
                    b.setStyleSheet(
                        "QPushButton {background:"
                        + color
                        + ";border:1px solid rgba(0,0,0,22);border-radius:7px} QPushButton:hover {border:2px solid #646e7b}"
                    )
                options = {k: c.currentData() for k, c in self.appearance.items()}
                sheet = render({**options, **self.colors}, w, h)
            else:
                sheet = normalize(
                    self.external, w, h, self.align.isChecked(), self.key.currentData()
                )
            self.info = report(sheet)
            self.sheet = sheet
            self.board.load(sheet)
            self.meta.setText(f"   {3 * w} × {4 * h}   ·   PNG")
            self.validate()
        except (ValueError, OSError) as ex:
            self.error(ex)

    def validate(self):
        if self.loading:
            return
        L = self.L
        valid = bool(self.sheet)
        self.export.setEnabled(valid)
        if valid:
            warnings = {
                "edge": L("边缘接触", "Touches edge"),
                "drift": L("脚底偏移", "Foot drift"),
                "duplicate": L("重复帧", "Duplicate pose"),
                "alpha": L("半透明像素", "Partial alpha"),
            }
            msg = "  ·  ".join(warnings[k] for k in self.info["warnings"]) or L(
                "12 帧  ·  脚底对齐", "12 frames  ·  Feet aligned"
            )
            try:
                name = filename(self.name.text())
                if name.casefold() in {v.casefold() for v in self.p.sheets}:
                    msg = L(
                        "文件已存在，请更换名称。", "File exists. Choose another name."
                    )
                    valid = False
            except ValueError:
                msg = L("请填写有效文件名。", "Enter a valid file name.")
                valid = False
                self.export.setEnabled(False)
            self.status.setText(msg)
        self.save.setEnabled(valid)
        self.placement.setEnabled(valid)

    def export_menu(self):
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.addAction("PNG").triggered.connect(lambda: self.write(False))
        menu.addAction("Sprite Forge · ZIP").triggered.connect(lambda: self.write(True))
        menu.popup(self.export.mapToGlobal(self.export.rect().bottomLeft()))

    def write(self, bundle):
        name = filename(self.name.text())
        ext = ".zip" if bundle else ".png"
        path, _ = QFileDialog.getSaveFileName(
            self,
            self.L("导出", "Export"),
            name + ext,
            "Zip (*.zip)" if bundle else "PNG (*.png)",
        )
        if not path:
            return
        try:
            out = Path(path)
            if out.suffix.lower() != ext:
                out = out.with_name(out.name + ext)
            data = (
                export_pack(self.sheet, self.speed.currentData())
                if bundle
                else png(self.sheet)
            )
            atomic(out, data, True)
            self.status.setText(self.L("已导出 ", "Saved ") + out.name)
        except FileExistsError:
            self.status.setText(
                self.L("文件已存在，请更换名称。", "File exists. Choose another name.")
            )
        except (OSError, ValueError) as ex:
            self.status.setText(str(ex))

    def place(self):
        if self.rev != self.w.ws.rev:
            self.status.setText(
                self.L(
                    "工程已更新，请重新打开。", "Project changed. Reopen the editor."
                )
            )
            return
        fields = dict(
            name=filename(self.name.text())[1:],
            art=snapshot(self.name.text(), self.sheet),
        )
        self.accept()
        self.w.open_editor(self.p.focus, fields=fields)

    def submit(self):
        if not self.save.isEnabled() or self.w.busy:
            return
        if self.rev != self.w.ws.rev:
            self.status.setText(
                self.L(
                    "工程已更新，请重新打开。", "Project changed. Reopen the editor."
                )
            )
            return
        art = snapshot(self.name.text(), self.sheet)
        if self.editor:
            self.editor.attach(art)
            self.accept()
            return
        if self.w.restricted_mode():
            return
        self.save.setEnabled(False)

        async def stage():
            try:
                await self.w.ws.handle(
                    "manual",
                    self.w.payload(rev=self.rev, method="import_sprite", args=art),
                )
                return True
            except ValueError as exc:
                self.status.setText(str(exc))
                self.save.setEnabled(True)
                return False

        def done(ok):
            if ok:
                self.accept()
                self.w.goto(5)

        self.w.launch(stage(), done)
