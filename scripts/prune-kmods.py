#!/usr/bin/env python3
"""Prune unwanted =m kernel modules (and their orphaned firmware packages) after `make defconfig`.

Designed for CONFIG_ALL_KMODS=y builds on ZTE ZX279133 / ZX279132:
  1. Reads OpenWrt's resolved `.config` and `tmp/.packageinfo`.
  2. Builds a transitive dependency closure of all protected packages:
       - every built-in (`=y`) package
       - every device/target default (`CONFIG_DEFAULT_*=y`, `CONFIG_MODULE_DEFAULT_*=y`)
       - every package enabled in optional keep configs (e.g. `configs/optional-packages.config`)
       - every package matching `keep:<glob>` in `configs/kmod-exclusions.conf`
  3. Disables (`=m` -> `# CONFIG_PACKAGE_<pkg> is not set`) only non-protected `=m` kernel modules
     matching `submenu:<glob>` or `pkg:<glob>` rules.
  4. Also disables `=m` firmware packages that were depended on ONLY by pruned kmods (and not by
     any remaining active package), so a subsequent `make defconfig` drops unused large firmwares.
"""

from __future__ import annotations

import argparse
import fnmatch
import re
from collections import Counter, deque
from pathlib import Path

CONFIG_PKG_RE = re.compile(r"^CONFIG_PACKAGE_([^=]+)=([ym])$")
CONFIG_DEFAULT_RE = re.compile(r"^CONFIG_(?:MODULE_)?DEFAULT_([^=]+)=y$")
CONFIG_DEV_PKGS_RE = re.compile(r'^CONFIG_TARGET_DEVICE_PACKAGES_[^=]+="([^"]*)"$')
DEP_VERSION_RE = re.compile(r"(?:>=|<=|=|>|<).*$")


def parse_rules(rules_path: Path) -> tuple[list[str], list[str], list[str]]:
    keep_globs: list[str] = []
    submenu_globs: list[str] = []
    pkg_globs: list[str] = []

    for lineno, raw in enumerate(rules_path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if ":" not in line:
            raise ValueError(f"{rules_path}:{lineno}: invalid rule (expected kind:pattern): {line!r}")
        kind, pattern = line.split(":", 1)
        kind = kind.strip().lower()
        pattern = pattern.strip()
        if not pattern:
            raise ValueError(f"{rules_path}:{lineno}: empty pattern for {kind!r}")
        if kind == "keep":
            keep_globs.append(pattern.lower())
        elif kind == "submenu":
            submenu_globs.append(pattern.lower())
        elif kind == "pkg":
            pkg_globs.append(pattern.lower())
        else:
            raise ValueError(f"{rules_path}:{lineno}: unknown rule kind {kind!r}")

    return keep_globs, submenu_globs, pkg_globs


def extract_dep_names(depends_str: str) -> set[str]:
    """Extract candidate OpenWrt package names from a tmp/.packageinfo Depends field."""
    names: set[str] = set()
    for raw_tok in depends_str.split():
        tok = raw_tok.strip()
        if not tok:
            continue
        # Handle conditional dependencies like +FOO:bar or !(TARGET_x86):kmod-baz
        if ":" in tok:
            tok = tok.rsplit(":", 1)[1]
        # Strip leading +/- and optional parentheses
        tok = tok.lstrip("+-").strip("()")
        if not tok or tok.startswith("@") or tok.startswith("!"):
            continue
        # Strip version constraints if present
        tok = DEP_VERSION_RE.sub("", tok).strip()
        # Handle OR alternatives if any
        for part in tok.split("|"):
            part = part.lstrip("+-").strip()
            if part and not part.startswith("@") and not part.startswith("!"):
                names.add(part)
    return names


def parse_packageinfo(packageinfo_path: Path) -> tuple[dict[str, dict], dict[str, set[str]]]:
    """Parse tmp/.packageinfo into pkg_meta[name] and provides_map[virtual -> {real_pkgs}]."""
    pkg_meta: dict[str, dict] = {}
    provides_map: dict[str, set[str]] = {}

    current: dict | None = None

    def flush() -> None:
        nonlocal current
        if current and current.get("name"):
            name = current["name"]
            pkg_meta[name] = current
            for prov in current["provides"]:
                provides_map.setdefault(prov, set()).add(name)
        current = None

    for raw in packageinfo_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.rstrip("\r\n")
        if not line:
            flush()
            continue
        if line.startswith("Source-Makefile:"):
            flush()
            continue
        if line.startswith("Package:"):
            flush()
            current = {
                "name": line.split(":", 1)[1].strip(),
                "category": "",
                "submenu": "",
                "depends": set(),
                "provides": set(),
            }
        elif current is not None:
            if line.startswith("Category:"):
                current["category"] = line.split(":", 1)[1].strip()
            elif line.startswith("Submenu:"):
                current["submenu"] = line.split(":", 1)[1].strip()
            elif line.startswith("Depends:"):
                current["depends"].update(extract_dep_names(line.split(":", 1)[1].strip()))
            elif line.startswith("Provides:"):
                for prov in line.split(":", 1)[1].strip().split():
                    if prov:
                        current["provides"].add(prov)

    flush()
    return pkg_meta, provides_map


def parse_keep_config(path: Path) -> set[str]:
    pkgs: set[str] = set()
    if not path.is_file():
        return pkgs
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = CONFIG_PKG_RE.match(raw.strip())
        if m:
            pkgs.add(m.group(1))
    return pkgs


def transitive_deps(
    roots: set[str],
    pkg_meta: dict[str, dict],
    provides_map: dict[str, set[str]],
    enabled_set: set[str],
) -> set[str]:
    """Compute transitive dependency closure of `roots` restricted to enabled packages."""
    visited: set[str] = set()
    queue: deque[str] = deque()

    def enqueue(name: str) -> None:
        if name in visited:
            return
        visited.add(name)
        queue.append(name)

    for r in roots:
        enqueue(r)

    while queue:
        pkg = queue.popleft()
        meta = pkg_meta.get(pkg)
        if not meta:
            continue
        for dep in meta["depends"]:
            if dep in pkg_meta:
                enqueue(dep)
            for prov in provides_map.get(dep, ()):
                if prov in enabled_set:
                    enqueue(prov)
    return visited


def matches_any(value: str, globs: list[str]) -> str | None:
    low = value.lower()
    for pat in globs:
        if fnmatch.fnmatchcase(low, pat):
            return pat
    return None


def is_kmod(pkg: str, meta: dict | None) -> bool:
    if pkg.startswith("kmod-"):
        return True
    if meta and meta.get("category", "").lower() == "kernel modules":
        return True
    return False


def is_firmware(pkg: str, meta: dict | None) -> bool:
    if meta and meta.get("category", "").lower() == "firmware":
        return True
    low = pkg.lower()
    return low.endswith("-firmware") or "-firmware-" in low


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, help="Path to OpenWrt .config")
    ap.add_argument("--packageinfo", required=True, help="Path to tmp/.packageinfo")
    ap.add_argument("--rules", required=True, help="Path to configs/kmod-exclusions.conf")
    ap.add_argument(
        "--keep-config",
        action="append",
        default=[],
        help="Additional config file(s) whose enabled packages (=y/=m) are protected (repeatable)",
    )
    ap.add_argument("--report", default="", help="Optional path to write markdown summary")
    ap.add_argument("--dry-run", action="store_true", help="Do not modify .config")
    args = ap.parse_args()

    config_path = Path(args.config)
    packageinfo_path = Path(args.packageinfo)
    rules_path = Path(args.rules)

    keep_globs, submenu_globs, pkg_globs = parse_rules(rules_path)
    pkg_meta, provides_map = parse_packageinfo(packageinfo_path)

    lines = config_path.read_text(encoding="utf-8", errors="replace").splitlines()
    builtin_pkgs: set[str] = set()
    module_pkgs: set[str] = set()
    default_pkgs: set[str] = set()

    for line in lines:
        s = line.strip()
        m = CONFIG_PKG_RE.match(s)
        if m:
            pkg, state = m.group(1), m.group(2)
            if state == "y":
                builtin_pkgs.add(pkg)
            else:
                module_pkgs.add(pkg)
            continue
        dm = CONFIG_DEFAULT_RE.match(s)
        if dm:
            default_pkgs.add(dm.group(1))
            continue
        dpm = CONFIG_DEV_PKGS_RE.match(s)
        if dpm:
            for tok in dpm.group(1).split():
                if tok and not tok.startswith("-"):
                    default_pkgs.add(tok)

    enabled_pkgs = builtin_pkgs | module_pkgs

    extra_keep_pkgs: set[str] = set()
    for kc in args.keep_config:
        extra_keep_pkgs.update(parse_keep_config(Path(kc)))

    allowlisted_pkgs = {pkg for pkg in enabled_pkgs if matches_any(pkg, keep_globs)}
    protected_roots = builtin_pkgs | (default_pkgs & enabled_pkgs) | (extra_keep_pkgs & enabled_pkgs) | allowlisted_pkgs
    protected = transitive_deps(protected_roots, pkg_meta, provides_map, enabled_pkgs)

    pruned_kmods: dict[str, str] = {}
    total_m_kmods = 0
    for pkg in sorted(module_pkgs):
        meta = pkg_meta.get(pkg)
        if not is_kmod(pkg, meta):
            continue
        total_m_kmods += 1
        if pkg in protected:
            continue
        submenu = meta.get("submenu", "") if meta else ""
        sub_hit = matches_any(submenu, submenu_globs) if submenu else None
        if sub_hit:
            pruned_kmods[pkg] = f"submenu:{sub_hit}"
            continue
        pkg_hit = matches_any(pkg, pkg_globs)
        if pkg_hit:
            pruned_kmods[pkg] = f"pkg:{pkg_hit}"

    # Prune =m firmware packages that were ONLY depended on by pruned kmods
    # Exclude non-protected candidate firmware packages from the remaining roots so they
    # don't self-retain when no kept kmod or userland package depends on them.
    remaining_non_fw = {
        pkg
        for pkg in (enabled_pkgs - set(pruned_kmods.keys()))
        if pkg in protected or not is_firmware(pkg, pkg_meta.get(pkg))
    }
    used_by_remaining = transitive_deps(remaining_non_fw, pkg_meta, provides_map, enabled_pkgs)
    used_by_pruned = transitive_deps(set(pruned_kmods.keys()), pkg_meta, provides_map, enabled_pkgs)

    pruned_firmware: dict[str, str] = {}
    for pkg in sorted(module_pkgs):
        if pkg in pruned_kmods or pkg in protected:
            continue
        meta = pkg_meta.get(pkg)
        if not is_firmware(pkg, meta):
            continue
        if pkg in used_by_pruned and pkg not in used_by_remaining:
            pruned_firmware[pkg] = "orphaned-firmware"

    all_pruned = {**pruned_kmods, **pruned_firmware}

    new_lines: list[str] = []
    rewritten = 0
    for line in lines:
        m = CONFIG_PKG_RE.match(line.strip())
        if m and m.group(2) == "m" and m.group(1) in all_pruned:
            new_lines.append(f"# CONFIG_PACKAGE_{m.group(1)} is not set")
            rewritten += 1
        else:
            new_lines.append(line)

    if not args.dry_run:
        config_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    reason_counts = Counter(all_pruned.values())
    kept_m_kmods = total_m_kmods - len(pruned_kmods)
    print(
        f"=== prune-kmods: {total_m_kmods} =m kmods -> pruned {len(pruned_kmods)} kmods + "
        f"{len(pruned_firmware)} orphaned firmwares, kept {kept_m_kmods} =m kmods "
        f"(protected closure: {len(protected)}, rewritten: {rewritten}) ==="
    )
    for reason, count in reason_counts.most_common():
        print(f"  - {reason}: {count}")

    if args.report:
        report_lines = [
            f"- **=m kmods before pruning**: `{total_m_kmods}`",
            f"- **Pruned kmods**: `{len(pruned_kmods)}` (kept `{kept_m_kmods}`)",
            f"- **Pruned orphaned firmware packages**: `{len(pruned_firmware)}`",
        ]
        if reason_counts:
            top = ", ".join(f"`{r}` ({c})" for r, c in reason_counts.most_common(10))
            report_lines.append(f"- **Top pruning buckets**: {top}")
        Path(args.report).write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
