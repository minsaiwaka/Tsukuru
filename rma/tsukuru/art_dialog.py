"""Explicit image selection. Local analysis and one-off remote vision requests are separate."""

import asyncio
import base64
import io
import json
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from .artwork import DIRECTORIES, analyze_assets, load
from .providers import configure
from .store import check, child

TITLES = dict(
    zip(
        [
            "portrait",
            "character",
            "sprites",
            "monster",
            "background",
            "interior",
            "map",
            "tiles",
            "tree",
            "plants",
            "structure",
            "prop",
            "weapon",
            "item",
            "ui",
            "icons",
            "light",
            "shadow",
            "weather",
            "title",
            "floor",
            "water",
            "foreground",
            "overlay",
            "effect",
            "unknown",
        ],
        [
            "肖像",
            "角色",
            "行走图",
            "怪物",
            "背景",
            "室内",
            "地图",
            "图块",
            "树木",
            "植被",
            "建筑",
            "道具",
            "武器",
            "物品",
            "界面",
            "图标",
            "光效",
            "阴影",
            "天气",
            "标题",
            "地面",
            "水面",
            "前景",
            "叠加层",
            "特效",
            "待确认",
        ],
        strict=True,
    )
)


def encode_picture(im):
    small = im.copy()
    small.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    # Reconstruct from pixels. Do not include paths, EXIF or text chunks.
    Image.frombytes("RGBA", small.size, small.tobytes()).save(output, format="PNG")
    return output.getvalue()


async def describe_once(config, pixels, locale):
    api = configure(config)
    check(api["protocol"] == "chat", "请选择支持图片输入的 Chat Completions 接口。")
    prompt = {
        "ko": "이 게임 이미지의 대상과 용도, 레이어, 가려질 위험을 설명하세요.",
        "en": "Identify this RPG asset, likely use, layer and occlusion risks.",
    }.get(
        locale, "识别这张游戏素材的主体、用途、建议图层和遮挡风险。标明不确定的部分。"
    )
    uri = "data:image/png;base64," + base64.b64encode(pixels).decode("ascii")
    body = {
        "model": api["model"],
        "stream": False,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": uri}},
                ],
            }
        ],
    }
    headers = {}
    if config.get("key"):
        headers["Authorization"] = "Bearer " + config["key"]
    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=60), trust_env=False
    ) as client:
        async with client.post(
            api["url"], json=body, headers=headers, allow_redirects=False
        ) as resp:
            check(resp.status == 200, "接口未接受图片，请检查模型的视觉输入支持。")
            raw = bytearray()
            async for block in resp.content.iter_chunked(65536):
                raw.extend(block)
                check(len(raw) <= 1000000, "接口响应过大。")
            text = json.loads(raw)["choices"][0]["message"]["content"]
            check(isinstance(text, str) and text.strip(), "未收到文字说明。")
            return text[:4000]


class ArtDialog(QDialog):
    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.L = L = w.L
        self.p = w.e.project
        self.setWindowTitle(L("素材识别", "Inspect artwork"))
        self.setWindowModality(Qt.WindowModal)
        self.resize(880, 566)
        if w.testAttribute(Qt.WA_DontShowOnScreen):
            self.setAttribute(Qt.WA_DontShowOnScreen)
        self.setAttribute(
            Qt.WA_DeleteOnClose, not w.testAttribute(Qt.WA_DontShowOnScreen)
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(16)
        col = QVBoxLayout()
        layout.addLayout(col, 2)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(L("搜索素材", "Search artwork"))
        self.files = QListWidget()
        col.addWidget(self.filter)
        col.addWidget(self.files, 1)
        self.names = {
            k
            for k in self.p.assets
            if k.startswith("img/") and k.lower().endswith(".png")
        }
        if not self.p.demo:
            for group in DIRECTORIES:
                for f in child(self.p.root, "img/" + group).rglob("*.png"):
                    if f.is_file() and f.resolve() == f:
                        self.names.add(f.relative_to(self.p.root).as_posix())
        self.names = sorted(self.names)
        view = QVBoxLayout()
        layout.addLayout(view, 3)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setMinimumSize(300, 200)
        self.image.setStyleSheet("background:#e9e8e1;border-radius:12px")
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        view.addWidget(self.image, 3)
        view.addWidget(self.detail, 2)
        controls = QHBoxLayout()
        view.addLayout(controls)
        self.remote = QPushButton(L("用指定模型识别…", "Ask configured model…"))
        self.local = QPushButton(L("本地识别", "Analyze locally"))
        self.local.setObjectName("go")
        controls.addWidget(self.remote)
        controls.addStretch()
        controls.addWidget(self.local)
        self.files.currentTextChanged.connect(self.select)
        self.filter.textChanged.connect(self.search)
        self.local.clicked.connect(self.analyze)
        self.remote.clicked.connect(self.send)
        self.search("")

    def done(self, result):
        from .artwork import model

        self.selected = None
        self.pixels = None
        self.image.clear()
        model.cache_clear()
        super().done(result)

    def search(self, text):
        self.files.clear()
        self.files.addItems(
            [k for k in self.names if text.casefold() in k.casefold()][:2000]
        )
        self.files.setCurrentRow(0)
        if not self.files.count():
            self.select("")

    def select(self, rel):
        self.selected = rel
        self.image.clear()
        self.detail.clear()
        self.pixels = None
        if not rel:
            self.detail.setPlainText(self.L("没有匹配结果", "No matches"))
            return
        try:
            self.pixels = encode_picture(load(self.p, rel))
            image = QPixmap()
            image.loadFromData(self.pixels)
            self.image.setPixmap(
                image.scaled(430, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
        except (ValueError, OSError) as e:
            self.detail.setPlainText(self.w.translated(str(e)))

    def analyze(self):
        if not self.pixels or self.w.busy:
            return
        rel = self.selected

        async def read():
            return await asyncio.to_thread(analyze_assets, self.p, {"files": [rel]})

        def show(data):
            if self.selected != rel:
                if self.selected is None:
                    from .artwork import model

                    model.cache_clear()
                return
            row = data["rows"][0]
            L = self.L

            def title(k):
                return L(TITLES[k], k)

            role = title(row["role"])
            labels = [
                f"{role}   ·   {row['size'][0]} × {row['size'][1]} px",
                L("可见区域", "Visible area")
                + f"   {row['visible']:.1%}    "
                + L("脚点", "Foot")
                + f"   {row['foot']}",
            ]
            if row.get("candidates"):
                labels.append(
                    L("视觉候选", "Visual matches")
                    + "   "
                    + " · ".join(title(x["role"]) for x in row["candidates"])
                )
            if row.get("warning"):
                labels.append(self.w.translated(row["warning"]))
            for r in row.get("uses", []):
                labels.append(
                    f"M{r['mapId']} E{r['eventId']} P{r['page']} L{r['line']}    #{r['slot']}   {r['xy']}"
                )
            self.detail.setPlainText("\n".join(labels))

        self.w.launch(read(), show)

    def send(self):
        if not self.pixels or self.w.busy:
            return
        config = dict(self.w.config)
        try:
            api = configure(config)
            check(
                api["protocol"] == "chat" and not api.get("qwenLocal"),
                self.L(
                    "请选择支持图片输入的模型。", "Choose a model with image input."
                ),
            )
        except (ValueError, KeyError, TypeError):
            self.detail.setPlainText(
                self.L(
                    "请先配置支持图片输入的模型。",
                    "Configure a model with image input first.",
                )
            )
            return
        rel, pixels = self.selected, self.pixels
        note = self.L(
            "仅发送当前预览图，接口可能计费。继续吗？",
            "Send only this preview? API fees may apply.",
        )
        target = urlsplit(api["url"]).hostname
        if (
            QMessageBox.question(
                self,
                "Tsukuru",
                f"{Path(rel).name}\n{target}  ·  {api['model']}\n\n{note}",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return

        async def once():
            try:
                return await describe_once(config, pixels, self.w.ui_language)
            except (
                OSError,
                ValueError,
                KeyError,
                IndexError,
                TypeError,
                aiohttp.ClientError,
            ):
                return self.L(
                    "图片识别失败，请检查模型设置。",
                    "Image analysis failed. Check model settings.",
                )

        self.w.launch(
            once(),
            lambda s: self.detail.setPlainText(s) if rel == self.selected else None,
        )
