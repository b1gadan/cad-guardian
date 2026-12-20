#!/usr/bin/env python3
"""CAD Guardian Single-Pass DXF Inventory & Full-Canvas WCS Cluster Scanner.

Prevents:
- Missing hidden floorplans/details sitting elsewhere in model space or nested INSERT blocks
- Repeatedly re-parsing 90MB DXFs bloated with 100k+ sunlight grid texts (caches cleaned summary)
- OCS `(210 0 0 -1)` coordinate bugs by converting ALL entities via `e.ocs().to_wcs(...)`
- Silent TArch (`ACAD_PROXY_ENTITY` / `TCH_*`) proxy data loss
- Undetected plan tilt (`theta != 0°`) causing misaligned orthogonal patches
- Undetected garbled Chinese text (`?`) or unset `$INSUNITS`
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    import ezdxf
except ImportError:
    print("ERROR: ezdxf is required. Install with: pip install ezdxf", file=sys.stderr)
    sys.exit(2)


INSUNITS_NAMES = {
    0: "Unitless (UNSET!)",
    1: "Inches",
    2: "Feet",
    4: "Millimeters",
    5: "Centimeters",
    6: "Meters",
}

ROOM_KEYWORDS = (
    "客厅", "卧室", "主卧", "次卧", "厨房", "卫生间", "阳台", "电梯", "楼梯",
    "前室", "避难间", "商业", "住宅", "车库", "总平", "户型", "剖面",
)


def entity_wcs_point_and_bbox(entity: Any) -> Optional[Tuple[float, float, float, float]]:
    """Compute WCS (min_x, min_y, max_x, max_y) with proper OCS->WCS transform."""
    et = entity.dxftype()
    try:
        if et == "LINE":
            p1 = entity.dxf.start
            p2 = entity.dxf.end
            return (min(p1.x, p2.x), min(p1.y, p2.y), max(p1.x, p2.x), max(p1.y, p2.y))
        if et in ("CIRCLE", "ARC"):
            ocs = entity.ocs()
            c = ocs.to_wcs(entity.dxf.center)
            r = float(entity.dxf.radius)
            return (c.x - r, c.y - r, c.x + r, c.y + r)
        if et == "ELLIPSE":
            c = entity.dxf.center
            ma = entity.dxf.major_axis
            r = math.hypot(ma.x, ma.y)
            return (c.x - r, c.y - r, c.x + r, c.y + r)
        if et == "LWPOLYLINE":
            ocs = entity.ocs()
            elev = float(entity.dxf.get("elevation", 0.0))
            pts = [ocs.to_wcs((p[0], p[1], elev)) for p in entity.get_points("xy")]
            if not pts:
                return None
            xs = [p.x for p in pts]
            ys = [p.y for p in pts]
            return (min(xs), min(ys), max(xs), max(ys))
        if et == "POLYLINE":
            pts = []
            ocs = entity.ocs() if entity.is_2d_polyline else None
            for v in entity.vertices:
                loc = v.dxf.location
                p = ocs.to_wcs(loc) if ocs is not None else loc
                pts.append(p)
            if not pts:
                return None
            xs = [p.x for p in pts]
            ys = [p.y for p in pts]
            return (min(xs), min(ys), max(xs), max(ys))
        if et == "INSERT":
            ocs = entity.ocs()
            p = ocs.to_wcs(entity.dxf.insert)
            return (p.x, p.y, p.x, p.y)
        if et == "TEXT":
            ocs = entity.ocs()
            halign = int(entity.dxf.get("halign", 0))
            valign = int(entity.dxf.get("valign", 0))
            raw = entity.dxf.align_point if (halign != 0 or valign != 0) and entity.dxf.hasattr("align_point") else entity.dxf.insert
            p = ocs.to_wcs(raw)
            return (p.x, p.y, p.x, p.y)
        if et == "MTEXT":
            p = entity.dxf.insert
            return (p.x, p.y, p.x, p.y)
        if et == "POINT":
            p = entity.dxf.location
            return (p.x, p.y, p.x, p.y)
        if et == "SPLINE":
            pts = list(entity.control_points) or list(entity.fit_points)
            if not pts:
                return None
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            return (min(xs), min(ys), max(xs), max(ys))
        if et == "HATCH":
            ocs = entity.ocs()
            xs: List[float] = []
            ys: List[float] = []
            for path in entity.paths:
                if hasattr(path, "vertices"):
                    for v in path.vertices:
                        p = ocs.to_wcs((v[0], v[1], 0.0))
                        xs.append(p.x)
                        ys.append(p.y)
            if xs:
                return (min(xs), min(ys), max(xs), max(ys))
    except Exception:
        return None
    return None


def cluster_points(
    items: List[Tuple[float, float, float, float, str, str, str]],
    cell_size: float,
) -> List[Dict[str, Any]]:
    """Grid-based connected-component clustering of WCS bboxes across model space."""
    if not items:
        return []
    grid: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for idx, (x0, y0, x1, y1, _et, _lay, _txt) in enumerate(items):
        cx = 0.5 * (x0 + x1)
        cy = 0.5 * (y0 + y1)
        gx = int(math.floor(cx / cell_size))
        gy = int(math.floor(cy / cell_size))
        grid[(gx, gy)].append(idx)

    visited = set()
    clusters: List[Dict[str, Any]] = []
    for cell in list(grid.keys()):
        if cell in visited:
            continue
        queue = [cell]
        visited.add(cell)
        member_indices: List[int] = []
        while queue:
            gx, gy = queue.pop()
            member_indices.extend(grid[(gx, gy)])
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nb = (gx + dx, gy + dy)
                    if nb in grid and nb not in visited:
                        visited.add(nb)
                        queue.append(nb)

        if len(member_indices) < 5:
            continue
        min_x = min(items[i][0] for i in member_indices)
        min_y = min(items[i][1] for i in member_indices)
        max_x = max(items[i][2] for i in member_indices)
        max_y = max(items[i][3] for i in member_indices)
        et_counts = Counter(items[i][4] for i in member_indices)
        texts = [items[i][6] for i in member_indices if items[i][6]]
        kw_hits = sorted({kw for t in texts for kw in ROOM_KEYWORDS if kw in t})
        clusters.append(
            {
                "entity_count": len(member_indices),
                "wcs_bbox": [round(min_x, 2), round(min_y, 2), round(max_x, 2), round(max_y, 2)],
                "width": round(max_x - min_x, 2),
                "height": round(max_y - min_y, 2),
                "type_counts": dict(et_counts.most_common(10)),
                "keyword_hits": kw_hits[:12],
                "sample_texts": texts[:8],
            }
        )
    clusters.sort(key=lambda c: c["entity_count"], reverse=True)
    return clusters


def estimate_dominant_tilt(doc: Any) -> Optional[float]:
    """Estimate dominant near-horizontal/vertical wall angle (degrees in [-45, 45])."""
    angles: List[Tuple[float, float]] = []
    for e in doc.modelspace():
        if e.dxftype() != "LINE":
            continue
        lay = e.dxf.layer.upper()
        if not any(k in lay for k in ("WALL", "墙", "AXIS", "轴", "0")):
            continue
        dx = e.dxf.end.x - e.dxf.start.x
        dy = e.dxf.end.y - e.dxf.start.y
        length = math.hypot(dx, dy)
        if length < 500.0:
            continue
        deg = math.degrees(math.atan2(dy, dx)) % 90.0
        if deg > 45.0:
            deg -= 90.0
        angles.append((deg, length))
    if len(angles) < 10:
        return None
    # Weighted histogram in 0.1-degree bins
    bins: Dict[int, float] = defaultdict(float)
    for deg, w in angles:
        bins[round(deg * 10)] += w
    best_bin = max(bins.items(), key=lambda kv: kv[1])[0]
    near = [(deg, w) for deg, w in angles if abs(deg - best_bin / 10.0) <= 0.5]
    if not near:
        return round(best_bin / 10.0, 4)
    tot_w = sum(w for _, w in near)
    return round(sum(deg * w for deg, w in near) / tot_w, 4)


def inventory_dxf(
    dxf_path: str,
    noise_layer_threshold: int = 5000,
    cluster_cell: Optional[float] = None,
) -> Dict[str, Any]:
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()

    insunits = int(doc.header.get("$INSUNITS", 0))
    type_counts: Counter = Counter()
    layer_counts: Counter = Counter()
    layer_text_counts: Counter = Counter()
    proxy_layers: Counter = Counter()
    ocs_mirrored_counts: Counter = Counter()
    block_counts: Counter = Counter()
    garbled_texts: List[Dict[str, str]] = []
    raw_items: List[Tuple[float, float, float, float, str, str, str]] = []

    for e in msp:
        et = e.dxftype()
        lay = e.dxf.get("layer", "0")
        type_counts[et] += 1
        layer_counts[lay] += 1

        if et in ("ACAD_PROXY_ENTITY",) or et.startswith("TCH_"):
            proxy_layers[lay] += 1
        if et == "INSERT":
            block_counts[e.dxf.name] += 1

        # Detect OCS extrusion (210 0 0 -1) mirrored entities!
        try:
            ext = e.dxf.get("extrusion", (0.0, 0.0, 1.0))
            if ext[2] < -0.5:
                ocs_mirrored_counts[et] += 1
        except Exception:
            pass

        txt = ""
        if et == "TEXT":
            layer_text_counts[lay] += 1
            txt = (e.dxf.text or "").strip()
        elif et == "MTEXT":
            layer_text_counts[lay] += 1
            txt = e.plain_text().strip()

        if txt and ("?" in txt or "" in txt):
            if len(garbled_texts) < 30:
                garbled_texts.append({"layer": lay, "type": et, "text": txt[:80]})

    # Detect noisy bulk-text layers (e.g. TG_SUNTESTED with 100k+ grid labels)
    noise_layers = sorted(
        lay for lay, cnt in layer_text_counts.items() if cnt >= noise_layer_threshold
    )
    noise_set = set(noise_layers)

    # Second pass on in-memory msp (fast) excluding noise layers for WCS clustering
    for e in msp:
        lay = e.dxf.get("layer", "0")
        if lay in noise_set:
            continue
        et = e.dxftype()
        bb = entity_wcs_point_and_bbox(e)
        if bb is None:
            continue
        txt = ""
        if et == "TEXT":
            txt = (e.dxf.text or "").strip()
        elif et == "MTEXT":
            txt = e.plain_text().strip()[:60]
        raw_items.append((bb[0], bb[1], bb[2], bb[3], et, lay, txt))

    # Choose clustering cell size automatically based on overall span
    if cluster_cell is None:
        if raw_items:
            span = max(
                max(i[2] for i in raw_items) - min(i[0] for i in raw_items),
                max(i[3] for i in raw_items) - min(i[1] for i in raw_items),
            )
            cluster_cell = 15000.0 if span > 5000.0 else 15.0
        else:
            cluster_cell = 15000.0

    clusters = cluster_points(raw_items, cluster_cell)
    dominant_tilt = estimate_dominant_tilt(doc)

    # Layer style summary
    layer_styles = []
    for lay_obj in doc.layers:
        name = lay_obj.dxf.name
        if layer_counts[name] > 0:
            layer_styles.append(
                {
                    "name": name,
                    "entities": layer_counts[name],
                    "color": lay_obj.dxf.color,
                    "linetype": lay_obj.dxf.linetype,
                    "lineweight": lay_obj.dxf.lineweight,
                }
            )
    layer_styles.sort(key=lambda x: x["entities"], reverse=True)

    warnings: List[str] = []
    if insunits == 0:
        warnings.append("$INSUNITS is 0 (unset) — verify whether drawing coordinates are in mm or m before drafting.")
    total_proxies = sum(proxy_layers.values())
    if total_proxies > 0:
        warnings.append(
            f"Detected {total_proxies} ACAD_PROXY_ENTITY / TCH_* objects across {dict(proxy_layers)}. "
            "Do NOT round-trip write via headless accoreconsole/ezdxf; require live TArch or T3 export first!"
        )
    total_mirrored = sum(ocs_mirrored_counts.values())
    if total_mirrored > 0:
        warnings.append(
            f"Detected {total_mirrored} OCS-mirrored (210=(0,0,-1)) entities {dict(ocs_mirrored_counts)}! "
            "NEVER filter these with raw DXF Group 10; use native (ssget '_W') or e.ocs().to_wcs()."
        )
    if noise_layers:
        warnings.append(
            f"Filtered {len(noise_layers)} high-volume annotation noise layer(s) (>= {noise_layer_threshold} texts): {noise_layers}."
        )
    if garbled_texts:
        warnings.append(
            f"Found {len(garbled_texts)}+ text entities containing '?' or replacement chars — check GBK/SHX font encoding!"
        )
    if dominant_tilt is not None and abs(dominant_tilt) > 0.02:
        warnings.append(
            f"Dominant wall angle is tilted by {dominant_tilt:+.3f} deg — patch new geometry in local rotated frame to avoid stepped wall junctions."
        )

    return {
        "file": dxf_path,
        "dxf_version": doc.dxfversion,
        "insunits": insunits,
        "insunits_name": INSUNITS_NAMES.get(insunits, f"Code {insunits}"),
        "total_entities": sum(type_counts.values()),
        "entity_types": dict(type_counts.most_common()),
        "proxy_count": total_proxies,
        "proxy_layers": dict(proxy_layers),
        "ocs_mirrored_counts": dict(ocs_mirrored_counts),
        "noise_layers_filtered": noise_layers,
        "dominant_wall_tilt_deg": dominant_tilt,
        "text_styles": [st.dxf.name for st in doc.styles],
        "top_blocks": dict(block_counts.most_common(20)),
        "top_layers": layer_styles[:30],
        "clusters": clusters[:25],
        "garbled_text_samples": garbled_texts[:15],
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Single-pass DXF Inventory & WCS Cluster Scanner")
    parser.add_argument("dxf", help="Path to DXF file")
    parser.add_argument("--cache", help="Optional path to write full JSON inventory cache")
    parser.add_argument("--noise-threshold", type=int, default=5000, help="Text count threshold to classify a noise layer")
    parser.add_argument("--cluster-cell", type=float, default=None, help="Grid cell size for spatial clustering")
    args = parser.parse_args()

    result = inventory_dxf(args.dxf, noise_layer_threshold=args.noise_threshold, cluster_cell=args.cluster_cell)
    if args.cache:
        with open(args.cache, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
