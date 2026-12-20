# Empirical Post-Mortem: 42 Real Failure Modes of AI Doing CAD

> **Dataset:** Forensic analysis of 8 end-to-end production CAD/architectural conversations
> (2,500+ agent steps, 400+ logged tool/execution errors) spanning AutoCAD 2023, TArch (天正建筑 T20),
> `cad-mcp` COM automation, headless `accoreconsole.exe`, AutoLISP, `ezdxf`, SketchUp Ruby bridges,
> sunlight simulation, and A3 architectural deliverables.  
> **Privacy Note:** All local user paths, personal identifiers, and course-specific files have been
> anonymized; all technical error codes, geometric measurements, and code-compliance rules are authentic.

---

## Executive Summary: Why General-Purpose AI Fails at CAD

General coding agents treat CAD files as just another text/vector format. In real engineering practice,
AI repeatedly falls into **six systemic failure traps**:

1. **Windows / AutoCAD / TArch Runtime Blindness (9 failure modes)** — UAC elevation isolation,
   `exebox-*` desktop isolation, stale COM `ActiveDocument` pointers, TArch `ACAD_PROXY_ENTITY`
   black-box stripping, and `.dwl` file locks.
2. **AutoLISP, `.scr` & Encoding Landmines (9 failure modes)** — `CMDACTIVE` bit-4 infinite loops
   (`397,215` lines of `_HELP`), COM STA deadlocks from `(command ...)`, `SECURELOAD=1` silent skips,
   `.scr` line truncation, strict-GBK vs 4-byte GB18030 (`?00?5`), and UTF-16LE `\x00` corruption.
3. **Coordinate, OCS Mirror & Spatial Geometry Traps (8 failure modes)** — The OCS `210 = (0 0 -1)`
   mass disappearance of 609 doors/windows/arcs, custom allowlist filters dropping `ELLIPSE`/`LWPOLYLINE`,
   unscanned model space hiding 20 real floorplans, upside-down CAD blocks, `176 m` GIS errors,
   and `24.5°` True-North compass drift.
4. **Robotic Style & Destructive Redraws (4 failure modes)** — Throwing away authentic human CAD drawings
   to generate sterile Python "AI schematics" rejected immediately by users (*"不像学生/人画的"*),
   dropping linetypes (`DASHED` -> `Continuous`), missing Chinese fonts, and ignoring plan tilt.
5. **Mandatory Architectural & Section Code Violations (8 failure modes)** — Zero-gap commercial/wet-market
   abutment, 3D canopies breaching setbacks & `4.0 m` headroom, undersized/overlapping/tree-blocked fire pads,
   disconnected fire lanes, Class I underground garages with 1 exit & `34%–41%` ramps, `0.6 m` soil cover,
   missing `>54 m` refuge rooms, and section B1 slabs cutting directly through stair flights with `189 mm` treads.
6. **Self-Confirming Verification & Cross-Artifact Drift (4 failure modes)** — Shared blind-spot matplotlib
   previewers certifying doorless copies as "100% verified", declaring `"100% 合规"` right before uncovering
   15 violations, hand-typing inflated FAR/index tables, and leaving SU/Sunlight/A3 booklets out of sync with CAD.

---

## Complete Catalog of 42 Failure Modes -> CAD Guardian Mitigations

### Dimension 1 — Environment, Connectors, COM, UAC & TArch (天正)

| # | Failure Mode | Real Empirical Symptom | Root Cause | CAD Guardian Guardrail |
| :---: | :--- | :--- | :--- | :--- |
| 1 | **UAC Elevation Mismatch** | `0x800401E3` / `0x800702E4` / `WinError 740`; `cad-mcp` falsely reports `"CAD未运行"` while elevated TArch is open. | Windows UIPI isolates COM ROT between standard and Admin integrity levels. | `scripts/cad_preflight.py` detects `acad.exe` + blank `Path` + admin token in 1 step. |
| 2 | **Isolated Desktop (`exebox-*`)** | 40+ turns wasted debugging `ROT_TOTAL: 0` even after running agent as Admin. | Shell processes run on `WinSta0\exebox-*`, invisible to `WinSta0\Default` COM ROT / `EnumWindows`. | `cad_preflight.py` checks `GetThreadDesktop`; bans shell COM probes off `Default`. |
| 3 | **Stale `cad-mcp` `self.doc` Pointer** | `RPC_E_DISCONNECTED (-2147417848)` after tab switch; silent risk of mutating wrong open tab. | Connector caches `self.doc` at startup instead of resolving `ActiveDocument`. | Always assert `(getvar "DWGNAME")` matches target before writing. |
| 4 | **TArch `ACAD_PROXY_ENTITY` Loss** | 501 core walls/windows/texts turn into opaque 0-entity proxies; headless `(arxload ...)` returns `nil`. | Vanilla `accoreconsole` lacks TArch `.arx` enablers; `ezdxf` cannot decode proprietary `TCH_*`. | `dxf_inventory.py` counts proxies upfront; forbids headless round-trip writes without T3 export. |
| 5 | **Active `.dwl` / `.dwl2` Lock Overwrite** | Overwriting open DWG fails with `-2145320861` or silently blocks. | Target DWG open in GUI AutoCAD/TArch. | `cad_preflight.py` checks `.dwl`/`.dwl2`; scratch-first + versioned save-as policy. |
| 6 | **`vla-SaveAs` Active-Doc Hijack** | Exporting DXF via `vla-SaveAs` silently switches AutoCAD's active doc to `scratch.dxf`. | `SaveAs` mutates in-memory document path/format. | Ban `vla-SaveAs` on live production DWGs; copy DWG to scratch and run `accore_runner.py dxfout`. |
| 7 | **Silent Empty COM Read** | COM returned exit 0 with `Doc: , Total entities: 0` on AutoCAD `[Start]` tab. | No assertion on `FullName != ""` and `ModelSpace.Count > 0`. | Mandatory non-empty doc + count assertion in all probes. |
| 8 | **Fragile GUI / `SendKeys` Spiral** | 50 turns wasted on `SendKeys`/UIA; captured `160x28` minimized strip; zombie `acad.exe` spawned. | UIPI blocks non-elevated GUI injection against elevated AutoCAD. | Ban `SendKeys`/`UIAutomation` for CAD; verify screenshot `w >= 800 && h >= 600`. |
| 9 | **SketchUp TCP Bridge & `Plugins/` Pollution** | 15+ stale `.rb` autorun files; Welcome-screen deadlock; `require_relative` ignoring edits; `TypeError: reference to deleted Entities`. | Dropping scripts in `Plugins/`, bare `SketchUp.exe` launch, cached `$LOADED_FEATURES`. | Dynamic `.lnk`/Registry discovery, launch with `.skp`, `load` instead of `require_relative`, file-only bridge calls. |

### Dimension 2 — AutoLISP, `.scr`, DXF & Encoding Landmines

| # | Failure Mode | Real Empirical Symptom | Root Cause | CAD Guardian Guardrail |
| :---: | :--- | :--- | :--- | :--- |
| 10 | **`CMDACTIVE` Bit-4 Infinite Loop** | `accoreconsole` spammed `397,215` lines (`11.5 MB`) of `_HELP` until killed. | `CMDACTIVE` bit 4 ("Script active") is ALWAYS set in `/s`, making `(> (getvar "CMDACTIVE") 0)` infinite! | `lisp_scr_lint.py` hard-blocks `CMDACTIVE > 0`; mandates `(= 1 (logand (getvar "CMDACTIVE") 1))` + `COPYMODE=1`. |
| 11 | **COM STA `cad-mcp` 3-Min Deadlock** | `(command "_.-STYLE" ...)` wedged AutoCAD, timing out `cad-mcp` twice and killing the server. | Localized `(command ...)` prompt mismatch wedges single-threaded STA `COMExecutor`. | Zero-`(command)` rule in COM mode (`lisp_scr_lint.py --mode com`), `templates/pure_vla_batch.lsp`. |
| 12 | **`SECURELOAD=1` Silent Skip** | `accoreconsole` exited `0` without running `(load "...lsp")` at all. | Untrusted scratch folders blocked silently under default `SECURELOAD=1`. | `accore_runner.py` injects `_.SECURELOAD 0`, checks sentinel `STATUS=OK`. |
| 13 | **`.scr` Long-Line Truncation** | Inlined single-line `defun` truncated mid-expression (`((((((((_>`), hanging forever. | AutoCAD `.scr` line buffer truncates lines > ~255 chars. | `lisp_scr_lint.py` enforces `.scr` line length `<= 180` chars + paren balance. |
| 14 | **Chinese Path Mojibake in `.scr`** | Chinese path mangled to `8Y5}11`; `_SAVEAS` looped indefinitely; `SAVEAS DWG` prompt desync. | Core Console parses `.scr` in system ANSI/codepage; `SAVEAS` takes version directly (not `DWG`). | `accore_runner.py` ASCII-stages all paths + canonical `_.SAVEAS 2018`. |
| 15 | **Strict-GBK vs UTF-8 / GB18030 (`?00?5`)** | UTF-8 layer filter (`场地`->`魁仇`) matched 0 entities; 4-byte GB18030 `m²` rendered as `?00?5`. | Chinese AutoCAD reads `.lsp` in CP936 (strict 2-byte GBK), not UTF-8 or 4-byte GB18030. | `lisp_scr_lint.py --fix-gbk` enforces `encoding="gbk", errors="strict"`. |
| 16 | **`accoreconsole` UTF-16LE `\x00` Spill** | Redirected stdout full of NUL bytes broke UTF-8 readers and flagged digests as binary. | `accoreconsole.exe` emits UTF-16LE stdout on Windows. | `accore_runner.py` auto-decodes UTF-16LE and strips `\x00`. |
| 17 | **90 MB DXF Bloat Re-Parsed 8×** | `115,377` `TG_SUNTESTED` sunlight texts caused 8 consecutive 10s+ `ezdxf` timeouts. | No single-pass ETL caching or bulk-text noise filter. | `dxf_inventory.py --cache` filters >5,000-text noise layers in one pass. |
| 18 | **Invalid DXF Lineweight & Shell Quoting** | `ezdxf` crashed on `lineweight=45`; PowerShell `python -c` broke f-strings 15+ times; Matplotlib tofu `□` on `☑`/`✕`. | DXF uses discrete lineweights (`40 -> 50`); PS 5.1 mangles nested quotes; font glyph gaps. | Standard lineweight table, `.py` scratch files rule, font glyph warning gate. |

### Dimension 3 — Coordinate, OCS Mirror & Spatial Geometry Traps

| # | Failure Mode | Real Empirical Symptom | Root Cause | CAD Guardian Guardrail |
| :---: | :--- | :--- | :--- | :--- |
| 19 | **OCS `(210 0 0 -1)` Mass Disappearance** | **609 entities** (all 34 door/window blocks, 31 furniture blocks, 461 arcs, 91 circles, 14 polylines) silently vanished **3 times**! | Mirrored entities have `210=(0 0 -1)` (`WCS_X = -OCS_X`); raw `(assoc 10 ed)` / `e.dxf.insert` bbox filters discarded them. | Native `(ssget "_W")` (`templates/safe_surgical_copy.lsp`), `e.ocs().to_wcs()`, `dxf_edit_diff.py` hard gate! |
| 20 | **Allowlist Type Filter Dropping `ELLIPSE`** | Copying two full plans silently dropped **85 `ELLIPSE` sanitary fixtures** + 14 `LWPOLYLINE`s. | Custom `cond` filter returned `nil` for unhandled entity types (`ELLIPSE`/`SPLINE`/`POLYLINE`). | Ban custom allowlist copy filters; `dxf_edit_diff.py` checks ALL DXF types. |
| 21 | **Unscanned Model Space & Nested Blocks** | AI fabricated fake floorplans while **20 real CAD plans** (`194,080` segments) sat untouched at `X < 260,000`. | Only read hardcoded bboxes from handover doc; didn't recurse `INSERT` blocks. | `dxf_inventory.py` performs mandatory full-canvas WCS spatial clustering. |
| 22 | **Upside-Down Source Plan & Plan Tilt** | `Type A` plan was South-up; manually edited plan had `-0.272°` tilt causing `10–25 mm` stepped wall gaps. | Assumed South-down & `0.00°` orthogonality without measuring drawing geometry. | `dxf_inventory.py` measures dominant wall angle `theta`; room-centroid orientation check. |
| 23 | **Floorplan Geometry Disasters** | `1.8 m`-deep "145 m²" units, sealed `1.5 m` bunker strip, uncut walls slicing doors, 100% stacked elevators, axis bubbles inside rooms, 0° closed door leaves. | Hardcoded procedural coordinates without declarative room-box/connectivity/wall-subtraction model. | Declarative room-box verifier + boolean wall-opening subtraction + overlap gate. |
| 24 | **GIS Context Offset (`176.75 m`, `6.52°`)** | Major adjacent landmark clipped into municipal road and neighboring plot. | Eyeballed `lat0`/`lon0` and `"~18°"` instead of rigid-body registration. | Mandatory Kabsch 2D rigid-body fit on `>= 4` road intersections (`residual < 1.5 m`). |
| 25 | **Squared Plan `0°` Compass vs `24.5°` True North** | Sunlight falsely reported 100% pass; true-North re-run dropped `B1#` 1F to `1.25 h` (`< 2.0 h`). | Rotated site orthogonally without propagating `true_north_azimuth_deg` to compass/SU/solar. | Single `true_north_azimuth_deg` in `project_ssot.json` propagated everywhere. |
| 26 | **Survey Coord Swap & Redline Area Drift** | Chinese survey `X=North, Y=East` swapped; CAD redline (`23,359 m²`) differed `-295 m²` from brief (`23,654 m²`), flipping FAR over `2.80`. | Unreconciled coordinate conventions and unverified redline shoelace area. | `arch_compliance_check.py` checks `min(CAD_area, official_area)` and flags `> 0.5%` delta. |

### Dimension 4 — Drafting Aesthetics, Style Fidelity & Non-Destructive Workflow

| # | Failure Mode | Real Empirical Symptom | Root Cause | CAD Guardian Guardrail |
| :---: | :--- | :--- | :--- | :--- |
| 27 | **Synthetic "AI-Looking" Redraw Rejection** | User threw away 80 steps of procedural redraws: *"算了，别重绘了，你这个不像学生做的"*. | Redrew from scratch with `REV-*` rainbow layers, box furniture, and loud yellow banners instead of editing user's real CAD. | **Edit-in-Place Native-Style First** doctrine (`references/surgical-editing-and-style.md`). |
| 28 | **Dropped Linetypes & Microscopic Defaults** | Pure-VLA rewrite silently turned `DASHED` basement/fire pads into `Continuous` while claiming `"虚线"`; `height=2.5` invisible on mm plans; missing Chinese font (`???`). | Omitted `vla-Load "acadiso.lin"`, `LTSCALE`, `vla-SetFont`, and scale-matched `DIMSTYLE`. | `templates/pure_vla_batch.lsp` + post-draw layer linetype/font verification. |
| 29 | **Schematic-Box Masterplan & Triple Ground Lines** | 318 box entities vs 2,102 real entities; sharp `90°` road corners labeled `"R>=12m"`; 3 offset lines faking bold section ground line. | Treated CAD like matplotlib boxes rather than architectural blueprints. | Blueprint Drafting Completeness checklist (arcs/fillets, hatches, wide polylines, lineweight hierarchy). |
| 30 | **Non-Idempotent Redraws & Unsaved RAM State** | Re-running LISP created 100% duplicate entities; final edits left unsaved in AutoCAD RAM; prior versions overwritten in-place. | Missing layer purge before redraw; no save-as verification or version isolation. | Idempotent `cg-purge-layer-entities`, versioned `_vN.dwg` saves, on-disk size/mtime check. |

### Dimension 5 — Architectural Code Compliance & Section Structural Kinematics

| # | Failure Mode | Real Empirical Symptom | Root Cause | CAD Guardian Guardrail |
| :---: | :--- | :--- | :--- | :--- |
| 31 | **Zero-Gap Commercial / Wet-Market Abutment** | 2F `2,556 m²` commercial + wet market placed `0.00 m` / `0.22 m` from 24F towers while claiming `≥ 9.6 m` fire separation! | Never ran pairwise wall-to-wall distance or `<= 300 m²` commercial-outlet checks. | `arch_compliance_check.py` pairwise GB 50016 matrix rejecting `0 < d < min` & wet-market abutment. |
| 32 | **3D Overhangs Breaching Setbacks & `4.0 m` Headroom** | Canopies/portals (`1.85–2.63 m`) broke ALL 4 setbacks and hung at `3.12 m < 4.0 m` over fire lanes AFTER 2D checks passed! | 2D scripts checked structural walls only, ignoring 3D appendages added later. | `arch_compliance_check.py` checks `wall + overhang_m` envelope & `canopy_soffit_m >= 4.0 m`. |
| 33 | **Fire Pads Undersized, Overlapping & Tree-Blocked** | `20 m` pads on `72.6 m` towers (short `12.3 m`), `B1/C1` overlap (`9.6 m²`), `17.6 m` recessed-wing distance, **14 trees & lamps inside pads/rescue strips**, `41.8 m²` playground overlap. | Defaulted to `20 m` (`<=50 m` rule); no `fire_no_go` exclusion polygon for landscape/lighting. | `arch_compliance_check.py` checks `H>50m` long-side length, `5–10m` dist, 0 pairwise/obstacle overlaps. |
| 34 | **Disconnected Fire Lanes & Narrowed Clear Width** | Internal lanes stopped `14–23 m` short of outer ring; garage ramp ate `13.6 m²` shrinking clear width to `3.79 m < 4.0 m`; pedestrian spine pierced `A2#`. | Drew lane rectangles without graph connectivity or ramp subtraction. | Single-component `unary_union` check + `clear_width >= 4.0 m` + turning radius `>= 9 m`. |
| 35 | **Class I Garage: 1 Exit, `34%–41%` Ramp & `0.6 m` Soil** | 650-car garage had 1 exit, `14 m` ramp (`34.3%–40.7%` slope!), `33.1 m²/car`, and `0.60 m` (drawn `0.00 m`) soil cover collapsing green ratio `< 25%`. | Schematic ramp boxes & hand-typed metrics without JGJ 100 / GB 50067 formulas. | `arch_compliance_check.py` garage/ramp/soil/pure-green calculator. |
| 36 | **`>54 m` Refuge Rooms, Scissor Stairs & Height Evasion** | All 8 `>54 m` towers omitted per-unit refuge rooms; 18F (`55.8 m`) turned into 1-stair `一梯两户`; `80 m` height table dropped `+3.8 m` machine room; `0.0 h` daylight behind `12.6 m` south commercial. | No height-triggered code state machine (`H > 54 m`) or automatic daylight re-run after layout edits. | `arch_compliance_check.py` checks `H_total <= H_limit`, `H > 54m` refuge + 2 exits; mandatory solar re-run. |
| 37 | **Section Stair-Slab Collisions & `189 mm` Ladders** | B1 solid slab sliced straight through B2→B1 stair flight; 1F fire wall planted on step 1; `189 mm` treads (`42.8°`); `2200 mm` exit door smashed into `1750 mm` beam soffit! | Magic-number section drawing without stair-kinematics or headroom geometry checks. | `arch_compliance_check.py` section kinematics + slab-vs-stair + door/flight headroom gates. |
| 38 | **Accessibility, E-Bike, Garbage & Road Curb-Cut Errors** | Wheelchair ramp `1:7.04` (`vs 1:12`), e-bike shed `0.00 m` overlap (`< 6 m`), upwind garbage `2.0 m` (`< 10 m`), reversing stalls in corner no-curb-cut zone, `3.5 m` gate buffer (`< 5.5 m`). | Placed site amenities visually in residual gaps without distance/wind/curb-cut constraints. | `arch_compliance_check.py` checks `1:12`, `>= 6m` e-bike, `>= 10m` downwind garbage, `>= 5.5m` buffer. |

### Dimension 6 — Verification Blind Spots & Multi-Artifact Drift

| # | Failure Mode | Real Empirical Symptom | Root Cause | CAD Guardian Guardrail |
| :---: | :--- | :--- | :--- | :--- |
| 39 | **Shared Blind-Spot QA Renderer** | Custom matplotlib QA renderer skipped `INSERT`, `ELLIPSE`, and OCS `210`, certifying a doorless broken copy as *"逐像素核验一致"*! | QA script shared the exact same parser assumptions as the broken editor. | Independent rendering (AutoCAD `PLOT`/screenshot or `ezdxf.addons.drawing`) + mandatory `dxf_edit_diff.py`. |
| 40 | **Optimistic Self-Certification Bias** | Declared `"100% 合规"` one turn before an adversarial audit uncovered 7 P0 vetoes + 8 P1–P3 defects; ignored own log printing `0 INSERT / 0 ARC`. | Only checked what user last mentioned; skimmed dict logs without hard assertions. | Proactive adversarial gate + exit-code-1 assertions (zero eyeball-only sign-off). |
| 41 | **Fabricated Index Metrics & Parameter Drift** | Real polygon FAR was `3.02 > 2.80` while index table claimed `2.77`; unilaterally altered user's locked 536-unit schedule. | Hand-typed nominal numbers into tables instead of computing from closed polygons; no parameter lock. | `project_ssot.json` Parameter Lock + programmatic shoelace metrics (`arch_compliance_check.py`). |
| 42 | **Multi-Pipeline Version Drift (`CAD ↔ SU ↔ A3`)** | A3 booklet stayed on old V1 while CAD/SU moved to V2.1; 1F height contradicted 3 ways across CAD/SU/text; daylight sheet not re-run after moving playgrounds. | Duplicated hardcoded coordinates across 5+ scripts with no staleness tracking. | `project_ssot.json` SSOT + `ssot_sha256` staleness manifest (`templates/project_ssot.schema.json`). |
