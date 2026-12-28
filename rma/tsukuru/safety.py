"""Bound what the model sees and what it can change."""

import os
import re


class ScopeDenied(ValueError):
    """A change of parameters cannot grant additional permissions."""


class ToolUnavailable(ValueError):
    """A missing capability may have a safe alternative."""


def authorize(permitted, message):
    if not permitted:
        raise ScopeDenied(message)


_MASK = "[redacted]"
# Apply this before provider-specific serialization and after JSON escaping in tool text.
_SENSITIVE = re.compile(
    r"(?i)\b(?:sk-|ghp_|github_pat_|sk_live_)[a-z0-9_-]{8,}"
    r"|(?:bearer|(?:api[_ -]?key|access[_ -]?token|password|secret)[\\\"'\s:=]+)\s*[a-z0-9._/-]{6,}"
    r"|(?:[a-z]:[\\/]+|\\\\[^\\\s]+\\|/(?:home|Users|root|private|tmp|mnt)/)[^\n\r\"'<>|,，。；;]*"
)


def scrub(value, token="", root=""):
    if isinstance(value, list):
        return [scrub(x, token, root) for x in value]
    if isinstance(value, dict):
        return {k: scrub(v, token, root) for k, v in value.items()}
    if not isinstance(value, str):
        return value
    for key in (
        token if len(token or "") >= 6 else "",
        root,
        os.getenv("USERPROFILE", ""),
    ):
        if key:
            for literal in (key, key.replace("\\", "\\\\"), key.replace("\\", "/")):
                value = value.replace(literal, _MASK)
    return _SENSITIVE.sub(_MASK, value)


def public_report(data, root=""):
    """Keep project backups intact. Strip identifiers from user-facing diagnostics."""
    private = re.compile(
        r"^(?:api[ _-]?key|access[ _-]?token|refresh[ _-]?token|authorization|"
        r"password|token|cookie|secret|client[ _-]?secret|credentials?)$",
        re.I,
    )

    def clean(value):
        if isinstance(value, dict):
            return {
                scrub(str(key), root=root): _MASK
                if private.fullmatch(str(key))
                else clean(v)
                for key, v in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [clean(v) for v in value]
        return scrub(value, root=root)

    return clean(data)


def paused_report(job):
    """A portable task summary. Never export prompts from the system or tool outputs."""
    report = {
        "task": job.get("text", ""),
        "started": job.get("started"),
        "status": "needs_review" if job.get("effect") else "paused",
        "steps": [
            {"tool": row.get("tool"), "passed": row.get("passed") is True}
            for row in job.get("evidence") or []
            if isinstance(row, dict)
        ],
        "drafts": [
            row.get("name")
            for row in job.get("log") or []
            if isinstance(row, dict) and row.get("taskId") == job.get("id")
        ],
        "issues": [v for v in job.get("issues") or [] if isinstance(v, str)],
    }
    return public_report(report, job.get("root") or "")


# Closed sets for a local exclusion. Unknown tools cannot acquire permission
# just because one unrelated entity was exempted from an instruction.
COMPATIBLE = {
    "maps": {"draft_foe"},
    "dialogue": {"draft_foe", "revise_event"},
    "actors": {"draft_foe", "revise_event"},
    "equipment": {"draft_foe", "revise_event", "revise_dialogue"},
    "otherMaps": {"revise_dialogue", "revise_event"},
}


def within_exclusions(intent, name, args):
    for scope in set(intent.get("preserveFields", ())) & COMPATIBLE.keys():
        if (
            scope == "otherMaps"
            and name == "draft_foe"
            and any(
                "battle" in step.get("intents", ()) and not step.get("ref")
                for step in intent.get("steps", ())
            )
        ):
            # This independent database step cannot edit a map. The job
            # still restricts it to the bound enemy and authorized fields.
            continue
        if name not in COMPATIBLE[scope]:
            return False
        if scope == "otherMaps" and intent.get("mapIds") != [args.get("mapId")]:
            return False
    return True


def assert_scope(j, name, args):
    """Restrict additional writes to authorized locations, including during a retry."""
    intent = j.get("understanding", {})
    authorize(within_exclusions(intent, name, args), "操作与指定保留项冲突。")
    if j.get("assignment") or intent.get("quest"):
        return
    locations = set(intent.get("mapIds") or ())
    if locations:
        requested = [args, *(v for v in args.values() if isinstance(v, dict))]
        for item in requested:
            if "mapId" in item:
                authorize(item["mapId"] in locations, "修改范围超出指定地图。")
    # A bound work plan must not acquire new side effects from a tool result.
    allowed = {
        r["tool"]
        for r in j.get("work", [])
        if r.get("goal") or r["tool"] in ("draft_event", "revise_dialogue")
    }
    if allowed:
        authorize(name in allowed, "额外操作未获授权。")
