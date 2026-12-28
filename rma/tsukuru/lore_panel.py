"""Local knowledge search and link navigation in the project library."""

from datetime import datetime
from html import escape

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QListWidget, QVBoxLayout, QWidget

from .design_library import cards
from .lore import KINDS, Library
from .widgets import box, btn, choose, label, line, row, viewer


class LorePanel(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.trx = host.L
        self.index = None
        self.key = None
        self.history = []
        self.actions = []
        self.query = line()
        self.query.setMaxLength(200)
        self.query.setClearButtonEnabled(True)
        self.filter = choose()
        self.filter.setMinimumWidth(136)
        self.add = btn("", lambda: host.edit_lore(""), "go")
        self.count = label("", "muted")
        self.results = QListWidget()
        self.results.setObjectName("loreResults")
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.results.setTextElideMode(Qt.ElideRight)
        self.results.setAlternatingRowColors(False)
        self.results.setSpacing(1)
        self.source = label("", "muted")
        self.source.setWordWrap(True)
        self.source.setMaximumHeight(49)
        self.source.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.back = btn("", self.previous)
        self.edit = btn("", self.edit_current)
        self.preview = viewer()
        self.preview.setObjectName("lorePreview")
        self.preview.setOpenExternalLinks(False)
        self.preview.anchorClicked.connect(self.follow)
        self.order = choose()
        self.order.setMinimumWidth(134)
        self.more = btn("", self.options)
        top = row((self.query, 1), self.filter, self.order, self.more, self.add)
        self.count.setMinimumHeight(self.back.sizeHint().height())
        left = box(self.count, (self.results, 1))
        right = box(row(self.back, (self.source, 1), self.edit), (self.preview, 1))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(top)
        layout.addWidget(row((left, 2), (right, 3)), 1)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(110)
        self.timer.timeout.connect(self.apply)
        self.query.textChanged.connect(lambda: self.timer.start())
        self.query.returnPressed.connect(self.apply)
        self.filter.currentIndexChanged.connect(lambda: self.apply())
        self.order.currentIndexChanged.connect(lambda: self.apply())
        self.results.currentRowChanged.connect(self.select)

    def reset(self):
        self.timer.stop()
        self.index = None
        self.key = None
        self.history = []
        self.actions = []
        self.keys = []
        self.query.clear()
        self.results.clear()
        self.preview.clear()
        self.source.clear()
        self.filter.clear()

    def load(self):
        d = self.host.data
        if not d:
            return
        tr = self.trx
        self.index = Library(
            d["journal"],
            d["facts"],
            self.host.ws.note["text"],
            self.host.e.book.rows,
            cards(bool(getattr(self.host, "english", False))),
        )
        self.query.setPlaceholderText(
            tr("搜索记忆、设计参考或 #标签", "Search memories, guides or #tags")
        )
        self.query.setAccessibleName(tr("搜索知识库", "Search library"))
        self.results.setAccessibleName(tr("搜索结果", "Results"))
        self.filter.setAccessibleName(tr("来源", "Source"))
        self.order.setAccessibleName(tr("检索方式", "Search mode"))
        self.add.setText(tr("新建笔记", "New note"))
        self.more.setText(tr("管理", "Manage"))
        order = self.order.currentIndex()
        self.order.blockSignals(True)
        self.order.clear()
        self.order.addItems(
            [tr("关键词", "Exact"), tr("关联检索", "Related"), tr("时间线", "Timeline")]
        )
        self.order.setCurrentIndex(max(0, order))
        self.order.blockSignals(False)
        self.edit.setText(tr("编辑笔记", "Edit note"))
        self.back.setText(tr("返回", "Back"))
        kind = self.filter.currentData() or ""
        self.filter.blockSignals(True)
        self.filter.clear()
        for k, n in KINDS.items():
            self.filter.addItem(tr(*n), k)
        self.filter.setCurrentIndex(self.filter.findData(kind))
        self.filter.blockSignals(False)
        self.apply(self.key)

    def apply(self, prefer=None):
        self.timer.stop()
        if self.index is None:
            return
        tr = self.trx
        self.history = []
        mode = self.order.currentIndex()
        query = self.index.related if mode == 1 else self.index.search
        self.keys = query(self.query.text(), self.filter.currentData())
        if mode == 2:
            self.keys.sort(key=lambda k: -self.index.items[k].time)
        self.results.blockSignals(True)
        self.results.clear()
        for key in self.keys:
            item = self.index.items[key]
            title = (
                tr("工程约定", "Rules")
                if key[0] == "rules"
                else " ".join(item.title.split())
            )
            date = (
                datetime.fromtimestamp(item.time / 1000).strftime("%Y-%m-%d  ")
                if mode == 2 and item.time
                else ""
            )
            if key[0] == "guide":
                group = item.body.splitlines()[0].lstrip("#")
                caption = (
                    group
                    if self.filter.currentData() == "guide"
                    else tr(*KINDS["guide"]) + " · " + group
                )
            else:
                caption = date + tr(*KINDS[key[0]])
            self.results.addItem(title[:90] + "\n" + caption)
        self.results.blockSignals(False)
        n = len(self.keys)
        self.count.setText(tr(f"{n} 条结果", f"{n} results"))
        self.more.setEnabled(
            bool(
                n
                or self.host.data["journal"].get("noteUndo")
                or self.query.text().strip()
            )
        )
        if not n:
            self.key = None
            self.actions = []
            self.source.clear()
            self.edit.hide()
            self.back.setEnabled(False)
            self.preview.setPlainText(
                tr("没有匹配的记忆", "No matches")
                if self.query.text() or self.filter.currentData()
                else tr("暂无记忆", "No memories yet")
            )
        else:
            self.results.setCurrentRow(
                self.keys.index(prefer) if prefer in self.keys else 0
            )

    def select(self, i):
        if i >= 0 and self.index:
            self.history = []
            self.show_key(self.keys[i])

    def show_key(self, key):
        item = self.index.items[key]
        self.key = key
        self.results.blockSignals(True)
        self.results.setCurrentRow(self.keys.index(key) if key in self.keys else -1)
        self.results.blockSignals(False)
        self.back.setEnabled(bool(self.history))
        self.edit.setVisible(key[0] == "note")
        date = (
            datetime.fromtimestamp(item.time / 1000).strftime("%Y-%m-%d")
            if item.time
            else ""
        )
        source = self.trx(*KINDS[key[0]])
        if key[0] == "guide":
            source += self.trx(" · 内置", " · Built in")
        if key[0] == "task":
            source += self.trx(" · 历史摘要", " · Historical excerpt")
        text = "  ·  ".join(v for v in (source, date, item.source) if v)
        self.source.setText(text[:96])
        self.source.setToolTip("<p>" + escape(text) + "</p>")
        html, self.actions = self.index.render(key, self.trx)
        self.preview.setHtml(html)
        self.preview.moveCursor(self.preview.textCursor().MoveOperation.Start)
        # Jump to the first matching passage even in a long worldbuilding note.
        if key in self.keys:
            for term in self.query.text().split():
                found = self.preview.document().find(term)
                if not found.isNull():
                    self.preview.setTextCursor(found)
                    self.preview.ensureCursorVisible()
                    break

    def options(self):
        tr = self.trx
        menu = []
        if self.filter.currentData() != "guide" and self.host.e.store.get(
            "embedding", {}
        ).get("endpoint"):
            menu.append((tr("语义搜索", "Semantic search"), self.semantic))
        if self.key:
            menu.append((tr("关系图", "Graph"), self.graph))
        if self.key and self.key[0] == "note":
            menu.extend(
                [
                    (tr("批量关联", "Link notes"), self.link_notes),
                    (tr("删除笔记", "Delete note"), self.remove_note),
                ]
            )
        if self.host.data["journal"].get("noteUndo"):
            menu.append(
                (
                    tr("撤销笔记变更", "Undo note edit"),
                    lambda: self.host.update_book("undo_notes"),
                )
            )
        if menu:
            self.host.menu(self.more, menu)
        else:
            self.host.info(tr("暂无可管理的记录", "No entries"))

    def semantic(self):
        from PySide6.QtWidgets import QMessageBox

        from .embedding import query

        term = self.query.text().strip()
        if not term:
            self.query.setFocus()
            return
        keys = [
            k for k in self.index.items if k[0] in ("note", "fact", "rules", "lesson")
        ]
        if not keys:
            return
        if (
            QMessageBox.question(
                self,
                "Tsukuru",
                self.trx(
                    "将当前工程的笔记、生效设定、约定、反馈及查询发送至已配置的向量服务？",
                    "Send this project's notes, facts, rules, feedback and query to the configured embedding service?",
                ),
            )
            != QMessageBox.Yes
        ):
            return
        docs = {
            str(i): dict(
                text=self.index.items[k].title + "\n" + self.index.items[k].body
            )
            for i, k in enumerate(keys)
        }

        def show(report):
            if self.query.text().strip() != term:
                return
            found = list(dict.fromkeys(keys[int(v["name"])] for v in report["matches"]))
            self.timer.stop()
            self.keys = [k for k in found if k in self.index.items]
            self.results.blockSignals(True)
            self.results.clear()
            for k in self.keys:
                self.results.addItem(
                    self.index.items[k].title[:90] + "\n" + self.trx(*KINDS[k[0]])
                )
            self.results.blockSignals(False)
            self.count.setText(
                self.trx("语义搜索", "Semantic search") + f"  {len(self.keys)}"
            )
            if self.keys:
                self.results.setCurrentRow(0)

        self.host.launch(query(self.host.e.store, self.host.e.book, term, docs), show)

    def remove_note(self):
        from PySide6.QtWidgets import QMessageBox

        if (
            self.key
            and QMessageBox.question(
                self,
                "Tsukuru",
                self.trx("删除笔记？", "Delete note?") + "\n" + self.key[1],
            )
            == QMessageBox.Yes
        ):
            self.host.update_book("delete_note", name=self.key[1])

    def link_notes(self):
        from PySide6.QtWidgets import QAbstractItemView, QDialog, QDialogButtonBox

        if not self.key:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.key[1])
        box = QVBoxLayout(dialog)
        notes = QListWidget(dialog)
        notes.setSelectionMode(QAbstractItemView.MultiSelection)
        notes.addItems(
            sorted(k[1] for k in self.index.items if k[0] == "note" and k != self.key)
        )
        box.addWidget(notes)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        box.addWidget(buttons)
        if dialog.exec() and notes.selectedItems():
            self.host.update_book(
                "link_notes",
                name=self.key[1],
                targets=[v.text() for v in notes.selectedItems()],
            )

    def graph(self):
        from PySide6.QtGui import QBrush, QColor, QPen
        from PySide6.QtWidgets import QDialog, QGraphicsScene, QGraphicsView

        if not self.key:
            return
        dialog = QDialog(self)
        dialog.resize(770, 495)
        dialog.setWindowTitle(self.trx("关系图", "Graph"))
        layout = QVBoxLayout(dialog)
        scene = QGraphicsScene(dialog)
        view = QGraphicsView(scene)
        layout.addWidget(view)
        focus = self.key
        links = self.index.neighbors(focus)
        nodes = [(focus, 0, 0)] + [
            (k, 235 if i % 2 else -235, (i // 2 - (len(links) - 1) // 4) * 56)
            for i, k in enumerate(links)
        ]
        for k, x, y in nodes[1:]:
            scene.addLine(0, 0, x, y, QPen(QColor("#a6b9ca")))
        for k, x, y in nodes:
            block = scene.addRect(
                x - 88,
                y - 18,
                176,
                36,
                QPen(QColor("#b0c7d8")),
                QBrush(QColor("#dceefb" if k == focus else "#f5f8fb")),
            )
            text = self.index.items[k].title
            node = scene.addSimpleText(
                view.fontMetrics().elidedText(text, Qt.ElideRight, 158)
            )
            node.setBrush(QBrush(QColor("#173951")))
            node.setPos(
                x - node.boundingRect().width() / 2,
                y - node.boundingRect().height() / 2,
            )
            for item in (node, block):
                item.setToolTip(escape(text))
                item.setData(0, nodes.index((k, x, y)))
                item.setCursor(Qt.PointingHandCursor)
        view.centerOn(0, 0)

        def click(event):
            item = view.itemAt(event.position().toPoint())
            if item and item.data(0) is not None:
                key = nodes[item.data(0)][0]
                if key != self.key:
                    self.history.append(self.key)
                    self.show_key(key)
                dialog.accept()

        view.mousePressEvent = click
        dialog.exec()

    def previous(self):
        if self.history:
            self.show_key(self.history.pop())

    def edit_current(self):
        if self.key and self.key[0] == "note":
            self.host.edit_lore(self.key[1])

    def follow(self, url):
        if url.scheme() != "lore" or not url.path().isdigit():
            return
        i = int(url.path())
        if i >= len(self.actions):
            return
        op, target = self.actions[i]
        if op == "open":
            self.history = (self.history + [self.key])[-50:]
            self.show_key(target)
        elif op == "search":
            self.filter.setCurrentIndex(0)
            self.query.setText(target)
            self.apply()
        else:
            self.host.edit_lore(target)
