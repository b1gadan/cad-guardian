# Surgical Editing, Native Style Fidelity & Visual Verification Guide

One of the highest-impact failures observed in AI CAD workflows is **destroying authentic human
drafting style** via robotic procedural redraws, silently deleting blocks/arcs during copies,
or declaring "verified" using a flawed renderer that shares the editor's blind spots.

---

## 1. Doctrine: Edit-in-Place Native-Style First

### Why Users Reject AI Redraws ("不像人/学生画的")
When asked to modify an existing user CAD drawing (e.g., widen a living room, adjust a core from
2 elevators to 1 elevator, fix a wing), AI frequently throws away the real drawing and runs a
Python script to redraw it from scratch — producing:
- Artificial machine-prefixed layers (`REV-01-*`, `V3-*`) and bright rainbow ACI colors (`1/2/3/4`);
- Sterile rectangle furniture (`rect()` beds/sofas) instead of the user's real CAD furniture/sanitary blocks;
- Loud yellow "AI showcase frames" (`【修改合规版对照区】`), dense red callout spam, and synthetic tables;
- Complete loss of the studio's authentic drafting texture (`粉刷层` plaster lines, `Q-墙柱线`, native `HXTXT` room text style, real `_DBLK`/`_WBLK` door/window blocks).

### Mandatory Surgical Editing Protocol
1. **Never Redraw From Scratch When Source Geometry Exists** (unless the user explicitly requests a brand-new drawing).
2. **Discover Everything on the Canvas First.** Run `python scripts/dxf_inventory.py` across the ENTIRE model space. Real floorplans and reusable block libraries frequently sit far from `(0, 0)` (e.g., `X < 0` or `X > 200,000`) or inside nested `INSERT` blocks.
3. **Copy Safely, Then Edit Surgically.**
   - Place the modified version safely offset beside or below the original (preserving the original untouched!) using `templates/safe_surgical_copy.lsp` (native `(ssget "_W")` + `COPYMODE=1` + `CMDACTIVE` bit-1 mask).
   - Perform minimal edits (`MOVE`, `ROTATE`, `MIRROR`, vertex-level `STRETCH`, selective `ERASE` of only the targeted core/wall segment, and cloning existing door/window/furniture blocks from elsewhere in the same DWG).
4. **100% Native Layer, Font & Block Parity.**
   - Query the source drawing's exact layer names, text style names (`HXTXT`, etc.), text heights, colors, and block names from `dxf_inventory.py`, and use ONLY those native conventions for new/patched elements.
   - Never add decorative AI banners, boastful compliance stamps, or machine-prefixed layers to studio drawings.
5. **Respect Plan Tilt Angle (`theta`).**
   - Manually edited user drawings can be tilted slightly (e.g., `-0.27°` = `25.6 mm` drift across `5.4 m`).
   - Check `dominant_angle_deg` from `dxf_inventory.py`. If `|theta| > 0.02°`, transform replacement geometry into the plan's local frame `(origin, theta)` so wall T-junctions snap within `<= 2 mm` (or explicitly ask the user before straightening).
6. **Verify Plan Orientation (South-Down Check).**
   - CAD detail libraries sometimes store a unit plan mirrored or upside-down (South-up!).
   - Before rendering or extruding into 3D, check room label centroids (`客厅`/`主卧`/`阳台` vs `电梯厅`/`楼梯间`/`北连廊`/`厨房`) and verify consistent orientation across all unit types.

---

## 2. Blueprint Drafting Completeness (When Creating New Plans/Masterplans/Sections)

Avoid generating bare "schematic box" drawings (e.g., 300 solid rectangles + text dumps). Every
architectural CAD deliverable must include real drafting craft:

### Floor Plans
- **Declarative Room-Box Model First:** Every room has exact `(x0, y0, x1, y1)`; assert `abs(sum(room_areas) - claimed_unit_area) <= 5%`, `min_dim(bedroom) >= 2400 mm`, `min_dim(living) >= 3300 mm`, `min_dim(kitchen) >= 1500 mm`, `min_dim(bath) >= 1400 mm`.
- **Wall-Opening Boolean Subtraction:** Always split/trim walls at every door and window opening — **never** stamp door/window symbols on top of uncut solid walls!
- **Real Architectural Symbols:**
  - Door swing leaf perpendicular (`90°` open) with `90°` arc, never flat along the closed threshold.
  - Axis bubbles strictly **outside** the building bounding box (`offset >= 1500 mm` past exterior wall), never centered inside rooms!
  - Room-connectivity graph check: every habitable room must be reachable from the unit entry door via door openings (prevents sealed dead bunker strips!).
  - Zero overlap of elevators, stair flights, shafts, and structural columns.
  - Blackened shear walls/columns (`SOLID` hatch), 2-tier exterior axis/total dimensions, and real associative `DIMENSION` entities (never fake line+text dimensions).

### Master Plans
- Distinct loaded linetypes (`DASHED` for basement & canopy projection, `CENTER` for road centerlines & axes) with scale-appropriate `LTSCALE`.
- Real curved `ARC`/fillet road turns (`R >= 9 m` / `R >= 12 m` for high-rise fire trucks) — never sharp `90°` corners labeled `"R>=12m"`.
- Complete mandatory annotations: building corner coordinates, floor counts & `±0.000` elevations, road widths & control elevations (`>= 0.3%` drainage slope arrows), perimeter fence, entrances with `>= 5.5 m` vehicle buffer, non-motorized & accessible parking, garbage station, wind rose, rotated **True-North** compass matching site rotation, and programmatic index table.

### Sections
- Single wide `LWPOLYLINE` (`constant_width = 100 mm` at 1:100, layer LW `70`) for the cut ground line — never 3 offset lines stacked `40 mm` apart.
- `SOLID` hatch for cut RC walls/slabs/beams; `ANSI31` for cut earth/soil below grade.
- Non-overlapping 2D text & monotonic leader placement (`assert zero_text_overlaps` before emitting AutoLISP).

---

## 3. Anti-Blind-Spot Verification Protocol

### Why Self-Review Fails ("Shared Blind-Spot Renderer")
A custom Python `ezdxf` + `matplotlib` preview script that skips `INSERT` expansion, `ELLIPSE`
entities, and `e.ocs().to_wcs()` transforms will make a **doorless, windowless broken copy**
look 100% identical to the intact source!

### Mandatory 3-Layer Verification Gate
1. **Layer 1 — Quantitative WCS Entity Diff (`scripts/dxf_edit_diff.py`):**
   - Compare `Counter((dxftype, layer))` AND `INSERT` block counts between source WCS bbox and target WCS bbox (or before/after DXFs).
   - **Hard abort (exit 1)** on ANY unplanned drop in `INSERT`, `ARC`, `CIRCLE`, `ELLIPSE`, `LWPOLYLINE`, `POLYLINE`, `HATCH`, `TEXT`, or `ACAD_PROXY_ENTITY`.
   - Assert zero `?` replacement characters in newly created `TEXT`/`MTEXT`.
2. **Layer 2 — Independent Visual Rendering:**
   - Render via **AutoCAD itself** (`screenshot` or headless `_.PLOT` to PNG/PDF), OR `ezdxf.addons.drawing` (which natively handles OCS, nested `INSERT`, `ELLIPSE`, and `HATCH`).
   - Inspect **BOTH** full-sheet overview AND zoomed detail crops of:
     - Modified cores & door/window junctions (confirm all door swing arcs & window blocks exist!);
     - Section stair-slab junctions (1F fire separation, B1/B2 stairwell voids, roof landing);
     - Dense annotation/table areas (zero text-on-line or text-on-table collisions).
3. **Layer 3 — Adversarial Audit Pass (Proactive, Never Wait for User):**
   - Before declaring any drawing finished, run an adversarial QA pass (using a separate read-only visual QA subagent when handling multiple high-res images or in >150k-token sessions to preserve prompt cache).
   - Never claim a metric (`虚线`, `≥ 9.6m`, `FAR 2.77`, `100% 合规`) unless emitted directly by a verification script inspecting the **saved** file.

---

## 4. Non-Destructive Versioning & Session Hygiene

- **Version Isolation:** Never overwrite a previous accepted scheme in-place (`Scheme_V1/`, `Scheme_V2/`, or `_v2.dwg` / `_v3.dwg`). Record SHA-256 or timestamps of archived versions to prove 0 bytes modified.
- **No Unsaved RAM Deliverables:** Before finishing a live AutoCAD session, check `.dwl`/`.dwl2` locks, save to a non-conflicting versioned `.dwg`, and assert file size > 0 and fresh mtime on disk.
- **Session Manifest:** Persist `cad_session_manifest.json` (building heights, fire-code class, site transform, WCS baseline entity counts) across long sessions or `/compact` boundaries so architectural invariants are never forgotten mid-project.
