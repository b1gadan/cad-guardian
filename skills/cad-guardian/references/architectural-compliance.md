# Architectural Code Compliance, Kinematics & Cross-Artifact Sync Gates

This reference encodes the mandatory Chinese architectural & urban planning redlines,
structural section kinematics checks, geospatial orientation rules, and CAD↔SU↔Sunlight↔A3
synchronization discipline enforced by `scripts/arch_compliance_check.py`.

---

## 1. P0 Mandatory Site & Fire-Safety Redlines (Zero-Tolerance Veto Items)

### 1.1 Setbacks & **3D Outer Envelope** Check
- **Trap:** Passing 2D structural-wall setback checks, then adding `1.5–2.6 m` projecting entrance portals, 1F canopies, cornices, or balconies in 3D/CAD that breach setbacks AND drop below the mandatory **`4.0 m` fire-lane vertical headroom** (`GB 55037-2022 §3.4.2`).
- **Rule:** Check setbacks and fire-lane clearance against the **3D outer envelope** (`wall_footprint + max_overhang`), AND assert `canopy_soffit_z >= 4.0 m` wherever any projection nears a fire lane.

### 1.2 Pairwise Fire Separation Matrix (`GB 50016-2014 (2018)` Table 5.2.2 / `GB 55037-2022`)
Compute exact wall-to-wall minimum distance between **every pair `(i, j)`** of buildings:
- High-rise (`H > 27 m` residential / `H > 24 m` public) ↔ High-rise: **`>= 13.0 m`**
- High-rise ↔ Multi-story (`<= 24 m`, Class I/II): **`>= 9.0 m`**
- Multi-story ↔ Multi-story: **`>= 6.0 m`**
- **Reject `0 < dist < code_min` (e.g., `0.22 m` unbuildable fire-flue gap!)** AND reject zero-clearance commercial/wet-market abutment (`> 300 m²` supermarkets, wet markets, or non-service-outlet public functions MUST be detached `>= 9.0 m` from high-rise residential). If 1F commercial service outlets (`商业服务网点`) sit at a tower base (`GB 50016 §5.4.10` / `GB 55037 §4.3.1`), enforce `<= 300 m²` per bay, `2.0 h` firewalls, `1.5 h` slabs, completely separated opposite-side residential lobbies, and NO wet market/fresh supermarket inside residential bases.

### 1.3 Fire Truck Operating Pads (`消防车登高操作场地` — `GB 55037 §3.4.6–3.4.7`, `GB 50016 §7.2.1–7.2.2`)
- **Length:** If `H > 50 m`, pad MUST run continuously along at least **one full long side** (`pad_length >= building_long_side`, e.g., `>= 30–32.3 m` — NOT the `20 m` minimum for `<= 50 m` buildings!). Width `>= 10.0 m`.
- **Distance:** Inner edge `5.0 m <= dist <= 10.0 m` from the **entire** rescue facade (including recessed wings of T-shaped towers — never `17.6 m`!).
- **Zero Collisions & Obstacles (`fire_no_go`):**
  - `pad_i ∩ building_j == ∅`, `pad_i ∩ pad_j == ∅`, `pad_i ∩ playground/water/structure == ∅`.
  - **ZERO trees, tree canopies, or lamp posts** inside ANY fire pad OR inside the `5–10 m` rescue strip between pad and building facade! Every landscape/lighting placement call must pass the `fire_no_go` exclusion polygon check.

### 1.4 Fire Lane Network Connectivity & Clear Width (`GB 55037 §3.4.2`)
- Union all fire-lane polygons (`unary_union`) and assert:
  1. **Exactly 1 connected component** (zero dead-end disconnected internal lanes!).
  2. Every fire pad touches/connects seamlessly to the fire-lane union.
  3. **Clear width `>= 4.0 m`** (6.0 m outer ring preferred) **after subtracting** garage ramp chutes, gate columns, and trees; clear headroom **`>= 4.0 m`**; inner turning radius **`>= 9.0 m`** (`>= 12.0 m` for high-rise fire trucks).
  4. Distance from fire lane inner edge to building exterior wall **`>= 5.0 m`** (recommended; flag `< 5.0 m`).
  5. Every vehicle entry/exit and surface parking bay connects strictly to **permitted curb-cut segments** (zero violations of official control-plan no-curb-cut lines / corner prohibition zones; zero perpendicular stalls reversing directly into municipal roads; gate barrier setback **`>= 5.5 m`** from redline).

### 1.5 Underground Garage Compliance (`GB 50067-2014 §6.0.9–6.0.10`, `JGJ 100-2015`)
- **Classification & Exits:**
  - `> 100` cars or `> 4,000 m²`: **`>= 2` dispersed vehicular exits** (`>= 10 m` apart).
  - `> 300` cars (Class I) / `> 500` cars (`JGJ 100 Table 4.2.6`): **`>= 2` double-lane exits (`>= 4` lanes total)**, never 1 exit!
- **Ramp Slope & Length (`JGJ 100 §4.2.9`):**
  - Compute exact vertical drop `drop = soil_cover + roof_slab + b1_height`.
  - Max straight ramp slope **`<= 15.0%`** (plus `2 × 3.6 m` at `7.5%` transitions and `5.5 m` flat exit buffer).
  - Minimum horizontal length: `min_len = (drop - 2 * 3.6 * 0.075) / 0.15 + 7.2 + 5.5` (typically **`41–47 m`** for `4.8–5.7 m` drop — never a schematic `14 m` ramp at `34%–41%` slope!).
  - Verify ramp geometry does **not** collide with tower foundations or narrow the fire ring `< 4.0 m`.
- **Single-Floor Capacity:** Assert `basement_area / required_stalls >= 38.0 m²/car` (accounting for cores, MEP, civil defense, ramps). If single floor cannot fit required stalls, automatically require **B1 + B2** (partial or full two-level basement).

### 1.6 Soil Cover, Pure Green Ratio & Real-Polygon FAR
- **Basement Roof Soil Cover (`JGJ 155`):** Large-tree planting & 100% green-ratio credit over basement roofs requires **`soil_cover >= 1.50 m`** (never `0.60 m` or mathematically `0.00 m`!).
- **Pure Green Ratio:** Compute `green_area = site_area - union(real_footprints, roads, hard_plazas, ramps, hard_fire_pads)`. Do NOT inflate green ratio by counting paved fire pads at 100% when statutory pure green falls below `40%`.
- **Real-Polygon FAR & Density:** Compute every building footprint directly from exact closed CAD/SU vertices (`shoelace`), check `real_FAR <= FAR_max` against `min(CAD_redline_area, brief_area)` (or explicitly document official redline delta `> 0.5%`), and keep 1F pilotis GFA exemption strictly consistent with total unit count (never simultaneously exempt 1F pilotis from FAR while counting 1F units in total households!).
- **Consistent Height Accounting (`H_total <= H_limit`):** Compute and report ALL THREE: `H_fire` (outdoor ground to top floor finish -> triggers 54 m Class I rules), `H_parapet`, and `H_total` (including rooftop elevator machine room / stair bulkhead `+3.3–4.0 m`). Never quietly drop rooftop machine rooms to pretend `<= 80 m`!

### 1.7 Site Amenities, Accessibility & Hygiene Clearances
- **Wheelchair Ramps (`GB 50763` / `GB 55019`):** `slope <= 1:12` (`run >= 12.0 * rise`), width `>= 1.2 m`, `1.5 m` landings — never `1:7`! Include dedicated **accessible parking stalls** (`>= 2` or `>= 2%`) in both CAD and index table.
- **E-Bike Charging Sheds:** `dist(shed, residential_wall/exit) >= 6.0 m` (never `0.0 m` flush!); meet total non-motorized parking quota in CAD + index table.
- **Garbage Collection Station:** `dist(garbage, residential_wall) >= 10.0 m` (min `8 m`) AND placed strictly on the **downwind side** of the prevailing local wind direction.
- **Site Drainage:** `indoor_±0.000 > outdoor_grade > municipal_road_elevation` (prevents stormwater backflow!).

---

## 2. P1 Monomer Residential & Section Kinematics Redlines

### 2.1 High-Rise Height-Threshold State Machine (`GB 50016` / `GB 55037`)
- **`H > 54.0 m` (Class I High-Rise Residential):**
  - **Mandatory per-apartment refuge room (`避难间`, `GB 50016 §5.5.32`):** exterior wall, openable window, `>= 1.00 h` fire partition, `FM乙` fire door — must appear on EVERY unit & monomer plan.
  - **Mandatory `>= 2` safety exits** (or compliant scissor stair with `>= 1.00 h` center divider, independent smoke-proof vestibules `>= 4.5 m²` each or combined fire-elevator vestibule `>= 12.0 m²` with short side `>= 2.4 m`, exit door center spacing `>= 5.0 m`, ZERO pass-through `穿套前室`).
  - **Guard against silent downgrade:** If a user asks to change a `> 54 m` building (e.g., `18F, 55.8 m`) to single-stair `一梯两户`, **STOP and flag the conflict immediately** — propose dropping to `17F (H <= 54.0 m)` before generating downstream sections!
- **Dedicated Plan per Distinct Footprint:** Never substitute Type B (`20.5 m` deep) for Type C (`22.3 m` deep). Include mandatory **1F Plan** (north arrow, section cut line, apron, ramps, canopy dashed line, mailboxes, 1F/basement stair fire separation).

### 2.2 Section Structural & Stair Kinematics Gate (`GB 50352`, `GB 50096`, `GB 50016 §6.4.4`)
Run `scripts/arch_compliance_check.py` on every section definition BEFORE emitting AutoLISP:
1. **Stair Tread & Riser:** `260 <= tread_w <= 300 mm`, `140 <= riser_h <= 175 mm`, `550 <= 2*riser_h + tread_w <= 650 mm`, `flight_width >= 1100 mm`, `landing_depth >= flight_width` (catches `189 mm` compressed 42.8° ladders!).
2. **Zero Slab-Through-Stair Intersections:** Assert NO cut floor slab polygon overlaps any stair flight bounding box (catches B1 slab sealing off the B2→B1 stairwell shaft!).
3. **Headroom Clearance:** For every door (`door_top_z`) and every stair landing/tread, assert vertical clearance to overhead slab/beam soffit **`>= 2000 mm`** at landings/doors and **`>= 2200 mm`** along flights (catches `2200 mm` 1F exit door smashing into `1750 mm` half-landing beam soffit!).
4. **Basement-to-Ground Fire Separation:** Stairs MUST continue into B1/B2 (never terminate abruptly at `±0.000`) with a `>= 2.00 h` fire separation wall + `FM乙` door at 1F, **AND** `>= 1200 mm` clear landing depth on BOTH sides of the fire wall (never plant the wall directly on step 1!).
5. **Section Elevation Arithmetic:** Assert `outdoor_z - soil_cover - roof_slab - b1_height == b1_floor_z` (prevents `0.00 m` drawn soil cover contradicting `0.60 m` / `1.50 m` text!).
6. **Top-Floor Window & Guardrail Sanity:** Assert every stairwell window height `>= 900 mm` and roof guardrail does not cross the top stair arrival path.

---

## 3. P2 True-North Orientation, Daylight & Geospatial Calibration

1. **Kabsch 2D Rigid-Body GIS Calibration:** Never eyeball `lat0`/`lon0` or `"约 18°"` rotation from satellite screenshots (causes `176 m` city-block shifts and colliding neighbors!). Match `>= 4` CAD road-intersection vertices to OSM/GIS nodes via Kabsch rigid-body fit and assert **max corner residual `< 1.5 m`**. Note Chinese surveying convention (`X = North, Y = East`) vs CAD (`X = East, Y = North`).
2. **True-North Single Parameter (`true_north_azimuth_deg`):** When rotating a site plan orthogonally for drafting, store `true_north_azimuth_deg` in `project_ssot.json` and propagate it identically to:
   - CAD rotated North arrow (NEVER leave `↑ N` pointing straight up on a rotated plan!),
   - SketchUp `shadow_info['NorthAngle']`,
   - Solar daylight simulator (`pybdshadow` / custom raycaster).
3. **Mandatory Daylight Re-Run on Every Geometry Change:** Re-run true-North Great Cold Day (`GB 50180`) daylight simulation (including **surrounding high-rise neighbors** AND **podium/commercial blocks**, e.g. 3F `12.6 m` south commercial `9.5 m` from 1F apartments = `0.0 h` daylight!) after ANY building shift, height change, or pilotis removal. Never rationalize `< 2.0 h` failures with text-only notes!

---

## 4. P3 Single-Source-of-Truth (`project_ssot.json`) & Atomic Multi-Pipeline Sync

Maintain `project_ssot.json` (see `templates/project_ssot.schema.json`) as the **only** source of
coordinates, floor counts, heights, locked brief quotas, and True-North transform:
- **Lock Brief Parameters:** Echo and lock user-specified `total_units`, `unit_mix`, `commercial_area`, `FAR_max`, `height_max`, and `mandatory_facilities[]` at Phase 0. Never silently alter locked targets.
- **Dependency Staleness Tracking:** Whenever CAD geometry or `project_ssot.json` changes, mark downstream `SketchUp .skp`, `sunlight_analysis`, `elevations/sections`, and `A3 PDF booklet` as `STALE` until regenerated with matching `ssot_sha256`. Zero 3-way contradictions (e.g., 1F solid vs pilotis, old vs new `FAR`, old vs new renders)!
- **Atomic Re-Audit After Local Fixes:** Never apply a "whack-a-mole" local patch (moving parking, shifting rows) without re-running the **entire** compliance suite!
