#!/usr/bin/env python3
"""CAD Guardian AutoLISP (.lsp) & AutoCAD Script (.scr) Static Linter + GBK Transcoder.

Catches empirically fatal AI CAD scripting bugs BEFORE execution:
- Unbalanced parentheses or unterminated string literals
- `(while (> (getvar "CMDACTIVE") 0) ...)` infinite loop inside accoreconsole `/s` (bit 4 always set!)
- Raw `(assoc 10 ...)` bbox/coordinate filtering without `(trans ... 0)` / `vla-GetBoundingBox` (OCS 210 loss!)
- `(command ...)` calls inside COM/cad-mcp targeted LISP (3-min STA COMExecutor deadlock!)
- `_.COPY` without setting `COPYMODE = 1`
- `vla-SaveAs` hijacking live ActiveDocument
- `.scr` lines > 180 chars (line-buffer truncation causing `((((((((_>` hang)
- Non-ASCII / Chinese paths or raw `\` backslashes in `.scr`
- Invalid `SAVEAS` + `DWG` prompt-desync token or `DXFIN`
- Missing `_.SECURELOAD 0` / `_.FILEDIA 0` in `.scr`
- Non-GBK characters (e.g. 4-byte GB18030 `²` U+00B2 -> `?00?5`, `☑`, `✕`, `━━`) + `--fix-gbk` auto-sanitizer
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


GBK_SANITIZE_MAP = {
    "m²": "㎡",
    "²": "2",
    "m³": "m3",
    "³": "3",
    "≥": ">=",
    "≤": "<=",
    "✕": "×",
    "☑": "[OK]",
    "✓": "[OK]",
    "•": "·",
    "—": "-",
    "–": "-",
    "━": "-",
    "█": "#",
    "▭": "[]",
}


def strip_lisp_comments(line: str) -> str:
    in_str = False
    escaped = False
    out: List[str] = []
    for ch in line:
        if escaped:
            out.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_str:
            out.append(ch)
            escaped = True
            continue
        if ch == '"':
            in_str = not in_str
            out.append(ch)
            continue
        if ch == ";" and not in_str:
            break
        out.append(ch)
    return "".join(out)


def check_parens_and_strings(text: str) -> Tuple[List[str], int]:
    errors: List[str] = []
    depth = 0
    in_str = False
    escaped = False
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        for ch in raw_line:
            if escaped:
                escaped = False
                continue
            if ch == "\\" and in_str:
                escaped = True
                continue
            if ch == '"':
                in_str = not in_str
                continue
            if not in_str:
                if ch == ";":
                    break
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth < 0:
                        errors.append(f"L{lineno}: Extra closing parenthesis ')' (depth < 0)")
                        depth = 0
        if in_str:
            errors.append(f"L{lineno}: Unterminated string literal")
            in_str = False
    if depth != 0:
        errors.append(f"EOF: Unbalanced parentheses — {depth} unclosed '('")
    return errors, depth


def find_non_gbk_chars(text: str) -> List[Dict[str, Any]]:
    bad: List[Dict[str, Any]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for col, ch in enumerate(line, 1):
            try:
                ch.encode("gbk", errors="strict")
            except UnicodeEncodeError:
                bad.append({"line": lineno, "col": col, "char": ch, "codepoint": f"U+{ord(ch):04X}"})
                if len(bad) >= 25:
                    return bad
    return bad


def sanitize_for_gbk(text: str) -> str:
    res = text
    for src, dst in GBK_SANITIZE_MAP.items():
        res = res.replace(src, dst)
    # Replace any remaining non-GBK characters safely
    cleaned: List[str] = []
    for ch in res:
        try:
            ch.encode("gbk", errors="strict")
            cleaned.append(ch)
        except UnicodeEncodeError:
            cleaned.append("?")
    return "".join(cleaned)


def lint_content(
    text: str,
    file_kind: str,
    mode: str = "auto",
    max_scr_line: int = 180,
) -> Dict[str, Any]:
    errors: List[str] = []
    warnings: List[str] = []

    is_scr = file_kind == "scr"
    effective_mode = mode
    if effective_mode == "auto":
        effective_mode = "accore" if is_scr else "general"

    # 1. Parentheses & string balance
    paren_errs, _ = check_parens_and_strings(text)
    errors.extend(paren_errs)

    # 2. Strict GBK encodability
    non_gbk = find_non_gbk_chars(text)
    if non_gbk:
        sample = ", ".join(f"L{b['line']}:{b['char']}({b['codepoint']})" for b in non_gbk[:8])
        errors.append(
            f"NON-GBK CHARACTERS ({len(non_gbk)} found; causes '?00?5' in Chinese AutoCAD CP936): {sample}. "
            "Run with --fix-gbk or replace with GBK-safe glyphs."
        )

    # 3. Line-by-line semantic checks
    code_lines = [strip_lisp_comments(l) for l in text.splitlines()]
    full_code = "\n".join(code_lines)
    full_code_low = full_code.lower()

    # 3a. Fatal CMDACTIVE > 0 infinite loop in accoreconsole / scripts
    if re.search(r"\(\s*while\s+\(\s*>\s*\(\s*getvar\s+\"cmdactive\"\s*\)\s*0\s*\)", full_code_low):
        errors.append(
            'FATAL INFINITE LOOP: `(while (> (getvar "CMDACTIVE") 0) ...)` hangs forever inside accoreconsole /s '
            '(CMDACTIVE bit 4 = Script Active is always set!). Use `(while (= 1 (logand (getvar "CMDACTIVE") 1)) ...)`.'
        )

    # 3b. Raw (assoc 10 ...) bbox filtering without OCS->WCS transform
    has_assoc10 = bool(re.search(r"\(\s*assoc\s+10\b", full_code_low))
    has_trans_or_vla_bb = bool(
        re.search(r"\(\s*trans\b|vla-getboundingbox", full_code_low)
    )
    if has_assoc10 and not has_trans_or_vla_bb:
        warnings.append(
            "OCS 210 RISK: Uses `(assoc 10 ...)` without `(trans pt ent 0)` or `vla-GetBoundingBox`. "
            "Mirrored entities (`210=(0 0 -1)`) have inverted OCS X (`WCS_X = -OCS_X`) and will silently vanish if bbox-filtered! "
            "Prefer native `(ssget \"_W\" ...)` or wrap points with `(trans pt ent 0)`."
        )

    # 3c. COPY without COPYMODE=1
    if re.search(r"\"_?\.?copy\"", full_code_low) and not re.search(r"setvar\s+\"copymode\"\s+1", full_code_low):
        warnings.append(
            'COPYMODE RISK: Invokes `_.COPY` without `(setvar "COPYMODE" 1)`. Default COPYMODE=0 leaves COPY active and can hang scripts.'
        )

    # 3d. (command ...) inside COM / cad-mcp targeted LISP
    cmd_matches = re.findall(r"\(\s*command(?:-s)?\b", full_code_low)
    if cmd_matches:
        if effective_mode == "com":
            errors.append(
                f"COM DEADLOCK RISK: Found {len(cmd_matches)} `(command ...)` call(s) in COM/cad-mcp mode! "
                "Interactive command prompts wedge AutoCAD and kill single-threaded cad-mcp STA COMExecutor. Use pure VLA + entmakex."
            )
        else:
            if re.search(r"\"_?\.-?style\"|\"_?\.layer\"", full_code_low):
                warnings.append(
                    "Interactive `(command \"_.-STYLE\" / \"_.LAYER\")` detected — localized prompt sequences vary by AutoCAD version; prefer pure VLA (`vla-SetFont`, `vla-Add`)."
                )

    # 3e. vla-SaveAs active-document hijack warning
    if "vla-saveas" in full_code_low and ".dxf" in full_code_low:
        warnings.append(
            "ACTIVE-DOC HIJACK RISK: `vla-SaveAs` to `.dxf` switches AutoCAD's ActiveDocument to the scratch DXF! "
            "Copy the DWG to scratch and run headless `_.DXFOUT` instead."
        )

    # 4. .scr-specific checks
    if is_scr:
        lines = text.splitlines()
        long_lines = [(i + 1, len(l)) for i, l in enumerate(lines) if len(l) > max_scr_line]
        if long_lines:
            sample = ", ".join(f"L{ln}({sz} chars)" for ln, sz in long_lines[:6])
            errors.append(
                f"SCR LINE TRUNCATION RISK: {len(long_lines)} line(s) exceed {max_scr_line} chars ({sample}). "
                "AutoCAD .scr reader truncates long lines and hangs on unclosed parens!"
            )

        # Non-ASCII paths or raw backslashes in paths
        for idx, line in enumerate(lines, 1):
            if re.search(r"[A-Za-z]:\\", line):
                errors.append(
                    f"L{idx}: Raw Windows backslash path detected in .scr (`{line.strip()[:60]}`). "
                    "Use forward slashes `/` (backslashes pause AutoCAD script input!)."
                )
            if re.search(r"[A-Za-z]:/[^\s\"']*[^\x00-\x7F]", line):
                errors.append(
                    f"L{idx}: Non-ASCII / Chinese file path inside .scr (`{line.strip()[:60]}`). "
                    "AutoCAD Core Console mangles UTF-8 paths; stage through ASCII temp dir via accore_runner.py!"
                )

        upper_lines = [l.strip().upper() for l in lines if l.strip()]
        # Check SAVEAS DWG desync bug
        for idx in range(len(upper_lines) - 1):
            if upper_lines[idx] in ("SAVEAS", "_.SAVEAS", "_SAVEAS") and upper_lines[idx + 1] == "DWG":
                errors.append(
                    "SCR PROMPT DESYNC: `SAVEAS` followed by `DWG` hangs accoreconsole! "
                    "Pass version directly (e.g. `2018` or blank line), not `DWG`."
                )
        if any(l in ("DXFIN", "_.DXFIN", "_DXFIN") for l in upper_lines):
            warnings.append("Avoid `DXFIN` inside .scr; pass the DXF directly to `accoreconsole.exe /i input.dxf`.")
        if any("(load " in l.lower() for l in lines) and not any("SECURELOAD" in l.upper() for l in lines):
            errors.append(
                "SECURELOAD BLOCK RISK: .scr calls `(load ...)` without setting `_.SECURELOAD` to `0` (silently skipped with exit 0!)."
            )
        if not any("FILEDIA" in l.upper() for l in lines):
            warnings.append("Recommend setting `_.FILEDIA 0` at top of .scr to suppress file dialogs.")

    return {
        "passed": len(errors) == 0,
        "file_kind": file_kind,
        "mode": effective_mode,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Lint AutoLISP (.lsp) and AutoCAD Script (.scr) files")
    parser.add_argument("path", help="Path to .lsp or .scr file")
    parser.add_argument("--mode", choices=["auto", "com", "accore", "general"], default="auto")
    parser.add_argument("--max-scr-line", type=int, default=180)
    parser.add_argument("--fix-gbk", action="store_true", help="Sanitize non-GBK chars and rewrite file in strict GBK (cp936)")
    parser.add_argument("--out", help="Optional output path when using --fix-gbk (defaults to overwriting input)")
    args = parser.parse_args()

    p = Path(args.path)
    raw_bytes = p.read_bytes()
    # Decode flexibly (UTF-8 first, then GBK)
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        text = raw_bytes.decode("gbk", errors="replace")

    if args.fix_gbk:
        text = sanitize_for_gbk(text)
        out_path = Path(args.out) if args.out else p
        out_path.write_bytes(text.encode("gbk", errors="strict"))

    kind = "scr" if p.suffix.lower() == ".scr" else "lsp"
    report = lint_content(text, file_kind=kind, mode=args.mode, max_scr_line=args.max_scr_line)
    report["file"] = str(p)
    if args.fix_gbk:
        report["rewritten_gbk"] = str(args.out or p)

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
