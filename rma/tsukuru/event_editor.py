"""Editable NPC and message drafts shared by chat and the project map."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QPlainTextEdit, QVBoxLayout

from .transfers import landing
from .understand import dialogue_blocks
from .widgets import Canvas, box, btn, choose, label, line, row, spin


class EventEditor(QDialog):
    def __init__(self, window, mid, event=None, fields=None):
        super().__init__(window)
        self.w = window
        self.p = window.e.project
        self.rev = self.p.rev
        self.L = window.L
        self.e = event
        self.mid = mid
        self.fields = dict(fields or {})
        self.outside = False
        self.setWindowTitle(
            self.L("修改对白", "Edit dialogue")
            if event
            else self.L("创建角色", "Create NPC")
        )
        self.resize(650 if event else 810, 480)
        self.save = btn(self.L("加入草稿", "Add to draft"), self.stage, "go")
        self.status = label("", "muted")
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText(self.L("输入对白…", "Enter dialogue…"))
        title = label(
            self.windowTitle() if not event else window.demo_name(event["name"]),
            "title",
        )
        self.text.textChanged.connect(self.validate)
        if event:
            self.blocks = list(dialogue_blocks(event))
            self.lines = choose()
            for index, b in enumerate(self.blocks):
                self.lines.addItem(
                    f"P{b['page']}   L{b['line']}     {b['text'][:52]}", index
                )
            self.before = QPlainTextEdit()
            self.before.setReadOnly(True)
            find = self.fields.get("find")
            if self.fields.get("page") and self.fields.get("line"):
                self.lines.setCurrentIndex(
                    next(
                        (
                            i
                            for i, b in enumerate(self.blocks)
                            if (b["page"], b["line"])
                            == (self.fields["page"], self.fields["line"])
                        ),
                        0,
                    )
                )
            elif find:
                self.lines.setCurrentIndex(
                    next((i for i, b in enumerate(self.blocks) if find in b["text"]), 0)
                )
            self.lines.currentIndexChanged.connect(self.select)
            self.select()
            content = box(
                self.lines,
                label(self.L("原文", "Original"), "muted"),
                (self.before, 1),
                label(self.L("新对白", "Replacement"), "muted"),
                (self.text, 1),
            )
        else:
            self.maps = choose()
            for k in sorted(self.p.maps):
                self.maps.addItem(f"#{k:03}   {window.demo_name(self.p.name(k))}", k)
            self.maps.setCurrentIndex(self.maps.findData(mid))
            self.name = line(self.L("角色名称", "Name"))
            self.name.setMaxLength(100)
            self.name.setText(self.fields.get("name", ""))
            self.art = None
            self.sprite = choose()
            self.sprite.addItem(self.L("无行走图", "No sprite"), "")
            for sheet in sorted(self.p.sheets):
                self.sprite.addItem(sheet, sheet)
            self.index = spin(0, 0, 7)
            self.index.setFixedWidth(70)
            self.index.setEnabled(False)
            self.sprite.currentIndexChanged.connect(self.sprite_changed)
            self.again = QPlainTextEdit()
            self.again.setPlainText(self.fields.get("repeatText", ""))
            self.again.setPlaceholderText(
                self.L("再次交谈时的对白（选填）", "Return visit (optional)")
            )
            self.canvas = Canvas()
            self.canvas.selected.connect(self.set_point)
            self.x, self.y = spin(0, 0), spin(0, 0)
            self.x.valueChanged.connect(self.validate)
            self.y.valueChanged.connect(self.validate)
            self.name.textChanged.connect(self.validate)
            self.maps.currentIndexChanged.connect(self.map_changed)
            self.map_changed()
            self.text.setPlainText(self.fields.get("text", ""))
            card = box((self.canvas, 1))
            card.layout().setContentsMargins(12, 12, 12, 12)
            card.setObjectName("mapCard")
            card.setAttribute(Qt.WA_StyledBackground)
            left = box(
                self.maps,
                (card, 1),
                row(label("X"), (self.x, 1), label("Y"), (self.y, 1)),
            )
            self.workshop = btn(self.L("工坊", "Forge"), self.design)
            self.workshop.setToolTip(self.L("行走图工坊", "Sprite Forge"))
            self.workshop.setVisible(not self.p.legacy)
            if self.fields.get("art"):
                self.attach(self.fields["art"])
            right = box(
                self.name,
                row((self.sprite, 1), self.index, self.workshop),
                label(self.L("初次交谈", "First visit"), "muted"),
                (self.text, 1),
                label(self.L("再次交谈", "Return visit"), "muted"),
                (self.again, 1),
            )
            content = row((left, 11), (right, 10))
        main = QVBoxLayout(self)
        main.setContentsMargins(24, 22, 24, 22)
        main.addWidget(
            box(
                row(
                    title,
                    None,
                    label(f"M{mid:03} E{event['id']:03}" if event else "", "mono"),
                ),
                (content, 1),
                row(
                    (self.status, 1),
                    btn(self.L("取消", "Cancel"), self.reject),
                    self.save,
                ),
                space=16,
            )
        )
        self.validate()

    def design(self):
        self.w.open_forge(
            dict(name=self.name.text(), forge=self.fields.get("forge", {})), self
        )

    def attach(self, art):
        import base64
        from PySide6.QtGui import QPixmap, QIcon
        from PySide6.QtCore import QSize

        if self.art:
            self.sprite.removeItem(self.sprite.findData("$" + self.art["name"]))
        self.art = art
        sprite = "$" + art["name"]
        pix = QPixmap()
        pix.loadFromData(base64.b64decode(art["png"]), "PNG")
        frame = pix.copy(pix.width() // 3, 0, pix.width() // 3, pix.height() // 4)
        self.sprite.setIconSize(QSize(28, 28))
        self.sprite.addItem(QIcon(frame), sprite, sprite)
        self.sprite.setCurrentIndex(self.sprite.count() - 1)
        self.validate()

    def sprite_changed(self):
        name = self.sprite.currentData()
        self.index.setEnabled(
            bool(name and "$" not in name[:2] and self.p.version != "XP")
        )
        self.index.setValue(0)
        self.validate()

    def select(self):
        block = self.blocks[self.lines.currentIndex()]
        self.before.setPlainText(block["text"])
        self.text.setPlainText(self.fields.get("text", block["text"]))

    def map_changed(self):
        self.outside = False
        self.mid = self.maps.currentData()
        self.canvas.load(self.p, self.mid)
        g = self.canvas.g
        self.x.setMaximum(g.w - 1)
        self.y.setMaximum(g.h - 1)
        if "x" in self.fields:
            self.set_point(self.fields["x"], self.fields["y"])
            if self.fields["x"] >= g.w or self.fields["y"] >= g.h:
                self.status.setText(
                    self.L(
                        "坐标超出地图，请重新选点。", "Out of bounds. Choose a tile."
                    )
                )
                self.save.setEnabled(False)
                self.outside = True
        else:
            x, y = (
                self.p.start[1:]
                if self.mid == self.p.start[0]
                else (g.w // 2, g.h // 2)
            )
            for radius in range(1, 10):
                for xy in (
                    (x + radius, y),
                    (x - radius, y),
                    (x, y + radius),
                    (x, y - radius),
                ):
                    if self.available(*xy):
                        self.set_point(*xy)
                        return
            self.set_point(x, y)
        self.fields.pop("x", None)

    def available(self, x, y):
        return (
            [self.mid, x, y] != self.p.start
            and (x, y) not in {(e["x"], e["y"]) for e in self.canvas.g.m["events"]}
            and landing(self.canvas.g, x, y) in ("clear", "unknown_tile")
        )

    def set_point(self, x, y):
        self.outside = False
        self.x.setValue(x)
        self.y.setValue(y)
        self.validate()

    def validate(self):
        if self.sender() in (getattr(self, "x", None), getattr(self, "y", None)):
            self.outside = False
        if self.outside:
            return
        text = self.text.toPlainText()
        valid = bool(text.strip())
        state = ""
        if self.e:
            old = self.before.toPlainText()
            valid = valid and text != old
            if self.p.legacy and text.count("\n") != old.count("\n"):
                valid = False
                state = self.L("请保留原行数", "Keep the original line count")
            elif text.count("\n") >= max(4, old.count("\n") + 1):
                valid = False
                state = self.L("一个对话框最多四行", "Up to four lines per message")
        else:
            x, y = self.x.value(), self.y.value()
            self.canvas.tile = x, y
            self.canvas.update()
            if not self.available(x, y):
                state = self.L("请选择可通行的空格", "Select a free walkable tile")
                valid = False
            elif landing(self.canvas.g, x, y) == "unknown_tile":
                state = self.L("图块通行未知", "Unknown tile passability")
            elif not self.sprite.currentData():
                state = self.L("未选择行走图", "No sprite selected")
            valid = valid and bool(self.name.text().strip())
        self.status.setText(state)
        self.save.setEnabled(valid)

    def stage(self):
        if not self.save.isEnabled() or self.w.busy:
            return
        if self.rev != self.w.ws.rev:
            self.status.setText(
                self.L(
                    "工程已更新，请重新打开。", "Project changed. Reopen the editor."
                )
            )
            return
        text = self.text.toPlainText()
        if self.e:
            b = self.blocks[self.lines.currentIndex()]
            method = "revise_dialogue"
            args = dict(
                mapId=self.mid,
                eventId=self.e["id"],
                page=b["page"],
                line=b["line"],
                oldText=b["text"],
                text=text,
            )
        else:
            method = "draft_event"
            args = dict(
                mapId=self.mid,
                type="npc",
                name=self.name.text().strip(),
                x=self.x.value(),
                y=self.y.value(),
                text=text,
                character=self.sprite.currentData(),
                characterIndex=self.index.value(),
            )
            if self.again.toPlainText().strip():
                args["repeatText"] = self.again.toPlainText()
        art = None
        if (
            not self.e
            and self.art
            and self.sprite.currentData() == "$" + self.art["name"]
        ):
            art = self.art
        if self.w.restricted_mode():
            return
        self.save.setEnabled(False)

        async def submit():
            try:
                await self.w.ws.handle(
                    "manual",
                    self.w.payload(rev=self.rev, method=method, args=args, sprite=art),
                )
                return True
            except ValueError as err:
                self.status.setText(str(err))
                self.save.setEnabled(True)
                return False

        def done(ok):
            if ok:
                self.accept()
                self.w.goto(5)

        self.w.launch(submit(), done)
