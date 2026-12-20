#!/usr/bin/env python3
"""CAD Guardian Safe Headless `accoreconsole.exe` Runner.

Eliminates all headless AutoCAD Core Console failure modes:
- Auto-discovers `accoreconsole.exe` across Registry and C:/D:/E: drives
- Stages ALL Unicode / spaced input & output paths through a clean ASCII temp folder
- Enforces `_.SECURELOAD 0`, `_.FILEDIA 0`, `_.CMDDIA 0`, forward slashes `/`, and strict GBK `.scr`
- Decodes UTF-16LE stdout cleanly (zero `\x00` NUL-byte log corruption!)
- Enforces a hard timeout (kills runaway `_HELP` / prompt-desync hangs)
- Verifies output file existence + non-zero size + optional LISP sentinel (`STATUS=OK`)

Subcommands:
  dxfout  Convert .dwg -> .dxf safely
  dxf2dwg Convert .dxf -> .dwg (2018 format) safely without DXFIN/SAVEAS DWG hangs
  run     Run a validated .scr/.lsp against a copy of a .dwg and verify sentinel
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from cad_preflight import discover_accoreconsole
from lisp_scr_lint import lint_content, sanitize_for_gbk


def decode_accore_output(raw: bytes) -> str:
    if not raw:
        return ""
    # AutoCAD Core Console frequently writes UTF-16LE on Windows
    if b"\x00" in raw[:200]:
        try:
            return raw.decode("utf-16-le", errors="replace").replace("\x00", "")
        except Exception:
            pass
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace").replace("\x00", "")


def resolve_accore(explicit: Optional[str]) -> str:
    if explicit and os.path.isfile(explicit):
        return explicit
    found = discover_accoreconsole()
    if found:
        return found[0]
    raise FileNotFoundError(
        "accoreconsole.exe not found in Registry or standard Autodesk folders. Pass --accore <path>."
    )


def run_accore(
    accore_exe: str,
    input_file: Path,
    scr_text: str,
    timeout: int = 45,
    locale: str = "en-US",
) -> Dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="cg_acc_") as tmp:
        tmp_dir = Path(tmp)
        staged_in = tmp_dir / f"in{input_file.suffix.lower()}"
        shutil.copy2(input_file, staged_in)

        scr_clean = sanitize_for_gbk(scr_text)
        scr_path = tmp_dir / "run.scr"
        scr_path.write_bytes(scr_clean.encode("gbk", errors="strict"))

        cmd = [
            accore_exe,
            "/i",
            str(staged_in),
            "/s",
            str(scr_path),
            "/l",
            locale,
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
            return {
                "timed_out": False,
                "returncode": proc.returncode,
                "stdout": decode_accore_output(proc.stdout)[-4000:],
                "stderr": decode_accore_output(proc.stderr)[-2000:],
            }
        except subprocess.TimeoutExpired as exc:
            return {
                "timed_out": True,
                "returncode": -1,
                "stdout": decode_accore_output(exc.stdout or b"")[-4000:],
                "stderr": f"Timed out after {timeout}s (process killed to prevent hang)",
            }


def cmd_dxfout(args: argparse.Namespace) -> int:
    accore = resolve_accore(args.accore)
    src = Path(args.dwg).resolve()
    dst = Path(args.out).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="cg_dxfout_") as tmp:
        tmp_dir = Path(tmp)
        staged_in = tmp_dir / "in.dwg"
        staged_out = tmp_dir / "out.dxf"
        shutil.copy2(src, staged_in)

        out_posix = staged_out.as_posix()
        scr = (
            "_.SECURELOAD\n0\n"
            "_.FILEDIA\n0\n"
            "_.CMDDIA\n0\n"
            f"_.DXFOUT\n{out_posix}\n_V\n{args.version}\n16\n"
            "_.QUIT\n_Y\n"
        )
        scr_path = tmp_dir / "dxfout.scr"
        scr_path.write_bytes(scr.encode("ascii"))

        cmd = [accore, "/i", str(staged_in), "/s", str(scr_path), "/l", args.locale]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=args.timeout)
            stdout = decode_accore_output(proc.stdout)
            timed_out = False
            rc = proc.returncode
        except subprocess.TimeoutExpired as exc:
            stdout = decode_accore_output(exc.stdout or b"")
            timed_out = True
            rc = -1

        ok = (not timed_out) and staged_out.exists() and staged_out.stat().st_size > 0
        if ok:
            shutil.copy2(staged_out, dst)

        report = {
            "passed": ok,
            "action": "dxfout",
            "returncode": rc,
            "timed_out": timed_out,
            "output": str(dst),
            "output_bytes": dst.stat().st_size if ok else 0,
            "stdout_tail": stdout[-1500:],
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if ok else 1


def cmd_dxf2dwg(args: argparse.Namespace) -> int:
    accore = resolve_accore(args.accore)
    src = Path(args.dxf).resolve()
    dst = Path(args.out).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="cg_dxf2dwg_") as tmp:
        tmp_dir = Path(tmp)
        staged_in = tmp_dir / "in.dxf"
        staged_out = tmp_dir / "out.dwg"
        shutil.copy2(src, staged_in)

        out_posix = staged_out.as_posix()
        # NEVER pass `DWG` token after _.SAVEAS — pass format version directly!
        scr = (
            "_.SECURELOAD\n0\n"
            "_.FILEDIA\n0\n"
            "_.CMDDIA\n0\n"
            f"_.SAVEAS\n{args.version}\n{out_posix}\n"
            "_.QUIT\n_Y\n"
        )
        scr_path = tmp_dir / "saveas.scr"
        scr_path.write_bytes(scr.encode("ascii"))

        cmd = [accore, "/i", str(staged_in), "/s", str(scr_path), "/l", args.locale]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=args.timeout)
            stdout = decode_accore_output(proc.stdout)
            timed_out = False
            rc = proc.returncode
        except subprocess.TimeoutExpired as exc:
            stdout = decode_accore_output(exc.stdout or b"")
            timed_out = True
            rc = -1

        ok = (not timed_out) and staged_out.exists() and staged_out.stat().st_size > 0
        if ok:
            shutil.copy2(staged_out, dst)

        report = {
            "passed": ok,
            "action": "dxf2dwg",
            "returncode": rc,
            "timed_out": timed_out,
            "output": str(dst),
            "output_bytes": dst.stat().st_size if ok else 0,
            "stdout_tail": stdout[-1500:],
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if ok else 1


def cmd_run(args: argparse.Namespace) -> int:
    accore = resolve_accore(args.accore)
    src = Path(args.dwg).resolve()
    dst = Path(args.out).resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)

    lsp_path = Path(args.lsp).resolve()
    lsp_raw = lsp_path.read_bytes()
    try:
        lsp_text = lsp_raw.decode("utf-8")
    except UnicodeDecodeError:
        lsp_text = lsp_raw.decode("gbk", errors="replace")

    lint = lint_content(lsp_text, file_kind="lsp", mode="accore")
    if not lint["passed"]:
        print(json.dumps({"passed": False, "stage": "lint", "lint": lint}, ensure_ascii=False, indent=2))
        return 1

    with tempfile.TemporaryDirectory(prefix="cg_run_") as tmp:
        tmp_dir = Path(tmp)
        staged_in = tmp_dir / "work.dwg"
        staged_lsp = tmp_dir / "payload.lsp"
        staged_sentinel = tmp_dir / "sentinel.txt"
        shutil.copy2(src, staged_in)
        staged_lsp.write_bytes(sanitize_for_gbk(lsp_text).encode("gbk", errors="strict"))

        scr_lines = [
            "_.SECURELOAD",
            "0",
            "_.FILEDIA",
            "0",
            "_.CMDDIA",
            "0",
            f'(load "{staged_lsp.as_posix()}")',
        ]
        if args.entry:
            entry_call = args.entry if args.entry.startswith("(") else f"({args.entry})"
            scr_lines.append(entry_call.replace("{SENTINEL}", staged_sentinel.as_posix()))
        scr_lines.extend(["_.QSAVE", "_.QUIT", "_Y", ""])
        scr_text = "\n".join(scr_lines)

        scr_path = tmp_dir / "run.scr"
        scr_path.write_bytes(sanitize_for_gbk(scr_text).encode("gbk", errors="strict"))

        cmd = [accore, "/i", str(staged_in), "/s", str(scr_path), "/l", args.locale]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=args.timeout)
            stdout = decode_accore_output(proc.stdout)
            timed_out = False
            rc = proc.returncode
        except subprocess.TimeoutExpired as exc:
            stdout = decode_accore_output(exc.stdout or b"")
            timed_out = True
            rc = -1

        sentinel_text = ""
        sentinel_ok = True
        if args.require_sentinel:
            if staged_sentinel.exists():
                sentinel_text = staged_sentinel.read_bytes().decode("gbk", errors="replace")
                sentinel_ok = "STATUS=OK" in sentinel_text
            else:
                sentinel_ok = False

        ok = (not timed_out) and sentinel_ok and staged_in.exists() and staged_in.stat().st_size > 0
        if ok:
            shutil.copy2(staged_in, dst)

        report = {
            "passed": ok,
            "action": "run",
            "returncode": rc,
            "timed_out": timed_out,
            "sentinel_ok": sentinel_ok,
            "sentinel_text": sentinel_text.strip(),
            "output": str(dst),
            "output_bytes": dst.stat().st_size if ok else 0,
            "stdout_tail": stdout[-1500:],
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Safe ASCII-staged accoreconsole.exe wrapper")
    parser.add_argument("--accore", help="Explicit path to accoreconsole.exe")
    parser.add_argument("--timeout", type=int, default=45, help="Hard timeout in seconds")
    parser.add_argument("--locale", default="en-US", help="AutoCAD locale flag (/l)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("dxfout", help="Safely convert .dwg -> .dxf")
    p1.add_argument("--dwg", required=True)
    p1.add_argument("--out", required=True)
    p1.add_argument("--version", default="2013", help="DXF version (e.g. 2013, 2018)")
    p1.set_defaults(func=cmd_dxfout)

    p2 = sub.add_parser("dxf2dwg", help="Safely convert .dxf -> .dwg")
    p2.add_argument("--dxf", required=True)
    p2.add_argument("--out", required=True)
    p2.add_argument("--version", default="2018", help="DWG version (e.g. 2018, 2013)")
    p2.set_defaults(func=cmd_dxf2dwg)

    p3 = sub.add_parser("run", help="Safely run an AutoLISP payload on a scratch copy of a DWG")
    p3.add_argument("--dwg", required=True)
    p3.add_argument("--lsp", required=True)
    p3.add_argument("--out", required=True)
    p3.add_argument("--entry", help="LISP entry call, e.g. '(c:MY_CMD)' (supports {SENTINEL} placeholder)")
    p3.add_argument("--require-sentinel", action="store_true", help="Fail unless sentinel contains STATUS=OK")
    p3.set_defaults(func=cmd_run)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
