# Rust engine core patch

The image build pins the upstream `2zvh/luraph` engine to
`7396bf4ad078b23a1b493f17f3a975af31165dab`, then runs `patch_engine.py`, which applies exact source-block replacements
only when every expected upstream snippet matches exactly. The patcher also
checks the upstream Git commit before modifying files. Any source drift aborts
the build instead of silently applying a partial patch.

## Changes in this patch

- **Conservative symbolic table reads.** A symbolic key can be emitted as an
  index into a reconstructed table literal only when the table is ephemeral,
  closed, non-JIT, non-state, not a prototype array, has not already been materialized into output, and
  contains only plain values with renderable keys. Once output has observed a
  table, later symbolic reads remain fail-closed rather than using a stale snapshot. Dump-backed arrays, lazy constants, open tables,
  object values and reference keys remain unsupported rather than being guessed.
- **Plain closure captures.** Scalar captures and supported computed
  expressions (`Bin`, `Un`, and `Index`) are copied into scratch registers
  when the closure is created. Direct register captures remain shared by
  reference. This avoids turning those supported plain closures into opaque
  functions simply because an outer value is not a direct register/global.

Rust unit tests exercise the eligibility boundary for symbolic table
materialization. Python tests also verify that the patcher refuses missing or
ambiguous source snippets. The Docker build runs the native Rust test suite.

## Four-sample regression gate

The original test inputs are not checked into this public repository. Keep them
in a local directory and run:

```sh
python3 sample_regression.py --samples-dir /path/to/sample-files
```

The runner expects `Muda.txt`, `Kaitunmax.txt`, `larpwaretrident.txt`,
and `MainScript.lua`. It runs the pinned engine with the same analysis options
used by the web app, parses each output using `luau-ast`, and fails on known
unresolved markers. It does **not** execute generated scripts. A passing parse
and marker scan is a useful regression gate, not a proof of behavioral
equivalence; that requires trusted expected outputs or independent behavior
tests.

## Not solved by this patch

This is not a complete VM-lifter rewrite. It does not add missing Luraph 15.2
support, symbolic writes into dump-backed tables, full VM opcode semantics,
recursive-prototype reconstruction, or a new irreducible-CFG strategy.
Production promotion must wait until the four sample gate is run against the
patched engine and each result is reviewed. In particular, a failure on the
v15.2 input is an honest unsupported-version result, not a pass.
