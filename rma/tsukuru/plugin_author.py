"""Emit standalone, editor-readable MV/MZ command plugins from typed effects."""

import json
import re

from .project import at
from .store import check
from .tools import definition, pos

ACTIONS = (
    "setVariable",
    "addVariable",
    "setSwitch",
    "gainGold",
    "gainItem",
    "commonEvent",
    "showText",
)
TOKEN = r"[A-Za-z][A-Za-z0-9_]{0,63}"
RESERVED = {
    "constructor",
    "prototype",
    "tostring",
    "valueof",
    "hasownproperty",
    "con",
    "nul",
    "prn",
    "aux",
}
TOOLS = {
    "draft_native_plugin",
    "revise_plugin",
    "stage_plugin_command",
    "draft_game_ui",
}


def goal(tool, args):
    if tool == "draft_game_ui":
        return {"kind": "file", "file": "js/plugins.js"}
    if tool == "stage_plugin_command":
        return {"kind": "plugin_command", **args}
    file = (
        "js/plugins.js"
        if tool == "revise_plugin"
        else "js/plugins/" + args["name"] + ".js"
    )
    return {"kind": "file", "file": file}


def binding(turn):
    """Only bind explicitly requested insertion points and measurable playtest goals."""
    from .playintent import LIVE_REQUEST, TARGET, declined
    from .semantics import QUOTES

    j = turn.j
    q = QUOTES.sub(" ", j.get("activeText", j["text"]))
    if (
        not turn.live
        or declined(j)
        or not LIVE_REQUEST.search(q)
        or not re.search("启用|开启插件", q)
        or re.search("别|不启用|禁止|不要|禁用|关闭插件", q)
        or not re.search("插入", q)
    ):
        return None
    ids = TARGET.findall(q)
    locs = re.findall(r"第?\s*(\d+)\s*页\s*第?\s*(\d+)\s*行(?:之)?前", q)
    if len(ids) != 1 or len(locs) != 1:
        return None
    mid, eid = map(int, ids[0])
    page, line = map(int, locs[0])
    try:
        check(page > 0 and line > 0, "事件位置无效。")
        lines = turn.e.project.event(mid, eid)["pages"][page - 1]["list"]
        code = lines[line - 1]["code"]
    except (ValueError, KeyError, IndexError):
        return None
    test = {"mapId": mid, "eventId": eid, "page": page}
    for m in re.finditer(r"金币\s*(增加|减少|[+-])\s*(\d+)", q):
        test["expectedGoldDelta"] = int(m[2]) * (-1 if m[1] in ("-", "减少") else 1)
    for m in re.finditer(r"变量\s*(\d+)\s*(?:设为|应为|变为|=)\s*(-?\d+)", q):
        test.setdefault("expectedVariables", {})[str(int(m[1]))] = int(m[2])
    for m in re.finditer(r"开关\s*(\d+)\s*(开启|关闭|打开)", q):
        test.setdefault("switchesOff" if m[2] == "关闭" else "switchesOn", []).append(
            int(m[1])
        )
    if len(test) == 3:
        return None
    where = {
        "mapId": mid,
        "eventId": eid,
        "page": page,
        "line": line,
        "expectedCode": code,
    }
    return where, test


def next_call(turn, plan):
    from .review import goal_met

    since = turn.j["log"][turn.base :]
    created = next(
        (v["args"] for v in since if v["name"] == "draft_native_plugin"), None
    )
    if created is None:
        return "draft_native_plugin", None
    command = {**plan[0], "name": created["name"], "command": created["command"]}
    if not any(v["name"] == "stage_plugin_command" for v in since) or not goal_met(
        turn.p, goal("stage_plugin_command", command)
    ):
        return "stage_plugin_command", command
    args = {"steps": [plan[1]]}
    completed = any(
        r["tool"] == "live_quest"
        and not r.get("error")
        and r["revision"] == turn.p.rev
        and r["args"] == args
        for r in turn.j["evidence"]
    )
    return ("", None) if completed else ("live_quest", args)


def bound_call(turn, name, a):
    from .store import check

    if getattr(turn, "request_path", "") != "native_plugin":
        return a
    plan = binding(turn)
    tool, expected = next_call(turn, plan) if plan else ("draft_native_plugin", None)
    check(tool == name, "当前操作与插件任务步骤不符。")
    if expected is not None:
        if name == "live_quest":
            from .catalog import validate

            validate(turn.defs[name]["parameters"], a)
            check(
                len(a["steps"]) == 1
                and all(
                    expected["steps"][0].get(k) == v
                    for k, v in a["steps"][0].items()
                    if k != "action"
                ),
                "请按原目标核对插件效果。",
            )
            return expected
        check(
            all(
                k in expected and expected[k] == v
                for k, v in a.items()
                if k != "arguments"
            )
            and not a.get("arguments"),
            "请按已核对的事件位置和条件执行。",
        )
        return expected
    check(
        not any(e["name"] == "draft_native_plugin" for e in turn.j["log"][turn.base :]),
        "插件草稿已存在。",
    )
    if plan:
        return {**a, "enabled": True}
    text = turn.j.get("activeText", turn.j["text"])
    if not re.search(r"启用|enable|활성화", text, re.IGNORECASE) or re.search(
        r"(?:不要|不|别|禁止|暂不|未)启用|禁用|disabled|비활성화", text, re.IGNORECASE
    ):
        return {**a, "enabled": False}
    return a


def request(turn):
    from .providers import encode
    from .semantics import QUOTES
    from .store import dump

    j = turn.j
    text = j.get("activeText", j["text"])
    q = QUOTES.sub(" ", text)
    plan = binding(turn) if turn.live and "插件" in q else None
    if (
        not turn.b.get("allowPlugin")
        or j.get("readOnly")
        or j.get("assignment")
        or any(
            r["tool"] not in ("inspect_map", "explore_event", "references")
            or r.get("verify", True)
            for r in j["work"]
        )
        or j.get("steered")
        or "draft_native_plugin" not in turn.defs
        or not re.search(r"插件|plugin", q, re.IGNORECASE)
        or not re.search(
            r"做|制作|写|创建|生成|开发|create|make|build", q, re.IGNORECASE
        )
        or not re.search(
            r"开关|变量|金币|道具|公共事件|显示消息|switch|variable|gold|item",
            q,
            re.IGNORECASE,
        )
        or (not plan and re.search(r"插入|试玩|事件页|playtest", q, re.IGNORECASE))
        or re.search(
            r"源码|脚本|如何|怎么|不要(?:写|做|创建)|代码|js\b|javascript|script",
            q,
            re.IGNORECASE,
        )
    ):
        return None
    turn.request_path = "native_plugin"
    current = [r for r in j["log"][turn.base :] if r["name"] == "draft_native_plugin"]
    tool = turn.defs["draft_native_plugin"]
    prompt = (
        "你正在制作 RPG Maker "
        + turn.p.version
        + " 原生插件草稿。只调用一次 draft_native_plugin。"
        "照抄用户英文插件名 name 和命令名 command。effects 按用户要求依次列出，编号用 id，数值用 value。"
        "不要添加额外效果。未明确要求启用则 enabled=false。若需求超出工具范围，说明需要自定义源码。"
    )
    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": text},
    ]
    if plan and current:
        action, args = next_call(turn, plan)
        if action:
            messages[0]["content"] = (
                "严格调用 " + action + "。参数已独立核对，使用给定数据，不添加参数。"
            )
            messages.append({"role": "user", "content": dump(args)})
            return encode(turn.api, turn.token, messages, [turn.defs[action]])
        messages.append(
            {
                "role": "user",
                "content": "实机回执 " + dump(turn.j["evidence"][-1])[:1000],
            }
        )
    if current:
        messages.append(
            {
                "role": "user",
                "content": "已生成待审核草稿。按以下内容简短报告，不再调用工具。"
                + dump(current[-1]["args"]),
            }
        )
    elif j.get("failures"):
        messages.append({"role": "user", "content": dump(j["failures"])[:500]})
    return encode(turn.api, turn.token, messages, [] if current else [tool])


def summary(turn):
    entry = next(
        r for r in turn.j["log"][turn.base :] if r["name"] == "draft_native_plugin"
    )
    a = entry["args"]
    status = "启用" if a.get("enabled") else "禁用"
    result = [
        f"{turn.p.version} 插件草稿 · {a['name']}.js · {status}",
        f"命令 {a['command']}",
    ]
    words = (
        "设置变量",
        "增加变量",
        "设置开关",
        "增减金币",
        "增减道具",
        "公共事件",
        "显示消息",
    )
    for effect in a["effects"]:
        desc = words[ACTIONS.index(effect["kind"])]
        value = effect["value"]
        if type(value) is bool:
            value = "开启" if value else "关闭"
        result.append(f"{desc} {effect.get('id', '')}".rstrip() + f" · {value}")
    if binding(turn):
        proof = next(
            (
                r["playback"][0]
                for r in reversed(turn.j["evidence"])
                if r.get("playback") and r["revision"] == turn.p.rev
            ),
            None,
        )
        if proof:
            result.append(
                f"MV 实机通过 · M{proof['mapId']} E{proof['eventId']} · 第 {proof['page']} 页"
            )
    return "\n".join(result)


def definitions():
    from .game_ui import schema

    name = {"type": "string", "minLength": 1, "maxLength": 128}
    effect = {
        "type": "object",
        "additionalProperties": False,
        "required": ["kind", "value"],
        "properties": {
            "kind": {"type": "string", "enum": list(ACTIONS)},
            "id": pos,
            "value": {
                "anyOf": [
                    {"type": "integer"},
                    {"type": "boolean"},
                    {"type": "string", "maxLength": 400},
                ]
            },
            "key": name,
        },
    }
    return [
        schema(),
        definition(
            "draft_native_plugin",
            "制作独立的原生 MV/MZ 插件和一条命令，默认禁用。name、command 使用英文标识。effects 每项 kind、value，变量/开关/道具加 id。可选 key 同时生成插件参数和可覆盖的命令参数。开关用布尔值，公共事件用 value 表示编号。",
            {
                "name": name,
                "command": name,
                "description": {"type": "string", "maxLength": 150},
                "effects": {
                    "type": "array",
                    "items": effect,
                    "minItems": 1,
                    "maxItems": 24,
                },
                "enabled": {"type": "boolean"},
            },
            ["name", "command", "effects"],
        ),
        definition(
            "revise_plugin",
            "用 plugins 先核对原生插件。登记、启停或更新指定参数，保留其他参数和顺序。after 指定紧跟的插件名，仅按用户明确要求设置。",
            {
                "name": name,
                "enabled": {"type": "boolean"},
                "parameters": {"type": "object"},
                "after": name,
            },
            ["name"],
        ),
        definition(
            "stage_plugin_command",
            "在已启用的插件对应事件页第 line 行之前插入一条原生命令。先读事件，expectedCode 填该行现有指令码。MV 的 arguments 是有序字符串数组，MZ 是参数名到字符串的对象。",
            {
                "name": name,
                "command": name,
                "arguments": {
                    "anyOf": [
                        {"type": "array", "items": {"type": "string"}, "maxItems": 32},
                        {"type": "object"},
                    ]
                },
                "mapId": pos,
                "eventId": pos,
                "page": pos,
                "line": pos,
                "expectedCode": {"type": "integer", "minimum": 0},
            },
            ["name", "command", "mapId", "eventId", "page", "line", "expectedCode"],
        ),
    ]


def identifier(value):
    check(
        isinstance(value, str)
        and re.fullmatch(TOKEN, value)
        and value.casefold() not in RESERVED
        and not re.fullmatch(r"(?:com|lpt)[1-9]", value, re.IGNORECASE),
        "请使用有效的英文标识符。",
    )
    return value


def safe_line(value, limit=400):
    check(
        isinstance(value, str)
        and 0 < len(value) <= limit
        and value == value.strip()
        and not re.search(r"[\x00-\x1f\u2028\u2029]|[*/]\*|\*/|^@", value),
        "插件说明或默认值包含无效字符。",
    )
    return value


def spec(p, effect):
    kind = effect["kind"]
    v = effect["value"]
    ident = effect.get("id")
    check(kind in ACTIONS, "不支持的插件操作。")
    if kind in ("setVariable", "addVariable", "setSwitch", "gainItem"):
        check(type(ident) is int and ident > 0, "请指定目标编号。")
        if kind == "gainItem":
            check(at(p.db["Items"], ident), "道具不存在。")
        else:
            check(
                ident
                < len(p.system["switches" if kind == "setSwitch" else "variables"]),
                "目标编号越界。",
            )
    else:
        check(ident is None, "该操作不需要目标编号。")
    if kind == "setSwitch":
        check(type(v) is bool, "开关值应为 true 或 false。")
        return "boolean", str(v).lower()
    if kind == "showText":
        return "string", safe_line(v)
    check(type(v) is int and abs(v) <= 99999999, "请使用有效整数。")
    if kind == "commonEvent":
        check(
            v > 0 and at(p.common, v) and "key" not in effect,
            "请指定已有的公共事件常量。",
        )
    return "number", str(v)


def compile_plugin(p, a):
    name = identifier(a["name"])
    command = identifier(a["command"])
    desc = safe_line(a.get("description", name + " / " + command), 150)
    effects = a["effects"]
    check(
        1 <= len(effects) <= 24
        and sum(e["kind"] == "commonEvent" for e in effects) <= 1,
        "一条命令可包含 1–24 个操作，至多一个公共事件。",
    )
    params = {}
    header = ["/*:"]
    mz = p.version == "MZ"
    if mz:
        header.append(" * @target MZ")
    header.append(" * @plugindesc " + desc)
    lines = []
    for e in effects:
        typ, val = spec(p, e)
        key = e.get("key")
        if key is not None:
            identifier(key)
            check(key not in params, "参数名重复。")
            params[key] = val
            header.extend([" *", " * @param " + key, " * @type " + typ])
            if typ == "number":
                header.extend([" * @min -99999999", " * @max 99999999"])
            header.append(" * @default " + val)
        lines.append(
            {
                "kind": e["kind"],
                "id": e.get("id"),
                "type": typ,
                "key": key,
                "value": e["value"],
            }
        )
    if mz:
        header.extend([" *", " * @command " + command, " * @text " + command])
        for key in params:
            header.extend(
                [" * @arg " + key, " * @type string", " * @desc " + key + " (optional)"]
            )
    header.extend(
        [
            " *",
            " * @help",
            f" * {name} {command}" + "".join(" [" + k + "]" for k in params),
            " * Omitted arguments use plugin parameters.",
            " */",
        ]
    )

    def encode(obj):
        return json.dumps(obj, ensure_ascii=True, separators=(",", ":"))

    body = [
        "(function () {",
        "  'use strict';",
        f"  var plugin = {encode(name)}, command = {encode(command)};",
        f"  var steps = {encode(lines)};",
        "  var parameters = PluginManager.parameters(plugin);",
    ]
    body.extend(RUNNER.strip("\n").splitlines())
    if mz:
        body.append(
            "  PluginManager.registerCommand(plugin, command, function (args) { run(this, args); });"
        )
    else:
        body.extend(
            [
                f"  var keys = {encode(list(params))};",
                "  var original = Game_Interpreter.prototype.pluginCommand;",
                "  Game_Interpreter.prototype.pluginCommand = function (cmd, args) {",
                "    var previous = original.apply(this, arguments);",
                "    if (cmd === plugin && args[0] === command) {",
                "      var values = {};",
                "      keys.forEach(function (k, i) { if (args[i + 1] !== '-') values[k] = args[i + 1]; });",
                "      run(this, values);",
                "    }",
                "    return previous;",
                "  };",
            ]
        )
    return ("\n".join([*header, *body, "})();", ""])).encode("utf-8"), params, desc


RUNNER = r"""
  function run(interpreter, args) {
    var values = steps.map(function (s) {
      var raw = s.key && args[s.key];
      if (raw == null || raw === '') raw = s.key && parameters[s.key];
      if (raw == null || raw === '') return s.value;
      if (s.type === 'string') return String(raw);
      if (s.type === 'boolean' && /^(true|false)$/i.test(raw)) return /^true$/i.test(raw);
      if (s.type === 'number' && /^-?\d+$/.test(raw) && Math.abs(Number(raw)) <= 99999999) return Number(raw);
      return null;
    });
    if (values.indexOf(null) !== -1) {
      console.warn(plugin + ' / ' + command + ': invalid argument');
      return;
    }
    steps.forEach(function (s, i) {
      var v = values[i];
      switch (s.kind) {
        case 'setVariable': $gameVariables.setValue(s.id, v); break;
        case 'addVariable': $gameVariables.setValue(s.id, Number($gameVariables.value(s.id)) + v); break;
        case 'setSwitch': $gameSwitches.setValue(s.id, v); break;
        case 'gainGold': $gameParty.gainGold(v); break;
        case 'gainItem': $gameParty.gainItem($dataItems[s.id], v, false); break;
        case 'commonEvent': $gameTemp.reserveCommonEvent(v); break;
        case 'showText': $gameMessage.add(v); interpreter.setWaitMode('message'); break;
      }
    });
  }
"""
