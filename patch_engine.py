#!/usr/bin/env python3
"""Apply the audited Rust lifter changes to one exact upstream revision.

This intentionally uses exact source-block replacements rather than a unified
diff. Any source drift or ambiguous match aborts the image build immediately.
"""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

PINNED_COMMIT = "7396bf4ad078b23a1b493f17f3a975af31165dab"


def replace_exact(source: str, old: str, new: str, label: str) -> str:
    """Replace one unique source block; fail closed on drift or ambiguity."""
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one source match, found {count}; "
            "the pinned upstream source may have changed"
        )
    return source.replace(old, new, 1)


def apply_tables(source: str) -> str:
    field_name = '''fn field_name(key: &Val) -> Option<Name> {
    match key {
        Val::Str(text) => Some(
            text.iter()
                .copied()
                .map(char::from)
                .collect::<String>()
                .into(),
        ),
        _ => None,
    }
}

impl Lifter<'_, '_> {'''
    with_helper = '''fn field_name(key: &Val) -> Option<Name> {
    match key {
        Val::Str(text) => Some(
            text.iter()
                .copied()
                .map(char::from)
                .collect::<String>()
                .into(),
        ),
        _ => None,
    }
}

/// A symbolic read can snapshot only a simple table that has not already
/// been emitted into Luau. Once emitted, its runtime identity may be observed
/// by a call or a later write, so subsequent reads must not use stale values.
fn can_inline_symbolic_lookup(
    table: &Table,
    is_state: bool,
    is_array: bool,
    has_been_emitted: bool,
) -> bool {
    !is_state
        && !is_array
        && !has_been_emitted
        && table.tid.is_none()
        && table.jit.is_none()
        && !table.is_open()
        && table
            .entries()
            .iter()
            .all(|(key, value)| key.val().is_some() && value.is_plain())
}

impl Lifter<'_, '_> {'''
    source = replace_exact(source, field_name, with_helper, "tables.rs helper insertion")

    old_read = '''                None => {
                    return unsupported(format!(
                        "symbolic index into a concrete VM table (key {})",
                        expr_text(expr)
                    ));
                }'''
    new_read = '''                None => {
                    if can_inline_symbolic_lookup(
                        table,
                        is_state,
                        self.arrays.contains(&table.id),
                        self.emitted_tables.contains(&table.id),
                    ) {
                        self.emitted_tables.insert(table.id);
                        let items = table
                            .entries()
                            .into_iter()
                            .map(|(key, value)| (key.val().map(constant), constant(value)))
                            .collect();
                        let object = Rc::new(Expr::NewTable(items));
                        return Ok(Val::expr(Expr::Index(object, Rc::clone(expr))));
                    }
                    return unsupported(format!(
                        "symbolic index into a concrete VM table (key {})",
                        expr_text(expr)
                    ));
                }'''
    source = replace_exact(source, old_read, new_read, "tables.rs symbolic read")
    rust_tests = '''

#[cfg(test)]
mod symbolic_lookup_tests {
    use super::*;

    #[test]
    fn symbolic_lookup_only_snapshots_plain_ephemeral_tables() {
        let table = Table::empty();
        table.set(text_key("answer"), Val::Num(42.0));
        assert!(can_inline_symbolic_lookup(&table, false, false, false));
        assert!(!can_inline_symbolic_lookup(&table, true, false, false));
        assert!(!can_inline_symbolic_lookup(&table, false, true, false));
        assert!(!can_inline_symbolic_lookup(&table, false, false, true));

        let dump_table = Table::new(Some(7), None);
        dump_table.set(text_key("answer"), Val::Num(42.0));
        assert!(!can_inline_symbolic_lookup(
            &dump_table, false, false, false
        ));

        let nested = Table::empty();
        let table_with_object = Table::empty();
        table_with_object.set(text_key("nested"), Val::Table(nested));
        assert!(!can_inline_symbolic_lookup(
            &table_with_object, false, false, false
        ));

        let ref_key_table = Table::empty();
        ref_key_table.set(Key::Ref(123), Val::Num(1.0));
        assert!(!can_inline_symbolic_lookup(
            &ref_key_table, false, false, false
        ));
    }
}
'''
    if "mod symbolic_lookup_tests" not in source:
        source = source.rstrip() + rust_tests
    return source


def apply_lifter(source: str) -> str:
    source = replace_exact(
        source,
        "    unfolding: HashSet<u32>,\n",
        "    unfolding: HashSet<u32>,\n"
        "    /// Tables already materialized into output; do not snapshot them again.\n"
        "    pub(super) emitted_tables: HashSet<u32>,\n",
        "lifter.rs emitted-table field",
    )
    source = replace_exact(
        source,
        "            unfolding: HashSet::new(),\n",
        "            unfolding: HashSet::new(),\n"
        "            emitted_tables: HashSet::new(),\n",
        "lifter.rs emitted-table initialization",
    )
    source = replace_exact(
        source,
        "            Val::Table(table) => {\n"
        "                if table.id == self.proto.id {\n",
        "            Val::Table(table) => {\n"
        "                self.emitted_tables.insert(table.id);\n"
        "                if table.id == self.proto.id {\n",
        "lifter.rs mark materialized table",
    )
    source = replace_exact(
        source,
        "        let text = &self.model.source.text;\n",
        "        let source_file = Rc::clone(&self.model.source);\n"
        "        let text = &source_file.text;\n",
        "lifter.rs keep source alive while assigning captures",
    )
    source = replace_exact(
        source,
        "        let mut upvalues = Vec::new();\n"
        "        let mut parts = Vec::new();\n"
        "        for (decl, at, field) in uses {\n",
        "        let mut upvalues = Vec::new();\n"
        "        let mut parts = Vec::new();\n"
        "        let mut snapshots: Vec<(i64, E)> = Vec::new();\n"
        "        for (decl, at, field) in uses {\n",
        "lifter.rs closure snapshot storage",
    )
    source = replace_exact(
        source,
        "                    Expr::Global(name) => super::value::Part::Global(Rc::clone(name)),\n"
        "                    _ => return None,\n",
        "                    Expr::Global(name) => super::value::Part::Global(Rc::clone(name)),\n"
        "                    Expr::Bin(..) | Expr::Un(..) | Expr::Index(..) => {\n"
        "                        let snapshot = Rc::clone(expr);\n"
        "                        let register = self.new_scratch();\n"
        "                        snapshots.push((register, snapshot));\n"
        "                        upvalues.push(Val::Expr(reg(register)));\n"
        "                        super::value::Part::Reg(register)\n"
        "                    }\n"
        "                    _ => return None,\n",
        "lifter.rs computed capture support",
    )
    source = replace_exact(
        source,
        "                Val::Builtin(name) if field.is_some() => {\n"
        "                    super::value::Part::Global(Rc::clone(name))\n"
        "                }\n"
        "                _ => return None,\n",
        "                Val::Builtin(name) if field.is_some() => {\n"
        "                    super::value::Part::Global(Rc::clone(name))\n"
        "                }\n"
        "                Val::Nil | Val::Bool(_) | Val::Num(_) | Val::Str(_) => {\n"
        "                    let snapshot = constant(value.clone());\n"
        "                    let register = self.new_scratch();\n"
        "                    snapshots.push((register, snapshot));\n"
        "                    upvalues.push(Val::Expr(reg(register)));\n"
        "                    super::value::Part::Reg(register)\n"
        "                }\n"
        "                _ => return None,\n",
        "lifter.rs scalar capture support",
    )
    source = replace_exact(
        source,
        "        let source = super::value::Source {\n",
        "        // Keep register captures shared; computed/scalar values are copied at\n"
        "        // closure creation and then referenced through their scratch register.\n"
        "        for (register, value) in snapshots {\n"
        "            self.captured.insert(register);\n"
        "            self.assign(reg(register), value);\n"
        "        }\n"
        "        let source = super::value::Source {\n",
        "lifter.rs emit closure snapshots",
    )
    return source


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine-root", type=Path, required=True)
    parser.add_argument("--expected-commit", default=PINNED_COMMIT)
    args = parser.parse_args()

    root = args.engine_root.resolve()
    try:
        actual = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"cannot verify upstream engine revision: {exc}") from exc

    if actual != args.expected_commit or actual != PINNED_COMMIT:
        raise SystemExit(
            f"wrong upstream engine revision: expected {PINNED_COMMIT}, got {actual}"
        )

    targets = {
        root / "src/native/src/devirt/tables.rs": apply_tables,
        root / "src/native/src/devirt/lifter.rs": apply_lifter,
    }
    for path, transform in targets.items():
        original = path.read_text(encoding="utf-8")
        patched = transform(original)
        if patched == original:
            raise SystemExit(f"no changes applied to {path}")
        path.write_text(patched, encoding="utf-8")
        print(f"patched {path.relative_to(root)}")

    print(f"Rust lifter patch applied to pinned commit {actual}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
