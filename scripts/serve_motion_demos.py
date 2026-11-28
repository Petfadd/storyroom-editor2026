#!/usr/bin/env python3
"""Standalone Live Preview Gallery for Storyroom Motion-Graphics Demos (Port 8005).

Serves `demos/motion_graphics/` with full HTTP Range (206 Partial Content) streaming,
allowing instant playback and scrubbing in any browser over `*.e2b.app` without
modifying Storyroom Editor.
"""
from __future__ import annotations

import os
from pathlib import Path
from flask import Flask, Response, abort, request, send_file

REPO = Path(__file__).resolve().parent.parent
DEMOS_DIR = REPO / "demos" / "motion_graphics"

app = Flask(__name__)


@app.after_request
def _allow_embed(resp: Response) -> Response:
    resp.headers.pop("X-Frame-Options", None)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp


@app.get("/media/<path:rel_path>")
def serve_media(rel_path: str):
    target = (DEMOS_DIR / rel_path).resolve()
    if not str(target).startswith(str(DEMOS_DIR.resolve())) or not target.is_file():
        abort(404)
    return send_file(target, conditional=True, mimetype="video/mp4")


@app.get("/")
def index() -> str:
    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Storyroom — Proposed Motion Graphics Demos</title>
  <style>
    :root {
      --bg: #090c12;
      --card: #111723;
      --border: rgba(255,255,255,0.10);
      --ink: #f3f1ec;
      --muted: #93a0b8;
      --accent: #f2b33d;
      --accent2: #2ee6d6;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 28px 32px 64px;
      background: var(--bg);
      color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
    }
    .wrap { max-width: 1320px; margin: 0 auto; }
    .eyebrow {
      font-size: 12px;
      letter-spacing: 0.12em;
      text-transform: uppercase;
      color: var(--accent);
      font-weight: 700;
      margin-bottom: 6px;
    }
    h1 { margin: 0 0 8px; font-size: 28px; font-weight: 800; }
    p.lead { margin: 0 0 24px; color: var(--muted); font-size: 15px; line-height: 1.5; }
    .hero {
      background: var(--card);
      border: 1px solid rgba(242,179,61,0.35);
      border-radius: 14px;
      padding: 18px;
      margin-bottom: 34px;
      box-shadow: 0 18px 48px rgba(0,0,0,0.45);
    }
    .hero-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 12px;
      flex-wrap: wrap;
    }
    .badge {
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      padding: 5px 10px;
      border-radius: 6px;
      background: rgba(242,179,61,0.14);
      color: var(--accent);
      border: 1px solid rgba(242,179,61,0.35);
    }
    .badge.teal {
      background: rgba(46,230,214,0.12);
      color: var(--accent2);
      border-color: rgba(46,230,214,0.32);
    }
    video {
      width: 100%;
      aspect-ratio: 16 / 9;
      background: #000;
      border-radius: 10px;
      display: block;
    }
    h2 {
      font-size: 19px;
      margin: 28px 0 14px;
      padding-bottom: 8px;
      border-bottom: 1px solid var(--border);
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(390px, 1fr));
      gap: 18px;
    }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .card-title { font-weight: 700; font-size: 15px; }
    .card-desc { color: var(--muted); font-size: 13px; line-height: 1.45; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="eyebrow">Context-Aware Adaptive Cinematic Design · Storyroom Editor v0.4.66+</div>
    <h1>Adaptive Motion Graphics Engine — Same-Category Showcase &amp; Long-Form Documentary Runs</h1>
    <p class="lead">
      Inspect how the same motion-graphic categories adapt automatically across distinct documentary visual worlds and Producer Manual HEX/Icon/Texture overrides, plus full 10:30, 12:00, and 3:00 end-to-end Storyroom documentary renders.
    </p>

    <div class="hero">
      <div class="hero-head">
        <div>
          <strong style="font-size:17px;">Adaptive Visual Styling — Same-Category Context &amp; Manual Override Showcase (00:30)</strong>
          <div style="color:var(--muted);font-size:13px;margin-top:3px;">1920×1080 · 24fps · Maritime vs High Desert vs Producer Manual Custom HEX + Blueprint + Locked Override</div>
        </div>
        <span class="badge teal">New · Adaptive Design Engine</span>
      </div>
      <video controls preload="metadata" src="/media/adaptive_styling_same_category_showcase_1080p.mp4?v=2"></video>
    </div>

    <div class="grid" style="margin-bottom:28px;">
      <div class="card">
        <div><span class="badge">Long-Form Test Run #1 · 10:30</span></div>
        <div class="card-title">Harbor Ledger — The Port Authority &amp; Boatyard Case (10 min 30s)</div>
        <div class="card-desc">630.0s end-to-end Maritime &amp; Financial Investigation · 3 live radio soundbites · People Picture Cards · Adaptive slate/emerald/parchment styling + 1 Locked Producer Manual Override.</div>
        <video controls preload="metadata" src="/media/test_run_10m30s_harbor_ledger_720p.mp4?v=2"></video>
      </div>

      <div class="card">
        <div><span class="badge teal">Long-Form Test Run #2 · 12:00</span></div>
        <div class="card-title">Milepost 114 — The High Desert Vanishing (12 min 00s)</div>
        <div class="card-desc">720.0s end-to-end Warm Desert Highway Cold Case · 3 live 911/search soundbites · People Picture Cards · Adaptive desert/obsidian docket styling + verified dynamic soundbite re-sync.</div>
        <video controls preload="metadata" src="/media/test_run_12m00s_milepost_114_720p.mp4?v=2"></video>
      </div>
    </div>

    <div class="hero">
      <div class="hero-head">
        <div>
          <strong style="font-size:17px;">The Last Timeline — Dana Whitfield · Full 3-Minute All-11-Categories Showcase (03:00)</strong>
          <div style="color:var(--muted);font-size:13px;margin-top:3px;">1920×1080 · 24fps · Picture Card + Live Soundbite + All 11 Motion Categories + Context-Aware Adaptive Styling</div>
        </div>
        <span class="badge">Full 3:00 1080p Film</span>
      </div>
      <video controls preload="metadata" src="/media/test_run_3min_dana_whitfield_1080p.mp4?v=6"></video>
    </div>

    <div class="hero">
      <div class="hero-head">
        <div>
          <strong style="font-size:17px;">Master Showcase Reel — Variations + 5 New True-Crime Categories (00:47)</strong>
          <div style="color:var(--muted);font-size:13px;margin-top:3px;">1920×1080 · 24fps · Synced sfxlib Sound Design</div>
        </div>
        <span class="badge">All Proposed Additions Combined</span>
      </div>
      <video controls preload="metadata" src="/media/proposed_expansion/proposed_new_motions_and_variations_demo.mp4?v=3"></video>
    </div>

    <h2>Individual Proposed Expansion Clips (6 Clips)</h2>
    <div class="grid">
      <div class="card">
        <div><span class="badge">Episode Variations</span></div>
        <div class="card-title">00 · Cross-Episode Theme &amp; Palette Variations</div>
        <div class="card-desc">Existing categories restyled across Light Archival Paper (Serif + Mirrored), Green Phosphor over Photo Push-In, and Dark Obsidian Docket.</div>
        <video controls preload="metadata" src="/media/proposed_expansion/00_style_variation_showcase.mp4?v=3"></video>
      </div>

      <div class="card">
        <div><span class="badge teal">New Category 01</span></div>
        <div class="card-title">01 · Person / Suspect Dossier</div>
        <div class="card-desc">Archival subject portrait with slow push-in, role/age header, 4 beat-timed case profile rows, and overshoot red keycard stamp.</div>
        <video controls preload="metadata" src="/media/proposed_expansion/01_person_dossier_demo.mp4"></video>
      </div>

      <div class="card">
        <div><span class="badge teal">New Category 02</span></div>
        <div class="card-title">02 · 911 / Wiretap Verbatim Callout</div>
        <div class="card-desc">Dispatch channel metadata, live 52-bar reactive voice waveform, and word-by-word highlighted verbatim quote.</div>
        <video controls preload="metadata" src="/media/proposed_expansion/02_audio_transcript_911_demo.mp4"></video>
      </div>

      <div class="card">
        <div><span class="badge teal">New Category 03</span></div>
        <div class="card-title">03 · Forensic SMS / Phone Extraction</div>
        <div class="card-desc">Cellebrite UFED device metadata column + incoming/outgoing timestamped message bubbles + cellular cutoff alert banner.</div>
        <video controls preload="metadata" src="/media/proposed_expansion/03_message_thread_demo.mp4"></video>
      </div>

      <div class="card">
        <div><span class="badge teal">New Category 04</span></div>
        <div class="card-title">04 · Location &amp; Travel Window Callout</div>
        <div class="card-desc">Tactical corridor grid, animated route path, rolling mileage/time counter (18.4 MI / 28 MIN), and alibi discrepancy bar.</div>
        <video controls preload="metadata" src="/media/proposed_expansion/04_location_distance_demo.mp4"></video>
      </div>

      <div class="card">
        <div><span class="badge teal">New Category 05</span></div>
        <div class="card-title">05 · Financial / Policy Money Trail</div>
        <div class="card-desc">Connected ledger flow cards, rolling dollar counter ($485,000), and pre-incident audit anomaly banner.</div>
        <video controls preload="metadata" src="/media/proposed_expansion/05_financial_trail_demo.mp4"></video>
      </div>
    </div>

    <h2>Existing 6 <code>storyroom-kit</code> Categories (For Comparison)</h2>
    <div class="grid">
      <div class="card">
        <div class="card-title">Existing 01–06 Combined Reel</div>
        <video controls preload="metadata" src="/media/all_six_categories_combined_demo.mp4"></video>
      </div>
      <div class="card">
        <div class="card-title">2-Minute Full Documentary Test Run (Dana Whitfield)</div>
        <video controls preload="metadata" src="/media/test_run_2min_dana_whitfield_1080p.mp4"></video>
      </div>
    </div>
  </div>
</body>
</html>"""


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8005"))
    app.run(host="0.0.0.0", port=port, threaded=True)
