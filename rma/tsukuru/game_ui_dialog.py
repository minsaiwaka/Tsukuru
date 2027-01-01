"""Game interface artwork, hot regions and preview. All edits stay local until staged."""

import base64
from collections import OrderedDict
from copy import deepcopy
import io
from pathlib import Path
from PIL import Image
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QColor, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from . import ui_design, aseprite
from .artboard import Artboard, regions
from .composition import (
    COMMANDS,
    SCENES,
    KINDS,
    INTERACTIVE,
    defaults,
    pack,
    path,
    referenced,
)
from .game_ui import current
from .plugin_dialog import PluginDialog
from .store import check


class GameUiDialog(QDialog):
    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.p = w.e.project
        self.rev = self.p.rev
        self.L = L = w.L
        self.cfg = current(self.p)
        self.refs = {}
        self.sources = {}
        self.pixels = {}
        self.cache = OrderedDict()
        self.undo = []
        self.redo = []
        self.coalesce = None
        self.index = -1
        self.copies = {}
        self.names = dict(
            zip(
                (*COMMANDS["start"], *[k for k in COMMANDS["menu"] if k != "options"]),
                [
                    L("新游戏", "New Game"),
                    L("继续", "Continue"),
                    L("选项", "Options"),
                    L("道具", "Items"),
                    L("技能", "Skills"),
                    L("装备", "Equip"),
                    L("状态", "Status"),
                    L("队形", "Formation"),
                    L("存档", "Save"),
                    L("结束游戏", "Game End"),
                    L("返回", "Back"),
                ],
                strict=True,
            )
        )
        self.kinds = dict(
            zip(
                KINDS,
                [
                    L("色块", "Shape"),
                    L("图片", "Image"),
                    L("文字", "Text"),
                    L("按钮", "Button"),
                    L("透明热区", "Hotspot"),
                    L("对白区域", "Dialogue"),
                ],
                strict=True,
            )
        )
        self.setWindowTitle(L("游戏界面设计", "Game UI designer"))
        self.setWindowModality(Qt.WindowModal)
        self.resize(1248, 780)
        self.setMinimumSize(884, 562)
        hidden = w.testAttribute(Qt.WA_DontShowOnScreen)
        self.setAttribute(Qt.WA_DeleteOnClose, not hidden)
        if hidden:
            self.setAttribute(Qt.WA_DontShowOnScreen)
        self.setStyleSheet(
            "QPushButton{padding:7px 9px} QListWidget::item{padding:6px 5px} QListWidget::item:selected{background:#dceae2} QLabel#muted{font-size:12px}"
        )
        page = QVBoxLayout(self)
        page.setContentsMargins(16, 15, 16, 14)
        page.setSpacing(12)

        def row(parent):
            line = QHBoxLayout()
            line.setSpacing(6)
            parent.addLayout(line)
            return line

        def button(parent, text, fn, style=None, tip=None, toggle=False):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.setCheckable(toggle)
            if style:
                b.setObjectName(style)
            if tip:
                b.setToolTip(tip)
                b.setAccessibleName(tip)
            if fn:
                b.clicked.connect(lambda _=False: fn())
            parent.addWidget(b)
            return b

        def label(parent, text, style="strong"):
            v = QLabel(text)
            v.setObjectName(style)
            parent.addWidget(v)
            return v

        top = row(page)
        self.mode = QComboBox()
        self.mode.addItems(
            [
                L("标题画面", "Title screen"),
                L("游戏菜单", "Game menu"),
                L("对话框", "Message window"),
            ]
        )
        top.addWidget(self.mode)
        self.file = button(top, L("设计稿", "Design") + "  ▾", self.file_menu)
        button(top, L("新画布", "New canvas"), lambda: self.replace([]))
        button(
            top,
            L("示例排版", "Starter"),
            lambda: self.replace(ui_design.starter(self.scene, self.names)),
        )
        top.addStretch()
        self.back = button(
            top, "↶", lambda: self.history(False), tip=L("撤销", "Undo") + "  Ctrl+Z"
        )
        self.forward = button(
            top, "↷", lambda: self.history(True), tip=L("重做", "Redo") + "  Ctrl+Y"
        )
        button(top, L("原生窗口与按键", "Windows & keys"), self.native)
        self.preview = button(top, L("试按", "Test"), self.test, "tab", toggle=True)
        body = QHBoxLayout()
        page.addLayout(body, 1)
        body.setSpacing(14)
        group = QWidget()
        group.setFixedWidth(185)
        body.addWidget(group)
        layers = QVBoxLayout(group)
        layers.setContentsMargins(0, 0, 0, 0)
        layers.setSpacing(7)
        line = row(layers)
        label(line, L("图层", "Layers"))
        line.addStretch()
        self.plus = button(line, L("＋ 添加", "＋ Add"), self.add_menu, "go")
        self.layers = QListWidget()
        self.layers.currentRowChanged.connect(self.from_list)
        layers.addWidget(self.layers, 1)
        line = row(layers)
        for text, tip, fn in [
            ("↑", L("上移", "Raise"), lambda: self.move(1)),
            ("↓", L("下移", "Lower"), lambda: self.move(-1)),
            ("⧉", L("复制", "Duplicate"), self.duplicate),
            ("−", L("删除", "Delete"), self.remove),
        ]:
            button(line, text, fn, tip=tip)
        line = row(layers)
        label(line, L("参考底稿", "Reference"))
        line.addStretch()
        self.clear_ref = button(
            line, "×", self.forget, "tool", L("移除底稿", "Remove reference")
        )
        button(layers, L("导入草图", "Import sketch"), lambda: self.browse(True))
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.valueChanged.connect(self.fade)
        layers.addWidget(self.opacity)
        self.use = button(layers, L("转为图层", "Use as artwork"), self.promote)
        self.guess = button(layers, L("识别按钮框", "Find buttons"), self.suggest)
        center = QVBoxLayout()
        body.addLayout(center, 1)
        line = row(center)
        button(line, L("导入图片", "Add image"), self.browse)
        button(line, L("文字", "Text"), lambda: self.add("text"))
        self.btn = button(line, L("按钮", "Button"), lambda: self.add("button"))
        self.draw = button(
            line, L("框选热区", "Draw hotspot"), None, "tab", toggle=True
        )
        line.addStretch()
        self.grid = QCheckBox(L("网格", "Grid"))
        line.addWidget(self.grid)
        self.canvas = Artboard(self)
        center.addWidget(self.canvas, 1)
        self.grid.toggled.connect(self.canvas.update)
        self.draw.toggled.connect(self.arm)
        self.example = QLineEdit(L("下一站是北岛。", "Next stop, North Island."))
        self.example.textChanged.connect(self.canvas.update)
        center.addWidget(self.example)
        line = row(center)
        self.caption = label(line, "", "muted")
        line.addStretch()
        self.ase = button(line, "Aseprite  ▾", self.ase_menu)
        right = QScrollArea()
        right.setObjectName("pluginPage")
        right.setFrameShape(QScrollArea.NoFrame)
        right.setWidgetResizable(True)
        right.setFixedWidth(264)
        right.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(right)
        panel = QWidget()
        panel.setObjectName("paper")
        right.setWidget(panel)
        props = QVBoxLayout(panel)
        props.setContentsMargins(2, 6, 6, 6)
        self.heading = label(props, L("属性", "Properties"))
        self.note = label(props, L("选择图层", "Select a layer"), "muted")
        self.note.setWordWrap(True)
        self.prop = QWidget()
        props.addWidget(self.prop)
        fields = QVBoxLayout(self.prop)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setSpacing(9)
        self.content = QLineEdit()
        self.content.setPlaceholderText(L("文字", "Text"))
        self.content.setMaxLength(120)
        self.content.textEdited.connect(lambda v: self.set("text", v))
        fields.addWidget(self.content)
        self.action = QComboBox()
        self.action.activated.connect(
            lambda i: self.set("action", self.action.itemData(i))
        )
        fields.addWidget(self.action)
        self.geometry_fields = {}
        for pair in ("xy", "wh"):
            line = row(fields)
            for key in pair:
                label(line, key.upper(), "muted")
                num = QSpinBox()
                num.setRange(int(key in "wh"), 816 if key in "xw" else 624)
                num.setKeyboardTracking(False)
                num.valueChanged.connect(lambda v, k=key: self.set(k, v))
                self.geometry_fields[key] = num
                line.addWidget(num, 1)
        self.look = QFormLayout()
        self.look.setVerticalSpacing(7)
        fields.addLayout(self.look)
        self.controls = {}

        def control(k, title, item):
            self.look.addRow(title, item)
            self.controls[k] = item

        for k, name, lo, hi in (
            ("alpha", L("不透明度", "Opacity"), 0, 255),
            ("radius", L("圆角", "Radius"), 0, 312),
            ("size", L("字号", "Size"), 8, 144),
        ):
            field = QSpinBox()
            field.setRange(lo, hi)
            field.setKeyboardTracking(False)
            field.valueChanged.connect(lambda v, k=k: self.set(k, v))
            control(k, name, field)
        align = QComboBox()
        for k, text in (
            ("left", L("居左", "Left")),
            ("center", L("居中", "Center")),
            ("right", L("居右", "Right")),
        ):
            align.addItem(text, k)
        align.activated.connect(lambda i: self.set("align", align.itemData(i)))
        control("align", L("对齐", "Align"), align)
        bold = QCheckBox()
        bold.clicked.connect(lambda v: self.set("bold", v))
        control("bold", L("粗体", "Bold"), bold)
        for k, title in (
            ("fill", L("填充", "Fill")),
            ("ink", L("文字", "Text")),
            ("focus", L("选中", "Focus")),
        ):
            b = QPushButton()
            b.setAutoDefault(False)
            b.clicked.connect(lambda _, k=k: self.pick_color(k))
            control(k, title, b)
        self.picture = button(
            fields, L("替换图片", "Set artwork"), lambda: self.browse(key="picture")
        )
        self.highlight = button(
            fields,
            L("选中态图片", "Focus artwork"),
            lambda: self.browse(key="focusPicture"),
        )
        self.unlink = button(
            fields, L("移除贴图", "Remove images"), self.detach, "tool"
        )
        self.center = button(
            fields,
            L("水平居中", "Center horizontally"),
            lambda: self.set("x", (816 - self.selected["w"]) // 2),
        )
        self.expand = button(fields, L("铺满画布", "Fill canvas"), self.fill)
        props.addStretch()
        foot = row(page)
        self.message = label(foot, "", "muted")
        self.message.setWordWrap(True)
        foot.setStretch(0, 1)
        button(foot, L("保存设计稿", "Save design"), self.save_design)
        self.save = button(foot, L("加入草稿", "Add to drafts"), self.submit, "go")
        self.mode.currentIndexChanged.connect(lambda: self.view())
        for key, func in [
            ("Ctrl+Z", lambda: self.history(False)),
            ("Ctrl+Y", lambda: self.history(True)),
            ("Ctrl+S", self.save_design),
            ("Ctrl+O", self.open_design),
            ("Ctrl+D", self.duplicate),
        ]:
            QShortcut(QKeySequence(key), self, activated=func)
        self.initial_art = None
        if (
            not self.cfg["scenes"]
            and not any("TsukuruInterface" in key for key in self.p.assets)
            and "js/plugins/TsukuruInterface.js" not in self.p.files
        ):
            self.initial_art = ui_design.starter("start", self.names)
            self.cfg["scenes"]["start"] = deepcopy(self.initial_art)
        self.view()

    @property
    def scene(self):
        return SCENES[self.mode.currentIndex()]

    @property
    def rows(self):
        return self.cfg["scenes"].setdefault(self.scene, [])

    @property
    def selected(self):
        return self.rows[self.index] if 0 <= self.index < len(self.rows) else None

    def report(self, e):
        self.message.setText(self.w.translated(str(e))[:240])

    def pop(self, button, items):
        menu = QMenu(self)
        for label, fn in items:
            a = menu.addAction(label)
            if fn:
                a.triggered.connect(lambda _, f=fn: f())
            else:
                a.setEnabled(False)
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        menu.deleteLater()

    def snapshot(self):
        return (
            deepcopy(self.cfg),
            deepcopy(self.refs),
            self.mode.currentIndex(),
            self.index,
        )

    def remember(self, group=None):
        if group and group == self.coalesce:
            return
        self.coalesce = group
        self.undo.append(self.snapshot())
        del self.undo[:-40]
        self.redo.clear()
        self.back.setEnabled(True)
        self.forward.setEnabled(False)
        self.message.clear()

    def history(self, redo):
        src, dst = (self.redo, self.undo) if redo else (self.undo, self.redo)
        if not src:
            return
        dst.append(self.snapshot())
        self.cfg, self.refs, i, idx = src.pop()
        with QSignalBlocker(self.mode):
            self.mode.setCurrentIndex(i)
        self.view(idx)
        self.gc()

    def gc(self):
        used = set()
        for cfg, refs, *_ in [*self.undo, *self.redo, (self.cfg, self.refs)]:
            used.update(referenced(cfg["scenes"]))
            used.update(v["picture"] for v in refs.values())
        for k in list(self.pixels):
            if k not in used:
                self.pixels.pop(k, None)
                self.cache.pop(k, None)
                self.sources.pop(k, None)
                self.copies.pop(k, None)

    def view(self, index=None):
        self.draw.setChecked(False)
        self.preview.setChecked(False)
        self.canvas.hit = None
        self.canvas.drag = None
        self.canvas.drawing = None
        self.example.setVisible(self.scene == "dialogue")
        self.btn.setVisible(self.scene != "dialogue")
        self.draw.setVisible(self.scene != "dialogue")
        self.action.clear()
        for k in COMMANDS[self.scene]:
            self.action.addItem(self.names[k], k)
        self.back.setEnabled(bool(self.undo))
        self.forward.setEnabled(bool(self.redo))
        self.message.clear()
        self.sync_ref()
        self.refresh(len(self.rows) - 1 if index is None else index)

    def sync_ref(self):
        ref = self.refs.get(self.scene)
        for b in (self.opacity, self.use, self.clear_ref, self.guess):
            b.setVisible(bool(ref))
        self.guess.setVisible(bool(ref) and self.scene != "dialogue")
        if ref:
            with QSignalBlocker(self.opacity):
                self.opacity.setValue(ref["alpha"])

    def test(self):
        self.draw.setChecked(False)
        self.canvas.hit = None
        self.message.clear()
        self.canvas.update()

    def arm(self, on):
        if on:
            self.preview.setChecked(False)
        self.canvas.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)

    def title(self, v):
        k = v["kind"]
        return {
            "image": "▧  ",
            "panel": "■  ",
            "text": "T  ",
            "message": "◫  ",
            "button": "▣  ",
            "hotspot": "⌖  ",
        }[k] + (
            v.get("text") or self.names.get(v.get("action")) or self.kinds[k]
        ).replace("{title}", self.p.title)[:24]

    def refresh(self, index):
        with QSignalBlocker(self.layers):
            self.layers.clear()
            self.layers.addItems([self.title(v) for v in reversed(self.rows)])
        self.caption.setText(
            "816 × 624    /    " + str(len(self.rows)) + " " + self.L("图层", "Layers")
        )
        self.select(index)

    def from_list(self, row):
        if row >= 0:
            self.select(len(self.rows) - 1 - row)

    def select(self, index):
        self.index = index if 0 <= index < len(self.rows) else -1
        self.coalesce = None
        with QSignalBlocker(self.layers):
            self.layers.setCurrentRow(
                len(self.rows) - 1 - index if self.selected else -1
            )
        self.sync()
        self.canvas.update()

    def sync_geometry(self):
        if self.selected:
            for key, b in self.geometry_fields.items():
                with QSignalBlocker(b):
                    b.setValue(self.selected[key])

    def sync(self):
        v = self.selected
        self.prop.setVisible(bool(v))
        self.note.setVisible(not v)
        self.heading.setText(
            self.kinds[v["kind"]] if v else self.L("属性", "Properties")
        )
        if not v:
            return
        v = defaults(v)
        kind = v["kind"]
        self.content.setVisible(kind in ("text", "button"))
        self.content.setText(v["text"])
        self.action.setVisible(kind in INTERACTIVE)
        self.action.setCurrentIndex(self.action.findData(v.get("action")))
        self.sync_geometry()
        keys = {
            "image": "alpha",
            "text": "alpha size align bold ink",
            "button": "alpha radius size align bold ink fill focus",
            "hotspot": "focus radius",
            "panel": "alpha radius fill",
            "message": "alpha size radius ink fill",
        }[kind].split()
        for k, b in self.controls.items():
            self.look.setRowVisible(b, k in keys)
            with QSignalBlocker(b):
                if k == "align":
                    b.setCurrentIndex(b.findData(v[k]))
                elif k == "bold":
                    b.setChecked(v[k])
                elif k in ("fill", "ink", "focus"):
                    b.setText(v[k].upper())
                    b.setStyleSheet(
                        "background:"
                        + v[k]
                        + ";color:"
                        + ("#202020" if QColor(v[k]).lightness() > 148 else "#ffffff")
                        + ";"
                    )
                else:
                    if k == "size":
                        b.setMaximum(32 if kind == "message" else 144)
                    b.setValue(v[k])
        self.picture.setVisible(kind in ("button", "image", "message"))
        self.highlight.setVisible(kind in INTERACTIVE)
        self.unlink.setVisible(
            kind != "image" and bool(v.get("picture") or v.get("focusPicture"))
        )
        self.expand.setVisible(kind in ("image", "panel"))

    def set(self, k, value):
        if not self.selected:
            return
        self.remember(k)
        self.selected[k] = value
        if k in ("x", "y", "w", "h"):
            self.clamp(k in "wh")
            self.sync_geometry()
        if k in ("text", "action"):
            self.layers.currentItem().setText(self.title(self.selected))
        self.canvas.update()

    def clamp(self, size=False):
        v = self.selected
        for pos, dim, limit in [("x", "w", 816), ("y", "h", 624)]:
            v[dim] = max(1, min(v[dim], limit - (v[pos] if size else 0)))
            v[pos] = max(0, min(v[pos], limit - v[dim]))

    def replace(self, rows):
        self.remember()
        if self.scene == "start":
            self.initial_art = None
        self.cfg["scenes"][self.scene] = rows
        self.view()

    def move(self, delta):
        j = self.index + delta
        if self.selected and 0 <= j < len(self.rows):
            self.remember()
            self.rows.insert(j, self.rows.pop(self.index))
            self.refresh(j)

    def remove(self):
        if self.selected:
            self.remember()
            self.rows.pop(self.index)
            self.refresh(min(self.index, len(self.rows) - 1))

    def duplicate(self):
        if self.selected:
            v = self.selected.copy()
            v["x"] += 18
            v["y"] += 18
            self.add(v.pop("kind"), **v)

    def add_menu(self):
        options = []
        for k in ("image", "text", "panel", "button", "hotspot", "message"):
            if (
                k == "message"
                and self.scene != "dialogue"
                or k in INTERACTIVE
                and self.scene == "dialogue"
            ):
                continue
            options.append(
                (
                    self.kinds[k],
                    self.browse if k == "image" else lambda k=k: self.add(k),
                )
            )
        self.pop(self.plus, options)

    def add(self, kind, **kwargs):
        if len(self.rows) >= 64:
            return self.report(self.L("图层上限为 64。", "Up to 64 layers."))
        v = dict(kind=kind, x=290, y=274, w=236, h=58)
        if kind == "message":
            v.update(x=32, y=396, w=752, h=196)
        if kind == "text":
            v["text"] = self.L("文字", "Text")
        if kind in INTERACTIVE:
            remaining = [
                k
                for k in COMMANDS[self.scene]
                if not any(o.get("action") == k for o in self.rows)
            ]
            if not remaining:
                return self.report(
                    self.L("暂无可绑定的操作。", "All actions are assigned.")
                )
            kwargs["action"] = remaining[0]
            if "x" not in kwargs:
                for y in (274, 348, 200, 422, 126, 496, 52):
                    if all(
                        r["kind"] not in INTERACTIVE
                        or r["y"] + r["h"] <= y
                        or y + 58 <= r["y"]
                        or r["x"] + r["w"] <= 290
                        or r["x"] >= 526
                        for r in self.rows
                    ):
                        v["y"] = y
                        break
        self.remember()
        v.update(kwargs)
        self.rows.append(defaults(v))
        self.index = len(self.rows) - 1
        self.clamp()
        self.refresh(self.index)

    def fill(self):
        self.remember()
        self.selected.update(x=0, y=0, w=816, h=624)
        self.sync_geometry()
        self.canvas.update()

    def pick_color(self, k):
        value = QColorDialog.getColor(QColor(defaults(self.selected)[k]), self)
        if value.isValid():
            self.set(k, value.name())
            self.sync()

    def bytes(self, k):
        if k not in self.pixels:
            from .artwork import load

            _, data = pack(load(self.p, path(k)))
            self.pixels[k] = data
        return self.pixels[k]

    def image(self, k):
        if not k:
            return None
        if k not in self.cache:
            try:
                im = Image.open(io.BytesIO(self.bytes(k)))
                im.thumbnail((816, 624), Image.Resampling.LANCZOS)
                pix = QPixmap()
                pix.loadFromData(pack(im)[1], "PNG")
                self.cache[k] = pix
                while (
                    len(self.cache) > 1
                    and sum(p.width() * p.height() for p in self.cache.values())
                    > 8000000
                ):
                    self.cache.popitem(last=False)
            except (ValueError, OSError) as exc:
                self.report(exc)
                return None
        self.cache.move_to_end(k)
        return self.cache[k]

    def browse(self, reference=False, key=None):
        f, _ = QFileDialog.getOpenFileName(
            self,
            self.L("导入图片", "Add image"),
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp *.ase *.aseprite)",
        )
        if f:
            self.import_file(f, reference, key)

    def import_file(self, f, reference=False, key=None):
        try:
            if Path(f).suffix.lower() in aseprite.SUFFIX and not aseprite.choose_editor(
                self
            ):
                return
            im = ui_design.read_art(f)
            k, data = pack(im)
            self.gc()
            check(
                sum(len(v) for v in self.pixels.values()) + len(data) < 96000000,
                "界面素材过大。",
            )
            self.pixels[k] = data
            self.sources[k] = Path(f)
            if not key and self.scene == "start" and self.rows == self.initial_art:
                self.replace([])
            if reference:
                self.remember()
                self.refs[self.scene] = dict(ui_design.fit(im), picture=k, alpha=55)
                self.sync_ref()
                self.canvas.update()
            elif key:
                self.set(key, k)
                self.sync()
            else:
                box = ui_design.fit(im)
                if (
                    self.rows
                    and len(self.rows) < 64
                    and box["w"] * box["h"] > 816 * 624 * 0.8
                    and im.getchannel("A").getextrema()[0] >= 230
                ):
                    self.remember()
                    self.rows.insert(0, defaults(dict(kind="image", picture=k, **box)))
                    self.refresh(0)
                else:
                    self.add("image", picture=k, **box)
            return k
        except (ValueError, OSError, KeyError) as e:
            self.report(e)

    def detach(self):
        self.remember()
        for key in ("picture", "focusPicture"):
            self.selected.pop(key, None)
        self.sync()
        self.canvas.update()

    def fade(self, v):
        if self.scene in self.refs:
            self.remember("fade")
            self.refs[self.scene]["alpha"] = v
            self.canvas.update()

    def forget(self):
        self.remember()
        self.refs.pop(self.scene, None)
        self.sync_ref()
        self.canvas.update()

    def promote(self):
        if len(self.rows) >= 64:
            return
        ref = self.refs[self.scene]
        self.remember()
        self.rows.insert(0, defaults(dict(ref, kind="image", alpha=255)))
        self.refs.pop(self.scene)
        self.sync_ref()
        self.refresh(0)

    def suggest(self):
        ref = self.refs[self.scene]
        im = Image.open(io.BytesIO(self.bytes(ref["picture"]))).convert("RGBA")
        im.thumbnail((408, 312))
        boxes = regions(im)
        if not boxes:
            self.message.setText(
                self.L(
                    "没有找到封闭框，请手动框选。",
                    "No closed boxes found. Draw hotspots manually.",
                )
            )
            return
        free = [
            k
            for k in COMMANDS[self.scene]
            if not any(v.get("action") == k for v in self.rows)
        ]
        if not free:
            self.message.setText(
                self.L("暂无可绑定的操作。", "All actions are assigned.")
            )
            return
        self.remember()
        count = 0
        for action, (x, y, w, h) in zip(free, boxes):
            if len(self.rows) >= 64:
                break
            v = dict(
                x=round(x / im.width * ref["w"]) + ref["x"],
                y=round(y / im.height * ref["h"]) + ref["y"],
                w=round(w / im.width * ref["w"]),
                h=round(h / im.height * ref["h"]),
            )
            self.rows.append(defaults(dict(kind="hotspot", action=action, **v)))
            count += 1
        self.refresh(len(self.rows) - 1)
        self.message.setText(
            self.L(
                "已标记候选热区，请核对绑定。", "Check the suggested action bindings."
            )
            + "  "
            + str(count)
        )

    def ase_menu(self):
        L = self.L
        v = self.selected or {}
        key = v.get("picture")

        def edit(k=None):
            try:
                if not aseprite.choose_editor(self):
                    return
                im = (
                    Image.open(io.BytesIO(self.bytes(k)))
                    if k
                    else Image.new("RGBA", (816, 624))
                )
                if not k:
                    k, data = pack(im)
                    self.pixels[k] = data
                    self.add("image", picture=k, x=0, y=0, w=816, h=624)
                self.copies[k] = aseprite.edit_copy(im, self.sources.get(k))
                self.message.setText(L("保存后读回修改", "Save, then reload changes"))
            except (ValueError, OSError) as e:
                self.report(e)

        def reload():
            f = self.copies[key]
            k = self.import_file(f, key="picture")
            if k:
                self.copies[k] = f

        self.pop(
            self.ase,
            [
                (L("新建画稿", "New artwork"), edit),
                (L("编辑副本", "Edit a copy"), lambda: edit(key))
                if key
                else (L("编辑副本", "Edit a copy"), None),
                (
                    L("读回修改", "Reload changes"),
                    reload if key in self.copies else None,
                ),
            ],
        )

    def native(self):
        from .native_layout import NativeLayout

        dialog = NativeLayout(self)
        dialog.mode.setCurrentIndex(self.mode.currentIndex())
        if dialog.exec():
            self.remember()
            self.cfg = dialog.cfg
            self.view(self.index)

    def file_menu(self):
        L = self.L
        self.pop(
            self.file,
            [
                (L("打开设计稿", "Open design") + "    Ctrl+O", self.open_design),
                (L("保存设计稿", "Save design") + "    Ctrl+S", self.save_design),
                (L("恢复此页原生布局", "Use native layout"), lambda: self.replace([])),
            ],
        )

    def save_design(self):
        f, _ = QFileDialog.getSaveFileName(
            self,
            self.L("保存设计稿", "Save design"),
            "Interface.tsui",
            "Tsukuru (*.tsui)",
        )
        if f:
            try:
                ui_design.write(f, self.cfg, self.refs, self.bytes)
                self.message.setText(self.L("已保存", "Saved") + "  ·  " + Path(f).name)
            except (ValueError, OSError) as e:
                self.report(e)

    def open_design(self):
        f, _ = QFileDialog.getOpenFileName(
            self, self.L("打开设计稿", "Open design"), "", "Tsukuru (*.tsui)"
        )
        if f:
            try:
                cfg, refs, pixels = ui_design.read(f)
                self.remember()
                self.cfg = cfg
                self.initial_art = None
                self.refs = refs
                self.pixels.update(pixels)
                self.view()
            except (
                ValueError,
                OSError,
                KeyError,
                TypeError,
                AttributeError,
                RecursionError,
            ) as e:
                self.report(e)

    def render(self):
        try:
            args = deepcopy(self.cfg)
            if (
                args["scenes"].get("start") == self.initial_art
                and self.initial_art
                and (self.scene != "start" or len(args["scenes"]) > 1)
            ):
                args["scenes"].pop("start")
            for rows in args["scenes"].values():
                if rows and all(v["kind"] == "hotspot" for v in rows):
                    raise ValueError(
                        self.L(
                            "请先转入底稿或添加可见图层。",
                            "Add visible artwork or use the sketch as a layer.",
                        )
                    )
            images = {
                k: base64.b64encode(self.pixels[k]).decode("ascii")
                for k in referenced(args["scenes"])
                if k in self.pixels
                and k.startswith("TsukuruUI_")
                and path(k) not in self.p.assets
                and path(k) not in self.p.files
            }
            if images:
                args["_images"] = images
            self.p.fork().stage("draft_game_ui", args)
            return "draft_game_ui", args
        except (ValueError, OSError, KeyError) as e:
            self.report(e)

    submit = PluginDialog.submit

    def done(self, result):
        self.cache.clear()
        self.pixels.clear()
        self.undo.clear()
        self.redo.clear()
        super().done(result)
