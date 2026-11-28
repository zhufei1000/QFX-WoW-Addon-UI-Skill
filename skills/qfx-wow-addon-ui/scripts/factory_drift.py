#!/usr/bin/env python3
"""QFXWidgets singleton drift detector.

The factory is embedded verbatim in every addon that needs it, and its singleton
guard is:

    if type(F) == "table" and (tonumber(F.VERSION) or 0) >= VERSION then
        ... install capabilities, return          -- reuse the loaded copy

Consequences this tool exists to expose:

  * A copy with a HIGHER VERSION always re-runs its body over the shared table
    (fields are redefined, leftovers from the lower copy survive).
  * Copies with an EQUAL VERSION are first-come-first-served: later files only
    add capability installers, they never redefine controls or skin. So among
    equal-version copies the earliest .toc load order defines the visuals.
  * Therefore VERSION alone is not a drift identity. Sizes, sha256, and the
    public method surface are.

Usage:
    python factory_drift.py --addons "<AddOns>"
    python factory_drift.py --addons "<AddOns>" --canonical "<QFXWidgets.lua>" --json

Exit codes: 0 clean, 1 drift or conflict found, 2 usage/IO error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

FACTORY_GLOB = "QFXWidgets*.lua"
SKIP_DIRS = {"archive", "_backups", "dist", "release", ".git", "node_modules", "_client_backup"}

RE_VERSION = re.compile(r"^\s*local\s+VERSION\s*=\s*(\d+)", re.MULTILINE)
RE_REVISION = re.compile(r"\b([A-Z][A-Z0-9_]*_REVISION)\s*=\s*(\d+)")
RE_FUNC_COLON = re.compile(r"function\s+[A-Za-z_][\w]*\s*[:.]\s*(\w+)\s*\(")
RE_FUNC_ASSIGN = re.compile(r"^\s*[A-Za-z_][\w.]*\.(\w+)\s*=\s*function\s*\(", re.MULTILINE)


@dataclass
class Copy:
    addon: str
    rel: str
    path: Path
    size: int = 0
    sha: str = ""
    version: int | None = None
    revisions: dict[str, int] = field(default_factory=dict)
    symbols: set[str] = field(default_factory=set)
    listed: bool | None = None
    toc: str | None = None

    @property
    def sha12(self) -> str:
        return self.sha[:12]

    @property
    def api8(self) -> str:
        payload = "\n".join(sorted(self.symbols)).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()[:8]


def iter_addon_lua(addons_dir: Path):
    for path in sorted(addons_dir.rglob(FACTORY_GLOB)):
        if any(part.lower() in SKIP_DIRS or part.startswith("_backup") for part in path.parts):
            continue
        if not path.is_file():
            continue
        stem = path.stem.lower()
        if "test" in stem or "spec" in stem or "mock" in stem:
            continue  # a test fixture is not a shipped copy
        rel_parts = path.relative_to(addons_dir).parts
        yield rel_parts[0], "/".join(rel_parts), path, addons_dir / rel_parts[0]


def find_toc(addon_dir: Path):
    return sorted(addon_dir.glob("*.toc"))


def toc_lists(toc_path: Path, inner_rel: str) -> bool:
    """True when a .toc line loads this file. inner_rel is the path inside the addon."""
    try:
        text = toc_path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return False
    needle = inner_rel.replace("/", "\\").lower()
    flat = inner_rel.replace("/", "").lower()
    for line in text.splitlines():
        probe = line.strip().lower()
        if not probe or probe.startswith("#"):
            continue
        normal = probe.replace("/", "\\").split("[")[0].strip()
        if normal == needle or normal.replace("\\", "") == flat:
            return True
    return False


def addon_dependencies(addon_dir: Path) -> set[str]:
    """Addons named in ## Dependencies / RequiredDeps / OptionalDeps load first."""
    deps: set[str] = set()
    for toc in find_toc(addon_dir):
        try:
            text = toc.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        for m in re.finditer(r"^\s*##\s*(?:Dependencies|RequiredDeps|OptionalDeps)\s*:?\s*(.+)$",
                             text, re.MULTILINE | re.IGNORECASE):
            for name in re.split(r"[,\s]+", m.group(1).strip()):
                if name and not name.startswith("#"):
                    deps.add(name.strip())
    return deps


def read_copy(addon: str, rel: str, path: Path, addon_root: Path | None = None) -> Copy:
    data = path.read_bytes()
    try:
        text = data.decode("utf-8", errors="replace")
    except Exception:  # pragma: no cover - decode with errors never raises
        text = ""
    copy = Copy(addon=addon, rel=rel, path=path, size=len(data), sha=hashlib.sha256(data).hexdigest())
    m = RE_VERSION.search(text)
    if m:
        copy.version = int(m.group(1))
    for name, value in RE_REVISION.findall(text):
        copy.revisions[name] = max(copy.revisions.get(name, 0), int(value))
    copy.symbols = set(RE_FUNC_COLON.findall(text)) | set(RE_FUNC_ASSIGN.findall(text))

    inner = rel.split("/", 1)[1] if "/" in rel else path.name
    roots = [path.parent]
    if addon_root is not None and addon_root != path.parent:
        roots.append(addon_root)
    for root in roots:
        tocs = find_toc(root)
        if not tocs:
            continue
        for toc in tocs:
            if toc_lists(toc, inner) or toc_lists(toc, path.name):
                copy.listed = True
                try:
                    copy.toc = str(toc.relative_to(addon_root)) if addon_root else toc.name
                except ValueError:
                    copy.toc = toc.name
                break
        if copy.listed:
            break
    if copy.listed is None:
        copy.listed = False
    return copy


def load_canonical(path: Path | None) -> Copy | None:
    if path is None or not path.is_file():
        return None
    return read_copy("(canonical)", path.name, path)


def analyse(addons_dir: Path, canonical_path: Path | None) -> dict:
    copies = [read_copy(a, r, p, root) for a, r, p, root in iter_addon_lua(addons_dir)]
    canonical = load_canonical(canonical_path)

    by_version: dict[int | None, set[str]] = {}
    for c in copies:
        by_version.setdefault(c.version, set()).add(c.sha)

    conflicts = []
    for version, shas in by_version.items():
        if len(shas) > 1:
            conflicts.append({"version": version, "distinct_files": len(shas),
                              "copies": [c.rel for c in copies if c.version == version]})

    rows = []
    for c in copies:
        missing: list[str] = []
        extra: list[str] = []
        if canonical is not None:
            missing = sorted(canonical.symbols - c.symbols)
            extra = sorted(c.symbols - canonical.symbols)
        rows.append({
            "addon": c.addon,
            "rel": c.rel,
            "size": c.size,
            "version": c.version,
            "sha12": c.sha12,
            "api8": c.api8,
            "revisions": c.revisions,
            "listed": c.listed,
            "toc": c.toc,
            "matches_canonical": (canonical is not None and c.sha == canonical.sha),
            "missing_vs_canonical": missing[:20],
            "missing_count": len(missing),
            "extra_vs_canonical": extra[:12],
            "extra_count": len(extra),
        })

    families: dict[str, dict] = {}
    for c in copies:
        entry = families.setdefault(c.api8, {"api8": c.api8, "copies": [], "sizes": set(), "shas": set()})
        entry["copies"].append({"addon": c.addon, "rel": c.rel, "size": c.size, "sha12": c.sha12})
        entry["sizes"].add(c.size)
        entry["shas"].add(c.sha)
    family_rows = []
    for entry in families.values():
        family_rows.append({
            "api8": entry["api8"],
            "copies": [c["rel"] for c in entry["copies"]],
            "sizes": sorted(entry["sizes"]),
            "byte_identical": len(entry["shas"]) == 1,
        })
    family_rows.sort(key=lambda f: -len(f["copies"]))

    stale_canonical = []
    if canonical is not None:
        for c in copies:
            extra = c.symbols - canonical.symbols
            missing = canonical.symbols - c.symbols
            if len(extra) >= 5 and len(missing) <= 2:
                stale_canonical.append({"rel": c.rel, "extra": len(extra),
                                        "size": c.size, "canonical_size": canonical.size})

    deps_by_addon = {c.addon: addon_dependencies(addons_dir / c.addon) for c in copies}
    loads_first = sorted({
        addon for addon, deps in deps_by_addon.items()
        if any(addon in other for other in deps_by_addon.values())
    })

    loaded = [c for c in copies if c.listed]
    winner = None
    if loaded:
        top = max((c.version or 0) for c in loaded)
        tied = sorted([c for c in loaded if (c.version or 0) == top], key=lambda c: c.addon.lower())
        winner = {
            "addon": tied[0].addon,
            "rel": tied[0].rel,
            "version": tied[0].version,
            "sha12": tied[0].sha12,
            "tied_copies": len(tied),
            "tie_is_risky": len({c.sha for c in tied}) > 1,
            "order_heuristic": "dependency order, then addon folder name",
        }

    verdicts = []
    if conflicts:
        verdicts.append(f"{len(conflicts)} VERSION conflict(s): equal version, different bytes -> visually first-come-first-served")
    drift = [r for r in rows if canonical is not None and not r["matches_canonical"]]
    if drift:
        verdicts.append(f"{len(drift)} copy(ies) differ from the canonical file")
    unlisted = [r for r in rows if r["listed"] is False]
    if unlisted:
        verdicts.append(f"{len(unlisted)} copy(ies) are not referenced by any .toc (dead weight, never loads)")

    if stale_canonical:
        extra = max(s["extra"] for s in stale_canonical)
        verdicts.append(
            f"canonical looks STALE: {len(stale_canonical)} shipped copy(ies) carry up to {extra} "
            f"symbols the canonical file does not have")
    if len(family_rows) > 1:
        verdicts.append(f"{len(family_rows)} distinct API families among {len(rows)} copy(ies)")

    return {
        "addons_dir": str(addons_dir),
        "canonical": None if canonical is None else {
            "path": str(canonical.path), "size": canonical.size, "version": canonical.version,
            "sha12": canonical.sha12, "api8": canonical.api8, "symbols": len(canonical.symbols),
        },
        "copies": rows,
        "families": family_rows,
        "stale_canonical": stale_canonical,
        "loads_first_hint": loads_first,
        "conflicts": conflicts,
        "winner": winner,
        "verdicts": verdicts,
        "ok": not conflicts and not drift and not stale_canonical,
    }


def print_report(report: dict) -> None:
    canon = report["canonical"]
    print(f"addons   : {report['addons_dir']}")
    if canon:
        print(f"canonical: {canon['path']}")
        print(f"           size={canon['size']} version={canon['version']} sha={canon['sha12']} "
              f"api={canon['api8']} symbols={canon['symbols']}")
    else:
        print("canonical: (not supplied - comparison limited to cross-copy grouping)")
    print()

    header = f"{'addon':<26} {'size':>8} {'ver':>4} {'sha':<13} {'api':<9} {'toc':<5} {'vs canonical':<34}"
    print(header)
    print("-" * len(header))
    for row in report["copies"]:
        listed = {True: "yes", False: "NO", None: "?"}[row["listed"]]
        if canon is None:
            vs = "-"
        elif row["matches_canonical"]:
            vs = "identical"
        else:
            parts = []
            if row["missing_count"]:
                parts.append(f"-{row['missing_count']} sym")
            if row["extra_count"]:
                parts.append(f"+{row['extra_count']} sym")
            vs = "drift" + (" (" + ", ".join(parts) + ")" if parts else "")
        print(f"{row['addon'][:26]:<26} {row['size']:>8} {str(row['version']):>4} "
              f"{row['sha12']:<13} {row['api8']:<9} {listed:<5} {vs:<34}")

    for row in report["copies"]:
        if row["missing_count"]:
            sample = ", ".join(row["missing_vs_canonical"][:8])
            more = "" if row["missing_count"] <= 8 else f", +{row['missing_count'] - 8} more"
            print(f"\n  {row['rel']}: missing vs canonical -> {sample}{more}")

    if report["conflicts"]:
        print("\nVERSION conflicts")
        for c in report["conflicts"]:
            print(f"  version {c['version']}: {c['distinct_files']} distinct files")
            for rel in c["copies"]:
                print(f"    - {rel}")

    if len(report.get("families", [])) > 1:
        print("\nAPI families (same method surface = same build)")
        for fam in report["families"]:
            ident = "identical bytes" if fam["byte_identical"] else f"sizes {fam['sizes']}"
            print(f"  api={fam['api8']}  {len(fam['copies'])} copy(ies), {ident}")
            for rel in fam["copies"]:
                print(f"    - {rel}")

    if report.get("stale_canonical"):
        print("\ncanonical staleness")
        for s in report["stale_canonical"]:
            print(f"  {s['rel']} ({s['size']} B) has {s['extra']} symbol(s) not in the canonical "
                  f"file ({s['canonical_size']} B)")

    if report.get("loads_first_hint"):
        print("\nload-order hint (addons named as another addon's dependency)")
        for addon in report["loads_first_hint"]:
            print(f"  {addon}")

    winner = report["winner"]
    if winner:
        print("\nsingleton winner (predicted)")
        print(f"  {winner['rel']}  version={winner['version']} sha={winner['sha12']}")
        print(f"  tie: {winner['tied_copies']} copy(ies); risky={winner['tie_is_risky']}")
        if winner["tie_is_risky"]:
            print("  equal VERSION, different bytes -> the earliest loaded copy defines controls and skin;")
            print("  later same-version copies only install capability hooks and their fixes never apply.")

    print("\nverdict")
    if report["verdicts"]:
        for v in report["verdicts"]:
            print(f"  ! {v}")
    else:
        print("  clean: every copy matches the canonical bytes")


def main(argv=None) -> int:
    if not sys.stdout.isatty():
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                try:
                    stream.reconfigure(encoding="utf-8", errors="replace")
                except Exception:
                    pass
    ap = argparse.ArgumentParser(description="Detect QFXWidgets singleton drift across an AddOns tree.")
    ap.add_argument("--addons", required=True, help="Interface/AddOns directory (or any tree of addon folders)")
    ap.add_argument("--canonical", help="the source-of-truth QFXWidgets.lua to compare against")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args(argv)

    addons_dir = Path(args.addons)
    if not addons_dir.is_dir():
        print(f"error: not a directory: {addons_dir}", file=sys.stderr)
        return 2
    canonical = Path(args.canonical) if args.canonical else None
    if canonical is not None and not canonical.is_file():
        print(f"error: canonical file not found: {canonical}", file=sys.stderr)
        return 2

    report = analyse(addons_dir, canonical)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_report(report)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
