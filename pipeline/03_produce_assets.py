"""Stage 3 — Cross-Platform Visual Capture (Playwright Mobile-Optimized Retina) & Audio Master Clock.

Standalone CLI:
    python -m pipeline.03_produce_assets --job-dir jobs/<job_id>

Inputs:  `jobs/<job_id>/script.json`
Outputs: `jobs/<job_id>/visuals/*.png`, `jobs/<job_id>/audio/master_mix.wav`, `jobs/<job_id>/media_manifest.json`
"""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import re
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import edge_tts
import numpy as np
from PIL import Image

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


def _build_card_markups(script: dict[str, Any]) -> list[str]:
    """Generate 3 ultra-crisp, mobile-readable Minimal Clean Pro Apple/Notion cards."""
    title = script.get("item_title", "Tech Tip")
    extra = script.get("extra") or {}
    scenes = script.get("scenes") or []
    shortcut = extra.get("shortcut") or title.split("—")[0].strip()[:20]
    command = extra.get("command") or script.get("cover_sub") or title[:56]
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
          radial-gradient(circle at 76% 24%, rgba(37,99,235,0.16), transparent 55%),
          linear-gradient(155deg, #FFFFFF 0%, #F8FAFC 55%, #EFF6FF 100%);
        display: flex; align-items: center; justify-content: center;
        color: #0F172A;
      }
      .grid {
        position: fixed; inset: 0;
        background-image: radial-gradient(rgba(15,23,42,0.09) 1.5px, transparent 1.5px);
        background-size: 30px 30px;
      }
      .card {
        position: relative; z-index: 2;
        width: 78%; padding: 48px 44px; border-radius: 34px;
        background: rgba(255,255,255,0.96); border: 2px solid #E2E8F0;
        box-shadow: 0 28px 64px -18px rgba(15,23,42,0.18);
        display: flex; flex-direction: column; gap: 26px;
      }
      .chip {
        align-self: flex-start; padding: 9px 20px; border-radius: 999px;
        background: #EFF6FF; border: 1.5px solid #BFDBFE;
        color: #1D4ED8; font-weight: 800; font-size: 20px; letter-spacing: 0.05em;
      }
      .keys { display: flex; align-items: center; justify-content: center; gap: 16px; padding: 18px 0; flex-wrap: wrap; }
      .keycap {
        min-width: 112px; padding: 24px 30px; text-align: center; border-radius: 22px;
        background: linear-gradient(180deg, #1E293B 0%, #0F172A 100%);
        color: #FFF; font-size: 42px; font-weight: 800; border: 2px solid #334155;
        box-shadow: 0 10px 0 #020617, 0 20px 34px rgba(15,23,42,0.28);
      }
      .keycap:last-child {
        background: linear-gradient(180deg, #3B82F6 0%, #2563EB 100%);
        border-color: #60A5FA; box-shadow: 0 10px 0 #1E40AF, 0 22px 40px rgba(37,99,235,0.4);
      }
      .plus { font-size: 40px; font-weight: 800; color: #94A3B8; }
      .title { font-size: 36px; font-weight: 800; line-height: 1.25; color: #0F172A; text-align: center; }
      .cmd-pill {
        align-self: center; padding: 12px 24px; border-radius: 14px;
        background: #F1F5F9; border: 1.5px solid #CBD5E1;
        font-family: 'JetBrains Mono', Consolas, monospace;
        font-size: 22px; font-weight: 700; color: #1E293B; text-align: center;
      }
    """

    # Card 0: Tactile 3D Keycap / Hero Tool Badge
    c0 = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{base_css}</style></head>
    <body><div class="grid"></div>
      <div class="card">
        <div class="chip">{html.escape(platform)}</div>
        <div class="keys">{keycaps_html}</div>
        <div class="title">{html.escape(title)}</div>
        <div class="cmd-pill">{html.escape(command)}</div>
      </div>
    </body></html>"""

    # Card 1: Dark Obsidian Feature Spotlight / Terminal Window
    c1 = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
      * {{ margin:0; padding:0; box-sizing:border-box; }}
      body {{
        width: 100vw; height: 100vh; overflow: hidden;
        font-family: 'Be Vietnam Pro', 'Segoe UI', 'DejaVu Sans', sans-serif;
        background: linear-gradient(155deg, #0F172A 0%, #111827 60%, #1E293B 100%);
        display: flex; align-items: center; justify-content: center;
      }}
      .term {{
        width: 80%; border-radius: 30px; overflow: hidden;
        background: #0B0F19; border: 2px solid rgba(148,163,184,0.25);
        box-shadow: 0 34px 74px rgba(0,0,0,0.55);
      }}
      .bar {{
        padding: 20px 28px; background: #161D2F; display: flex; align-items: center; gap: 11px;
        border-bottom: 1px solid rgba(148,163,184,0.16);
      }}
      .dot {{ width: 14px; height: 14px; border-radius: 50%; }}
      .r {{ background:#EF4444; }} .y {{ background:#F59E0B; }} .g {{ background:#10B981; }}
      .bt {{ margin-left: 14px; color: #94A3B8; font-family: Consolas, monospace; font-size: 20px; }}
      .bd {{ padding: 38px 36px; display: flex; flex-direction: column; gap: 20px; }}
      .cmd {{ color: #60A5FA; font-family: Consolas, monospace; font-size: 28px; font-weight: 700; line-height: 1.35; }}
      .cmd span {{ color: #10B981; }}
      .step {{
        padding: 18px 24px; border-radius: 16px;
        background: rgba(59,130,246,0.14); border: 1.5px solid rgba(96,165,250,0.34);
        color: #F8FAFC; font-size: 24px; font-weight: 700;
      }}
      .ok {{ color: #34D399; font-size: 22px; font-weight: 700; margin-top: 4px; }}
    </style></head>
    <body>
      <div class="term">
        <div class="bar"><div class="dot r"></div><div class="dot y"></div><div class="dot g"></div>
          <div class="bt">{html.escape(CHANNEL_NAME)} · {html.escape(platform)}</div>
        </div>
        <div class="bd">
          <div class="cmd"><span>&gt;</span> {html.escape(command)}</div>
          <div class="step">01 · {html.escape(b1)}</div>
          <div class="step">02 · {html.escape(b2)}</div>
          <div class="step">03 · {html.escape(b3)}</div>
          <div class="ok">✓ Thực chiến · Nhanh gọn · An toàn 100%</div>
        </div>
      </div>
    </body></html>"""

    # Card 2: Before / After Conversion Comparison Card
    c2 = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{base_css}
      .rows {{ display: flex; flex-direction: column; gap: 20px; }}
      .row {{ display: flex; align-items: center; gap: 20px; padding: 24px 26px; border-radius: 22px; border: 2px solid #E2E8F0; background: #F8FAFC; }}
      .row.good {{ background: #EFF6FF; border-color: #2563EB; }}
      .ico {{
        width: 54px; height: 54px; border-radius: 15px; flex-shrink: 0;
        display: flex; align-items: center; justify-content: center;
        font-size: 28px; font-weight: 800; color: #FFF; background: #94A3B8;
      }}
      .row.good .ico {{ background: #2563EB; }}
      .rt {{ font-size: 26px; font-weight: 800; color: #0F172A; line-height: 1.25; }}
      .rs {{ font-size: 19px; font-weight: 500; color: #475569; margin-top: 4px; }}
    </style></head>
    <body><div class="grid"></div>
      <div class="card">
        <div class="chip">HIỆU QUẢ THỰC TẾ</div>
        <div class="rows">
          <div class="row">
            <div class="ico">X</div>
            <div><div class="rt">Cách làm thủ công cũ</div><div class="rs">Nhiều bước rườm rà, dễ quên &amp; tốn thời gian</div></div>
          </div>
          <div class="row good">
            <div class="ico">✓</div>
            <div><div class="rt">Áp dụng {html.escape(shortcut)}</div><div class="rs">Xong tức thì — nâng cấp tốc độ làm việc ngay</div></div>
          </div>
        </div>
        <div class="cmd-pill" style="color:#2563EB; background:#EFF6FF; border-color:#BFDBFE;">Lưu video ngay · {html.escape(CHANNEL_NAME)}</div>
      </div>
    </body></html>"""

    return [c0, c1, c2]


def capture_visuals_for_job(script: dict[str, Any], visuals_dir: Path) -> tuple[list[str], str]:
    """Capture mobile-optimized retina UI screenshots (860x780 @ 2x) + Spotlight Metric card."""
    visuals_dir.mkdir(parents=True, exist_ok=True)
    url = (script.get("item_url") or "").strip()
    extra = script.get("extra") or {}
    card_markups = _build_card_markups(script)

    if not url:
        card_paths = [visuals_dir / f"card_{i}.png" for i in range(3)]
        _render_cards_via_playwright(card_markups, card_paths, width=1100, height=960)
        return [str(p) for p in card_paths], extra.get("platform", "Windows 11 • System")

    domain = urlparse(url).netloc.replace("www.", "") or "official-app.io"
    shots: list[Path] = []
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = _launch_playwright_browser(p)
            # Compact 860x780 @ 2x retina makes webpage UI & typography 1.6x larger & bolder on mobile Shorts!
            ctx = browser.new_context(
                viewport={"width": 860, "height": 780},
                device_scale_factor=2,
                locale="vi-VN",
            )
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=22000)
            page.wait_for_timeout(2000)
            page.add_style_tag(
                content="""
                [id*="cookie"], [class*="cookie"], [id*="consent"], [class*="consent"],
                [aria-label*="cookie" i], .modal-backdrop { display: none !important; }
                """
            )
            page.wait_for_timeout(350)

            scroll_h = page.evaluate("() => Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)")
            offsets = [0, min(580, max(0, scroll_h - 780)), min(1220, max(0, scroll_h - 780))]
            for idx, y in enumerate(offsets):
                if y > 0:
                    page.evaluate(f"window.scrollTo(0, {int(y)})")
                    page.wait_for_timeout(650)
                sp = visuals_dir / f"web_shot_{idx}.png"
                page.screenshot(path=str(sp), type="png")
                im = Image.open(sp).convert("RGB")
                if not all(lo == hi for lo, hi in im.getextrema()):
                    shots.append(sp)
            browser.close()
    except Exception as exc:
        print(f"[stage3] Playwright capture fallback ({domain}): {exc}")

    # Always render Spotlight Terminal + Before/After summary cards to mix visual rhythm & beat monotony!
    spotlight_paths = [visuals_dir / "card_spotlight.png", visuals_dir / "card_compare.png"]
    _render_cards_via_playwright([card_markups[1], card_markups[2]], spotlight_paths, width=1100, height=960)

    if len(shots) >= 2:
        # Optimal 5-scene visual rhythm: Real UI Hero -> Spotlight Card -> Real UI Feature -> Real UI Zoom -> Compare Card
        ordered = [shots[0], spotlight_paths[0], shots[1], shots[-1], spotlight_paths[1]]
    elif len(shots) == 1:
        ordered = [shots[0], spotlight_paths[0], shots[0], spotlight_paths[1], spotlight_paths[0]]
    else:
        hero_card = visuals_dir / "card_hero.png"
        _render_cards_via_playwright([card_markups[0]], [hero_card], width=1100, height=960)
        ordered = [hero_card, spotlight_paths[0], spotlight_paths[1], hero_card, spotlight_paths[0]]

    return [str(p) for p in ordered], domain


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


async def _synth_edge_tts_with_retry(text: str, mp3_path: Path, voice: str, rate: str) -> list[dict[str, Any]]:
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
            comm = edge_tts.Communicate(text=clean, voice=v_try, rate=rate, boundary=b_try)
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


def _gen_chime(freqs: list[float], dur_s: float, decay: float = 7.5) -> np.ndarray:
    n = int(dur_s * SAMPLE_RATE)
    t = np.linspace(0.0, dur_s, n, dtype=np.float32)
    sig = sum((0.55 ** i) * np.sin(2.0 * np.pi * f * t) for i, f in enumerate(freqs))
    return sig * np.exp(-decay * t) * np.minimum(1.0, t / 0.008)


def _gen_bgm(total_n: int) -> np.ndarray:
    chords = [
        [261.63, 329.63, 392.00, 493.88],
        [220.00, 261.63, 329.63, 392.00],
        [174.61, 220.00, 261.63, 329.63],
        [196.00, 246.94, 293.66, 392.00],
    ]
    bgm = np.zeros(total_n, dtype=np.float32)
    seg_n = int(2.6 * SAMPLE_RATE)
    idx, ci = 0, 0
    while idx < total_n:
        end = min(total_n, idx + seg_n)
        st = np.linspace(0.0, (end - idx) / SAMPLE_RATE, end - idx, dtype=np.float32)
        pad = sum(0.25 * np.sin(2.0 * np.pi * nf * st) for nf in chords[ci % len(chords)])
        env = np.maximum(0.0, np.sin(np.pi * np.linspace(0.0, 1.0, end - idx, dtype=np.float32))) ** 0.55
        pulse = 0.85 + 0.15 * np.sin(2.0 * np.pi * (1.0 / 0.65) * st)
        bgm[idx:end] += pad * env * pulse
        idx, ci = end, ci + 1
    fade = min(int(0.5 * SAMPLE_RATE), total_n // 4)
    if fade > 0:
        bgm[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        bgm[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return bgm


def produce_audio_for_job(script: dict[str, Any], audio_dir: Path, voice: str = TTS_VOICE_PRIMARY) -> tuple[str, float, list[dict[str, Any]]]:
    audio_dir.mkdir(parents=True, exist_ok=True)
    is_long = script.get("format") == "long"
    rate = TTS_RATE_LONG if is_long else TTS_RATE_SHORT
    cover_s = 0.0 if is_long else 0.40
    hold_s = 0.30 if is_long else 0.24

    scene_audios = []
    for i, sc in enumerate(script["scenes"]):
        mp3_p = audio_dir / f"scene_{i:02d}.mp3"
        wav_p = audio_dir / f"scene_{i:02d}.wav"
        raw_w = asyncio.run(_synth_edge_tts_with_retry(sc["tts_text"], mp3_p, voice=voice, rate=rate))
        pcm = _decode_mp3_to_pcm16(mp3_p, wav_p)
        trimmed, trim_s = _trim_tts_cleanly(pcm)
        shifted = [{"text": w["text"], "offset_s": max(0.0, w["offset_s"] - trim_s), "duration_s": w["duration_s"]} for w in raw_w]
        sp_dur = len(trimmed) / SAMPLE_RATE
        lead_s = 0.06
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

    total_dur_s = cur_t + 0.18
    total_n = int(round(total_dur_s * SAMPLE_RATE))
    rng = np.random.default_rng(2026)
    mix = _gen_bgm(total_n) * 0.024

    if cover_s > 0:
        _add_wave(mix, _gen_whoosh(0.28, rng), 0.0, 0.14)
        _add_wave(mix, _gen_chime([659.25, 987.77, 1318.51], 0.36, 7.0), 0.03, 0.11)

    for entry, sa in zip(timeline, scene_audios):
        st = entry["start_s"]
        _add_wave(mix, sa["samples"].astype(np.float32) / 32768.0, st + sa["lead_in_s"], 0.95)
        if entry["index"] > 0:
            _add_wave(mix, _gen_whoosh(0.20, rng), max(0.0, st - 0.04), 0.09)
            _add_wave(mix, _gen_chime([520.0], 0.06, 38.0), st, 0.07)
        _add_wave(mix, _gen_chime([880.0, 1174.66], 0.18, 13.0), st + 0.10, 0.065)
        hl = (entry["meta"].get("highlight_word") or "").strip().lower()
        if hl:
            for w in entry["words"]:
                if hl in w["text"].lower():
                    _add_wave(mix, _gen_chime([1567.98, 2093.00], 0.20, 12.0), st + w["offset_s"], 0.055)
                    break

    end_t = max(0.0, total_dur_s - 0.55)
    for k, f in enumerate([523.25, 659.25, 783.99, 1046.50]):
        _add_wave(mix, _gen_chime([f], 0.40, 6.0), end_t + k * 0.07, 0.055)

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


def run_stage_3(job_dir: Path, voice: str = TTS_VOICE_PRIMARY) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    shot_paths, domain = capture_visuals_for_job(script, job_dir / "visuals")
    master_wav, total_dur_s, timeline = produce_audio_for_job(script, job_dir / "audio", voice=voice)

    manifest = {
        "job_id": script["job_id"],
        "domain": domain,
        "shot_paths": shot_paths,
        "master_wav": master_wav,
        "cover_dur_s": 0.0 if script.get("format") == "long" else 0.40,
        "total_dur_s": total_dur_s,
        "voice": voice,
        "timeline": timeline,
    }
    (job_dir / "media_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    upsert_video_record({"job_id": script["job_id"], "duration_s": total_dur_s, "status": "assets_ready"})
    return {
        "stage": "03_produce_assets",
        "job_id": script["job_id"],
        "domain": domain,
        "shots": len(shot_paths),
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
