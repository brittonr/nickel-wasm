# Agent Notes

## Build
- This repo is vendored nickel-lang-core. It doesn't build standalone easily -- it's consumed by `~/git/onix-core/wasm-plugins/` via `default.nix` which copies core/parser/vector into a vendor/ dir and fixes inter-crate paths.
- WASM plugins build with: `cd ~/git/onix-core && nix build .#wasm-plugins`
- WASM checks: `nix build .#checks.x86_64-linux.wasm-<testname>` (24+ checks in `flake-outputs/_wasm-checks.nix`)
- No cargo/rustup available directly -- all building goes through nix

## Architecture
- `nickel-plugin/src/lib.rs` is the WASM plugin: evalNickel, evalNickelFile, evalNickelFileWith, evalNickelWith
- `nix-wasm-rust/src/lib.rs` is the host ABI wrapper: Value type with FFI functions (get_type, get_string, make_attrset, etc.)
- `lib/wasm.nix` is the Nix-side shim that wraps builtins.wasm calls
- `NickelValue` (nickel-lang-core) is the runtime value type. Key constructors: `null()`, `bool_value_posless()`, `number_posless()`, `string_posless()`, `record_posless()`, `foreign_id_posless()`, `term_posless()`
- `Number` = `malachite::rational::Rational`. No `From<f64>` -- use `Number::try_from(f64).unwrap()`
- `RecordData::with_field_values(impl IntoIterator<Item = (LocIdent, NickelValue)>)` for building records
- `LocIdent::from(&str)` works for field names
- `eval_full_for_export_closure` takes a `Closure`, not `NickelValue` -- use `.into()`

## Gotchas
- Pre-commit hooks: deadnix catches unused Nix bindings, treefmt reformats. Run `git add -A && git commit` and let them fix things, then re-commit.
- WASM checks use `--store dummy://` which can't do store operations. Don't use `import path` in test expressions -- use raw `builtins.wasm { ... }` with interpolated store paths.
- `Term::Null` doesn't exist. Use `NickelValue::null()` instead.
