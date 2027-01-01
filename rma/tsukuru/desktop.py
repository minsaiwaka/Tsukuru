"""Tsukuru desktop. Qt dispatches events and pumps the asyncio workspace."""

import asyncio
import json
import os
import sys
import tempfile
import traceback
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QDir, QLocale, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .catalog import resource
from .conversation import Conversation
from .engine import Engine
from .plan import blueprint
from .providers import ENDPOINTS, configure
from .shell import Shell, mark
from .locale_ui import LOCALES, korean
from .store import ROOT, Store, check, dump
from .widgets import (
    STYLE,
    box,
    btn,
    choose,
    describe,
    label,
    line,
    row,
    spin,
    viewer,
)
from .workspace import Workspace

PAGES = [
    "工程检查",
    "制作助手",
    "制作计划",
    "战斗与经济",
    "项目知识库",
    "草稿与备份",
    "任务记录",
    "制作手册",
    "模型设置",
]
ACTIONS = {
    "review_events": "事件页检查",
    "explore_event": "事件分支与奖励",
    "route_trials": "交互路线",
    "review_transfers": "全工程传送",
    "review_layers": "地图图层",
    "map_layout": "区域与构图",
    "experience_review": "节奏与引导",
    "audit": "全工程检查",
    "sprites": "角色图检查",
    "plugins": "插件检查",
    "live": "副本试玩",
}


def ask(w, t):
    return QMessageBox.question(w, "Tsukuru", w.translated(t)) == QMessageBox.Yes


def fill(combo, items):
    old = combo.currentData()
    combo.blockSignals(True)
    combo.clear()
    for k, v in items:
        combo.addItem(v, k)
    combo.setCurrentIndex(max(0, combo.findData(old)))
    combo.blockSignals(False)


def pick(w):
    return QFileDialog.getOpenFileName(
        w,
        w.translated("打开工程"),
        "",
        "RPG Maker (*.rpgproject *.rmmzproject *.rvproj2 *.rvproj *.rxproj)",
    )[0]


class Login(QDialog):
    def __init__(self, engine, loop):
        super().__init__()
        self.setWindowTitle("Tsukuru")
        self.setFixedWidth(430)
        self.e = engine
        self.loop = loop
        status = loop.run_until_complete(self.auth("status"))
        self.locale = choose(LOCALES)
        self.locale.setCurrentIndex(
            {QLocale.Chinese: 0, QLocale.Korean: 2}.get(QLocale.system().language(), 1)
        )
        self.locale.setMinimumWidth(115)
        self.mode = choose(dict(login="登录", create="创建本地账户", reset="重置密码"))
        self.continue_btn = btn("继续", self.submit, "go")
        self.locale.activated.connect(self.change)
        self.name = line("账户 ID")
        self.pw = line("密码", True)
        self.code = line("恢复码", True)
        self.keep = QCheckBox("在此电脑上保持登录 7 天")
        self.note = label("", "error")
        self.note.setWordWrap(True)
        self.pw.returnPressed.connect(self.submit)
        self.mode.currentIndexChanged.connect(self.change)
        self.mode.setCurrentIndex(0 if status["registered"] else 1)
        self.change()
        l = QVBoxLayout(self)
        l.setContentsMargins(38, 40, 38, 38)
        l.addWidget(
            box(
                row(mark("brand", 32), label("Tsukuru", "title"), None, self.locale),
                label("RPG Maker   /   " + __version__, "muted"),
                self.mode,
                self.name,
                self.code,
                self.pw,
                self.keep,
                self.note,
                self.continue_btn,
                space=14,
            )
        )
        self.unlocked = False
        if status["remembered"]:
            try:
                loop.run_until_complete(self.auth("remember"))
                self.unlocked = True
            except ValueError:
                self.note.setText("请重新登录。")

    def L(self, cn, en):
        if self.locale.currentData() == "ko":
            return korean(cn, en)
        return en if self.locale.currentData() == "en" else cn

    def change(self):
        for i, t in enumerate(
            [
                ("登录", "Sign in"),
                ("创建本地账户", "Create local account"),
                ("重置密码", "Reset password"),
            ]
        ):
            self.mode.setItemText(i, self.L(*t))
        self.keep.setText(
            self.L("在此电脑上保持登录 7 天", "Stay signed in for 7 days")
        )
        self.continue_btn.setText(self.L("继续", "Continue"))
        self.name.setPlaceholderText(self.L("账户 ID", "Account ID"))
        self.code.setPlaceholderText(self.L("恢复码", "Recovery code"))
        self.code.setVisible(self.mode.currentData() == "reset")
        self.pw.setPlaceholderText(
            self.L("密码", "Password")
            if self.mode.currentIndex() == 0
            else self.L(
                "新密码，至少 15 个字符", "New password, at least 15 characters"
            )
        )

    async def auth(self, op):
        b = (
            dict(
                id=self.name.text(),
                password=self.pw.text(),
                remember=self.keep.isChecked(),
            )
            if op != "status"
            else {}
        )
        return await self.e.call("auth", route="/auth/" + op, body=b)

    def submit(self):
        try:
            op = self.mode.currentData()
            if op == "reset":
                code = Store(self.name.text()).reset(self.code.text(), self.pw.text())
                op = "login"
            else:
                code = None
            r = self.loop.run_until_complete(self.auth(op))
            recovery = code or r.get("recovery")
            if recovery:
                m = QMessageBox(self)
                m.setWindowTitle(self.L("账户恢复码", "Recovery code"))
                m.setText(self.L("请单独保存恢复码", "Keep this code in a safe place."))
                m.setInformativeText(recovery)
                m.setTextInteractionFlags(Qt.TextSelectableByMouse)
                m.exec()
            if self.locale.currentIndex() >= 0 and not self.e.store.get(
                "desktop-locale"
            ):
                self.e.store.save("desktop-locale", self.locale.currentData())
            self.accept()
        except Exception as ex:
            self.note.setText(str(ex) or "请核对账户和恢复码。")


class Window(Conversation, Shell, QWidget):
    def __init__(self, e, ws, loop):
        super().__init__()
        self.e = e
        self.ws = ws
        self.loop = loop
        self.busy = False
        self.data = {}
        self.last = None
        self.pause = None
        self.actions = ACTIONS
        self.page_names = PAGES
        self.selection = None
        self.local_mode = False
        # The optional offline launcher supplies a one-use service credential.
        # Never pass it to plugins or persist it in the profile.
        self.offline_session = os.environ.pop("TSUKURU_QWEN_SESSION", "")
        self.setup_shell()

    def launch(self, coro, done=None, msg="处理中…"):
        if self.busy:
            coro.close()
            self.info("当前任务尚未结束。")
            return
        try:
            self.e.gate.ping(self.ws.session, True, False)
        except ValueError:
            coro.close()
            self.close()
            return
        self.busy = True
        self.info(msg)

        async def execute():
            try:
                result = await coro
                data = await self.ws.snapshot()
                self.refresh(data)
                self.info(data.get("notice") or "就绪")
                if done:
                    done(result)
            except Exception as err:
                self.info(str(err) or type(err).__name__)
                if getattr(err, "code", "") == "LOCKED":
                    self.close()
            finally:
                self.busy = False
                self.show_chat()

        self.job = self.loop.create_task(execute())

    def alive(self):
        if self.busy or self.loop.is_running():
            return
        try:
            self.e.gate.ping(self.ws.session, False, False)
            if self.ws.root and self.ws.sid not in self.ws.paused:
                if self.ws.stamp != self.e.project.stamp():
                    self.loop.run_until_complete(self.ws.sync())
                    if self.ws.conflict:
                        self.info("工程有外部修改。请保留草稿，重新打开工程核对。")
                    elif self.ws.rev != self.data.get("rev"):
                        self.refresh(self.loop.run_until_complete(self.ws.snapshot()))
                        self.info("已载入编辑器保存的内容")
        except ValueError:
            self.close()
        except OSError as ex:
            self.info(ex)

    def payload(self, **args):
        return dict(
            dict(
                sid=self.ws.sid,
                root=self.ws.root,
                rev=self.ws.rev,
                focus=self.ws.project["focus"],
            ),
            **args,
        )

    def restricted_mode(self):
        if self.read_only.isChecked() or self.e.project.version == "VX":
            self.info(self.L("当前工程为只读模式。", "This project is read-only."))
            return True
        return False

    def action(self, op, done=None, **args):
        if (
            op
            in {
                "apply",
                "batch",
                "manual",
                "restore_backup",
                "retarget",
                "undo",
                "discard",
                "export",
            }
            and self.restricted_mode()
        ):
            return
        self.launch(self.ws.handle(op, self.payload(**args)), done)

    def lock(self):
        if self.busy:
            return
        self.loop.run_until_complete(self.e.call("auth", route="/auth/lock", body={}))
        self.close()

    def open_file(self):
        if path := pick(self):
            self.action("open", root=path)

    def new_file(self):
        v, ok = QInputDialog.getItem(
            self,
            self.L("新建工程", "New project"),
            self.L("引擎", "Engine"),
            ["MV", *self.ws.meta["native"]["legacy"]],
            0,
            False,
        )
        if ok and (
            folder := QFileDialog.getSaveFileName(
                self, self.L("新工程目录", "New project folder")
            )[0]
        ):
            self.action("newMV" if v == "MV" else "newRGSS", root=folder, version=v)

    def search(self):
        if self.query.text():
            self.inspect("search_project", dict(query=self.query.text()))

    def show_route(self):
        self.open_check("route_trials")

    def probe(self, x, y):
        self.goto(0)
        self.filterbar.hide()
        self.settings.show()
        self.highlight()
        self.coords.setText(f"X {x}   Y {y}")
        self.selection = None
        for ev in self.canvas.g.m["events"]:
            if (ev["x"], ev["y"]) == (x, y):
                self.events.setCurrentIndex(self.events.findData(ev["id"]))
                self.remember_event()
                break
        self.inspect("inspect_cell", dict(mapId=self.maps.currentData(), x=x, y=y))

    def inspect(self, op, a):
        async def task():
            await self.ws.fresh(self.payload())
            if op == "review_transfers":
                return await self.ws.call("transfers")
            return await self.ws.call("invoke", name=op, args=a)

        self.launch(task(), self.show_report)

    def retarget(self, rev, **args):
        if self.restricted_mode():
            return

        async def task():
            await self.ws.handle("retarget", self.payload(rev=rev, **args))
            return await self.ws.call("transfers")

        def done(result):
            self.show_report(result)
            self.info(
                self.L(
                    "已加入草稿，传送检查已更新", "Draft saved. Transfers rechecked."
                )
            )

        self.launch(task(), done)

    def capture_walk(self):
        if self.restricted_mode():
            return
        p = self.e.project
        options = [
            self.L("下", "Down"),
            self.L("左", "Left"),
            self.L("右", "Right"),
            self.L("上", "Up"),
        ]
        name, ok = QInputDialog.getItem(
            self,
            self.L("逐帧检查", "Frame review"),
            self.L("开局移动方向", "First step"),
            options,
            0,
            False,
        )
        if not ok or not ask(
            self,
            self.L(
                "在临时副本运行游戏及插件并采集 24 帧？",
                "Run this game and its plugins in a copy and capture 24 frames?",
            ),
        ):
            return
        self.launch(
            self.e.player.capture_walk(p, [2, 4, 6, 8][options.index(name)]),
            self.review_walk,
        )

    def review_walk(self, data):
        from PySide6.QtGui import QPixmap
        from PySide6.QtWidgets import QSlider

        dialog = QDialog(self)
        dialog.setWindowTitle(self.L("逐帧检查", "Frame review"))
        layout = QVBoxLayout(dialog)
        image, details = QLabel(), QLabel()
        image.setAlignment(Qt.AlignCenter)
        slider = QSlider(Qt.Horizontal)
        frames = data["frames"]
        slider.setRange(0, len(frames) - 1)

        def display(i):
            f = frames[i]
            pix = QPixmap()
            if pix.loadFromData(f["image"], "PNG"):
                image.setPixmap(
                    pix.scaled(512, 448, Qt.KeepAspectRatio, Qt.FastTransformation)
                )
            details.setText(
                f"{i + 1} / {len(frames)}     M{data['map']}  ({f['mapX']:.2f}, {f['mapY']:.2f})    "
                + self.L("动作帧", "Pose")
                + f" {f['pattern'] + 1}    Y {f['y']}"
            )

        slider.valueChanged.connect(display)
        layout.addWidget(image)
        layout.addWidget(details)
        layout.addWidget(slider)
        display(0)
        dialog.exec()

    def run_check(self):
        op = self.op.currentData()
        mid = self.maps.currentData()
        eid = self.events.currentData()
        args = {} if op in ("audit", "sprites", "plugins") else dict(mapId=mid)
        if op in ("explore_event", "route_trials", "live"):
            if not eid:
                self.info("当前地图没有事件。")
                return
            args["eventId"] = eid
        if op == "live":
            if self.restricted_mode():
                return
            if self.e.project.demo or self.e.project.version not in (
                "MV",
                "XP",
                "VXAce",
            ):
                self.info("请选择 MV、XP 或 VX Ace 本地工程。")
                return
            if ask(
                self, "将在临时副本运行工程内的脚本和插件。确认信任该工程并启动试玩？"
            ):
                self.launch(self.play(args), self.show_report, "试玩中…")
        else:
            self.inspect(op, args)

    def multi(self):
        if self.restricted_mode():
            return
        if self.e.project.demo or self.e.project.version != "MV":
            self.info("多路线试玩需要本机 MV 工程。")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.translated("多路线试玩"))
        dialog.resize(480, 400)
        choices = QListWidget()
        advanced = QCheckBox(self.L("自定义路线 JSON", "Custom routes (JSON)"))
        editor = QPlainTextEdit()
        editor.hide()
        mid = self.maps.currentData()
        for i, e in enumerate(self.canvas.g.m["events"]):
            item = QListWidgetItem(f"E{e['id']:03d}    {e['name']}", choices)
            item.setData(Qt.UserRole, e["id"])
            item.setCheckState(Qt.Checked if i < 2 else Qt.Unchecked)

        def selected():
            return [
                dict(steps=[dict(mapId=mid, eventId=choices.item(i).data(Qt.UserRole))])
                for i in range(choices.count())
                if choices.item(i).checkState() == Qt.Checked
            ]

        def switch(checked):
            choices.setVisible(not checked)
            editor.setVisible(checked)
            if checked and not editor.toPlainText():
                editor.setPlainText(
                    json.dumps(selected(), ensure_ascii=False, indent=2)
                )

        advanced.toggled.connect(switch)
        QVBoxLayout(dialog).addWidget(
            box(
                label(
                    self.L("每条路线从新游戏开始", "Each route starts a new game"),
                    "muted",
                ),
                choices,
                editor,
                row(
                    advanced,
                    None,
                    btn(self.L("取消", "Cancel"), dialog.reject),
                    btn(self.L("继续", "Continue"), dialog.accept, "go"),
                ),
            )
        )
        if not dialog.exec():
            return
        try:
            routes = (
                json.loads(editor.toPlainText()) if advanced.isChecked() else selected()
            )
            check(
                isinstance(routes, list) and 1 <= len(routes) <= 8,
                "请填写 1–8 条路线。",
            )
            if ask(self, "确认信任此工程，并在独立副本中启动各条路线？"):
                self.launch(self.play({}, routes), self.show_report, "试玩中…")
        except ValueError as err:
            self.info(err)

    async def play(self, a, routes=None):
        await self.ws.fresh(self.payload())
        p = self.e.project
        method = "rgss_playtest" if p.legacy else "playtest_routes"
        result = await self.e.player.invoke(
            p,
            method,
            dict(eventId=a["eventId"])
            if p.legacy
            else dict(routes=routes or [dict(steps=[a])], retries=1),
        )
        await self.ws.fresh(self.payload())
        await self.ws.handle(
            "production",
            self.payload(
                operation="feedback",
                revision=self.data["production"]["revision"],
                source="副本试玩",
                value=dump(
                    dict(
                        target=a,
                        passed=result.get("verified"),
                        stop=result.get("stop"),
                        runs=result.get("runs"),
                    )
                )[:1100],
            ),
        )
        return result

    def show_report(self, r):
        self.last = r
        self.render_report()
        if "routes" in r:
            self.canvas.paths = [v["points"] for v in r["routes"]]
            self.canvas.update()

    def export(self):
        if self.last is not None:
            self.save_report(
                self.last, self.L("导出检查结果", "Export results"), "report.json"
            )

    def export_paused(self, data):
        self.save_report(
            data, self.L("导出任务摘要", "Export task summary"), "task.json"
        )

    def save_report(self, data, title, name):
        from .safety import public_report
        from .store import atomic

        f = QFileDialog.getSaveFileName(self, title, name, "JSON (*.json)")[0]
        if not f:
            return
        try:
            safe = public_report(data, self.ws.root or "")
            atomic(
                Path(f), json.dumps(safe, indent=2, ensure_ascii=False).encode("utf8")
            )
            self.info(f)
        except (OSError, TypeError, ValueError):
            self.info(
                self.L(
                    "导出失败，请检查目标位置。",
                    "Export failed. Check the destination.",
                )
            )

    def to_chat(self):
        if self.last is None:
            return
        text = (
            self.transfers.chat_text()
            if not self.transfers.body.isHidden()
            else self.report.toPlainText()
        )
        self.insert(
            ("\n" if self.prompt.toPlainText() else "")
            + self.L(
                "请复核检查结果，给出修改建议。\n",
                "Review these results and suggest changes.\n",
            )
            + text[:3500]
        )
        self.goto(1)

    def control(self, op):
        if self.ws.agent:
            self.loop.create_task(
                self.ws.handle(
                    op,
                    self.payload(
                        task=self.ws.agent.task, text=self.prompt.toPlainText()
                    ),
                )
            )
            if op == "steer":
                self.prompt.clear()

    def send(self, stage=False, resume=False):
        if self.busy:
            return
        if not self.config.get("model"):
            self.goto(8)
            self.info("请先保存模型设置。")
            return
        if (
            not self.read_only.isChecked()
            and self.allow.isChecked()
            and not ask(self, "允许在副本中启动当前工程及其插件？")
        ):
            return
        body = self.payload(
            **self.config,
            task=uuid4().hex,
            selection=self.selection,
            grant=self.ws.grant,
            text=self.pause["text"]
            if resume
            else "继续当前阶段"
            if stage
            else self.prompt.toPlainText(),
            continueStage=stage,
            resume=self.pause["id"] if resume else "",
            readOnly=self.read_only.isChecked(),
            allowPlay=self.allow.isChecked() and not self.read_only.isChecked(),
            allowPlugin=self.plugins.isChecked() and not self.read_only.isChecked(),
            planRevision=self.data["production"]["revision"],
        )
        self.goto(1)

        async def stream():
            agent = await self.ws.handle("run", body)
            q = agent.subscribe()
            self.prompt.clear()
            self.show_chat(True)
            self.chat.start(body["text"])
            try:
                while True:
                    ev = await q.get()
                    t = ev["type"]
                    self.chat.consume(ev)
                    if t in ("fail", "done", "paused"):
                        break
                await agent.runner
                return ev.get("error", "") or "已保存任务记录"
            finally:
                agent.subscribers.discard(q)

        self.launch(stream(), self.info, "正在请求模型…")

    def plan_ui(self):
        self.objective = line("本轮制作目标")
        self.stages = QPlainTextEdit()
        self.planstate = label("", "strong")
        self.stages.setPlaceholderText("每行一个阶段")
        self.criteria = label("", "muted")
        advanced = QCheckBox("验收条件")
        advanced.toggled.connect(self.criteria.setVisible)
        self.criteria.hide()
        self.progress = QListWidget()
        return box(
            row(
                (self.objective, 1),
                btn("流程模板", self.template),
                btn("采用建议", self.proposal),
                btn("保存计划", self.save_plan, "go"),
            ),
            row(advanced, self.criteria, None),
            (self.stages, 4),
            self.planstate,
            (self.progress, 3),
            row(
                btn("归档", self.archive),
                btn("暂停", lambda: self.update_book("pause")),
                btn("恢复", lambda: self.update_book("resume")),
                btn("完成", lambda: self.update_book("complete")),
                None,
                btn("执行下一阶段", lambda: self.send(stage=True), "go"),
            ),
        )

    def template(self):
        steps = blueprint(
            self.e.project.version,
            self.ui_language,
            live=self.allow.isChecked(),
            demo=self.e.project.demo,
        )
        for st in steps:
            if (
                "growth_scenario" in st["requires"]
                and "review_game" in st["requires"]
                and any(self.e.project.db.get("Enemies", []))
            ):
                st["requires"].append("battle_trials")
        self.stages.setPlainText(self.stage_text(steps))

    def stage_text(self, steps):
        return "\n".join(
            t["title"]
            + " | "
            + " ".join(t.get("requires", []))
            + (" | " + dump(t["checks"]) if t.get("checks") else "")
            for t in steps
        )

    def proposal(self):
        r = next(
            (m["proposal"] for m in reversed(self.ws.messages) if m.get("proposal")),
            None,
        )
        if r:
            self.objective.setText(r["objective"])
            self.stages.setPlainText(self.stage_text(r["stages"]))
        else:
            self.info("当前会话暂无计划建议。")

    def save_plan(self):
        try:
            stages = []
            for s in self.stages.toPlainText().splitlines():
                if not s.strip():
                    continue
                title, req, checks = (s.split("|", 2) + ["", ""])[:3]
                stages.append(
                    dict(
                        title=title.strip(),
                        requires=req.split(),
                        checks=json.loads(checks) if checks.strip() else [],
                    )
                )
            self.update_book(
                "edit" if self.data["production"]["goal"] else "create",
                stages=stages,
                objective=self.objective.text(),
            )
        except ValueError as err:
            self.info(err)

    def archive(self):
        if ask(self, "归档当前制作计划？"):
            self.update_book("clear")

    def update_book(self, op, **args):
        self.action(
            "production",
            operation=op,
            revision=self.data["production"]["revision"],
            **args,
        )

    def battle_ui(self):
        self.cls = choose()
        self.foe = choose()
        self.skill = choose()
        self.skill_label = label("技能")
        self.level = spin(5, 1, 99)
        self.count = spin(500, 10, 3000)
        self.seed = spin(42, 0, 999999)
        self.price = spin(400, 0, 999999)
        self.cost = spin(0, 0)
        self.savings = spin(0, 0)
        for s in (self.price, self.savings, self.cost):
            s.setMinimumWidth(72)
        self.breport = viewer()
        self.breport.setObjectName("report")
        self.equip = line("例如 1,2")
        self.armor = line("例如 3,4")
        self.chance = spin(95, 0, 100)
        self.crit = spin(4, 0, 100)
        left = box(
            label("队伍与敌人", "strong"),
            row(label("职业"), (self.cls, 1), label("等级"), self.level),
            row(self.skill_label, (self.skill, 1)),
            row(label("敌人"), (self.foe, 1)),
            row(label("武器 ID"), (self.equip, 1), label("防具 ID"), (self.armor, 1)),
            row(label("命中 %"), self.chance, label("暴击 %"), self.crit),
            label("经济目标", "strong"),
            row(
                label("物价"),
                (self.price, 1),
                label("本金"),
                (self.savings, 1),
                label("场均支出"),
                (self.cost, 1),
            ),
            row(label("场次"), self.count, label("随机种子"), self.seed),
            row(
                btn("成长曲线", lambda: self.sim(True)), btn("模拟战斗", self.sim, "go")
            ),
            None,
        )
        return box((left, 5), (self.breport, 6), h=True, space=28)

    def sim(self, growth=False):
        try:
            a = dict(classId=self.cls.currentData())
            if not growth:
                a.update(
                    level=self.level.value(),
                    skillId=self.skill.currentData(),
                    enemyId=self.foe.currentData(),
                    seed=self.seed.value(),
                    price=self.price.value(),
                    cost=self.cost.value(),
                    savings=self.savings.value(),
                    trials=self.count.value(),
                    hitRate=self.chance.value() / 100,
                    criticalRate=self.crit.value() / 100,
                    weapons=[int(i) for i in self.equip.text().split(",") if i.strip()],
                    armors=[int(i) for i in self.armor.text().split(",") if i.strip()],
                )
            self.launch(
                self.ws.call(
                    "invoke",
                    name="growth_scenario" if growth else "battle_trials",
                    args=a,
                ),
                self.battle_result,
            )
        except ValueError:
            self.info("装备 ID 请用英文逗号分隔。")

    def memory_ui(self):
        from .lore_panel import LorePanel

        tabs = self.memory_tabs = QTabWidget()
        self.lore = LorePanel(self)
        tabs.addTab(self.lore, "记忆搜索")
        self.settings_list = QListWidget()
        self.fkey = line("设定名")
        self.fvalue = line("取值")
        self.source = line("来源")
        self.fstatus = label("", "muted")
        tabs.addTab(
            box(
                row(
                    self.fkey,
                    self.fvalue,
                    self.source,
                    btn("添加设定", self.new_fact, "go"),
                ),
                self.fstatus,
                (self.settings_list, 1),
                row(
                    btn("采纳", lambda: self.decide("accept")),
                    btn("拒绝", lambda: self.decide("reject")),
                    btn("停用", lambda: self.decide("retire")),
                    None,
                ),
            ),
            "设定版本",
        )
        self.terms = QPlainTextEdit()
        self.synonym = line("同义词，例如 车票=乘车凭证")
        self.synonyms = viewer()
        tabs.addTab(
            box(
                self.terms,
                btn(
                    "保存工程约定",
                    lambda: self.action(
                        "memory",
                        revision=self.ws.note["revision"],
                        text=self.terms.toPlainText(),
                    ),
                ),
                self.synonyms,
                row(
                    self.synonym,
                    btn(
                        "添加同义词",
                        lambda: self.update_book("alias", value=self.synonym.text()),
                    ),
                ),
            ),
            "约定与同义词",
        )
        self.notename = line("笔记标题")
        self.note = QPlainTextEdit()
        self.notename.setMaxLength(160)
        self.note.setPlaceholderText("正文、[[关联条目]]、#标签")
        self.notes = choose()
        self.notes.activated.connect(self.load_note)
        tabs.addTab(
            box(
                row(
                    self.notes,
                    self.notename,
                    btn("保存笔记", self.save_lore, "go"),
                ),
                self.note,
            ),
            "笔记",
        )
        self.lessons = QListWidget()
        self.feedback = line("记录问题、采取的修改及结果")
        tabs.addTab(
            box(
                self.lessons,
                row(
                    self.feedback,
                    btn(
                        "记录反馈",
                        lambda: self.update_book(
                            "feedback", value=self.feedback.text()
                        ),
                    ),
                    btn("删除", self.forget),
                ),
            ),
            "经验与反馈",
        )
        self.find = line("检索制作记录与设定")
        self.find.returnPressed.connect(self.recall)
        self.matches = viewer()
        tabs.addTab(
            box(row(self.find, btn("检索", self.recall, "go")), self.matches),
            "跨会话检索",
        )
        return tabs

    def confirm_move(self, sid):
        source = getattr(self.ws, "move_source", None)
        if (
            not source
            or self.ws.sid != sid
            or not self.isVisible()
            or self.busy
            or self.ws.agent
        ):
            return
        msg = self.L(
            "原目录已不可用。将原工程的设定与笔记复制到当前工程？",
            "The previous folder is unavailable. Copy its project facts and notes here?",
        )
        decision = QMessageBox.question(
            self,
            "Tsukuru",
            msg + "\n\n" + source + "\n→ " + self.ws.root,
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
            QMessageBox.Cancel,
        )
        if decision != QMessageBox.Cancel and self.ws.sid == sid:
            self.action(
                "resolve_move", source=source, confirm=decision == QMessageBox.Yes
            )

    def open_library(self):
        self.memory_tabs.setCurrentWidget(self.lore)
        self.goto(4)
        self.lore.query.setFocus()
        self.lore.query.selectAll()

    def load_note(self):
        self.edit_lore(self.notes.currentData() or "")

    def edit_lore(self, name):
        records = self.data["journal"]["notes"]
        current = self.notename.text()
        unsaved = (
            self.note.toPlainText() != records.get(current, {}).get("text", "")
            or self.notename.isModified()
        )
        if (
            unsaved
            and QMessageBox.question(
                self,
                self.L("笔记", "Note"),
                self.L("放弃未保存的笔记修改？", "Discard unsaved note changes?"),
            )
            != QMessageBox.Yes
        ):
            self.notes.setCurrentIndex(max(0, self.notes.findData(current)))
            return
        self.notes.setCurrentIndex(max(0, self.notes.findData(name)))
        self.notename.setText(name)
        self.note.setPlainText(records.get(name, {}).get("text", ""))
        self.memory_tabs.setCurrentWidget(self.note.parentWidget())
        (self.note if name else self.notename).setFocus()

    def save_lore(self):
        name = self.notename.text().strip()
        records = self.data["journal"]["notes"]
        if not name:
            self.notename.setFocus()
            return
        if (
            name in records
            and self.notes.currentData() != name
            and QMessageBox.question(
                self,
                self.L("笔记", "Note"),
                self.L("覆盖同名笔记？", "Replace this existing note?"),
            )
            != QMessageBox.Yes
        ):
            return
        text = self.note.toPlainText()

        def saved(_):
            if name != self.notename.text().strip() or text != self.note.toPlainText():
                return
            self.notes.setCurrentIndex(self.notes.findData(name))
            self.notename.setText(name)
            self.note.document().setModified(False)
            self.lore.filter.setCurrentIndex(0)
            self.lore.query.clear()
            self.lore.load()
            self.lore.apply(("note", name))
            self.memory_tabs.setCurrentWidget(self.lore)

        self.action(
            "production",
            done=saved,
            operation="note",
            revision=self.data["production"]["revision"],
            name=name,
            value=text,
        )

    def recall(self):
        async def lookup():
            q = self.find.text()
            record = self.e.book.lookup(self.e.project, self.ws.sid, q)
            if self.e.store.get("embedding", {}).get("endpoint"):
                record["notes"] = (await self.e.notes("vault_search", dict(query=q)))[
                    "matches"
                ]
            return record

        self.launch(
            lookup(), lambda result: self.matches.setPlainText(describe(result))
        )

    def new_fact(self):
        self.update_book(
            "fact",
            key=self.fkey.text(),
            value=self.fvalue.text(),
            source=self.source.text() or "手工录入",
        )

    def decide(self, op):
        i = self.settings_list.currentRow()
        if i >= 0:
            self.update_book(op, id=self.data["facts"]["history"][-1 - i]["id"])

    def forget(self):
        i = self.lessons.currentRow()
        if i >= 0:
            self.update_book("forget", id=self.data["journal"]["lessons"][-1 - i]["id"])

    def files_ui(self):
        self.changes = viewer()
        self.backups = choose()
        return box(
            row(
                btn("查看差异", lambda: self.action("diff", self.changes.setPlainText)),
                btn("撤销上批", lambda: self.action("undo")),
                btn("放弃草稿", self.discard),
                None,
                btn("保存副本", lambda: self.action("export")),
                btn("写入工程", self.apply, "go"),
            ),
            self.changes,
            row(
                btn(
                    "读取备份",
                    lambda: self.action("backup_list", lambda a: fill(self.backups, a)),
                ),
                (self.backups, 1),
                btn(self.L("预览恢复", "Preview restore"), self.preview_backup),
                btn(
                    "导出到本机",
                    lambda: self.action(
                        "release", self.info, folder=self.backups.currentData()
                    ),
                ),
            ),
        )

    def preview_backup(self):
        from PySide6.QtWidgets import (
            QDialog,
            QDialogButtonBox,
            QPlainTextEdit,
            QVBoxLayout,
        )

        folder = self.backups.currentData()
        sid = self.ws.sid

        def show(report):
            self.changes.setPlainText(report["diff"])

            def confirm():
                if self.ws.sid != sid:
                    return
                if not ask(
                    self,
                    self.L(
                        "备份当前文件并恢复以下内容？",
                        "Back up current files and restore?",
                    )
                    + "\n"
                    + "\n".join(report["files"]),
                ):
                    return
                for name in report["conflicts"]:
                    if not ask(
                        self,
                        self.L(
                            "文件已有其他修改，仍要覆盖？",
                            "File changed externally. Overwrite?",
                        )
                        + "\n"
                        + name,
                    ):
                        return
                self.action(
                    "restore_backup",
                    folder=folder,
                    token=report["token"],
                    confirm=True,
                    intent="restore-reviewed-backup",
                )

            from PySide6.QtCore import QTimer

            dialog = QDialog(self)
            dialog.setWindowTitle(self.L("恢复差异", "Restore preview"))
            dialog.resize(800, 540)
            layout = QVBoxLayout(dialog)
            preview = QPlainTextEdit(report["diff"])
            preview.setReadOnly(True)
            layout.addWidget(preview)
            buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            if dialog.exec():
                QTimer.singleShot(0, confirm)

        self.action("preview_backup", show, folder=folder)

    def discard(self):
        if ask(self, "放弃当前会话中的所有未写入修改？"):
            self.action("discard")

    def apply(self):
        if self.restricted_mode():
            return
        if self.e.project.version in ("XP", "VX"):
            self.info(
                self.L(
                    "当前引擎未启用原件写入。",
                    "Writing to the original project is disabled for this engine.",
                )
            )
            return
        if ask(
            self,
            self.L(
                "确认已检查差异，并备份、写入以下工程？\n",
                "Back up and apply the reviewed changes to this project?\n",
            )
            + self.ws.root,
        ):
            self.action("apply", intent="save-reviewed-draft")

    def history_ui(self):
        self.threads = QListWidget()
        self.records = viewer()
        self.details = QCheckBox("原始数据")
        self.details.toggled.connect(self.render_history)
        self.threads.itemDoubleClicked.connect(self.restore)
        return box(
            row(label("最近会话", "strong"), None, btn("恢复选中会话", self.restore)),
            (self.threads, 2),
            row(label("当前任务与验收记录", "strong"), None, self.details),
            (self.records, 3),
        )

    def render_history(self):
        parts = []
        for r in reversed(self.data.get("history", [])):
            if not r.get("taskId"):
                continue
            if self.details.isChecked():
                fields = (
                    "title",
                    "state",
                    "taskId",
                    "stage",
                    "goals",
                    "todos",
                    "evidence",
                    "playtests",
                    "versions",
                    "readings",
                    "delivery",
                )
                parts.append(
                    json.dumps(
                        {k: r[k] for k in fields if k in r},
                        indent=2,
                        ensure_ascii=False,
                    )
                )
                continue
            title = "   ·   ".join(
                self.translated(str(r[k]))
                for k in ("state", "delivery", "title")
                if r.get(k)
            )
            rows = [title]
            for item in r.get("todos", []):
                rows.append(
                    {"completed": "✓ ", "in_progress": "● ", "pending": "○ "}[
                        item["status"]
                    ]
                    + item["content"]
                )
            for ev in r.get("evidence", []):
                a = ev.get("args") or {}
                loc = " ".join(
                    f"{t}{a[key]}"
                    for t, key in (("M", "mapId"), ("E", "eventId"))
                    if key in a
                )
                rows.append(
                    ("✓ " if ev.get("passed") else "× ")
                    + ev.get("tool", "")
                    + "   "
                    + loc
                    + "   "
                    + str(ev.get("reason") or "")
                )
            parts.append("\n".join(rows))
        self.records.setPlainText("\n\n".join(parts) or self.L("暂无任务", "No tasks"))

    def restore(self):
        i = self.threads.currentRow()
        if i >= 0:
            self.action("open", lambda r: self.goto(1), id=self.ws.threads[i]["sid"])

    def guide_ui(self):
        self.topics = choose()
        self.topics.activated.connect(self.guide)
        self.lesson = viewer()
        return box(self.topics, self.lesson)

    def guide(self):
        k = self.topics.currentData()
        if k:
            self.lesson.setPlainText(
                describe(resource("resources/handbook.json")[self.e.project.version][k])
            )

    def model_ui(self):
        self.provider = choose({k: v[0] for k, v in ENDPOINTS.items()})
        self.provider.activated.connect(self.switch_api)
        self.model = line("模型 ID")
        self.key = line("API Key", True)
        self.endpoint = line("接口 URL")
        self.lang = choose(
            {"zh-CN": "简体中文", "en": "English", "ja": "日本語", "ko": "한국어"}
        )
        self.request_budget = spin(36, 1, 36)
        self.time_budget = spin(15, 1, 60)
        self.plain = QCheckBox("仅对话")
        self.keep = QCheckBox("加密保存模型配置")
        self.emburl = line("笔记向量检索接口 URL（选填）")
        self.embmodel = line("嵌入模型 ID")
        self.embkey = line("API Key", True)
        return box(
            label("制作助手", "strong"),
            row((self.provider, 1), (self.model, 2)),
            self.endpoint,
            self.key,
            row(self.plain, self.keep, None, label("回复语言"), self.lang),
            row(
                label(self.L("单次请求上限", "Request limit")),
                self.request_budget,
                label(self.L("时限（分钟）", "Minutes")),
                self.time_budget,
                None,
            ),
            label("笔记检索", "strong"),
            self.emburl,
            row(self.embmodel, self.embkey),
            label("配置向量接口后，检索时会向该服务发送笔记和查询内容。", "muted"),
            row(None, btn("保存设置", self.save_config, "go")),
            None,
        )

    def switch_api(self):
        url = ENDPOINTS[self.provider.currentData()][1]
        self.endpoint.setText(url)
        self.endpoint.setReadOnly(
            bool(url) and self.provider.currentData() != "llamacpp"
        )
        self.key.clear()
        self.model.clear()

    def reload_config(self):
        self.config = self.e.store.get("desktop-model", {}) or self.e.store.get(
            "models", {}
        ).get("chat", {})
        if self.offline_session:
            self.config = dict(
                provider="llamacpp",
                model="Qwen3-4B",
                endpoint="http://127.0.0.1:18145/v1",
                key=self.offline_session,
                plain=False,
            )
        c = self.config
        self.provider.setCurrentIndex(
            max(0, self.provider.findData(c.get("provider", "local")))
        )
        self.switch_api()
        if not self.endpoint.isReadOnly():
            self.endpoint.setText(c.get("endpoint", ""))
        self.key.setText(c.get("key", ""))
        self.model.setText(c.get("model", ""))
        self.request_budget.setValue(c.get("requestLimit", 36))
        self.time_budget.setValue(c.get("timeLimit", 900) // 60)
        self.plain.setChecked(bool(c.get("plain")))
        self.keep.setChecked(bool(c) and not self.offline_session)
        self.lang.setCurrentIndex(max(0, self.lang.findData(self.ws.language)))
        self.set_local(not c.get("model"))
        em = self.e.store.get("embedding", {})
        self.emburl.setText(em.get("endpoint", ""))
        self.embmodel.setText(em.get("model", ""))
        self.embkey.setText(em.get("key", ""))
        if self.offline_session:
            self.key.clear()
            for field in (
                self.provider,
                self.endpoint,
                self.model,
                self.key,
                self.keep,
                self.embkey,
                self.embmodel,
                self.emburl,
            ):
                field.setEnabled(False)

    def save_config(self):
        c = dict(
            provider=self.provider.currentData(),
            model=self.model.text().strip(),
            endpoint=self.endpoint.text().strip(),
            plain=self.plain.isChecked(),
            requestLimit=self.request_budget.value(),
            timeLimit=self.time_budget.value() * 60,
            key=self.key.text().strip(),
        )
        em = dict(
            endpoint=self.emburl.text().strip(),
            model=self.embmodel.text().strip(),
            key=self.embkey.text().strip(),
        )

        async def task():
            if self.offline_session:
                await self.ws.handle(
                    "language", self.payload(language=self.lang.currentData())
                )
                self.config.update(
                    plain=c["plain"],
                    requestLimit=c["requestLimit"],
                    timeLimit=c["timeLimit"],
                )
                self.set_local(False)
                return
            if c["model"]:
                configure(c)
            await self.ws.save("desktop-model", c if self.keep.isChecked() else {})
            await self.ws.save("embedding", em if self.keep.isChecked() else {})
            await self.ws.handle(
                "language", self.payload(language=self.lang.currentData())
            )
            self.config = c
            self.set_local(not c["model"])

        self.launch(task(), lambda _: self.info("已保存"))

    def refresh(self, d):
        prev = self.data
        self.data = d
        p = self.e.project
        info = d["info"]
        session = d["sid"] != prev.get("sid")
        if session and getattr(self.ws, "move_source", None):
            QTimer.singleShot(0, lambda: self.confirm_move(d["sid"]))
        if session or d["focus"] != prev.get("focus"):
            self.selection = None
        if session:
            self.allow.setChecked(False)
            self.plugins.setChecked(False)
            self.terms.setPlainText(self.ws.note["text"])
            self.lore.reset()
            self.matches.clear()
            self.prompt.clear()
            self.note.clear()
            self.notename.clear()
            self.feedback.clear()
            self.fkey.clear()
            self.fvalue.clear()
            self.source.clear()
        if session or d["rev"] != prev.get("rev") or d["focus"] != prev.get("focus"):
            self.playlist.setVisible(p.version == "MV" and not p.demo)
            self.clear_report()
            self.transfers.project = None
            self.transfers.canvas.g = None
            self.coords.clear()
            self.breport.clear()
            self.backups.clear()
            fill(
                self.maps,
                [
                    (
                        m["id"],
                        f"#{m['id']:03d}   {self.demo_name(m['name'])}",
                    )
                    for m in info["maps"]
                ],
            )
            self.maps.setCurrentIndex(self.maps.findData(p.focus))
            self.canvas.load(p, p.focus)
            self.sync_map()
            fill(
                self.events,
                [
                    (e["id"], f"E{e['id']:03d}   {self.demo_name(e['name'])}")
                    for e in self.canvas.g.m["events"]
                ],
            )
            for c, key in [
                (self.cls, "Classes"),
                (self.skill, "Skills"),
                (self.foe, "Enemies"),
            ]:
                fill(
                    c,
                    (
                        [(0, self.L("基础攻击", "Basic attack"))]
                        if key == "Skills"
                        else []
                    )
                    + [
                        (i, f"{i}   {self.demo_name(e['name'])}")
                        for i, e in enumerate(p.db.get(key, []))
                        if e
                        and e.get("name")
                        and (key != "Skills" or e.get("damage", {}).get("type") == 1)
                    ],
                )
            fill(
                self.topics,
                [
                    (k, v["summary"])
                    for k, v in resource("resources/handbook.json")
                    .get(p.version, {})
                    .items()
                ],
            )
            self.guide()
            self.changes.setPlainText(
                "\n\n".join(e["summary"] for e in p.edits)
                or self.L("暂无草稿", "No drafts")
            )
        self.pause = self.ws.paused.get(self.ws.sid)
        self.resume.setVisible(bool(self.pause))
        self.pause_export.setVisible(bool(self.pause))
        self.abandon.setVisible(bool(self.pause))
        self.show_history(d["history"])
        self.sync_shell(d)
        self.threads.clear()
        self.threads.addItems(
            [r["project"] + "    /    " + r["title"] for r in d["threads"]]
        )
        self.render_history()
        plan = d["production"]
        g = plan["goal"] or {}
        self.planstate.setText(
            self.L("阶段进度", "Progress")
            + f"    {plan['done']} / {len(plan['stages'])}"
        )
        if (
            session
            or prev.get("production", {}).get("goal") != plan["goal"]
            or prev.get("production", {}).get("stages") != plan["stages"]
        ):
            self.objective.setText(g.get("objective", ""))
            self.stages.setPlainText(self.stage_text(plan["stages"]))
        self.progress.clear()
        states = dict(
            next="下一步",
            done="通过",
            changed="需复验",
            waiting="等待",
            draft="草稿",
            other="其他会话",
        )
        for st in plan["stages"]:
            self.progress.addItem(
                self.translated(states[st["state"]])
                + "    "
                + st["title"]
                + "    "
                + ", ".join(st["changed"][:3])
            )
        f = d["facts"]
        self.fstatus.setText(
            self.L("存在冲突    ", "Conflicts    ") + "、".join(f["conflicts"])
            if f["conflicts"]
            else self.L("生效 {}    待核对 {}", "Active {}    Pending {}").format(
                len(f["current"]), len(f["pending"])
            )
        )
        self.settings_list.clear()
        status = dict(
            pending="待审",
            current="生效",
            superseded="已替代",
            rejected="已拒绝",
            retired="已停用",
        )
        for r in reversed(f["history"]):
            self.settings_list.addItem(
                f"{self.translated(status[r['status']])}   v{r['version']}    {r['key']}    {r['value']}      /   {r['source']}"
            )
        j = d["journal"]
        if self.overlay_index == 4:
            self.lore.load()
        self.synonyms.setPlainText("\n".join(" = ".join(v) for v in j["aliases"]))
        fill(
            self.notes,
            [(None, self.L("选择笔记", "Choose a note"))]
            + [(k, k) for k in j["notes"]],
        )
        self.lessons.clear()
        self.lessons.addItems(
            [r["source"] + "    " + r["text"] for r in reversed(j["lessons"])]
        )


def launch(project="", demo=False, qa=None):
    if qa:
        if os.name != "nt":
            os.environ["QT_QPA_PLATFORM"] = "offscreen"
        sandbox = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        os.environ["LOCALAPPDATA"] = sandbox.name
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Tsukuru")
    app.setStyle("Fusion")
    QDir.addSearchPath("art", str(ROOT / "resources"))
    app.setStyleSheet(STYLE)
    app.setWindowIcon(QIcon(str(ROOT / "resources/Tsukuru.svg")))
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    run = loop.run_until_complete
    e = Engine()
    try:
        if qa:
            pw = uuid4().hex
            run(e.call("auth", route="/auth/create", body=dict(id="QA", password=pw)))
            run(e.call("auth", route="/auth/lock", body={}))
            login = Login(e, loop)
            login.name.setText("QA")
            login.pw.setText(pw)
            login.submit()
            check(login.result() == QDialog.Accepted, login.note.text())
        else:
            login = Login(e, loop)
            if not login.unlocked and not login.exec():
                return 0
            login.pw.clear()
            login.code.clear()
        ws = Workspace(e, asyncio.Lock())
        run(ws.init(project, demo or bool(qa)))
        if not e.store.get("language"):
            ws.language = e.store.get("desktop-locale", "zh-CN")
        if qa:
            e.store.save("desktop-locale", "en")
        w = Window(e, ws, loop)
        if qa:
            w.setAttribute(Qt.WA_DontShowOnScreen)
            w.resize(1440, 920)
            w.toggle_rail()
        w.show()
        timer = QTimer()

        def pump():
            if not loop.is_running():
                loop.call_soon(loop.stop)
                loop.run_forever()

        timer.timeout.connect(pump)
        timer.start(12)
        if qa:
            path = Path(qa)
            path.mkdir(exist_ok=True, parents=True)

            def screenshot(name):
                import re

                for item in w.findChildren(QWidget):
                    if item.isVisible() and isinstance(item, (QLabel, QAbstractButton)):
                        check(
                            not re.search(r"[\u3400-\u9fff]", item.text()), item.text()
                        )
                check(w.grab().save(str(path / (name + ".png"))), "Screenshot failed")

            from PySide6.QtCore import QUrl

            passed_checks = 0

            def test(n=0):
                def check(condition, reason):
                    nonlocal passed_checks
                    from .store import check as assert_check

                    assert_check(condition, reason)
                    passed_checks += 1

                if w.busy:
                    QTimer.singleShot(50, lambda: test(n))
                    return
                try:
                    if n == 0:
                        check(w.last and w.last["count"] == 1, w.status.text())
                        screenshot("workspace")
                        w.show_route()
                    if n == 1:
                        check(w.last.get("routes"), w.status.text())
                        check(
                            "Interaction tile" in w.report.toPlainText(),
                            "English paths",
                        )
                        screenshot("route")
                        w.update_book("fact", key="港口", value="东岸")
                    if n == 2:
                        check(w.data["facts"]["current"], "memory")
                        w.goto(3)
                        w.sim()
                    if n == 3:
                        check(w.breport.toPlainText(), w.status.text())
                        check("Win rate" in w.breport.toPlainText(), "English battles")
                        screenshot("battle")
                        w.open_check("review_transfers")
                    if n == 4:
                        panel = w.transfers
                        check(
                            w.last["counts"] == {"missing_map": 1, "no_path": 1},
                            "Transfers",
                        )
                        check(
                            panel.body.isVisible() and not panel.save.isEnabled(),
                            "Missing map",
                        )
                        panel.search.setText("no-match")
                        check(panel.right.isHidden(), "Filter")
                        panel.search.clear()
                        check(
                            panel.item and panel.item["eventId"] == 2, "Filter cleared"
                        )
                        panel.maps.setCurrentIndex(panel.maps.findData(2))
                        panel.set_point(0, 0)
                        check(not panel.save.isEnabled(), "Wall")
                        panel.set_point(8, 8)
                        check(panel.save.isEnabled(), "Walkable destination")
                        screenshot("transfers")
                        panel.save.click()
                    if n == 5:
                        check(
                            w.last["counts"] == {"clear": 1, "no_return": 1}, "Recheck"
                        )
                        check(len(ws.log) == 1 and ws.info["pending"], "Draft")
                        check(not w.transfers.save.isEnabled(), "Unchanged destination")
                        w.raw.setChecked(True)
                        check("no_return" in w.report.toPlainText(), "Raw report")
                        w.raw.setChecked(False)
                        w.action("undo")
                    if n == 6:
                        w.side.hide()
                        w.resize(840, 620)
                        w.locale.setCurrentIndex(0)
                        w.change_locale()
                        w.open_check("review_transfers")
                    if n == 7:
                        check(
                            "旧路标" in w.transfers.chat_text(),
                            "Chinese transfer report",
                        )
                        check(w.grab().save(str(path / "transfers-zh.png")), "Screen")
                        w.locale.setCurrentIndex(1)
                        w.change_locale()
                        w.resize(1440, 920)
                        w.side.show()
                        check(not ws.log and not ws.info["pending"], "Undo")
                        for i in range(len(PAGES)):
                            w.goto(i)
                            w.grab()
                        w.goto(1)
                        w.prompt.setPlainText("test")
                        for code, expected in [(0, "雾镇手记"), (1, "Fogtown Journal")]:
                            w.locale.setCurrentIndex(code)
                            w.change_locale()
                            check(
                                w.project.text() == expected
                                and w.prompt.toPlainText() == "test",
                                "Locale",
                            )
                        w.toggle_rail()
                        check(w.rail.isHidden(), "Rail toggle")
                        w.resize(880, 640)
                        w.toggle_rail()
                        check(
                            w.side.isHidden() and not w.rail.isHidden(), "Compact rail"
                        )
                        w.find_text()
                        check(w.filterbar.isVisible(), "Search")
                        w.escape_panel()
                        check(
                            w.shade.isHidden() and w.prompt.isEnabled(),
                            "Return to chat",
                        )
                        w.resize(1440, 920)
                        w.side.show()
                        w.prompt.setPlainText("How do I get to the Newsstand?")
                        w.submit_prompt()
                    if n == 8:
                        check(
                            "6 steps" in w.chat.toPlainText(),
                            w.chat.toPlainText() or w.status.text(),
                        )
                        w.prompt.setPlainText("What does it say?")
                        w.submit_prompt()
                    if n == 9:
                        check("晚报" in w.chat.toPlainText(), "English follow-up")
                        w.locale.setCurrentIndex(0)
                        w.change_locale()
                        w.new_task()
                    if n == 10:
                        w.prompt.setPlainText("报刊亭怎么走？顺便查一下台词。")
                        w.submit_prompt()
                    if n == 11:
                        check("最短 6 步" in w.chat.toPlainText(), "Path")
                        w.prompt.setPlainText("那它回访会重复发奖励吗？")
                        w.submit_prompt()
                    if n == 12:
                        check("第 3 次" in w.chat.toPlainText(), "Revisit")
                        w.follow_link(QUrl("action:0"))
                        check(
                            w.selection and w.selection["name"] == "报刊亭", "Map link"
                        )
                    if n == 13:
                        check(w.grab().save(str(path / "assistant-zh.png")), "Screen")
                        w.prompt.setPlainText(
                            "在诊所大厅（8，8）放一个叫小夏的护士，说「早上好。」，回访说「今天感觉好些了吗？」"
                        )
                        w.submit_prompt()
                    if n == 14:
                        w.follow_link(QUrl("action:" + str(len(w.links) - 1)))
                    if n == 15:
                        check(
                            w.editor.name.text() == "小夏"
                            and w.editor.save.isEnabled(),
                            w.editor.status.text(),
                        )
                        check(
                            w.editor.again.toPlainText() == "今天感觉好些了吗？",
                            "Return dialogue",
                        )
                        check(w.editor.grab().save(str(path / "npc-zh.png")), "Screen")
                        w.editor.save.click()
                    if n == 16:
                        check(
                            ws.log and not w.editor.isVisible(),
                            w.editor.status.text() or w.status.text(),
                        )
                        check(
                            any(
                                v and v["name"] == "小夏"
                                for v in e.project.map(2)["events"]
                            ),
                            "NPC",
                        )
                        w.action("undo")
                    if n == 17:
                        check(not ws.log, "Undo NPC")
                        w.goto(1)
                        w.prompt.setPlainText("把报刊亭的台词改成「明天再来吧。」")
                        w.submit_prompt()
                    if n == 18:
                        w.follow_link(
                            QUrl(
                                "action:"
                                + str(
                                    next(
                                        i
                                        for i in range(len(w.links) - 1, -1, -1)
                                        if w.links[i][0]["op"] == "edit"
                                    )
                                )
                            )
                        )
                    if n == 19:
                        check(
                            w.editor.text.toPlainText() == "明天再来吧。",
                            "New dialogue",
                        )
                        w.editor.save.click()
                    if n == 20:
                        check(
                            ws.log and not w.editor.isVisible(),
                            w.editor.status.text() or w.status.text(),
                        )
                        w.action("undo")
                    if n == 21:
                        check(not ws.log, "Undo dialogue")
                        w.goto(1)
                        w.prompt.setPlainText(
                            "行走图工坊，做一位蓝发黄围巾的信使，48×48"
                        )
                        w.submit_prompt()
                    if n == 22:
                        check(w.links[-1][0]["op"] == "forge", "Opt-in shortcut")
                        w.follow_link(QUrl("action:" + str(len(w.links) - 1)))
                    if n == 23:
                        fg = w.forge
                        check(fg.isVisible() and fg.save.isEnabled(), fg.status.text())
                        fg.name.setText("Courier")
                        fg.turn(2)
                        fg.board.timer.stop()
                        check(
                            fg.sheet.size == (144, 192) and not fg.info["warnings"],
                            "Sheet geometry",
                        )
                        check(fg.grab().save(str(path / "forge-zh.png")), "Screen")
                        fg.placement.click()
                    if n == 24:
                        check(w.editor.sprite.currentData() == "$Courier", "NPC sprite")
                        w.editor.text.setPlainText("你的信到了。")
                        w.editor.save.click()
                    if n == 25:
                        check(
                            len(ws.log) == 2 and "$Courier" in e.project.sheets,
                            "Sprite draft",
                        )
                        check(
                            e.project.map(1)["events"][-1]["pages"][0]["image"][
                                "characterName"
                            ]
                            == "$Courier",
                            "Sprite reference",
                        )
                        w.action("undo")
                    if n == 26:
                        check(
                            not ws.log and "$Courier" not in e.project.sheets,
                            "One-step undo",
                        )
                        w.goto(1)
                        w.locale.setCurrentIndex(1)
                        w.change_locale()
                        w.open_forge()
                    if n == 27:
                        fg = w.forge
                        fg.preset("ranger")
                        fg.turn(1)
                        check(fg.grab().save(str(path / "forge-en.png")), "Screen")
                        fg.save.click()
                    if n == 28:
                        check(
                            len(ws.log) == 1 and "$Walker" in e.project.sheets,
                            "Standalone sprite",
                        )
                        w.action("undo")
                    if n == 29:
                        check(not ws.log and not e.project.assets, "Asset isolation")
                        w.goto(1)
                        w.open_editor(
                            2, fields=dict(name="Rin", x=8, y=8, text="Hello")
                        )
                        check(
                            not w.editor.art and not w.editor.sprite.currentData(),
                            "No implicit sprite",
                        )
                        w.editor.workshop.click()
                    if n == 30:
                        w.forge.reject()
                        check(not w.editor.art and not ws.log, "Cancel workshop")
                        w.editor.workshop.click()
                    if n == 31:
                        fg = w.forge
                        fg.preset("mage")
                        fg.play()
                        check(not fg.board.timer.isActive(), "Pause preview")
                        from .sprite_forge import png

                        f = Path(sandbox.name) / "mage.png"
                        f.write_bytes(png(fg.sheet))
                        expected = fg.sheet.tobytes()
                        fg.open_file(f)
                        check(fg.sheet.tobytes() == expected, "Re-import PNG")
                        fg.save.click()
                        check(w.editor.sprite.currentData() == "$mage", "Use sprite")
                        w.editor.reject()
                        check(not ws.log and not e.project.assets, "Cancel NPC")
                        w.locale.setCurrentIndex(0)
                        w.change_locale()
                        w.new_task()
                    if n == 32:
                        w.prompt.setPlainText(
                            "先查报刊亭怎么走，再看看旧路标的传送落点。"
                        )
                        w.submit_prompt()
                    if n == 33:
                        check(
                            "最短 6 步" in w.chat.toPlainText()
                            and "地图不存在" in w.chat.toPlainText(),
                            "Two scoped checks",
                        )
                        w.prompt.setPlainText("第一个的台词呢？")
                        w.submit_prompt()
                    if n == 34:
                        check(
                            ws.messages[-1].get("subject", {}).get("eventId") == 1
                            and "晚报" in ws.messages[-1]["content"],
                            "Ordinal follow-up",
                        )
                        w.prompt.setPlainText(
                            "对比职业 1 对敌人 1 在 5 级和 10 级的胜率，各 100 场。"
                        )
                        w.submit_prompt()
                    if n == 35:
                        check(
                            ws.messages[-1]["content"].count("胜率") == 2,
                            "Battle comparison",
                        )
                        check(
                            w.grab().save(str(path / "agent-zh.png")),
                            "Agent screenshot",
                        )
                        w.action(
                            "manual",
                            method="draft_event",
                            args=dict(
                                type="npc",
                                mapId=2,
                                x=8,
                                y=8,
                                name="小夏",
                                text="早上好。",
                                repeatText="好些了吗？",
                            ),
                        )
                    if n == 36:
                        w.prompt.setPlainText(
                            "把报刊亭的台词改成「明天见。」，把小夏的回访对白改成「保重。」"
                        )
                        w.submit_prompt()
                    if n == 37:
                        check(
                            w.links[-1][0]["op"] == "batch" and len(ws.log) == 1,
                            "Batch preview",
                        )
                        w.follow_link(QUrl("action:" + str(len(w.links) - 1)))
                    if n == 38:
                        check(
                            len(ws.log) == 3
                            and ws.log[-2]["taskId"] == ws.log[-1]["taskId"],
                            "Batch draft",
                        )
                        check(
                            e.project.event(2, 1)["pages"][1]["list"][1]["parameters"][
                                0
                            ]
                            == "保重。",
                            "Revisit page",
                        )
                        w.action("undo")
                    if n == 39:
                        check(
                            len(ws.log) == 1
                            and e.project.event(1, 1)["pages"][0]["list"][1][
                                "parameters"
                            ][0]
                            == "晚报已经卖完了。",
                            "Batch undo",
                        )
                        w.action("undo")
                    if n == 40:
                        check(
                            not ws.log and e.project.map(2)["events"] == [None],
                            "Previous draft",
                        )
                        w.update_book(
                            "note",
                            name="夜航公约",
                            value="每晚退潮前，[[雾灯守夜人]] 会在 [[港口]] 鸣两次钟。 #法令",
                        )
                    if n == 41:
                        w.open_library()
                        check(w.lore.isVisible(), "Knowledge search")
                        w.lore.query.setText("东岸")
                        w.lore.apply()
                        check(
                            w.lore.key and w.lore.key[0] == "fact",
                            "Fact from workspace",
                        )
                        w.lore.add.click()
                        check(w.note.isVisible(), "Note editor")
                        w.notename.setText("雾灯守夜人")
                        w.note.setPlainText(
                            "每晚在 [[港口]] 点灯。 #人物\n日落前，巡查东岸与 [[渡船]]。"
                        )
                        w.save_lore()
                    if n == 42:
                        panel = w.lore
                        check(panel.key == ("note", "雾灯守夜人"), "Note persistence")
                        panel.query.setText("#人物")
                        panel.apply()
                        check(len(panel.keys) == 1, "Tag filter")
                        panel.follow(QUrl("lore:0"))
                        check(
                            panel.key[0] == "fact"
                            and "反向链接" in panel.preview.toPlainText(),
                            "Backlink",
                        )
                        panel.previous()
                        check(panel.key[0] == "note", "History")
                        check(
                            "夜航公约" in panel.preview.toPlainText(), "Incoming link"
                        )
                        panel.query.clear()
                        panel.apply()
                        check(
                            w.grab().save(str(path / "library-zh.png")),
                            "Library screenshot",
                        )
                        panel.follow(QUrl("lore:2"))
                        check(
                            w.notename.text() == "渡船" and not w.note.toPlainText(),
                            "Unresolved link",
                        )
                        check(not ws.log, "Notes excluded from game edits")
                        (path / "check.json").write_text(
                            dump(
                                dict(
                                    version=__version__,
                                    ok=True,
                                    engine="Python",
                                    checks=passed_checks,
                                )
                            ),
                            "utf8",
                        )
                        app.exit(0)
                        return
                    QTimer.singleShot(200, lambda: test(n + 1))
                except Exception:
                    (path / "check.json").write_text(traceback.format_exc(), "utf8")
                    app.exit(1)

            QTimer.singleShot(300, test)
        return app.exec()
    finally:
        for task in asyncio.all_tasks(loop):
            task.cancel()
        run(asyncio.gather(*asyncio.all_tasks(loop), return_exceptions=True))
        run(e.__aexit__())
        run(loop.shutdown_default_executor())
        loop.close()


def entry():
    qa = sys.argv[2] if len(sys.argv) == 3 and sys.argv[1] == "--self-test" else None
    try:
        return launch(
            sys.argv[1] if len(sys.argv) == 2 and sys.argv[1] != "--demo" else "",
            "--demo" in sys.argv,
            qa,
        )
    except Exception:
        if qa:
            Path(qa).mkdir(parents=True, exist_ok=True)
            (Path(qa) / "check.json").write_text(traceback.format_exc(), "utf8")
            return 1
        raise
