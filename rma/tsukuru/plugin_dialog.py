"""Native RPG Maker plugin workshop. All edits go through the project draft."""

import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .plugin_author import ACTIONS
from .plugins import inspect, manifest, metadata, path
from .store import check, dump


class PluginDialog(QDialog):
    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.p = w.e.project
        self.rev = self.p.rev
        self.L = L = w.L
        self.setWindowTitle(L("插件工坊", "Plugin Workshop"))
        self.setAttribute(
            Qt.WA_DeleteOnClose, not w.testAttribute(Qt.WA_DontShowOnScreen)
        )
        if w.testAttribute(Qt.WA_DontShowOnScreen):
            self.setAttribute(Qt.WA_DontShowOnScreen)
        self.resize(945, 576)
        self.setMinimumSize(780, 480)
        self.setWindowModality(Qt.WindowModal)
        self.rows = manifest(self.p)
        self.catalog = inspect(self.p, {})
        self.steps = []
        self.values = {}
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 20, 22, 18)
        box.setSpacing(14)
        tabs = QHBoxLayout()
        self.group = QButtonGroup(self)
        for i, text in enumerate(
            (
                L("制作插件", "Create"),
                L("插件管理", "Manage"),
                L("事件命令", "Event command"),
            )
        ):
            b = QPushButton(text)
            b.setObjectName("tab")
            b.setCheckable(True)
            b.setChecked(i == 0)
            self.group.addButton(b, i)
            tabs.addWidget(b)
        tabs.addStretch()
        tabs.addWidget(QLabel("RPG Maker " + self.p.version))
        box.addLayout(tabs)
        body = QHBoxLayout()
        body.setSpacing(18)
        box.addLayout(body, 1)
        self.pages = QStackedWidget()
        body.addWidget(self.pages, 5)
        self.preview = QPlainTextEdit()
        self.preview.setObjectName("pluginSource")
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.preview.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        body.addWidget(self.preview, 4)
        bottom = QHBoxLayout()
        self.message = QLabel()
        self.message.setWordWrap(True)
        bottom.addWidget(self.message, 1)
        self.button(bottom, L("预览", "Preview"), self.render)
        self.save = self.button(bottom, L("加入草稿", "Add to drafts"), self.submit)
        self.save.setObjectName("go")
        box.addLayout(bottom)
        self.build_author()
        self.build_manager()
        self.build_event()
        self.group.idClicked.connect(self.switch)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.render()

    def button(self, layout, text, callback):
        button = QPushButton(text)
        button.clicked.connect(callback)
        button.setAutoDefault(False)
        layout.addWidget(button)
        return button

    def page(self):
        scroll = QScrollArea()
        scroll.setObjectName("pluginPage")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        panel = QWidget()
        panel.setObjectName("paper")
        scroll.setWidget(panel)
        self.pages.addWidget(scroll)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 3, 7, 0)
        layout.setSpacing(10)
        return layout

    def switch(self, i):
        self.pages.setCurrentIndex(i)
        self.preview.clear()
        self.message.clear()
        if i == 1:
            self.refresh_manager()
        if i == 2:
            self.refresh_event()
        if i == 0:
            self.render()

    def build_author(self):
        L = self.L
        layout = self.page()
        fields = QFormLayout()
        self.name = QLineEdit("MyPlugin")
        self.command = QLineEdit("Run")
        self.description = QLineEdit()
        self.enable = QCheckBox(L("在插件管理器中启用", "Enable in Plugin Manager"))
        fields.addRow(L("插件名", "Plugin"), self.name)
        fields.addRow(L("命令", "Command"), self.command)
        fields.addRow(L("说明", "Description"), self.description)
        fields.addRow("", self.enable)
        layout.addLayout(fields)
        head = QHBoxLayout()
        head.addWidget(QLabel(L("执行顺序", "Actions")))
        head.addStretch()
        self.button(head, L("＋ 添加操作", "+ Action"), self.add_step)
        layout.addLayout(head)
        self.effects = QVBoxLayout()
        layout.addLayout(self.effects)
        layout.addStretch()
        self.add_step()

    def add_step(self):
        if len(self.steps) >= 24:
            return
        L = self.L
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        op = QComboBox()
        for title, kind in zip(
            (
                "变量赋值",
                "变量增减",
                "设置开关",
                "金币增减",
                "道具增减",
                "公共事件",
                "显示消息",
            ),
            ACTIONS,
            strict=True,
        ):
            op.addItem(L(title, kind), kind)
        idx = QSpinBox()
        idx.setRange(1, 99999)
        idx.setPrefix("#")
        value = QLineEdit("1")
        value.setPlaceholderText(L("数值", "Value"))
        key = QLineEdit()
        key.setPlaceholderText(L("参数名（可选）", "Parameter"))
        for item in (op, idx, value, key):
            line.addWidget(item)
        ref = (row, op, idx, value, key)

        def remove():
            if len(self.steps) > 1:
                self.steps.remove(ref)
                row.deleteLater()

        self.button(line, "×", remove).setFixedWidth(32)

        def change():
            kind = op.currentData()
            idx.setVisible(
                kind in ("setVariable", "addVariable", "setSwitch", "gainItem")
            )
            key.setVisible(kind != "commonEvent")
            value.setText(
                "true" if kind == "setSwitch" else "" if kind == "showText" else "1"
            )
            value.setPlaceholderText(
                L("消息内容", "Text") if kind == "showText" else L("数值", "Value")
            )

        op.currentIndexChanged.connect(change)
        self.steps.append(ref)
        self.effects.addWidget(row)

    def build_manager(self):
        layout = self.page()
        self.existing = QComboBox()
        for n in self.catalog["order"] + self.catalog["unregistered"]:
            status = "●" if n in self.catalog["enabled"] else "○"
            self.existing.addItem(status + "   " + n, n)
        layout.addWidget(self.existing)
        self.status = QCheckBox(self.L("启用", "Enabled"))
        layout.addWidget(self.status)
        self.after = QComboBox()
        layout.addWidget(self.after)
        self.fields = QFormLayout()
        layout.addLayout(self.fields)
        layout.addStretch()
        self.existing.currentIndexChanged.connect(self.refresh_manager)

    def refresh_manager(self):
        self.values = {}
        self.preview.clear()
        self.message.clear()
        while self.fields.rowCount():
            self.fields.removeRow(0)
        name = self.existing.currentData()
        self.status.setChecked(name in self.catalog["enabled"])
        self.after.clear()
        self.after.addItem(self.L("保持加载顺序", "Keep load order"), None)
        for n in self.catalog["order"]:
            if n != name:
                self.after.addItem(
                    self.L("载入于 ", "Load after ") + n + self.L(" 之后", ""), n
                )
        if not name:
            self.message.setText(self.L("暂无插件", "No plugins"))
            return
        try:
            info = metadata(self.p, name)
            self.preview.setPlainText(
                "\n".join(
                    [name, info["description"], "", *info["commands"], *info["hooks"]]
                )
            )
            row = next((v for v in self.rows if v["name"] == name), {})
            for k, rule in list(info["parameters"].items())[:100]:
                current = str(row.get("parameters", {}).get(k, rule.get("default", "")))
                field = QLineEdit(current)
                field.setToolTip(rule.get("desc", k))
                self.fields.addRow(rule.get("text", k)[:26], field)
                self.values[k] = (field, current)
        except (ValueError, OSError) as e:
            self.message.setText(str(e))

    def build_event(self):
        L = self.L
        layout = self.page()
        form = QFormLayout()
        self.plugin = QComboBox()
        self.plugin.addItems(self.catalog["enabled"])
        self.op = QComboBox()
        self.op.setEditable(self.p.version == "MV")
        self.args = QLineEdit()
        self.args.setPlaceholderText(
            L("参数以空格分隔", "Space-separated arguments")
            if self.p.version == "MV"
            else '{"key":"value"}'
        )
        self.map = QComboBox()
        for mid in sorted(self.p.maps):
            self.map.addItem(f"M{mid}   " + self.p.name(mid), mid)
        self.map.setCurrentIndex(max(0, self.map.findData(self.p.focus)))
        self.event = QComboBox()
        self.page_number = QComboBox()
        self.line = QComboBox()
        for title, field in zip(
            (
                L("插件", "Plugin"),
                L("命令", "Command"),
                L("参数", "Arguments"),
                L("地图", "Map"),
                L("事件", "Event"),
                L("事件页", "Page"),
                L("插入位置", "Insert before"),
            ),
            (
                self.plugin,
                self.op,
                self.args,
                self.map,
                self.event,
                self.page_number,
                self.line,
            ),
            strict=True,
        ):
            form.addRow(title, field)
        layout.addLayout(form)
        layout.addStretch()
        self.plugin.currentIndexChanged.connect(self.refresh_event)
        self.map.currentIndexChanged.connect(self.events)
        self.event.currentIndexChanged.connect(self.event_pages)
        self.page_number.currentIndexChanged.connect(self.lines)
        self.events()

    def refresh_event(self):
        self.op.clear()
        self.args.clear()
        self.message.clear()
        if not self.plugin.currentText():
            self.message.setText(self.L("暂无已启用的插件", "No enabled plugins"))
            return
        try:
            info = metadata(self.p, self.plugin.currentText())
            self.op.addItems(
                [info["native"]] if info["native"] else list(info["commands"])
            )
            self.preview.setPlainText(
                json.dumps(
                    info["commands"] or list(info["parameters"]),
                    ensure_ascii=False,
                    indent=2,
                )
            )
        except (OSError, ValueError) as e:
            self.message.setText(str(e))

    def events(self):
        self.event.clear()
        if self.map.currentData() is not None:
            for e in self.p.map(self.map.currentData())["events"]:
                if e:
                    self.event.addItem(f"E{e['id']}   {e['name']}", e["id"])

    def event_pages(self):
        self.page_number.clear()
        if self.event.currentData():
            pages = self.p.event(self.map.currentData(), self.event.currentData())[
                "pages"
            ]
            for i in range(1, len(pages) + 1):
                self.page_number.addItem(str(i), i)

    def lines(self):
        self.line.clear()
        if not self.page_number.currentData():
            return
        commands = self.p.event(self.map.currentData(), self.event.currentData())[
            "pages"
        ][self.page_number.currentData() - 1]["list"]
        for i, c in enumerate(commands, 1):
            if c["code"] < 400:
                self.line.addItem(
                    f"{i}   ·   {c['code']}   " + dump(c["parameters"])[:30],
                    (i, c["code"]),
                )

    def build(self):
        if self.pages.currentIndex() == 1:
            name = self.existing.currentData()
            check(name, "请先选择插件。")
            a = {
                "name": name,
                "enabled": self.status.isChecked(),
                "parameters": {
                    k: f.text()
                    for k, (f, old) in self.values.items()
                    if f.text() != old
                },
            }
            if self.after.currentData():
                a["after"] = self.after.currentData()
            return "revise_plugin", a
        if self.pages.currentIndex() == 2:
            check(self.line.currentData() and self.op.currentText(), "请指定事件命令。")
            i, code = self.line.currentData()
            args = self.args.text()
            return "stage_plugin_command", {
                "name": self.plugin.currentText(),
                "command": self.op.currentText(),
                "arguments": args.split()
                if self.p.version == "MV"
                else json.loads(args or "{}"),
                "mapId": self.map.currentData(),
                "eventId": self.event.currentData(),
                "page": self.page_number.currentData(),
                "line": i,
                "expectedCode": code,
            }
        a = {
            "name": self.name.text(),
            "command": self.command.text(),
            "enabled": self.enable.isChecked(),
            "effects": [],
        }
        if self.description.text():
            a["description"] = self.description.text()
        for _, op, idx, value, key in self.steps:
            kind = op.currentData()
            val = value.text()
            if kind == "setSwitch":
                check(
                    val.casefold() in ("true", "false", "0", "1", "开启", "关闭"),
                    "开关值请填 true 或 false。",
                )
                val = val.casefold() in ("true", "1", "开启")
            elif kind != "showText":
                check(val.lstrip("-").isdigit(), "请填写整数。")
                val = int(val)
            e = {"kind": kind, "value": val}
            if kind in ("setVariable", "addVariable", "setSwitch", "gainItem"):
                e["id"] = idx.value()
            if key.text() and kind != "commonEvent":
                e["key"] = key.text()
            a["effects"].append(e)
        return "draft_native_plugin", a

    def render(self):
        from .catalog import registry, validate

        try:
            name, a = self.build()
            validate(registry(self.p)[name]["parameters"], a)
            trial = self.p.fork()
            result = trial.stage(name, a)
            if name == "stage_plugin_command":
                text = json.dumps(result["inserted"], ensure_ascii=False, indent=2)
            elif name == "draft_native_plugin":
                text = trial.assets[path(a["name"])].decode()
            else:
                row = next(v for v in manifest(trial) if v["name"] == a["name"])
                text = json.dumps(row, ensure_ascii=False, indent=2)
            self.preview.setPlainText(text)
            self.message.setText(self.w.translated(result["summary"]))
            return name, a
        except (ValueError, TypeError, KeyError, OSError) as exc:
            self.preview.clear()
            self.message.setText(self.w.translated(str(exc)))
            return None

    def submit(self):
        if self.w.busy or self.w.restricted_mode():
            return
        if not self.w.plugins.isChecked():
            self.message.setText(
                self.L(
                    "请先在权限菜单中允许插件修改。",
                    "Allow plugin changes in Permissions first.",
                )
            )
            return
        item = self.render()
        if not item:
            return
        self.save.setEnabled(False)

        async def stage():
            try:
                await self.w.ws.handle(
                    "manual",
                    self.w.payload(
                        rev=self.rev, method=item[0], args=item[1], allowPlugin=True
                    ),
                )
                return True
            except (ValueError, OSError) as exc:
                self.message.setText(str(exc))
                return False
            finally:
                self.save.setEnabled(True)

        def done(ok):
            if ok:
                self.accept()
                self.w.goto(5)

        self.w.launch(stage(), done)
