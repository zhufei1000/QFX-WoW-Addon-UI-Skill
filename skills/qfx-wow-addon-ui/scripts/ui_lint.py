#!/usr/bin/env python3
"""QFX addon UI linter.

Turns the written QFXUI rules into a gate that can run in one second:

  qfxwidgets-factory.md      no hand-drawn twin controls, no foreign option frameworks
  ui-visual-standards.md     no hardcoded sizes or colours, no per-control overrides
  ui-typesetting rules       no inline font sizes, no unlocalised user-visible text

Rules (see --list-rules):

  qfx/hardcoded-size        SetSize/SetWidth/SetHeight with literal numbers
  qfx/hardcoded-colour      SetColorTexture/SetVertexColor/SetTextColor with literal numbers
  qfx/inline-font           SetFont(path, <number>) instead of a theme font object
  qfx/backdrop              SetBackdrop on a QFXUI panel
  qfx/foreign-options-framework   AceGUI / AceConfigDialog / InterfaceOptions_AddCategory
  qfx/blizzard-template     CreateFrame(..., "<Blizzard options template>") in a panel
  i18n/unlocalized-text     SetText/SetFormattedText/SetTitle with an English literal
  i18n/hardcoded-cjk        SetText/... with hardcoded Chinese/Japanese/Korean text

Suppression: put `-- ui-lint: allow` on the finding's line or the line above it, or
`-- ui-lint: ignore-file` in the first few lines of the file.

Scope: `--scope panel` (default) lints settings/UI files only, because bars, HUD
frames and unit frames legitimately size themselves from user options. `--scope all`
lints every Lua file in the paths.

Usage:
    python ui_lint.py <addon-dir> [--scope all] [--stats] [--json]
    python ui_lint.py <file.lua> --rules qfx/hardcoded-size,i18n/unlocalized-text

Exit codes: 0 no findings at the failing severity, 1 findings, 2 usage/IO error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIR_PARTS = {
    "libs", "lib", "library", "libraries", "archive", "_backups", "_backup", "dist",
    "release", "node_modules", ".git", ".github", "tools", "wrapper", "screenshots",
    "tests", "test", "spec", "mocks",
}
PANEL_WORDS = ("config", "options", "settings", "option", "page", "panel", "editor", "dialog", "prefs", "preferences", "mainframe")

SIZE_CALL_RE = re.compile(
    r":(SetSize|SetWidth|SetHeight)\(\s*(-?\d+(?:\.\d+)?)\s*(?:,\s*(-?\d+(?:\.\d+)?))?"
)
COLOUR_CALL_RE = re.compile(r":(SetColorTexture|SetVertexColor|SetTextColor|SetBackdropColor)\(\s*(-?\d*\.?\d+)")
FONT_CALL_RE = re.compile(r":SetFont\(\s*[^,\n]+,\s*(\d+(?:\.\d+)?)\b")
BACKDROP_RE = re.compile(r":SetBackdrop\(")
FOREIGN_RE = re.compile(r"\b(AceGUI:|AceConfigDialog|InterfaceOptions_AddCategory|LibStub\(\s*[\"']AceGUI)")
TEMPLATE_RE = re.compile(
    r"CreateFrame\(\s*[^,\n]*,\s*[^,\n]*,\s*[^,\n]*,\s*[\"'](UIPanelButtonTemplate2?|UIPanelCloseButton|"
    r"InterfaceOptionsCheckButtonTemplate|InterfaceOptionsSliderTemplate|OptionsSliderTemplate|"
    r"UIDropDownMenuTemplate|UIDropDownMenuButtonTemplate)[\"']"
)
TEXT_CALL_RE = re.compile(
    r":(SetText|SetFormattedText|SetTitle|SetLabel)\(\s*\"((?:[^\"\\]|\\.)*)\""
)
ESCAPE_RE = re.compile(
    r"\|c[0-9a-fA-F]{8}|\|c[0-9a-fA-F]{0,7}|\|r|\|T[^|]*\|t|\|H[^|]*\|h|\|A[^|]*\|a|\|n"
)
CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")

TOKEN_BY_VALUE = {
    "32": "Theme.rowH", "38": "Theme.sliderRowH", "34": "Theme.wideButtonH",
    "28": "Theme.headerH", "24": "Theme.sectionBarH", "20": "Skin.controlH",
    "16": "Skin.checkbox (16px)", "22": "Skin.swatch (22px)", "18": "Skin.stepper (18px)",
    "44": "Skin.valueBox (44px)", "110": "Theme.trackWidth", "10": "Theme.pad",
    "12": "Theme.labelSize", "11": "Theme.sectionSize", "8": "Theme.labelGap",
}

RULE_META = {
    "qfx/hardcoded-size": ("warn", "literal pixel size in a QFXUI panel; use a Theme/Skin token"),
    "qfx/hardcoded-colour": ("error", "literal colour; read it from W.Skin instead"),
    "qfx/inline-font": ("error", "inline font size; use Theme.font + Theme label sizes"),
    "qfx/backdrop": ("warn", "SetBackdrop on a panel; use W:SkinFrame / W:Surface / W:Border"),
    "qfx/foreign-options-framework": ("error", "AceGUI / AceConfig / legacy options API mixed into QFX panels"),
    "qfx/blizzard-template": ("warn", "Blizzard options template inside a QFX panel"),
    "i18n/unlocalized-text": ("warn", "English literal shown to the user; route it through L[...]"),
    "i18n/hardcoded-cjk": ("warn", "hardcoded CJK text; move it into the locale table (zhCN/zhTW files)"),
}
SEVERITY_RANK = {"error": 0, "warn": 1, "info": 2}


@dataclass
class Finding:
    path: Path
    line: int
    rule: str
    message: str
    snippet: str
    severity: str = "warn"

    def as_dict(self):
        return {
            "file": str(self.path),
            "line": self.line,
            "rule": self.rule,
            "severity": self.severity,
            "message": self.message,
            "snippet": self.snippet,
        }


# --------------------------------------------------------------------------- #
# Lua masking: blank comments and string bodies, keep every offset and newline.
# --------------------------------------------------------------------------- #
def mask_lua(src: str) -> tuple[str, list[tuple[int, str]]]:
    out = list(src)
    strings: list[tuple[int, str]] = []
    i, n = 0, len(src)
    while i < n:
        ch = src[i]
        if ch == "-" and i + 1 < n and src[i + 1] == "-":
            long_open = re.match(r"--\[(=*)\[", src[i:])
            if long_open:
                close = "]" + long_open.group(1) + "]"
                end = src.find(close, i)
                end = n if end == -1 else end + len(close)
                for k in range(i, end):
                    if out[k] != "\n":
                        out[k] = " "
                i = end
                continue
            end = src.find("\n", i)
            end = n if end == -1 else end
            for k in range(i, end):
                out[k] = " "
            i = end
            continue
        if ch in "\"'":
            quote = ch
            j = i + 1
            while j < n:
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == quote:
                    break
                if src[j] == "\n":
                    break
                j += 1
            end = min(j + 1, n)
            strings.append((src.count("\n", 0, i) + 1, src[i + 1:j]))
            for k in range(i, end):
                if out[k] != "\n":
                    out[k] = " "
            i = end
            continue
        long_open = re.match(r"\[(=*)\[", src[i:])
        if long_open:
            close = "]" + long_open.group(1) + "]"
            end = src.find(close, i)
            end = n if end == -1 else end + len(close)
            strings.append((src.count("\n", 0, i) + 1, src[i:end]))
            for k in range(i, end):
                if out[k] != "\n":
                    out[k] = " "
            i = end
            continue
        i += 1
    return "".join(out), strings


def line_index(text: str):
    starts = [0]
    for m in re.finditer(r"\n", text):
        starts.append(m.end())

    def line_of(pos: int) -> int:
        lo, hi = 0, len(starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if starts[mid] <= pos:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1

    return line_of


def snippet_of(raw_lines: list[str], line: int, limit: int = 110) -> str:
    if 1 <= line <= len(raw_lines):
        text = raw_lines[line - 1].strip()
        return text if len(text) <= limit else text[: limit - 3] + "..."
    return ""


def allowed(raw_lines: list[str], line: int, rule: str) -> bool:
    """`-- ui-lint: allow [rule]` on the finding's line or the line above suppresses it."""
    for probe in (line, line - 1):
        if 1 <= probe <= len(raw_lines):
            text = raw_lines[probe - 1]
            if "ui-lint" not in text or "allow" not in text:
                continue
            marker = text[text.index("ui-lint"):]
            if "allow" not in marker:
                continue
            tail = marker.split("allow", 1)[1].split("--", 1)[0]
            words = tail.replace(",", " ").split()
            if not words or any(w in (rule, rule.split("/")[-1]) for w in words):
                return True
    return False


def is_panel_file(path: Path) -> bool:
    stem = path.stem.lower()
    if any(word in stem for word in PANEL_WORDS):
        return True
    return any(part.lower() == "ui" for part in path.parts[:-1])


def candidate_files(paths: list[Path]):
    seen = set()
    for root in paths:
        if root.is_file():
            yield root
            continue
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.lua")):
            if not path.is_file():
                continue
            if any(part.lower() in SKIP_DIR_PARTS for part in path.parts):
                continue
            if path.name.lower().startswith("qfxwidgets"):
                continue  # the factory defines the tokens themselves
            if re.search(r"(locale|localization|localisation)", path.stem, re.IGNORECASE):
                continue
            key = str(path.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            yield path


def lint_file(path: Path, scope: str, enabled: set[str]) -> list[Finding]:
    try:
        src = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []
    if "-- ui-lint: ignore-file" in src[:800]:
        return []

    masked, _strings = mask_lua(src)
    raw_lines = src.splitlines()
    masked_lines = masked.splitlines()
    line_of = line_index(masked)
    findings: list[Finding] = []
    panel = scope == "all" or is_panel_file(path)

    def add(pos: int, rule: str, detail: str) -> None:
        line = line_of(pos)
        if allowed(raw_lines, line, rule):
            return
        findings.append(Finding(path, line, rule, detail, snippet_of(raw_lines, line),
                                RULE_META[rule][0]))

    for m in SIZE_CALL_RE.finditer(masked):
        rule = "qfx/hardcoded-size"
        if rule not in enabled:
            continue
        value = m.group(2)
        second = m.group(3)
        hint = TOKEN_BY_VALUE.get(value) or (TOKEN_BY_VALUE.get(second) if second else None)
        detail = f"{m.group(1)}({value}{', ' + second if second else ''})"
        if hint:
            detail += f" -> {hint}"
        add(m.start(), rule, detail)

    for m in COLOUR_CALL_RE.finditer(masked):
        rule = "qfx/hardcoded-colour"
        if rule in enabled:
            add(m.start(), rule, f"{m.group(1)}({m.group(2)}, ...)")

    for m in FONT_CALL_RE.finditer(masked):
        rule = "qfx/inline-font"
        if rule in enabled:
            add(m.start(), rule, f"SetFont(..., {m.group(1)}) -> Theme.font + Theme.labelSize")

    if "qfx/backdrop" in enabled:
        for m in BACKDROP_RE.finditer(masked):
            add(m.start(), "qfx/backdrop", "SetBackdrop(...)")

    def code(pos: int, needle: str) -> bool:
        """True when the token is still present in the masked line (i.e. real code)."""
        line = line_of(pos)
        return line <= len(masked_lines) and needle in masked_lines[line - 1]

    if "qfx/foreign-options-framework" in enabled:
        for m in FOREIGN_RE.finditer(src):
            label = m.group(1).rstrip(":(").strip()
            token = "LibStub" if label.startswith("LibStub") else label
            if not code(m.start(), token):
                continue
            add(m.start(), "qfx/foreign-options-framework", label)

    if "qfx/blizzard-template" in enabled:
        for m in TEMPLATE_RE.finditer(src):
            if not code(m.start(), "CreateFrame"):
                continue
            add(m.start(), "qfx/blizzard-template", m.group(1))

    if panel and ("i18n/unlocalized-text" in enabled or "i18n/hardcoded-cjk" in enabled):
        # Strings are blanked in the mask, so scan the raw text and confirm the
        # call itself survives in the masked line (i.e. it is code, not a comment).
        for m in TEXT_CALL_RE.finditer(src):
            literal = m.group(2)
            line_no = src.count("\n", 0, m.start()) + 1
            if line_no <= len(masked_lines) and m.group(1) not in masked_lines[line_no - 1]:
                continue
            clean = ESCAPE_RE.sub("", literal)
            letters = re.sub(r"[^A-Za-z]", "", clean)
            cjk = CJK_RE.findall(clean)
            rule = None
            if len(cjk) >= 2 and "i18n/hardcoded-cjk" in enabled:
                rule = "i18n/hardcoded-cjk"
            elif len(letters) >= 3 and clean.strip().upper() != clean.strip() \
                    and "i18n/unlocalized-text" in enabled:
                rule = "i18n/unlocalized-text"
            if rule is None or allowed(raw_lines, line_no, rule):
                continue
            findings.append(Finding(
                path, line_no, rule, f'{m.group(1)}("{clean.strip()[:40]}")',
                snippet_of(raw_lines, line_no), RULE_META[rule][0]))

    findings.sort(key=lambda f: (f.line, f.rule))
    return findings


def main(argv=None) -> int:
    if not sys.stdout.isatty():
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                try:
                    stream.reconfigure(encoding="utf-8", errors="replace")
                except Exception:
                    pass
    ap = argparse.ArgumentParser(description="Lint QFX addon UI files against the QFXUI rules.")
    ap.add_argument("paths", nargs="*", default=["."], help="files or directories")
    ap.add_argument("--scope", choices=["panel", "all"], default="panel",
                    help="panel: settings/UI files only (default); all: every Lua file")
    ap.add_argument("--rules", help="comma separated rule ids to run (default: all)")
    ap.add_argument("--exclude", action="append", default=[], help="glob to skip, repeatable")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--stats", action="store_true", help="summary grouped by rule and file")
    ap.add_argument("--list-rules", action="store_true")
    ap.add_argument("--fail-on", choices=["error", "warn", "never"], default="error")
    ap.add_argument("--max-per-rule", type=int, default=40, help="cap printed findings per rule")
    args = ap.parse_args(argv)

    if args.list_rules:
        for rule, (severity, desc) in RULE_META.items():
            print(f"{rule:<32} {severity:<6} {desc}")
        return 0

    enabled = set(RULE_META) if not args.rules else {r.strip() for r in args.rules.split(",") if r.strip()}
    unknown = enabled - set(RULE_META)
    if unknown:
        print(f"error: unknown rule(s): {', '.join(sorted(unknown))}", file=sys.stderr)
        return 2

    roots = [Path(p) for p in args.paths]
    missing = [p for p in roots if not p.exists()]
    if missing:
        print(f"error: path not found: {missing[0]}", file=sys.stderr)
        return 2

    explicit = {str(p.resolve()).lower() for p in roots if p.is_file()}
    findings: list[Finding] = []
    scanned = 0
    for path in candidate_files(roots):
        if any(path.match(pattern) for pattern in args.exclude):
            continue
        is_explicit = str(path.resolve()).lower() in explicit
        if not is_explicit and args.scope == "panel" and not is_panel_file(path):
            continue
        scanned += 1
        findings.extend(lint_file(path, args.scope, enabled))

    by_rule: dict[str, int] = {}
    for f in findings:
        by_rule[f.rule] = by_rule.get(f.rule, 0) + 1

    if args.json:
        print(json.dumps({
            "roots": [str(p) for p in roots],
            "scope": args.scope,
            "files_scanned": scanned,
            "counts": by_rule,
            "findings": [f.as_dict() for f in findings],
        }, ensure_ascii=False, indent=2))
    else:
        current = None
        per_rule: dict[str, int] = {}
        for f in findings:
            per_rule[f.rule] = per_rule.get(f.rule, 0) + 1
            if per_rule[f.rule] > args.max_per_rule:
                continue
            if f.path != current:
                print(f"\n{f.path}")
                current = f.path
            print(f"  {f.line:>5}  {f.severity:<6} {f.rule:<30} {f.message}")
            if f.snippet:
                print(f"         | {f.snippet}")
        if args.stats:
            print("\nby rule")
            for rule, count in sorted(by_rule.items(), key=lambda kv: -kv[1]):
                print(f"  {rule:<32} {count:>4}")
        errors = sum(1 for f in findings if f.severity == "error")
        warns = sum(1 for f in findings if f.severity == "warn")
        print(f"\n{scanned} file(s) scanned, {len(findings)} finding(s) "
              f"({errors} error, {warns} warn), scope={args.scope}")

    if args.fail_on == "never":
        return 0
    threshold = 0 if args.fail_on == "error" else 1
    worst = min((SEVERITY_RANK[f.severity] for f in findings), default=99)
    return 0 if worst > threshold else 1


if __name__ == "__main__":
    raise SystemExit(main())
