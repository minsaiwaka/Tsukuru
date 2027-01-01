"""Launch disposable local RPG Maker copies. Verify revision, command and event receipts."""

import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from .project import exists_link
from .routes import Grid, route
from .store import ROOT, atomic, check, child, dump, now, sha

PROFILES = {
    "MV": ("RPG Maker MV", "RPGMV.exe"),
    "XP": ("RPGXP", "RPGXP.exe"),
    "VXAce": ("RPGVXAce", "RPGVXAce.exe"),
    "VX": ("RPGVX", "RPGVX.exe"),
    "MZ": ("RPG Maker MZ", "RPGMZ.exe"),
}


def install(version):
    folder, exe = PROFILES[version]
    override = os.environ.get(
        "RMA_MV_HOME" if version == "MV" else "TSUKURU_" + version.upper() + "_HOME"
    )
    if override:
        return Path(override)
    steam = (
        Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Steam"
    )
    roots = [steam]
    try:
        vdf = (steam / "steamapps/libraryfolders.vdf").read_text("utf8")
        roots.extend(
            Path(s.replace("\\\\", "\\"))
            for s in re.findall(r'"path"\s+"([^"]+)"', vdf)
        )
    except OSError:
        pass
    dirs = [p / "steamapps/common" / folder for p in roots]
    return next(
        (p for p in dirs if (p / exe).is_file()),
        next((p for p in dirs if (p / "nwjs-win-test/game.exe").is_file()), dirs[0]),
    )


def runtime():
    return Path(
        os.environ.get("RMA_MV_RUNTIME") or install("MV") / "nwjs-win-test/game.exe"
    )


def clean_env():
    return {
        k: v
        for k, v in os.environ.items()
        if not re.search(
            "SECRET|TOKEN|KEY|PASS|COOKIE|CRED|NODE_|PYTHON|^_PYI", k, re.I
        )
    }


def copy_tree(src, dest):
    check(not exists_link(src), "试玩副本不接受链接。")
    if src.is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    else:
        dest.mkdir(parents=True, exist_ok=True)
        for f in src.iterdir():
            copy_tree(f, dest / f.name)


def stock(folder):
    home = install("MV") / "NewData"
    check((home / "data/System.json").exists(), "请设置 RMA_MV_HOME。")
    check(not folder.exists() and folder.parent.is_dir(), "请选择新的工程文件夹。")
    check(
        not folder.resolve().is_relative_to(home.resolve()), "请选择模板之外的文件夹。"
    )
    copy_tree(home, folder)
    if not list(folder.glob("*.rpgproject")):
        (folder / "Game.rpgproject").write_text("RPGMV 1.6.1", "ascii")
    (folder / ".tsukuru-template").write_text("MV", "ascii")
    return str(folder)


def variables_match(s, expected):
    """Use zero only for a known numeric slot in a complete sparse snapshot."""
    return isinstance(expected, dict) and all(
        str(i).isascii()
        and str(i).isdecimal()
        and len(str(i)) <= 8
        and 0 < int(i) <= s.get("variableCount", 0)
        and int(i) not in s.get("nonNumeric", [])
        and type(v) in (int, float)
        and s["variables"].get(str(int(i)), 0) == v
        for i, v in expected.items()
    )


def position_matches(state, target):
    return (
        isinstance(target, list)
        and len(target) == 3
        and all(type(v) is int and v >= 0 for v in target)
        and target[0] > 0
        and target == [state.get(k) for k in ("mapId", "x", "y")]
    )


class Player:
    def __init__(self):
        self.process = None
        self.tmp = None
        self.rev = None

    def detect(self):
        return dict(
            runtime=runtime().is_file(),
            editor=(install("MV") / "RPGMV.exe").is_file(),
            legacy=[
                v for v in ("XP", "VXAce") if (install(v) / PROFILES[v][1]).is_file()
            ],
        )

    async def create(self, folder, version):
        if version == "MV":
            return await asyncio.to_thread(stock, Path(folder))
        from .native import editor_task

        await asyncio.to_thread(editor_task, version, Path(folder))
        return folder

    def state(self):
        if not self.tmp:
            return {}
        try:
            r = json.loads((Path(self.tmp.name) / "state.json").read_bytes())
            if (
                r.get("revision") == self.rev
                and r.get("copy") is True
                and abs(now() - r["timestamp"]) <= 5000
            ):
                return r
        except (OSError, ValueError, KeyError):
            pass
        return {}

    async def wait(self, fn, timeout=30):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            row = self.state()
            if row.get("error"):
                raise ValueError(row["error"])
            if row and fn(row):
                return row
            await asyncio.sleep(0.12)
        raise ValueError("未收到试玩回执。")

    async def close(self):
        if self.process:
            if self.process.poll() is None:
                with __import__("contextlib").suppress(OSError):
                    atomic(
                        Path(self.tmp.name) / "request.json",
                        dump(
                            dict(
                                id=uuid.uuid4().hex,
                                at=now(),
                                control={"action": "close"},
                            )
                        ).encode(),
                    )
                try:
                    await asyncio.to_thread(self.process.wait, 1.5)
                except subprocess.TimeoutExpired:
                    self.process.terminate()
                    await asyncio.to_thread(self.process.wait, 4)
            self.process = None
        if self.tmp:
            # On Windows the renderer can keep its profile locked after NW.js exits.
            # Reap this disposable copy before another route claims its resources.
            for delay in (0, 0.1, 0.25, 0.5, 1.0, 1.5):
                if delay:
                    await asyncio.sleep(delay)
                try:
                    await asyncio.to_thread(self.tmp.cleanup)
                    if not Path(self.tmp.name).exists():
                        break
                except PermissionError:
                    continue
            else:
                raise ValueError("试玩进程已关闭，临时文件仍被占用。")
            self.tmp = None

    def prepare(self, p):
        game = Path(self.tmp.name) / "game"
        game.mkdir()
        check(
            not game.resolve().is_relative_to(Path(p.root).resolve()),
            "工程目录不能包含临时目录。",
        )
        for name in [
            "data",
            "js",
            "img",
            "audio",
            "fonts",
            "movies",
            "css",
            "icon",
            "effects",
            "index.html",
            "package.json",
        ]:
            src = child(p.root, name)
            if src.exists():
                copy_tree(src, game / name)
        for name, h in p.files.items():
            check(sha((game / name).read_bytes()) == h, "工程已变化。")
        for rel, data in p.outputs().items():
            if rel.startswith(("data/", "img/")):
                atomic(child(game, rel), data)
        from .plugins import preview

        for rel, data in preview(p).items():
            atomic(child(game, rel), data)
        idx = game / "index.html"
        html = idx.read_text("utf-8-sig")
        check("</body>" in html.lower(), "缺少标准 MV 入口。")
        pkg = json.loads((game / "package.json").read_bytes())
        window = pkg.get("window", {})
        (game / "package.json").write_text(
            dump(
                dict(
                    name="TsukuruTest",
                    main="index.html?test",
                    window=dict(
                        show=False,
                        width=window.get("width", 816),
                        height=window.get("height", 624),
                        toolbar=False,
                    ),
                )
            ),
            "utf8",
        )
        script = (
            (ROOT / "resources/mv_playtest.js")
            .read_text("utf8")
            .replace("__LIVE_DIR__", dump(self.tmp.name))
            .replace("__LIVE_COPY__", "true")
            .replace("__REV__", dump(p.rev))
        )
        (game / "tsukuru-bridge.js").write_text(script, "utf8")
        idx.write_text(
            re.sub(
                "</body>",
                '<script src="tsukuru-bridge.js"></script></body>',
                html,
                flags=re.I,
            ),
            "utf8",
        )
        return game

    async def start(self, p):
        check(p.version == "MV" and runtime().is_file(), "需要本机 MV 试玩运行时。")
        await self.close()
        self.tmp = tempfile.TemporaryDirectory(
            prefix="Tsukuru-", ignore_cleanup_errors=True
        )
        self.rev = p.rev
        game = await asyncio.to_thread(self.prepare, p)
        self.process = subprocess.Popen(
            [
                str(runtime()),
                "--user-data-dir=" + str(game.parent / "profile"),
                "--disable-gpu",
                "--disable-renderer-backgrounding",
                "--disable-background-timer-throttling",
                "--mute-audio",
                str(game),
                "test",
            ],
            env=clean_env(),
            cwd=game,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return await self.wait(
            lambda s: s.get("scene") == "Scene_Title" and s.get("controls")
        )

    async def command(self, moves=None, **control):
        check(
            self.tmp and self.process and self.process.poll() is None,
            "请先启动试玩副本。",
        )
        # Windows can briefly deny a read while NW.js publishes the next frame.
        # Wait for a fresh snapshot before sending anything. Never resend a click.
        if not self.state():
            await self.wait(lambda s: bool(s.get("controls")), timeout=2)
        ref = uuid.uuid4().hex
        atomic(
            Path(self.tmp.name) / "request.json",
            dump(dict(id=ref, at=now(), moves=moves, control=control or None)).encode(),
        )
        return await self.wait(
            lambda s: (
                s.get("request") == ref and s.get("status") not in ("acting", "moving")
            )
        )

    async def capture_walk(self, p, direction):
        check(
            direction in (2, 4, 6, 8) and not p.demo and p.version == "MV",
            "请选择 MV 工程和方向。",
        )
        try:
            await self.start(p)
            start = await self.command(action="new_game")
            check(start["status"] == "finished", "无法进入地图。")
            row = await self.command(action="capture_walk", direction=direction)
            data = row.get("probe") or {}
            frames = data.get("frames", [])
            check(
                row["status"] == "finished" and len(frames) == 24,
                row.get("note") or "未采集到完整帧序列。",
            )
            for i, f in enumerate(frames):
                path = child(self.tmp.name, f"walk-{i}.png")
                check(path.stat().st_size < 500000, "采集帧大小异常。")
                f["image"] = path.read_bytes()
            return data
        finally:
            await self.close()

    async def choose(self, plan, state):
        # Refresh a stale menu only if no input was sent. Never repeat a confirmed click.
        for _ in range(2):
            menu = state.get("window") or {}
            index = plan.choose(menu)
            state = await self.command(action="choose", index=index, menu=menu)
            if (
                state["status"] == "invalid"
                and state.get("note") == "Error: choice_changed"
            ):
                check(
                    (state.get("window") or {}).get("epoch") == menu["epoch"],
                    "选项窗口已切换，停止本次输入。",
                )
                continue
            check(state["status"] == "finished", state.get("note") or "选择没有完成。")
            plan.confirm(menu, index, state)
            return state
        raise ValueError("选项持续变化，停止输入。")

    async def quest(self, p, steps, results=None):
        from .playcheck import BranchPlan

        await self.start(p)
        s = await self.command(action="new_game")
        check(s.get("status") == "finished", "新游戏启动失败。")
        if results is None:
            results = []
        for goal in steps:
            mid = goal["mapId"]
            eid = goal["eventId"]
            check(s.get("mapId") == mid, "先列出前往下一张地图的传送事件。")
            ev = p.event(mid, eid)
            active_pages = {v[0]: v[3] for v in s["events"]}
            page = active_pages.get(eid)
            check(page and page == goal.get("page", page), "目标事件页未生效。")
            source = {
                k: s[k]
                for k in (
                    "gold",
                    "switches",
                    "variables",
                    "items",
                    "actors",
                    "selfSwitches",
                )
            }
            plan = BranchPlan(p, goal, source, page)
            state = {
                **p.state(),
                "variables": s["variables"],
                "switches": s["switches"],
                "items": [int(i) for i, n in s["items"].items() if n],
                "actors": s["actors"],
                "selfSwitches": s["selfSwitches"],
            }
            g = Grid(p, mid, state)
            targets = g.approaches(ev, ev["pages"][page - 1])
            before = s.get("gold", 0)
            seq = max((t["seq"] for t in s["trace"]), default=0)

            def started(snapshot):
                return any(
                    t["seq"] > seq
                    and t.get("event") == eid
                    and t.get("map") == mid
                    and t.get("page") == page
                    and t.get("started")
                    for t in snapshot.get("starts", snapshot["trace"])
                )

            avoided = set()
            for attempt in range(3):
                r = route(p, [mid, s["x"], s["y"]], mid, targets, state, avoid=avoided)
                check(r.get("complete") and len(r["legs"]) <= 1, "角色无法接近事件。")
                moves = r["legs"][0]["moves"] if r["legs"] else []
                if r["action"] in ("bump", "front", "counter"):
                    moves = moves + [r["at"]["d"]]
                for i in range(0, len(moves), 32):
                    s = await self.command(moves=moves[i : i + 32])
                    if s["status"] not in ("finished", "triggered"):
                        break
                if started(s):
                    break
                check(
                    s["mapId"] == mid
                    and not s.get("window")
                    and not s.get("messagePaused"),
                    "途中触发其他事件，已停止输入。",
                )
                at = (s["x"], s["y"])
                if at == (r["at"]["x"], r["at"]["y"]):
                    break
                check(
                    s["status"] == "blocked" and s.get("steps"), "未到达预定交互位置。"
                )
                # A dynamic obstruction may be absent from the static grid.
                # Replan from the observed tile, excluding the failed destination.
                blocked = (mid, *g.step(at, s["steps"][-1][3]))
                check(blocked not in avoided, "角色反复受阻，已停止移动。")
                avoided.add(blocked)
            else:
                raise ValueError("绕行后仍无法接近事件。")
            check(
                not goal.get("action") or goal["action"] == r["action"],
                "实际交互方式不匹配。",
            )
            if not started(s) and r["action"] not in ("touch", "bump"):
                check(
                    r["action"] == "here" or s["dir"] == r["at"]["d"],
                    "朝向与目标事件不符。",
                )
                s = await self.command(action="talk")
                check(s["status"] == "finished", s.get("note") or "交谈未开始。")
            check(started(s), "未读到目标事件开始回执。")
            for _ in range(60):
                check(s and not s.get("error"), s.get("error") or "试玩状态已过期。")
                if s.get("window"):
                    s = await self.choose(plan, s)
                elif s.get("messagePaused"):
                    s = await self.command(action="next_line")
                    check(s["status"] == "finished", s.get("note") or "对话推进失败。")
                elif s.get("canMove") and not s.get("eventRunning"):
                    break
                else:
                    await asyncio.sleep(0.18)
                    s = self.state()
            check(
                s.get("canMove")
                and not s.get("eventRunning")
                and not s.get("window")
                and not s.get("messagePaused"),
                "未交回操作权。",
            )
            proof = plan.verify(s)
            results.append(
                dict(
                    mapId=mid,
                    eventId=eid,
                    page=page,
                    position=[s["mapId"], s["x"], s["y"]],
                    gold=s["gold"],
                    delta=s["gold"] - before,
                    variables=s["variables"],
                    switches=s["switches"],
                    pid=s.get("pid"),
                    items=s["items"],
                    action=r["action"],
                    selfSwitches=s["selfSwitches"],
                    avoided=sorted(avoided),
                    beforeGold=before,
                    source=source,
                    **proof,
                )
            )
        return results

    async def invoke(self, p, name, a):
        check(not p.demo, "请选择本机工程。")
        if name == "editor":
            home = install(p.version)
            exe = home / PROFILES[p.version][1]
            return dict(
                pid=subprocess.Popen(
                    [str(exe), str(p.marker)], cwd=home, env=clean_env()
                ).pid
            )
        if name == "rgss_playtest":
            check(p.version in ("XP", "VXAce"), "当前引擎不支持副本试玩。")
            from .native import rgss_test

            return await asyncio.to_thread(rgss_test, p, a.get("eventId", 0))
        if name == "live_start":
            return await self.start(p)
        if name in ("live_quest", "playtest_routes"):
            from .playcheck import run_routes

            return await run_routes(self, p, name, a)
        check(self.rev == p.rev and self.state(), "请重新启动试玩。")
        if name in ("live_cues", "live_state"):
            return self.state()
        return (
            await self.command(moves=a["moves"])
            if name == "live_walk"
            else await self.command(**a)
        )
