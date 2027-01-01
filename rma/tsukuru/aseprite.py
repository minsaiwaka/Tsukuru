"""Explicit local Aseprite round trip. Batch jobs only see isolated copies."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

from .store import base, check
from .player import clean_env

SUFFIX = (".ase", ".aseprite")
_selected = None


def executable():
    files = [_selected, os.getenv("ASEPRITE_EXE")]
    if os.name == "nt":
        import winreg

        roots = []
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"
            ) as key:
                roots.append(Path(winreg.QueryValueEx(key, "SteamPath")[0]))
        except OSError:
            pass
        for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if os.getenv(k):
                folder = Path(os.environ[k])
                files.extend(
                    [
                        folder / "Aseprite/Aseprite.exe",
                        folder / "Programs/Aseprite/Aseprite.exe",
                    ]
                )
                roots.append(folder / "Steam")
        for home in list(roots):
            try:
                vdf = (home / "steamapps/libraryfolders.vdf").read_text("utf8")
                roots.extend(
                    Path(s.replace("\\\\", "\\"))
                    for s in re.findall(r'"path"\s+"([^"]+)"', vdf)
                )
            except OSError:
                pass
        files.extend(home / "steamapps/common/Aseprite/Aseprite.exe" for home in roots)
    else:
        files += [
            "/Applications/Aseprite.app/Contents/MacOS/aseprite",
            shutil.which("aseprite"),
        ]
    for filename in files:
        if filename and Path(filename).is_absolute() and Path(filename).is_file():
            return Path(filename)
    raise ValueError("未找到 Aseprite。")


def choose_editor(parent):
    global _selected
    try:
        executable()
    except ValueError:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(
            parent, "Aseprite", "", "Aseprite (Aseprite.exe aseprite)"
        )
        if not path:
            return False
        _selected = path
    return True


def batch(root, *args):
    try:
        status = subprocess.run(
            [str(executable()), "--batch", *args],
            cwd=root,
            env=clean_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=25,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Aseprite 处理超时。") from exc
    check(status.returncode == 0, "Aseprite 导出失败。")


def edit_copy(image, original=None, *, launch=True):
    root = base() / "Aseprite" / uuid4().hex
    root.mkdir(parents=True)
    target = root / "Artwork.aseprite"
    if original and Path(original).suffix.lower() in SUFFIX:
        check(Path(original).stat().st_size <= 128 * 1024**2, "文件过大。")
        shutil.copyfile(original, target)
    else:
        image.convert("RGBA").save(root / "Input.png")
        batch(root, "Input.png", "--save-as", target.name)
    check(target.is_file(), "Aseprite 导出失败。")
    if launch:
        subprocess.Popen([str(executable()), str(target)], cwd=root, env=clean_env())
    return target


def read(path, columns=None):
    """A single composited image, or a four-direction animation for Sprite Forge."""
    from .sprite_forge import source, load_png, _atlas

    path = Path(path)
    check(
        path.suffix.lower() in SUFFIX and path.stat().st_size <= 128 * 1024**2,
        "请选择 Aseprite 文件。",
    )
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        shutil.copyfile(path, root / "Art.aseprite")
        args = ["--list-tags"]
        if columns is None:
            args += ["--frame-range", "0,0"]
        batch(
            root,
            *args,
            "Art.aseprite",
            "--format",
            "json-array",
            "--sheet-type",
            "horizontal",
            "--data",
            "art.json",
            "--sheet",
            "sheet.png",
        )
        check(
            (root / "art.json").is_file() and (root / "sheet.png").is_file(),
            "Aseprite 导出失败。",
        )
        if columns is None:
            return load_png(root / "sheet.png")
        data = json.loads((root / "art.json").read_text("utf-8-sig"))
        n = len(data["frames"])
        if n == 1:
            return source(root / "sheet.png", columns)
        meta = data["meta"]
        meta["image"] = "sheet.png"
        if not meta.get("frameTags"):
            check(n in (12, 16), "请标注下、左、右、上四个方向的动画。")
            m = n // 4
            meta["frameTags"] = [
                {"name": k, "from": i * m, "to": i * m + m - 1}
                for i, k in enumerate(("down", "left", "right", "up"))
            ]
        return _atlas(root, data)
