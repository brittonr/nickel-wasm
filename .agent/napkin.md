# Napkin

## Corrections
| Date | Source | What Went Wrong | What To Do Instead |
|------|--------|----------------|-------------------|
| 2026-04-01 | self | Used Term::Null for null values | NickelValue::null() is the correct constructor |
| 2026-04-01 | self | Passed f64 directly to number_posless | Number::try_from(f64).unwrap() required |
| 2026-04-01 | self | Passed NickelValue to eval_full_for_export_closure | Needs .into() to convert to Closure |
| 2026-04-01 | self | Used import ${path} in wasm check tests | dummy:// store can't resolve imports; use raw builtins.wasm with interpolated paths |
| 2026-04-01 | self | First wrote flat ForeignId (all non-data = opaque) | Breaks existing nested-args and list-args tests; recursive approach needed for backward compat |
| 2026-04-01 | self | Used $${toString i} for string interpolation in '' strings | $$ doesn't escape interpolation in '' strings. Use string concatenation ("field_" + toString i) instead |
| 2026-04-01 | self | Used --store $TMPDIR/nix-store for derivation test | Local store doesn't work. Actual `derivation {}` values crash with dummy:// too (drvPath needs store). Use plain attrsets to simulate |

## Domain Notes
- nickel-wasm = vendored nickel-lang-core. The onix-core repo at ~/git/onix-core/wasm-plugins/ consumes it as a path dependency via vendor/ symlinks set up by default.nix
- nickel-plugin and nix-wasm-rust live in ~/git/onix-core/wasm-plugins/
- ForeignIdPayload is u64, ValueId in nix-wasm-rust is u32
- RecordData::with_field_values(impl IntoIterator<Item = (LocIdent, NickelValue)>) is the cleanest way to build records
- LocIdent::from(&str) and LocIdent::from(String) both work
- Term::App(AppData { head, arg }) for function application
- NickelValue::term_posless(Term::App(...)) wraps an application as a value
- The workspace builds with `cargo build --release --target wasm32-unknown-unknown` from wasm-plugins/

## Patterns That Work
- Recursive nix_to_nickel with ForeignId for functions/paths only -- backward-compatible with existing tests
- eval_nickel_apply_source: parse source, build Term::App(fn, args), eval -- clean separation from eval_with_cache
- Re-entrant WASM is safe: passing builtins.wasm result as arg to another wasm call works (the first call's result is materialized before the second call processes args)
- String concatenation ("field_" + toString i) instead of interpolation when building field names inside '' strings passed to mkWasmTest

## Patterns That Don't Work
- Flat ForeignId for all non-data (including attrsets/lists) -- breaks existing tests that destructure nested args in Nickel
- Using nix_to_nickel_source for any complex values -- panics on functions/paths, loses string context
