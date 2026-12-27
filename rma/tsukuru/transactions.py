"""Serialize project writers. Keep undo data outside the game, never trust a game-supplied journal."""

import difflib
import json
import os
import re
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .store import atomic, base, check, child, dump, sha, protect, enc, dec


def digest(data):
    return sha(data) if data is not None else None


def read(root, name):
    f = child(root, name)
    return f.read_bytes() if f.exists() else None


def replace(root, name, old, new, write=atomic):
    path = child(root, name)
    check(read(root, name) == old, "文件已被修改，请核对 " + name)
    if old == new:
        return
    if new is None:
        path.unlink()
    else:
        write(path, new, old is None)
    check(read(root, name) == new, "写入核对失败 " + name)


def _key(directory):
    path = directory / "key"
    if not path.exists():
        key = os.urandom(32)
        atomic(path, protect(key) if os.name == "nt" else key, True)
    data = path.read_bytes()
    return protect(data, True) if os.name == "nt" else data


def recover(root, directory):
    journal = directory / "pending"
    if not journal.exists():
        return
    key = _key(directory)
    plan = json.loads(dec(key, directory.name, journal.read_bytes()))
    check(
        os.path.normcase(plan["root"]) == os.path.normcase(str(root)),
        "恢复目录不匹配。",
    )
    pending = []
    conflicts = []
    for name, (before, after) in plan["files"].items():
        current = read(root, name)
        if digest(current) == before:
            continue
        if digest(current) != after:
            conflicts.append(name)
            continue
        old = None
        if before is not None:
            old = dec(key, name, (directory / sha(name)).read_bytes())
            check(digest(old) == before, "备份核对失败 " + name)
        pending.append((name, current, old))
    check(
        not conflicts,
        "中断后发现外部修改，请先保留冲突文件并对照备份 "
        + plan["folder"]
        + "，再重新打开工程。\n"
        + "\n".join(conflicts),
    )
    for item in reversed(pending):
        replace(root, *item)
    for name, (before, _) in plan["files"].items():
        check(digest(read(root, name)) == before, "恢复时文件发生变化 " + name)
    journal.unlink()
    return plan["folder"]


@contextmanager
def exclusive(root):
    directory = child(
        base(), "transactions/" + sha(os.path.normcase(str(Path(root).resolve())))
    )
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / "lock").open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("另一个窗口正在保存或恢复此工程，请稍后重试。") from exc
        try:
            restored = recover(root, directory)
            yield directory, restored
        finally:
            if not (directory / "pending").exists():
                for path in directory.iterdir():
                    if path.name == "key" or re.fullmatch("[0-9a-f]{64}", path.name):
                        try:
                            path.unlink(missing_ok=True)
                        except OSError:
                            pass


def commit(p, store, old, data, edits, apply, write, directory):
    check(not apply or p.version not in ("XP", "VX"), "当前引擎未启用原件写入。")
    folder = "output/" + uuid4().hex
    pairs = {n: [digest(old[n]), digest(v)] for n, v in data.items()}
    plan = dict(
        folder=folder,
        root=p.root,
        title=p.title,
        edits=edits,
        files=pairs,
        applied=apply,
        date=datetime.now().isoformat(timespec="seconds"),
    )
    for name, content in data.items():
        for prefix, value in (("after", content), ("before", old[name])):
            if value is not None:
                path = f"{folder}/{prefix}/{name}"
                store.write(path, value)
                check(store.read(path) == value, "备份检查失败 " + name)
    store.write(folder + "/review.json", dump(plan).encode())
    if not apply:
        return folder
    key = _key(directory)
    for n, value in old.items():
        if value is not None:
            atomic(directory / sha(n), enc(key, n, value))
    check(p.stamp() == p.initial_stamp, "工程已变化，请重新核对。")
    journal = directory / "pending"
    atomic(journal, enc(key, directory.name, dump(plan).encode()), True)
    try:
        for name, value in data.items():
            replace(p.root, name, old[name], value, write)
        check_project = object.__new__(type(p))
        check_project._load(p.root)
        for n, value in data.items():
            check(read(p.root, n) == value, "独立回读失败 " + n)
        journal.unlink()
    except Exception:
        try:
            recover(p.root, directory)
        except Exception as exc:
            raise ValueError(
                f"写入未完成。请重新打开工程恢复，备份 {folder}。\n{exc}"
            ) from exc
        raise
    return folder


def catalog(store, p):
    result = []
    for f in sorted(
        (store.root / "output").glob("*/review.json"),
        key=lambda f: f.stat().st_mtime_ns,
        reverse=True,
    ):
        folder = f.parent.relative_to(store.root).as_posix()
        try:
            row = json.loads(store.read(folder + "/review.json"))
            date = row.get("date") or datetime.fromtimestamp(
                f.stat().st_mtime
            ).isoformat(timespec="minutes")
            label = f"{date.replace('T', ' ')} · {row['title']} · " + ", ".join(
                row["files"]
            )
            result.append((folder, label))
        except (ValueError, OSError, KeyError, TypeError):
            result.append((folder, "备份不可读 · " + folder))
    return result


def preview(store, p, folder, approve=None, confirm=False):
    check(p.root and not p.edits, "请选择真实工程并先处理草稿。")
    check(
        isinstance(folder, str) and re.fullmatch("output/[a-f0-9]{32}", folder),
        "请选择备份。",
    )
    row = json.loads(store.read(folder + "/review.json"))
    check(row["root"] == p.root, "请先打开备份对应的工程。")
    check(row.get("applied", True), "此副本未写入工程。")
    old, data, conflicts, lines = {}, {}, [], []
    with exclusive(p.root) as (directory, _):
        for n in row["files"]:
            current = read(p.root, n)

            def version(side, name):
                path = f"{folder}/{side}/{name}"
                value = store.read(path) if child(store.root, path).exists() else None
                if isinstance(row["files"], dict):
                    pair = row["files"][name]
                    check(
                        digest(value) == pair[int(side == "after")],
                        "备份不完整 " + name,
                    )
                else:
                    check(
                        value is not None
                        or side == "before"
                        and name.startswith(("img/", "Graphics/")),
                        "旧备份缺少文件 " + name,
                    )
                return value

            before, after = version("before", n), version("after", n)
            if current == before:
                continue
            if current != after:
                conflicts.append(n)
            old[n], data[n] = current, before
            action = "移除" if before is None else "还原"
            lines.append(
                f"{action} {n}   {len(current or b'')} → {len(before or b'')} bytes"
            )
            if n.lower().endswith((".json", ".js", ".md")):

                def pretty(b):
                    if b is None:
                        return []
                    try:
                        return json.dumps(
                            json.loads(b), ensure_ascii=False, indent=2
                        ).splitlines()
                    except (ValueError, UnicodeError):
                        return b.decode("utf8", errors="replace").splitlines()

                lines.extend(
                    difflib.unified_diff(
                        pretty(current), pretty(before), n, n, lineterm=""
                    )
                )
        check(data, "工程内容已与备份一致。")
        token = sha(
            dump([folder, p.rev, {n: [digest(old[n]), digest(data[n])] for n in data}])
        )
        if approve is None:
            return dict(
                token=token,
                conflicts=conflicts,
                diff="\n".join(lines),
                files=list(data),
            )
        check(
            approve == token and (not conflicts or confirm is True),
            "内容已变化或冲突未确认，请重新预览。",
        )
        return commit(
            p,
            store,
            old,
            data,
            [dict(summary="恢复 " + folder)],
            True,
            atomic,
            directory,
        )
