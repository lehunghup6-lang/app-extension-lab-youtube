"""Stage 3 — Cross-Platform Visual Capture (Playwright Mobile-Optimized Retina) & Audio Master Clock.

Standalone CLI:
    python -m pipeline.03_produce_assets --job-dir jobs/<job_id>

Inputs:  `jobs/<job_id>/script.json`
Outputs: `jobs/<job_id>/visuals/*.png`, `jobs/<job_id>/audio/master_mix.wav`, `jobs/<job_id>/media_manifest.json`
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import edge_tts
import numpy as np
from PIL import Image, ImageOps

from .common import (
    CHANNEL_NAME,
    TTS_RATE_LONG,
    TTS_RATE_SHORT,
    TTS_VOICE_PRIMARY,
    resolve_chrome_executable,
)
from .dedup_store import upsert_video_record

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SAMPLE_RATE = 44100


# ==============================================================================
# PART A — MOBILE-OPTIMIZED VISUAL CAPTURE & MINIMAL CLEAN PRO TECH CARDS
# ==============================================================================

def _launch_playwright_browser(p: Any) -> Any:
    exe = resolve_chrome_executable()
    kwargs: dict[str, Any] = {
        "headless": True,
        "args": ["--disable-blink-features=AutomationControlled", "--no-sandbox"],
    }
    if exe:
        kwargs["executable_path"] = exe
    return p.chromium.launch(**kwargs)


def _render_cards_via_playwright(html_list: list[str], out_paths: list[Path], width: int = 1100, height: int = 960) -> list[Path]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = _launch_playwright_browser(p)
        ctx = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
        page = ctx.new_page()
        for markup, out_p in zip(html_list, out_paths):
            page.set_content(markup, wait_until="load")
            page.wait_for_timeout(150)
            page.screenshot(path=str(out_p), type="png")
        browser.close()
    return out_paths


def _smart_trunc(text: str, max_len: int) -> str:
    s = re.sub(r"\s+", " ", (text or "")).strip()
    if len(s) <= max_len:
        return s
    cut = s[:max_len].rsplit(" ", 1)[0].strip(" ,.;:-—–")
    return cut if len(cut) >= max_len // 2 else s[:max_len].strip()


def _build_card_markups(script: dict[str, Any]) -> list[str]:
    """Generate 3 ultra-crisp, mobile-readable Minimal Clean Pro Apple/Notion cards."""
    title = script.get("item_title", "Tech Tip")
    extra = script.get("extra") or {}
    scenes = script.get("scenes") or []
    shortcut = extra.get("shortcut") or _smart_trunc(title.split("—")[0].strip(), 28)
    command = extra.get("command") or script.get("cover_sub") or _smart_trunc(title, 56)
    platform = extra.get("platform") or script.get("pillar_label", "APP & EXTENSION LAB")

    raw_keys = [k.strip() for k in shortcut.split("/")[0].replace("->", "+").split("+") if k.strip()][:4]
    keycaps_html = '<span class="plus">+</span>'.join(
        f'<div class="keycap">{html.escape(k)}</div>' for k in raw_keys
    )
    b1 = scenes[1].get("badge_text", "NHANH GỌN") if len(scenes) > 1 else "NHANH GỌN"
    b2 = scenes[2].get("badge_text", "TỐI ƯU HIỆU SUẤT") if len(scenes) > 2 else "TỐI ƯU HIỆU SUẤT"
    b3 = scenes[3].get("badge_text", "MIỄN PHÍ 100%") if len(scenes) > 3 else "MIỄN PHÍ 100%"

    base_css = """
      * { margin:0; padding:0; box-sizing:border-box; }
      body {
        width: 100vw; height: 100vh; overflow: hidden;
        font-family: 'Be Vietnam Pro', 'Segoe UI', 'DejaVu Sans', sans-serif;
        background:
          radial-gradient(circle at 80% 18%, rgba(59,130,246,0.28), transparent 52%),
          radial-gradient(circle at 18% 82%, rgba(16,185,129,0.20), transparent 50%),
          linear-gradient(155deg, #090E1A 0%, #0F172A 55%, #111827 100%);
        display: flex; align-items: center; justify-content: center;
        color: #F8FAFC;
      }
      .grid {
        position: fixed; inset: 0;
        background-image: radial-gradient(rgba(148,163,184,0.16) 1.5px, transparent 1.5px);
        background-size: 32px 32px;
      }
      .card {
        position: relative; z-index: 2;
        width: 92%; padding: 54px 48px; border-radius: 36px;
        background: rgba(15,23,42,0.88); border: 2.5px solid rgba(148,163,184,0.28);
        box-shadow: 0 32px 72px rgba(0,0,0,0.55);
        display: flex; flex-direction: column; gap: 32px;
      }
      .chip {
        align-self: flex-start; padding: 12px 26px; border-radius: 999px;
        background: rgba(37,99,235,0.22); border: 2px solid #60A5FA;
        color: #93C5FD; font-weight: 800; font-size: 26px; letter-spacing: 0.05em;
      }
      .keys { display: flex; align-items: center; justify-content: center; gap: 20px; padding: 24px 0; flex-wrap: wrap; }
      .keycap {
        min-width: 138px; padding: 30px 38px; text-align: center; border-radius: 26px;
        background: linear-gradient(180deg, #334155 0%, #1E293B 100%);
        color: #FFF; font-size: 56px; font-weight: 800; border: 3px solid #64748B;
        box-shadow: 0 12px 0 #020617, 0 24px 42px rgba(0,0,0,0.45);
      }
      .keycap:last-child {
        background: linear-gradient(180deg, #FACC15 0%, #EAB308 100%);
        color: #090E1A; border-color: #FEF08A; box-shadow: 0 12px 0 #A16207, 0 24px 46px rgba(250,204,21,0.38);
      }
      .plus { font-size: 52px; font-weight: 800; color: #94A3B8; }
      .title { font-size: 48px; font-weight: 800; line-height: 1.24; color: #FFFFFF; text-align: center; }
      .cmd-pill {
        align-self: center; padding: 18px 30px; border-radius: 18px;
        background: rgba(16,185,129,0.16); border: 2px solid #34D399;
        font-family: 'JetBrains Mono', Consolas, monospace;
        font-size: 29px; font-weight: 800; color: #6EE7B7; text-align: center;
      }
    """

    # Card 0: Giant High-Contrast 3D Keycap / Hero Tool Badge
    c0 = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{base_css}</style></head>
    <body><div class="grid"></div>
      <div class="card">
        <div class="chip">{html.escape(platform)}</div>
        <div class="keys">{keycaps_html}</div>
        <div class="title">{html.escape(_smart_trunc(title, 66))}</div>
        <div class="cmd-pill">{html.escape(_smart_trunc(command, 52))}</div>
      </div>
    </body></html>"""

    # Card 1: Full-Bleed Dark Bold Step Terminal (big 34px readable steps on phone!)
    s_bullets = [
        _smart_trunc(scenes[i].get("display_text") or "", 64)
        for i in range(1, min(4, len(scenes)))
        if (scenes[i].get("display_text") or "").strip()
    ]
    while len(s_bullets) < 3:
        s_bullets.append(_smart_trunc(command, 56))
    c1 = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
      * {{ margin:0; padding:0; box-sizing:border-box; }}
      body {{
        width: 100vw; height: 100vh; overflow: hidden;
        font-family: 'Be Vietnam Pro', 'Segoe UI', 'DejaVu Sans', sans-serif;
        background: linear-gradient(155deg, #090E1A 0%, #0F172A 60%, #1E293B 100%);
        display: flex; align-items: center; justify-content: center;
      }}
      .term {{
        width: 92%; border-radius: 30px; overflow: hidden;
        background: #0B1120; border: 2.5px solid rgba(96,165,250,0.35);
        box-shadow: 0 34px 74px rgba(0,0,0,0.65);
      }}
      .bar {{
        padding: 20px 28px; background: #162033; display: flex; align-items: center; gap: 12px;
        border-bottom: 1.5px solid rgba(148,163,184,0.18);
      }}
      .dot {{ width: 16px; height: 16px; border-radius: 50%; }}
      .r {{ background:#EF4444; }} .y {{ background:#F59E0B; }} .g {{ background:#10B981; }}
      .bt {{ margin-left: 14px; color: #E2E8F0; font-family: Consolas, monospace; font-size: 26px; font-weight: 700; }}
      .bd {{ padding: 38px 34px; display: flex; flex-direction: column; gap: 22px; }}
      .cmd {{ color: #FACC15; font-family: Consolas, monospace; font-size: 34px; font-weight: 800; line-height: 1.3; }}
      .cmd span {{ color: #34D399; }}
      .step {{
        padding: 22px 26px; border-radius: 18px;
        background: rgba(30,41,59,0.88); border: 2px solid rgba(148,163,184,0.28);
        color: #FFFFFF; font-size: 32px; font-weight: 700; line-height: 1.32;
      }}
      .step b {{ color: #34D399; margin-right: 10px; }}
    </style></head>
    <body>
      <div class="term">
        <div class="bar"><div class="dot r"></div><div class="dot y"></div><div class="dot g"></div>
          <div class="bt">{html.escape(_smart_trunc(shortcut, 30))}</div>
        </div>
        <div class="bd">
          <div class="cmd"><span>$</span> {html.escape(_smart_trunc(command, 44))}</div>
          <div class="step"><b>01</b>{html.escape(s_bullets[0])}</div>
          <div class="step"><b>02</b>{html.escape(s_bullets[1])}</div>
          <div class="step"><b>03</b>{html.escape(s_bullets[2])}</div>
        </div>
      </div>
    </body></html>"""

    # Card 2: Giant Bold Result Summary Card (zero tiny fonts!)
    cta_line = _smart_trunc(scenes[3].get("display_text") if len(scenes) > 3 else command, 68)
    c2 = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{base_css}
      .rows {{ display: flex; flex-direction: column; gap: 24px; }}
      .row {{ display: flex; align-items: center; gap: 22px; padding: 28px 30px; border-radius: 24px; border: 2px solid rgba(148,163,184,0.28); background: rgba(30,41,59,0.75); }}
      .row.good {{ background: rgba(6,78,59,0.45); border-color: #10B981; border-width: 3px; }}
      .ico {{
        width: 68px; height: 68px; border-radius: 18px; flex-shrink: 0;
        display: flex; align-items: center; justify-content: center;
        font-size: 34px; font-weight: 800; color: #FFF; background: #2563EB;
      }}
      .row.good .ico {{ background: #10B981; color: #052E16; }}
      .rt {{ font-size: 36px; font-weight: 800; color: #FFFFFF; line-height: 1.25; }}
      .row.good .rt {{ color: #FACC15; }}
      .rs {{ font-size: 27px; font-weight: 600; color: #CBD5E1; margin-top: 8px; line-height: 1.32; }}
    </style></head>
    <body><div class="grid"></div>
      <div class="card">
        <div class="chip">{html.escape(platform)}</div>
        <div class="rows">
          <div class="row">
            <div class="ico">1</div>
            <div><div class="rt">{html.escape(_smart_trunc(shortcut, 34))}</div><div class="rs">{html.escape(_smart_trunc(command, 56))}</div></div>
          </div>
          <div class="row good">
            <div class="ico">✓</div>
            <div><div class="rt">{html.escape(b2)}</div><div class="rs">{html.escape(cta_line)}</div></div>
          </div>
        </div>
      </div>
    </body></html>"""

    return [c0, c1, c2]


def _make_detail_zoom_crop(src_path: Path, out_path: Path, box_frac: tuple[float, float, float, float]) -> Path:
    """Create a realistic human screen-recording close-up crop of a real web UI region."""
    im = Image.open(src_path).convert("RGB")
    w, h = im.size
    x0 = int(w * box_frac[0])
    y0 = int(h * box_frac[1])
    x1 = int(w * box_frac[2])
    y1 = int(h * box_frac[3])
    crop = im.crop((x0, y0, max(x0 + 100, x1), max(y0 + 100, y1))).resize((w, h), Image.Resampling.LANCZOS)
    crop.save(out_path, format="PNG")
    return out_path


BLOCKED_MARKERS = [
    "just a moment",
    "verify you are human",
    "xác minh bảo mật",
    "xác minh bạn là con người",
    "cloudflare",
    "attention required",
    "access denied",
    "403 forbidden",
    "checking your browser",
    "enable javascript and cookies",
    "ddos-guard",
    "ray id:",
    "sign in to continue",
    "đăng nhập để tiếp tục",
]


def _probe_video_dur(mp4_path: Path) -> float:
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(mp4_path)],
            capture_output=True, text=True, timeout=15,
        )
        return float((res.stdout or "0").strip() or "0")
    except Exception:
        return 0.0


def _record_live_browser_session(
    url: str,
    out_dir: Path,
    *,
    vp_w: int,
    vp_h: int,
    out_w: int,
    out_h: int,
    fps: int,
    prefix: str = "web",
    max_shots: int = 5,
) -> tuple[list[Path], str, str]:
    """Record a REAL smooth-scrolling & hovering Chromium video + crisp PNG screenshots in one pass."""
    domain = urlparse(url).netloc.replace("www.", "") or "official-app.io"
    shots: list[Path] = []
    live_mp4_str = ""
    raw_webm: Path | None = None
    ready_offset_s = 0.0

    with tempfile.TemporaryDirectory(prefix="pw_rec_") as tmp_dir:
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = _launch_playwright_browser(p)
                t0 = time.monotonic()
                ctx = browser.new_context(
                    viewport={"width": vp_w, "height": vp_h},
                    device_scale_factor=1,
                    locale="vi-VN",
                    record_video_dir=tmp_dir,
                    record_video_size={"width": vp_w, "height": vp_h},
                )
                page = ctx.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=22000)
                page.wait_for_timeout(1600)
                page.add_style_tag(
                    content="""
                    [id*="cookie"], [class*="cookie"], [id*="consent"], [class*="consent"],
                    [aria-label*="cookie" i], .modal-backdrop { display: none !important; }
                    html { scroll-behavior: auto !important; }
                    """
                )
                page.wait_for_timeout(300)

                page_sig = (page.title() + " " + (page.locator("body").inner_text()[:800] if page.locator("body").count() else "")).lower()
                if any(m in page_sig for m in BLOCKED_MARKERS):
                    print(f"[stage3] Rejected anti-bot/error screen on {domain} -> using clean content cards")
                    ctx.close()
                    browser.close()
                    return [], "", domain

                ready_offset_s = max(0.0, time.monotonic() - t0 - 0.1)

                # Capture Hero shot & perform real human-like mouse glide over hero CTA/interactive demo
                sp0 = out_dir / f"{prefix}_shot_0.png"
                page.screenshot(path=str(sp0), type="png")
                im0 = Image.open(sp0).convert("RGB")
                if not all(lo == hi for lo, hi in im0.getextrema()):
                    shots.append(sp0)

                page.mouse.move(int(vp_w * 0.28), int(vp_h * 0.34), steps=12)
                page.wait_for_timeout(350)
                page.mouse.move(int(vp_w * 0.62), int(vp_h * 0.44), steps=18)
                page.wait_for_timeout(550)

                scroll_h = int(page.evaluate("() => Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)"))
                max_y = max(0, scroll_h - vp_h)
                # Stay strictly in top 0%..34% hero/feature zone (NEVER scroll into boring privacy/version/legal footers!)
                is_cws = "chromewebstore.google.com" in url.lower()
                raw_offsets = [] if is_cws else ([int(max_y * f) for f in (0.18, 0.34)] if max_y > 180 else [])
                targets: list[int] = []
                for y in raw_offsets:
                    if y > 0 and (not targets or abs(y - targets[-1]) >= 180):
                        targets.append(y)

                cur_y = 0
                for idx, target_y in enumerate(targets[: max(1, max_shots - 1)], start=1):
                    # Real eased scroll animation recorded at native Chromium framerate!
                    page.evaluate(
                        """([fromY, toY, durMs]) => new Promise(resolve => {
                            const start = performance.now();
                            function step(now) {
                                const t = Math.min(1, (now - start) / durMs);
                                const ease = t < 0.5 ? 2*t*t : 1 - Math.pow(-2*t + 2, 2)/2;
                                window.scrollTo(0, fromY + (toY - fromY) * ease);
                                if (t < 1) requestAnimationFrame(step);
                                else resolve();
                            }
                            requestAnimationFrame(step);
                        })""",
                        [cur_y, target_y, 1150],
                    )
                    cur_y = target_y
                    # Gentle real mouse hover across visible UI elements
                    hx = int(vp_w * (0.36 if idx % 2 == 1 else 0.60))
                    hy = int(vp_h * (0.42 if idx % 2 == 1 else 0.54))
                    page.mouse.move(hx, hy, steps=16)
                    page.wait_for_timeout(550)
                    sp = out_dir / f"{prefix}_shot_{idx}.png"
                    page.screenshot(path=str(sp), type="png")
                    im = Image.open(sp).convert("RGB")
                    if not all(lo == hi for lo, hi in im.getextrema()):
                        shots.append(sp)

                # If page is short (no scrolling), keep recording interactive mouse sweep so clip >= 5s
                if not targets:
                    for mx, my in [(0.74, 0.56), (0.38, 0.62), (0.52, 0.36), (0.64, 0.48)]:
                        page.mouse.move(int(vp_w * mx), int(vp_h * my), steps=20)
                        page.wait_for_timeout(650)

                vid_obj = page.video
                ctx.close()
                if vid_obj:
                    raw_webm = Path(vid_obj.path())
                browser.close()

            if raw_webm and raw_webm.exists() and raw_webm.stat().st_size > 20_000:
                out_mp4 = out_dir / f"{prefix}_live.mp4"
                vf = f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},fps={fps}"
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-loglevel", "error",
                        "-ss", f"{ready_offset_s:.2f}",
                        "-i", str(raw_webm),
                        "-vf", vf,
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "19",
                        "-pix_fmt", "yuv420p", "-an",
                        str(out_mp4),
                    ],
                    check=False,
                    timeout=60,
                )
                if out_mp4.exists() and _probe_video_dur(out_mp4) >= 2.5:
                    live_mp4_str = str(out_mp4)
                else:
                    out_mp4.unlink(missing_ok=True)
        except Exception as exc:
            print(f"[stage3] Playwright live capture fallback ({domain}): {exc}")

    return shots, live_mp4_str, domain


def _load_cloudflare_ai_creds() -> tuple[str, str]:
    acct = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    tok = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    if acct and tok:
        return acct, tok
    cred_p = Path.home() / ".gemini" / "config" / "cloudflare" / "credentials.json"
    if cred_p.exists():
        try:
            d = json.loads(cred_p.read_text(encoding="utf-8"))
            return str(d.get("account_id") or "").strip(), str(d.get("api_token") or "").strip()
        except Exception:
            pass
    return "", ""


def _build_safe_visual_prompt(raw_prompt: str, *, for_cover: bool = True) -> str:
    p = re.sub(r"\s+", " ", (raw_prompt or "").strip())
    if for_cover and "negative space" not in p.lower() and "upper" not in p.lower():
        p += ", main bright vivid focal subject positioned cleanly in the middle and lower half of a vertical 9:16 frame, clean smooth upper third for title"
    if "no screen text" not in p.lower() and "zero text" not in p.lower():
        p += ", bright vivid high-contrast commercial studio photography, crisp sharp lighting, NO computer screen text, NO fake UI, NO menus, strictly zero text, no words, no letters, no watermark"
    return p[:680]


def _fallback_cover_prompt(script: dict[str, Any]) -> str:
    title = (script.get("item_title") or script.get("video_title") or "modern computer tech").strip()
    pillar = script.get("pillar", "pc_tips")
    hint = {
        "extensions": "bright vivid close-up of a sleek silver laptop and glowing luminous blue crystal prism hovering above mechanical keys on a clean bright tech desk",
        "apps": "vivid sharp macro photography of a futuristic glowing sapphire and gold glass shield floating above a modern sleek laptop in crisp studio lighting",
        "ai_tools": "bright vivid 3D glass neural crystal glowing in electric cyan and warm gold light above a minimalist sleek desk in crisp commercial photography",
        "pc_tips": "vivid high-contrast macro studio photography of glowing illuminated mechanical keyboard keys and bright electric cyan and gold energy accents",
    }.get(pillar, "bright vivid commercial studio photography of sleek modern computer hardware with vibrant cyan and warm gold lighting")
    return _build_safe_visual_prompt(f"vertical 9:16 bright vivid editorial photo representing {title[:100]}, {hint}", for_cover=True)


def generate_ai_illustration(prompt: str, out_path: Path, width: int = 768, height: int = 1344, *, for_cover: bool = True) -> Path | None:
    """Generate a real, dramatic 9:16 photorealistic topic illustration via Cloudflare Workers AI (free daily neurons!)
    with automatic fallback chain: Leonardo Lucid Origin (native 9:16) -> FLUX.1-schnell -> Pollinations."""
    full_prompt = _build_safe_visual_prompt(prompt, for_cover=for_cover)
    acct, tok = _load_cloudflare_ai_creds()

    def _save_validated(raw_bytes: bytes) -> Path | None:
        try:
            im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
            if im.width < 320 or im.height < 320:
                return None
            if all(lo == hi for lo, hi in im.getextrema()):
                return None
            if im.size != (width, height):
                im = ImageOps.fit(im, (width, height), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
            im.save(out_path, format="PNG")
            return out_path
        except Exception:
            return None

    # 1. Primary: Cloudflare Workers AI (4-step neuron-efficient chain: Lucid Origin -> FLUX.1-schnell -> DreamShaper-8-LCM)
    if acct and tok:
        cf_models = [
            ("@cf/leonardo/lucid-origin", {"prompt": full_prompt, "width": width, "height": height, "steps": 4}),
            ("@cf/black-forest-labs/flux-1-schnell", {"prompt": full_prompt, "steps": 4}),
            ("@cf/lykon/dreamshaper-8-lcm", {"prompt": full_prompt, "num_steps": 4}),
        ]
        for model, payload in cf_models:
            try:
                url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}"
                req = urllib.request.Request(
                    url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=50) as resp:
                    ctype = resp.headers.get("Content-Type", "")
                    raw = resp.read()
                if "json" in ctype:
                    j = json.loads(raw.decode("utf-8"))
                    b64 = (j.get("result") or {}).get("image")
                    if b64:
                        saved = _save_validated(base64.b64decode(b64))
                        if saved:
                            print(f"[stage3] AI illustration OK ({model.split('/')[-1]}): {out_path.name}")
                            time.sleep(1.2)
                            return saved
                else:
                    saved = _save_validated(raw)
                    if saved:
                        print(f"[stage3] AI illustration OK ({model.split('/')[-1]}): {out_path.name}")
                        time.sleep(1.2)
                        return saved
            except Exception as exc:
                print(f"[stage3] CF AI {model.split('/')[-1]} skipped: {str(exc)[:140]}")
                if "429" in str(exc):
                    time.sleep(1.0)

    # 2. Zero-key real CC0 PHOTOGRAPH fallback via Openverse API (strictly category=photograph — ZERO ugly clipart!)
    try:
        stop_w = {
            "vertical", "widescreen", "dramatic", "photorealistic", "editorial", "illustrating",
            "strictly", "zero", "text", "words", "letters", "watermark", "lighting", "studio",
            "cinema", "cinematic", "ultra", "sharp", "right", "left", "half", "frame", "space",
            "smooth", "dark", "moody", "with", "from", "that", "this", "into", "over", "near",
            "glowing", "neon", "rim", "shot", "image", "subject", "background", "modern", "sleek",
            "bright", "vivid", "commercial", "photography", "crisp", "focus", "close", "macro",
            "dual", "angle", "view", "looking", "placed", "next", "holding", "person", "confused",
            "high", "contrast", "clean", "upper", "third", "middle", "lower", "positioned",
            "representing", "showing", "screen", "fake", "menus", "computer",
        }
        toks = [w for w in re.findall(r"[a-zA-Z]{4,}", prompt.lower()) if w not in stop_w]
        q_terms = " ".join(dict.fromkeys(toks[:2])) or "laptop technology"
        if len(q_terms) < 5:
            q_terms = "laptop technology desk"
        ov_url = (
            f"https://api.openverse.org/v1/images/"
            f"?q={urllib.parse.quote(q_terms)}&category=photograph&license_type=commercial&page_size=6"
        )
        req = urllib.request.Request(ov_url, headers={"User-Agent": "AppExtensionLab/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            results = (json.loads(resp.read().decode("utf-8")).get("results") or [])
        for cand in results:
            img_u = (cand.get("url") or "").strip()
            if not img_u or img_u.lower().endswith(".svg"):
                continue
            try:
                ireq = urllib.request.Request(img_u, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(ireq, timeout=18) as iresp:
                    saved = _save_validated(iresp.read())
                    if saved:
                        print(f"[stage3] Fallback photo OK (openverse '{q_terms}'): {out_path.name}")
                        return saved
            except Exception:
                continue
    except Exception as exc:
        print(f"[stage3] Openverse fallback skipped: {str(exc)[:120]}")
    return None


def _render_step_proof_cards_9x16(script: dict[str, Any], visuals_dir: Path) -> list[Path]:
    """Render 2 razor-sharp, full-bleed 1080x1920 Vietnamese Action Proof visuals (3D tactile keycaps,
    command/URL bar & Before/After comparison) via Playwright for Scenes 3 & 4 — ZERO AI text gibberish!"""
    raw_steps = script.get("demo_steps") or []
    scenes = script.get("scenes") or []
    extra = script.get("extra") or {}
    if not raw_steps:
        # Synthesize clean 2-step proof automatically from scenes 3 & 4 / extra shortcut
        sc2 = scenes[2] if len(scenes) > 2 else {}
        sc3 = scenes[3] if len(scenes) > 3 else {}
        raw_steps = [
            {
                "step_badge": "BƯỚC 1 · THAO TÁC",
                "headline": (sc2.get("badge_text") or "THAO TÁC NHANH")[:28],
                "keys_or_cmd": extra.get("shortcut") or sc2.get("stat_value") or (script.get("item_url") or "").replace("https://", "").strip("/") or "Mở công cụ",
                "detail": (sc2.get("display_text") or "")[:72],
                "metric_left": "",
                "metric_right": "",
            },
            {
                "step_badge": "BƯỚC 2 · KẾT QUẢ",
                "headline": (sc3.get("badge_text") or "KẾT QUẢ TỨC THÌ")[:28],
                "keys_or_cmd": extra.get("command") or sc3.get("stat_value") or "Xong trong 3 giây",
                "detail": (sc3.get("display_text") or "")[:72],
                "metric_left": "",
                "metric_right": "",
            },
        ]

    def _format_cmd_widget(raw_cmd: str) -> str:
        s = (raw_cmd or "").replace("->", "→").replace(" > ", " → ").strip()
        if not s:
            return ""
        # Render tactile 3D keyboard keycaps when shortcut uses '+' (e.g. "Win + R → ncpa.cpl")
        parts = [p.strip() for p in re.split(r"\s*(?:→|>)\s*", s) if p.strip()]
        chunks: list[str] = []
        for idx_p, part in enumerate(parts[:3]):
            if "+" in part and len(part) <= 28:
                keys = [k.strip() for k in part.split("+") if k.strip()]
                k_html = '<span class="plus">+</span>'.join(f'<kbd class="keycap">{html.escape(k)}</kbd>' for k in keys[:4])
                chunks.append(f'<div class="key-row">{k_html}</div>')
            else:
                chunks.append(f'<div class="cmd-pill">{html.escape(part[:38])}</div>')
            if idx_p < len(parts[:3]) - 1:
                chunks.append('<div class="step-arrow">↓</div>')
        return "".join(chunks)

    html_pages: list[str] = []
    for idx_s, st in enumerate(raw_steps[:2]):
        badge = html.escape((st.get("step_badge") or f"BƯỚC {idx_s + 1}").upper()[:28])
        head = html.escape((st.get("headline") or "").strip()[:34])
        cmd_html = _format_cmd_widget(st.get("keys_or_cmd") or "")
        detail = html.escape((st.get("detail") or "").strip()[:86])
        m_left = html.escape((st.get("metric_left") or "").strip()[:28])
        m_right = html.escape((st.get("metric_right") or "").strip()[:28])
        accent_hex = "#38BDF8" if idx_s == 0 else "#34D399"
        glow_rgb = "56, 189, 248" if idx_s == 0 else "52, 211, 153"
        compare_html = ""
        if m_left and m_right:
            compare_html = f"""
            <div class="cmp-row">
              <div class="cmp-card bad"><span class="cmp-dot"></span>{m_left}</div>
              <div class="cmp-card good"><span class="cmp-dot"></span>{m_right}</div>
            </div>"""

        html_pages.append(
            f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
            * {{ box-sizing:border-box; margin:0; padding:0; }}
            body {{
              width:1080px; height:1920px; overflow:hidden;
              font-family:"Segoe UI","Be Vietnam Pro",system-ui,sans-serif;
              background:
                radial-gradient(circle at 50% 34%, rgba({glow_rgb}, 0.24), transparent 54%),
                linear-gradient(175deg, #0D1730 0%, #091122 58%, #070B16 100%);
              color:#F8FAFC;
              display:flex; flex-direction:column; align-items:center;
              padding:270px 64px 480px 64px;
            }}
            .step-badge {{
              display:inline-flex; align-items:center; gap:12px;
              padding:12px 28px; border-radius:999px;
              background:rgba({glow_rgb}, 0.16); border:2px solid rgba({glow_rgb}, 0.55);
              color:{accent_hex}; font-size:30px; font-weight:800; letter-spacing:1.2px;
              margin-bottom:32px;
            }}
            .headline {{
              font-size:62px; font-weight:900; line-height:1.18; text-align:center;
              color:#FFFFFF; margin-bottom:44px; max-width:920px;
              text-shadow:0 6px 24px rgba(0,0,0,0.45);
            }}
            .action-stage {{
              width:100%; max-width:900px;
              background:rgba(15, 23, 42, 0.78);
              border:2px solid rgba(148, 163, 184, 0.28);
              border-radius:36px; padding:48px 40px;
              box-shadow:0 28px 64px rgba(0,0,0,0.48), inset 0 1px 0 rgba(255,255,255,0.12);
              display:flex; flex-direction:column; align-items:center; gap:20px;
            }}
            .key-row {{ display:flex; align-items:center; justify-content:center; gap:18px; flex-wrap:wrap; }}
            .keycap {{
              display:inline-flex; align-items:center; justify-content:center;
              min-width:118px; padding:22px 34px; border-radius:22px;
              background:linear-gradient(180deg, #F8FAFC 0%, #CBD5E1 100%);
              color:#0F172A; font-size:48px; font-weight:900;
              border:2px solid #FFFFFF;
              box-shadow:0 12px 0 #475569, 0 18px 34px rgba(0,0,0,0.45);
            }}
            .plus {{ font-size:44px; font-weight:900; color:#FACC15; }}
            .step-arrow {{ font-size:42px; font-weight:900; color:{accent_hex}; line-height:1; }}
            .cmd-pill {{
              font-family:Consolas,"JetBrains Mono",monospace;
              background:#020617; color:#FACC15;
              border:2px solid rgba(250, 204, 21, 0.65);
              border-radius:22px; padding:24px 36px;
              font-size:42px; font-weight:800; text-align:center; max-width:820px;
              word-break:break-word;
              box-shadow:0 0 36px rgba(250, 204, 21, 0.16);
            }}
            .detail {{
              margin-top:16px; font-size:34px; font-weight:600; color:#CBD5E1;
              text-align:center; line-height:1.42; max-width:800px;
            }}
            .cmp-row {{
              margin-top:34px; width:100%; max-width:900px;
              display:grid; grid-template-columns:1fr 1fr; gap:20px;
            }}
            .cmp-card {{
              padding:22px 24px; border-radius:22px; font-size:30px; font-weight:800;
              display:flex; align-items:center; justify-content:center; gap:12px; text-align:center;
            }}
            .cmp-card.bad {{ background:rgba(225,29,72,0.18); border:2px solid rgba(251,113,133,0.55); color:#FDA4AF; }}
            .cmp-card.good {{ background:rgba(16,185,129,0.20); border:2px solid rgba(52,211,153,0.65); color:#6EE7B7; }}
            .cmp-dot {{ width:14px; height:14px; border-radius:50%; background:currentColor; flex-shrink:0; }}
            </style></head><body>
              <div class="step-badge">{badge}</div>
              <div class="headline">{head}</div>
              <div class="action-stage">
                {cmd_html}
                <div class="detail">{detail}</div>
              </div>
              {compare_html}
            </body></html>"""
        )

    out_paths = [visuals_dir / f"step_proof_{i}.png" for i in range(len(html_pages))]
    try:
        _render_cards_via_playwright(html_pages, out_paths, width=1080, height=1920)
        return [p for p in out_paths if p.exists()]
    except Exception as exc:
        print(f"[stage3] step proof render warn: {exc}")
        return []


def capture_visuals_for_job(script: dict[str, Any], visuals_dir: Path) -> tuple[list[str], str, str, str, bool]:
    """V6 Mixed Visual Storyboard (6 distinct visuals across 6 scenes — ZERO 10-second static loops!):
    - Scenes 1, 2, 5, 6: Bright vivid full-bleed 9:16 photorealistic cinema art (ZERO screen text gibberish!)
    - Scenes 3 & 4: Razor-sharp 1080x1920 Action Proof visuals (3D keycaps / commands / Before-After) OR clean product web Hero!
    - NEVER scrolls Chrome Web Store privacy-policy footers!"""
    visuals_dir.mkdir(parents=True, exist_ok=True)
    url = (script.get("item_url") or "").strip()
    extra = script.get("extra") or {}
    is_cws = "chromewebstore.google.com" in url.lower()

    # 1. Generate bright vivid 9:16 Cover Art + up to 3 distinct scene arts (4 total CF AI images at steps=4!)
    thumb_prompt = (script.get("thumb_image_prompt") or "").strip() or _fallback_cover_prompt(script)
    thumb_art = generate_ai_illustration(thumb_prompt, visuals_dir / "thumb_art.png", width=768, height=1344, for_cover=True)
    thumb_art_path = str(thumb_art) if thumb_art else ""

    scene_arts: list[Path] = []
    s_prompts = [p.strip() for p in (script.get("scene_image_prompts") or []) if isinstance(p, str) and p.strip()]
    for idx, sp in enumerate(s_prompts[:3]):
        ap = generate_ai_illustration(sp, visuals_dir / f"scene_art_{idx}.png", width=768, height=1344, for_cover=False)
        if ap:
            scene_arts.append(ap)

    # 2. ALWAYS render 2 razor-sharp Vietnamese 1080x1920 Action Proof visuals for Scenes 3 & 4!
    step_cards = _render_step_proof_cards_9x16(script, visuals_dir)

    # 3. For clean non-CWS product websites, optionally capture crisp Hero screenshot to pair with step_card
    web_hero: Path | None = None
    domain = extra.get("platform", "Windows 11")
    if url and not is_cws:
        shots, _, domain = _record_live_browser_session(
            url, visuals_dir, vp_w=720, vp_h=700, out_w=1080, out_h=1040, fps=30, prefix="web", max_shots=2
        )
        valid_web = [s for s in shots if not _is_bland_or_blank_shot(s)]
        if valid_web:
            # Pad clean web hero onto dark obsidian 1080x1920 canvas so it blends seamlessly as full-bleed!
            hero_canvas = Image.new("RGB", (1080, 1920), (9, 14, 26))
            w_im = ImageOps.fit(Image.open(valid_web[0]).convert("RGB"), (1080, 1020), method=Image.Resampling.LANCZOS)
            hero_canvas.paste(w_im, (0, 230))
            web_hero_p = visuals_dir / "web_hero_9x16.png"
            hero_canvas.save(web_hero_p, format="PNG")
            web_hero = web_hero_p
    elif url:
        domain = urlparse(url).netloc.replace("www.", "")

    # Assemble 6 distinct full-bleed 9:16 visuals for the 6 scenes:
    # [0: Hook Art, 1: Agitate Art, 2: Step 1 Proof (or Web Hero), 3: Step 2 Proof, 4: Bonus Art, 5: Debate Art]
    pool_art = ([thumb_art] if thumb_art else []) + scene_arts
    if not pool_art:
        card_markups = _build_card_markups(script)
        fallback_p = [visuals_dir / f"card_{i}.png" for i in range(3)]
        _render_cards_via_playwright(card_markups, fallback_p, width=1080, height=1920)
        pool_art = fallback_p

    art_0 = pool_art[0]
    art_1 = pool_art[1] if len(pool_art) > 1 else art_0
    art_2 = pool_art[2] if len(pool_art) > 2 else art_1
    art_3 = pool_art[3] if len(pool_art) > 3 else art_0
    mid_1 = web_hero or (step_cards[0] if len(step_cards) > 0 else art_1)
    mid_2 = step_cards[1] if len(step_cards) > 1 else (step_cards[0] if step_cards else art_2)

    ordered = [art_0, art_1, mid_1, mid_2, art_2, art_3]
    return [str(p) for p in ordered], domain, "", thumb_art_path, True


# ==============================================================================
# PART B — CLEAN NUMPY VIETNAMESE TTS + 6-LAYER PROCEDURAL SFX/BGM (-14 LUFS)
# ==============================================================================

def _decode_mp3_to_pcm16(mp3_path: Path, wav_path: Path) -> np.ndarray:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3_path), "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(wav_path)],
        check=True,
    )
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    return np.frombuffer(raw, dtype=np.int16).copy()


def _trim_tts_cleanly(samples: np.ndarray) -> tuple[np.ndarray, float]:
    if len(samples) == 0:
        return samples, 0.0
    nz = np.where(np.abs(samples) > 75)[0]  # ~-52.8 dBFS preserves Vietnamese final tones (-ng/-nh/-m/-n)
    if len(nz) == 0:
        return samples, 0.0
    start = max(0, int(nz[0]) - int(0.035 * SAMPLE_RATE))
    end = min(len(samples), int(nz[-1]) + int(0.095 * SAMPLE_RATE))
    trimmed = samples[start:end].astype(np.float32)
    fi = min(int(0.020 * SAMPLE_RATE), len(trimmed) // 3)
    fo = min(int(0.045 * SAMPLE_RATE), len(trimmed) // 3)
    if fi > 0:
        trimmed[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo > 0:
        trimmed[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)
    return np.clip(trimmed, -32767, 32767).astype(np.int16), start / SAMPLE_RATE


async def _synth_edge_tts_with_retry(text: str, mp3_path: Path, voice: str, rate: str, pitch: str = "+0Hz") -> list[dict[str, Any]]:
    clean = re.sub(r"\s+", " ", text).strip()
    alt_voice = "vi-VN-HoaiMyNeural" if voice != "vi-VN-HoaiMyNeural" else "vi-VN-NamMinhNeural"
    attempts = [
        (voice, "WordBoundary", 0.0),
        (voice, "WordBoundary", 1.1),
        (voice, "WordBoundary", 2.2),
        (voice, "SentenceBoundary", 2.6),
        (alt_voice, "WordBoundary", 3.2),
    ]
    last_err: Exception | None = None
    for v_try, b_try, delay_s in attempts:
        if delay_s > 0:
            await asyncio.sleep(delay_s)
        try:
            comm = edge_tts.Communicate(text=clean, voice=v_try, rate=rate, pitch=pitch, boundary=b_try)
            words: list[dict[str, Any]] = []
            audio_buf = bytearray()
            async for ch in comm.stream():
                if ch["type"] == "audio":
                    audio_buf.extend(ch["data"])
                elif ch["type"] == "WordBoundary":
                    words.append({"text": ch["text"], "offset_s": ch["offset"] / 10_000_000.0, "duration_s": ch["duration"] / 10_000_000.0})
            if len(audio_buf) > 500:
                mp3_path.write_bytes(bytes(audio_buf))
                await asyncio.sleep(0.45)
                return words
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"edge-tts failed for '{clean[:50]}': {last_err}")


def _align_display_words(raw_words: list[dict[str, Any]], display_text: str, speech_dur_s: float) -> list[dict[str, Any]]:
    tokens = [t for t in re.split(r"\s+", display_text.strip()) if t]
    if not tokens:
        return []
    if len(raw_words) == len(tokens):
        return [{"text": tok, "offset_s": max(0.0, rw["offset_s"]), "duration_s": max(0.06, rw["duration_s"])} for tok, rw in zip(tokens, raw_words)]
    sp_start = max(0.0, raw_words[0]["offset_s"]) if raw_words else 0.0
    sp_end = min(speech_dur_s, max(raw_words[-1]["offset_s"] + raw_words[-1]["duration_s"], sp_start + 0.3)) if raw_words else speech_dur_s
    span = max(0.25, sp_end - sp_start)
    weights = [max(2, len(re.sub(r"[^\w\u00C0-\u1EF9]", "", t))) for t in tokens]
    wsum = sum(weights)
    cur = sp_start
    out = []
    for tok, w in zip(tokens, weights):
        d = span * (w / wsum)
        out.append({"text": tok, "offset_s": cur, "duration_s": d})
        cur += d
    return out


def _add_wave(buf: np.ndarray, sig: np.ndarray, start_s: float, gain: float) -> None:
    i0 = int(round(start_s * SAMPLE_RATE))
    if i0 >= len(buf) or i0 + len(sig) <= 0:
        return
    s0, d0 = max(0, -i0), max(0, i0)
    ln = min(len(sig) - s0, len(buf) - d0)
    if ln > 0:
        buf[d0 : d0 + ln] += sig[s0 : s0 + ln] * gain


def _gen_whoosh(dur_s: float, rng: np.random.Generator) -> np.ndarray:
    n = int(dur_s * SAMPLE_RATE)
    noise = rng.standard_normal(n).astype(np.float32)
    k = np.hanning(48).astype(np.float32)
    k /= k.sum()
    env = np.maximum(0.0, np.sin(np.pi * np.linspace(0.0, 1.0, n, dtype=np.float32))) ** 1.4
    return np.convolve(noise, k, mode="same") * env


def _gen_soft_click(rng: np.random.Generator) -> np.ndarray:
    """Subtle organic mouse-click transient (no robotic synth beep)."""
    n = int(0.028 * SAMPLE_RATE)
    t = np.linspace(0.0, 0.028, n, dtype=np.float32)
    click = rng.standard_normal(n).astype(np.float32) * np.exp(-260.0 * t)
    body = np.sin(2.0 * np.pi * 1650.0 * t) * np.exp(-190.0 * t) * 0.45
    return (click * 0.55 + body)


def _gen_bgm(total_n: int, seed_idx: int = 0) -> np.ndarray:
    """Generate warm low-passed lo-fi ambient bed unique per video (6 harmonic progressions)."""
    progressions = [
        [[261.63, 329.63, 392.00], [220.00, 261.63, 329.63], [174.61, 220.00, 261.63], [196.00, 246.94, 293.66]],
        [[293.66, 349.23, 440.00], [220.00, 261.63, 329.63], [246.94, 293.66, 392.00], [196.00, 246.94, 329.63]],
        [[196.00, 246.94, 293.66], [164.81, 196.00, 246.94], [261.63, 329.63, 392.00], [220.00, 277.18, 329.63]],
        [[220.00, 261.63, 329.63], [174.61, 220.00, 261.63], [261.63, 329.63, 392.00], [196.00, 246.94, 293.66]],
        [[246.94, 293.66, 369.99], [196.00, 246.94, 293.66], [220.00, 277.18, 329.63], [164.81, 196.00, 246.94]],
        [[174.61, 220.00, 261.63], [196.00, 246.94, 293.66], [220.00, 261.63, 329.63], [261.63, 329.63, 392.00]],
    ]
    chords = progressions[abs(seed_idx) % len(progressions)]
    bgm = np.zeros(total_n, dtype=np.float32)
    seg_n = int((2.8 + (abs(seed_idx) % 4) * 0.25) * SAMPLE_RATE)
    idx, ci = 0, 0
    while idx < total_n:
        end = min(total_n, idx + seg_n)
        st = np.linspace(0.0, (end - idx) / SAMPLE_RATE, end - idx, dtype=np.float32)
        # Warm electric-piano/Rhodes fundamental + gentle sub-octave
        pad = sum(0.28 * np.sin(2.0 * np.pi * nf * st) + 0.12 * np.sin(np.pi * nf * st) for nf in chords[ci % len(chords)])
        env = np.maximum(0.0, np.sin(np.pi * np.linspace(0.0, 1.0, end - idx, dtype=np.float32))) ** 0.70
        bgm[idx:end] += pad * env
        idx, ci = end, ci + 1

    # Soft low-pass smoothing removes raw digital sine harshness
    k = np.hanning(33).astype(np.float32)
    k /= k.sum()
    bgm = np.convolve(bgm, k, mode="same")
    fade = min(int(0.6 * SAMPLE_RATE), total_n // 4)
    if fade > 0:
        bgm[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        bgm[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return bgm


def produce_audio_for_job(script: dict[str, Any], audio_dir: Path, voice: str = TTS_VOICE_PRIMARY) -> tuple[str, float, list[dict[str, Any]]]:
    audio_dir.mkdir(parents=True, exist_ok=True)
    is_long = script.get("format") == "long"
    # 0.17s (5 crisp frames @30fps) holds frame 0:00 Shock Cover cleanly while jumping IMMEDIATELY into motion!
    cover_s = 0.0 if is_long else 0.17
    job_seed = abs(hash(script.get("job_id", "seed"))) % 100_000
    rng = np.random.default_rng(job_seed)

    # Human dynamic prosody across 6 V6 scenes (crisp natural ~195 WPM Vietnamese creator pacing -> 32-40s sweet spot!)
    scene_prosody = [
        ("+13%", "+1Hz"),  # scene 1 hook: punchy instant stop
        ("+11%", "+0Hz"),  # scene 2 agitate: clear tension
        ("+12%", "+1Hz"),  # scene 3 step_1: crisp walkthrough
        ("+12%", "+1Hz"),  # scene 4 step_2: payoff reveal
        ("+11%", "+0Hz"),  # scene 5 twist_bonus: save-worthy insight
        ("+10%", "-1Hz"),  # scene 6 cta: natural debate question
    ]

    scene_audios = []
    long_prosody = [("+12%", "+1Hz"), ("+11%", "+0Hz"), ("+12%", "+0Hz"), ("+10%", "-1Hz")]
    for i, sc in enumerate(script["scenes"]):
        mp3_p = audio_dir / f"scene_{i:02d}.mp3"
        wav_p = audio_dir / f"scene_{i:02d}.wav"
        sc_rate, sc_pitch = long_prosody[i % len(long_prosody)] if is_long else scene_prosody[min(i, len(scene_prosody) - 1)]
        raw_w = asyncio.run(_synth_edge_tts_with_retry(sc["tts_text"], mp3_p, voice=voice, rate=sc_rate, pitch=sc_pitch))
        pcm = _decode_mp3_to_pcm16(mp3_p, wav_p)
        trimmed, trim_s = _trim_tts_cleanly(pcm)
        shifted = [{"text": w["text"], "offset_s": max(0.0, w["offset_s"] - trim_s), "duration_s": w["duration_s"]} for w in raw_w]
        sp_dur = len(trimmed) / SAMPLE_RATE
        lead_s = round(float(rng.uniform(0.04, 0.08)), 3)
        hold_s = round(float(rng.uniform(0.15, 0.27)), 3) if not is_long else 0.28
        words = _align_display_words(shifted, sc["display_text"], sp_dur)
        for w in words:
            w["offset_s"] += lead_s
        scene_audios.append({"samples": trimmed, "lead_in_s": lead_s, "scene_dur_s": lead_s + sp_dur + hold_s, "words": words})

    timeline: list[dict[str, Any]] = []
    cur_t = cover_s
    for idx, (sa, meta) in enumerate(zip(scene_audios, script["scenes"])):
        timeline.append(
            {
                "index": idx,
                "start_s": round(cur_t, 4),
                "end_s": round(cur_t + sa["scene_dur_s"], 4),
                "dur_s": round(sa["scene_dur_s"], 4),
                "lead_in_s": sa["lead_in_s"],
                "words": sa["words"],
                "meta": meta,
            }
        )
        cur_t += sa["scene_dur_s"]

    total_dur_s = cur_t + 0.16
    total_n = int(round(total_dur_s * SAMPLE_RATE))

    # Build clean voice stem first, then run warm studio-condenser mic EQ chain before mixing BGM
    voice_buf = np.zeros(total_n, dtype=np.float32)
    for entry, sa in zip(timeline, scene_audios):
        st = entry["start_s"]
        _add_wave(voice_buf, sa["samples"].astype(np.float32) / 32768.0, st + sa["lead_in_s"], 0.96)

    voice_raw_wav = audio_dir / "voice_raw.wav"
    voice_warm_wav = audio_dir / "voice_warm.wav"
    with wave.open(str(voice_raw_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes((np.clip(voice_buf, -0.95, 0.95) * 32767.0).astype(np.int16).tobytes())

    # Warm podcast mic vocal chain removes thin/metallic Edge TTS sheen
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error", "-i", str(voice_raw_wav),
            "-af", "highpass=f=85,equalizer=f=210:t=q:w=1.2:g=2.2,equalizer=f=3100:t=q:w=1.4:g=1.4,lowpass=f=11500,acompressor=threshold=-20dB:ratio=2.4:attack=15:release=110",
            "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(voice_warm_wav),
        ],
        check=True,
    )
    with wave.open(str(voice_warm_wav), "rb") as wf:
        warm_voice = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    voice_raw_wav.unlink(missing_ok=True)
    voice_warm_wav.unlink(missing_ok=True)

    # Mix subtle warm lo-fi ambient bed + ultra-subtle human UI clicks & sparse air whoosh (NO cartoon synth beeps!)
    mix = _gen_bgm(total_n, seed_idx=job_seed) * 0.017
    mix[: min(total_n, len(warm_voice))] += warm_voice[: min(total_n, len(warm_voice))] * 0.96

    for entry in timeline:
        st = entry["start_s"]
        idx = entry["index"]
        role = entry["meta"].get("role", "")
        if is_long:
            if role == "tool_intro":
                _add_wave(mix, _gen_whoosh(0.20, rng), max(0.0, st - 0.05), 0.05)
            elif role == "tool_demo":
                _add_wave(mix, _gen_soft_click(rng), st + min(entry["dur_s"] * 0.42, 2.4), 0.13)
        else:
            if idx == 0:
                # Crisp subtle flash whoosh at 0.02s gives the 0.40s Shock Cover Thumbnail instant pattern-interrupt punch!
                _add_wave(mix, _gen_whoosh(0.22, rng), 0.02, 0.085)
            if idx in (1, 3):
                _add_wave(mix, _gen_whoosh(0.18, rng), max(0.0, st - 0.05), 0.055)
            if idx in (1, 2, 3):
                # Subtle realistic mouse-click timed to mid-scene cursor tap
                _add_wave(mix, _gen_soft_click(rng), st + min(entry["dur_s"] * 0.45, 1.8), 0.14)

    raw_wav = audio_dir / "master_prenorm.wav"
    master_wav = audio_dir / "master_mix.wav"
    with wave.open(str(raw_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes((np.clip(mix, -0.95, 0.95) * 32767.0).astype(np.int16).tobytes())

    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw_wav), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(master_wav)],
        check=True,
    )
    raw_wav.unlink(missing_ok=True)
    return str(master_wav), round(total_dur_s, 3), timeline


def _is_bland_or_blank_shot(img_path: Path) -> bool:
    """Reject empty white canvases (like blank Excalidraw/PairDrop/empty forms) so Long Videos NEVER show boring white voids!"""
    try:
        arr = np.asarray(Image.open(img_path).convert("RGB"), dtype=np.float32)
        gray = arr.mean(axis=2)
        if float(gray.std()) < 22.0:
            return True
        near_white_ratio = float((gray > 240.0).mean())
        near_uniform_ratio = float((np.abs(gray - np.median(gray)) < 8.0).mean())
        return near_white_ratio > 0.78 or near_uniform_ratio > 0.84
    except Exception:
        return True


def _capture_single_tool_widescreen(url: str, tool_name: str, note: str, out_dir: Path, idx: int) -> tuple[list[Path], str, str]:
    """Capture rich 1920x1080 widescreen web walkthrough ONLY when page has genuine visual density (rejects blank white screens!)."""
    domain = urlparse(url).netloc.replace("www.", "") if url else "Windows 11"
    shots: list[Path] = []
    live_mp4_str = ""
    if url:
        raw_shots, raw_vid, domain = _record_live_browser_session(
            url, out_dir, vp_w=1280, vp_h=720, out_w=1920, out_h=1080, fps=24, prefix=f"tool_{idx:02d}", max_shots=2
        )
        valid_shots = [s for s in raw_shots if not _is_bland_or_blank_shot(s)]
        if valid_shots:
            shots = valid_shots
            live_mp4_str = raw_vid
        else:
            if raw_vid and Path(raw_vid).exists():
                Path(raw_vid).unlink(missing_ok=True)
            print(f"[stage3] Filtered blank/minimal web screen ({domain}) -> upgrading to 16:9 Cinema AI art!")
    return shots[:2], domain, live_mp4_str


def capture_long_visuals_for_job(script: dict[str, Any], visuals_dir: Path) -> tuple[list[str], list[str], list[str], str]:
    """Produce V5 Frameless 16:9 Cinema Documentary visuals:
    - Native 1280x720 Cloudflare Lucid Origin cover art (right hero subject, left negative space for giant 3D text!)
    - Unique 16:9 cinema illustration per scene/chapter so EVERY 14-20s beat brings fresh storytelling visuals!
    - Real full-screen 1080p Playwright demos ONLY on rich `tool_demo` pages that pass anti-blank visual check!"""
    visuals_dir.mkdir(parents=True, exist_ok=True)
    chapters = script.get("tools") or []
    scenes = script.get("scenes") or []

    # 1. Generate bespoke 1280x720 Frameless Thumbnail Art (hero on RIGHT half, smooth dark space on LEFT half!)
    t_prompt = (script.get("thumb_image_prompt") or "").strip()
    if not t_prompt:
        t_prompt = (
            f"widescreen 16:9 dramatic photorealistic tech photography illustrating {script.get('item_title', 'computer tech')[:110]}, "
            "main dramatic glowing visual subject positioned cleanly on the RIGHT half of frame, "
            "smooth dark atmospheric moody negative space on the LEFT half for YouTube thumbnail headline, "
            "dramatic crimson and cyan rim lighting, ultra sharp 8k, strictly zero text, no words, no letters, no watermark"
        )
    thumb_art = generate_ai_illustration(t_prompt, visuals_dir / "thumb_art_16x9.png", width=1280, height=720, for_cover=False)
    thumb_art_path = str(thumb_art) if thumb_art else ""

    # 2. Capture rich live web walkthroughs (deduped by URL so 1-app deep-dives don't re-record the exact same URL 4 times!)
    url_cache: dict[str, tuple[list[Path], str, str]] = {}
    chap_web: list[tuple[list[Path], str, str]] = []
    for i, ch in enumerate(chapters):
        u = (ch.get("url") or "").strip()
        if u and u in url_cache:
            chap_web.append(url_cache[u])
        elif u:
            res = _capture_single_tool_widescreen(u, ch.get("name", f"Chapter {i+1}"), ch.get("note", ""), visuals_dir, i)
            url_cache[u] = res
            chap_web.append(res)
        else:
            chap_web.append(([], "Windows 11", ""))

    # 3. Generate neuron-smart 16:9 cinematic editorial art (1 cover + at most 1 bespoke art per chapter = max 5 images/Long!)
    # Reusing thumb_art for intro & outro ensures strong click-to-hook continuity AND cuts CF AI calls in half!
    generated_scene_arts: dict[int, Path] = {}
    chapter_art_cache: dict[int, Path] = {}
    for sc_idx, sc in enumerate(scenes):
        role = sc.get("role", "")
        ti = max(0, min(len(chapters) - 1, int(sc.get("tool_index", 0)))) if chapters else 0
        # For `tool_demo` with a valid rich live web capture, skip redundant AI art and show live 1080p demo!
        has_rich_web = (ti < len(chap_web)) and bool(chap_web[ti][0])
        if role == "tool_demo" and has_rich_web:
            continue
        if role in ("intro", "outro") and thumb_art:
            generated_scene_arts[sc_idx] = thumb_art
            continue
        # Share 1 bespoke 16:9 chapter illustration across paired tool_intro / tool_demo scenes (when no rich web demo)
        if ti in chapter_art_cache:
            generated_scene_arts[sc_idx] = chapter_art_cache[ti]
            continue
        vp = (sc.get("visual_prompt") or "").strip()
        if not vp:
            ch_txt = chapters[ti].get("name", "") if chapters else script.get("item_title", "")
            vp = f"widescreen 16:9 dramatic photorealistic editorial tech documentary shot illustrating {ch_txt[:100]} — {sc.get('key_point', '')[:90]}, dramatic studio rim lighting, 8k, strictly zero text, no letters, no words"
        art_p = generate_ai_illustration(vp, visuals_dir / f"chap_{ti:02d}_art.png", width=1280, height=720, for_cover=False)
        if art_p:
            chapter_art_cache[ti] = art_p
            generated_scene_arts[sc_idx] = art_p

    # Fallback card only if Cloudflare AI AND web capture are both completely offline
    fallback_art: Path | None = thumb_art or (next(iter(generated_scene_arts.values()), None))
    if fallback_art is None:
        cards = _build_card_markups(script)
        fb_p = visuals_dir / "fallback_16x9.png"
        _render_cards_via_playwright([cards[0]], [fb_p], width=1280, height=720)
        fallback_art = fb_p

    shot_paths: list[str] = []
    scene_domains: list[str] = []
    scene_live_videos: list[str] = []
    for sc_idx, sc in enumerate(scenes):
        role = sc.get("role", "")
        ti = max(0, min(len(chapters) - 1, int(sc.get("tool_index", 0)))) if chapters else 0
        w_shots, w_dom, w_vid = chap_web[ti] if ti < len(chap_web) else ([], "Windows 11", "")

        if role == "tool_demo" and w_shots:
            pick = w_shots[1] if len(w_shots) > 1 else w_shots[0]
            shot_paths.append(str(pick))
            scene_domains.append(w_dom)
            scene_live_videos.append(w_vid)
        else:
            art_pick = generated_scene_arts.get(sc_idx) or fallback_art
            shot_paths.append(str(art_pick))
            scene_domains.append(w_dom)
            scene_live_videos.append("")

    return shot_paths, scene_domains, scene_live_videos, thumb_art_path


def _fmt_srt_ts(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000)))
    hh = ms_total // 3_600_000
    mm = (ms_total % 3_600_000) // 60_000
    ss = (ms_total % 60_000) // 1000
    ms = ms_total % 1000
    return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"


def export_vietnamese_srt(timeline: list[dict[str, Any]], out_srt: Path) -> Path:
    """Export clean, exact-timestamp UTF-8 Vietnamese .srt subtitle file for YouTube Search SEO."""
    blocks: list[str] = []
    idx = 1
    for entry in timeline:
        words = entry.get("words") or []
        base_s = float(entry["start_s"])
        if not words:
            txt = (entry.get("meta", {}).get("display_text") or "").strip()
            if txt:
                blocks.append(f"{idx}\n{_fmt_srt_ts(base_s)} --> {_fmt_srt_ts(float(entry['end_s']))}\n{txt}\n")
                idx += 1
            continue
        # Chunk into crisp 6-9 word subtitle cues synced to real speech offsets
        chunk_sz = 8
        for i in range(0, len(words), chunk_sz):
            sub_w = words[i : i + chunk_sz]
            st = base_s + float(sub_w[0]["offset_s"])
            en = base_s + float(sub_w[-1]["offset_s"]) + max(0.18, float(sub_w[-1]["duration_s"]))
            if en <= st + 0.15:
                en = st + 0.35
            line_txt = " ".join(w["text"] for w in sub_w).strip()
            if line_txt:
                blocks.append(f"{idx}\n{_fmt_srt_ts(st)} --> {_fmt_srt_ts(en)}\n{line_txt}\n")
                idx += 1
    out_srt.write_text("\n".join(blocks), encoding="utf-8")
    return out_srt


def run_stage_3(job_dir: Path, voice: str = TTS_VOICE_PRIMARY) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    is_long = script.get("format") == "long"
    active_voice = script.get("voice_id") or voice

    live_video_path = ""
    scene_live_videos: list[str] = []
    thumb_art_path = ""
    is_fullbleed_art = False
    if is_long:
        shot_paths, scene_domains, scene_live_videos, thumb_art_path = capture_long_visuals_for_job(script, job_dir / "visuals")
        domain = scene_domains[0] if scene_domains else "appextensionlab"
    else:
        shot_paths, domain, live_video_path, thumb_art_path, is_fullbleed_art = capture_visuals_for_job(script, job_dir / "visuals")
        scene_domains = [domain] * len(script.get("scenes", []))

    master_wav, total_dur_s, timeline = produce_audio_for_job(script, job_dir / "audio", voice=active_voice)
    srt_path = export_vietnamese_srt(timeline, job_dir / "captions_vi.srt")

    # For Long-Form videos, inject EXACT YouTube Chapters (MM:SS) from the real audio clock into video_description!
    if is_long:
        chap_lines = []
        seen_ts: set[str] = set()
        for entry in timeline:
            role = entry["meta"].get("role", "")
            if role in ("intro", "tool_intro", "outro"):
                sec = int(round(entry["start_s"]))
                ts_lbl = "00:00" if role == "intro" else f"{sec // 60:02d}:{sec % 60:02d}"
                if ts_lbl in seen_ts:
                    continue
                seen_ts.add(ts_lbl)
                ct = (entry["meta"].get("chapter_title") or ("Mở đầu" if role == "intro" else ("Tổng kết" if role == "outro" else f"Mục {entry['index']}"))).strip()
                ct = ct.replace("->", "→").replace("<-", "←").replace("<", "").replace(">", "")
                chap_lines.append(f"{ts_lbl} {ct}")
        chapters_block = "Mục lục nhanh:\n" + "\n".join(chap_lines) if chap_lines else ""
        if "{{CHAPTERS}}" in script.get("video_description", ""):
            script["video_description"] = script["video_description"].replace("{{CHAPTERS}}", chapters_block)
            (job_dir / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
            (job_dir / "caption.txt").write_text(
                f"TITLE: {script['video_title']}\nPLAYLIST: {script.get('playlist', '')}\nFORMAT: LONG 16:9\n\n--- DESCRIPTION ---\n{script['video_description']}\n",
                encoding="utf-8",
            )

    manifest = {
        "job_id": script["job_id"],
        "format": script.get("format", "short"),
        "domain": domain,
        "scene_domains": scene_domains,
        "shot_paths": shot_paths,
        "thumb_art_path": thumb_art_path,
        "is_fullbleed_art": is_fullbleed_art,
        "live_video_path": live_video_path,
        "scene_live_videos": scene_live_videos,
        "master_wav": master_wav,
        "srt_path": str(srt_path),
        "cover_dur_s": 0.0 if is_long else 0.17,
        "total_dur_s": total_dur_s,
        "voice": active_voice,
        "timeline": timeline,
    }
    (job_dir / "media_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    upsert_video_record({"job_id": script["job_id"], "duration_s": total_dur_s, "status": "assets_ready"})
    return {
        "stage": "03_produce_assets",
        "job_id": script["job_id"],
        "domain": domain,
        "shots": len(shot_paths),
        "live_recorded": bool(live_video_path or any(scene_live_videos)),
        "duration_s": total_dur_s,
        "master_wav": master_wav,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 3: Capture visuals & produce clean TTS/SFX master audio")
    parser.add_argument("--job-dir", type=str, required=True)
    parser.add_argument("--voice", type=str, default=TTS_VOICE_PRIMARY)
    args = parser.parse_args()
    res = run_stage_3(Path(args.job_dir), voice=args.voice)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
