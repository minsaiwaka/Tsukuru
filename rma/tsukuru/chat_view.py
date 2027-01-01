"""Conversation canvas and navigation by user turn."""

import math
import re
from copy import deepcopy
from html import escape

from PySide6.QtCore import QPoint, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor,
    QPainter,
    QTextBlockFormat,
    QTextCursor,
    QTextDocument,
    QTextOption,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from .shell import button
from .widgets import box, label, row


class Timeline(QWidget):
    def __init__(self, chat):
        super().__init__()
        self.chat = chat
        self.setFixedWidth(30)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.hover = -1
        self.current = -1
        self.setCursor(Qt.ArrowCursor)

    def positions(self):
        count = len(self.chat.questions)
        if not count:
            return []
        interval = min(12, max(1, self.height() - 24) / max(1, count - 1))
        top = (self.height() - interval * (count - 1)) / 2
        return [round(top + i * interval) for i in range(count)]

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        ys = self.positions()
        gap = max(1, math.ceil(len(ys) * 4 / max(1, self.height() - 24)))
        bar = self.chat.verticalScrollBar()
        start = bar.value()
        end = start + self.chat.viewport().height()
        if ys and self.hasFocus():
            painter.setBrush(QColor("#e8efe6"))
            painter.drawRoundedRect(5, max(0, ys[0] - 9), 22, ys[-1] - ys[0] + 18, 9, 9)
        for i in range(0, len(ys), gap):
            y = ys[i]
            if i in (self.current, self.hover):
                continue
            question = self.chat.questions[i]
            visible = start <= question.y() < end
            painter.setBrush(QColor("#83998e" if visible else "#cbd3ca"))
            painter.drawRoundedRect(10, y - 1, 10 if visible else 7, 2, 1, 1)
        for i, ink in ((self.current, "#436d5c"), (self.hover, "#235641")):
            if 0 <= i < len(ys):
                painter.setBrush(QColor(ink))
                painter.drawRoundedRect(
                    10,
                    ys[i] - 1,
                    16 if i == self.hover or self.hasFocus() else 11,
                    2,
                    1,
                    1,
                )

    def target(self, y):
        ys = self.positions()
        if not ys or y < ys[0] - 8 or y > ys[-1] + 8:
            return -1
        if y >= ys[-1]:
            return len(ys) - 1
        if y <= ys[0]:
            return 0
        return min(range(len(ys)), key=lambda i: abs(ys[i] - y))

    def preview(self, i):
        if i == self.hover:
            return
        self.hover = i
        self.setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)
        self.update()
        if i < 0:
            QToolTip.hideText()
            return
        text = " ".join(self.chat.questions[i].message.split())
        short = self.fontMetrics().elidedText(text, Qt.ElideRight, 360)
        QToolTip.showText(
            self.mapToGlobal(QPoint(20, self.positions()[i])),
            f"<span>{i + 1}　{escape(short)}</span>",
            self,
        )

    def mouseMoveEvent(self, event):
        i = self.target(event.position().y())
        self.preview(i)
        if event.buttons() & Qt.LeftButton and i >= 0:
            self.chat.jump(i)

    def mousePressEvent(self, event):
        i = self.target(event.position().y())
        if event.button() == Qt.LeftButton and i >= 0:
            self.chat.jump(i)

    def leaveEvent(self, event):
        self.preview(-1)

    def wheelEvent(self, event):
        bar = self.chat.verticalScrollBar()
        bar.setValue(bar.value() - event.angleDelta().y())

    def keyPressEvent(self, event):
        positions = {
            Qt.Key_Up: self.current - 1,
            Qt.Key_Down: self.current + 1,
            Qt.Key_PageUp: max(0, self.current - 10),
            Qt.Key_PageDown: min(len(self.chat.questions) - 1, self.current + 10),
            Qt.Key_Home: 0,
            Qt.Key_End: len(self.chat.questions) - 1,
        }
        if event.key() in positions:
            self.preview(-1)
            self.chat.jump(positions[event.key()])
        else:
            super().keyPressEvent(event)


class LocalDocument(QTextDocument):
    def loadResource(self, kind, url):
        # Message text may contain file references or remote images.
        return None


class MessageText(QTextEdit):
    def __init__(self, text, markdown=False):
        super().__init__()
        self.setObjectName("messageText")
        self.setDocument(LocalDocument(self))
        self.setReadOnly(True)
        self.setUndoRedoEnabled(False)
        self.setFrameShape(QFrame.NoFrame)
        self.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        )
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setTabChangesFocus(True)
        self.setFocusPolicy(Qt.ClickFocus)
        doc = self.document()
        doc.setDocumentMargin(0)
        doc.documentLayout().documentSizeChanged.connect(self.fit)
        if markdown and re.search(r"(?m)^#{1,6} |^\s*[-*] |\*\*|\x60|^\|.+\|", text):
            flags = QTextDocument.MarkdownFeature
            doc.setMarkdown(text, flags.MarkdownDialectGitHub | flags.MarkdownNoHTML)
        else:
            self.setPlainText(text)
        cursor = QTextCursor(doc)
        cursor.select(QTextCursor.Document)
        line = QTextBlockFormat()
        line.setLineHeight(118, QTextBlockFormat.ProportionalHeight.value)
        cursor.mergeBlockFormat(line)
        self.fit()

    def fit(self, *_):
        height = math.ceil(self.document().size().height()) + 2
        if self.horizontalScrollBar().maximum():
            height += self.horizontalScrollBar().sizeHint().height()
        if self.minimumHeight() != height:
            self.setFixedHeight(height)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def wheelEvent(self, event):
        if event.angleDelta().x() and self.horizontalScrollBar().maximum():
            super().wheelEvent(event)
        else:
            event.ignore()

    def extend(self, text):
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text)


class Question(QWidget):
    def __init__(self, text):
        super().__init__()
        self.message = text
        self.text = MessageText(text)
        self.bubble = box(self.text)
        self.bubble.setObjectName("questionBubble")
        self.bubble.layout().setContentsMargins(16, 7, 16, 9)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.addStretch()
        layout.addWidget(self.bubble)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.natural = None

    def resizeEvent(self, event):
        if self.natural is None:
            metrics = self.text.fontMetrics()
            self.natural = (
                max(
                    metrics.horizontalAdvance(line) for line in self.message.split("\n")
                )
                + 36
            )
        self.bubble.setFixedWidth(min(round(self.width() * 0.84), self.natural))


class Activity(QWidget):
    def __init__(self, L):
        super().__init__()
        self.L = L
        self.steps = []
        self.toggle = button("terminal", "", self.expand, "activity", 16)
        self.detail = MessageText("")
        self.detail.setObjectName("stepDetail")
        self.panel = box(self.detail)
        self.panel.setObjectName("stepPanel")
        self.panel.layout().setContentsMargins(15, 1, 0, 1)
        self.panel.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(row(self.toggle, None))
        layout.addWidget(self.panel)
        self.hide()

    def render(self, steps, todos):
        self.steps = steps
        self.todos = todos
        self.setVisible(bool(steps or todos))
        count = len(steps)
        errors = sum(bool(item.get("error")) for item in steps)
        self.caption = (
            self.L(f"已执行 {count} 步", f"{count} steps")
            if steps
            else self.L("任务进度", "Task progress")
        )
        if errors:
            self.caption += self.L(f" · {errors} 步异常", f" · {errors} failed")
        self.toggle.setAccessibleName(self.caption)
        self.display()

    def expand(self):
        self.panel.setVisible(self.panel.isHidden())
        self.display()

    def display(self):
        self.toggle.setToolTip(
            self.L("展开步骤", "Show steps")
            if self.panel.isHidden()
            else self.L("收起步骤", "Hide steps")
        )
        self.toggle.setText(
            self.caption + ("   ›" if self.panel.isHidden() else "   ⌄")
        )
        if not self.panel.isHidden():
            icons = {"pending": "○", "in_progress": "●", "completed": "✓"}
            lines = [
                icons.get(t["status"], "○") + "  " + t["content"] for t in self.todos
            ]
            lines.extend(
                ("×  " if s.get("error") else "·  ")
                + str(s.get("summary") or s.get("tool", ""))
                for s in self.steps
            )
            self.detail.setPlainText("\n".join(lines))


class ChatView(QScrollArea):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidget(box(None, space=23))
        self.stack = self.widget().layout()
        self.stack.setContentsMargins(4, 11, 12, 10)
        self.timeline = Timeline(self)
        self.questions = []
        self.items = []
        self.pinned = True
        self.session = None
        self.rendered = []
        self.live = None
        self.down = button("down", "", self.bottom, "jumpEnd", 17)
        self.down.setParent(self.viewport())
        self.down.setFixedSize(34, 34)
        self.down.hide()
        bar = self.verticalScrollBar()
        bar.valueChanged.connect(self.scrolled)
        bar.rangeChanged.connect(self.adjust_scroll)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.down.move(self.viewport().width() // 2 - 17, self.viewport().height() - 44)

    def adjust_scroll(self, *_):
        if self.pinned:
            self.bottom()
        self.scrolled()

    def bottom(self):
        bar = self.verticalScrollBar()
        self.pinned = True
        bar.setValue(bar.maximum())

    def scrolled(self, *_):
        bar = self.verticalScrollBar()
        self.pinned = bar.maximum() - bar.value() < 4
        self.down.setVisible(bar.maximum() - bar.value() > 60)
        self.down.raise_()
        index = len(self.questions) - 1
        if not self.pinned:
            index = max(
                (i for i, w in enumerate(self.questions) if w.y() <= bar.value() + 28),
                default=0,
            )
        self.indicate(index)

    def jump(self, i):
        if 0 <= i < len(self.questions):
            self.verticalScrollBar().setValue(max(0, self.questions[i].y() - 12))
            self.indicate(i)

    def indicate(self, index):
        rail = self.timeline
        rail.current = index
        if 0 <= index < len(self.questions):
            rail.setAccessibleDescription(f"{index + 1} / {len(self.questions)}")
        else:
            rail.setAccessibleDescription("")
        rail.update()

    def add(self, widget):
        self.stack.insertWidget(self.stack.count() - 1, widget)
        widget.show()

    def question(self, text):
        w = Question(text)
        self.questions.append(w)
        self.add(w)
        self.items.append(text)

    def actions(self, entries):

        # URLs are locally generated indices. Never interpret reply text as an action.
        pieces = []
        for k, a in entries:
            title = escape(a["label"])
            pieces.append(
                f'<a href="action:{k}" style="color:#356451;text-decoration:none">{title}&nbsp;↗</a>'
            )
        sep = (
            "<br>"
            if any(a["op"] in ("choose", "clarify") for _, a in entries)
            else "　 "
        )
        links = QLabel()
        links.setObjectName("chatLinks")
        links.setTextFormat(Qt.RichText)
        links.setWordWrap(True)
        links.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        links.setTextInteractionFlags(
            Qt.LinksAccessibleByMouse | Qt.LinksAccessibleByKeyboard
        )
        links.setText('<p style="line-height:150%">' + sep.join(pieces) + "</p>")
        links.linkActivated.connect(lambda url: self.host.follow_link(QUrl(url)))
        return links

    def reply(self, m, entries, stream=False):
        L = self.host.L
        text = m.get("content", "")
        status = "   ".join(
            self.host.translated(m[k]) for k in ("state", "delivery") if m.get(k)
        )
        if m.get("verification") in ("已检查", "已试玩", "待确认"):
            status = self.host.translated(m["verification"]) + "  " + status
        steps = m.get("trace", [])
        content = []
        if steps or m.get("todos") or stream:
            activity = Activity(L)
            content.append(activity)
        body = MessageText(text, not m.get("local"))
        if not text:
            body.hide()
        content.append(body)
        if stream:
            progress = label(L("正在处理…", "Working…"), "chatMeta")
            content.append(progress)
            self.live = (activity, body, progress)
        if m.get("diffRows") and m.get("delivery") not in ("已撤销", "已放弃"):
            content.append(MessageText("\n".join(m["diffRows"])))
        if entries:
            content.append(self.actions(entries))
        if not stream:

            def copy():
                QApplication.clipboard().setText(text)
                self.host.info(L("已复制", "Copied"))

            controls = []
            if text:
                controls.append(
                    button(
                        "copy", "", copy, "copyReply", 15, L("复制回复", "Copy reply")
                    )
                )
            if status:
                controls.append(label(status, "chatMeta"))
            if controls:
                content.append(row(*controls, None))
        message = box(*content, space=8)
        if steps or m.get("todos") or stream:
            activity.render(steps, m.get("todos", []))
        self.add(message)
        self.items.append(text)

    def show_messages(self, history):
        L = self.host.L
        self.timeline.preview(-1)
        self.timeline.setAccessibleName(L("对话时间轴", "Conversation timeline"))
        self.down.setToolTip(L("回到最新消息", "Jump to latest"))
        self.down.setAccessibleName(self.down.toolTip())
        key = (self.host.ui_language, self.host.ws.sid)
        same_thread = self.session and key[1] == self.session[1]
        anchor = self.timeline.current if same_thread and not self.pinned else None
        visible = []
        for message in history:
            raw = {
                k: message[k]
                for k in (
                    "role",
                    "state",
                    "delivery",
                    "verification",
                    "diffRows",
                    "content",
                    "local",
                    "actions",
                    "todos",
                )
                if k in message
            }
            raw["trace"] = [
                {k: s[k] for k in ("type", "error", "tool", "summary") if k in s}
                for s in message.get("trace", [])
                if s.get("type") == "step"
            ]
            visible.append(raw)
        if self.live is None and self.session == key and self.rendered == visible:
            return
        # Keep previous turns, including expanded steps and the reader's scroll position.
        keep = 0
        if key == self.session:
            for old, new in zip(self.rendered, visible):
                if old != new:
                    break
                keep += 1
        follow = self.pinned or not same_thread
        self.session = key
        self.rendered = self.rendered[:keep] + deepcopy(visible[keep:])
        self.live = None
        self.timeline.preview(-1)
        while self.stack.count() > keep + 1:
            w = self.stack.takeAt(self.stack.count() - 2).widget()
            if isinstance(w, Question):
                self.questions.pop()
            w.hide()
            w.deleteLater()
        del self.items[keep:]
        self.host.links = []
        question = ""
        for index, m in enumerate(visible):
            if m["role"] == "user":
                question = m.get("content", "")
                if index >= keep:
                    self.question(question)
                continue
            entries = []
            for a in m.get("actions", []):
                entries.append((len(self.host.links), a))
                self.host.links.append((a, question))
            if index >= keep:
                self.reply(m, entries)
        self.timeline.update()
        if follow:
            self.pinned = True
            QTimer.singleShot(0, self, self.bottom)
        elif anchor is not None and keep <= anchor:
            QTimer.singleShot(0, self, lambda: self.jump(anchor))
        else:
            self.scrolled()

    def start(self, text):
        self.pinned = True
        self.question(text)
        self.reply({}, [], True)
        self.timeline.update()
        QTimer.singleShot(0, self, self.bottom)

    def consume(self, event):
        if not self.live:
            return
        activity, body, progress = self.live
        kind = event["type"]
        if kind == "delta":
            body.show()
            body.extend(event["text"])
            self.items[-1] += event["text"]
            progress.hide()
        elif kind == "todos":
            activity.render(activity.steps, event["todos"])
        elif kind == "step":
            activity.render([*activity.steps, event], activity.todos)
        elif kind == "requesting" and event.get("limit"):
            progress.setText(
                self.host.L("请求", "Request")
                + f"  {event['used']}/{event['limit']}   ·   {event['secondsLeft']} s"
            )
            progress.show()
        elif kind == "status":
            progress.setText(event.get("label", ""))
            progress.show()

    def toPlainText(self):
        return "\n".join(self.items)
