"""Desktop labels only. Never substitute in user or project content."""

import re
from functools import lru_cache

from .catalog import resource

LOCALES = {"zh-CN": "简体中文", "en": "English", "ko": "한국어"}


@lru_cache(maxsize=1)
def korean_labels():
    return resource("resources/desktop.ko.json")


COUNT_LABELS = [
    (r"已执行 (\d+) 步", "{}단계 실행"),
    (r" · (\d+) 步异常", " · {}단계 실패"),
    (r"路线 (\d+)", "경로 {}"),
    (r"(\d+) 步", "{}걸음"),
    (r"找不到地图 (\d+)。", "맵 {}을 찾을 수 없습니다."),
    (r"(.+) · 启用", "{} · 활성화"),
    (r"(.+) · 禁用", "{} · 비활성화"),
]


def korean(text, fallback=None):
    if text in korean_labels():
        return korean_labels()[text]
    for pattern, template in COUNT_LABELS:
        m = re.fullmatch(pattern, text)
        if m:
            return template.format(*m.groups())
    return text if fallback is None else fallback
