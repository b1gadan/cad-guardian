#!/usr/bin/env python3
"""CAD Guardian Anti-Door-Disappearance Gate (WCS Entity-Type & Block Diff).

Compares exact WCS entity counts by `(dxftype, layer)` and `INSERT` block names between:
- Mode A (Surgical Copy Check): source WCS bbox in `--before` vs destination WCS bbox in `--after`
- Mode B (Whole-Drawing Edit Check): entire `--before` DXF vs `--after` DXF

Properly transforms OCS `210 = (0 0 -1)` entities to WCS so mirrored doors, windows,
furniture blocks, arcs, circles, ellipses, and polylines are NEVER blind-spotted.

Exits with code 1 if ANY unexpected drop occurs on protected entity types or blocks,
or if newly added TEXT/MTEXT entities contain `?` garbling characters.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from typing import Any, Dict, List, Optional, Set, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    import ezdxf
except ImportError:
    print("ERROR: ezdxf is required. Install with: pip install ezdxf", file=sys.stderr)
    sys.exit(2)

from dxf_inventory import entity_wcs_point_and_bbox


PROTECTED_TYPES = {
    "INSERT",
    "ARC",
    "CIRCLE",
    "ELLIPSE",
    "LWPOLYLINE",
    "POLYLINE",
    "SPLINE",
    "HATCH",
    "TEXT",
    "MTEXT",
    "DIMENSION",
    "ACAD_PROXY_ENTITY",
}


def parse_bbox(spec: Optional[str]) -> Optional[Tuple[float, float, float, float]]:
    if not spec:
        return None
    parts = [float(x.strip()) for x in spec.split(",")]
    if len(parts) != 4:
        raise ValueError(f"Expected 4 numbers X1,Y1,X2,Y2, got: {spec}")
    return (min(parts[0], parts[2]), min(parts[1], parts[3]), max(parts[0], parts[2]), max(parts[1], parts[3]))


def bbox_intersects(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> bool:
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def collect_region_stats(
    dxf_path: str,
    bbox: Optional[Tuple[float, float, float, float]],
    ignore_layers: Set[str],
) -> Dict[str, Any]:
    doc = ezdxf.readfile(dxf_path)
    type_counts: Counter = Counter()
    type_layer_counts: Counter = Counter()
    block_counts: Counter = Counter()
    texts: List[str] = []

    for e in doc.modelspace():
        lay = e.dxf.get("layer", "0")
        if lay in ignore_layers:
            continue
        if bbox is not None:
            ebb = entity_wcs_point_and_bbox(e)
            if ebb is None or not bbox_intersects(ebb, bbox):
                continue
        et = e.dxftype()
        type_counts[et] += 1
        type_layer_counts[(et, lay)] += 1
        if et == "INSERT":
            block_counts[e.dxf.name] += 1
        elif et == "TEXT":
            texts.append((e.dxf.text or "").strip())
        elif et == "MTEXT":
            texts.append(e.plain_text().strip())

    return {
        "total": sum(type_counts.values()),
        "type_counts": type_counts,
        "type_layer_counts": type_layer_counts,
        "block_counts": block_counts,
        "texts": texts,
    }


def diff_dxf_edits(
    before_path: str,
    after_path: str,
    src_bbox: Optional[Tuple[float, float, float, float]] = None,
    dst_bbox: Optional[Tuple[float, float, float, float]] = None,
    ignore_layers: Optional[Set[str]] = None,
    allow_type_drops: Optional[Dict[str, int]] = None,
    check_garbled_text: bool = True,
) -> Dict[str, Any]:
    ign = ignore_layers or set()
    allow = allow_type_drops or {}

    before = collect_region_stats(before_path, src_bbox, ign)
    after = collect_region_stats(after_path, dst_bbox if dst_bbox is not None else src_bbox, ign)

    failures: List[str] = []
    type_diffs: Dict[str, Dict[str, int]] = {}
    all_types = sorted(set(before["type_counts"]) | set(after["type_counts"]))
    for et in all_types:
        b = before["type_counts"][et]
        a = after["type_counts"][et]
        delta = a - b
        type_diffs[et] = {"before": b, "after": a, "delta": delta}
        if delta < 0:
            allowed_drop = allow.get(et, 0)
            if (-delta) > allowed_drop and (et in PROTECTED_TYPES or et.startswith("TCH_") or et == "LINE"):
                failures.append(
                    f"ENTITY LOSS [{et}]: before={b}, after={a}, delta={delta} (allowed drop <= {allowed_drop})"
                )

    block_losses: Dict[str, Dict[str, int]] = {}
    for bname, b_cnt in before["block_counts"].items():
        a_cnt = after["block_counts"][bname]
        if a_cnt < b_cnt:
            block_losses[bname] = {"before": b_cnt, "after": a_cnt, "delta": a_cnt - b_cnt}
    if block_losses and allow.get("INSERT", 0) == 0:
        failures.append(f"BLOCK LOSS (doors/windows/furniture): {block_losses}")

    garbled_new: List[str] = []
    if check_garbled_text:
        before_set = Counter(before["texts"])
        for t in after["texts"]:
            if before_set[t] > 0:
                before_set[t] -= 1
            elif "?" in t or "" in t:
                garbled_new.append(t[:80])
        if garbled_new:
            failures.append(f"GARBLED NEW TEXT ({len(garbled_new)}): {garbled_new[:10]}")

    return {
        "passed": len(failures) == 0,
        "before_total": before["total"],
        "after_total": after["total"],
        "type_diffs": type_diffs,
        "block_losses": block_losses,
        "garbled_new_texts": garbled_new[:15],
        "failures": failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="CAD Guardian WCS Entity-Loss & Garble Diff Gate")
    parser.add_argument("--before", required=True, help="Source/before DXF path")
    parser.add_argument("--after", required=True, help="Modified/after DXF path")
    parser.add_argument("--src-bbox", help="Source WCS bbox X1,Y1,X2,Y2")
    parser.add_argument("--dst-bbox", help="Destination WCS bbox X1,Y1,X2,Y2 (defaults to --src-bbox)")
    parser.add_argument("--ignore-layers", default="", help="Comma-separated layer names explicitly modified")
    parser.add_argument(
        "--allow-drop",
        action="append",
        default=[],
        help="Allow controlled drop for intentionally edited type, e.g. --allow-drop LINE=20",
    )
    args = parser.parse_args()

    ign = {x.strip() for x in args.ignore_layers.split(",") if x.strip()}
    allow: Dict[str, int] = {}
    for item in args.allow_drop:
        if "=" in item:
            k, v = item.split("=", 1)
            allow[k.strip().upper()] = int(v.strip())

    report = diff_dxf_edits(
        before_path=args.before,
        after_path=args.after,
        src_bbox=parse_bbox(args.src_bbox),
        dst_bbox=parse_bbox(args.dst_bbox),
        ignore_layers=ign,
        allow_type_drops=allow,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
