"""Local, scaled layout preview. The game remains the authoritative renderer."""

from functools import partial

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .game_ui import ACTIONS, RANGES


class Canvas(QWidget):
    def __init__(self, dialog):
        super().__init__()
        self.d = dialog
        self.setMinimumSize(360, 280)
        self.setMouseTracking(True)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        z = min(self.width() / 816, self.height() / 624)
        p.translate((self.width() - 816 * z) / 2, (self.height() - 624 * z) / 2)
        p.scale(z, z)
        c = self.d.cfg
        bg = QColor(c["button"]).darker(160)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(0, 0, 816, 624), 20, 20)
        ink = QColor(c["text"])

        def text(rect, value, size, center=False):
            f = QFont(self.font())
            f.setPixelSize(size)
            p.setFont(f)
            p.setPen(ink)
            p.drawText(
                rect,
                Qt.AlignCenter if center else Qt.AlignLeft | Qt.AlignVCenter,
                value,
            )

        def buttons(x, y, width, items):
            bg = QColor(c["button"])
            bg.setAlpha(c["opacity"])
            if c["frame"]:
                p.setPen(QColor(c["accent"]))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(QRectF(x, y, width, len(items) * 40 + 24), 9, 9)
            for i, item in enumerate(items):
                box = QRectF(x + 12, y + 12 + i * 40, width - 24, 36)
                p.fillRect(box, bg)
                p.fillRect(QRectF(box.x(), box.y(), 4, 36), QColor(c["accent"]))
                text(box.adjusted(12, 0, -5, 0), item, c["font"], True)

        i = self.d.mode.currentIndex()
        if i == 0:
            text(QRectF(20, 66, 776, 96), self.d.p.title, 48, True)
            conf = c["title"]
            w = conf["width"]
            buttons(
                (816 - w) * conf["x"] / 100,
                (624 - 144) * conf["y"] / 100,
                w,
                self.d.names("labels"),
            )
        elif i == 1:
            w = c["menuWidth"]
            x = (816 - w) if c["right"] else 0
            buttons(x, 0, w, self.d.names("menuLabels"))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c["button"]))
            for j in range(4):
                p.drawRoundedRect(
                    QRectF(14 if x else w + 14, j * 152 + 9, 788 - w, 141), 12, 12
                )
        else:
            w = 816 * c["messageWidth"] / 100
            y = (624 - 180) * (100 if c["messageY"] < 0 else c["messageY"]) / 100
            color = QColor(c["button"])
            color.setAlpha(c["opacity"])
            rect = QRectF((816 - w) / 2, y, w, 180)
            p.fillRect(rect, color)
            text(
                rect.adjusted(24, 12, -14, -12), self.d.sample.text(), c["messageFont"]
            )
        p.end()


class NativeLayout(QDialog):
    def __init__(self, parent):
        from copy import deepcopy

        super().__init__(parent)
        w = parent.w
        self.w = w
        self.p = w.e.project
        self.rev = self.p.rev
        self.L = L = w.L
        self.cfg = deepcopy(parent.cfg)
        self.setWindowTitle(L("原生窗口与按键", "Native windows and shortcuts"))
        self.setWindowModality(Qt.WindowModal)
        self.resize(960, 588)
        self.setMinimumSize(786, 472)
        self.setAttribute(
            Qt.WA_DeleteOnClose, not w.testAttribute(Qt.WA_DontShowOnScreen)
        )
        if w.testAttribute(Qt.WA_DontShowOnScreen):
            self.setAttribute(Qt.WA_DontShowOnScreen)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 18, 20, 18)
        body = QHBoxLayout()
        box.addLayout(body, 1)
        left = QVBoxLayout()
        self.mode = QComboBox()
        self.mode.addItems(
            [
                L("标题画面", "Title screen"),
                L("游戏菜单", "Game menu"),
                L("对话框", "Message window"),
            ]
        )
        left.addWidget(self.mode)
        self.canvas = Canvas(self)
        left.addWidget(self.canvas, 1)
        self.sample = QLineEdit(L("下一站是北岛。", "Next stop, North Island."))
        left.addWidget(self.sample)
        self.sample.hide()
        self.sample.textChanged.connect(self.canvas.update)
        self.mode.currentIndexChanged.connect(self.view)
        body.addLayout(left, 5)
        scroll = QScrollArea()
        scroll.setObjectName("pluginPage")
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidgetResizable(True)
        panel = QWidget()
        panel.setObjectName("paper")
        scroll.setWidget(panel)
        form = QFormLayout(panel)
        form.setVerticalSpacing(9)
        body.addWidget(scroll, 3)

        def group(s):
            label = QLabel(s)
            label.setObjectName("strong")
            form.addRow(label)

        self.fields = {}

        def num(title, cfg, key, lo, hi, mode=None):
            spin = QSpinBox()
            spin.setRange(lo, hi)
            spin.setValue(cfg[key])
            if key == "messageY":
                spin.setSpecialValueText(L("跟随事件", "Follow event"))
            spin.valueChanged.connect(partial(self.changed, cfg, key, mode))
            form.addRow(title, spin)
            self.fields[key] = spin

        group(L("标题画面", "Title screen"))
        for key, title in zip(
            ("x", "y", "width"),
            (
                L("水平位置 %", "Horizontal %"),
                L("垂直位置 %", "Vertical %"),
                L("按钮宽度", "Button width"),
            ),
            strict=True,
        ):
            num(
                title,
                self.cfg["title"],
                key,
                160 if key == "width" else 0,
                640 if key == "width" else 100,
                0,
            )
        self.defaults = {
            "labels": [
                L("新游戏", "New Game"),
                L("继续", "Continue"),
                L("选项", "Options"),
            ],
            "menuLabels": [
                L("道具", "Items"),
                L("技能", "Skills"),
                L("装备", "Equip"),
                L("状态", "Status"),
                L("队形", "Formation"),
                L("选项", "Options"),
                L("存档", "Save"),
                L("结束游戏", "Game End"),
            ],
        }
        for i, k in enumerate(self.defaults):
            if i:
                group(L("游戏菜单", "Game menu"))
            for key, title in zip(self.cfg[k], self.defaults[k], strict=True):
                field = QLineEdit(self.cfg[k][key])
                field.setPlaceholderText(title)
                field.setMaxLength(32)
                field.textChanged.connect(partial(self.changed, self.cfg[k], key, i))
                form.addRow(title, field)
                self.fields[k + key] = field

        def flag(key, title, mode):
            toggle = QCheckBox(title)
            toggle.setChecked(self.cfg[key])
            toggle.toggled.connect(partial(self.changed, self.cfg, key, mode))
            form.addRow(toggle)

        flag("right", L("菜单靠右", "Right-side menu"), 1)
        for k, title, mode in (
            ("menuWidth", L("菜单宽度", "Menu width"), 1),
            ("messageWidth", L("对话框宽度 %", "Message width %"), 2),
            ("messageY", L("垂直位置 %", "Vertical %"), 2),
            ("messageFont", L("对白字号", "Dialogue size"), 2),
            ("font", L("按钮字号", "Button size"), 0),
            ("opacity", L("不透明度", "Opacity"), None),
        ):
            if k == "messageWidth":
                group(L("对话框", "Message window"))
            if k == "font":
                group(L("按钮与配色", "Buttons and colors"))
            num(title, self.cfg, k, *RANGES[k], mode)
        flag("frame", L("显示菜单边框", "Show menu frame"), None)
        for key, title in (
            ("button", L("底色", "Fill")),
            ("text", L("文字", "Text")),
            ("accent", L("强调色", "Accent")),
        ):
            b = QPushButton(self.cfg[key])
            b.setAutoDefault(False)
            b.clicked.connect(partial(self.pick, b, key))
            form.addRow(title, b)
        group(L("附加快捷键", "Additional shortcuts"))
        for key, title in zip(
            ACTIONS,
            (
                L("确认", "OK"),
                L("取消", "Cancel"),
                L("菜单", "Menu"),
                L("冲刺", "Dash"),
                L("上一页", "Page up"),
                L("下一页", "Page down"),
            ),
            strict=True,
        ):
            field = QLineEdit(self.cfg["keys"].get(key, ""))
            field.setMaxLength(1)
            field.setPlaceholderText("A–Z")
            field.textChanged.connect(
                partial(self.changed, self.cfg["keys"], key, None)
            )
            form.addRow(title, field)
        footer = QHBoxLayout()
        box.addLayout(footer)
        self.message = QLabel()
        self.message.setWordWrap(True)
        footer.addWidget(self.message, 1)
        self.save = QPushButton(L("确定", "OK"))
        self.save.setObjectName("go")
        footer.addWidget(self.save)
        self.save.clicked.connect(self.accept)

    def names(self, k):
        return [
            v or title
            for v, title in zip(self.cfg[k].values(), self.defaults[k], strict=True)
        ]

    def changed(self, cfg, k, mode, v):
        cfg[k] = v
        if mode is not None:
            self.mode.setCurrentIndex(mode)
        self.canvas.update()

    def view(self, i):
        self.sample.setVisible(i == 2)
        self.canvas.update()

    def pick(self, b, key):
        value = QColorDialog.getColor(QColor(self.cfg[key]), self)
        if value.isValid():
            self.cfg[key] = value.name()
            b.setText(value.name())
            self.canvas.update()
