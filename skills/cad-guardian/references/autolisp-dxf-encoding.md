# AutoLISP, DXF (`ezdxf`), Encoding & Drafting Standards Guide

This reference eliminates the most destructive low-level technical bugs observed across real
AI CAD sessions: OCS-mirrored entity disappearance, `CMDACTIVE` infinite loops, `cad-mcp`
deadlocks, strict-GBK garbling, invalid DXF lineweights, and missing Chinese fonts/linetypes.

---

## 1. The OCS Extrusion Vector `(210 0 0 -1)` Trap (Why Doors & Windows Vanish!)

### Root Cause
In AutoCAD and TArch (天正), mirroring an entity or symmetric apartment unit often flips its
DXF extrusion normal vector (Group Code `210`) to **`(0.0, 0.0, -1.0)`**.
Under AutoCAD's Arbitrary Axis Algorithm (OCS):
- `LINE` stores Group `10` & `11` in **WCS** (World Coordinate System).
- **`INSERT`, `ARC`, `CIRCLE`, `LWPOLYLINE`, `TEXT`, `HATCH`** store Group `10` in **OCS**!
- When `210 = (0 0 -1)`, the OCS X-axis is **negated**: `WCS_X = -OCS_X`, `WCS_Y = +OCS_Y`!

If a script filters entities inside a bounding box `X in [-194500, -163800]` using raw
`(cdr (assoc 10 ed))` or raw `e.dxf.insert`, a mirrored door block at `WCS X = -179000`
reports `OCS X = +179000`, fails the bbox test, and **silently vanishes** — dropping hundreds
of door/window blocks (`_DBLK`, `_WBLK`), furniture blocks, door-swing `ARC`s, `CIRCLE`s,
and `LWPOLYLINE`s!

### Mandatory Rules
1. **In AutoLISP (Copying/Selecting a Plan Region):**
   - **PREFER native AutoCAD WCS Window selection:**
     ```lisp
     (vla-ZoomWindow acad (vlax-3d-point p1) (vlax-3d-point p2))
     (setq ss (ssget "_W" p1 p2 '((410 . "Model"))))
     ```
     AutoCAD's C++ engine natively handles OCS, nested blocks, ellipses, splines, and proxies!
   - **BAN custom allowlist entity-type `cond` filters** (e.g. handling only `LINE`/`ARC`/`INSERT` and returning `nil` for `ELLIPSE`/`LWPOLYLINE`/`POLYLINE`/`SPLINE` — silently wipes sanitary fixtures and polylines!).
   - Whenever coordinates MUST be inspected in LISP, **ALWAYS** use `vla-GetBoundingBox` or `(trans pt ent 0)` (OCS -> WCS). Never trust raw `(assoc 10 ed)` (and note aligned `TEXT` uses Group `11` when Group `72`/`73` != 0).
2. **In Python / `ezdxf`:**
   - **ALWAYS** convert OCS entity points via `e.ocs().to_wcs(pt)` for `INSERT`, `ARC`, `CIRCLE`, `LWPOLYLINE`, `TEXT`, `MTEXT` (already WCS), and `HATCH`.
   - Expand nested blocks recursively via `e.virtual_entities()` (up to depth >= 4) when scanning floorplans or rendering previews.
   - Use `scripts/dxf_inventory.py` (first-pass ETL) and `scripts/dxf_edit_diff.py` (post-edit verification gate) to guarantee **0 unplanned entity drops**.

---

## 2. AutoLISP Execution Safety Rules

### 2.1 Zero-`(command)` Rule for Live COM / `cad-mcp`
`cad-mcp` executes COM calls through a **single-threaded STA `COMExecutor`**, and `SendCommand`
is fire-and-forget (`"命令已提交"`). Calling interactive `(command ...)` functions (`_.-STYLE`,
`_.LAYER`, `_.ZOOM`, `_.HATCH`) inside COM-dispatched LISP easily mismatches localized prompts
(e.g., TrueType vs SHX `-STYLE` prompts or missing `-` dialog prefix), wedging AutoCAD at an
interactive prompt and deadlocking `cad-mcp` until the 3-minute MCP timeout kills the server!

- **Rule:** For live COM/`cad-mcp` batch drawing, use **100% Pure VLA (`vla-*`) + `entmakex`**.
- Use `templates/pure_vla_batch.lsp` as the base for every batch script.

### 2.2 The `COPYMODE = 0` + `CMDACTIVE` Bit-4 Infinite Loop Trap (In `accoreconsole`)
When running `_.COPY` inside headless `accoreconsole.exe /s script.scr`:
- AutoCAD defaults `COPYMODE = 0` (Multiple Copy), keeping `_.COPY` active after one move.
- **`CMDACTIVE` bit 4 (`4`) means "Script is active"**, which is **ALWAYS set (`>= 4`)** during `accoreconsole /s`!
- Writing `(while (> (getvar "CMDACTIVE") 0) (command ""))` creates an **unconditional infinite loop** that spams hundreds of thousands of `_HELP` lines and hangs forever!

**Mandatory Safe Pattern** (see `templates/safe_surgical_copy.lsp`):
```lisp
(setq old-cm (getvar "COPYMODE"))
(setvar "COPYMODE" 1) ;; Force single-copy mode!
(command "_.COPY" ss "" "_non" p_src "_non" p_dst)
;; Mask ONLY bit 1 (ordinary command active), NEVER > 0!
(while (= 1 (logand (getvar "CMDACTIVE") 1))
  (command "")
)
(setvar "COPYMODE" old-cm)
```

### 2.3 `.scr` Script Constraints & `SECURELOAD`
- AutoCAD `SECURELOAD = 1` silently blocks `(load "C:/untrusted/foo.lsp")` in `accoreconsole` while exiting with code `0`!
- AutoCAD `.scr` line parser truncates long lines (>~255 chars), leaving unclosed parens (`((((((((_>`) and hanging!
- **Rules:**
  1. Start every `.scr` with `_.SECURELOAD` / `0`, `_.FILEDIA` / `0`, `_.CMDDIA` / `0`.
  2. When inlining LISP into `.scr`, strip `;` comments outside strings and keep **every line `<= 180` chars** with balanced parentheses.
  3. Always use **forward slashes `/`** in CAD paths (backslashes `\` pause AutoCAD script input!).
  4. Always verify a terminal sentinel log (`STATUS=OK`) written by the LISP `*error*`-protected `main` function.
  5. Always lint with `python scripts/lisp_scr_lint.py <file>` before executing.

### 2.4 Idempotent Layer-Scoped Redraw & Zero Hardcoded Handles
- Never hardcode hex entity handles across turns or files (they change on `WBLOCK`/copy/re-save).
- Make batch generation scripts **idempotent**: delete all existing entities on script-owned output layers before redrawing so re-running never creates 100% overlapping duplicate geometry.

---

## 3. Strict-GBK (`cp936`) Encoding & Glyph Discipline

Chinese Windows AutoCAD / TArch reads `.lsp` and `.scr` files using **Windows ANSI CP936 (strict 2-byte GBK)**, NOT UTF-8 and NOT 4-byte GB18030!

| Mistake | Real Failure Symptom | Mandatory Fix |
| :--- | :--- | :--- |
| Writing `.lsp` in UTF-8 | Chinese layer filters (`场地` -> `魁仇`) silently match 0 entities; drawn labels become mojibake. | Write `.lsp`/`.scr` with `encoding="gbk", errors="strict"` (verified by `lisp_scr_lint.py --fix-gbk`). |
| Using `gb18030` with `m²` (`U+00B2`) | `²` is 4 bytes in GB18030 and absent in CP936 -> AutoCAD displays **`?00?5`**. | Replace `m²` -> `㎡` (GBK `0xA1E6` — valid!) or `m2`; `m³` -> `m3`; `≥` -> `>=`; `≤` -> `<=`. |
| Reading LISP `(write-line)` output as UTF-8 | Mojibake paths (`周边地块` -> `笚晚華輸`). | Decode LISP-written files as `gbk` (with `utf-8` fallback). |
| Reading `accoreconsole` stdout as UTF-8 | `\x00` NUL bytes corrupt text files/logs. | Decode `accoreconsole` stdout as `utf-16le`. |
| Unicode pseudo-graphics (`━━`, `██`, `▭▭`) in CAD text | Renders as `???` boxes. | Draw real polylines/hatches for legends. |
| Matplotlib `SimHei` / `Microsoft YaHei` missing glyphs (`☑`, `✕`, `²`, `•`) | Tofu boxes `□` on A3 PDFs. | Use font stack `["Microsoft YaHei", "DejaVu Sans", "SimHei"]`, use `×`/`·`/ASCII, and treat Matplotlib missing-glyph warnings as fatal errors. |

---

## 4. DXF (`ezdxf`) & AutoCAD Drafting Standards Gate

1. **Valid Discrete DXF Lineweights Only!** `ezdxf` crashes with `DXFValueError` on arbitrary numbers like `45`. Snap every lineweight to the exact DXF standard set (in 1/100 mm):
   `{0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211}`.
   Recommended architectural hierarchy:
   - Ground cut line (`SEC-GROUND`): `70` (`0.70 mm`) + wide `LWPOLYLINE` (never triple-stacked lines!)
   - Cut walls/slabs/columns (`WALL`, `SEC-CUT`): `50` (`0.50 mm`)
   - Uncut elevation/windows/doors (`WINDOW`, `DOOR`, `SEC-ELEV`): `18`–`25` (`0.18–0.25 mm`)
   - Axes, dimensions, hatches, furniture (`AXIS`, `DIM`, `HATCH`, `FURN`): `9`–`15` (`0.09–0.15 mm`)
2. **Explicit Units (`$INSUNITS`).** Always set `doc.header["$INSUNITS"] = 4` (mm) for architectural drawings; on ingest, verify scale (`mm` vs `m`) by checking building/road width sanity (e.g. site width `150` = meters vs `150,000` = mm).
3. **Explicit Chinese Font Style.** Never leave text on default `Standard` (`txt.shx` renders Chinese as `???`). Create/activate a Chinese style (`HZ_SIMFANG` using `simfang.ttf` / `"仿宋"` or `gbcbig.shx` BigFont) in both `ezdxf` and pure-VLA (`vla-SetFont`).
4. **Scale-Matched Text, Dimstyle & `LTSCALE`:**
   - **1:100 Floorplans / Sections (mm):** Text height `250–350 mm` (titles `500–700 mm`), `DIMTXT = 250–300`, `DIMASZ = 150–200`, `LTSCALE = 100–300`.
   - **1:500 Masterplans (mm):** Text height `1200–2500 mm` (titles `3000–5000 mm`), `DIMTXT = 1200–1500`, `LTSCALE = 1000–3000`.
   - Never leave `cad-mcp` defaults (`height=2.5`, `textheight=5`) on mm architectural drawings!
5. **Load Linetypes Explicitly in Pure-VLA.** Rewriting a script to pure-VLA often drops `DASHED`/`CENTER` linetypes silently so basement outlines and fire pads become `Continuous`! Always call:
   ```lisp
   (vl-catch-all-apply 'vla-load (list (vla-get-linetypes doc) "DASHED" "acadiso.lin"))
   (vl-catch-all-apply 'vla-load (list (vla-get-linetypes doc) "CENTER" "acadiso.lin"))
   (vla-put-Linetype lay "DASHED")
   ```
   And verify each layer's actual `Linetype` property in post-draw audit before reporting `"虚线"`!
6. **ByLayer Styling.** Omit entity-level Group `62` (or set `62 . 256` `ByLayer`) and assign color, linetype, and lineweight on the layer definition.
7. **Single-Pass ETL Cache for Heavy DXFs.** Real TArch/sunlight DWGs can bloat to `90+ MB` DXF with `100,000+` `TG_SUNTESTED` grid texts. Always parse once via `scripts/dxf_inventory.py --cache`, filter single-layer noise (`> 5,000` text entities), and read the compact JSON cache in all downstream scripts.
8. **Never Grep Raw Binary `.dwg`.** Modern `.dwg` (AC1027/AC1032) streams are LZ77-compressed; binary regex searches return 0 hits. Always convert to ASCII DXF first.
