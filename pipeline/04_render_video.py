"""Stage 4 — Fast Cross-Platform Minimal Clean Pro Video Renderer (Zero-Orphan Balanced Karaoke).

Standalone CLI:
    python -m pipeline.04_render_video --job-dir jobs/<job_id>

Inputs:  `jobs/<job_id>/script.json` + `jobs/<job_id>/media_manifest.json`
Outputs: `jobs/<job_id>/<job_id>.mp4` (1080x1920 30fps CFR yuv420p +faststart AAC 192k)
"""
from __future__ import annotations

import argparse
from functools import lru_cache
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from .common import ASSETS_DIR, CHANNEL_NAME, PALETTE, resolve_font
from .dedup_store import export_git_registries, mark_item_status, upsert_video_record

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

W, H, FPS = 1080, 1920, 30

# 4 cohesive human-editorial studio accent themes (prevents robotic identical-clone channel look)
STUDIO_THEMES = [
    {"accent": (37, 99, 235), "accent_soft": (239, 246, 255), "accent_border": (191, 219, 254), "bg_top": (255, 255, 255), "bg_bot": (241, 245, 249)},
    {"accent": (5, 150, 105), "accent_soft": (236, 253, 245), "accent_border": (167, 243, 208), "bg_top": (255, 255, 255), "bg_bot": (240, 253, 244)},
    {"accent": (79, 70, 229), "accent_soft": (238, 242, 255), "accent_border": (199, 210, 254), "bg_top": (255, 255, 255), "bg_bot": (241, 245, 255)},
    {"accent": (217, 119, 6), "accent_soft": (255, 251, 235), "accent_border": (253, 230, 138), "bg_top": (255, 255, 255), "bg_bot": (248, 250, 252)},
]


def _pick_theme(job_id: str) -> dict[str, tuple[int, int, int]]:
    return STUDIO_THEMES[abs(hash(job_id)) % len(STUDIO_THEMES)]


def _font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(resolve_font(weight), size)


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1, c3 = 1.70158, 2.70158
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


class FFmpegFrameReader:
    """Zero-RAM-spike streaming RGB24 frame reader for Playwright live Chromium screen-recordings."""

    def __init__(self, mp4_path: str, width: int, height: int) -> None:
        self.width = width
        self.height = height
        self.frame_bytes = width * height * 3
        self.proc: subprocess.Popen[bytes] | None = None
        if mp4_path and Path(mp4_path).exists():
            self.proc = subprocess.Popen(
                [
                    "ffmpeg", "-loglevel", "error",
                    "-stream_loop", "-1",
                    "-i", str(mp4_path),
                    "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", f"{width}x{height}", "-",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )

    def next_frame(self) -> Image.Image | None:
        if not self.proc or not self.proc.stdout:
            return None
        buf = self.proc.stdout.read(self.frame_bytes)
        if len(buf) != self.frame_bytes:
            return None
        return Image.frombytes("RGB", (self.width, self.height), buf)

    def close(self) -> None:
        if self.proc:
            try:
                if self.proc.stdout:
                    self.proc.stdout.close()
                self.proc.terminate()
                self.proc.wait(timeout=3)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None


@lru_cache(maxsize=8)
def _build_cinema_vignette_rgba(
    top_h: int = 360,
    top_alpha: int = 190,
    bot_start: int = 1140,
    bot_alpha: int = 235,
) -> Image.Image:
    """Reusable smooth top & bottom dark cinema fade overlay (ZERO hard edges, ZERO boxes!)."""
    alpha_1d = np.zeros((H,), dtype=np.float32)
    if top_h > 0:
        t = np.linspace(0.0, 1.0, top_h, dtype=np.float32)
        alpha_1d[:top_h] = np.maximum(alpha_1d[:top_h], top_alpha * ((1.0 - t) ** 1.65))
    if bot_start < H:
        b = np.linspace(0.0, 1.0, H - bot_start, dtype=np.float32)
        alpha_1d[bot_start:] = np.maximum(alpha_1d[bot_start:], bot_alpha * (b ** 1.35))
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    arr[:, :, 0] = 6
    arr[:, :, 1] = 10
    arr[:, :, 2] = 18
    arr[:, :, 3] = np.clip(alpha_1d[:, None], 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def _build_edge_feather_mask(fw: int = W, fh: int = 1040, fade_px: int = 44) -> Image.Image:
    """Vertical top/bottom feather alpha mask so edge-to-edge web demos melt seamlessly with ZERO hard frame lines!"""
    m = np.full((fh, fw), 255, dtype=np.uint8)
    ramp = np.linspace(0, 255, fade_px, dtype=np.uint8)[:, None]
    m[:fade_px, :] = ramp
    m[-fade_px:, :] = ramp[::-1]
    return Image.fromarray(m, mode="L")


def _render_fullbleed_hook_frame(
    cover_art: Image.Image,
    script: dict[str, Any],
    scene_t: float,
    theme: dict[str, tuple[int, int, int]],
    pages: list[list[list[dict[str, Any]]]],
    progress_frac: float = 0.0,
) -> Image.Image:
    """100% FRAMELESS FULL-BLEED CINEMA HOOK (0.40s -> 2.65s).
    ZERO boxes, ZERO cards, ZERO browser chrome — live Ken Burns real illustration + giant floating contrast text!"""
    before_txt = (script.get("hook_before") or script.get("cover_headline") or "LÀM THỦ CÔNG MẤT GIỜ").strip().upper()
    after_txt = (script.get("hook_after") or script.get("cover_sub") or "XONG TRONG 1 CLICK").strip().upper()

    # Smooth subtle Ken Burns zoom into the full-bleed topic illustration + cinema dark readability wash
    zoom_prog = min(1.0, max(0.0, scene_t / 2.4))
    bg = _prepare_stage_shot(cover_art, W, H, zoom_prog, "ui_center")
    dark_wash = Image.new("RGB", (W, H), (7, 10, 18))
    canvas = Image.blend(bg, dark_wash, 0.56)
    vignette = _build_cinema_vignette_rgba(top_h=680, top_alpha=155, bot_start=1060, bot_alpha=235)
    canvas = Image.alpha_composite(canvas.convert("RGBA"), vignette).convert("RGB")
    draw = ImageDraw.Draw(canvas)

    # Floating minimalist top kicker (NO box!)
    series_lbl = (script.get("series_tag") or script.get("pillar_label") or "MẸO HAY").upper()[:24]
    f_tag = _font("extrabold", 34)
    tw = int(draw.textlength(series_lbl, font=f_tag))
    draw.text(((W - tw) // 2, 186), series_lbl, font=f_tag, fill=(250, 204, 21), stroke_width=7, stroke_fill=(6, 9, 16))
    draw.rectangle((W // 2 - 64, 236, W // 2 + 64, 241), fill=(250, 204, 21))

    # FRAMELESS BEFORE / PAIN BLOCK (Y=295..590) — Raw floating white typography with smart context label!
    a_bef = ease_out_cubic(min(1.0, (scene_t + 0.08) / 0.24))
    by0 = 296 + int((1.0 - a_bef) * 20)
    is_funfact = (not (script.get("item_url") or "").strip()) and ("?" in before_txt or script.get("pillar") == "pc_tips")
    lbl_b = "BẠN CÓ BIẾT?" if is_funfact else "CÁCH CŨ"
    lbl_a = "SỰ THẬT LÀ" if is_funfact else "CHỈ 1 CLICK"
    f_lbl = _font("extrabold", 42)
    lw_b = int(draw.textlength(lbl_b, font=f_lbl))
    draw.text(((W - lw_b) // 2, by0), lbl_b, font=f_lbl, fill=(255, 86, 86), stroke_width=8, stroke_fill=(8, 10, 16))

    f_bef, b_lines = _fit_giant_lines(draw, before_txt, max_w=W - 96, start_size=84, min_size=58, max_lines=2)
    cur_y = by0 + 64
    for ln in b_lines:
        bb = draw.textbbox((0, 0), ln, font=f_bef, stroke_width=9)
        tx = (W - (bb[2] - bb[0])) // 2
        ty = cur_y - bb[1]
        draw.text((tx, ty + 8), ln, font=f_bef, fill=(4, 6, 12), stroke_width=10, stroke_fill=(4, 6, 12))
        draw.text((tx, ty), ln, font=f_bef, fill=(248, 250, 252), stroke_width=9, stroke_fill=(8, 11, 20))
        cur_y += (bb[3] - bb[1]) + 22

    # Clean floating yellow downward chevron (NO circle box!)
    a_arr = ease_out_back(min(1.0, (scene_t + 0.06) / 0.30))
    ay = max(cur_y + 18, 600) + int((1.0 - a_arr) * 18)
    cx = W // 2
    draw.polygon([(cx - 34, ay), (cx + 34, ay), (cx, ay + 46)], fill=(250, 204, 21), outline=(8, 11, 20))
    draw.line([(cx - 34, ay), (cx, ay + 46), (cx + 34, ay)], fill=(255, 255, 255), width=4)

    # FRAMELESS AFTER / PAYOFF BLOCK (Y=ay+78) — Blazing Neon Yellow giant typography!
    a_aft = ease_out_back(min(1.0, (scene_t + 0.04) / 0.36))
    y_after = ay + 74 + int((1.0 - a_aft) * 26)
    lw_a = int(draw.textlength(lbl_a, font=f_lbl))
    draw.text(((W - lw_a) // 2, y_after), lbl_a, font=f_lbl, fill=(52, 211, 153), stroke_width=8, stroke_fill=(6, 10, 16))

    f_aft, a_lines = _fit_giant_lines(draw, after_txt, max_w=W - 88, start_size=94, min_size=62, max_lines=2)
    cur_y = y_after + 64
    for ln in a_lines:
        bb = draw.textbbox((0, 0), ln, font=f_aft, stroke_width=10)
        tx = (W - (bb[2] - bb[0])) // 2
        ty = cur_y - bb[1]
        draw.text((tx, ty + 9), ln, font=f_aft, fill=(4, 6, 12), stroke_width=11, stroke_fill=(4, 6, 12))
        draw.text((tx, ty), ln, font=f_aft, fill=(250, 204, 21), stroke_width=10, stroke_fill=(8, 11, 20))
        cur_y += (bb[3] - bb[1]) + 22

    # Giant 64px Kinetic Captions synced cleanly inside Shorts Safe Zone
    _draw_karaoke_subtitles(canvas, pages, scene_t, theme)
    # Thin minimal progress line
    draw.rectangle((48, 1566, 916, 1572), fill=(51, 65, 85))
    draw.rectangle((48, 1566, 48 + max(16, int(868 * min(1.0, progress_frac))), 1572), fill=(250, 204, 21))
    return canvas


def _build_base_canvas(theme: dict[str, tuple[int, int, int]]) -> Image.Image:
    """Deep Obsidian Studio Canvas for Shorts (3x higher contrast & focus on mobile screens)."""
    y = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    top = np.array((9, 14, 26), dtype=np.float32)
    bot = np.array((17, 24, 39), dtype=np.float32)
    arr = np.broadcast_to((top * (1.0 - y) + bot * y)[:, None, :], (H, W, 3)).astype(np.uint8).copy()

    yy, xx = np.ogrid[:H, :W]
    dist = np.sqrt(((xx - W * 0.50) / 620.0) ** 2 + ((yy - H * 0.36) / 680.0) ** 2)
    glow = np.clip(1.0 - dist, 0.0, 1.0) ** 2 * 0.16
    acc = np.array(theme["accent"], dtype=np.float32)
    arr = np.clip(arr.astype(np.float32) * (1.0 - glow[..., None]) + acc * glow[..., None], 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


def _load_mini_logo(size: int = 44) -> Image.Image:
    av = ASSETS_DIR / "avatar_800x800.png"
    if av.exists():
        im = Image.open(av).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=12, fill=255)
        out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        out.paste(im, (0, 0), mask)
        return out
    return Image.new("RGBA", (size, size), (*PALETTE["card_dark"], 255))


def _draw_top_bar(canvas: Image.Image, logo_rgba: Image.Image, pillar_label: str, theme: dict[str, tuple[int, int, int]]) -> None:
    """Minimal ultra-clean header strictly below YouTube Shorts top danger zone (Y=166..226) — zero clutter!"""
    draw = ImageDraw.Draw(canvas)
    logo_sm = logo_rgba.resize((36, 36), Image.Resampling.LANCZOS)
    canvas.paste(logo_sm, (36, 178), logo_sm)
    draw.text((84, 182), "@AppExtensionLab", font=_font("bold", 23), fill=(148, 163, 184))


def _build_stage_shadow(fw: int = 1024, fh: int = 974) -> Image.Image:
    shadow = Image.new("RGBA", (fw + 36, fh + 36), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((18, 22, fw + 18, fh + 22), radius=32, fill=(0, 0, 0, 95))
    return shadow.filter(ImageFilter.GaussianBlur(16))


def _prepare_stage_shot(src_img: Image.Image, stage_w: int, stage_h: int, progress: float, focus: str) -> Image.Image:
    sw, sh = src_img.size
    base_scale = max(stage_w / sw, stage_h / sh)
    t = ease_out_cubic(progress)
    if focus == "ui_zoom":
        zoom, cx, cy = 1.06 + 0.12 * t, 0.50, 0.44 + 0.06 * t
    elif focus == "ui_top":
        zoom, cx, cy = 1.03 + 0.08 * t, 0.50, 0.36 + 0.10 * t
    elif focus == "ui_center":
        zoom, cx, cy = 1.10 - 0.06 * t, 0.50, 0.50
    else:
        zoom, cx, cy = 1.02 + 0.07 * t, 0.50, 0.48

    cw = min(sw, max(64, int(stage_w / (base_scale * zoom))))
    ch = min(sh, max(64, int(stage_h / (base_scale * zoom))))
    x0 = max(0, min(sw - cw, int(cx * sw - cw / 2)))
    y0 = max(0, min(sh - ch, int(cy * sh - ch / 2)))
    return src_img.crop((x0, y0, x0 + cw, y0 + ch)).resize((stage_w, stage_h), Image.Resampling.BILINEAR)


def _draw_browser_stage(
    canvas: Image.Image,
    shot_img: Image.Image,
    domain: str,
    scene_progress: float,
    focus: str,
    cached_shadow: Image.Image,
    cached_mask: Image.Image,
    prev_view: Image.Image | None = None,
    xfade_alpha: float = 1.0,
    override_view: Image.Image | None = None,
) -> Image.Image:
    """100% FRAMELESS EDGE-TO-EDGE LIVE STAGE (1080x1040, Y=210..1250).
    ZERO rounded borders, ZERO fake macOS traffic-light chrome — melts seamlessly into dark obsidian studio!"""
    fy, fw, fh = 210, W, 1040
    view = override_view if override_view is not None else _prepare_stage_shot(shot_img, fw, fh, scene_progress, focus)
    if prev_view is not None and 0.0 <= xfade_alpha < 1.0:
        blended = Image.blend(prev_view, view, xfade_alpha)
        canvas.paste(blended, (0, fy), cached_mask)
    else:
        canvas.paste(view, (0, fy), cached_mask)
    return view


def _draw_desktop_cursor(canvas: Image.Image, fx: int, fy: int, fw: int, fh: int, scene_idx: int, scene_prog: float, accent: tuple[int, int, int]) -> None:
    """Draw a subtle realistic desktop arrow cursor gliding & tapping on real UI screenshots."""
    if scene_idx not in (1, 2, 3):
        return
    # Smooth human-like bezier-like glide from entry point to focal UI target
    targets = [
        ((0.76, 0.78), (0.48, 0.46)),
        ((0.26, 0.72), (0.56, 0.42)),
        ((0.70, 0.30), (0.44, 0.54)),
    ]
    (sx, sy), (ex, ey) = targets[(scene_idx - 1) % len(targets)]
    move_t = ease_out_cubic(min(1.0, scene_prog / 0.44))
    cx = int(fx + fw * (sx + (ex - sx) * move_t))
    cy = int(fy + 64 + (fh - 64) * (sy + (ey - sy) * move_t))
    draw = ImageDraw.Draw(canvas)

    # Subtle click ring right when cursor lands (~0.45..0.62)
    if 0.44 <= scene_prog <= 0.64:
        rt = (scene_prog - 0.44) / 0.20
        rad = int(10 + 30 * ease_out_cubic(rt))
        w_ring = max(2, int(5 * (1.0 - rt)))
        draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=accent, width=w_ring)

    # Crisp macOS/Windows dark arrow cursor with white halo border
    pts = [
        (cx, cy),
        (cx, cy + 32),
        (cx + 8, cy + 25),
        (cx + 15, cy + 38),
        (cx + 20, cy + 35),
        (cx + 13, cy + 22),
        (cx + 24, cy + 22),
    ]
    draw.polygon([(x + 2, y + 3) for x, y in pts], fill=(15, 23, 42))
    draw.polygon(pts, fill=(15, 23, 42), outline=(255, 255, 255), width=2)


def _draw_callout_row(canvas: Image.Image, meta: dict[str, Any], scene_t: float, theme: dict[str, tuple[int, int, int]]) -> None:
    """Frameless floating top-right focus keyword (NO pill box, NO border — clean cinema typography!)."""
    badge_text = (meta.get("badge_text") or "").strip().upper()[:20]
    stat_val = (meta.get("stat_value") or "").strip()[:10]
    combined = f"{badge_text} · {stat_val}" if (badge_text and stat_val and stat_val.lower() not in badge_text.lower()) else (badge_text or stat_val)
    if not combined:
        return

    anim = ease_out_back(min(1.0, max(0.0, scene_t / 0.25)))
    y0 = 172 + int((1.0 - anim) * 12)
    draw = ImageDraw.Draw(canvas)
    f_badge = _font("extrabold", 28)
    while draw.textlength(combined, font=f_badge) > 540 and len(combined) > 12:
        combined = combined.rsplit(" ", 1)[0]
    tw = int(draw.textlength(combined, font=f_badge))
    x0 = W - 36 - tw
    draw.text((x0, y0), combined, font=f_badge, fill=(250, 204, 21), stroke_width=6, stroke_fill=(6, 9, 16))


def _chunk_balanced_karaoke_pages(words: list[dict[str, Any]], font: ImageFont.FreeTypeFont, max_w: int = 830, max_words_per_line: int = 3) -> list[list[list[dict[str, Any]]]]:
    """Fast-paced 2-3 word Kinetic Caption chunker: max 2 bold lines/page, ZERO orphan words!"""
    if not words:
        return []
    dummy = ImageDraw.Draw(Image.new("RGB", (10, 10)))

    def _pack_lines(word_list: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        lines: list[list[dict[str, Any]]] = []
        cur: list[dict[str, Any]] = []
        cur_w = 0
        sp_w = int(dummy.textlength(" ", font=font)) + 16
        for w in word_list:
            tw = int(dummy.textlength(w["text"], font=font)) + 18
            if cur and (cur_w + sp_w + tw > max_w or len(cur) >= max_words_per_line):
                lines.append(cur)
                cur, cur_w = [w], tw
            else:
                cur_w = tw if not cur else cur_w + sp_w + tw
                cur.append(w)
        if cur:
            lines.append(cur)
        return lines

    lines = _pack_lines(words)
    pages = [lines[i : i + 2] for i in range(0, len(lines), 2)]

    if len(pages) >= 2:
        last_words = [w for ln in pages[-1] for w in ln]
        if len(last_words) <= 1:
            combined = [w for ln in pages[-2] for w in ln] + last_words
            mid = len(combined) // 2
            pages[-2] = _pack_lines(combined[:mid])[:2]
            pages[-1] = _pack_lines(combined[mid:])[:2]
    return pages


def _draw_karaoke_subtitles(
    canvas: Image.Image,
    pages: list[list[list[dict[str, Any]]]],
    scene_t: float,
    theme: dict[str, tuple[int, int, int]],
) -> None:
    """GIANT 66px Bold Kinetic Captions (Pure White + 5px Obsidian Stroke + Neon Yellow active pop!).
    Strictly inside YouTube Shorts Safe Zone (X=44..912, Y=1262..1536) — 55% larger & 3x cleaner on mobile!"""
    if not pages:
        return
    active_page = pages[0]
    for pg in pages:
        first_w, last_w = pg[0][0], pg[-1][-1]
        if scene_t >= first_w["offset_s"] - 0.10:
            active_page = pg
        if first_w["offset_s"] - 0.10 <= scene_t <= last_w["offset_s"] + last_w["duration_s"] + 0.22:
            active_page = pg
            break

    f_sub = _font("extrabold", 68)
    draw = ImageDraw.Draw(canvas)
    bx0, by0, bx1, by1 = 44, 1255, 912, 1525

    line_h = 106
    total_h = len(active_page) * line_h
    start_y = by0 + ((by1 - by0) - total_h) // 2 + 4
    center_x = (bx0 + bx1) // 2
    gap = 20

    for li, line in enumerate(active_page):
        widths = [int(draw.textlength(w["text"], font=f_sub)) for w in line]
        total_w = sum(widths) + gap * (len(line) - 1)
        x = max(bx0 + 6, center_x - total_w // 2)
        y = start_y + li * line_h

        for w, tw in zip(line, widths):
            ws, we = w["offset_s"], w["offset_s"] + max(0.12, w["duration_s"])
            if ws - 0.04 <= scene_t <= we + 0.06:
                # High-contrast Neon Yellow active pop pill (instant mobile eye anchor!)
                draw.rounded_rectangle((x - 14, y - 6, x + tw + 14, y + 82), radius=18, fill=(250, 204, 21))
                draw.text((x, y), w["text"], font=f_sub, fill=(9, 14, 26))
            else:
                col = (255, 255, 255) if scene_t >= ws else (203, 213, 225)
                draw.text((x, y), w["text"], font=f_sub, fill=col, stroke_width=6, stroke_fill=(6, 9, 18))
            x += tw + gap


def _fit_giant_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_w: int,
    start_size: int = 132,
    min_size: int = 72,
    max_lines: int = 2,
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """Find the LARGEST ExtraBold font size that fits text cleanly into <= max_lines within max_w."""
    clean = " ".join(text.strip().split()).upper()
    if not clean:
        return _font("extrabold", min_size), []
    for sz in range(start_size, min_size - 1, -4):
        fnt = _font("extrabold", sz)
        lines = _wrap_text_lines(draw, clean, fnt, max_w=max_w, max_lines=max_lines)
        # Ensure no words were dropped and every line fits cleanly inside max_w
        if " ".join(lines).split() == clean.split() and all(draw.textlength(ln, font=fnt) <= max_w for ln in lines):
            return fnt, lines
    fnt = _font("extrabold", min_size)
    return fnt, _wrap_text_lines(draw, clean, fnt, max_w=max_w, max_lines=max_lines)


def _render_shock_thumbnail_frame(
    cover_art: Image.Image,
    script: dict[str, Any],
    domain: str,
    theme: dict[str, tuple[int, int, int]],
) -> Image.Image:
    """100% FRAMELESS FULL-BLEED CINEMA SHOCK THUMBNAIL (0.00s-0.40s, Frames 0..11 @30fps).
    ZERO boxes, ZERO borders, ZERO browser frames! Real topic-specific 9:16 photorealistic illustration
    edge-to-edge + giant raw 3D White/Yellow shock typography readable on tiny mobile Shorts shelves!"""
    # 1. FULL-BLEED 1080x1920 real AI illustration edge-to-edge (ZERO frames!)
    canvas = ImageOps.fit(cover_art, (W, H), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
    # Smooth invisible cinema top & bottom gradient vignette so raw giant text pops cleanly with ZERO hard seams
    vignette = _build_cinema_vignette_rgba(top_h=860, top_alpha=215, bot_start=1460, bot_alpha=225)
    canvas = Image.alpha_composite(canvas.convert("RGBA"), vignette).convert("RGB")
    draw = ImageDraw.Draw(canvas)

    # 2. FRAMELESS TOP SHOCK KICKER (Y=158) — Raw glowing crimson-red uppercase text (NEVER clip mid-word!)
    badge = (script.get("thumb_badge") or script.get("series_tag") or "99% CHƯA BIẾT").strip().upper()
    f_badge = _font("extrabold", 52)
    while draw.textlength(badge, font=f_badge) > W - 120 and f_badge.size > 34:
        f_badge = _font("extrabold", f_badge.size - 2)
    while draw.textlength(badge, font=f_badge) > W - 120 and " " in badge:
        badge = badge.rsplit(" ", 1)[0]
    bb_k = draw.textbbox((0, 0), badge, font=f_badge, stroke_width=9)
    kw = bb_k[2] - bb_k[0]
    kx = (W - kw) // 2
    ky = 158 - bb_k[1]
    draw.text((kx, ky + 6), badge, font=f_badge, fill=(4, 6, 12), stroke_width=10, stroke_fill=(4, 6, 12))
    draw.text((kx, ky), badge, font=f_badge, fill=(255, 72, 72), stroke_width=9, stroke_fill=(8, 10, 18))
    bar_y = 158 + (bb_k[3] - bb_k[1]) + 18
    draw.rectangle((W // 2 - 84, bar_y, W // 2 + 84, bar_y + 7), fill=(255, 72, 72))

    # 3. GIANT FRAMELESS 2-TONE SHOCK HEADLINE (Y=254..815, edge-to-edge 1004px — ZERO BOXES!)
    # Leaves the entire Center-to-Bottom Hero Illustration (Y=820..1580) 100% OPEN & UNOBSTRUCTED!
    line1_raw = (script.get("thumb_line1") or script.get("hook_before") or script.get("cover_headline") or "MẸO MÁY TÍNH").strip()
    line2_raw = (script.get("thumb_line2") or script.get("hook_after") or script.get("cover_sub") or "XEM NGAY 30 GIÂY!").strip()

    max_hw = W - 72
    f1, l1_list = _fit_giant_lines(draw, line1_raw, max_w=max_hw, start_size=152, min_size=82, max_lines=2)
    f2, l2_list = _fit_giant_lines(draw, line2_raw, max_w=max_hw, start_size=160, min_size=86, max_lines=2)
    if len(l1_list) + len(l2_list) > 3:
        f1, l1_list = _fit_giant_lines(draw, line1_raw, max_w=max_hw, start_size=122, min_size=72, max_lines=1)
        f2, l2_list = _fit_giant_lines(draw, line2_raw, max_w=max_hw, start_size=142, min_size=78, max_lines=2)

    items: list[tuple[str, ImageFont.FreeTypeFont, tuple[int, int, int]]] = []
    for ln in l1_list:
        items.append((ln, f1, (255, 255, 255)))
    for ln in l2_list:
        items.append((ln, f2, (250, 204, 21)))

    line_metrics: list[tuple[str, ImageFont.FreeTypeFont, tuple[int, int, int], int, int, int]] = []
    gap_y = 26
    for ln, fnt, col in items:
        bb = draw.textbbox((0, 0), ln, font=fnt, stroke_width=13)
        line_metrics.append((ln, fnt, col, bb[2] - bb[0], bb[3] - bb[1], bb[1]))

    band_top, band_bot = bar_y + 24, 835
    total_h = sum(m[4] for m in line_metrics) + gap_y * max(0, len(line_metrics) - 1)
    if total_h > (band_bot - band_top):
        gap_y = 14
        total_h = sum(m[4] for m in line_metrics) + gap_y * max(0, len(line_metrics) - 1)
    cur_y = band_top + max(0, ((band_bot - band_top) - total_h) // 2)

    for ln, fnt, col, lw_px, lh_px, y_off in line_metrics:
        tx = (W - lw_px) // 2
        ty = cur_y - y_off
        draw.text((tx, ty + 14), ln, font=fnt, fill=(4, 6, 12), stroke_width=15, stroke_fill=(4, 6, 12))
        draw.text((tx, ty), ln, font=fnt, fill=col, stroke_width=13, stroke_fill=(6, 9, 16))
        cur_y += lh_px + gap_y

    # 4. FRAMELESS FLOATING BOTTOM PAYOFF LINE (Y=1615..1695 — NO BOX, strictly above YouTube bottom bar!)
    scenes = script.get("scenes") or []
    st_val = next(((s.get("stat_value") or "").strip() for s in scenes if (s.get("stat_value") or "").strip()), "")
    sub_cand = (script.get("hook_after") or script.get("cover_sub") or "").strip()
    if sub_cand and sub_cand.upper() != line2_raw.upper() and len(sub_cand) <= 30:
        stamp = sub_cand.upper()
    elif st_val:
        stamp = f"XEM NGAY  •  {st_val.upper()}"
    else:
        stamp = "MIỄN PHÍ 100%  •  XEM NGAY"
    f_st = _font("extrabold", 48)
    while draw.textlength(stamp, font=f_st) > W - 108 and len(stamp) > 14:
        stamp = stamp.rsplit(" ", 1)[0]
    sb = draw.textbbox((0, 0), stamp, font=f_st, stroke_width=9)
    sx = (W - (sb[2] - sb[0])) // 2
    sy = 1626 - sb[1]
    draw.text((sx, sy + 7), stamp, font=f_st, fill=(4, 6, 12), stroke_width=10, stroke_fill=(4, 6, 12))
    draw.text((sx, sy), stamp, font=f_st, fill=(52, 211, 153), stroke_width=9, stroke_fill=(6, 9, 16))
    return canvas


def _render_cover_frame(
    base_bg: Image.Image,
    logo_rgba: Image.Image,
    hero_shot: Image.Image,
    script: dict[str, Any],
    domain: str,
    theme: dict[str, tuple[int, int, int]],
    zoom_prog: float = 0.0,
) -> Image.Image:
    img = base_bg.copy()
    _draw_top_bar(img, logo_rgba, script.get("pillar_label", "APP & EXTENSION"), theme)
    draw = ImageDraw.Draw(img)
    accent = theme["accent"]

    headline = (script.get("cover_headline") or script.get("item_title", "CÔNG CỤ HAY")).upper()
    sub = script.get("cover_sub") or script.get("item_title", "")

    f_size = 86
    while f_size > 48:
        if draw.textlength(headline, font=_font("extrabold", f_size)) <= 960:
            break
        f_size -= 6
    f_head = _font("extrabold", f_size)
    draw.text(((W - draw.textlength(headline, font=f_head)) / 2, 232), headline, font=f_head, fill=PALETTE["ink_dark"])
    draw.rounded_rectangle((W // 2 - 96, 354, W // 2 + 96, 363), radius=5, fill=accent)

    f_sub = _font("semibold", 34)
    if draw.textlength(sub, font=f_sub) > 940:
        f_sub = _font("semibold", 28)
    draw.text(((W - draw.textlength(sub, font=f_sub)) / 2, 388), sub, font=f_sub, fill=PALETTE["ink_muted"])

    fx, fy, fw, fh, bar_h = 64, 478, 952, 824, 56
    frame = Image.new("RGBA", (fw, fh), (255, 255, 255, 255))
    fd = ImageDraw.Draw(frame)
    fd.rectangle((0, 0, fw, bar_h), fill=(15, 23, 42, 255))
    for i, col in enumerate([(239, 68, 68), (245, 158, 11), (16, 185, 129)]):
        fd.ellipse((26 + i * 24 - 7, 21, 26 + i * 24 + 7, 35), fill=col)
    fd.text((120, 16), domain[:42], font=_font("mono", 20), fill=(203, 213, 225))
    frame.paste(_prepare_stage_shot(hero_shot, fw, fh - bar_h, zoom_prog, "ui_top"), (0, bar_h))
    mask = Image.new("L", (fw, fh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fw - 1, fh - 1), radius=30, fill=255)
    img.paste(frame, (fx, fy), mask)
    draw.rounded_rectangle((fx, fy, fx + fw - 1, fy + fh - 1), radius=30, outline=accent, width=4)

    raw_cta = (script.get("item_title") or "").split("—")[0].strip()
    if len(raw_cta) > 30:
        raw_cta = raw_cta[:30].rsplit(" ", 1)[0].strip()
    cta = raw_cta or CHANNEL_NAME
    f_cta = _font("bold", 32)
    cw = min(840, int(draw.textlength(cta, font=f_cta)) + 104)
    cx0 = (W - cw) // 2
    draw.rounded_rectangle((cx0, 1368, cx0 + cw, 1456), radius=24, fill=PALETTE["card_dark"])
    draw.ellipse((cx0 + 32, 1400, cx0 + 54, 1422), fill=accent)
    draw.text((cx0 + 72, 1392), cta, font=f_cta, fill=(255, 255, 255))
    return img


def _wrap_text_lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int, max_lines: int = 3) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if cur and draw.textlength(cand, font=font) > max_w:
            lines.append(cur)
            cur = w
            if len(lines) >= max_lines:
                break
        else:
            cur = cand
    if cur and len(lines) < max_lines:
        lines.append(cur)
    return lines


def _fit_16x9_left_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_w: int = 588,
    start_size: int = 128,
    min_size: int = 56,
    stroke_w: int = 10,
) -> tuple[ImageFont.FreeTypeFont, str]:
    """Measure exact textbbox INCLUDING stroke_width and scale down cleanly until it fits inside X in [72, 672].
    NEVER falls back to max_font!"""
    clean = " ".join(text.strip().split()).upper()
    if not clean:
        return _font("extrabold", min_size), ""
    for sz in range(start_size, min_size - 1, -4):
        fnt = _font("extrabold", sz)
        bb = draw.textbbox((0, 0), clean, font=fnt, stroke_width=stroke_w)
        if (bb[2] - bb[0]) <= max_w:
            return fnt, clean
    fnt = _font("extrabold", min_size)
    while len(clean) > 8:
        bb = draw.textbbox((0, 0), clean, font=fnt, stroke_width=stroke_w)
        if (bb[2] - bb[0]) <= max_w:
            break
        clean = clean.rsplit(" ", 1)[0] if " " in clean else clean[:-1]
    return fnt, clean


def _render_long_thumbnail_1280x720(
    cover_art: Image.Image,
    script: dict[str, Any],
    theme: dict[str, tuple[int, int, int]],
    logo_rgba: Image.Image,
    out_jpg: Path,
) -> Path:
    """100% FRAMELESS FULL-BLEED 1280x720 CINEMA THUMBNAIL (Strictly compliant with `youtube-channel-factory` skill!):
    - Full-bleed real 16:9 Cloudflare Lucid Origin artwork (hero on RIGHT, moody dark space on LEFT)
    - ZERO browser boxes, ZERO channel watermark, ZERO pill badges, ZERO tiny bottom chips!
    - 4-Layer Neon-3D Giant Typography locked strictly inside Left Safe Column X in [72, 672], Y in [88, 560]!"""
    tw, th = 1280, 720
    base = ImageOps.fit(cover_art, (tw, th), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5)).convert("RGBA")

    # Smooth invisible horizontal cinema dark vignette on left half (X=0..860) so giant text pops at 21:1 contrast
    x_fade = np.zeros((tw,), dtype=np.float32)
    solid_x = 420
    end_x = 880
    x_fade[:solid_x] = 212.0
    ramp = np.linspace(1.0, 0.0, end_x - solid_x, dtype=np.float32)
    x_fade[solid_x:end_x] = 212.0 * (ramp ** 1.55)
    ov_arr = np.zeros((th, tw, 4), dtype=np.uint8)
    ov_arr[:, :, 0] = 4
    ov_arr[:, :, 1] = 7
    ov_arr[:, :, 2] = 14
    ov_arr[:, :, 3] = np.clip(x_fade[None, :], 0, 255).astype(np.uint8)
    canvas = Image.alpha_composite(base, Image.fromarray(ov_arr, mode="RGBA"))

    # Resolve 2-3 ultra-punchy lines (<= 13 chars each) strictly from script fields
    kicker = (script.get("thumb_kicker") or "").strip().upper()[:18]
    l1 = (script.get("thumb_line1") or "").strip()
    l2 = (script.get("thumb_line2") or "").strip()
    l3 = (script.get("thumb_line3") or "").strip()
    if not l1 and not l2:
        raw_head = (script.get("thumb_headline") or script.get("video_title") or "CÔNG CỤ HAY").strip().upper()
        words = raw_head.split()[:6]
        if len(words) <= 2:
            l1, l2 = " ".join(words[:1]), " ".join(words[1:])
        elif len(words) <= 4:
            l1, l2 = " ".join(words[:2]), " ".join(words[2:])
        else:
            l1, l2, l3 = " ".join(words[:2]), " ".join(words[2:4]), " ".join(words[4:6])

    raw_lines: list[tuple[str, tuple[int, int, int]]] = []
    if l1:
        raw_lines.append((l1, (255, 255, 255)))       # Pure White
    if l2:
        raw_lines.append((l2, (255, 242, 0)))         # Blazing OLED Neon Yellow
    if l3:
        raw_lines.append((l3, (255, 84, 56)))         # Bright Red-Orange Shock Accent

    dummy_d = ImageDraw.Draw(canvas)
    max_col_w = 592  # Locked strictly inside X in [72, 664] (<= 672 including 3D shadow!)
    stroke_w = 10
    fitted: list[tuple[str, ImageFont.FreeTypeFont, tuple[int, int, int], int, int]] = []
    base_start = 128 if len(raw_lines) <= 2 else 112
    for idx_l, (txt, col) in enumerate(raw_lines):
        fnt, clean_t = _fit_16x9_left_line(dummy_d, txt, max_w=max_col_w, start_size=base_start + (8 if idx_l == 1 else 0), min_size=58, stroke_w=stroke_w)
        if clean_t:
            bb = dummy_d.textbbox((0, 0), clean_t, font=fnt, stroke_width=stroke_w)
            fitted.append((clean_t, fnt, col, bb[3] - bb[1], bb[1]))

    # Keep line size ratio harmonious (<= 1.48x per skill rule)
    if len(fitted) >= 2:
        min_sz = min(f[1].size for f in fitted)
        cap_sz = int(min_sz * 1.45)
        re_fitted = []
        for clean_t, fnt, col, _, _ in fitted:
            if fnt.size > cap_sz:
                fnt = _font("extrabold", cap_sz)
            bb = dummy_d.textbbox((0, 0), clean_t, font=fnt, stroke_width=stroke_w)
            re_fitted.append((clean_t, fnt, col, bb[3] - bb[1], bb[1]))
        fitted = re_fitted

    # Vertical positioning inside safe editorial zone Y = 88..610
    line_gap = 24
    kicker_h = 58 if kicker else 0
    total_h = kicker_h + sum(m[3] for m in fitted) + line_gap * max(0, len(fitted) - 1)
    start_y = max(86, min(145, (th - total_h) // 2))
    cur_y = start_y

    # Layer 1 (Black diffuse halo) + Layer 2 (Colored neon bloom)
    halo_layer = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    bloom_layer = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo_layer)
    bd = ImageDraw.Draw(bloom_layer)

    text_draw_plan: list[tuple[int, int, str, ImageFont.FreeTypeFont, tuple[int, int, int]]] = []
    if kicker:
        fk = _font("extrabold", 34)
        kbb = dummy_d.textbbox((0, 0), kicker, font=fk, stroke_width=6)
        ky = cur_y - kbb[1]
        hd.text((72, ky), kicker, font=fk, fill=(0, 0, 0, 235), stroke_width=14, stroke_fill=(0, 0, 0, 235))
        bd.text((72, ky), kicker, font=fk, fill=(255, 84, 56, 130), stroke_width=8, stroke_fill=(255, 84, 56, 130))
        cur_y += (kbb[3] - kbb[1]) + 28

    for clean_t, fnt, col, lh_px, y_off in fitted:
        ty = cur_y - y_off
        hd.text((72, ty), clean_t, font=fnt, fill=(0, 0, 0, 240), stroke_width=22, stroke_fill=(0, 0, 0, 240))
        bd.text((72, ty), clean_t, font=fnt, fill=(*col, 115), stroke_width=12, stroke_fill=(*col, 115))
        text_draw_plan.append((72, ty, clean_t, fnt, col))
        cur_y += lh_px + line_gap

    halo_layer = halo_layer.filter(ImageFilter.GaussianBlur(18))
    bloom_layer = bloom_layer.filter(ImageFilter.GaussianBlur(12))
    canvas = Image.alpha_composite(canvas, halo_layer)
    canvas = Image.alpha_composite(canvas, bloom_layer)
    img = canvas.convert("RGB")
    draw = ImageDraw.Draw(img)

    # Layer 3 (Hard 3D black extrusion) + Layer 4 (Crisp neon-white/yellow stroke typography)
    if kicker:
        fk = _font("extrabold", 34)
        kbb = draw.textbbox((0, 0), kicker, font=fk, stroke_width=6)
        ky = start_y - kbb[1]
        draw.text((72 + 4, ky + 5), kicker, font=fk, fill=(4, 6, 12), stroke_width=7, stroke_fill=(4, 6, 12))
        draw.text((72, ky), kicker, font=fk, fill=(255, 84, 56), stroke_width=6, stroke_fill=(8, 10, 18))
        bar_y = start_y + (kbb[3] - kbb[1]) + 10
        draw.rectangle((72, bar_y, 206, bar_y + 6), fill=(255, 84, 56))

    for tx, ty, clean_t, fnt, col in text_draw_plan:
        for step in (11, 7, 4):
            draw.text((tx + step // 2, ty + step), clean_t, font=fnt, fill=(4, 6, 12), stroke_width=stroke_w + 2, stroke_fill=(4, 6, 12))
        draw.text((tx, ty), clean_t, font=fnt, fill=col, stroke_width=stroke_w, stroke_fill=(6, 9, 16))

    img.save(out_jpg, format="JPEG", quality=94)
    return out_jpg


@lru_cache(maxsize=4)
def _build_long_vignette_rgba(lw: int = 1920, lh: int = 1080) -> Image.Image:
    """Smooth top & bottom dark cinema fade for full-bleed 1920x1080 documentary frames (ZERO boxes!)."""
    alpha_1d = np.zeros((lh,), dtype=np.float32)
    top_h = 210
    t = np.linspace(0.0, 1.0, top_h, dtype=np.float32)
    alpha_1d[:top_h] = 195.0 * ((1.0 - t) ** 1.6)
    bot_s = 790
    b = np.linspace(0.0, 1.0, lh - bot_s, dtype=np.float32)
    alpha_1d[bot_s:] = np.maximum(alpha_1d[bot_s:], 238.0 * (b ** 1.25))
    arr = np.zeros((lh, lw, 4), dtype=np.uint8)
    arr[:, :, 0] = 6
    arr[:, :, 1] = 10
    arr[:, :, 2] = 18
    arr[:, :, 3] = np.clip(alpha_1d[:, None], 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


def _render_long_chapter_card(
    bg_art: Image.Image,
    chapter_num: int,
    chapter_title: str,
    key_point: str,
    total_chapters: int,
) -> Image.Image:
    """Netflix/Veritasium-style 1.35s Cinema Chapter Title Card (Pattern Interrupt every 40-55s!)."""
    lw, lh = 1920, 1080
    bg = ImageOps.fit(bg_art, (lw, lh), method=Image.Resampling.BILINEAR, centering=(0.5, 0.5)).filter(ImageFilter.GaussianBlur(14))
    canvas = Image.blend(bg, Image.new("RGB", (lw, lh), (7, 10, 18)), 0.72)
    draw = ImageDraw.Draw(canvas)

    # Top chapter tag + GIANT neon yellow number
    num_s = f"PHẦN {chapter_num:02d} / {total_chapters:02d}"
    f_num = _font("extrabold", 42)
    nw = int(draw.textlength(num_s, font=f_num))
    draw.text(((lw - nw) // 2, 260), num_s, font=f_num, fill=(250, 204, 21), stroke_width=6, stroke_fill=(6, 9, 16))
    draw.rectangle((lw // 2 - 90, 326, lw // 2 + 90, 333), fill=(250, 204, 21))

    # Clean chapter title (1-2 giant bold white lines)
    clean_ct = re.sub(r"^(?:Phần|Bước)\s*\d+\s*[:.-]\s*", "", chapter_title.strip(), flags=re.I) or chapter_title.strip()
    f_ct = _font("extrabold", 76)
    ct_lines = _wrap_text_lines(draw, clean_ct.upper(), f_ct, max_w=1560, max_lines=2)
    if any(draw.textlength(ln, font=f_ct) > 1560 for ln in ct_lines):
        f_ct = _font("extrabold", 62)
        ct_lines = _wrap_text_lines(draw, clean_ct.upper(), f_ct, max_w=1560, max_lines=2)
    cy = 382 if len(ct_lines) == 2 else 425
    for ln in ct_lines:
        tw_ln = int(draw.textlength(ln, font=f_ct))
        draw.text(((lw - tw_ln) // 2, cy + 8), ln, font=f_ct, fill=(4, 6, 12), stroke_width=10, stroke_fill=(4, 6, 12))
        draw.text(((lw - tw_ln) // 2, cy), ln, font=f_ct, fill=(255, 255, 255), stroke_width=8, stroke_fill=(6, 9, 16))
        cy += 98

    # Crisp takeaway line below
    if key_point:
        f_kp = _font("semibold", 36)
        kp_lines = _wrap_text_lines(draw, key_point.strip(), f_kp, max_w=1380, max_lines=2)
        ky = cy + 28
        for ln in kp_lines:
            kw = int(draw.textlength(ln, font=f_kp))
            draw.text(((lw - kw) // 2, ky), ln, font=f_kp, fill=(203, 213, 225), stroke_width=5, stroke_fill=(6, 9, 16))
            ky += 50
    return canvas


def _render_long_video_16x9(job_dir: Path, script: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    """V5 100% FRAMELESS FULL-BLEED 1920x1080 24fps DARK CINEMA DOCUMENTARY RENDERER.
    ZERO white sidebar, ZERO fake macOS browser bar, ZERO white-boxed subtitles!
    Features full-screen 16:9 AI illustrations + live 1080p web demos + Chapter Title Cards + floating shortcut callouts."""
    lw, lh, lfps = 1920, 1080, 24
    timeline = manifest["timeline"]
    total_dur_s = float(manifest["total_dur_s"])
    master_wav = Path(manifest["master_wav"])
    shots = [Image.open(p).convert("RGB") for p in manifest["shot_paths"]]
    thumb_art_p = manifest.get("thumb_art_path") or ""
    cover_art = Image.open(thumb_art_p).convert("RGB") if (thumb_art_p and Path(thumb_art_p).exists()) else shots[0]
    chapters = script.get("tools") or []
    num_chapters = max(1, min(4, len(chapters)))
    theme = _pick_theme(script["job_id"])
    accent = theme["accent"]

    logo_rgba = _load_mini_logo(40)
    thumb_jpg = _render_long_thumbnail_1280x720(cover_art, script, theme, logo_rgba, job_dir / "thumbnail_1280x720.jpg")
    vignette = _build_long_vignette_rgba(lw, lh)

    # Pre-chunk cinema karaoke captions & pre-render 1.35s Chapter Title Cards ONCE
    f_sub = _font("extrabold", 46)
    scene_pages: list[list[list[list[dict[str, Any]]]]] = []
    chapter_cards: dict[int, Image.Image] = {}
    for sc_idx, entry in enumerate(timeline):
        meta = entry["meta"]
        scene_pages.append(_chunk_balanced_karaoke_pages(entry["words"], f_sub, max_w=1660, max_words_per_line=9))
        if meta.get("role") == "tool_intro":
            ti = max(0, min(num_chapters - 1, int(meta.get("tool_index", 0))))
            ch_title = meta.get("chapter_title") or (chapters[ti]["name"] if ti < len(chapters) else f"Phần {ti + 1}")
            chapter_cards[sc_idx] = _render_long_chapter_card(
                shots[sc_idx % len(shots)], ti + 1, ch_title, meta.get("key_point", ""), num_chapters
            )

    out_mp4 = job_dir / f"{script['job_id']}.mp4"
    total_frames = int(math.ceil(total_dur_s * lfps))
    xfade_s = 0.28
    card_dur_s = 1.35

    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{lw}x{lh}", "-r", str(lfps), "-i", "-",
        "-i", str(master_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-map_metadata", "-1", "-fflags", "+bitexact",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-r", str(lfps), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest",
        str(out_mp4),
    ]

    scene_live_videos = manifest.get("scene_live_videos") or []
    live_readers: dict[str, FFmpegFrameReader] = {}
    for vp in set(v for v in scene_live_videos if v and Path(v).exists()):
        live_readers[vp] = FFmpegFrameReader(vp, lw, lh)

    prev_stage_views: dict[int, Image.Image] = {}
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for fidx in range(total_frames):
            t_s = fidx / lfps
            active_idx = len(timeline) - 1
            for idx, entry in enumerate(timeline):
                if entry["start_s"] <= t_s < entry["end_s"]:
                    active_idx = idx
                    break

            entry = timeline[active_idx]
            meta = entry["meta"]
            role = meta.get("role", "")
            ti = max(0, min(num_chapters - 1, int(meta.get("tool_index", 0))))
            scene_t = max(0.0, t_s - entry["start_s"])
            sc_prog = min(1.0, max(0.0, scene_t / max(0.01, entry["dur_s"])))

            # Full-bleed 1920x1080 live Chromium walkthrough OR dynamic Ken Burns cinema art
            live_vp = scene_live_videos[active_idx] if active_idx < len(scene_live_videos) else ""
            live_frame = live_readers[live_vp].next_frame() if live_vp in live_readers else None
            if live_frame is not None:
                cur_view = live_frame
            else:
                foc = ["ui_center", "ui_zoom", "ui_top"][active_idx % 3]
                cur_view = _prepare_stage_shot(shots[active_idx % len(shots)], lw, lh, sc_prog, foc)

            if active_idx > 0 and scene_t < xfade_s and (active_idx - 1) in prev_stage_views:
                alpha = ease_out_cubic(scene_t / xfade_s)
                stage_rgb = Image.blend(prev_stage_views[active_idx - 1], cur_view, alpha)
            else:
                stage_rgb = cur_view
            prev_stage_views[active_idx] = cur_view

            # Pattern Interrupt: 1.35s Chapter Title Card smoothly dissolving into the full-screen scene!
            if active_idx in chapter_cards and scene_t < (card_dur_s + 0.25):
                cc = chapter_cards[active_idx]
                if scene_t <= card_dur_s:
                    frame = cc.copy()
                else:
                    blend_a = ease_out_cubic((scene_t - card_dur_s) / 0.25)
                    comp_bg = Image.alpha_composite(stage_rgb.convert("RGBA"), vignette).convert("RGB")
                    frame = Image.blend(cc, comp_bg, blend_a)
            else:
                frame = Image.alpha_composite(stage_rgb.convert("RGBA"), vignette).convert("RGB")

            draw = ImageDraw.Draw(frame)

            # Minimal Frameless Top HUD (skipped during pure Chapter Card so card stays ultra-clean)
            if not (active_idx in chapter_cards and scene_t <= card_dur_s):
                # Top-left floating chapter indicator (NO box!)
                ch_raw = (meta.get("chapter_title") or (chapters[ti]["name"] if ti < len(chapters) else "")).strip()
                ch_clean = re.sub(r"^(?:Phần|Bước)\s*\d+\s*[:.-]\s*", "", ch_raw, flags=re.I) or ch_raw
                top_lbl = f"0{ti + 1}  ·  {ch_clean.upper()[:46]}" if role in ("tool_intro", "tool_demo") else (meta.get("badge_text") or script.get("pillar_label", "")).upper()[:38]
                if top_lbl:
                    draw.text((54, 34), top_lbl, font=_font("extrabold", 26), fill=(250, 204, 21), stroke_width=5, stroke_fill=(6, 9, 16))

                # Top-right minimal brand + 4-chapter progress dashes
                brand_txt = "@AppExtensionLab"
                f_br = _font("bold", 22)
                bw_txt = int(draw.textlength(brand_txt, font=f_br))
                draw.text((lw - 54 - bw_txt, 34), brand_txt, font=f_br, fill=(203, 213, 225), stroke_width=4, stroke_fill=(6, 9, 16))
                seg_w, seg_gap = 42, 8
                tot_seg = num_chapters * seg_w + (num_chapters - 1) * seg_gap
                sx_seg = lw - 54 - tot_seg
                for ci in range(num_chapters):
                    is_done = (role == "outro") or (role in ("tool_intro", "tool_demo") and ci < ti)
                    is_now = (role in ("tool_intro", "tool_demo") and ci == ti)
                    col_seg = (250, 204, 21) if is_now else ((16, 185, 129) if is_done else (71, 85, 105))
                    draw.rounded_rectangle((sx_seg + ci * (seg_w + seg_gap), 72, sx_seg + ci * (seg_w + seg_gap) + seg_w, 79), radius=3, fill=col_seg)

                # Floating Actionable Shortcut / Command / Stat Callout (when scene has concrete command/stat!)
                sv = (meta.get("stat_value") or "").replace("→", ">").replace("➜", ">").strip()[:28]
                sl = (meta.get("stat_label") or "").replace("→", ">").strip()[:28]
                if sv and scene_t >= 0.35:
                    anim = ease_out_back(min(1.0, (scene_t - 0.35) / 0.30))
                    cx0 = 54 - int((1.0 - anim) * 40)
                    cy0 = 104
                    f_sv = _font("extrabold", 38)
                    f_sl = _font("semibold", 22)
                    sv_w = int(draw.textlength(sv, font=f_sv))
                    sl_w = int(draw.textlength(sl, font=f_sl)) if sl else 0
                    box_w = min(780, max(sv_w, sl_w) + 64)
                    box_h = 98 if sl else 68
                    ov_c = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
                    od = ImageDraw.Draw(ov_c)
                    od.rounded_rectangle((cx0, cy0, cx0 + box_w, cy0 + box_h), radius=16, fill=(10, 15, 28, 215), outline=(71, 85, 105, 160), width=2)
                    od.rounded_rectangle((cx0, cy0, cx0 + 10, cy0 + box_h), radius=5, fill=(250, 204, 21, 255))
                    frame = Image.alpha_composite(frame.convert("RGBA"), ov_c).convert("RGB")
                    draw = ImageDraw.Draw(frame)
                    draw.text((cx0 + 28, cy0 + 12), sv, font=f_sv, fill=(250, 204, 21))
                    if sl:
                        draw.text((cx0 + 28, cy0 + 60), sl, font=f_sl, fill=(226, 232, 240))

            # Frameless 46px Bold White + Neon Yellow Active-Pop Cinema Subtitles (Y=918..1040, ZERO white box!)
            pages = scene_pages[active_idx]
            if pages:
                active_page = pages[0]
                for pg in pages:
                    fw_w, lw_w = pg[0][0], pg[-1][-1]
                    if scene_t >= fw_w["offset_s"] - 0.12:
                        active_page = pg
                    if fw_w["offset_s"] - 0.12 <= scene_t <= lw_w["offset_s"] + lw_w["duration_s"] + 0.25:
                        active_page = pg
                        break
                line_h = 62
                start_y = 924 + (116 - len(active_page) * line_h) // 2
                gap = 15
                for li, line in enumerate(active_page):
                    widths = [int(draw.textlength(w["text"], font=f_sub)) for w in line]
                    total_w = sum(widths) + gap * (len(line) - 1)
                    x = (lw - total_w) // 2
                    cy = start_y + li * line_h
                    for w, tw_w in zip(line, widths):
                        ws, we = w["offset_s"], w["offset_s"] + max(0.12, w["duration_s"])
                        if ws - 0.04 <= scene_t <= we + 0.06:
                            draw.text((x, cy), w["text"], font=f_sub, fill=(250, 204, 21), stroke_width=7, stroke_fill=(6, 9, 16))
                        else:
                            col = (255, 255, 255) if scene_t >= ws else (203, 213, 225)
                            draw.text((x, cy), w["text"], font=f_sub, fill=col, stroke_width=6, stroke_fill=(6, 9, 16))
                        x += tw_w + gap

            # Sleek thin bottom progress bar
            draw.rectangle((0, lh - 6, lw, lh), fill=(30, 41, 59))
            draw.rectangle((0, lh - 6, max(8, int(lw * min(1.0, t_s / max(0.1, total_dur_s)))), lh), fill=(250, 204, 21))

            proc.stdin.write(frame.tobytes())
    finally:
        for rdr in live_readers.values():
            rdr.close()
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg 16:9 render failed (code {ret})")

    size_mb = round(out_mp4.stat().st_size / (1024 * 1024), 2)
    upsert_video_record({"job_id": script["job_id"], "mp4_path": str(out_mp4), "thumb_path": str(thumb_jpg), "status": "rendered"})
    export_git_registries()
    return {
        "stage": "04_render_video",
        "format": "long",
        "job_id": script["job_id"],
        "mp4_path": str(out_mp4),
        "thumb_path": str(thumb_jpg),
        "size_mb": size_mb,
        "duration_s": total_dur_s,
    }


def run_stage_4(job_dir: Path) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    manifest = json.loads((job_dir / "media_manifest.json").read_text(encoding="utf-8"))
    if script.get("format") == "long":
        return _render_long_video_16x9(job_dir, script, manifest)

    timeline = manifest["timeline"]
    total_dur_s = float(manifest["total_dur_s"])
    cover_dur_s = float(manifest.get("cover_dur_s", 0.40))
    master_wav = Path(manifest["master_wav"])
    domain = manifest["domain"]
    shots = [Image.open(p).convert("RGB") for p in manifest["shot_paths"]]
    thumb_art_p = manifest.get("thumb_art_path") or ""
    cover_art = Image.open(thumb_art_p).convert("RGB") if (thumb_art_p and Path(thumb_art_p).exists()) else shots[0]
    is_fullbleed_art = bool(manifest.get("is_fullbleed_art", False))
    theme = _pick_theme(script["job_id"])
    accent = theme["accent"]

    base_bg = _build_base_canvas(theme)
    logo_rgba = _load_mini_logo(44)
    top_pill = script.get("series_tag") or script.get("pillar_label", "APP & EXTENSION")
    _draw_top_bar(base_bg, logo_rgba, top_pill, theme)
    cached_shadow = _build_stage_shadow(W, 1040)
    cached_mask = _build_edge_feather_mask(W, 1040, fade_px=44)
    scene_vignette = _build_cinema_vignette_rgba(top_h=280, top_alpha=135, bot_start=1160, bot_alpha=225)

    live_video_path = manifest.get("live_video_path") or ""
    live_reader = FFmpegFrameReader(live_video_path, W, 1040) if (live_video_path and Path(live_video_path).exists()) else None
    # V6 ZERO-STALL HOOK: NEVER block the first 2.5s behind a dark static text wall!
    # Jump straight into bright moving visual at 0.17s with a crisp floating top hook banner on Scene 1!
    hook_top_headline = (script.get("hook_headline") or script.get("cover_headline") or "").strip().upper()[:28]

    f_sub = _font("extrabold", 68)
    scene_pages = [_chunk_balanced_karaoke_pages(entry["words"], f_sub, max_w=830, max_words_per_line=3) for entry in timeline]
    # ALWAYS render 100% FRAMELESS FULL-BLEED Shock Cover Thumbnail at Frame 0..11 (0.00s-0.40s)!
    shock_cover_img = _render_shock_thumbnail_frame(cover_art, script, domain, theme)
    cover_png = job_dir / "cover_preview.png"
    shock_cover_img.save(cover_png)
    shock_cover_bytes = shock_cover_img.tobytes()

    out_mp4 = job_dir / f"{script['job_id']}.mp4"
    total_frames = int(math.ceil(total_dur_s * FPS))
    cover_frames = max(1, int(round(cover_dur_s * FPS)))
    xfade_s = 0.22

    # Clean container metadata (-map_metadata -1 -fflags +bitexact) removes synthetic Lavf encoder signatures
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", str(master_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-map_metadata", "-1", "-fflags", "+bitexact",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest",
        str(out_mp4),
    ]

    prev_stage_views: dict[int, Image.Image] = {}
    last_full_hook_frame: Image.Image | None = None

    def _render_scene_frame(sc_idx: int, sc_t: float, prev_view: Image.Image | None = None, alpha: float = 1.0, prog_frac: float = 0.0) -> tuple[Image.Image, Image.Image | None]:
        ent = timeline[sc_idx]
        sc_prog = min(1.0, max(0.0, sc_t / max(0.01, ent["dur_s"])))
        meta = ent["meta"]

        s_img = shots[sc_idx % len(shots)]
        # Keep crisp Action Proof step cards gently framed without cropping out text; use punchy Ken Burns on photos!
        is_step_card = (sc_idx in (2, 3)) and (s_img.size == (W, H))
        foc = meta.get("visual_focus") or (["ui_center", "ui_zoom", "ui_top", "ui_center", "ui_zoom", "ui_top"][sc_idx % 6])

        if is_fullbleed_art:
            if is_step_card:
                # Subtle crisp 1.00 -> 1.035 motion zoom on step-proof graphics so text stays 100% inside safe area
                z_s = 1.0 + 0.035 * ease_out_cubic(sc_prog)
                cw = int(W / z_s)
                ch = int(H / z_s)
                x0 = (W - cw) // 2
                y0 = (H - ch) // 2
                cur_view = s_img.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.Resampling.BILINEAR)
            else:
                cur_view = _prepare_stage_shot(s_img, W, H, sc_prog, foc)
            if prev_view is not None and prev_view.size == (W, H) and 0.0 <= alpha < 1.0:
                stage_rgb = Image.blend(prev_view, cur_view, alpha)
            else:
                stage_rgb = cur_view
            fr = Image.alpha_composite(stage_rgb.convert("RGBA"), scene_vignette).convert("RGB")
            _draw_top_bar(fr, logo_rgba, top_pill, theme)
        else:
            fr = base_bg.copy()
            override_v: Image.Image | None = None
            is_live_playing = False
            if live_reader is not None:
                lv = live_reader.next_frame()
                if lv is not None:
                    override_v = lv
                    is_live_playing = True

            cur_view = _draw_browser_stage(
                fr, s_img, domain, sc_prog, foc, cached_shadow, cached_mask,
                prev_view=prev_view if (prev_view is not None and prev_view.size == (W, 1040)) else None,
                xfade_alpha=alpha, override_view=override_v,
            )
            if script.get("item_url") and not is_live_playing:
                _draw_desktop_cursor(fr, 0, 210, W, 1040, sc_idx, sc_prog, accent)

        # Scene 1 Instant Hook Top Anchor (floating crisp yellow headline — ZERO dark wall hiding the visual!)
        if sc_idx == 0 and hook_top_headline:
            d_hk = ImageDraw.Draw(fr)
            f_hk, hk_lines = _fit_giant_lines(d_hk, hook_top_headline, max_w=W - 104, start_size=74, min_size=52, max_lines=2)
            hy = 248 + int((1.0 - ease_out_back(min(1.0, sc_t / 0.24))) * 18)
            for hln in hk_lines:
                bb = d_hk.textbbox((0, 0), hln, font=f_hk, stroke_width=9)
                hx = (W - (bb[2] - bb[0])) // 2
                d_hk.text((hx, hy - bb[1] + 7), hln, font=f_hk, fill=(4, 6, 12), stroke_width=10, stroke_fill=(4, 6, 12))
                d_hk.text((hx, hy - bb[1]), hln, font=f_hk, fill=(250, 204, 21), stroke_width=9, stroke_fill=(6, 9, 16))
                hy += (bb[3] - bb[1]) + 16
        else:
            _draw_callout_row(fr, meta, sc_t, theme)

        _draw_karaoke_subtitles(fr, scene_pages[sc_idx], sc_t, theme)

        # Thin minimal progress line
        draw = ImageDraw.Draw(fr)
        draw.rectangle((48, 1566, 916, 1572), fill=(51, 65, 85))
        fw_bar = max(14, int(868 * min(1.0, prog_frac)))
        draw.rectangle((48, 1566, 48 + fw_bar, 1572), fill=(250, 204, 21))

        return fr, cur_view

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for fidx in range(total_frames):
            t_s = fidx / FPS
            if fidx < cover_frames:
                proc.stdin.write(shock_cover_bytes)
                continue

            active_idx = len(timeline) - 1
            for idx, entry in enumerate(timeline):
                if entry["start_s"] <= t_s < entry["end_s"]:
                    active_idx = idx
                    break

            entry = timeline[active_idx]
            scene_t = max(0.0, t_s - entry["start_s"])

            # Smooth 0.22s dissolve ONLY on the Browser Stage (keeps subtitles & top pill 100% razor-sharp!)
            pv = None
            alpha = 1.0
            if active_idx > 0 and scene_t < xfade_s and (active_idx - 1) in prev_stage_views and prev_stage_views[active_idx - 1] is not None:
                pv = prev_stage_views[active_idx - 1]
                alpha = ease_out_cubic(scene_t / xfade_s)

            frame, cur_view = _render_scene_frame(active_idx, scene_t, prev_view=pv, alpha=alpha, prog_frac=t_s / max(0.1, total_dur_s))
            if cur_view is not None:
                prev_stage_views[active_idx] = cur_view

            proc.stdin.write(frame.tobytes())
    finally:
        if live_reader is not None:
            live_reader.close()
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg render failed (code {ret})")

    size_mb = round(out_mp4.stat().st_size / (1024 * 1024), 2)
    upsert_video_record({"job_id": script["job_id"], "mp4_path": str(out_mp4), "thumb_path": str(cover_png), "status": "rendered"})
    if script.get("item_id"):
        mark_item_status(int(script["item_id"]), "rendered")
    export_git_registries()

    return {
        "stage": "04_render_video",
        "job_id": script["job_id"],
        "mp4_path": str(out_mp4),
        "size_mb": size_mb,
        "duration_s": total_dur_s,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 4: Render Minimal Clean Pro MP4 video")
    parser.add_argument("--job-dir", type=str, required=True)
    args = parser.parse_args()
    res = run_stage_4(Path(args.job_dir))
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
