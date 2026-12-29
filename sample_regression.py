#!/usr/bin/env python3
"""Run the four pinned Luraph regression inputs without executing the output.

A PASS here means: the engine exited cleanly, output exists, Luau parses, and
none of the known unresolved-lifter markers remain. It is not a proof of
behavioral equivalence; that requires a trusted plaintext reference.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

SAMPLES = {
    "Muda.txt": "15.1",
    "Kaitunmax.txt": "15.2",
    "larpwaretrident.txt": "14.7",
    "MainScript.lua": "14.9",
}

MARKERS = (
    ("devirtualizer error", re.compile(r'error\s*\(\s*["\']devirt:', re.I)),
    ("runtime stub", re.compile(r"\blocal\s+function\s+luraph_runtime\b", re.I)),
    ("closure placeholder", re.compile(r"--\[\[\s*closure\s*\]\]", re.I)),
    ("recursive-proto placeholder", re.compile(r"--\[\[\s*recursive proto\s*\]\]", re.I)),
    ("unresolved constant", re.compile(r"--\[\[\s*constant not decoded\s*\]\]", re.I)),
    ("unresolved table", re.compile(r"--\[\[\s*read through an unresolved table\s*\]\]", re.I)),
    ("unstructured control flow", re.compile(r"unstructured jump", re.I)),
)


def find_unresolved_markers(source: str) -> list[str]:
    """Return the names of known incomplete-recovery markers in generated code."""
    return [name for name, pattern in MARKERS if pattern.search(source)]


def run_case(
    filename: str,
    version: str,
    samples_dir: Path,
    output_dir: Path,
    engine: str,
    luau_ast: str,
    timeout: int,
) -> tuple[bool, str]:
    source = samples_dir / filename
    output = output_dir / f"{Path(filename).stem}.deob.luau"
    log_path = output_dir / f"{Path(filename).stem}.engine.log"

    if not source.is_file():
        return False, f"missing input: {source}"

    command = [
        engine, str(source), "-o", str(output), "--json", "--verbose",
        "--timeout", str(min(timeout, 300)), "--budget", "120", "--max-runs", "12",
    ]
    try:
        process = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=timeout + 90,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        log_path.write_text(str(exc.stdout or "") + "\n[regression harness] timed out\n", encoding="utf-8")
        return False, f"engine timed out (Luraph {version})"
    except OSError as exc:
        return False, f"could not start engine: {exc}"

    log_path.write_text(process.stdout or "", encoding="utf-8")
    if process.returncode != 0:
        return False, f"engine exit code {process.returncode} (Luraph {version}); see {log_path}"
    if not output.is_file() or output.stat().st_size == 0:
        return False, f"engine produced no output (Luraph {version}); see {log_path}"

    try:
        parsed = subprocess.run(
            [luau_ast, str(output)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"Luau parser failed to run: {exc}"

    if parsed.returncode != 0:
        detail = (parsed.stderr or "").strip().replace("\n", " ")[:300]
        return False, f"Luau syntax failure: {detail or parsed.returncode}"

    generated = output.read_text(encoding="utf-8", errors="replace")
    markers = find_unresolved_markers(generated)
    if markers:
        return False, "unresolved output markers: " + ", ".join(markers)

    return True, f"clean parse, {output.stat().st_size} bytes (Luraph {version})"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("sample-regression-output"))
    parser.add_argument("--engine", default=os.environ.get("DEOB_BIN", "/opt/luraph/src/native/target/release/luraph-deob"))
    parser.add_argument("--luau-ast", default=os.environ.get("LUAU_AST_BIN", "/opt/luraph/src/bin/linux-x86_64/luau-ast"))
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()

    if args.timeout < 30:
        parser.error("--timeout must be at least 30 seconds")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    failed = False
    for filename, version in SAMPLES.items():
        passed, detail = run_case(
            filename, version, args.samples_dir, args.output_dir,
            args.engine, args.luau_ast, args.timeout,
        )
        print(f"{'PASS' if passed else 'FAIL'}  {filename:22} {detail}")
        failed |= not passed

    if failed:
        print("Regression gate failed. Do not promote this engine build to production.", file=sys.stderr)
        return 1
    print("All four samples passed the syntax/known-marker gate. Behavioral equivalence is not established.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
