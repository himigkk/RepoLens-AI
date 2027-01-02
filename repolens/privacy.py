"""Conservative local ingestion policies (not a complete secrets scanner).

Paths skipped by Git ignore rules are never opened as source files. A separate
.repolensignore policy can exclude more paths, but cannot undo a .gitignore
exclusion or one of RepoLens' mandatory skips. Secret finding is deliberately
one-way: callers learn only a boolean; matched values are never reported.

This module does not execute, import, or send repository content anywhere.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from pathspec import GitIgnoreSpec

MAX_EXCLUSIONS = 200
MAX_IGNORE_BYTES = 128_000
MAX_IGNORE_PATTERNS = 2000
MAX_IGNORE_LINE = 1024

# High-confidence credential *shapes*, not provider validation. They are kept
# separate from literal assignment heuristics so even an unusual file name
# containing a recognizable token is excluded and can be safely reported.
_TOKEN_SHAPES = (
    r"(?<![A-Z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Z0-9])",
    r"\bgh[pousr]_[A-Za-z0-9]{30,255}\b",
    r"\bgithub_pat_[A-Za-z0-9_]{40,255}\b",
    r"\bglpat-[A-Za-z0-9_-]{20,255}\b",
    r"\bxox[baprsc]-[A-Za-z0-9-]{15,255}\b",
    r"\bAIza[A-Za-z0-9_-]{35}\b",
    r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,255}\b",
    r"\bsk-(?:(?:proj|svcacct)-)?[A-Za-z0-9_-]{24,255}\b",
    r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{8,2048}\.[A-Za-z0-9_-]{8,4096}\.[A-Za-z0-9_-]{16,2048}(?![A-Za-z0-9_-])",
)
_TOKENS = re.compile("|".join("(?:" + p + ")" for p in _TOKEN_SHAPES))
_KEY_HEADER = re.compile(
    r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY(?: BLOCK)?-----"
)
# Require explicit credential-like names, not generic "token" or "key" used
# throughout parsers and dictionaries. Prefixes like DB_PASSWORD also match.
_CREDENTIAL_KEY = (
    r"(?:[a-z][a-z0-9]*[_-])*"
    r"(?:api[_-]?key|api[_-]?token|access[_-]?token|refresh[_-]?token|auth[_-]?token|"
    r"session[_-]?token|client[_-]?secret|secret[_-]?key|private[_-]?key|jwt[_-]?secret|"
    r"aws[_-]?secret[_-]?access[_-]?key|access[_-]?key|password|passwd|passphrase)"
)
_QUOTED_ASSIGNMENT = re.compile(
    r"(?i)(?<![\w-])(?:[\"']?" + _CREDENTIAL_KEY + r"[\"']?)\s*"
    r"(?::[ \t]*[A-Za-z_][A-Za-z0-9_\[\]. |,]{0,80}[ \t]*=(?!=)|:|(?<![=!<>])=(?!=))\s*"
    r"(?P<quote>[\"'])(?P<value>[^\r\n]{1,512}?)(?P=quote)"
)
# Bare assignments intentionally limited to config-like files. This avoids
# treating source-code references/identifiers as plaintext credentials.
_BARE_ASSIGNMENT = re.compile(
    r"(?im)^[ \t]*(?:export[ \t]+)?[\"']?" + _CREDENTIAL_KEY + r"[\"']?[ \t]*(?::|=)[ \t]*"
    r"(?P<value>[A-Za-z0-9_./+!@%~^&*=-]{3,512})[ \t]*(?:\#.*)?\r?$"
)
_BEARER = re.compile(
    r"(?im)\bauthorization[\s\"']{0,3}:[\s\"']{0,4}bearer[ \t]+"
    r"(?P<value>[A-Za-z0-9._~+/-]{16,2048})"
)
_CREDENTIAL_URL = re.compile(
    r"(?i)\b(?:https?|postgres(?:ql)?(?:\+[a-z0-9_]+)?|mysql(?:\+[a-z0-9_]+)?|redis|rediss|mongodb(?:\+srv)?|amqps?|mssql|ssh)://"
    r"[^\s:/@\"'<>]{1,128}:(?P<value>[^\s/@\"'<>]{1,512})@"
)
_PLACEHOLDER = re.compile(
    r"(?i)^(?:"
    r"(?:<[^>]*>|\$\{[^}]*\}|\{\{[^}]*\}\}|\$[A-Za-z_][A-Za-z0-9_]*|\{[A-Za-z_][A-Za-z0-9_]*\})|"
    r"(?:your|insert|replace|enter|paste|example|sample)[_ -]+(?:api[_ -]?)?(?:key|token|password|secret|credential)s?(?:[_ -]here)?|"
    r"changeme|change[_ -]me|placeholder|redacted|dummy|example|replace[_ -]me|"
    r"\*{3,}|[xX]{4,}|\.\.\.|\[REDACTED\]"
    r")$"
)
_CONFIG_SUFFIXES = (".json", ".yaml", ".yml", ".ini", ".toml", ".txt", ".conf", ".cfg")


def _plausible_literal(value: str) -> bool:
    value = value.strip()
    if not value or len(value) < 3 or _PLACEHOLDER.fullmatch(value):
        return False
    # Common interpolation syntax is not the actual credential.
    if value.startswith(("$" + "{", "{{", "$(")):
        return False
    if value in ("null", "None", "undefined", "false", "true"):
        return False
    return True


def contains_secret(text: str, path: str = "") -> bool:
    """Return whether text appears to contain a recognized credential.

    No values, snippets, offsets or match objects are returned. This heuristic
    is conservative; obfuscated/custom credentials can still be missed.
    """
    if _TOKENS.search(text) or _KEY_HEADER.search(text):
        return True
    for pattern in (_QUOTED_ASSIGNMENT, _BEARER, _CREDENTIAL_URL):
        if any(_plausible_literal(m.group("value")) for m in pattern.finditer(text)):
            return True
    if path.lower().endswith(_CONFIG_SUFFIXES):
        if any(_plausible_literal(m.group("value")) for m in _BARE_ASSIGNMENT.finditer(text)):
            return True
    return False


# Source locations are displayed, copied and exported. Control characters,
# Unicode line separators and bidi overrides/marks can visually spoof a path.
_UNSAFE_PATH_CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]")


def has_unsafe_path_controls(path: str) -> bool:
    return bool(_UNSAFE_PATH_CONTROLS.search(path))


def safe_path_label(path: str) -> str:
    """Mask recognizable token-like names and remove control characters.

    This is not a generic filename anonymizer: ordinary relative names are
    shown so the user can understand what the scanner excluded.
    """
    clean = _UNSAFE_PATH_CONTROLS.sub("?", path)[:4096]
    # Also hide values embedded in obvious credential-labelled filenames.
    # Ordinary names (for example credentials.json) stay useful to the user.
    labelled = re.compile(r"(?i)(?:api[_-]?key|password|passwd|passphrase|token|secret|credential)[=_-][^./\s]{6,}")
    if contains_secret(clean) or labelled.search(clean):
        parts = clean.split("/")
        clean = "/".join("<redacted>" if contains_secret(part) or labelled.search(part) else part for part in parts)
        # A credential could conceivably span slash-separated components.
        if contains_secret(clean):
            clean = "<redacted path>"
    return clean or "<root>"


def init_report(report: dict[str, Any] | None) -> None:
    if report is not None:
        report.setdefault("excluded_count", 0)
        report.setdefault("excluded", [])
        report.setdefault("warnings", [])


def warn(report: dict[str, Any] | None, message: str) -> None:
    if report is None:
        return
    init_report(report)
    warnings = report["warnings"]
    if message not in warnings and len(warnings) < 20:
        warnings.append(message)


def exclude(report: dict[str, Any] | None, path: str, reason: str) -> None:
    if report is None:
        return
    init_report(report)
    report["excluded_count"] += 1
    if len(report["excluded"]) < MAX_EXCLUSIONS:
        report["excluded"].append({"path": safe_path_label(path), "reason": reason})
    else:
        warn(report, "Only the first 200 excluded entries are shown. Skipped directories count as one entry.")


def compile_ignore(text: str) -> GitIgnoreSpec:
    """Parse bounded Git-style ignore rules without executing commands.

    Fail closed when rules are malformed/too complex, rather than silently
    disregarding the user's requested exclusions.
    """
    lines = text.splitlines()
    active = [line for line in lines if line and not line.startswith("#")]
    if len(active) > MAX_IGNORE_PATTERNS:
        raise ValueError("Too many ignore rules.")
    if any(
        len(line) > MAX_IGNORE_LINE or line.count("*") > 16 or line.count("?") > 32
        or any(len(re.findall(r"\*+", segment)) > 4 for segment in line.split("/"))
        for line in active
    ):
        raise ValueError("An ignore rule exceeds the safety limits.")
    return GitIgnoreSpec.from_lines(lines)


@dataclass(frozen=True)
class IgnoreScope:
    directory: str
    git: GitIgnoreSpec | None
    repolens: GitIgnoreSpec | None


def ignored(scopes: tuple[IgnoreScope, ...], path: str, *, is_dir: bool = False) -> bool:
    """Apply nested scoped matching (last matching rule per policy wins)."""
    git_excluded = False
    repolens_excluded = False
    for scope in scopes:
        prefix = scope.directory + "/" if scope.directory else ""
        if prefix and not path.startswith(prefix):
            continue
        relative = path[len(prefix):]
        if not relative:
            continue
        candidate = relative + ("/" if is_dir else "")
        if scope.git is not None:
            decision = scope.git.check_file(candidate).include
            if decision is not None:
                git_excluded = decision
        if scope.repolens is not None:
            decision = scope.repolens.check_file(candidate).include
            if decision is not None:
                repolens_excluded = decision
    return git_excluded or repolens_excluded
