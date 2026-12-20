#!/usr/bin/env python3
"""CAD Guardian Pre-Flight Environment Probe.

Detects:
- Windows UAC elevation of the current process
- Current Windows Desktop name (catches isolated `exebox-*` desktops where COM ROT is invisible!)
- Running AutoCAD / TArch processes (PID, window title, whether TArch/天正 is hosted)
- Target DWG `.dwl` / `.dwl2` lockfiles
- Installed `accoreconsole.exe` and `acad.exe` locations via Registry + common paths
- Available Python CAD/geometry packages (`ezdxf`, `shapely`, `matplotlib`, `PIL`, `win32com`)

Outputs structured JSON + deterministic recommended execution mode.
"""

from __future__ import annotations

import argparse
import ctypes
import glob
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def is_windows_admin() -> Optional[bool]:
    if platform.system() != "Windows":
        return None
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return None


def get_windows_desktop_name() -> Optional[str]:
    if platform.system() != "Windows":
        return None
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hdesk = user32.GetThreadDesktop(kernel32.GetCurrentThreadId())
        if not hdesk:
            return None
        needed = ctypes.c_uint(0)
        UOI_NAME = 2
        user32.GetUserObjectInformationW(hdesk, UOI_NAME, None, 0, ctypes.byref(needed))
        buf = ctypes.create_unicode_buffer(max(needed.value // 2, 128))
        if user32.GetUserObjectInformationW(hdesk, UOI_NAME, buf, ctypes.sizeof(buf), ctypes.byref(needed)):
            return buf.value
    except Exception:
        return None
    return None


def find_acad_processes() -> List[Dict[str, Any]]:
    if platform.system() != "Windows":
        return []
    ps_cmd = (
        "$ErrorActionPreference='SilentlyContinue'; "
        "Get-Process -Name acad,TGStart,gcad,zwcad | ForEach-Object { "
        "[pscustomobject]@{Name=$_.ProcessName; Id=$_.Id; Title=$_.MainWindowTitle; Path=$_.Path} "
        "} | ConvertTo-Json -Compress"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        raw = proc.stdout.strip()
        if not raw:
            return []
        data = json.loads(raw)
        return data if isinstance(data, list) else [data]
    except Exception as exc:
        return [{"error": str(exc)}]


def discover_accoreconsole() -> List[str]:
    found: List[str] = []
    if platform.system() == "Windows":
        try:
            import winreg

            base_key = r"SOFTWARE\Autodesk\AutoCAD"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_key) as root:
                for i in range(winreg.QueryInfoKey(root)[0]):
                    rel = winreg.EnumKey(root, i)
                    with winreg.OpenKey(root, rel) as rel_key:
                        for j in range(winreg.QueryInfoKey(rel_key)[0]):
                            prod = winreg.EnumKey(rel_key, j)
                            with winreg.OpenKey(rel_key, prod) as prod_key:
                                try:
                                    loc, _ = winreg.QueryValueEx(prod_key, "AcadLocation")
                                    cand = os.path.join(loc, "accoreconsole.exe")
                                    if os.path.isfile(cand) and cand not in found:
                                        found.append(cand)
                                except OSError:
                                    pass
        except Exception:
            pass
        for drive in ("C", "D", "E"):
            for pat in (
                f"{drive}:\\Program Files\\Autodesk\\AutoCAD *\\accoreconsole.exe",
                f"{drive}:\\Autodesk\\AutoCAD *\\accoreconsole.exe",
            ):
                for p in glob.glob(pat):
                    if p not in found:
                        found.append(p)
    return found


def check_dwg_locks(dwg_path: Optional[str]) -> Dict[str, Any]:
    if not dwg_path:
        return {"checked": False}
    p = Path(dwg_path)
    dwl = p.with_suffix(".dwl")
    dwl2 = p.with_suffix(".dwl2")
    return {
        "checked": True,
        "exists": p.exists(),
        "size_bytes": p.stat().st_size if p.exists() else 0,
        "dwl_locked": dwl.exists() or dwl2.exists(),
        "lock_files": [str(x) for x in (dwl, dwl2) if x.exists()],
        "has_non_ascii_path": any(ord(c) > 127 for c in str(p)),
        "has_spaces_in_path": " " in str(p),
    }


def check_python_libs() -> Dict[str, bool]:
    libs = {}
    for mod in ("ezdxf", "shapely", "matplotlib", "numpy", "PIL", "win32com"):
        try:
            __import__(mod)
            libs[mod] = True
        except Exception:
            libs[mod] = False
    return libs


def recommend_mode(report: Dict[str, Any]) -> Dict[str, Any]:
    warnings: List[str] = []
    procs = report["cad_processes"]
    acad_running = any(p.get("Name", "").lower() == "acad" for p in procs if isinstance(p, dict))
    tarch_detected = any(
        ("天正" in (p.get("Title") or "")) or ("tarch" in (p.get("Title") or "").lower()) or (p.get("Name", "").lower() == "tgstart")
        for p in procs
        if isinstance(p, dict)
    )
    blank_path_elevated_hint = any(
        p.get("Name", "").lower() == "acad" and not p.get("Path") for p in procs if isinstance(p, dict)
    )
    desktop = report.get("desktop_name") or ""
    isolated_desktop = bool(desktop and desktop.lower() != "default")
    dwl_locked = report["dwg_status"].get("dwl_locked", False)
    has_accore = bool(report["accoreconsole_paths"])

    if isolated_desktop:
        warnings.append(
            f"Shell is running on isolated desktop '{desktop}' (not 'Default'). "
            "Live AutoCAD COM ROT / EnumWindows tests from run_command WILL return 0 even as Admin; "
            "test live COM only via MCP tools or an externally launched user-desktop server."
        )
    if acad_running and blank_path_elevated_hint and not report.get("is_admin"):
        warnings.append(
            "Running acad.exe has unreadable Path while shell is non-elevated — likely UAC elevation mismatch "
            "(expect COM 0x800401E3 / 0x800702E4). Do NOT loop COM retries or use SendKeys/UIAutomation."
        )
    if tarch_detected:
        warnings.append(
            "TArch (天正) detected. Run dxf_inventory.py on a copy first to check ACAD_PROXY_ENTITY count; "
            "if proxies > 0, never round-trip write via headless accoreconsole/ezdxf without T3 export."
        )
    if dwl_locked:
        warnings.append(
            "Target DWG has active .dwl/.dwl2 lockfile! Do NOT overwrite in-place; copy to scratch or save to a new versioned filename."
        )
    if report["dwg_status"].get("has_non_ascii_path") or report["dwg_status"].get("has_spaces_in_path"):
        warnings.append(
            "Target DWG path contains non-ASCII characters or spaces — MUST use scripts/accore_runner.py ASCII staging for any accoreconsole call."
        )

    if dwl_locked and (blank_path_elevated_hint and not report.get("is_admin")):
        mode = "drag_drop_lsp_or_ask_close"
    elif has_accore and not dwl_locked:
        mode = "accoreconsole_ascii_stage"
    elif acad_running and not (blank_path_elevated_hint and not report.get("is_admin")):
        mode = "live_mcp_pure_vla"
    elif has_accore:
        mode = "accoreconsole_on_scratch_copy"
    else:
        mode = "ezdxf_offline_only"

    return {
        "recommended_mode": mode,
        "acad_running": acad_running,
        "tarch_detected": tarch_detected,
        "isolated_desktop": isolated_desktop,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="CAD Guardian Pre-Flight Environment Probe")
    parser.add_argument("--dwg", help="Optional target DWG path to inspect lockfiles and path safety")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output")
    args = parser.parse_args()

    report: Dict[str, Any] = {
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "is_admin": is_windows_admin(),
        "desktop_name": get_windows_desktop_name(),
        "cad_processes": find_acad_processes(),
        "accoreconsole_paths": discover_accoreconsole(),
        "dwg_status": check_dwg_locks(args.dwg),
        "python_libs": check_python_libs(),
    }
    report["assessment"] = recommend_mode(report)

    print(json.dumps(report, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
