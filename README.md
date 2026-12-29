# Sttar Deobfuscator

A mobile-friendly web interface for analyzing Lua/Luau files protected by Luraph. Upload a `.lua`, `.luau`, or `.txt` file, follow the job status and processing logs, then download the output as a `.txt` file.

## Render deployment

This repository uses Render's Docker runtime and builds the pinned Linux engine from `2zvh/luraph`.

- Upload size: 25 MB by default (configurable with `MAX_UPLOAD_MB`)
- Output size: 30 MB by default (configurable with `MAX_OUTPUT_MB`)
- Processing: background job and status polling; the browser does not need to keep one connection open throughout a long run
- Temporary input/output: disk-backed job folders; completed jobs expire after 15 minutes
- Memory guard: the Luau child process is capped at 320 MiB by default using `DEOB_LUAU_MEM_KB`
- Syntax validation: generated output is parsed with the patched `luau-ast` binary; the output is never executed by the validator
- Recovery validation: unresolved VM markers, closure placeholders, runtime stubs/errors, missing lift statistics, and nonzero control-flow fallback counts are reported as partial recovery
- Build checks: the Docker image runs the Python regression tests before creating the runtime user
- Health check: `/health`

## Version handling

The pinned native engine selects its built-in v14 or v15 model from the protected source. The web app labels that selection in the job status.

| Detected version | Handling |
|---|---|
| Luraph v14.7–v14.9 | Native v14 model |
| Luraph v15 / v15.0 / v15.1 | Native v15 model |
| Luraph v15.2 | Rejected: no verified Linux engine is available in this project |
| Headerless input | Native engine auto-detection |

Version detection does not guarantee full recovery. The native engine can still leave VM blocks or control-flow fallbacks unresolved. The web app will mark those outputs as partial rather than claiming that they are complete.

## Regression tests

Run locally:

```bash
python3 -m unittest discover -s tests -v
```

The tests cover version routing, native lift-summary parsing, control-flow fallback gating, unresolved VM/closure output markers, and fail-closed recovery status.

## Output watermark

Every generated file is normalized to begin with:

```lua
-- Deobfuscated by: @sttar.dev | Discord
```

## Engine limitations

This change strengthens version reporting and output verification; it does not silently rewrite missing VM code or claim to repair unsupported closure/control-flow semantics. The actual symbolic VM lifter is maintained in the pinned upstream Rust engine. A real lifting improvement requires a tested change to that engine's VM semantics and closure/control-flow reconstruction. Luraph v15.2 remains unsupported rather than being run through an experimental Windows-only backend.

## Attribution and usage

The underlying Rust deobfuscation engine and patched Luau runtime are built from the MIT-licensed `2zvh/luraph` repository. This repository contains the Sttar web interface and Render deployment wrapper; it is not affiliated with Roblox or Luraph.

Only analyze scripts you own or are authorized to inspect. Deobfuscated output is untrusted source code; review it before running it.
