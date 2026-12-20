#!/usr/bin/env python3
"""CAD Guardian Zero-Tolerance Architectural & Section Compliance Gate.

Validates a `project_ssot.json` specification against empirically fatal code & geometric
violations before CAD/SketchUp/A3 generation (exits 1 if ANY P0/P1 violation exists):

Site & Fire Safety (P0):
- 3D outer-envelope setback containment (footprint + canopy/portal/balcony overhangs)
- Fire-lane vertical headroom (`canopy_soffit_m >= 4.0 m`)
- Pairwise fire separation matrix (GB 50016: >=13m high-high, >=9m high-multi, >=6m multi-multi;
  rejects `0 < d < min` fire-flue gaps AND wet-market / >300 m² commercial zero-gap abutment)
- Fire truck operating pads (GB 55037: H>50m continuous long-side length, width >=10m,
  5-10m distance to target facade, ZERO pairwise/building/playground/tree/lamp overlaps)
- Fire lane network single-component connectivity + clear width >= 4.0m + turning radius >= 9m
- Gate barrier buffer >= 5.5m; outdoor drainage grade > municipal road grade
- Real closed-polygon FAR, building density, 1F pilotis unit-count consistency, pure green ratio
- Total height accounting (`height_total_m` incl. rooftop machine room <= `height_limit_m`)
- Underground garage (GB 50067 / JGJ 100): exits (>=2 if >100 cars, >=2 double-lane if >500),
  ramp slope <= 15% with 7.5% transitions & 5.5m buffer, >= 38 m²/car, >= 1.50 m soil cover
- Wheelchair ramp <= 1:12 (`run >= 12 * rise`), accessible stalls, e-bike >= 6m, garbage >= 10m downwind

Monomer & Section Kinematics (P1):
- `H > 54.0 m` residential: mandatory per-unit refuge room (`避难间`) & `>= 2` exits
- Section stair tread `260-300 mm`, riser `140-175 mm`, `550 <= 2R+T <= 650`, width `>= 1100 mm`
- Section slab-vs-stair intersection == 0 (no B1 slab slicing through B2->B1 stairwell!)
- Section door & stair headroom (`>= 2000 mm` landings/doors, `>= 2200 mm` along flights)
- Section basement elevation arithmetic (`outdoor_z - soil_cover - roof_slab - b1_height == b1_floor_z`)
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from typing import Any, Dict, List, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    from shapely.geometry import Point, Polygon, box
    from shapely.ops import unary_union
except ImportError:
    print("ERROR: shapely is required. Install with: pip install shapely", file=sys.stderr)
    sys.exit(2)


def make_poly(coords: List[List[float]]) -> Polygon:
    p = Polygon(coords)
    if not p.is_valid:
        p = p.buffer(0)
    return p


def long_side_length(poly: Polygon) -> float:
    mrr = poly.minimum_rotated_rectangle
    coords = list(mrr.exterior.coords)
    if len(coords) < 4:
        return 0.0
    e1 = math.hypot(coords[1][0] - coords[0][0], coords[1][1] - coords[0][1])
    e2 = math.hypot(coords[2][0] - coords[1][0], coords[2][1] - coords[1][1])
    return max(e1, e2)


def short_side_length(poly: Polygon) -> float:
    mrr = poly.minimum_rotated_rectangle
    coords = list(mrr.exterior.coords)
    if len(coords) < 4:
        return 0.0
    e1 = math.hypot(coords[1][0] - coords[0][0], coords[1][1] - coords[0][1])
    e2 = math.hypot(coords[2][0] - coords[1][0], coords[2][1] - coords[1][1])
    return min(e1, e2)


def is_high_rise(b: Dict[str, Any]) -> bool:
    h = float(b.get("height_fire_m", b.get("height_total_m", 0.0)))
    return h > 27.0 if b.get("category") == "residential" else h > 24.0


def angular_diff_deg(a: float, b: float) -> float:
    d = abs((a - b) % 360.0)
    return min(d, 360.0 - d)


def run_audit(spec: Dict[str, Any]) -> Dict[str, Any]:
    p0_fails: List[str] = []
    p1_fails: List[str] = []
    warnings: List[str] = []
    metrics: Dict[str, Any] = {}

    constraints = spec.get("constraints", {})
    site = spec.get("site", {})
    buildings = spec.get("buildings", [])
    fire_pads = spec.get("fire_pads", [])
    fire_lanes = spec.get("fire_lanes", [])
    obstacles = spec.get("obstacles", [])
    garage = spec.get("garage", {})
    amenities = spec.get("amenities", {})
    sections = spec.get("sections", [])

    redline_poly = make_poly(site["redline_polygon"]) if site.get("redline_polygon") else None
    setback_poly = make_poly(site["setback_polygon"]) if site.get("setback_polygon") else None

    official_area = float(constraints.get("official_site_area_m2", redline_poly.area if redline_poly else 0.0))
    measured_area = float(redline_poly.area) if redline_poly else official_area
    governing_area = min(official_area, measured_area) if (official_area > 0 and measured_area > 0) else max(official_area, measured_area)
    if official_area > 0 and measured_area > 0:
        area_delta_pct = abs(measured_area - official_area) / official_area * 100.0
        metrics["site_area_official_m2"] = round(official_area, 2)
        metrics["site_area_measured_m2"] = round(measured_area, 2)
        if area_delta_pct > 0.5:
            warnings.append(
                f"Site area mismatch: measured CAD polygon {measured_area:.2f} m2 vs brief {official_area:.2f} m2 ({area_delta_pct:.2f}%). "
                f"Evaluating FAR conservatively against {governing_area:.2f} m2."
            )

    # 1. Buildings: 3D outer envelope setbacks, height limits, FAR, density, >54m rules, wheelchair ramps
    b_polys: Dict[str, Polygon] = {}
    b_env_polys: Dict[str, Polygon] = {}
    total_footprint = 0.0
    total_gfa = 0.0
    total_units = 0
    h_limit = float(constraints.get("height_limit_m", 9999.0))

    for b in buildings:
        bid = b["id"]
        poly = make_poly(b["footprint"])
        overhang = float(b.get("overhang_m", 0.0))
        env_poly = poly.buffer(overhang, join_style=2) if overhang > 0 else poly
        b_polys[bid] = poly
        b_env_polys[bid] = env_poly

        fp_area = poly.area
        total_footprint += fp_area
        floors = int(b.get("floors", 1))
        pilotis = bool(b.get("first_floor_pilotis", False))
        counted_floors = int(b.get("counted_floors", floors - 1 if pilotis else floors))
        if pilotis and counted_floors == floors:
            p0_fails.append(
                f"[P0-FAR] {bid}: first_floor_pilotis=True yet counted_floors==floors ({floors}) — resolve pilotis FAR vs unit-count contradiction!"
            )
        total_gfa += fp_area * counted_floors
        units_per_floor = int(b.get("units_per_floor", 0))
        total_units += units_per_floor * (floors - 1 if pilotis else floors)

        # 3D outer-envelope setback check
        if setback_poly is not None:
            if not setback_poly.buffer(1e-3).contains(env_poly):
                overflow = env_poly.difference(setback_poly).area
                p0_fails.append(
                    f"[P0-SETBACK] {bid} (incl. {overhang:.2f}m 3D overhang) breaches setback line (overflow={overflow:.2f} m2)!"
                )

        # Canopy headroom check
        if b.get("canopy_soffit_m") is not None and float(b["canopy_soffit_m"]) < 4.0 and overhang > 0:
            # Check if near any fire lane
            for fl in fire_lanes:
                fl_poly = make_poly(fl["polygon"])
                if env_poly.distance(fl_poly) < 0.5:
                    p0_fails.append(
                        f"[P0-HEADROOM] {bid} canopy soffit {b['canopy_soffit_m']:.2f}m < 4.0m encroaches on fire lane {fl['id']}!"
                    )

        # Total height check (incl. rooftop machine room)
        h_fire = float(b.get("height_fire_m", 0.0))
        h_total = float(b.get("height_total_m", h_fire))
        if h_total > h_limit + 1e-6:
            p0_fails.append(
                f"[P0-HEIGHT] {bid} total height (incl. machine room) {h_total:.2f}m > limit {h_limit:.2f}m!"
            )

        # >54m Class I High-Rise Residential rules
        if b.get("category") == "residential" and h_fire > 54.0:
            if int(b.get("num_exits", 1)) < 2:
                p1_fails.append(
                    f"[P1-EXITS] {bid} residential H_fire={h_fire:.2f}m > 54m (Class I) has only {b.get('num_exits', 1)} exit (GB 50016 mandates >= 2 / scissor stair, or drop to <= 54m)!"
                )
            if not b.get("has_refuge_room_per_unit", False):
                p1_fails.append(
                    f"[P1-REFUGE] {bid} residential H_fire={h_fire:.2f}m > 54m missing mandatory per-apartment refuge room (避难间, GB 50016 §5.5.32)!"
                )

        # Wheelchair ramp check (GB 50763 / GB 55019 <= 1:12)
        wr = b.get("wheelchair_ramp")
        if wr:
            rise = float(wr.get("rise_m", 0.0))
            run = float(wr.get("run_m", 0.0))
            width = float(wr.get("width_m", 1.2))
            if rise > 0 and (run <= 0 or (rise / run) > (1.0 / 12.0 + 1e-4)):
                ratio = run / rise if rise > 0 else 0.0
                p1_fails.append(
                    f"[P1-ACCESS] {bid} wheelchair ramp slope 1:{ratio:.2f} steeper than mandatory 1:12 (min run {rise*12:.2f}m, got {run:.2f}m)!"
                )
            if width < 1.2 - 1e-4:
                p1_fails.append(f"[P1-ACCESS] {bid} wheelchair ramp width {width:.2f}m < 1.20m!")

    # FAR, Density & Locked Unit Count checks
    if governing_area > 0:
        real_far = total_gfa / governing_area
        real_density = total_footprint / governing_area
        metrics["real_footprint_m2"] = round(total_footprint, 2)
        metrics["real_gfa_m2"] = round(total_gfa, 2)
        metrics["real_far"] = round(real_far, 4)
        metrics["real_density_pct"] = round(real_density * 100.0, 2)
        metrics["computed_total_units"] = total_units

        far_max = float(constraints.get("far_max", 99.0))
        if real_far > far_max + 1e-4:
            p0_fails.append(f"[P0-FAR] Real polygon FAR={real_far:.4f} exceeds limit {far_max:.2f}!")
        dens_max = float(constraints.get("density_max", 1.0))
        if real_density > dens_max + 1e-4:
            p0_fails.append(f"[P0-DENSITY] Real building density={real_density*100:.2f}% exceeds limit {dens_max*100:.2f}%!")

    locked_units = constraints.get("locked_total_units")
    if locked_units is not None and total_units > 0 and total_units != int(locked_units):
        p1_fails.append(
            f"[P1-LOCKED-UNITS] Computed total units={total_units} contradicts locked user constraint={locked_units}!"
        )

    # 2. Pairwise Fire Separation Matrix (GB 50016 Table 5.2.2 & §5.4.10)
    for i in range(len(buildings)):
        for j in range(i + 1, len(buildings)):
            bi, bj = buildings[i], buildings[j]
            pi, pj = b_polys[bi["id"]], b_polys[bj["id"]]
            dist = pi.distance(pj)
            hi, hj = is_high_rise(bi), is_high_rise(bj)
            req = 13.0 if (hi and hj) else (9.0 if (hi or hj) else 6.0)

            cats = {bi.get("category"), bj.get("category")}
            attached_ok = bool(bi.get("is_attached_podium") or bj.get("is_attached_podium"))

            if dist < 1e-3:
                # Zero-gap / overlap
                if "residential" in cats and "wet_market" in cats:
                    p0_fails.append(
                        f"[P0-FIRE-SEP] {bi['id']} <-> {bj['id']}: wet_market zero-gap abutment to residential is prohibited (must detach >= {req:.1f}m)!"
                    )
                elif "residential" in cats and ("commercial" in cats or "public" in cats):
                    non_res = bj if bi.get("category") == "residential" else bi
                    bay_m2 = float(non_res.get("max_single_bay_m2", non_res.get("footprint_area", 999.0)))
                    if (not attached_ok) or bay_m2 > 300.0:
                        p0_fails.append(
                            f"[P0-FIRE-SEP] {bi['id']} <-> {bj['id']}: zero-gap commercial/public abutment (bay={bay_m2:.1f} m2 > 300 m2 or not approved attached service outlet; detach >= {req:.1f}m)!"
                        )
                elif not attached_ok:
                    p0_fails.append(f"[P0-CLASH] Buildings {bi['id']} and {bj['id']} overlap/collide (dist={dist:.2f}m)!")
            elif dist < req - 1e-3:
                p0_fails.append(
                    f"[P0-FIRE-SEP] {bi['id']} <-> {bj['id']} distance={dist:.2f}m < GB 50016 minimum {req:.1f}m!"
                )

    # 3. Fire Truck Operating Pads (GB 55037 §3.4.6-3.4.7)
    pad_polys: Dict[str, Polygon] = {}
    fire_no_go_geoms: List[Any] = []
    b_map = {b["id"]: b for b in buildings}

    for pad in fire_pads:
        pid = pad["id"]
        pp = make_poly(pad["polygon"])
        pad_polys[pid] = pp
        fire_no_go_geoms.append(pp)
        if pad.get("rescue_strip_polygon"):
            fire_no_go_geoms.append(make_poly(pad["rescue_strip_polygon"]))

        plen = long_side_length(pp)
        pwid = short_side_length(pp)
        if pwid < 10.0 - 1e-3:
            p0_fails.append(f"[P0-FIREPAD] {pid} width {pwid:.2f}m < 10.0m!")

        target_id = pad.get("target_building")
        if target_id and target_id in b_map:
            tb = b_map[target_id]
            tpoly = b_polys[target_id]
            th = float(tb.get("height_fire_m", tb.get("height_total_m", 0.0)))
            req_len = long_side_length(tpoly) if th > 50.0 else 20.0
            if plen < req_len - 0.1:
                p0_fails.append(
                    f"[P0-FIREPAD] {pid} for {target_id} (H={th:.1f}m) length {plen:.2f}m < required {req_len:.2f}m (GB 55037 §3.4.6)!"
                )
            d_target = pp.distance(tpoly)
            if d_target < 5.0 - 0.05 or d_target > 10.0 + 0.05:
                p0_fails.append(
                    f"[P0-FIREPAD] {pid} distance to {target_id} is {d_target:.2f}m (must be within 5.0-10.0m)!"
                )
            # Build rescue strip hull between pad and target facade if not explicitly provided
            if not pad.get("rescue_strip_polygon"):
                fire_no_go_geoms.append(pp.union(tpoly).convex_hull.difference(tpoly))

        # Check pad vs ALL buildings
        for bid, bp in b_polys.items():
            ov = pp.intersection(bp).area
            if ov > 1e-3:
                p0_fails.append(f"[P0-FIREPAD] {pid} overlaps building {bid} by {ov:.2f} m2!")

    # Pairwise pad overlap
    pad_ids = list(pad_polys.keys())
    for i in range(len(pad_ids)):
        for j in range(i + 1, len(pad_ids)):
            ov = pad_polys[pad_ids[i]].intersection(pad_polys[pad_ids[j]]).area
            if ov > 1e-3:
                p0_fails.append(f"[P0-FIREPAD] {pad_ids[i]} overlaps {pad_ids[j]} by {ov:.2f} m2!")

    # 4. Fire Lane Network Connectivity & Clear Width
    lane_polys: List[Polygon] = []
    for fl in fire_lanes:
        fp = make_poly(fl["polygon"])
        lane_polys.append(fp)
        fire_no_go_geoms.append(fp)
        cw = float(fl.get("clear_width_m", short_side_length(fp)))
        if cw < 4.0 - 1e-3:
            p0_fails.append(f"[P0-FIRELANE] {fl['id']} clear width {cw:.2f}m < 4.0m!")
        tr = fl.get("turning_radius_m")
        if tr is not None and float(tr) < 9.0 - 1e-3:
            p0_fails.append(f"[P0-FIRELANE] {fl['id']} turning radius {float(tr):.2f}m < 9.0m!")
        for bid, bp in b_polys.items():
            ov = fp.intersection(bp).area
            if ov > 1e-3:
                p0_fails.append(f"[P0-FIRELANE] {fl['id']} cuts through building {bid} ({ov:.2f} m2)!")

    if lane_polys:
        lane_union = unary_union(lane_polys)
        if lane_union.geom_type != "Polygon":
            num_parts = len(getattr(lane_union, "geoms", []))
            p0_fails.append(
                f"[P0-FIRELANE] Fire lane network is DISCONNECTED ({num_parts} separate components — dead-end fire lane)!"
            )
        for pid, pp in pad_polys.items():
            if pp.distance(lane_union) > 0.25:
                p0_fails.append(
                    f"[P0-FIREPAD] {pid} is disconnected from the fire lane network (gap={pp.distance(lane_union):.2f}m)!"
                )

    # 5. Obstacles (Trees, Lamps, Playgrounds, Water) vs fire_no_go
    if fire_no_go_geoms and obstacles:
        no_go_union = unary_union(fire_no_go_geoms)
        for obs in obstacles:
            oid = obs["id"]
            okind = obs.get("kind", "obstacle")
            if obs.get("polygon"):
                og = make_poly(obs["polygon"])
            elif obs.get("point"):
                r = float(obs.get("radius_m", 0.2))
                og = Point(obs["point"]).buffer(max(r, 0.1))
            else:
                continue
            if og.intersects(no_go_union):
                ov = og.intersection(no_go_union).area
                p0_fails.append(
                    f"[P0-OBSTACLE] {okind} '{oid}' intrudes into fire pad / rescue strip / fire lane (overlap={ov:.2f} m2)!"
                )

    # 6. Site Buffer & Stormwater Drainage Grade
    if site.get("gate_barrier_setback_m") is not None and float(site["gate_barrier_setback_m"]) < 5.5 - 1e-3:
        p0_fails.append(
            f"[P0-ACCESS] Gate barrier setback {float(site['gate_barrier_setback_m']):.2f}m < 5.50m vehicle buffer!"
        )
    if site.get("outdoor_grade_m") is not None and site.get("municipal_road_grade_m") is not None:
        if float(site["outdoor_grade_m"]) <= float(site["municipal_road_grade_m"]):
            p0_fails.append(
                f"[P0-DRAINAGE] Outdoor site grade ({site['outdoor_grade_m']}m) <= municipal road ({site['municipal_road_grade_m']}m) — stormwater backflow risk!"
            )

    # 7. Underground Garage Compliance (GB 50067 & JGJ 100) + Soil Cover
    if garage:
        req_stalls = int(garage.get("required_stalls", 0))
        prov_stalls = int(garage.get("provided_stalls", req_stalls))
        exits = int(garage.get("exit_count", 0))
        dbl_exits = int(garage.get("double_lane_exit_count", 0))
        b_floors = max(1, int(garage.get("basement_floors", 1)))
        b_area = float(garage.get("single_floor_area_m2", 0.0)) * b_floors
        soil_cover = float(garage.get("soil_cover_m", 0.0))
        roof_slab = float(garage.get("roof_slab_m", 0.35))
        b1_h = float(garage.get("b1_height_m", 3.9))

        if prov_stalls < req_stalls:
            p0_fails.append(f"[P0-GARAGE] Provided stalls ({prov_stalls}) < required ({req_stalls})!")
        if prov_stalls > 100 and exits < 2:
            p0_fails.append(
                f"[P0-GARAGE] {prov_stalls}-car garage has only {exits} exit (GB 50067 §6.0.9 mandates >= 2 dispersed exits)!"
            )
        if prov_stalls > 500 and dbl_exits < 2:
            p0_fails.append(
                f"[P0-GARAGE] {prov_stalls}-car Class I garage (>500 cars) needs >= 2 double-lane exits (JGJ 100 Table 4.2.6; got {dbl_exits})!"
            )
        if b_area > 0 and prov_stalls > 0:
            m2_per_car = b_area / prov_stalls
            metrics["garage_m2_per_car"] = round(m2_per_car, 2)
            if m2_per_car < 38.0:
                p0_fails.append(
                    f"[P0-GARAGE] Garage area/car = {m2_per_car:.2f} m2/car < 38.0 m2/car (total {b_area:.1f} m2 across {b_floors}F cannot fit {prov_stalls} cars)!"
                )
        if soil_cover < 1.50 - 1e-3:
            p0_fails.append(
                f"[P0-SOIL] Basement roof soil cover {soil_cover:.2f}m < 1.50m (collapses large-tree survival & 100% green-ratio credit)!"
            )
        # Ramp slope & buffer check
        drop = soil_cover + roof_slab + b1_h
        min_ramp_no_buf = (drop - 2.0 * 3.6 * 0.075) / 0.15 + 7.2
        for ramp in garage.get("ramps", []):
            rid = ramp.get("id", "ramp")
            hlen = float(ramp.get("horizontal_length_m", 0.0))
            buf = float(ramp.get("buffer_length_m", 0.0))
            eff_slope_pct = (drop / hlen * 100.0) if hlen > 0 else 999.0
            if hlen < min_ramp_no_buf - 0.1:
                p0_fails.append(
                    f"[P0-RAMP] {rid} horizontal length {hlen:.2f}m (avg slope {eff_slope_pct:.1f}%) < min {min_ramp_no_buf:.2f}m for 15% max slope + 7.5% transitions (drop={drop:.2f}m)!"
                )
            if buf < 5.5 - 1e-3:
                p0_fails.append(f"[P0-RAMP] {rid} flat entry buffer {buf:.2f}m < 5.50m!")

        # Accessible & non-motorized quotas
        acc_stalls = garage.get("accessible_stalls")
        if acc_stalls is not None and prov_stalls > 0:
            req_acc = max(2, math.ceil(prov_stalls * 0.02))
            if int(acc_stalls) < req_acc:
                p1_fails.append(f"[P1-ACCESS] Accessible stalls ({acc_stalls}) < required {req_acc}!")
        nm_req = int(garage.get("non_motor_stalls_required", 0))
        nm_prov = int(garage.get("non_motor_stalls_provided", nm_req))
        if nm_prov < nm_req:
            p0_fails.append(f"[P0-NONMOTOR] Non-motorized stalls ({nm_prov}) < required ({nm_req})!")

    # Pure green ratio check (if redline + hardscapes known)
    if redline_poly is not None and governing_area > 0:
        hard_geoms: List[Any] = list(b_polys.values()) + lane_polys + list(pad_polys.values())
        for obs in obstacles:
            if obs.get("kind") in ("playground", "structure") and obs.get("polygon"):
                hard_geoms.append(make_poly(obs["polygon"]))
        for ramp in garage.get("ramps", []):
            if ramp.get("polygon"):
                hard_geoms.append(make_poly(ramp["polygon"]))
        hard_area = unary_union(hard_geoms).intersection(redline_poly).area if hard_geoms else 0.0
        pure_green_ratio = max(0.0, (redline_poly.area - hard_area) / redline_poly.area)
        metrics["pure_green_ratio_pct"] = round(pure_green_ratio * 100.0, 2)
        green_min = float(constraints.get("green_ratio_min", 0.0))
        if green_min > 0 and pure_green_ratio < green_min - 1e-4:
            p0_fails.append(
                f"[P0-GREEN] Pure soft green ratio (excl. fire pads & hardscape) = {pure_green_ratio*100:.2f}% < minimum {green_min*100:.2f}%!"
            )

    # 8. E-bike charging sheds (>=6m) & Garbage stations (>=10m & downwind)
    res_polys = [(b["id"], b_polys[b["id"]]) for b in buildings if b.get("category") == "residential"]
    for shed in amenities.get("ebike_sheds", []):
        sp = make_poly(shed["polygon"])
        for bid, rp in res_polys:
            d = sp.distance(rp)
            if d < 6.0 - 1e-3:
                p0_fails.append(
                    f"[P0-EBIKE] Charging shed '{shed['id']}' is {d:.2f}m from residential {bid} (must be >= 6.0m)!"
                )

    wind_from = constraints.get("prevailing_wind_from_deg")
    for gs in amenities.get("garbage_stations", []):
        gp = make_poly(gs["polygon"])
        for bid, rp in res_polys:
            d = gp.distance(rp)
            if d < 10.0 - 1e-3:
                p0_fails.append(
                    f"[P0-GARBAGE] Garbage station '{gs['id']}' is {d:.2f}m from residential {bid} (must be >= 10.0m)!"
                )
        if wind_from is not None and gs.get("quadrant_deg") is not None:
            if angular_diff_deg(float(gs["quadrant_deg"]), float(wind_from)) < 60.0:
                p0_fails.append(
                    f"[P0-GARBAGE] Garbage station '{gs['id']}' at azimuth {gs['quadrant_deg']}° sits UPWIND of prevailing wind from {wind_from}°!"
                )

    # 9. Section Kinematics & Structural Clearance Gate (P1)
    for sec in sections:
        sid = sec.get("id", "section")
        # Basement elevation math check
        if all(k in sec for k in ("outdoor_z_mm", "soil_cover_mm", "roof_slab_mm", "b1_height_mm", "b1_floor_z_mm")):
            expected_b1 = float(sec["outdoor_z_mm"]) - float(sec["soil_cover_mm"]) - float(sec["roof_slab_mm"]) - float(sec["b1_height_mm"])
            actual_b1 = float(sec["b1_floor_z_mm"])
            if abs(expected_b1 - actual_b1) > 10.0:
                p1_fails.append(
                    f"[P1-SEC-MATH] {sid}: outdoor({sec['outdoor_z_mm']}) - soil({sec['soil_cover_mm']}) - slab({sec['roof_slab_mm']}) - b1_h({sec['b1_height_mm']}) = {expected_b1:.0f}mm != drawn b1_floor({actual_b1:.0f}mm)!"
                )

        slab_boxes = []
        for sl in sec.get("slabs", []):
            s0, s1 = sorted((float(sl["s0_mm"]), float(sl["s1_mm"])))
            zb, zt = sorted((float(sl["z_bot_mm"]), float(sl["z_top_mm"])))
            slab_boxes.append((sl.get("id", "slab"), box(s0, zb, s1, zt), s0, s1, zb, zt))

        # Stair tread/riser kinematics & slab-through-stair check
        for st in sec.get("stairs", []):
            stid = st.get("id", "stair")
            s0, s1 = float(st["s0_mm"]), float(st["s1_mm"])
            z0, z1 = float(st["z0_mm"]), float(st["z1_mm"])
            nr = int(st["num_risers"])
            nt = int(st.get("num_treads", max(1, nr - 1)))
            fw = float(st.get("flight_width_mm", 1100.0))

            run = abs(s1 - s0)
            rise = abs(z1 - z0)
            tread_w = run / nt if nt > 0 else 0.0
            riser_h = rise / nr if nr > 0 else 0.0
            step_formula = 2.0 * riser_h + tread_w

            if tread_w < 260.0 - 0.5 or tread_w > 300.0 + 0.5:
                p1_fails.append(
                    f"[P1-STAIR] {sid}/{stid}: tread width {tread_w:.1f}mm outside GB 50352 residential range [260, 300]mm!"
                )
            if riser_h < 140.0 - 0.5 or riser_h > 175.0 + 0.5:
                p1_fails.append(
                    f"[P1-STAIR] {sid}/{stid}: riser height {riser_h:.1f}mm outside [140, 175]mm!"
                )
            if step_formula < 550.0 or step_formula > 650.0:
                p1_fails.append(
                    f"[P1-STAIR] {sid}/{stid}: 2R+T = {step_formula:.1f}mm outside ergonomic range [550, 650]mm!"
                )
            if fw < 1100.0 - 0.5:
                p1_fails.append(f"[P1-STAIR] {sid}/{stid}: flight width {fw:.0f}mm < 1100mm!")

            # Check slab slicing through stair flight interior (shrunk 50mm at start/end landing contacts)
            s_lo, s_hi = sorted((s0, s1))
            z_lo, z_hi = sorted((z0, z1))
            if s_hi - s_lo > 120.0 and z_hi - z_lo > 120.0:
                flight_inner = box(s_lo + 60.0, z_lo + 60.0, s_hi - 60.0, z_hi - 60.0)
                for sl_id, sl_box, sl_s0, sl_s1, sl_zb, sl_zt in slab_boxes:
                    if flight_inner.intersects(sl_box):
                        p1_fails.append(
                            f"[P1-SLAB-CLASH] {sid}: slab '{sl_id}' slices directly through stair flight '{stid}'!"
                        )
                    # Check overhead headroom along flight
                    overlap_s = min(s_hi, sl_s1) - max(s_lo, sl_s0)
                    if overlap_s > 100.0 and sl_zb > z_lo:
                        # Worst-case stair top z underneath this slab
                        mid_z = z_hi if (sl_s0 <= s_hi and sl_s1 >= s_lo) else z_lo
                        # Linearly interpolate highest stair z within horizontal overlap
                        ov_s0, ov_s1 = max(s_lo, sl_s0), min(s_hi, sl_s1)
                        t_a = (ov_s0 - s0) / (s1 - s0) if s1 != s0 else 0.0
                        t_b = (ov_s1 - s0) / (s1 - s0) if s1 != s0 else 1.0
                        max_stair_z = max(z0 + t_a * (z1 - z0), z0 + t_b * (z1 - z0))
                        headroom = sl_zb - max_stair_z
                        if 0.0 < headroom < 2200.0 - 1.0:
                            p1_fails.append(
                                f"[P1-HEADROOM] {sid}: stair '{stid}' headroom under slab '{sl_id}' is {headroom:.0f}mm < 2200mm!"
                            )

        # Door headroom collision check (catches 2200mm 1F door hitting 1750mm half-landing beam!)
        for dr in sec.get("doors", []):
            did = dr.get("id", "door")
            ds0, ds1 = sorted((float(dr["s0_mm"]), float(dr["s1_mm"])))
            dzb, dzt = float(dr["z_bot_mm"]), float(dr["z_top_mm"])
            for sl_id, _sl_box, sl_s0, sl_s1, sl_zb, _sl_zt in slab_boxes:
                if min(ds1, sl_s1) - max(ds0, sl_s0) > 10.0 and sl_zb > dzb:
                    if sl_zb < dzt:
                        p1_fails.append(
                            f"[P1-DOOR-CLASH] {sid}: door '{did}' top ({dzt:.0f}mm) collides into overhead slab/beam '{sl_id}' soffit ({sl_zb:.0f}mm)!"
                        )
                    elif (sl_zb - dzb) < 2000.0 - 1.0:
                        p1_fails.append(
                            f"[P1-DOOR-HEADROOM] {sid}: door '{did}' clear headroom under '{sl_id}' is {sl_zb - dzb:.0f}mm < 2000mm!"
                        )

    passed = (len(p0_fails) == 0) and (len(p1_fails) == 0)
    return {
        "passed": passed,
        "summary": {
            "p0_failures": len(p0_fails),
            "p1_failures": len(p1_fails),
            "warnings": len(warnings),
        },
        "metrics": metrics,
        "p0_fails": p0_fails,
        "p1_fails": p1_fails,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="CAD Guardian Architectural & Section Compliance Gate")
    parser.add_argument("spec_json", help="Path to project_ssot.json spec file")
    args = parser.parse_args()

    with open(args.spec_json, "r", encoding="utf-8") as f:
        spec = json.load(f)

    result = run_audit(spec)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
