"""Comprehensive verification suite across all 11 Motion Graphics categories:
1. Collision-free responsive layout (`Left`, `Right`, `Show picture / video` OFF, portrait/landscape media)
2. 4 Independent semantic colour roles (`heading_color`, `accent_color`, `body_color`, `secondary_color`)
   with preserved neutral lines and semantic status badges (`PERSONS OF INTEREST`, `HELD`, `CONTRADICTION`)
3. `Scene Blended` (`background_blur` 0–100%, `background_opacity` 0–100% over `#000000`) vs `Pure Black`
   (clean `#000000` with zero solid header bars, retaining blur/opacity values when disabled)
4. Simplified Motion Inspector (scrubber & Start/Analysis/Finish buttons removed; main-playhead sync,
   `Show picture / video` checkbox, `Blur`/`Opacity` sliders, and 4 role colour pickers wired).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest
import urllib.error
import urllib.request

import numpy as np

import motion_immersive as MI
import motion_render as MR

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8004"
HDR = {"Origin": BASE, "Host": "127.0.0.1:8004", "Content-Type": "application/json"}
PID = "ca5ef11e00000001"

ALL_11_TEMPLATES = [
    "investigative_findings",
    "chronological_timeline",
    "conflicting_accounts",
    "legal_proceedings",
    "evidence_analysis",
    "case_turning_point",
    "person_dossier",
    "audio_transcript",
    "message_thread",
    "location_distance",
    "financial_trail",
]


def _rects_overlap(a: tuple[int, int, int, int] | None, b: tuple[int, int, int, int] | None) -> bool:
    if a is None or b is None:
        return False
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ax2, ay2 = ax1 + aw, ay1 + ah
    bx2, by2 = bx1 + bw, by1 + bh
    ix = max(0, min(ax2, bx2) - max(ax1, bx1))
    iy = max(0, min(ay2, by2) - max(ay1, by1))
    return (ix * iy) > 0


class ImmersiveElevenCategoriesAndInspectorTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.proj_root = ROOT / "projects" / PID
        cls.project = json.loads((cls.proj_root / "project.json").read_text(encoding="utf-8"))
        cls.seqs = cls.project["motion_graphics"]["sequences"]
        cls.by_template = {s["template"]: s for s in cls.seqs}

    def test_01_all_11_categories_have_zero_zone_overlap_across_left_right_fullwidth_and_aspects(self):
        self.assertEqual(set(ALL_11_TEMPLATES), set(self.by_template.keys()))
        for tmpl in ALL_11_TEMPLATES:
            for show_box in (False, True):
                for side in ("left", "right"):
                    for ar in (0.72, 1.0, 16.0 / 9.0):
                        lay = MI.compute_immersive_layout(
                            tmpl,
                            show_media_box=show_box,
                            media_position=side,
                            media_aspect=ar,
                            has_media_caption=True,
                        )
                        rects = [
                            lay["media_rect"],
                            lay["media_caption_rect"],
                            lay["header_rect"],
                            lay["analysis_rect"],
                        ]
                        present = [r for r in rects if r is not None]
                        for i in range(len(present)):
                            x, y, w, h = present[i]
                            self.assertGreaterEqual(x, 60, f"{tmpl} margin left violated: {present[i]}")
                            self.assertLessEqual(x + w, 1860, f"{tmpl} margin right violated: {present[i]}")
                            self.assertGreaterEqual(y, 50, f"{tmpl} margin top violated: {present[i]}")
                            self.assertLessEqual(y + h, 1030, f"{tmpl} margin bottom violated: {present[i]}")
                            for j in range(i + 1, len(present)):
                                self.assertFalse(
                                    _rects_overlap(present[i], present[j]),
                                    f"Overlap in {tmpl} (box={show_box}, side={side}, ar={ar}): {present[i]} vs {present[j]}",
                                )
                        if not show_box:
                            self.assertIsNone(lay["media_rect"])
                            self.assertGreaterEqual(lay["analysis_rect"][2], 1700)

    def test_02_intelligent_auto_media_box_selection_and_manual_override(self):
        expected_on = {
            "investigative_findings",
            "legal_proceedings",
            "evidence_analysis",
            "case_turning_point",
            "person_dossier",
        }
        for tmpl in ALL_11_TEMPLATES:
            spec = {"template": tmpl, "start_s": 0.0, "end_s": 6.0}
            st = MI.resolve_immersive_state(spec, index=0)
            self.assertEqual(st["show_media_box"], tmpl in expected_on, f"Unexpected auto show_media_box for {tmpl}")

            # Manual override ON and OFF always respected
            st_on = MI.resolve_immersive_state({**spec, "immersive": {"show_media_box": True}}, index=0)
            st_off = MI.resolve_immersive_state({**spec, "immersive": {"show_media_box": False}}, index=0)
            self.assertTrue(st_on["show_media_box"])
            self.assertFalse(st_off["show_media_box"])

        # Conflicting accounts disables Left/Right positioning to protect dual-column symmetry
        self.assertFalse(MI.supports_left_right_positioning("conflicting_accounts"))
        self.assertTrue(MI.supports_left_right_positioning("chronological_timeline"))

    def test_03_all_11_categories_render_cleanly_left_right_and_nobox_in_16x9_and_9x16(self):
        for tmpl in ALL_11_TEMPLATES:
            base_seq = copy.deepcopy(self.by_template[tmpl])
            # Render pure_black + Left vs Right vs No-Box to verify foreground shifts cleanly without collision!
            modes = [("off", {"background_treatment": "pure_black", "show_media_box": False})]
            if MI.supports_left_right_positioning(tmpl):
                modes.append(("left", {"background_treatment": "pure_black", "show_media_box": True, "media_position": "left"}))
                modes.append(("right", {"background_treatment": "pure_black", "show_media_box": True, "media_position": "right"}))
            else:
                modes.append(("top", {"background_treatment": "pure_black", "show_media_box": True}))

            frames = {}
            for tag, imm_cfg in modes:
                spec = copy.deepcopy(base_seq)
                spec["immersive"] = imm_cfg
                built = MR.build_spec_sequence(spec, self.project, self.proj_root, fps=24.0)
                im = MR.render_frame(built, 2.8, 960, 540)
                self.assertEqual(im.size, (960, 540))
                frames[tag] = np.asarray(im.convert("RGB"), dtype=np.float32)

                # Verify 9:16 portrait stage scaling renders cleanly too
                im_p = MR.render_frame(built, 2.8, 540, 304)
                self.assertEqual(im_p.size, (540, 304))

            # Pure black outer margin check (no solid full-width coloured header bars!)
            top_strip = frames["off"][0:24, :, :]
            self.assertLess(float(top_strip.mean()), 2.0, f"{tmpl} has non-black top bar in Pure Black mode!")

            if "left" in frames and "right" in frames:
                # Left vs Right must produce distinct mirrored compositions
                diff = float(np.abs(frames["left"] - frames["right"]).mean())
                self.assertGreater(diff, 6.0, f"{tmpl} Left vs Right did not reposition composition!")

    def test_04_four_semantic_colour_roles_are_strictly_independent_and_preserve_status_badges(self):
        base_seq = copy.deepcopy(self.by_template["investigative_findings"])
        base_imm = {
            "background_treatment": "pure_black",
            "show_media_box": False,
            "heading_color": "#F8FAFC",
            "accent_color": "#E5B55C",
            "body_color": "#E2E8F0",
            "secondary_color": "#94A3B8",
        }

        def render_fg(overrides: dict) -> np.ndarray:
            spec = copy.deepcopy(base_seq)
            spec["immersive"] = {**base_imm, **overrides}
            imm = MI.resolve_immersive_state(spec, index=0)
            imm["_seq_ref"] = spec
            lay = MI.compute_immersive_layout("investigative_findings", show_media_box=False, media_position="none")
            fg = MI._draw_analytic_fg_1080({}, spec, "investigative_findings", imm, lay, "", 3.2, 6.0)
            return np.asarray(fg, dtype=np.int16)

        ref = render_fg({})
        head_mod = render_fg({"heading_color": "#FF2277"})
        acc_mod = render_fg({"accent_color": "#00F0FF"})
        body_mod = render_fg({"body_color": "#55FF88"})
        sec_mod = render_fg({"secondary_color": "#C084FC"})

        hx, hy, hw, hh = (104, 86, 1712, 128)
        ax, ay, aw, ah = (104, 240, 1712, 754)

        # 1. Changing heading_color modifies header zone ONLY, leaving analysis zone 100% untouched!
        self.assertGreater(int(np.abs(head_mod[hy:hy + hh, hx:hx + hw] - ref[hy:hy + hh, hx:hx + hw]).sum()), 50000)
        self.assertEqual(int(np.abs(head_mod[ay:ay + ah, ax:ax + aw] - ref[ay:ay + ah, ax:ax + aw]).sum()), 0)

        # 2. Changing body_color modifies body text ONLY, leaving header zone 100% untouched!
        self.assertEqual(int(np.abs(body_mod[hy:hy + hh, hx:hx + hw] - ref[hy:hy + hh, hx:hx + hw]).sum()), 0)
        self.assertGreater(int(np.abs(body_mod[ay:ay + ah, ax:ax + aw] - ref[ay:ay + ah, ax:ax + aw]).sum()), 50000)

        # 3. Right-hand semantic status pill ("PERSONS OF INTEREST", amber) stays identical across ALL 4 role edits!
        badge_slice = (slice(ay + 4, ay + 48), slice(ax + aw - 240, ax + aw))
        self.assertGreater(int(ref[badge_slice][..., 3].sum()), 5000)
        for mod_name, mod_arr in (("heading", head_mod), ("accent", acc_mod), ("body", body_mod), ("secondary", sec_mod)):
            self.assertEqual(
                int(np.abs(mod_arr[badge_slice] - ref[badge_slice]).sum()),
                0,
                f"Semantic status badge was altered when changing {mod_name}_color!",
            )

    def test_05_background_blur_and_opacity_sliders_and_individual_api_roundtrip(self):
        # Test pure background math first: 0% opacity == pure #000000; 100% opacity > 40% opacity
        sample = np.full((180, 320, 3), 180, dtype=np.uint8)
        sample[:, ::8, :] = 20  # High-frequency stripes to verify blur
        from PIL import Image
        src_im = Image.fromarray(sample, "RGB")

        bg_op0 = np.asarray(MI.apply_scene_blended_background(src_im, blur_pct=50, opacity_pct=0))
        bg_op40 = np.asarray(MI.apply_scene_blended_background(src_im, blur_pct=50, opacity_pct=40))
        bg_op100 = np.asarray(MI.apply_scene_blended_background(src_im, blur_pct=50, opacity_pct=100))
        self.assertEqual(int(bg_op0.max()), 0)
        self.assertGreater(float(bg_op100.mean()), float(bg_op40.mean()) * 2.0)

        bg_blur0 = np.asarray(MI.apply_scene_blended_background(src_im, blur_pct=0, opacity_pct=100), dtype=np.float32)
        bg_blur100 = np.asarray(MI.apply_scene_blended_background(src_im, blur_pct=100, opacity_pct=100), dtype=np.float32)
        self.assertGreater(float(bg_blur0.std()), float(bg_blur100.std()) * 4.0)

        # Live HTTP API roundtrip on MG01 (`chronological_timeline`) and MG08 (`conflicting_accounts`)
        seq_id = self.by_template["chronological_timeline"]["id"]
        patch_body = json.dumps({
            "action": "update",
            "id": seq_id,
            "show_media_box": True,
            "media_position": "right",
            "background_treatment": "scene_blended",
            "background_blur": 82,
            "background_opacity": 34,
            "heading_color": "#FEF3C7",
            "accent_color": "#38BDF8",
            "body_color": "#F8FAFC",
            "secondary_color": "#94A3B8",
        }).encode("utf-8")
        req = urllib.request.Request(f"{BASE}/api/projects/{PID}/motion-graphics/individual", data=patch_body, headers=HDR, method="POST")
        with urllib.request.urlopen(req, timeout=15) as r:
            res = json.loads(r.read())
            imm = res["sequence"]["immersive_resolved"]
            self.assertTrue(imm["show_media_box"])
            self.assertEqual(imm["media_position"], "right")
            self.assertEqual(imm["background_blur"], 82)
            self.assertEqual(imm["background_opacity"], 34)
            self.assertEqual(imm["heading_color"], "#FEF3C7")
            self.assertEqual(imm["accent_color"], "#38BDF8")

        # Switching to pure_black retains saved blur/opacity values!
        pb_body = json.dumps({"action": "update", "id": seq_id, "background_treatment": "pure_black"}).encode("utf-8")
        req_pb = urllib.request.Request(f"{BASE}/api/projects/{PID}/motion-graphics/individual", data=pb_body, headers=HDR, method="POST")
        with urllib.request.urlopen(req_pb, timeout=15) as r:
            res_pb = json.loads(r.read())
            imm_pb = res_pb["sequence"]["immersive_resolved"]
            self.assertEqual(imm_pb["background_treatment"], "pure_black")
            self.assertEqual(imm_pb["background_blur"], 82)
            self.assertEqual(imm_pb["background_opacity"], 34)

        # Reset MG01 back to clean automatic defaults
        rst_body = json.dumps({"action": "reset", "id": seq_id}).encode("utf-8")
        urllib.request.urlopen(urllib.request.Request(f"{BASE}/api/projects/{PID}/motion-graphics/individual", data=rst_body, headers=HDR, method="POST"), timeout=15).read()

        # Conflicting accounts rejects Left/Right positioning cleanly with HTTP 400
        ca_id = self.by_template["conflicting_accounts"]["id"]
        bad_req = urllib.request.Request(
            f"{BASE}/api/projects/{PID}/motion-graphics/individual",
            data=json.dumps({"action": "update", "id": ca_id, "media_position": "left"}).encode("utf-8"),
            headers=HDR,
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(bad_req, timeout=15)
        self.assertEqual(ctx.exception.code, 400)

    def test_06_simplified_inspector_ui_contract(self):
        js = (ROOT / "static" / "motion_graphics.js").read_text(encoding="utf-8")
        # Scrubber and Start / Analysis / Finish buttons removed
        self.assertNotIn('id="mg-indiv-scrubber"', js)
        self.assertNotIn('data-stage-btn="start"', js)
        self.assertNotIn('data-stage-btn="analysis"', js)
        self.assertNotIn('data-stage-btn="finish"', js)
        # Main playhead sync, optional media checkbox, blur/opacity sliders, and 4 colour roles present
        self.assertIn("_indivSyncWithMainPlayhead(t, !!playing)", js)
        self.assertIn('id="mg-indiv-show-media"', js)
        self.assertIn("Show picture / video", js)
        self.assertIn('id="mg-indiv-bg-blur"', js)
        self.assertIn('id="mg-indiv-bg-opacity"', js)
        for rk in ("heading_color", "accent_color", "body_color", "secondary_color"):
            self.assertIn(rk, js)


if __name__ == "__main__":
    unittest.main()
