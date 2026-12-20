#!/usr/bin/env python3
"""Automated regression tests reproducing real historical AI CAD failures.

Verifies that every CAD Guardian script accurately CATCHES the real bugs from
production CAD history AND PASSES clean, compliant inputs.
"""

from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "skills" / "cad-guardian" / "scripts"
TEMPLATES_DIR = ROOT / "skills" / "cad-guardian" / "templates"
sys.path.insert(0, str(SCRIPTS_DIR))

import ezdxf

import arch_compliance_check
import cad_preflight
import dxf_edit_diff
import dxf_inventory
import lisp_scr_lint


class TestLispScrLint(unittest.TestCase):
    def test_templates_pass_lint(self) -> None:
        vla_lsp = (TEMPLATES_DIR / "pure_vla_batch.lsp").read_text(encoding="utf-8")
        res_vla = lisp_scr_lint.lint_content(vla_lsp, file_kind="lsp", mode="com")
        self.assertTrue(res_vla["passed"], f"pure_vla_batch.lsp failed: {res_vla}")
        self.assertEqual(res_vla["warnings"], [], f"unexpected warnings: {res_vla}")

        copy_lsp = (TEMPLATES_DIR / "safe_surgical_copy.lsp").read_text(encoding="utf-8")
        res_copy = lisp_scr_lint.lint_content(copy_lsp, file_kind="lsp", mode="accore")
        self.assertTrue(res_copy["passed"], f"safe_surgical_copy.lsp failed: {res_copy}")

    def test_catches_cmdactive_infinite_loop(self) -> None:
        bad = '(defun c:t () (while (> (getvar "CMDACTIVE") 0) (command "")))'
        res = lisp_scr_lint.lint_content(bad, file_kind="lsp", mode="accore")
        self.assertFalse(res["passed"])
        self.assertTrue(any("INFINITE LOOP" in e for e in res["errors"]))

    def test_catches_com_command_deadlock(self) -> None:
        bad = '(defun c:t () (command "_.-STYLE" "HZ" "simfang.ttf" 0 0.75 0 "N" "N"))'
        res = lisp_scr_lint.lint_content(bad, file_kind="lsp", mode="com")
        self.assertFalse(res["passed"])
        self.assertTrue(any("COM DEADLOCK" in e for e in res["errors"]))

    def test_catches_non_gbk_and_fixes(self) -> None:
        bad = '(defun c:t () (princ "面积 150 m² ≥ 140 ☑"))'
        res = lisp_scr_lint.lint_content(bad, file_kind="lsp", mode="general")
        self.assertFalse(res["passed"])
        self.assertTrue(any("NON-GBK" in e for e in res["errors"]))

        fixed = lisp_scr_lint.sanitize_for_gbk(bad)
        fixed.encode("gbk", errors="strict")  # must encode cleanly in CP936!
        res2 = lisp_scr_lint.lint_content(fixed, file_kind="lsp", mode="general")
        self.assertTrue(res2["passed"], f"sanitized text should pass: {res2}")

    def test_catches_raw_assoc10_ocs_warning(self) -> None:
        risky = '(defun f (ed) (setq p (cdr (assoc 10 ed))) (car p))'
        res = lisp_scr_lint.lint_content(risky, file_kind="lsp", mode="general")
        self.assertTrue(any("OCS 210 RISK" in w for w in res["warnings"]))

    def test_catches_scr_traps(self) -> None:
        bad_scr = "\n".join(
            [
                "_.SAVEAS",
                "DWG",
                "C:\\Users\\demo\\中文路径\\out.dwg",
                '(load "C:/temp/中文/test.lsp")',
                "(setq x " + "1 " * 100 + ")",
            ]
        )
        res = lisp_scr_lint.lint_content(bad_scr, file_kind="scr", mode="accore")
        self.assertFalse(res["passed"])
        joined = "\n".join(res["errors"])
        self.assertIn("SCR LINE TRUNCATION", joined)
        self.assertIn("backslash", joined)
        self.assertIn("Non-ASCII", joined)
        self.assertIn("SCR PROMPT DESYNC", joined)
        self.assertIn("SECURELOAD", joined)


class TestDxfInventoryAndDiff(unittest.TestCase):
    def _build_synthetic_dxf(self, path: Path, drop_mirrored_and_ellipse: bool = False) -> None:
        doc = ezdxf.new("R2013")
        doc.header["$INSUNITS"] = 4
        msp = doc.modelspace()

        # Define door block _DBLK
        blk = doc.blocks.new(name="_DBLK")
        blk.add_line((0, 0), (900, 0))
        blk.add_arc((0, 0), radius=900, start_angle=0, end_angle=90)

        # Cluster 1 (Source floorplan around WCS X=[-190000..-170000], Y=[275000..290000])
        for i in range(6):
            msp.add_line((-190000, 275000 + i * 2500), (-170000, 275000 + i * 2500), dxfattribs={"layer": "WALL"})
        # Mirrored OCS 210=(0,0,-1) door blocks & arcs!
        # In OCS with extrusion (0,0,-1), OCS X = +180000 maps to WCS X = -180000!
        msp.add_blockref("_DBLK", (180000, 280000), dxfattribs={"layer": "DOOR", "extrusion": (0, 0, -1)})
        msp.add_blockref("_DBLK", (175000, 282000), dxfattribs={"layer": "DOOR", "extrusion": (0, 0, -1)})
        msp.add_arc((178000, 281000), radius=900, start_angle=0, end_angle=90, dxfattribs={"layer": "DOOR", "extrusion": (0, 0, -1)})
        msp.add_ellipse(center=(-182000, 283000), major_axis=(300, 0, 0), ratio=0.6, dxfattribs={"layer": "FURN"})
        msp.add_text("客厅", dxfattribs={"layer": "HXTXT", "insert": (-180000, 285000), "height": 300})

        # Cluster 2 (Copied floorplan shifted dy = -20000 -> Y=[255000..270000])
        for i in range(6):
            msp.add_line((-190000, 255000 + i * 2500), (-170000, 255000 + i * 2500), dxfattribs={"layer": "WALL"})
        if not drop_mirrored_and_ellipse:
            msp.add_blockref("_DBLK", (180000, 260000), dxfattribs={"layer": "DOOR", "extrusion": (0, 0, -1)})
            msp.add_blockref("_DBLK", (175000, 262000), dxfattribs={"layer": "DOOR", "extrusion": (0, 0, -1)})
            msp.add_arc((178000, 261000), radius=900, start_angle=0, end_angle=90, dxfattribs={"layer": "DOOR", "extrusion": (0, 0, -1)})
            msp.add_ellipse(center=(-182000, 263000), major_axis=(300, 0, 0), ratio=0.6, dxfattribs={"layer": "FURN"})
            msp.add_text("客厅", dxfattribs={"layer": "HXTXT", "insert": (-180000, 265000), "height": 300})
        else:
            # Simulates the historical bug: mirrored INSERT/ARC + ELLIPSE vanished, AND garbled text added!
            msp.add_text("?00?5", dxfattribs={"layer": "HXTXT", "insert": (-180000, 265000), "height": 300})

        # Hidden Cluster 3 far away in model space (+500000, +500000)
        for i in range(6):
            msp.add_line((500000, 500000 + i * 1000), (520000, 500000 + i * 1000), dxfattribs={"layer": "WALL"})
        msp.add_text("主卧", dxfattribs={"layer": "HXTXT", "insert": (510000, 503000), "height": 300})

        doc.saveas(path)

    def test_inventory_detects_ocs_mirrored_and_hidden_clusters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.dxf"
            self._build_synthetic_dxf(p, drop_mirrored_and_ellipse=False)
            inv = dxf_inventory.inventory_dxf(str(p), cluster_cell=15000.0)
            self.assertEqual(inv["ocs_mirrored_counts"].get("INSERT"), 4)
            self.assertEqual(inv["ocs_mirrored_counts"].get("ARC"), 2)
            self.assertGreaterEqual(len(inv["clusters"]), 2)
            self.assertTrue(any("OCS-mirrored" in w for w in inv["warnings"]))

    def test_edit_diff_catches_door_window_and_ellipse_loss(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p_good = Path(tmp) / "good.dxf"
            p_bad = Path(tmp) / "bad.dxf"
            self._build_synthetic_dxf(p_good, drop_mirrored_and_ellipse=False)
            self._build_synthetic_dxf(p_bad, drop_mirrored_and_ellipse=True)

            src_bb = (-195000.0, 272000.0, -165000.0, 292000.0)
            dst_bb = (-195000.0, 252000.0, -165000.0, 272000.0)

            res_ok = dxf_edit_diff.diff_dxf_edits(str(p_good), str(p_good), src_bb, dst_bb)
            self.assertTrue(res_ok["passed"], f"Lossless copy should pass: {res_ok}")

            res_fail = dxf_edit_diff.diff_dxf_edits(str(p_good), str(p_bad), src_bb, dst_bb)
            self.assertFalse(res_fail["passed"])
            joined = "\n".join(res_fail["failures"])
            self.assertIn("ENTITY LOSS [INSERT]", joined)
            self.assertIn("ENTITY LOSS [ARC]", joined)
            self.assertIn("ENTITY LOSS [ELLIPSE]", joined)
            self.assertIn("BLOCK LOSS", joined)
            self.assertIn("GARBLED NEW TEXT", joined)


class TestArchComplianceCheck(unittest.TestCase):
    def test_catches_all_historical_p0_and_p1_violations(self) -> None:
        bad_spec = {
            "constraints": {
                "official_site_area_m2": 23654.0,
                "far_max": 2.80,
                "density_max": 0.25,
                "green_ratio_min": 0.40,
                "height_limit_m": 80.0,
                "locked_total_units": 536,
                "prevailing_wind_from_deg": 135.0,
            },
            "site": {
                "redline_polygon": [[0, 0], [160, 0], [160, 146], [0, 146]],
                "setback_polygon": [[15, 12], [148, 12], [148, 131], [15, 131]],
                "outdoor_grade_m": 4.80,
                "municipal_road_grade_m": 5.31,
                "gate_barrier_setback_m": 3.5,
            },
            "buildings": [
                {
                    "id": "C1#",
                    "category": "residential",
                    "footprint": [[30, 80], [62, 80], [62, 100], [30, 100]],
                    "overhang_m": 2.0,
                    "canopy_soffit_m": 3.12,
                    "floors": 24,
                    "counted_floors": 24,
                    "first_floor_pilotis": True,
                    "units_per_floor": 4,
                    "floor_height_m": 3.0,
                    "height_fire_m": 72.6,
                    "height_total_m": 82.0,
                    "num_exits": 1,
                    "has_refuge_room_per_unit": False,
                    "wheelchair_ramp": {"rise_m": 0.54, "run_m": 3.80, "width_m": 1.2},
                },
                {
                    "id": "N_com",
                    "category": "wet_market",
                    "footprint": [[30, 100], [80, 100], [80, 112], [30, 112]],
                    "overhang_m": 0.0,
                    "floors": 2,
                    "counted_floors": 2,
                    "floor_height_m": 4.5,
                    "height_fire_m": 9.0,
                    "height_total_m": 10.5,
                },
                {
                    "id": "A1#",
                    "category": "residential",
                    "footprint": [[15.5, 12.5], [45.5, 12.5], [45.5, 30.5], [15.5, 30.5]],
                    "overhang_m": 1.85,
                    "canopy_soffit_m": 3.14,
                    "floors": 19,
                    "counted_floors": 19,
                    "units_per_floor": 4,
                    "floor_height_m": 3.0,
                    "height_fire_m": 57.6,
                    "height_total_m": 62.0,
                    "num_exits": 2,
                    "has_refuge_room_per_unit": True,
                },
            ],
            "fire_pads": [
                # Undersized 20m pad on 72.6m tower (long side 32m!)
                {"id": "Pad_C1", "target_building": "C1#", "polygon": [[35, 64], [55, 64], [55, 74], [35, 74]]},
                # Overlapping pad
                {"id": "Pad_B1", "target_building": "A1#", "polygon": [[54, 64], [74, 64], [74, 74], [54, 74]]},
            ],
            "fire_lanes": [
                {"id": "Ring_S", "polygon": [[6, 6], [154, 6], [154, 12], [6, 12]], "clear_width_m": 3.79, "turning_radius_m": 6.0},
                # Disconnected internal lane!
                {"id": "Inner_Mid", "polygon": [[40, 50], [110, 50], [110, 54.5], [40, 54.5]], "clear_width_m": 4.5},
            ],
            "obstacles": [
                {"id": "Lamp_1", "kind": "lamp", "point": [45, 70], "radius_m": 0.3},
            ],
            "garage": {
                "required_stalls": 650,
                "provided_stalls": 650,
                "accessible_stalls": 0,
                "non_motor_stalls_required": 600,
                "non_motor_stalls_provided": 40,
                "basement_floors": 1,
                "single_floor_area_m2": 21513.35,
                "soil_cover_m": 0.60,
                "roof_slab_m": 0.35,
                "b1_height_m": 4.2,
                "exit_count": 1,
                "double_lane_exit_count": 1,
                "ramps": [{"id": "East_Ramp", "horizontal_length_m": 14.0, "buffer_length_m": 3.0}],
            },
            "amenities": {
                "ebike_sheds": [{"id": "SE_Shed", "polygon": [[45.5, 15], [50, 15], [50, 20], [45.5, 20]]}],
                "garbage_stations": [{"id": "SE_Garbage", "polygon": [[47.5, 20], [52, 20], [52, 24], [47.5, 24]], "quadrant_deg": 135.0}],
            },
            "sections": [
                {
                    "id": "Sec_1_1",
                    "outdoor_z_mm": -600,
                    "soil_cover_mm": 600,
                    "roof_slab_mm": 350,
                    "b1_height_mm": 4200,
                    "b1_floor_z_mm": -4800,  # Contradicts soil cover!
                    "slabs": [
                        {"id": "B1_Slab", "s0_mm": 200, "s1_mm": 5700, "z_bot_mm": -6250, "z_top_mm": -6100},
                        {"id": "Half_Landing_Beam", "s0_mm": 0, "s1_mm": 1400, "z_bot_mm": 1750, "z_top_mm": 2100},
                    ],
                    "stairs": [
                        # B2->B1 stair sliced straight through by B1_Slab!
                        {"id": "B2_to_B1", "s0_mm": 1400, "s1_mm": 4000, "z0_mm": -7800, "z1_mm": -4500, "num_risers": 19, "num_treads": 10, "flight_width_mm": 1100},
                        # Compressed 189mm tread ladder!
                        {"id": "F1_to_F2", "s0_mm": 1400, "s1_mm": 3480, "z0_mm": 2100, "z1_mm": 4200, "num_risers": 12, "num_treads": 11, "flight_width_mm": 1100},
                    ],
                    "doors": [
                        # 2200mm 1F exit door smashing into 1750mm Half_Landing_Beam!
                        {"id": "1F_Exit_Door", "s0_mm": 0, "s1_mm": 1100, "z_bot_mm": 0, "z_top_mm": 2200},
                    ],
                }
            ],
        }

        res = arch_compliance_check.run_audit(bad_spec)
        self.assertFalse(res["passed"])
        all_msgs = "\n".join(res["p0_fails"] + res["p1_fails"])
        expected_tags = [
            "[P0-SETBACK]",
            "[P0-HEADROOM]",
            "[P0-HEIGHT]",
            "[P0-FIRE-SEP]",
            "[P0-FIREPAD]",
            "[P0-FIRELANE]",
            "[P0-OBSTACLE]",
            "[P0-ACCESS]",
            "[P0-DRAINAGE]",
            "[P0-GARAGE]",
            "[P0-SOIL]",
            "[P0-RAMP]",
            "[P0-NONMOTOR]",
            "[P0-EBIKE]",
            "[P0-GARBAGE]",
            "[P1-EXITS]",
            "[P1-REFUGE]",
            "[P1-ACCESS]",
            "[P1-LOCKED-UNITS]",
            "[P1-SEC-MATH]",
            "[P1-STAIR]",
            "[P1-SLAB-CLASH]",
            "[P1-DOOR-CLASH]",
        ]
        for tag in expected_tags:
            self.assertIn(tag, all_msgs, f"Expected failure tag {tag} not triggered!\nAll:\n{all_msgs}")

    def test_compliant_spec_passes(self) -> None:
        good_spec = {
            "constraints": {
                "official_site_area_m2": 10000.0,
                "far_max": 2.50,
                "density_max": 0.25,
                "green_ratio_min": 0.40,
                "height_limit_m": 80.0,
                "locked_total_units": 72,
                "prevailing_wind_from_deg": 135.0,
            },
            "site": {
                "redline_polygon": [[0, 0], [100, 0], [100, 100], [0, 100]],
                "setback_polygon": [[12, 12], [88, 12], [88, 88], [12, 88]],
                "outdoor_grade_m": 5.50,
                "municipal_road_grade_m": 5.10,
                "gate_barrier_setback_m": 6.0,
            },
            "buildings": [
                {
                    "id": "T1#",
                    "category": "residential",
                    "footprint": [[30, 50], [60, 50], [60, 66], [30, 66]],
                    "overhang_m": 1.2,
                    "canopy_soffit_m": 4.2,
                    "floors": 19,
                    "counted_floors": 18,
                    "first_floor_pilotis": True,
                    "units_per_floor": 4,
                    "floor_height_m": 3.0,
                    "height_fire_m": 57.6,
                    "height_total_m": 61.8,
                    "num_exits": 2,
                    "has_refuge_room_per_unit": True,
                    "wheelchair_ramp": {"rise_m": 0.45, "run_m": 5.60, "width_m": 1.2},
                }
            ],
            "fire_pads": [
                # Full 30m long side, 10m wide, 6m south of T1# (Y=34..44)
                {"id": "Pad_T1", "target_building": "T1#", "polygon": [[30, 34], [60, 34], [60, 44], [30, 44]]}
            ],
            "fire_lanes": [
                {"id": "Ring_S", "polygon": [[4, 28], [96, 28], [96, 34], [4, 34]], "clear_width_m": 6.0, "turning_radius_m": 12.0}
            ],
            "obstacles": [
                {"id": "Tree_Safe", "kind": "tree", "point": [15, 80], "radius_m": 2.0}
            ],
            "garage": {
                "required_stalls": 120,
                "provided_stalls": 120,
                "accessible_stalls": 4,
                "non_motor_stalls_required": 100,
                "non_motor_stalls_provided": 120,
                "basement_floors": 1,
                "single_floor_area_m2": 5200.0,
                "soil_cover_m": 1.50,
                "roof_slab_m": 0.35,
                "b1_height_m": 3.90,
                "exit_count": 2,
                "double_lane_exit_count": 2,
                "ramps": [{"id": "Ramp_1", "horizontal_length_m": 43.0, "buffer_length_m": 6.0}],
            },
            "amenities": {
                "ebike_sheds": [{"id": "NW_Shed", "polygon": [[14, 75], [22, 75], [22, 80], [14, 80]]}],
                "garbage_stations": [{"id": "NW_Garbage", "polygon": [[14, 82], [19, 82], [19, 86], [14, 86]], "quadrant_deg": 315.0}],
            },
            "sections": [
                {
                    "id": "Sec_Clean",
                    "outdoor_z_mm": -600,
                    "soil_cover_mm": 1500,
                    "roof_slab_mm": 350,
                    "b1_height_mm": 3900,
                    "b1_floor_z_mm": -6350,
                    "slabs": [
                        {"id": "F2_Landing", "s0_mm": 0, "s1_mm": 1400, "z_bot_mm": 2850, "z_top_mm": 3000},
                    ],
                    "stairs": [
                        {"id": "F1_Flight", "s0_mm": 1400, "s1_mm": 3830, "z0_mm": 0, "z1_mm": 1500, "num_risers": 10, "num_treads": 9, "flight_width_mm": 1100},
                    ],
                    "doors": [
                        {"id": "1F_Door", "s0_mm": 0, "s1_mm": 1100, "z_bot_mm": 0, "z_top_mm": 2100},
                    ],
                }
            ],
        }
        res = arch_compliance_check.run_audit(good_spec)
        self.assertTrue(res["passed"], f"Compliant spec should pass: {res}")


class TestPreflight(unittest.TestCase):
    def test_preflight_runs_cleanly(self) -> None:
        report = {
            "is_admin": cad_preflight.is_windows_admin(),
            "desktop_name": cad_preflight.get_windows_desktop_name(),
            "cad_processes": [],
            "accoreconsole_paths": [],
            "dwg_status": cad_preflight.check_dwg_locks(None),
            "python_libs": cad_preflight.check_python_libs(),
        }
        assess = cad_preflight.recommend_mode(report)
        self.assertIn("recommended_mode", assess)


if __name__ == "__main__":
    unittest.main()
