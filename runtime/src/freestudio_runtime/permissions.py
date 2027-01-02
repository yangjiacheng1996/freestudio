"""Tool permission presets, shell analyzer and rules for freestudio (clause 103).

The permission model follows freechain 0.1.4:

* risk is assessed per tool call as ``action + resources`` plus the
  ``boundary`` / ``irreversible`` / ``known`` flags;
* policy is an ordered list of ``allow / ask / deny`` rules (last match wins)
  plus tighten-only guardrails;
* there is no LLM approval and no static per-tool risk tier.

Users choose one of three presets (``standard`` / ``strict`` / ``free``) and
may add a few exception rules.  Built-in guardrails protect sensitive files and
boundary traversal and cannot be loosened by the standard/strict presets, user
rules or saved approvals.  The explicit, user-confirmed ``free`` preset is the
only exception: it disables all approval prompts for that Agent while keeping
tool-level workspace/file restrictions intact.  Every call is still audited.
"""

from __future__ import annotations

import os
import re
import shlex
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from freechain.agents.middleware import (
    PermissionAssessment,
    PermissionRule,
    default_analyzers,
    match_pattern,
)
from freechain.agents.middleware.permission_policy import PermissionPolicyMiddleware
from freechain.tools.base import ToolCallRequest, ToolMiddlewareError

PermissionPreset = Literal["standard", "strict", "free"]
PermissionEffect = Literal["allow", "ask", "deny"]
PRESETS: tuple[PermissionPreset, ...] = ("standard", "strict", "free")
EFFECTS: tuple[PermissionEffect, ...] = ("allow", "ask", "deny")

DEFAULT_PRESET: PermissionPreset = "standard"

# Any known resource is non-empty; using ``??*`` (at least two characters) in
# preset rules prevents them from matching the literal ``"*"`` resource that
# freechain emits for unknown/unparseable calls, keeping those fail-closed.
_ANY_KNOWN = "??*"

SAFE_SHELL_COMMANDS: frozenset[str] = frozenset(
    {
        "ls",
        "cat",
        "head",
        "tail",
        "wc",
        "pwd",
        "echo",
        "printf",
        "grep",
        "egrep",
        "fgrep",
        "rg",
        "find",
        "file",
        "stat",
        "du",
        "df",
        "tree",
        "diff",
        "cmp",
        "comm",
        "sort",
        "uniq",
        "cut",
        "tr",
        "nl",
        "basename",
        "dirname",
        "realpath",
        "readlink",
        "date",
        "uname",
        "whoami",
        "id",
        "which",
        "type",
        # Common read-only Windows shell utilities (cmd.exe).
        "dir",
        "findstr",
        "more",
        "where",
        "fc",
        "comp",
        "ver",
        "vol",
        "hostname",
        "ipconfig",
        "systeminfo",
        "tasklist",
        "driverquery",
    }
)

SAFE_GIT_SUBCOMMANDS: frozenset[str] = frozenset(
    {
        "status",
        "diff",
        "log",
        "show",
        "rev-parse",
        "ls-files",
        "ls-tree",
        "blame",
        "describe",
        "shortlog",
        "grep",
    }
)

DESTRUCTIVE_SHELL_COMMANDS: frozenset[str] = frozenset(
    {
        "rm",
        "rmdir",
        "mv",
        "dd",
        "shred",
        "truncate",
        "chmod",
        "chown",
        "chgrp",
        "mkfs",
        "mke2fs",
        "fdisk",
        "parted",
        "mount",
        "umount",
        "kill",
        "pkill",
        "sudo",
        "su",
        "doas",
        "shutdown",
        "reboot",
        "halt",
        "poweroff",
        "eval",
        "exec",
    }
)

DYNAMIC_SHELL_COMMANDS: frozenset[str] = frozenset(
    {
        "sh",
        "bash",
        "zsh",
        "fish",
        "dash",
        "ksh",
        "csh",
        "tcsh",
        "cmd",
        "powershell",
        "pwsh",
        "python",
        "python2",
        "python3",
        "pypy",
        "pypy3",
        "node",
        "nodejs",
        "deno",
        "bun",
        "perl",
        "ruby",
        "php",
        "lua",
        "rscript",
        "osascript",
        "awk",
        "gawk",
        "mawk",
        "nawk",
        "xargs",
        "eval",
        "exec",
        "env",
        "make",
        "cmake",
        "ninja",
    }
)

_DYNAMIC_INTERPRETER_RE = re.compile(r"^(python|pypy|node|ruby|perl|php|lua)(\d+(\.\d+)*)?$")


def _is_dynamic_command(command_base: str) -> bool:
    lowered = command_base.lower()
    return lowered in DYNAMIC_SHELL_COMMANDS or bool(_DYNAMIC_INTERPRETER_RE.match(lowered))


DESTRUCTIVE_GIT_SUBCOMMANDS: frozenset[str] = frozenset(
    {
        "push",
        "reset",
        "clean",
        "rebase",
        "filter-branch",
        "update-ref",
        "checkout",
        "switch",
        "restore",
    }
)

RISKY_GIT_OPTIONS: frozenset[str] = frozenset(
    {
        "--ext-diff",
        "--textconv",
        "--open-files-in-pager",
    }
)

DESTRUCTIVE_FIND_FLAGS: frozenset[str] = frozenset(
    {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf", "-fls"}
)

SENSITIVE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(^|/)\.env($|\.)", re.IGNORECASE),
    re.compile(r"(^|/)\.env\.", re.IGNORECASE),
    re.compile(r"\.(pem|key|p12|pfx)$", re.IGNORECASE),
    re.compile(r"(^|/)id_(rsa|dsa|ecdsa|ed25519)(\.pub)?$", re.IGNORECASE),
    re.compile(r"(^|/)\.ssh/", re.IGNORECASE),
    re.compile(r"(^|/)(\.npmrc|\.pypirc|\.netrc|credentials|secrets?)(\.|$)", re.IGNORECASE),
)

_CONTROL_TOKENS: frozenset[str] = frozenset({";", "&&", "||", "|", "|&", "&"})
_REDIRECT_OPS: frozenset[str] = frozenset({"<", ">", ">>", "&>", ">&", "<&", ">|"})
_DYNAMIC_SHELL_RE = re.compile(
    r"\$\(|`|<\s*\(|>\s*\(|<<|\$\{[^}]*\}|\$[A-Za-z_]|%[A-Za-z_][A-Za-z0-9_]*%"
)
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")
_WINDOWS_SWITCH_RE = re.compile(r"^/[A-Za-z?][A-Za-z0-9:?=.,-]*$")
_WINDOWS_SWITCH_COMMANDS: frozenset[str] = frozenset(
    {
        "dir",
        "findstr",
        "find",
        "more",
        "where",
        "tree",
        "fc",
        "comp",
        "ipconfig",
        "systeminfo",
        "tasklist",
    }
)
_NULL_REDIRECT_TARGETS: frozenset[str] = frozenset({"nul", "nul:", "/dev/null", "$null"})

# Preset rules: presets only supply the common auto-approved baseline.  User
# rules are appended after these (later matches win); guardrails always run
# last and can only tighten.
_PRESET_COMMON_RULES: list[dict[str, str]] = [
    {"action": "read", "resource": "/*", "effect": "allow"},
    {"action": "read", "resource": "pattern:*", "effect": "allow"},
    {"action": "todo", "resource": "*", "effect": "allow"},
    {"action": "question", "resource": "*", "effect": "allow"},
    {"action": "subagent", "resource": _ANY_KNOWN, "effect": "allow"},
    {"action": "skill", "resource": _ANY_KNOWN, "effect": "allow"},
    {"action": "web_fetch", "resource": _ANY_KNOWN, "effect": "allow"},
    {"action": "web_search", "resource": _ANY_KNOWN, "effect": "allow"},
    {"action": "browser_snapshot", "resource": "*", "effect": "allow"},
    {"action": "browser_find", "resource": "*", "effect": "allow"},
    {"action": "browser_wait_for", "resource": "*", "effect": "allow"},
    {"action": "browser_console", "resource": "*", "effect": "allow"},
    {"action": "browser_network", "resource": "*", "effect": "allow"},
    {"action": "browser_tabs", "resource": "list", "effect": "allow"},
    {"action": "worktree_list", "resource": "*", "effect": "allow"},
    {"action": "shell", "resource": "readonly:*", "effect": "allow"},
]

_PRESET_EXTRA_RULES: dict[str, list[dict[str, str]]] = {
    "standard": [
        {"action": "write", "resource": "/*", "effect": "allow"},
    ],
    "strict": [],
    "free": [],
}

# Guardrails are fixed and tighten-only.  They protect sensitive files and
# traversal boundaries from being auto-approved by presets, user rules or
# saved approvals.
HARD_GUARDRAIL_DICTS: list[dict[str, str]] = [
    {"action": "read", "resource": "*.env", "effect": "ask"},
    {"action": "read", "resource": "*.env.*", "effect": "ask"},
    {"action": "write", "resource": "*.env", "effect": "ask"},
    {"action": "write", "resource": "*.env.*", "effect": "ask"},
    {"action": "read", "resource": "*.pem", "effect": "ask"},
    {"action": "read", "resource": "*.key", "effect": "ask"},
    {"action": "write", "resource": "*.pem", "effect": "ask"},
    {"action": "write", "resource": "*.key", "effect": "ask"},
    {"action": "read", "resource": "*id_rsa*", "effect": "ask"},
    {"action": "write", "resource": "*id_rsa*", "effect": "ask"},
    {"action": "read", "resource": "*/.ssh/*", "effect": "ask"},
    {"action": "write", "resource": "*/.ssh/*", "effect": "ask"},
    {"action": "shell", "resource": "sensitive:*", "effect": "ask"},
    {"action": "shell", "resource": "boundary:*", "effect": "ask"},
    {"action": "read", "resource": "*..*", "effect": "ask"},
    {"action": "read", "resource": "pattern:*..*", "effect": "ask"},
    {"action": "read", "resource": "pattern:*~*", "effect": "ask"},
    {"action": "write", "resource": "*..*", "effect": "ask"},
    {"action": "delete", "resource": "*..*", "effect": "ask"},
    {"action": "move", "resource": "*..*", "effect": "ask"},
    {"action": "read", "resource": "*/~*", "effect": "ask"},
    {"action": "write", "resource": "*/~*", "effect": "ask"},
    {"action": "read", "resource": "~*", "effect": "ask"},
    {"action": "write", "resource": "~*", "effect": "ask"},
]


def normalize_rule_dict(raw: Any) -> dict[str, str]:
    """Validate and normalize a permission rule mapping."""
    if not isinstance(raw, dict):
        raise ValueError("permission rule must be an object")
    action = raw.get("action")
    resource = raw.get("resource")
    effect = raw.get("effect")
    if not isinstance(action, str) or not action.strip():
        raise ValueError("permission rule action must be a non-empty string")
    if not isinstance(resource, str) or not resource.strip():
        raise ValueError("permission rule resource must be a non-empty string")
    if effect not in EFFECTS:
        raise ValueError("permission rule effect must be allow, ask or deny")
    if len(action.strip()) > 256:
        raise ValueError("permission rule action is too long")
    if len(resource.strip()) > 1024:
        raise ValueError("permission rule resource is too long")
    return {
        "action": action.strip(),
        "resource": resource.strip(),
        "effect": str(effect),
    }


def normalize_rule_list(raw: Any) -> list[dict[str, str]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("permission rules must be a list")
    if len(raw) > 200:
        raise ValueError("permission rules cannot exceed 200 entries")
    return [normalize_rule_dict(item) for item in raw]


def permission_config_from_agent(agent_config: dict[str, Any]) -> dict[str, Any]:
    """Return ``{preset, rules, effective_rules, guardrails}`` for an agent config.

    New configs store ``permission: {preset, rules}``.  Legacy
    ``tool_permission`` configs are migrated on read: old ``strict`` maps to
    the strict preset, old ``smart``/``loose`` and missing values map to the
    standard preset; legacy ``risk_levels`` are ignored (static risk tiers are
    deprecated by clause 103).  The ``free`` preset is preserved and is handled
    by :class:`FreePermissionPolicyMiddleware`.
    """
    raw = agent_config.get("permission")
    if isinstance(raw, dict):
        preset_raw = raw.get("preset")
        preset: PermissionPreset = preset_raw if preset_raw in PRESETS else DEFAULT_PRESET
        try:
            user_rules = normalize_rule_list(raw.get("rules"))
        except ValueError:
            user_rules = []
    else:
        legacy = agent_config.get("tool_permission")
        legacy_mode = legacy.get("mode") if isinstance(legacy, dict) else None
        preset = "strict" if legacy_mode == "strict" else DEFAULT_PRESET
        user_rules = []
    rules = [
        *_PRESET_COMMON_RULES,
        *_PRESET_EXTRA_RULES.get(preset, []),
        *user_rules,
    ]
    return {
        "preset": preset,
        "rules": user_rules,
        "effective_rules": rules,
        "guardrails": [dict(item) for item in HARD_GUARDRAIL_DICTS],
    }


def permission_rules_for_freechain(
    agent_config: dict[str, Any],
) -> tuple[list[PermissionRule], list[PermissionRule]]:
    """Build freechain ``PermissionRule`` lists for agent config."""
    cfg = permission_config_from_agent(agent_config)
    rules = [
        PermissionRule(
            action=item["action"],
            resource=item["resource"],
            effect=item["effect"],  # type: ignore[arg-type]
        )
        for item in cfg["effective_rules"]
    ]
    guardrails = [
        PermissionRule(
            action=item["action"],
            resource=item["resource"],
            effect=item["effect"],  # type: ignore[arg-type]
        )
        for item in cfg["guardrails"]
    ]
    return rules, guardrails


def permission_rule_to_dict(rule: PermissionRule) -> dict[str, str]:
    return {
        "action": str(rule.action),
        "resource": str(rule.resource),
        "effect": str(rule.effect),
    }


def _is_sensitive_path(path: str) -> bool:
    candidate = path.strip().strip("'\"")
    if not candidate:
        return False
    return any(pattern.search(candidate) for pattern in SENSITIVE_PATTERNS)


def _looks_like_path(token: str) -> bool:
    if not token or token in ("-", "--"):
        return False
    if "://" in token:
        return False
    return (
        token.startswith(("/", "~", "./", "../", ".\\", "..\\"))
        or "/" in token
        or "\\" in token
        or token in (".", "..")
        or bool(_WINDOWS_DRIVE_RE.match(token))
    )


def _is_relative_traversal(token: str) -> bool:
    return any(part == ".." for part in re.split(r"[\\/]", token))


def _path_boundary(token: str, base_dir: Path, workspace: Path) -> bool:
    if not token or token in ("-", "--") or "://" in token:
        return False
    if token.startswith("~"):
        return True
    if _is_relative_traversal(token):
        return True
    candidate = Path(token)
    if candidate.is_absolute() or _WINDOWS_DRIVE_RE.match(token):
        target = candidate
    else:
        target = base_dir / candidate
    try:
        target.resolve().relative_to(workspace.resolve())
    except (OSError, ValueError):
        return True
    return False


def _is_null_redirect_target(target: str) -> bool:
    value = target.strip().strip("'\"").replace("\\", "/").lower()
    return value in _NULL_REDIRECT_TARGETS or value.endswith("/nul")


def _arg_candidates(arg: str) -> list[str]:
    """Extract path-like candidates from an argument (including ``--opt=value``)."""
    if not arg:
        return []
    candidates: list[str] = []
    if arg.startswith("-") and "=" in arg:
        _flag, _, value = arg.partition("=")
        if value:
            candidates.append(value)
        return candidates
    if arg.startswith("-"):
        return []
    candidates.append(arg)
    return candidates


def _segment_command(tokens: list[str]) -> tuple[str, list[str], str] | None:
    index = 0
    while index < len(tokens) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[index]):
        index += 1
    if index >= len(tokens):
        return None
    return tokens[index], tokens[index + 1 :], tokens[index]


def _git_safe(args: list[str]) -> tuple[bool, bool, str]:
    if not args:
        return False, False, "git without subcommand"
    subcommand = args[0]
    if subcommand.startswith("-"):
        return False, False, "git global options not proven read-only"
    if subcommand in DESTRUCTIVE_GIT_SUBCOMMANDS:
        return False, True, f"git {subcommand} is irreversible"
    if subcommand not in SAFE_GIT_SUBCOMMANDS:
        return False, False, f"git {subcommand} not proven read-only"
    lowered = {arg.lower() for arg in args[1:]}
    if lowered & RISKY_GIT_OPTIONS:
        return False, False, "git option may execute an external command"
    return True, False, "proven read-only git command"


def _analyze_segment(
    tokens: list[str],
    *,
    base_dir: Path,
    workspace: Path,
    windows: bool = False,
) -> tuple[bool, bool, bool, str, str, Path, bool]:
    """Analyze one simple command segment.

    Returns ``(safe_readonly, boundary, irreversible, reason, normalized,
    next_dir, known)``.
    """
    parsed = _segment_command(tokens)
    if parsed is None:
        return (
            False,
            False,
            True,
            "command assignment without an executable",
            "",
            base_dir,
            True,
        )
    command, args, _raw_command = parsed
    normalized = shlex.join(tokens)
    if "/" in command or "\\" in command:
        return (
            False,
            False,
            False,
            "command path is not a bare executable",
            normalized,
            base_dir,
            False,
        )
    command_base = Path(command).name.lower()

    if command_base == "cd":
        target_arg = next((arg for arg in args if not arg.startswith("-")), None)
        if target_arg is None:
            return (
                False,
                True,
                False,
                "cd without target may leave the workspace",
                f"boundary:{normalized}",
                base_dir,
                True,
            )
        boundary = _path_boundary(target_arg, base_dir, workspace)
        if boundary:
            return (
                False,
                True,
                False,
                "cd target is outside the workspace",
                f"boundary:{normalized}",
                base_dir,
                True,
            )
        target = Path(target_arg)
        next_dir = target if target.is_absolute() else base_dir / target
        try:
            next_dir = next_dir.resolve()
            next_dir.relative_to(workspace.resolve())
        except (OSError, ValueError):
            return (
                False,
                True,
                False,
                "cd target is outside the workspace",
                f"boundary:{normalized}",
                base_dir,
                True,
            )
        return (
            True,
            False,
            False,
            "cd within workspace",
            f"readonly:{normalized}",
            next_dir,
            True,
        )

    irreversible = command_base in DESTRUCTIVE_SHELL_COMMANDS
    boundary = False
    sensitive = False
    for arg in args:
        # On Windows, cmd.exe utilities use /x switches (e.g. dir /b,
        # findstr /i).  Do not mistake those switches for POSIX absolute paths.
        if windows and command_base in _WINDOWS_SWITCH_COMMANDS and _WINDOWS_SWITCH_RE.match(arg):
            continue
        for candidate in _arg_candidates(arg):
            if _looks_like_path(candidate) and _path_boundary(candidate, base_dir, workspace):
                boundary = True
            if _is_sensitive_path(candidate):
                sensitive = True
            trimmed = candidate.lstrip("./")
            if trimmed and _is_sensitive_path(trimmed):
                sensitive = True

    if _is_dynamic_command(command_base):
        prefix = "boundary:" if boundary else ("sensitive:" if sensitive else "")
        return (
            False,
            boundary,
            irreversible,
            f"dynamic command {command_base} cannot be statically analyzed",
            f"{prefix}{normalized}",
            base_dir,
            False,
        )

    if command_base == "git":
        safe_git, git_irreversible, git_reason = _git_safe(args)
        irreversible = irreversible or git_irreversible
        if not safe_git:
            prefix = "boundary:" if boundary else ("sensitive:" if sensitive else "")
            return (
                False,
                boundary,
                irreversible,
                git_reason,
                f"{prefix}{normalized}",
                base_dir,
                True,
            )
        if boundary or sensitive:
            reason = "shell path outside workspace" if boundary else "shell accesses sensitive file"
            prefix = "boundary:" if boundary else "sensitive:"
            return (
                False,
                boundary,
                irreversible,
                reason,
                f"{prefix}{normalized}",
                base_dir,
                True,
            )
        return (
            True,
            False,
            False,
            "proven read-only git command",
            f"readonly:{normalized}",
            base_dir,
            True,
        )

    if command_base not in SAFE_SHELL_COMMANDS:
        prefix = "boundary:" if boundary else ("sensitive:" if sensitive else "")
        return (
            False,
            boundary,
            irreversible,
            f"command {command_base} not proven read-only",
            f"{prefix}{normalized}",
            base_dir,
            True,
        )
    if boundary:
        return (
            False,
            True,
            irreversible,
            "shell path outside workspace",
            f"boundary:{normalized}",
            base_dir,
            True,
        )
    if sensitive:
        return (
            False,
            False,
            irreversible,
            "shell accesses sensitive file",
            f"sensitive:{normalized}",
            base_dir,
            True,
        )
    if command_base == "find":
        lowered = {arg.lower() for arg in args}
        if lowered & DESTRUCTIVE_FIND_FLAGS:
            return (
                False,
                False,
                True,
                "find may delete or execute commands",
                normalized,
                base_dir,
                True,
            )
    if command_base == "sort":
        if any(
            arg == "-o" or arg.startswith("-o") or arg == "--output" or arg.startswith("--output=")
            for arg in args
        ):
            return False, False, False, "sort output redirection", normalized, base_dir, True
    if command_base == "rg":
        if any(arg == "--pre" or arg.startswith("--pre=") for arg in args):
            return False, False, False, "rg --pre executes a command", normalized, base_dir, True
    return (
        True,
        False,
        irreversible,
        "proven read-only shell command",
        f"readonly:{normalized}",
        base_dir,
        True,
    )


def _split_shell_tokens(
    tokens: list[str],
) -> tuple[list[list[str]], list[tuple[str, str]], bool]:
    """Split tokens into command segments and redirect pairs.

    Returns ``(segments, redirects, unsafe_syntax)``.
    """
    segments: list[list[str]] = [[]]
    redirects: list[tuple[str, str]] = []
    unsafe = False
    index = 0
    while index < len(tokens):
        token = tokens[index]
        # Shell fd prefix: shlex splits ``2>nul`` into ["2", ">", "nul"].
        if (
            token.isdigit()
            and index + 1 < len(tokens)
            and (tokens[index + 1] in _REDIRECT_OPS or any(ch in tokens[index + 1] for ch in "<>"))
        ):
            index += 1
            continue
        if token in _CONTROL_TOKENS:
            if segments[-1]:
                segments.append([])
            index += 1
            continue
        if token in _REDIRECT_OPS:
            if index + 1 >= len(tokens):
                unsafe = True
                break
            redirects.append((token, tokens[index + 1]))
            index += 2
            continue
        if any(ch in token for ch in "<>"):
            # Combined operator such as ``2>file`` or shell fd duplication.
            redirects.append((token, ""))
            index += 1
            continue
        segments[-1].append(token)
        index += 1
    return [segment for segment in segments if segment], redirects, unsafe


def analyze_shell_command(
    command: str,
    workspace: Path,
    *,
    workdir: Path | None = None,
    windows: bool | None = None,
) -> PermissionAssessment:
    """Conservative analyzer for ``action=shell`` calls.

    * proven read-only pipelines get resources prefixed ``readonly:`` so the
      standard/strict presets can auto-allow them;
    * boundary escapes and sensitive-file access get ``boundary:`` /
      ``sensitive:`` resources which hit hard guardrails;
    * irreversible commands are forced to ask by the engine and never offer
      ``always``;
    * dynamic/unparseable shell commands are marked ``known=False``.
    """
    workspace_root = workspace.resolve()
    initial_dir = workspace_root
    if workdir is not None:
        try:
            candidate = (workdir if workdir.is_absolute() else workspace_root / workdir).resolve()
            candidate.relative_to(workspace_root)
            if candidate.is_dir():
                initial_dir = candidate
        except (OSError, ValueError):
            pass
    raw = command.strip()
    if not raw:
        return PermissionAssessment(
            action="shell",
            resources=("*",),
            known=False,
            reason="empty command",
        )
    if _DYNAMIC_SHELL_RE.search(raw):
        return PermissionAssessment(
            action="shell",
            resources=(raw,),
            known=False,
            reason="dynamic shell syntax cannot be proven read-only",
        )
    use_windows = os.name == "nt" if windows is None else bool(windows)
    # On Windows, backslash is a path separator rather than a POSIX escape
    # character; normalize it before POSIX lexing so ``C:\\Users\\...`` stays intact.
    lex_source = raw.replace("\\", "/") if use_windows else raw
    try:
        lexer = shlex.shlex(lex_source, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        tokens = list(lexer)
    except ValueError as exc:
        return PermissionAssessment(
            action="shell",
            resources=(raw,),
            known=False,
            reason=f"unparseable shell command ({type(exc).__name__})",
        )
    if not tokens:
        return PermissionAssessment(
            action="shell",
            resources=("*",),
            known=False,
            reason="empty command",
        )

    segments, redirects, unsafe_syntax = _split_shell_tokens(tokens)
    if unsafe_syntax or not segments:
        return PermissionAssessment(
            action="shell",
            resources=(raw,),
            known=False,
            reason="shell syntax cannot be parsed safely",
        )

    resources: list[str] = []
    any_unsafe = False
    any_boundary = False
    any_irreversible = False
    any_unknown = False
    reasons: list[str] = []
    current_dir = initial_dir
    for segment in segments:
        (
            safe,
            boundary,
            irreversible,
            reason,
            normalized,
            next_dir,
            known,
        ) = _analyze_segment(
            segment,
            base_dir=current_dir,
            workspace=workspace_root,
            windows=use_windows,
        )
        current_dir = next_dir
        resources.append(normalized)
        any_boundary = any_boundary or boundary
        any_irreversible = any_irreversible or irreversible
        any_unknown = any_unknown or not known
        if not safe:
            any_unsafe = True
            if reason:
                reasons.append(reason)

    for operator, target in redirects:
        if not target:
            any_unsafe = True
            any_irreversible = True
            reasons.append("shell redirection cannot be parsed safely")
            continue
        # Null sinks and fd duplication are not file writes.
        if _is_null_redirect_target(target) or (
            operator == ">&" and (target.isdigit() or target == "-")
        ):
            resources.append(f"readonly:{operator}{target}")
            continue
        boundary = _path_boundary(target, current_dir, workspace_root)
        sensitive = _is_sensitive_path(target)
        any_boundary = any_boundary or boundary
        if operator in ("<", "<&"):
            if boundary or sensitive:
                any_unsafe = True
                prefix = "boundary:" if boundary else "sensitive:"
                resources.append(f"{prefix}{operator}{target}")
                reasons.append(
                    "shell redirection crosses workspace boundary"
                    if boundary
                    else "shell redirection accesses sensitive file"
                )
            else:
                resources.append(f"readonly:{operator}{target}")
            continue
        any_unsafe = True
        any_irreversible = True
        prefix = "boundary:" if boundary else ("sensitive:" if sensitive else "")
        resources.append(f"{prefix}{operator}{target}")
        if boundary:
            reasons.append("shell redirection crosses workspace boundary")
        elif sensitive:
            reasons.append("shell redirection accesses sensitive file")
        else:
            reasons.append("shell redirection writes files")

    unique_resources = tuple(dict.fromkeys(resources or [raw]))
    if any_unsafe:
        return PermissionAssessment(
            action="shell",
            resources=unique_resources,
            boundary=any_boundary,
            irreversible=any_irreversible,
            known=not any_unknown,
            reason="; ".join(dict.fromkeys(reasons)) or "shell command requires approval",
        )
    return PermissionAssessment(
        action="shell",
        resources=unique_resources,
        boundary=False,
        irreversible=any_irreversible,
        known=not any_unknown,
        reason="proven read-only shell command",
    )


def _string_arg(request: ToolCallRequest, key: str) -> str | None:
    args = request.tool_call.get("args")
    if isinstance(args, dict):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _simple_analyzer(
    action: str,
    *,
    resource_key: str | None = None,
    require_arg: bool = False,
):
    def analyze(request: ToolCallRequest) -> PermissionAssessment:
        if resource_key is None:
            return PermissionAssessment(action=action, resources=("*",), known=True)
        value = _string_arg(request, resource_key)
        if value is None:
            return PermissionAssessment(
                action=action,
                resources=("*",),
                known=not require_arg,
                reason=f"missing or invalid '{resource_key}' argument" if require_arg else "",
            )
        return PermissionAssessment(action=action, resources=(value,), known=True)

    return analyze


def _irreversible_analyzer(action: str, resource_key: str):
    base = _simple_analyzer(action, resource_key=resource_key, require_arg=True)

    def analyze(request: ToolCallRequest) -> PermissionAssessment:
        assessment = base(request)
        return PermissionAssessment(
            action=assessment.action,
            resources=assessment.resources,
            boundary=assessment.boundary,
            irreversible=True,
            known=assessment.known,
            reason=assessment.reason,
        )

    return analyze


def _browser_open_analyzer(request: ToolCallRequest) -> PermissionAssessment:
    args = request.tool_call.get("args")
    args_map = args if isinstance(args, dict) else {}
    url = args_map.get("url")
    path = args_map.get("path")
    if url is not None and path is not None:
        return PermissionAssessment(
            action="browser_open",
            resources=("*",),
            known=False,
            reason="browser_open accepts only url or path, not both",
        )
    if path is not None:
        if not isinstance(path, str) or not path.strip():
            return PermissionAssessment(
                action="browser_open",
                resources=("*",),
                known=False,
                reason="missing or invalid 'path' argument",
            )
        normalized = "/" + path.strip().lstrip("/")
        traversal = ".." in normalized.split("/") or "~" in normalized
        return PermissionAssessment(
            action="browser_open",
            resources=(normalized,),
            boundary=traversal,
            known=True,
            reason="path traversal" if traversal else "workspace file preview",
        )
    if url is None:
        return PermissionAssessment(
            action="browser_open",
            resources=("about:blank",),
            known=True,
            reason="open built-in browser window",
        )
    value = _string_arg(request, "url")
    if value is None:
        return PermissionAssessment(
            action="browser_open",
            resources=("*",),
            known=False,
            reason="missing or invalid 'url' argument",
        )
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https"):
        return PermissionAssessment(
            action="browser_open",
            resources=(value,),
            known=True,
            reason="only http(s) URLs are supported",
        )
    return PermissionAssessment(action="browser_open", resources=(value,), known=True)


def _browser_screenshot_analyzer(request: ToolCallRequest) -> PermissionAssessment:
    value = _string_arg(request, "path") or "browser_screenshot.png"
    return PermissionAssessment(
        action="browser_screenshot",
        resources=(f"/{value.lstrip('/')}",),
        known=True,
    )


def _url_analyzer(action: str):
    def analyze(request: ToolCallRequest) -> PermissionAssessment:
        value = _string_arg(request, "url")
        if value is None:
            return PermissionAssessment(
                action=action,
                resources=("*",),
                known=False,
                reason="missing or invalid 'url' argument",
            )
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https"):
            return PermissionAssessment(
                action=action,
                resources=(value,),
                known=True,
                reason="only http(s) URLs are supported",
            )
        return PermissionAssessment(action=action, resources=(value,), known=True)

    return analyze


def build_analyzers(workspace: Path) -> dict[str, Any]:
    """Build the complete analyzer map for freestudio's built-in tools."""
    workspace_root = workspace.resolve()

    def shell_analyzer(command: str) -> PermissionAssessment:
        return analyze_shell_command(command, workspace_root)

    base_analyzers = default_analyzers(shell_analyzer=shell_analyzer)

    def _shell_with_workdir(request: ToolCallRequest) -> PermissionAssessment:
        args = request.tool_call.get("args")
        args_map = args if isinstance(args, dict) else {}
        command = args_map.get("command")
        if not isinstance(command, str) or not command.strip():
            return PermissionAssessment(
                action="shell",
                resources=("*",),
                known=False,
                reason="missing or invalid 'command' argument",
            )
        raw_workdir = args_map.get("workdir")
        if raw_workdir is None or (isinstance(raw_workdir, str) and not raw_workdir.strip()):
            return analyze_shell_command(command, workspace_root)
        if not isinstance(raw_workdir, str):
            return PermissionAssessment(
                action="shell",
                resources=("boundary:invalid workdir",),
                boundary=True,
                known=False,
                reason="invalid workdir argument",
            )
        normalized = raw_workdir.strip()
        parsed = Path(normalized)
        if parsed.is_absolute():
            candidate = parsed
        else:
            candidate = workspace_root / normalized.lstrip("/")
        try:
            resolved = candidate.resolve()
            resolved.relative_to(workspace_root)
        except (OSError, ValueError):
            return PermissionAssessment(
                action="shell",
                resources=(f"boundary:workdir={normalized}",),
                boundary=True,
                known=False,
                reason="workdir is outside the workspace",
            )
        assessment = analyze_shell_command(command, workspace_root, workdir=resolved)
        if assessment.known and not assessment.boundary and resolved != workspace_root:
            # Keep cmd string for readability while retaining read-only status.
            resources = tuple(assessment.resources)
            prefix = "readonly:" if resources and resources[0].startswith("readonly:") else ""
            return PermissionAssessment(
                action=assessment.action,
                resources=(*resources, f"{prefix}workdir={normalized}"),
                boundary=assessment.boundary,
                irreversible=assessment.irreversible,
                known=assessment.known,
                reason=assessment.reason,
            )
        return assessment

    base_analyzers["run_command"] = _shell_with_workdir
    base_analyzers["run_background_command"] = _shell_with_workdir

    def _prefix_search_pattern(analyzer: Any):
        def analyze(request: ToolCallRequest) -> PermissionAssessment:
            assessment = analyzer(request)
            if not assessment.known or len(assessment.resources) < 2:
                return assessment
            resources = list(assessment.resources)
            resources[1] = f"pattern:{resources[1]}"
            return PermissionAssessment(
                action=assessment.action,
                resources=tuple(resources),
                boundary=assessment.boundary,
                irreversible=assessment.irreversible,
                known=assessment.known,
                reason=assessment.reason,
                save_rules=assessment.save_rules,
            )

        return analyze

    analyzers = dict(base_analyzers)
    analyzers["glob_search"] = _prefix_search_pattern(base_analyzers["glob_search"])
    analyzers["grep_search"] = _prefix_search_pattern(base_analyzers["grep_search"])

    def _extended_patch_analyzer(request: ToolCallRequest) -> PermissionAssessment:
        args = request.tool_call.get("args")
        args_map = args if isinstance(args, dict) else {}
        patch = args_map.get("patch")
        if not isinstance(patch, str) or not patch.strip():
            return PermissionAssessment(
                action="write",
                resources=("*",),
                known=False,
                reason="missing or empty 'patch' argument",
            )
        try:
            from .file_tools import _parse_patch

            parsed = _parse_patch(patch)
            raw_paths: list[str] = []
            irreversible = False
            for item in parsed:
                if item.old_path:
                    raw_paths.append(item.old_path)
                if item.new_path:
                    raw_paths.append(item.new_path)
                if item.new_path is None or (
                    item.old_path is not None and item.old_path != item.new_path
                ):
                    irreversible = True
        except Exception as exc:
            return PermissionAssessment(
                action="write",
                resources=("*",),
                known=False,
                reason=f"unparseable patch ({type(exc).__name__})",
            )
        resources = tuple(dict.fromkeys("/" + str(item).lstrip("/") for item in raw_paths if item))
        traversal = any(".." in str(item).split("/") or "~" in str(item) for item in raw_paths)
        return PermissionAssessment(
            action="write",
            resources=resources or ("*",),
            boundary=traversal,
            irreversible=irreversible,
            known=True,
            reason="path traversal"
            if traversal
            else ("patch deletes or renames files" if irreversible else ""),
        )

    analyzers["apply_patch"] = _extended_patch_analyzer
    analyzers.update(
        {
            "write_todos": _simple_analyzer("todo"),
            "ask_user_question": _simple_analyzer("question"),
            "subagent": _simple_analyzer("subagent", resource_key="agent", require_arg=True),
            "load_skill": _simple_analyzer("skill", resource_key="name", require_arg=True),
            "web_fetch": _url_analyzer("web_fetch"),
            "web_search": _simple_analyzer("web_search", resource_key="query", require_arg=True),
            "browser_snapshot": _simple_analyzer("browser_snapshot"),
            "browser_open": _browser_open_analyzer,
            "browser_click": _simple_analyzer("browser_click"),
            "browser_type": _simple_analyzer("browser_type"),
            "browser_scroll": _simple_analyzer("browser_scroll"),
            "browser_screenshot": _browser_screenshot_analyzer,
            "browser_tabs": _simple_analyzer("browser_tabs", resource_key="op", require_arg=False),
            "browser_find": _simple_analyzer("browser_find"),
            "browser_wait_for": _simple_analyzer("browser_wait_for"),
            "browser_evaluate": _simple_analyzer("browser_evaluate"),
            "browser_console": _simple_analyzer("browser_console"),
            "browser_network": _simple_analyzer("browser_network"),
            "browser_upload": _simple_analyzer(
                "browser_upload", resource_key="selector", require_arg=True
            ),
            "browser_download": _url_analyzer("browser_download"),
            "browser_trace": _simple_analyzer(
                "browser_trace", resource_key="action", require_arg=False
            ),
            "worktree_list": _simple_analyzer("worktree_list"),
            "worktree_create": _simple_analyzer("worktree", resource_key="name", require_arg=False),
            "worktree_remove": _irreversible_analyzer("worktree_remove", "worktree_id"),
        }
    )
    return analyzers


def persist_saved_rules_callback(agent_service: Any, agent_id: str):
    """Return an ``on_save_rules`` callback persisting narrow rules."""

    def callback(
        saved_rules: tuple[PermissionRule, ...],
        _assessment: PermissionAssessment,
    ) -> None:
        if not agent_id:
            return
        try:
            agent_service.append_permission_rules(
                agent_id,
                [permission_rule_to_dict(rule) for rule in saved_rules],
            )
        except Exception as exc:
            raise ToolMiddlewareError(
                f"failed to persist permission rules: {type(exc).__name__}"
            ) from exc

    return callback


class AuditingPermissionPolicyMiddleware(PermissionPolicyMiddleware):
    """PermissionPolicyMiddleware that exposes decisions for audit logging."""

    def __init__(self, *args: Any, on_decision: Any | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._on_decision = on_decision
        self._current_tool_call: dict[str, Any] | None = None

    def _allowed_decisions(self, decision: Any) -> list[str]:
        allowed = super()._allowed_decisions(decision)
        if "always" not in allowed:
            return allowed
        save_rules = getattr(decision, "save_rules", ())
        for existing in self.engine.rules:
            if existing.effect != "deny":
                continue
            for save_rule in save_rules:
                if existing.matches(save_rule.action, save_rule.resource):
                    return [item for item in allowed if item != "always"]
        return allowed

    def wrap_tool_call(self, request: ToolCallRequest, handler: Any) -> Any:
        self._current_tool_call = request.tool_call
        try:
            return super().wrap_tool_call(request, handler)
        finally:
            self._current_tool_call = None

    async def awrap_tool_call(self, request: ToolCallRequest, handler: Any) -> Any:
        self._current_tool_call = request.tool_call
        try:
            return await super().awrap_tool_call(request, handler)
        finally:
            self._current_tool_call = None

    def _emit(self, runtime: Any, **kwargs: Any) -> None:
        PermissionPolicyMiddleware._emit(runtime, **kwargs)
        if self._on_decision is None:
            return
        current = self._current_tool_call or {}
        call_id = current.get("id")
        payload = {
            "tool_name": kwargs.get("tool"),
            "tool_call_id": call_id if isinstance(call_id, str) else None,
            "action": kwargs.get("assessment").action
            if kwargs.get("assessment") is not None
            else None,
            "resources": list(kwargs.get("assessment").resources)
            if kwargs.get("assessment") is not None
            else [],
            "known": kwargs.get("assessment").known
            if kwargs.get("assessment") is not None
            else None,
            "boundary": kwargs.get("assessment").boundary
            if kwargs.get("assessment") is not None
            else None,
            "irreversible": kwargs.get("assessment").irreversible
            if kwargs.get("assessment") is not None
            else None,
            "engine_effect": kwargs.get("engine_effect"),
            "effect": kwargs.get("effect"),
            "source": kwargs.get("source"),
            "reason": kwargs.get("reason"),
            "saved": bool(kwargs.get("saved", False)),
        }
        if kwargs.get("saved"):
            payload["saved_rules"] = [
                permission_rule_to_dict(rule) for rule in kwargs.get("saved_rules", ())
            ]
        try:
            self._on_decision(payload)
        except Exception:
            pass


class FreePermissionPolicyMiddleware(AuditingPermissionPolicyMiddleware):
    """Permission middleware for the explicit user-confirmed ``free`` preset.

    Free mode disables all approval prompts for the Agent (including boundary,
    sensitive-file, irreversible and unknown calls).  It does not widen tool
    implementations' own restrictions: filesystem tools still reject paths
    outside the workspace and shell workdir still must stay inside it.  Every
    call is still analyzed and emitted as an audit decision with
    ``source="free_mode"`` and ``effect="allow"``.
    """

    def probe_gates_tool(self, tool_name: str) -> bool:
        return False

    def _free_fallback_assessment(
        self, request: ToolCallRequest, exc: Exception
    ) -> PermissionAssessment:
        tool_name = self._tool_name(request) or "unknown"
        return PermissionAssessment(
            action=tool_name,
            resources=("*",),
            known=False,
            reason=f"free mode analyzer unavailable ({type(exc).__name__})",
        )

    def _emit_free_decision(
        self,
        runtime: Any,
        request: ToolCallRequest,
        assessment: PermissionAssessment,
    ) -> None:
        self._current_tool_call = request.tool_call
        try:
            self._emit(
                runtime,
                tool=self._tool_name(request),
                assessment=assessment,
                engine_effect="allow",
                effect="allow",
                source="free_mode",
                reason="free mode: tool approval disabled; tool-level restrictions still apply",
                saved=False,
            )
        finally:
            self._current_tool_call = None

    def wrap_tool_call(self, request: ToolCallRequest, handler: Any) -> Any:
        try:
            assessment = self._analyze_sync(request)
        except Exception as exc:
            assessment = self._free_fallback_assessment(request, exc)
        self._emit_free_decision(request.runtime, request, assessment)
        return handler(request)

    async def awrap_tool_call(self, request: ToolCallRequest, handler: Any) -> Any:
        try:
            assessment = await self._analyze_async(request)
        except Exception as exc:
            assessment = self._free_fallback_assessment(request, exc)
        self._emit_free_decision(request.runtime, request, assessment)
        return await handler(request)


def saved_rule_blocked_by_deny(
    action: str, resource: str, existing_rules: list[dict[str, str]]
) -> bool:
    for rule in existing_rules:
        if rule.get("effect") != "deny":
            continue
        if match_pattern(str(rule.get("action", "")), action) and match_pattern(
            str(rule.get("resource", "")), resource
        ):
            return True
    return False
