"""Local knowledge search and link navigation in the project library."""

from datetime import datetime
from html import escape
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QListWidget, QWidget, QVBoxLayout
from .lore import Library, KINDS
from .widgets import line, btn, choose, label, viewer, box, row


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
        self.preview.setOpenExternalLinks(False)
        self.preview.anchorClicked.connect(self.follow)
        top = row((self.query, 1), self.filter, self.add)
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
            d["journal"], d["facts"], self.host.ws.note["text"], self.host.e.book.rows
        )
        self.query.setPlaceholderText(
            tr("搜索人物、地点、设定或 #标签", "Search people, places, facts or #tags")
        )
        self.add.setText(tr("新建笔记", "New note"))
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
        self.keys = self.index.search(self.query.text(), self.filter.currentData())
        self.results.blockSignals(True)
        self.results.clear()
        for key in self.keys:
            item = self.index.items[key]
            title = (
                tr("工程约定", "Rules")
                if key[0] == "rules"
                else " ".join(item.title.split())
            )
            self.results.addItem(title[:90] + "\n" + tr(*KINDS[key[0]]))
        self.results.blockSignals(False)
        n = len(self.keys)
        self.count.setText(tr(f"{n} 条记忆", f"{n} results"))
        if not n:
            self.key = None
            self.actions = []
            self.source.clear()
            self.edit.hide()
            self.back.setEnabled(False)
            self.preview.setPlainText(
                tr("没有匹配的记忆", "No matches")
                if self.index.items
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
