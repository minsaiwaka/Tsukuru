"""Native project-wide transfer list and destination picker."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHeaderView,
    QSizePolicy,
    QTreeWidget,
    QTreeWidgetItem,
)

from .transfers import landing
from .widgets import Canvas, box, btn, choose, label, line, row, spin

STATUS = {
    "missing_map": ("目标地图不存在", "Missing map"),
    "out_of_bounds": ("坐标越界", "Out of bounds"),
    "missing_start": ("出生地图不存在", "Missing start map"),
    "malformed": ("传送参数异常", "Invalid command"),
    "variable": ("变量传送", "Variable destination"),
    "unknown_tile": ("通行未知", "Unknown tile"),
    "occupied": ("事件占位", "Occupied by event"),
    "blocked": ("图块阻挡", "Blocked tile"),
    "touch_transfer": ("踩踏传送点", "Touch transfer"),
    "no_exit": ("无步行出口", "No walkable exit"),
    "no_path": ("无固定路径到达", "No fixed path in"),
    "no_return": ("无固定回程", "No fixed return"),
    "clear": ("可通行", "Walkable"),
}
COLORS = {"error": "#ad4132", "warning": "#946313", "ok": "#267054"}


def position(target):
    mid, x, y = target
    return f"M{mid:03}   ({x}, {y})"


def location(item):
    if "commonId" in item:
        return f"CE{item['commonId']:03}   L{item['line']}"
    if "mapId" not in item:
        return "—"
    text = f"M{item['mapId']:03}"
    if "eventId" in item:
        text += f"   E{item['eventId']:03}   P{item['page']}   L{item['line']}"
    return text


class TransferPanel:
    def __init__(self, window):
        self.window = window
        self.L = window.L
        self.summary = label("", "strong")
        self.search = line("筛选地图、事件或编号")
        self.filter = choose()
        self.filter.setMinimumWidth(138)
        self.list = QTreeWidget()
        self.list.setRootIsDecorated(False)
        self.list.setColumnCount(2)
        self.list.setIndentation(0)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setUniformRowHeights(True)
        self.list.header().setSectionResizeMode(QHeaderView.Stretch)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(self.select)
        self.search.textChanged.connect(self.filter_rows)
        self.filter.activated.connect(self.filter_rows)
        self.empty = label("", "muted")
        self.maps = choose()
        self.maps.currentIndexChanged.connect(self.load_map)
        self.x = spin(0, 0)
        self.y = spin(0, 0)
        for field in (self.x, self.y):
            field.setFixedWidth(76)
            field.valueChanged.connect(self.update_point)
        self.canvas = Canvas()
        self.canvas.selected.connect(self.set_point)
        self.size = label()
        self.source = label()
        self.source.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        card = box(row((self.source, 1), self.size), (self.canvas, 1))
        card.setObjectName("mapCard")
        card.setAttribute(Qt.WA_StyledBackground)
        card.layout().setContentsMargins(14, 10, 14, 14)
        self.verdict = label("", "strong")
        self.save = btn("加入草稿", self.stage, "go")
        self.controls = row((self.maps, 1), label("X"), self.x, label("Y"), self.y)
        self.right = box(self.controls, (card, 1), row(self.verdict, None, self.save))
        self.drafts = btn("草稿与备份", lambda: window.goto(5))
        left = box(
            row((self.search, 1), self.filter),
            (self.list, 1),
            self.empty,
        )
        self.body = box(
            row(self.summary, None, self.drafts),
            row((left, 10), (self.right, 11)),
        )
        self.body.hide()
        self.item = None
        self.selected_key = None

    def load(self, result):
        self.rev = self.window.ws.rev
        self.project = self.window.e.project
        self.item = None
        self.summary.setText(
            self.L(
                "{maps} 张地图    {transfers} 条传送    ·    {errors} 处错误    {warnings} 项待核查",
                "Maps   {maps}      Transfers   {transfers}      Errors   {errors}      Review   {warnings}",
            ).format(**result)
        )
        self.drafts.setVisible(bool(self.project.edits))
        self.list.setHeaderLabels(
            [self.L("来源", "Source"), self.L("目标与状态", "Destination / Status")]
        )
        self.list.blockSignals(True)
        self.list.clear()
        self.filter.clear()
        self.filter.addItem(self.L("全部", "All"), "all")
        self.filter.addItem(self.L("错误与待核查", "Needs review"), "issues")
        self.filter.addItem(self.L("仅错误", "Errors"), "error")
        self.search.clear()
        self.maps.blockSignals(True)
        self.maps.clear()
        self.maps.addItem(self.L("选择目标地图", "Choose map"), None)
        for mid in sorted(self.project.maps):
            name = self.window.demo_name(self.project.name(mid))
            self.maps.addItem(f"#{mid:03}   {name}", mid)
        self.maps.blockSignals(False)
        selected = None
        for item in result["rows"]:
            name = self.window.demo_name(item.get("name", ""))
            loc = location(item)
            status = self.L(*STATUS[item["status"]])
            target = "—"
            if "target" in item:
                target = position(item["target"])
            elif "variableIds" in item:
                target = "   ".join(f"V{i}" for i in item["variableIds"])
            source = name or self.L("未命名", "Untitled")
            cell = QTreeWidgetItem([f"{source}\n{loc}", f"{status}\n{target}"])
            cell.setData(0, Qt.UserRole, item)
            cell.setForeground(1, QColor(COLORS[item["level"]]))
            detail = f"{loc}   {source}   →   {target}   ·   {status}"
            search = [detail]
            for mid in (item.get("mapId"), item.get("target", [None])[0]):
                if mid in self.project.maps:
                    search.append(self.window.demo_name(self.project.name(mid)))
            cell.setData(0, Qt.UserRole + 1, " ".join(search).casefold())
            cell.setToolTip(0, detail)
            cell.setToolTip(1, detail)
            self.list.addTopLevelItem(cell)
            if loc == self.selected_key:
                selected = cell
        self.selected_key = None
        self.list.blockSignals(False)
        self.list.setCurrentItem(selected or self.list.topLevelItem(0))
        self.filter_rows()

    def chat_text(self):
        current = self.list.currentItem()
        rows = [self.summary.text()]
        if current:
            rows.append(current.toolTip(0))
        for index in range(self.list.topLevelItemCount()):
            cell = self.list.topLevelItem(index)
            if cell is not current and not cell.isHidden():
                rows.append(cell.toolTip(0))
                if len(rows) >= 41:
                    break
        return "\n".join(rows)

    def filter_rows(self):
        words = self.search.text().casefold().split()
        mode = self.filter.currentData()
        first = None
        for i in range(self.list.topLevelItemCount()):
            cell = self.list.topLevelItem(i)
            level = cell.data(0, Qt.UserRole)["level"]
            hit = mode in ("all", level) or (mode == "issues" and level != "ok")
            hit = hit and all(w in cell.data(0, Qt.UserRole + 1) for w in words)
            cell.setHidden(not hit)
            if hit and first is None:
                first = cell
        current = self.list.currentItem()
        if not current or current.isHidden():
            self.list.setCurrentItem(first)
        self.empty.setText(
            self.L("没有匹配结果", "No matches")
            if self.list.topLevelItemCount()
            else self.L("没有传送指令", "No transfers")
        )
        self.empty.setVisible(first is None)
        self.right.setVisible(first is not None)

    def select(self, cell):
        self.item = cell.data(0, Qt.UserRole) if cell else None
        if not self.item:
            return
        item = self.item
        self.editable = "eventId" in item and "target" in item
        self.controls.setVisible(self.editable)
        self.maps.setEnabled(self.editable)
        self.save.setVisible(self.editable)
        target = item.get("target")
        mid = target[0] if target else item.get("mapId")
        if mid not in self.project.maps:
            mid = None
        self.maps.blockSignals(True)
        self.maps.setCurrentIndex(self.maps.findData(mid) if mid else 0)
        self.maps.blockSignals(False)
        self.load_map()

    def load_map(self):
        mid = self.maps.currentData()
        self.source.setText(
            self.L("落点预览", "Landing preview") if mid else location(self.item)
        )
        self.x.setEnabled(bool(mid) and self.editable)
        self.y.setEnabled(bool(mid) and self.editable)
        self.canvas.setEnabled(bool(mid) and self.editable)
        if not mid:
            # Show where the broken door is until the author picks its destination.
            mid = self.item.get("mapId")
            self.save.setEnabled(False)
            self.verdict.setText(self.L(*STATUS[self.item["status"]]))
            self.verdict.setStyleSheet("color:#ad4132")
            if mid not in self.project.maps:
                self.canvas.g = None
                self.canvas.update()
                self.size.clear()
                return
        self.canvas.load(self.project, mid)
        g = self.canvas.g
        self.size.setText(f"{g.w} × {g.h}")
        self.x.setMaximum(g.w - 1)
        self.y.setMaximum(g.h - 1)
        if not self.editable:
            self.source.setText(
                location(self.item)
                + "   "
                + self.window.demo_name(self.item.get("name", ""))
            )
        if not self.maps.currentData():
            ev = self.project.event(mid, self.item["eventId"])
            self.source.setText(self.L("来源   ", "Source   ") + location(self.item))
            self.set_point(ev["x"], ev["y"])
            self.canvas.tile = ev["x"], ev["y"]
            return
        target = self.item.get("target")
        if target:
            if not self.editable and not g.inside(target[1:]):
                self.verdict.setText(self.L(*STATUS[self.item["status"]]))
                self.verdict.setStyleSheet("color:#ad4132")
                return
            self.set_point(*target[1:])
        elif "eventId" in self.item:
            ev = self.project.event(mid, self.item["eventId"])
            self.set_point(ev["x"], ev["y"])
        else:
            self.canvas.tile = None
            self.verdict.setText(self.L(*STATUS[self.item["status"]]))
            self.verdict.setStyleSheet("color:#946313")

    def set_point(self, x, y):
        for field, value in ((self.x, x), (self.y, y)):
            field.blockSignals(True)
            field.setValue(max(0, min(value, field.maximum())))
            field.blockSignals(False)
        self.update_point()

    def update_point(self):
        mid = self.maps.currentData()
        if not mid or not self.item:
            return
        xy = self.x.value(), self.y.value()
        self.canvas.tile = xy
        self.canvas.update()
        code = landing(self.canvas.g, *xy)
        if "target" not in self.item:
            code = self.item["status"]
        self.verdict.setText(self.L(*STATUS[code]))
        self.verdict.setStyleSheet(
            "color:" + COLORS["ok" if code == "clear" else "warning"]
        )
        self.save.setEnabled(
            self.editable
            and [mid, *xy] != self.item["target"]
            and code not in ("blocked", "occupied", "no_exit", "out_of_bounds")
        )

    def stage(self):
        if not self.item or not self.editable or not self.save.isEnabled():
            return
        item = self.item
        self.selected_key = location(item)
        args = {k: item[k] for k in ("mapId", "eventId", "page", "line")}
        self.window.retarget(
            self.rev,
            **args,
            toMap=self.maps.currentData(),
            toX=self.x.value(),
            toY=self.y.value(),
        )
