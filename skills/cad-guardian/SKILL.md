---
name: cad-guardian
description: >-
  Battle-tested engineering workflow and executable verification gates for AI-assisted CAD
  drafting, surgical DWG/DXF editing, AutoCAD/TArch (天正) automation, AutoLISP/accoreconsole
  scripting, CAD-MCP control, architectural site/plan/section compliance auditing, and
  CAD-to-SketchUp/A3 synchronization. Use whenever reading, creating, modifying, converting,
  reviewing, or syncing DWG/DXF/AutoLISP/TArch/CAD-MCP drawings so the agent avoids silent
  door/window loss (OCS 210 mirror trap), COM/UAC/desktop deadlocks, GBK/UTF-16LE garbling,
  AI-looking synthetic redraws, section stair-slab collisions, and false "100% compliant" claims.
---

# CAD Guardian — Zero-Blind-Spot AI CAD Engineering Workflow

This skill enforces hard, empirically proven engineering guardrails derived from 42 real failure
modes across 2,500+ steps of production AutoCAD, TArch (天正), `cad-mcp`, `accoreconsole`, `ezdxf`,
and CAD-to-SketchUp/A3 architectural workflows.

**Core Principle:** Never trust optimistic mental math, fire-and-forget `send_command` responses,
custom partial DXF previewers, or hand-typed index tables. Every CAD operation must pass
independent, machine-checked gates before touching a production `.dwg` or declaring completion.

---

## Reference Routing (Progressive Disclosure)

Load only the reference module relevant to your current phase:

| Task / Phase | Reference to Read | Executable Tool / Template |
| :--- | :--- | :--- |
| Connecting to AutoCAD / TArch / `cad-mcp` / `accoreconsole` / SketchUp | [Environment & Connectors](references/environment-and-connectors.md) | `scripts/cad_preflight.py`, `scripts/accore_runner.py` |
| Writing AutoLISP (`.lsp`), `.scr`, DXF/DWG ETL, encoding, fonts/linetypes | [AutoLISP, DXF & Encoding Guide](references/autolisp-dxf-encoding.md) | `scripts/dxf_inventory.py`, `scripts/lisp_scr_lint.py`, `templates/pure_vla_batch.lsp`, `templates/safe_surgical_copy.lsp` |
| Editing existing user drawings, preserving style, copying/stretching plans | [Surgical Editing & Style Fidelity](references/surgical-editing-and-style.md) | `scripts/dxf_edit_diff.py` |
| Architectural masterplans, floorplans, sections, GB codes, CAD↔SU↔A3 sync | [Architectural Compliance Gates](references/architectural-compliance.md) | `scripts/arch_compliance_check.py`, `templates/project_ssot.schema.json` |
| Reviewing why each rule exists (42 empirical post-mortem cases) | [Empirical Pitfalls Catalog](../../../docs/ai-cad-pitfalls-analysis.md) | — |

---

## The 10 Iron Laws (Non-Negotiable)

1. **Pre-Flight Before Any CAD Action.** Run `python scripts/cad_preflight.py` first. Never trust `"CAD未运行"` from COM alone: check `acad.exe`, UAC elevation (`0x800401E3` / `0x800702E4`), desktop isolation (`exebox-*` hides COM ROT even as Admin), `.dwl`/`.dwl2` lockfiles, and `accoreconsole.exe` path.
2. **Full-Canvas Inventory & Proxy Check Before Editing or Drawing.** Run `python scripts/dxf_inventory.py <file.dxf>` in a single pass (caches cleaned geometry and skips >5,000-entity noise layers like `TG_SUNTESTED`). Scan the entire model space for hidden floorplan clusters and nested `INSERT` blocks before creating anything new. If `ACAD_PROXY_ENTITY` / `TCH_*` > 0, **never round-trip write via `accoreconsole`/`ezdxf`** (strips TArch parametric walls/doors/windows); require live TArch or T3 export first.
3. **Never Filter Entities with Raw DXF Group `10` (The OCS `210 = (0 0 -1)` Rule).** Mirrored blocks/arcs/circles/polylines/texts have `WCS_X = -OCS_X`. Custom LISP `(assoc 10 ed)` or Python `e.dxf.insert` filters silently drop every mirrored door, window, furniture block, and arc! Always use native AutoCAD `(ssget "_W" p1 p2 '((410 . "Model")))`, `(trans pt e 0)` / `vla-GetBoundingBox`, and in `ezdxf` always use `e.ocs().to_wcs(...)` + `e.virtual_entities()`.
4. **Edit-in-Place Native-Style First.** When modifying an existing user drawing, **forbid full procedural scratch redraws** unless explicitly requested. Perform surgical edits (`COPY`, `MIRROR`, `ROTATE`, vertex `STRETCH`, cloning real blocks from the same DWG) using 100% of the user's native layers, text styles, heights, colors, and block definitions. Never wrap student/studio drawings in loud AI banners (`REV-*` rainbow boxes).
5. **Safe AutoLISP & `.scr` Discipline (Lint Before Every Run).** Run `python scripts/lisp_scr_lint.py` before loading ANY `.lsp` or `.scr`:
   - In live COM/`cad-mcp` LISP: **Zero `(command ...)` calls** (prevents 3-min STA COMExecutor deadlock); use pure VLA + `entmakex` + `*error*` + completion sentinel file.
   - In `accoreconsole` `.scr`/LISP: **NEVER write `(while (> (getvar "CMDACTIVE") 0) ...)`** (bit 4 = script active -> infinite `_HELP` loop!). Always mask bit 1 `(= 1 (logand (getvar "CMDACTIVE") 1))` and set `(setvar "COPYMODE" 1)` before `_.COPY`.
   - Keep `.scr` lines `<= 180` chars, start with `_.SECURELOAD 0` and `_.FILEDIA 0`, use **ASCII-only staged paths** with forward slashes `/` (via `scripts/accore_runner.py`), and encode Chinese `.lsp`/`.scr` in **strict GBK (`cp936`)** (never UTF-8 or 4-byte GB18030 like `m²`).
6. **Scratch-First & Zero-Loss Entity Diff Gate.** Never overwrite a production `.dwg` directly, and never export DXF from a live production DWG via `vla-SaveAs` (hijacks `ActiveDocument`). Always run edits on a scratch copy, export DXF, and pass `python scripts/dxf_edit_diff.py` asserting **zero unplanned drops** across `INSERT`, `ARC`, `CIRCLE`, `ELLIPSE`, `LWPOLYLINE`, `POLYLINE`, `HATCH`, `TEXT`, and `ACAD_PROXY_ENTITY`. Only then back up and save to a versioned production file.
7. **Lock User Parameters & Single-Source-of-Truth (`project_ssot.json`).** Extract all hard constraints from task briefs/spreadsheets into `project_ssot.json` before designing. Never silently alter user-specified unit counts, unit mixes, or commercial areas without explicit approval. Compute **every** index table number (area, FAR, density, green ratio, parking) programmatically from actual closed polygons — zero hand-typed estimates.
8. **Zero-Tolerance Parametric & Code Gate (Before Drawing & After Building).** Run `python scripts/arch_compliance_check.py <spec.json>` on every architectural revision. Check **3D outer envelopes** (including canopies, portals, balconies, cornices), pairwise fire separation (`>= 13m` / `>= 9m` / `>= 6m`; reject `0 < d < min`), full-long-side fire pads (`H > 50m`) with zero tree/lamp/playground obstacles, single-component connected fire lanes (`>= 4.0m` clear), Class I garage exits/ramps (`<= 15%` + `5.5m` buffer)/soil cover (`>= 1.5m`), `H > 54m` per-unit refuge rooms & 2 exits, true-North daylight, and section stair kinematics (`tread 260–300mm`, `riser <= 175mm`, zero slab-through-stair intersections, headroom `>= 2000/2200mm`).
9. **Independent Visual Verification (Kill Shared Blind Spots).** Never rely solely on a custom matplotlib script that shares your LISP's assumptions to verify a DWG edit. Verify with **AutoCAD's own plot/screenshot** or `ezdxf.addons.drawing` (which handles OCS, nested `INSERT`, `ELLIPSE`, `HATCH`) at both full-sheet and zoomed detail views (cores, stair-slab junctions, labels, fire zones).
10. **Atomic Multi-Artifact Sync & PowerShell Hygiene.** Any CAD coordinate/height/layout change invalidates downstream SketchUp, Sunlight, Elevation/Section, and A3 PDF outputs — track hashes in `project_ssot.json` and mark/rebuild all stale dependents. In Windows PowerShell 5.1, **never** embed multi-line or quote-heavy Python inside `python -c "..."`; always run `.py` script files with `PYTHONIOENCODING=utf-8`.

---

## Standard 6-Phase Execution Workflow

### Phase 0 — Environment Pre-Flight & Source Inventory
1. Run `python scripts/cad_preflight.py --dwg "<target.dwg>"` to determine safe execution mode (`live_mcp`, `accoreconsole_ascii_stage`, or `drag_drop_lsp`) and detect `.dwl` locks or UAC/desktop mismatches.
2. Convert a **read-only copy** of the source `.dwg` to DXF via `python scripts/accore_runner.py dxfout ...` (or live TArch T3 export if proxies exist).
3. Run `python scripts/dxf_inventory.py "<copy.dxf>" --cache "<cache.json>"` to list all model-space clusters, layers, units (`INSUNITS`), `ACAD_PROXY_ENTITY` counts, plan tilt angles, and existing blocks/styles.
4. Read any task briefs/standards into `project_ssot.json` (see `templates/project_ssot.schema.json`) and lock quantitative constraints with the user before changing any target numbers.

### Phase 1 — Strategy Selection (Surgical Edit vs Parametric Build)
- **Existing drawing modification:** Follow [Surgical Editing & Style Fidelity](references/surgical-editing-and-style.md). Match native layers, text styles, blocks, and dominant wall angle `theta`. Start from `templates/safe_surgical_copy.lsp`.
- **New parametric drawing / masterplan / section:** Follow [AutoLISP, DXF & Encoding Guide](references/autolisp-dxf-encoding.md) and [Architectural Compliance Gates](references/architectural-compliance.md). Start from `templates/pure_vla_batch.lsp` or `ezdxf` with explicit Chinese font styles, valid discrete lineweights, scale-matched `DIMSTYLE`/`LTSCALE`, and `INSUNITS=4` (mm).

### Phase 2 — Pre-Draw Compliance & Static Lint Gates
1. For architectural layouts, floorplans, or sections: run `python scripts/arch_compliance_check.py <spec.json>` and fix **every** `FAIL` before generating CAD commands.
2. For every generated `.lsp` / `.scr`: run `python scripts/lisp_scr_lint.py <file> --mode <com|accore> --fix-gbk` and assert **0 errors**.

### Phase 3 — Scratch Execution & Sentinel Verification
1. Execute against a **scratch copy** (`work_copy.dwg`), never directly against the user's only copy:
   - Headless: `python scripts/accore_runner.py run --dwg "<work_copy.dwg>" --scr "<script.scr>" --sentinel "<sentinel.txt>" --timeout 45`
   - Live `cad-mcp`: verify `(getvar "DWGNAME")` matches target tab first; load pure-VLA `.lsp`; poll sentinel file for `STATUS=OK` rather than trusting `"命令已提交"`.
2. Verify sentinel log reports `STATUS=OK` with non-zero expected entity counters.

### Phase 4 — Zero-Loss Entity Diff & Independent Visual QA
1. Export updated `work_copy.dwg` to `after.dxf` and run:
   ```bash
   python scripts/dxf_edit_diff.py --before before.dxf --after after.dxf \
     --src-bbox X1,Y1,X2,Y2 --dst-bbox X3,Y3,X4,Y4
   ```
   **Hard stop if exit code != 0** (unplanned loss of `INSERT`, `ARC`, `CIRCLE`, `ELLIPSE`, `LWPOLYLINE`, `HATCH`, or `TEXT`).
2. Check for garbled `?` characters in all newly added `TEXT`/`MTEXT` and verify actual layer linetypes/styles match what you intend to report.
3. Inspect **independent** rendered visuals (AutoCAD `PLOT`/screenshot or `ezdxf.addons.drawing`) at full view AND zoomed crops of edited zones, stair-slab junctions, and dense annotations. (In >150k-token sessions or multi-image audits, delegate image inspection to a subagent returning text-only findings.)

### Phase 5 — Safe Versioned Delivery & Cross-Artifact Sync
1. Confirm no `.dwl`/`.dwl2` lock blocks target save; preserve the previous version untouched (`<name>_vN.dwg` or dated `.bak`), verify saved file size > 0 and updated timestamp on disk (never leave final work unsaved in CAD RAM).
2. Update `project_ssot.json` hashes; flag or regenerate any downstream dependent artifacts (SketchUp `.skp`, daylight analysis, elevations/sections, A3 PDF booklet) so zero contradictions exist.
3. Report ONLY metrics emitted by the verification scripts — never hand-estimated claims or `"100% 合规"` without a `0 FAIL` audit printout.
