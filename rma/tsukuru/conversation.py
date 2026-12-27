"""Chat actions are generated locally and addressed by index, never by message HTML."""

from html import escape

from PySide6.QtCore import QTimer, Qt

from .event_editor import EventEditor
from .understand import dialogue_blocks, event_ref, valid_ref


def checklist(todos):
    icons = {"pending": "○", "in_progress": "●", "completed": "✓"}
    return "<br>".join(
        f'<span style="color:{"#25694e" if item["status"] == "completed" else "#515860"}">{icons[item["status"]]}　{escape(item["content"])}</span>'
        for item in todos
    )


class Conversation:
    def mode_menu(self):
        options = [
            (self.L("本地助手", "Local assistant"), lambda: self.set_local(True))
        ]
        if self.config.get("model"):
            options.append((self.config["model"], lambda: self.set_local(False)))
        self.menu(
            self.use_model,
            [*options, None, (self.L("模型设置", "Models"), lambda: self.goto(8))],
        )

    def set_local(self, local):
        self.local_mode = local or not self.config.get("model")
        self.use_model.setText(
            self.L("本地助手", "Local assistant")
            if self.local_mode
            else self.config["model"]
        )
        self.prompt.setPlaceholderText(
            self.L(
                "查路线、找对白，或描述要创建的角色…",
                "Ask about a route, find dialogue or describe a new NPC…",
            )
            if self.local_mode
            else self.L("描述一个任务…", "Describe a task…")
        )

    def remember_event(self):
        eid = self.events.currentData()
        p = self.e.project
        if eid:
            self.selection = event_ref(p, p.focus, p.event(p.focus, eid))

    def local_question(self, text, choice=None):
        if self.busy:
            return
        previous = self.prompt.toPlainText()
        req = self.payload(
            text=text,
            choice=choice,
            selection=self.selection,
            locale="en" if self.english else "zh-CN",
        )

        def done(result):
            if not choice and self.prompt.toPlainText() == previous:
                self.prompt.clear()
            self.prompt.setFocus()
            self.chat.verticalScrollBar().setValue(
                self.chat.verticalScrollBar().maximum()
            )

        self.launch(
            self.ws.handle("ask", req),
            done,
            self.L("正在检查工程…", "Checking project…"),
        )

    def show_history(self, history):
        self.links = []
        sections = []
        for i, m in enumerate(history):
            user = m["role"] == "user"
            name = self.L("你", "You") if user else "Tsukuru"
            status = "　".join(
                filter(
                    None,
                    (
                        self.translated(m.get("state", "")),
                        self.translated(m.get("delivery", "")),
                    ),
                )
            )
            content = escape(m.get("content", "")).replace("\n", "<br>")
            if user:
                sections.append(
                    f'<table width="100%" cellspacing="0" cellpadding="11"><tr><td bgcolor="#f3f4f5"><b>{name}</b>　{content}</td></tr></table>'
                )
                continue
            header = f'<p style="margin-top:18px"><b>{name}</b>　<span style="color:#72777f;font-size:12px">{escape(status)}</span></p>'
            if m.get("todos"):
                header += "<p>" + checklist(m["todos"]) + "</p>"
            actions = []
            for a in m.get("actions", []):
                k = len(self.links)
                self.links.append((a, history[i - 1].get("content", "") if i else ""))
                actions.append(
                    f'<a href="action:{k}" style="text-decoration:none;color:#215e89;font-weight:600">{escape(a["label"])} ↗</a>'
                )
            sep = (
                "<br>"
                if any(
                    a.get("op") in ("choose", "clarify") for a in m.get("actions", [])
                )
                else "&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;"
            )
            links = (
                '<p style="font-size:13px;line-height:165%">'
                + sep.join(actions)
                + "</p>"
                if actions
                else ""
            )
            sections.append(
                header
                + f'<p style="line-height:150%">{content}</p>'
                + links
                + '<p style="font-size:6px">&nbsp;</p>'
            )
        self.chat.setHtml("".join(sections))
        self.chat.verticalScrollBar().setValue(self.chat.verticalScrollBar().maximum())

    def follow_link(self, url):
        if url.scheme() != "action" or not url.path().isdigit() or self.busy:
            return
        k = int(url.path())
        if k >= len(self.links):
            return
        a, question = self.links[k]
        op = a["op"]
        ref = a.get("ref")
        p = self.e.project
        if ref and not valid_ref(p, ref):
            self.info(self.L("事件已变化，请重新查询。", "Event changed. Ask again."))
            return
        mid = ref["mapId"] if ref else a.get("mapId", p.focus)
        if mid not in p.maps:
            self.info(self.L("地图已变化，请重新查询。", "Map changed. Ask again."))
            return
        if op == "clarify":
            self.selection = ref
            self.prompt.setPlainText(
                question
                + "\n"
                + self.L("指定事件 ", "Target ")
                + "M{mapId:03} E{eventId:03}".format(**ref)
            )
            self.prompt.setFocus()
        elif op == "choose":
            self.local_question(question, ref)
        elif op == "batch":
            self.action("batch", edits=a["edits"])
        elif op == "forge":
            self.open_forge(a.get("fields"))
        elif op in ("new", "edit"):
            self.open_editor(mid, ref, a.get("fields"))
        elif op in ("battle", "settings", "plan"):
            self.goto({"battle": 3, "settings": 8, "plan": 2}[op])
        elif op == "references":
            self.open_check("search")
            self.inspect("references", dict(kind=a["kind"], id=a["id"]))
        else:

            def show():
                if ref:
                    self.selection = ref
                    self.events.setCurrentIndex(self.events.findData(ref["eventId"]))
                    self.eventlist.setCurrentRow(self.events.currentIndex())
                    e = self.e.project.event(mid, ref["eventId"])
                    self.canvas.tile = e["x"], e["y"]
                    self.coords.setText(f"X {e['x']}   Y {e['y']}")
                    self.canvas.update()
                if op == "locate":
                    self.goto(1)
                    if self.rail.isHidden():
                        self.toggle_rail()
                elif op in self.actions or op == "search":
                    self.open_check(op)

            if mid != p.focus:
                self.action("focus", lambda _: QTimer.singleShot(0, show), mapId=mid)
            else:
                show()

    def open_forge(self, fields=None, editor=None):
        if self.busy or self.e.project.legacy:
            return
        from .forge_dialog import ForgeDialog

        self.forge = ForgeDialog(self, fields, editor)
        self.forge.open()

    def open_editor(self, mid, ref=None, fields=None):
        if self.busy:
            return
        event = self.e.project.event(mid, ref["eventId"]) if ref else None
        if event and not next(dialogue_blocks(event), None):
            self.info(self.L("没有可修改的对白。", "No editable dialogue."))
            return
        self.editor = EventEditor(self, mid, event, fields)
        self.editor.setAttribute(
            Qt.WA_DeleteOnClose, not self.testAttribute(Qt.WA_DontShowOnScreen)
        )
        if self.testAttribute(Qt.WA_DontShowOnScreen):
            self.editor.setAttribute(Qt.WA_DontShowOnScreen)
        self.editor.open()
