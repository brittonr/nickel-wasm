#!/usr/bin/env python3
"""Re-derive the standalone manifests for the nickel-wasm wasm-vendor branch.

Transforms upstream 1.17.0 manifests for core/, parser/, and vector/ into the
form the `wasm-vendor` branch commits and `onix-wasm/default.nix` expects:

  * `[package]` keeps only name, version, and edition; other metadata is
    dropped because the vendored subtree has no workspace to inherit from.
  * `links = "nix"` is commented out; it belongs to the nix-experimental FFI.
  * `default = []` and every other feature becomes a no-op stub `= []`, so
    manifests that reference a feature still resolve (wasm-repl requires
    `repl-wasm`) while no native dependency is pulled in.
  * every `workspace = true` dependency is inlined from the workspace root.
  * `optional = true` dependencies are dropped; their `dep:` references were
    only reachable through the feature stubs, which no longer name them.
  * workspace siblings become monorepo-relative paths (`{ path = "../parser" }`)
    with no version. `onix-wasm/default.nix` rewrites these to the vendor
    layout, so they must stay in monorepo form here.

Reads manifests with `git show` and writes them to the working tree.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tomllib

BASE = "nickel-upstream-1.17.0"
CRATES = ["core", "parser", "vector"]

DEP_SECTIONS = {
    "dependencies",
    "build-dependencies",
    "dev-dependencies",
    "target",
}

# `core/` keeps its dev-dependencies: they are wanted for local `cargo test`,
# and `onix-wasm/default.nix` strips the section before the wasm build.
# `parser/` and `vector/` drop theirs instead, because they depend on
# `nickel-lang-utils`, `insta`, and `arbitrary`, which the josh filter
# (`::core/ ::parser/ ::vector/`) does not sync into the vendored subtree.
# Leaving them in makes cargo fail to resolve the workspace before any build
# starts.
KEEP_DEV_DEPS = {"core"}


def git_show(rev: str, path: str) -> str:
    return subprocess.run(
        ["git", "show", f"{rev}:{path}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def sibling_path(entry) -> str | None:
    """Return the monorepo-relative path form for a workspace sibling dep."""
    if not isinstance(entry, dict):
        return None
    path = entry.get("path")
    if not isinstance(path, str) or not path.startswith("./"):
        return None
    return f"../{path[2:]}"


def render_value(name: str, entry) -> tuple[str | None, str | None]:
    """Render a dependency's replacement RHS.

    Returns (rhs, note). `rhs` is None when the dependency must be dropped.
    """
    sibling = sibling_path(entry)
    if sibling is not None:
        return f'{{ path = "{sibling}" }}', None

    if isinstance(entry, str):
        return f'"{entry}"', None

    if isinstance(entry, dict):
        if entry.get("optional") is True:
            return None, "optional"
        version = entry.get("version")
        if version is None:
            return None, "no-version"
        parts = [f'version = "{version}"']
        for key in ("features",):
            if key in entry:
                rendered = ", ".join(f'"{f}"' for f in entry[key])
                parts.append(f"{key} = [{rendered}]")
        return "{ " + ", ".join(parts) + " }", None

    return None, "unrecognised"


def transform(crate: str, workspace: dict) -> tuple[str, list[str]]:
    source = git_show(BASE, f"{crate}/Cargo.toml")
    data = tomllib.loads(source)
    ws_deps = workspace["workspace"]["dependencies"]
    ws_pkg = workspace["workspace"]["package"]

    out: list[str] = []
    notes: list[str] = []
    section = ""
    seen_links = False
    in_features = False

    header = re.compile(r"^\s*\[")
    inline_dep = re.compile(
        r"^(?P<indent>\s*)(?P<name>[A-Za-z0-9_-]+)\s*=\s*\{\s*workspace\s*=\s*true(?P<rest>[^}]*)\}\s*$"
    )
    dotted_dep = re.compile(
        r"^(?P<indent>\s*)(?P<name>[A-Za-z0-9_-]+)\.workspace\s*=\s*true\s*$"
    )
    feature_line = re.compile(r"^(?P<name>[A-Za-z0-9_-]+)\s*=")

    for raw in source.splitlines():
        line = raw

        if header.match(line):
            section = line.strip().strip("[]")
            in_features = section == "features"
            # Bench targets belong to test infrastructure that the vendored
            # subtree cannot satisfy: their dev-dependencies are not vendored
            # (`nickel-lang-utils`) and `onix-wasm/default.nix` strips
            # `[dev-dependencies]` at build time. The established transform
            # drops them, so match it.
            skip = section == "bench"
            if section == "dev-dependencies" and crate not in KEEP_DEV_DEPS:
                skip = True
                notes.append(f"{crate}: dropped [dev-dependencies]") 
            if not skip:
                out.append(line)
            continue

        if section == "bench":
            continue
        if section == "dev-dependencies" and crate not in KEEP_DEV_DEPS:
            continue

        if section == "package":
            stripped = line.strip()
            if stripped.startswith("#") or not stripped:
                continue
            key = stripped.split("=", 1)[0].strip()
            if key == "links":
                if not seen_links:
                    out.append('# links = "nix"  # stripped: only needed for nix-experimental FFI')
                    seen_links = True
                continue
            if key.startswith("edition"):
                out.append(f'edition = "{ws_pkg["edition"]}"')
                continue
            if key in ("name", "version"):
                out.append(line)
                continue
            # An SPDX licence declaration is not ordinary package metadata: it
            # states the terms the vendored copy ships under, so it survives the
            # transform even though provenance fields are dropped. It is a plain
            # string, so it needs no workspace to inherit from.
            if key in ("license", "license.workspace"):
                out.append(f'license = "{ws_pkg["license"]}"')
                notes.append(f"{crate}: restored license = {ws_pkg['license']}")
                continue
            notes.append(f"{crate}: dropped package metadata '{key}'")
            continue

        if in_features:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            match = feature_line.match(stripped)
            if not match:
                out.append(line)
                continue
            if not any(existing.startswith("default =") for existing in out):
                out.append("default = []")
                out.append(
                    "# Stub features — the workspace crates reference these but they pull in native"
                )
                out.append(
                    "# deps incompatible with wasm. Kept as no-ops so `cargo test` resolves."
                )
            name = match.group("name")
            if name == "default":
                continue
            out.append(f"{name} = []")
            continue

        if section in DEP_SECTIONS:
            if not line.strip() or line.strip().startswith("#"):
                out.append(line)
                continue

            name = None
            rest = ""
            indent = ""

            dotted = dotted_dep.match(line)
            inline = inline_dep.match(line)
            if dotted:
                name, indent = dotted.group("name"), dotted.group("indent")
            elif inline:
                name = inline.group("name")
                indent = inline.group("indent")
                rest = inline.group("rest").strip().rstrip(",").strip()
            else:
                plain = re.match(
                    r"^(?P<indent>\s*)(?P<name>[A-Za-z0-9_-]+)\s*=\s*(?P<val>.+)$", line
                )
                if plain and plain.group("name") in ws_deps:
                    name = plain.group("name")
                    indent = plain.group("indent")
                    val = plain.group("val").strip()
                    # Already concrete (e.g. a path-only sibling); leave it.
                    if val.startswith("{"):
                        out.append(line)
                        continue

            if name is None:
                out.append(line)
                continue

            entry = ws_deps.get(name)
            if entry is None:
                notes.append(f"{crate}: '{name}' not in [workspace.dependencies]; left as-is")
                out.append(line)
                continue

            # `optional = true` in the source manifest means the dependency was
            # only reachable through a feature that is now a no-op stub.
            if re.search(r"optional\s*=\s*true", rest):
                notes.append(f"{crate}: dropped optional dependency '{name}'")
                continue

            rhs, note = render_value(name, entry)
            if rhs is None:
                notes.append(f"{crate}: dropped {note} dependency '{name}'")
                continue

            # Preserve inline `features` the crate asked for beyond the workspace entry.
            inline_features = re.search(r"features\s*=\s*\[(?P<f>[^\]]*)\]", rest)
            if inline_features:
                rendered = inline_features.group("f").strip()
                if rhs.startswith("{"):
                    rhs = rhs[:-2] + f", features = [{rendered}] }}"
                else:
                    rhs = f"{{ version = {rhs}, features = [{rendered}] }}"
            out.append(f"{indent}{name} = {rhs}")
            continue

        out.append(line)

    return "\n".join(out).rstrip() + "\n", notes


def normalize(lines: list[str]) -> str:
    """Collapse blank-line runs and put exactly one blank line before each
    section header, so dropped lines and sections do not leave ragged gaps."""
    out: list[str] = []
    for line in lines:
        is_header = line.startswith("[")
        if is_header and out and out[-1] != "":
            out.append("")
        if line.strip() == "":
            if out and out[-1] == "":
                continue
            if not out:
                continue
        out.append(line)
    # A trailing blank line before a comment block that precedes a header is fine;
    # drop any trailing blanks at the very end.
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out) + "\n"


def main() -> int:
    workspace = tomllib.loads(git_show(BASE, "Cargo.toml"))
    all_notes: list[str] = []
    for crate in CRATES:
        text, notes = transform(crate, workspace)
        text = normalize(text.splitlines())
        with open(f"{crate}/Cargo.toml", "w") as handle:
            handle.write(text)
        all_notes.extend(notes)
        print(f"wrote {crate}/Cargo.toml ({len(text.splitlines())} lines)")

    print("\n--- notes ---")
    for note in all_notes:
        print(note)
    return 0


if __name__ == "__main__":
    sys.exit(main())
