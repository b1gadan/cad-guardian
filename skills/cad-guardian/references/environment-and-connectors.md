# Environment, Connectors, COM, TArch (天正) & SketchUp Bridge Playbook

This reference covers Windows AutoCAD / TArch (天正建筑), `cad-mcp`, `accoreconsole.exe`, and
CAD-to-SketchUp TCP bridge failure modes and deterministic resolution protocols.

---

## 1. Execution-Mode Decision Tree (Pre-Flight)

Always run `python scripts/cad_preflight.py --dwg "<path>"` first and route cleanly:

| Condition Detected | Do NOT Do | Mandatory Action |
| :--- | :--- | :--- |
| `acad.exe` running elevated (`TokenElevation=1`) & agent non-elevated (`0x800401E3` / `0x800702E4` / `WinError 740`) | Do NOT loop COM retries or accept `"CAD未运行"` as truth; do NOT use `SendKeys`/`SendInput`/`UIAutomation` (UIPI silently blocks them). | Check `.dwl`/`.dwl2` lock & `ACAD_PROXY_ENTITY` count. If unlocked & proxy-free -> use `accoreconsole.exe` (`scripts/accore_runner.py`). If locked or TArch proxies > 0 -> generate a validated drag-and-drop `.lsp`, or ask the user to close the file / run `cad-mcp` elevated via `streamable-http`. |
| Shell runs inside isolated desktop (`exebox-*` instead of `WinSta0\Default`) | Do NOT test live AutoCAD COM (`GetActiveObject` / `ROT` / `EnumWindows`) via terminal `run_command` — ROT is desktop-scoped and always returns `0` even as Admin! | Test live COM **only** through the host-launched MCP tool (`list_layers`) or an externally launched user-desktop HTTP MCP server. |
| Target `.dwg` has `.dwl` or `.dwl2` lockfile | Do NOT overwrite via `accoreconsole.exe` or `save_drawing` to the same path (throws `-2145320861` or silent failure). | Copy `.dwg` to a scratch copy for inspection/testing. For final save, either save to a new versioned filename (`<name>_vN.dwg`) or ask the user to close the locked tab first. |
| `ACAD_PROXY_ENTITY` or `TCH_*` count > 0 in source DWG | Do NOT edit/round-trip via headless `accoreconsole.exe` or `ezdxf` (vanilla AutoCAD lacks TArch `.arx` enablers; `(arxload ...)` fails `nil` in headless mode and strips parametric walls/doors/windows). | Operate inside live TArch via COM/LISP, OR ask the user to export a **T3 compatibility copy** (`TConvert` / `LCJB` / "图形导出 -> 转旧版本") in TArch GUI before offline DXF processing. Always disclose whether generated DWG is vanilla AutoCAD or native TArch. |
| Active tab changed in AutoCAD (`RPC_E_DISCONNECTED -2147417848`) | Do NOT assume `cad-mcp`'s cached `self.doc` still points to the visible drawing tab! If the user opens another tab without closing the first, `cad-mcp` can silently edit the **wrong background document**. | Before any mutating call, query `(getvar "DWGNAME")` / `ActiveDocument.FullName` and verify it matches the intended target DWG. |

---

## 2. AutoCAD COM / `cad-mcp` Operational Rules

1. **Never Auto-Launch Plain AutoCAD for a TArch User.** `win32com.client.Dispatch("AutoCAD.Application")` launches vanilla `acad.exe` without the `/p TArch*` profile. Always attach to the user's running TArch session or confirm before launching.
2. **Never Trust Empty COM Reads.** When connecting via COM/LISP, assert BOTH `ActiveDocument.FullName != ""` (not stuck on AutoCAD `[Start]` tab) AND `ModelSpace.Count > 0` before saving an inspection dump.
3. **Never Export DXF via `vla-SaveAs` on a Live Production DWG.** Calling `(vla-SaveAs doc ".../scratch.dxf" ac2013_dxf)` **hijacks `ActiveDocument`** so AutoCAD's active document silently switches to `scratch.dxf`! Subsequent edits then modify the scratch DXF instead of the production DWG. Always copy the `.dwg` to a scratch directory first and run `accore_runner.py dxfout` on the copy.
4. **Hybrid Execution Speed & Precision.** Do not draw hundreds of architectural entities via per-entity `cad-mcp` tool calls (`draw_line` has COM + sleep latency, `list_entities(limit=200)` misses 99% of a 60k-entity DWG, and default `draw_text(height=2.5)` / `add_dimension(textheight=5)` are microscopic on mm drawings). Use `cad-mcp` for lightweight checks, zooming, and `screenshot`; use pure-VLA + `entmakex` AutoLISP for bulk queries and batch drafting.
5. **Never Measure CAD by Raster Pixel-Scraping.** If `cad-mcp` disconnects, do NOT run PIL color-threshold scripts on screenshots to estimate coordinates or angles. Fall back directly to deterministic vector extraction via `accore_runner.py dxfout` + `dxf_inventory.py`.
6. **Verify Screenshot Dimensions.** Before trusting any automated screenshot (especially via Windows GUI helpers), assert `width >= 800` and `height >= 600` (catches minimized `0x0` or `160x28` taskbar-strip captures).

---

## 3. Headless `accoreconsole.exe` Rules

1. **Dynamic Discovery.** Never hardcode `C:\Program Files\Autodesk\...` (AutoCAD is frequently installed on `D:\` or custom drives). Resolve `AcadLocation` from `HKLM:\SOFTWARE\Autodesk\AutoCAD\*\` (handled automatically by `scripts/cad_preflight.py` and `scripts/accore_runner.py`).
2. **Mandatory ASCII Path Staging.** Chinese/non-ASCII or space-containing paths inside `.scr` files are mis-decoded by AutoCAD Core Console's ANSI/codepage reader (producing garbled folder names like `8Y5}11`), causing `_SAVEAS` to hang forever on format prompts. Always stage input/output via an ASCII temp folder (`%TEMP%\cadskill_stage_*`) and copy back after asserting `size > 0`.
3. **UTF-16LE Stdout Handling.** `accoreconsole.exe` emits UTF-16LE stdout containing `\x00` NUL bytes between ASCII characters, which corrupts UTF-8 logs and causes file viewers to treat logs as binary. Always decode `accoreconsole` stdout as `utf-16le` (or strip `\x00`).
4. **Canonical DXF -> DWG Conversion.** Never run `DXFIN` on a blank default drawing or pass `DWG` as a separate `_SAVEAS` token (causes prompt desync hang!). Open the DXF directly with `/i`:
   ```text
   _.SECURELOAD
   0
   _.FILEDIA
   0
   _.CMDDIA
   0
   _.SAVEAS
   2018
   C:/temp/stage/out.dwg
   _.QUIT
   _Y
   ```
5. **Hard Timeout & Sentinel Verification.** Always pass a hard timeout (30–60s) and verify BOTH exit code AND a terminal sentinel file (`STATUS=OK`) written by the LISP — `accoreconsole` exits `0` even when `SECURELOAD=1` silently blocks `(load ...)`.

---

## 4. Windows PowerShell & Sandbox Hygiene

- **Zero Inline Multi-Line `python -c`.** Windows PowerShell 5.1 mangles nested quotes, f-strings, backslashes, and regex pipes (`|`) inside double-quoted `python -c "..."`. Write any script `> 3` lines (or containing quotes/f-strings) to a scratch `.py` file and invoke `python scratch/script.py`.
- **UTF-8 Everywhere in Python/PS.** Set `$env:PYTHONIOENCODING = "utf-8"` and `sys.stdout.reconfigure(encoding="utf-8")` in Python scripts to avoid Windows CP936 `UnicodeEncodeError` on characters like `\xf8` or Unicode symbols. Use `-Encoding UTF8` in PowerShell `Get-Content`.
- **Suppress Progress Bars.** Set `$ProgressPreference = 'SilentlyContinue'` before `Expand-Archive` or `Invoke-WebRequest` to avoid `Win32 internal error 0x5` on redirected consoles.
- **Probe Dependencies Once.** Before downloading external GitHub tools (e.g. solar/GIS stacks needing `geopandas`/`pandas`/`openpyxl`), check installed Python packages first.

---

## 5. CAD-to-SketchUp TCP Bridge Rules (`127.0.0.1:9876`)

When syncing CAD designs into SketchUp via a Ruby TCP MCP bridge:
1. **Dynamic Binary Discovery & Welcome-Screen Bypass.** Resolve `SketchUp.exe` from BOTH Registry and Desktop `.lnk` shortcuts (`Test-Path` verified). Kill stale instances to prevent `Errno::EADDRINUSE` on port `9876`. Always launch SketchUp with an explicit `.skp` template argument (never bare `SketchUp.exe`, which stalls on the Welcome dialog so the TCP bridge never initializes), then poll `127.0.0.1:9876` with backoff up to 30s.
2. **Never Pollute `%APPDATA%\SketchUp\...\Plugins\`.** Do NOT drop one-off build/probe `.rb` files or `C:\CADTEMP\*.run` autorun triggers into SketchUp's autoload `Plugins` directory. Execute project scripts externally from the workspace via file-based bridge calls (`su_bridge.py file <script.rb>` — never inline CLI Ruby strings).
3. **Use `load`, Never `require_relative`, in Persistent Sessions.** SketchUp keeps one long-lived Ruby VM; `require_relative` caches files permanently in `$LOADED_FEATURES`, so edits to helper modules are silently ignored! Always use `load File.expand_path("helper.rb", __dir__)`.
4. **SketchUp Geometry & Stability Guards:**
   - Wrap every procedural primitive (`box`, `cylinder`, `extrusion`) in its own sub-group before `pushpull`, and check `entity.valid?` after deletions to avoid `TypeError: reference to deleted Entities/Group`.
   - Triangulate all 3D curved/organic surfaces (fronds, arched canopies) into 3-vertex faces (`add_face(p0, p1, p2)`) so non-coplanar quads are not silently dropped.
   - Define a single outward-normal helper (`wall_outward_sign`) with an assertion that window glass lies strictly outside the exterior wall face (never buried inward inside stucco!).
   - Avoid `model.layers.purge_unused` inside active UI sessions where dangling pointers can crash SketchUp 2023.
   - Check daytime render mean RGB luminance (`> 100`) to catch inverted UTC/local `ShadowTime` nighttime renders automatically.
