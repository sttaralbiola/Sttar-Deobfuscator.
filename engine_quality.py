from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_VERSION_RE = re.compile(r"\bLuraph\s+v(\d+(?:\.\d+)?)\b", re.IGNORECASE)
_LIFT_SUMMARY_RE = re.compile(
    r"\b(?P<functions>\d+)\s+functions?,\s*"
    r"(?P<unlifted>\d+)\s+unlifted blocks?,\s*"
    r"(?P<fallbacks>\d+)\s+unstructured jumps?\b",
    re.IGNORECASE,
)
_NEEDLES = {
    "lift_markers": b'error("devirt:',
    "runtime_stubs": b"local function luraph_runtime",
    "closure_stubs": b"--[[ closure ]]",
    "runtime_errors": b'error("Luraph runtime function',
}


def route_for_version(label: str) -> dict[str, Any]:
    """Expose the engine's actual built-in v14/v15 model selection."""
    match = _VERSION_RE.search(label or "")
    version = match.group(1) if match else None
    if version in {"14.7", "14.8", "14.9"}:
        return {
            "supported": True, "version": version, "profile": "native-v14",
            "engine": "Rust native v14 model", "reason": None,
        }
    if version in {"15", "15.0", "15.1"}:
        return {
            "supported": True, "version": version, "profile": "native-v15",
            "engine": "Rust native v15 model", "reason": None,
        }
    if version == "15.2":
        return {
            "supported": False, "version": version, "profile": None, "engine": None,
            "reason": (
                "Luraph v15.2 is not supported by the Linux engine installed on this service. "
                "The available v15.2 package is Windows-only and its Linux test produced "
                "partial output, so it is not safe to use as a full-recovery backend."
            ),
        }
    if version:
        return {
            "supported": False, "version": version, "profile": None, "engine": None,
            "reason": f"Luraph v{version} is not in this service's verified support range.",
        }
    return {
        "supported": None, "version": None, "profile": "native-auto",
        "engine": "Rust native auto-detection", "reason": None,
    }


def parse_lift_summary(line: str) -> dict[str, int] | None:
    """Parse the native engine's per-round function/CFG summary."""
    match = _LIFT_SUMMARY_RE.search(line or "")
    if not match:
        return None
    return {key: int(value) for key, value in match.groupdict().items()}


def match_unstructured_jumps(
    summaries: list[dict[str, int]], functions: int | None, unlifted: int | None
) -> int | None:
    """Match control-flow stats to the final output's function/error totals."""
    if functions is None or unlifted is None:
        return None
    matches = [
        item for item in summaries
        if item["functions"] == functions and item["unlifted"] == unlifted
    ]
    if not matches:
        return None
    return min(item["fallbacks"] for item in matches)


def scan_output(path: Path, chunk_size: int = 1024 * 1024) -> dict[str, int]:
    """Count unresolved VM/runtime placeholders without loading output into RAM."""
    totals = {name: 0 for name in _NEEDLES}
    tails = {name: b"" for name in _NEEDLES}
    with Path(path).open("rb") as source:
        while True:
            chunk = source.read(chunk_size)
            if not chunk:
                break
            for name, needle in _NEEDLES.items():
                combined = tails[name] + chunk
                totals[name] += combined.count(needle)
                tails[name] = combined[-(len(needle) - 1):]
    return totals


def is_partial_recovery(
    *,
    trace: bool,
    unlifted: int | None,
    unstructured_jumps: int | None,
    counts: dict[str, int],
    syntax_valid: bool,
) -> bool:
    """Fail closed: unknown control-flow metrics are not a complete result."""
    return bool(
        trace
        or unlifted is None
        or unlifted > 0
        or unstructured_jumps is None
        or unstructured_jumps > 0
        or counts.get("lift_markers", 0) > 0
        or counts.get("runtime_stubs", 0) > 0
        or counts.get("closure_stubs", 0) > 0
        or counts.get("runtime_errors", 0) > 0
        or not syntax_valid
    )


def recovery_message(
    *,
    trace: bool,
    unlifted: int | None,
    unstructured_jumps: int | None,
    counts: dict[str, int],
    syntax_valid: bool,
    syntax_error: str = "",
) -> str:
    if trace:
        return (
            "The engine produced a behaviour trace instead of a full VM lift. "
            "This is diagnostic output, not recovered source."
        )
    problems: list[str] = []
    if unlifted is None:
        problems.append("the engine did not report its unlifted-block count")
    elif unlifted:
        problems.append(f"{unlifted} VM block(s) remain unlifted")
    if unstructured_jumps is None:
        problems.append("control-flow fallback metrics are unavailable")
    elif unstructured_jumps:
        problems.append(f"{unstructured_jumps} unstructured control-flow jump(s) remain")
    if counts.get("lift_markers", 0):
        problems.append(f"{counts['lift_markers']} unresolved lift marker(s) remain")
    if counts.get("runtime_stubs", 0) or counts.get("closure_stubs", 0) or counts.get("runtime_errors", 0):
        problems.append(
            f"{counts.get('closure_stubs', 0)} unresolved closure stub(s), "
            f"{counts.get('runtime_stubs', 0)} runtime stub(s), and "
            f"{counts.get('runtime_errors', 0)} runtime error placeholder(s) remain"
        )
    if not syntax_valid:
        detail = f" ({syntax_error[:240]})" if syntax_error else ""
        problems.append(f"the output did not pass Luau syntax validation{detail}")
    if problems:
        return "Partial recovery: " + "; ".join(problems) + ". Missing code was not recovered."
    return (
        "The output passed syntax, VM-lift, closure-stub, and control-flow checks. "
        "Review unfamiliar code before running it."
    )
