"""Stage 4 — Fast Cross-Platform Minimal Clean Pro Video Renderer (Zero-Orphan Balanced Karaoke).

Standalone CLI:
    python -m pipeline.04_render_video --job-dir jobs/<job_id>

Inputs:  `jobs/<job_id>/script.json` + `jobs/<job_id>/media_manifest.json`
Outputs: `jobs/<job_id>/<job_id>.mp4` (1080x1920 30fps CFR yuv420p +faststart AAC 192k)
"""
from __future__ import annotations

import argparse
import json
import math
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


def _render_fullbleed_hook_frame(
    hero_shot: Image.Image,
    script: dict[str, Any],
    scene_t: float,
    theme: dict[str, tuple[int, int, int]],
    pages: list[list[list[dict[str, Any]]]],
    progress_frac: float = 0.0,
) -> Image.Image:
    """FULL-BLEED 1080x1920 Dark Cinema Impact Hook (0.0s -> 2.3s).
    Zero browser chrome, zero duplicate boxes — massive 76-82px mobile-first contrast typography!"""
    before_txt = (script.get("hook_before") or script.get("cover_headline") or "LÀM THỦ CÔNG MẤT GIỜ").strip()
    after_txt = (script.get("hook_after") or script.get("cover_sub") or "XONG TRONG 1 CLICK").strip()

    # Deep obsidian backdrop with subtle blurred real-UI texture so tech authenticity stays palpable
    bg = ImageOps.fit(hero_shot, (W, H), method=Image.Resampling.BILINEAR, centering=(0.5, 0.2))
    bg = bg.filter(ImageFilter.GaussianBlur(18))
    dark_ov = Image.new("RGB", (W, H), (9, 14, 26))
    canvas = Image.blend(bg, dark_ov, 0.88)
    draw = ImageDraw.Draw(canvas)
    accent = theme["accent"]

    # Top Series / Alert Pill cleanly below Shorts top danger zone (Y=180..244)
    series_lbl = (script.get("series_tag") or script.get("pillar_label") or "MẸO HAY").upper()[:24]
    f_tag = _font("extrabold", 30)
    tw = int(draw.textlength(series_lbl, font=f_tag)) + 64
    tx0 = (W - tw) // 2
    draw.rounded_rectangle((tx0, 180, tx0 + tw, 244), radius=32, fill=accent, outline=(255, 255, 255), width=2)
    draw.text((tx0 + 32, 193), series_lbl, font=f_tag, fill=(255, 255, 255))

    # GIANT BEFORE / PAIN CARD (Y=292..670, X=52..1028) — INSTANTLY VISIBLE AT t=0.0s!
    a_bef = ease_out_cubic(min(1.0, (scene_t + 0.08) / 0.24))
    by0 = 292 + int((1.0 - a_bef) * 22)
    bx0, bx1, bh = 52, W - 52, 370
    draw.rounded_rectangle((bx0, by0, bx1, by0 + bh), radius=34, fill=(45, 16, 26), outline=(239, 68, 68), width=5)
    draw.rounded_rectangle((bx0 + 34, by0 + 32, bx0 + 278, by0 + 90), radius=16, fill=(220, 38, 38))
    ix, iy = bx0 + 58, by0 + 49
    draw.line((ix, iy, ix + 22, iy + 22), fill=(255, 255, 255), width=5)
    draw.line((ix + 22, iy, ix, iy + 22), fill=(255, 255, 255), width=5)
    draw.text((bx0 + 96, by0 + 42), "CÁCH CŨ", font=_font("extrabold", 28), fill=(255, 255, 255))

    f_bef = _font("extrabold", 76)
    b_lines = _wrap_text_lines(draw, before_txt, f_bef, max_w=(bx1 - bx0 - 72), max_lines=2)
    if any(draw.textlength(ln, font=f_bef) > (bx1 - bx0 - 72) for ln in b_lines):
        f_bef = _font("extrabold", 64)
        b_lines = _wrap_text_lines(draw, before_txt, f_bef, max_w=(bx1 - bx0 - 72), max_lines=2)
    b_start_y = by0 + (152 if len(b_lines) == 1 else 118)
    for li, ln in enumerate(b_lines):
        draw.text((bx0 + 36, b_start_y + li * 96), ln, font=f_bef, fill=(255, 241, 242), stroke_width=3, stroke_fill=(24, 8, 14))

    # GLOWING DOWN ARROW (Y=686..776) — visible immediately on frame 1 with punch-in!
    a_arr = ease_out_back(min(1.0, (scene_t + 0.06) / 0.30))
    ay = int(686 + (1.0 - a_arr) * 16)
    cx = W // 2
    draw.ellipse((cx - 46, ay, cx + 46, ay + 92), fill=(250, 204, 21), outline=(255, 255, 255), width=4)
    draw.polygon([(cx - 20, ay + 34), (cx + 20, ay + 34), (cx, ay + 66)], fill=(9, 14, 26))

    # GIANT AFTER / PAYOFF CARD (Y=804..1190, X=52..1028) — ELECTRIC NEON YELLOW ON EMERALD!
    a_aft = ease_out_back(min(1.0, (scene_t + 0.04) / 0.36))
    y_after = 804 + int((1.0 - a_aft) * 32)
    draw.rounded_rectangle((bx0, y_after, bx1, y_after + 382), radius=34, fill=(6, 48, 36), outline=(16, 185, 129), width=6)
    draw.rounded_rectangle((bx0 + 34, y_after + 32, bx0 + 328, y_after + 90), radius=16, fill=(16, 185, 129))
    cx0, cy0 = bx0 + 56, y_after + 62
    draw.line((cx0, cy0, cx0 + 9, cy0 + 10, cx0 + 26, cy0 - 10), fill=(9, 14, 26), width=5)
    draw.text((bx0 + 98, y_after + 42), "CHỈ 1 CLICK", font=_font("extrabold", 28), fill=(9, 14, 26))

    f_aft = _font("extrabold", 80)
    a_lines = _wrap_text_lines(draw, after_txt, f_aft, max_w=(bx1 - bx0 - 72), max_lines=2)
    if any(draw.textlength(ln, font=f_aft) > (bx1 - bx0 - 72) for ln in a_lines):
        f_aft = _font("extrabold", 66)
        a_lines = _wrap_text_lines(draw, after_txt, f_aft, max_w=(bx1 - bx0 - 72), max_lines=2)
    a_start_y = y_after + (156 if len(a_lines) == 1 else 120)
    for li, ln in enumerate(a_lines):
        draw.text((bx0 + 36, a_start_y + li * 98), ln, font=f_aft, fill=(250, 204, 21), stroke_width=4, stroke_fill=(5, 24, 18))

    # Giant 66px Kinetic Captions synced cleanly inside Shorts Safe Zone
    _draw_karaoke_subtitles(canvas, pages, scene_t, theme)
    # Thin glowing progress bar
    draw.rounded_rectangle((48, 1564, 916, 1572), radius=4, fill=(30, 41, 59))
    draw.rounded_rectangle((48, 1564, 48 + max(16, int(868 * min(1.0, progress_frac))), 1572), radius=4, fill=(250, 204, 21))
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
    """Bigger, brighter edge-to-edge stage (1024x974) with slim dark 40px address bar so UI pops on 6-inch phones."""
    fx, fy, fw, fh = 28, 244, 1024, 974
    bar_h = 40
    canvas.paste(cached_shadow, (fx - 18, fy - 14), cached_shadow)

    frame = Image.new("RGBA", (fw, fh), (15, 23, 42, 255))
    fd = ImageDraw.Draw(frame)
    fd.rectangle((0, 0, fw, bar_h), fill=(22, 30, 46, 255))
    for i, col in enumerate([(239, 68, 68), (245, 158, 11), (16, 185, 129)]):
        fd.ellipse((24 + i * 20 - 5, 15, 24 + i * 20 + 5, 25), fill=col)

    f_dom = _font("mono", 18)
    dom = domain[:42]
    db = fd.textbbox((0, 0), dom, font=f_dom)
    fd.text(((fw - (db[2] - db[0])) // 2, 10), dom, font=f_dom, fill=(148, 163, 184))

    view = override_view if override_view is not None else _prepare_stage_shot(shot_img, fw, fh - bar_h, scene_progress, focus)
    if prev_view is not None and 0.0 <= xfade_alpha < 1.0:
        blended = Image.blend(prev_view, view, xfade_alpha)
        frame.paste(blended, (0, bar_h))
    else:
        frame.paste(view, (0, bar_h))
    canvas.paste(frame, (fx, fy), cached_mask)
    ImageDraw.Draw(canvas).rounded_rectangle((fx, fy, fx + fw - 1, fy + fh - 1), radius=30, outline=(71, 85, 105), width=3)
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
    """Single ultra-focused top-right pill (eliminates distracting twin bottom boxes competing with captions!)."""
    badge_text = (meta.get("badge_text") or "").strip().upper()[:20]
    stat_val = (meta.get("stat_value") or "").strip()[:10]
    combined = f"{badge_text} · {stat_val}" if (badge_text and stat_val and stat_val.lower() not in badge_text.lower()) else (badge_text or stat_val)
    if not combined:
        return

    anim = ease_out_back(min(1.0, max(0.0, scene_t / 0.25)))
    y0 = 166 + int((1.0 - anim) * 14)
    h_box = 58
    accent = theme["accent"]

    draw = ImageDraw.Draw(canvas)
    f_badge = _font("extrabold", 26)
    while draw.textlength(combined, font=f_badge) > 540 and len(combined) > 12:
        combined = combined.rsplit(" ", 1)[0]
    bw = min(620, int(draw.textlength(combined, font=f_badge)) + 52)
    x0 = W - 32 - bw

    draw.rounded_rectangle((x0, y0, x0 + bw, y0 + h_box), radius=29, fill=accent, outline=(255, 255, 255), width=2)
    draw.text((x0 + 26, y0 + 13), combined, font=f_badge, fill=(255, 255, 255))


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

    f_sub = _font("extrabold", 64)
    draw = ImageDraw.Draw(canvas)
    bx0, by0, bx1, by1 = 44, 1262, 912, 1534

    line_h = 104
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
                draw.rounded_rectangle((x - 14, y - 6, x + tw + 14, y + 78), radius=18, fill=(250, 204, 21))
                draw.text((x, y), w["text"], font=f_sub, fill=(9, 14, 26))
            else:
                col = (255, 255, 255) if scene_t >= ws else (203, 213, 225)
                draw.text((x, y), w["text"], font=f_sub, fill=col, stroke_width=5, stroke_fill=(9, 14, 26))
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
    hero_shot: Image.Image,
    script: dict[str, Any],
    domain: str,
    theme: dict[str, tuple[int, int, int]],
) -> Image.Image:
    """ULTRA-HIGH-CTR 1080x1920 SHOCK THUMBNAIL COVER at 0.00s-0.40s (Frames 0..11 @30fps).
    Designed so the user can effortlessly pick Frame 0:00 on the YouTube Mobile App as a giant-text Shorts cover!"""
    # 1. Deep dark cinematic backdrop with real-UI subtle texture + dual red/amber studio spotlights
    bg = ImageOps.fit(hero_shot, (W, H), method=Image.Resampling.BILINEAR, centering=(0.5, 0.25))
    bg = bg.filter(ImageFilter.GaussianBlur(22))
    base_arr = np.array(bg, dtype=np.float32) * 0.14 + np.array((8, 11, 20), dtype=np.float32) * 0.86

    yy, xx = np.ogrid[:H, :W]
    d_red = np.sqrt(((xx - W * 0.50) / 640.0) ** 2 + ((yy - H * 0.28) / 500.0) ** 2)
    g_red = np.clip(1.0 - d_red, 0.0, 1.0) ** 1.8 * 0.44
    d_gold = np.sqrt(((xx - W * 0.50) / 580.0) ** 2 + ((yy - H * 0.68) / 480.0) ** 2)
    g_gold = np.clip(1.0 - d_gold, 0.0, 1.0) ** 2 * 0.22

    red_col = np.array((239, 68, 68), dtype=np.float32)
    gold_col = np.array((250, 204, 21), dtype=np.float32)
    arr = base_arr * (1.0 - g_red[..., None]) + red_col * g_red[..., None]
    arr = arr * (1.0 - g_gold[..., None]) + gold_col * g_gold[..., None]
    canvas = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(canvas)

    # 2. TOP SHOCK ALERT RIBBON (Y=150..248) — High-contrast Crimson Red pill + crisp vector warning icon
    badge = (script.get("thumb_badge") or script.get("series_tag") or "99% CHƯA BIẾT").strip().upper()[:18]
    f_badge = _font("extrabold", 48)
    b_txt_w = int(draw.textlength(badge, font=f_badge))
    icon_d = 50
    pill_w = min(W - 72, b_txt_w + icon_d + 100)
    px0 = (W - pill_w) // 2
    py0, py1 = 150, 248
    # Hard drop shadow
    draw.rounded_rectangle((px0, py0 + 9, px0 + pill_w, py1 + 9), radius=26, fill=(5, 7, 14))
    draw.rounded_rectangle((px0, py0, px0 + pill_w, py1), radius=26, fill=(220, 38, 38), outline=(255, 255, 255), width=5)
    # Crisp vector yellow exclamation circle (zero missing-emoji squares on Linux!)
    icx, icy = px0 + 32 + icon_d // 2, (py0 + py1) // 2
    draw.ellipse((icx - 24, icy - 24, icx + 24, icy + 24), fill=(250, 204, 21))
    draw.rounded_rectangle((icx - 4, icy - 15, icx + 4, icy + 4), radius=3, fill=(15, 23, 42))
    draw.ellipse((icx - 4, icy + 9, icx + 4, icy + 17), fill=(15, 23, 42))
    tb = draw.textbbox((0, 0), badge, font=f_badge)
    draw.text((px0 + 32 + icon_d + 18, py0 + (py1 - py0 - (tb[3] - tb[1])) // 2 - tb[1]), badge, font=f_badge, fill=(255, 255, 255))

    # 3. GIANT 2-TONE SHOCK HEADLINE (Y=276..948, edge-to-edge 996px wide — ultra-readable on 1.5cm mobile cards!)
    line1_raw = (script.get("thumb_line1") or script.get("hook_before") or script.get("cover_headline") or "MẸO MÁY TÍNH").strip()
    line2_raw = (script.get("thumb_line2") or script.get("hook_after") or script.get("cover_sub") or "XEM NGAY 30 GIÂY!").strip()

    max_hw = W - 76
    f1, l1_list = _fit_giant_lines(draw, line1_raw, max_w=max_hw, start_size=148, min_size=82, max_lines=2)
    f2, l2_list = _fit_giant_lines(draw, line2_raw, max_w=max_hw, start_size=156, min_size=84, max_lines=2)
    # Keep total lines <= 3 so Vietnamese diacritics always have massive breathing room
    if len(l1_list) + len(l2_list) > 3:
        f1, l1_list = _fit_giant_lines(draw, line1_raw, max_w=max_hw, start_size=118, min_size=72, max_lines=1)
        f2, l2_list = _fit_giant_lines(draw, line2_raw, max_w=max_hw, start_size=136, min_size=76, max_lines=2)

    items: list[tuple[str, ImageFont.FreeTypeFont, tuple[int, int, int], bool]] = []
    for ln in l1_list:
        items.append((ln, f1, (255, 255, 255), False))
    for ln in l2_list:
        items.append((ln, f2, (250, 204, 21), True))

    # Compute exact ink height per line so Vietnamese ascenders/descenders never touch
    line_metrics: list[tuple[str, ImageFont.FreeTypeFont, tuple[int, int, int], bool, int, int, int]] = []
    gap_y = 30
    for ln, fnt, col, is_accent in items:
        bb = draw.textbbox((0, 0), ln, font=fnt, stroke_width=11)
        lw_px = bb[2] - bb[0]
        lh_px = bb[3] - bb[1]
        line_metrics.append((ln, fnt, col, is_accent, lw_px, lh_px, bb[1]))

    total_h = sum(m[5] for m in line_metrics) + gap_y * max(0, len(line_metrics) - 1)
    band_top, band_bot = 276, 944
    if total_h > (band_bot - band_top):
        gap_y = 14
        total_h = sum(m[5] for m in line_metrics) + gap_y * max(0, len(line_metrics) - 1)
    cur_y = band_top + max(0, ((band_bot - band_top) - total_h) // 2)

    for ln, fnt, col, is_accent, lw_px, lh_px, y_off in line_metrics:
        tx = (W - lw_px) // 2
        ty = cur_y - y_off
        # Heavy 3D drop shadow first, then thick black stroke + razor-sharp fill
        draw.text((tx, ty + 12), ln, font=fnt, fill=(4, 6, 12), stroke_width=13, stroke_fill=(4, 6, 12))
        draw.text((tx, ty), ln, font=fnt, fill=col, stroke_width=11, stroke_fill=(8, 11, 20))
        cur_y += lh_px + gap_y

    # 4. BRIGHT REAL UI PROOF STAGE (Y=984..1590, X=54..1026) — Proves real app/OS demo immediately!
    fx, fy, fw, fh, bar_h = 54, 984, W - 108, 606, 36
    # Outer soft yellow-amber glow
    glow_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow_layer).rounded_rectangle((fx - 8, fy - 8, fx + fw + 8, fy + fh + 8), radius=34, fill=(250, 204, 21, 105))
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(18))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), glow_layer).convert("RGB")
    draw = ImageDraw.Draw(canvas)

    frame = Image.new("RGBA", (fw, fh), (15, 23, 42, 255))
    fd = ImageDraw.Draw(frame)
    fd.rectangle((0, 0, fw, bar_h), fill=(22, 30, 46, 255))
    for i, col in enumerate([(239, 68, 68), (245, 158, 11), (16, 185, 129)]):
        fd.ellipse((22 + i * 20 - 5, 13, 22 + i * 20 + 5, 23), fill=col)
    # Place domain cleanly on right side so top-center down-arrow NEVER covers any text!
    f_dom = _font("mono", 17)
    dom_s = domain[:28]
    db = fd.textbbox((0, 0), dom_s, font=f_dom)
    fd.text((fw - (db[2] - db[0]) - 24, 9), dom_s, font=f_dom, fill=(148, 163, 184))
    view = _prepare_stage_shot(hero_shot, fw, fh - bar_h, 0.0, "ui_top")
    frame.paste(view, (0, bar_h))

    mask = Image.new("L", (fw, fh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fw - 1, fh - 1), radius=28, fill=255)
    canvas.paste(frame, (fx, fy), mask)
    draw.rounded_rectangle((fx, fy, fx + fw - 1, fy + fh - 1), radius=28, outline=(250, 204, 21), width=7)

    # Bold 3D Red/Yellow Down Pointer Badge bridging Headline -> Real UI Proof Frame!
    acx, acy = W // 2, fy - 4
    draw.ellipse((acx - 44, acy - 44, acx + 44, acy + 44), fill=(220, 38, 38), outline=(255, 255, 255), width=5)
    draw.polygon([(acx - 20, acy - 10), (acx + 20, acy - 10), (acx, acy + 22)], fill=(250, 204, 21))

    # 5. HIGH-CONTRAST SOLID EMERALD/YELLOW BOTTOM PAYOFF STAMP (Y=1624..1722 — pops even on 180px mobile shelf!)
    scenes = script.get("scenes") or []
    st_val = next(((s.get("stat_value") or "").strip() for s in scenes if (s.get("stat_value") or "").strip()), "")
    sub_cand = (script.get("hook_after") or script.get("cover_sub") or "").strip()
    if sub_cand and sub_cand.upper() != line2_raw.upper() and len(sub_cand) <= 28:
        stamp = sub_cand.upper()
    elif st_val:
        stamp = f"XEM NGAY  •  {st_val.upper()}"
    else:
        stamp = "MIỄN PHÍ 100%  •  XEM NGAY"
    f_st = _font("extrabold", 42)
    while draw.textlength(stamp, font=f_st) > W - 160 and len(stamp) > 14:
        stamp = stamp.rsplit(" ", 1)[0]
    sw = min(W - 84, int(draw.textlength(stamp, font=f_st)) + 96)
    sx0, sy0, sy1 = (W - sw) // 2, 1624, 1722
    draw.rounded_rectangle((sx0, sy0 + 7, sx0 + sw, sy1 + 7), radius=26, fill=(4, 6, 12))
    draw.rounded_rectangle((sx0, sy0, sx0 + sw, sy1), radius=26, fill=(16, 185, 129), outline=(255, 255, 255), width=4)
    sb = draw.textbbox((0, 0), stamp, font=f_st)
    draw.text(((W - (sb[2] - sb[0])) // 2, sy0 + (sy1 - sy0 - (sb[3] - sb[1])) // 2 - sb[1]), stamp, font=f_st, fill=(9, 14, 26))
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


def _render_long_thumbnail_1280x720(
    hero_shot: Image.Image,
    script: dict[str, Any],
    theme: dict[str, tuple[int, int, int]],
    logo_rgba: Image.Image,
    out_jpg: Path,
) -> Path:
    """Render a High-CTR Minimal Clean Pro 1280x720 YouTube widescreen thumbnail."""
    tw, th = 1280, 720
    y = np.linspace(0.0, 1.0, th, dtype=np.float32)[:, None]
    top = np.array((15, 23, 42), dtype=np.float32)
    bot = np.array((30, 41, 59), dtype=np.float32)
    arr = np.broadcast_to((top * (1.0 - y) + bot * y)[:, None, :], (th, tw, 3)).astype(np.uint8).copy()
    yy, xx = np.ogrid[:th, :tw]
    dist = np.sqrt(((xx - tw * 0.78) / 520.0) ** 2 + ((yy - th * 0.48) / 420.0) ** 2)
    glow = np.clip(1.0 - dist, 0.0, 1.0) ** 2 * 0.28
    acc = np.array(theme["accent"], dtype=np.float32)
    arr = np.clip(arr.astype(np.float32) * (1.0 - glow[..., None]) + acc * glow[..., None], 0, 255).astype(np.uint8)

    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)
    accent = theme["accent"]

    # Top-left channel tag
    logo_sm = logo_rgba.resize((42, 42), Image.Resampling.LANCZOS)
    img.paste(logo_sm, (56, 48), logo_sm)
    draw.text((112, 55), CHANNEL_NAME, font=_font("bold", 24), fill=(226, 232, 240))

    # High-contrast Badge
    badge = (script.get("thumb_badge") or f"TOP {len(script.get('tools', [])) or 4} MIỄN PHÍ").upper()[:18]
    f_b = _font("extrabold", 28)
    bw = int(draw.textlength(badge, font=f_b)) + 48
    draw.rounded_rectangle((56, 132, 56 + bw, 192), radius=16, fill=accent)
    draw.text((80, 144), badge, font=f_b, fill=(255, 255, 255))

    # Big 2-3 line Vietnamese Headline on left half
    head = (script.get("thumb_headline") or script.get("video_title", "CÔNG CỤ HAY"))[:36].upper()
    f_h = _font("extrabold", 74)
    h_lines = _wrap_text_lines(draw, head, f_h, max_w=540, max_lines=3)
    if len(h_lines) >= 3 and any(draw.textlength(l, font=f_h) > 540 for l in h_lines):
        f_h = _font("extrabold", 62)
        h_lines = _wrap_text_lines(draw, head, f_h, max_w=540, max_lines=3)
    hy = 228
    for li, line in enumerate(h_lines):
        draw.text((56, hy + li * 86), line, font=f_h, fill=(255, 255, 255) if li != len(h_lines) - 1 else (250, 204, 21))

    # Sub-caption
    sub = (script.get("thumb_sub") or "Nhẹ máy • Miễn phí 100%")[:40]
    draw.text((56, hy + len(h_lines) * 86 + 24), sub, font=_font("semibold", 28), fill=(203, 213, 225))

    # Right-side crisp 16:9 desktop preview browser card (zero horizontal clipping!)
    fx, fy, fw, bar_h = 606, 148, 626, 38
    view_h = int(round(fw * 9 / 16))  # 352px -> exact 16:9 viewport
    fh = bar_h + view_h
    frame = Image.new("RGBA", (fw, fh), (255, 255, 255, 255))
    fd = ImageDraw.Draw(frame)
    fd.rectangle((0, 0, fw, bar_h), fill=(241, 245, 249, 255))
    for i, col in enumerate([(239, 68, 68), (245, 158, 11), (16, 185, 129)]):
        fd.ellipse((20 + i * 20 - 5, 14, 20 + i * 20 + 5, 24), fill=col)
    view = ImageOps.fit(hero_shot, (fw, view_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.0))
    frame.paste(view, (0, bar_h))
    mask = Image.new("L", (fw, fh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fw - 1, fh - 1), radius=22, fill=255)
    img.paste(frame, (fx, fy), mask)
    draw.rounded_rectangle((fx, fy, fx + fw - 1, fy + fh - 1), radius=22, outline=accent, width=5)

    # Compact bottom pill strip listing tools under the browser card
    tools = script.get("tools") or []
    if tools:
        cx, cy = fx, fy + fh + 22
        f_chip = _font("bold", 19)
        for ti, t_item in enumerate(tools[:4]):
            raw_t = t_item["name"].split("—")[0].split("(")[0].strip()
            words = raw_t.split()
            chip_txt = " ".join(words[:3]) if len(raw_t) > 18 else raw_t
            label = f"{ti + 1}. {chip_txt}"
            cw = int(draw.textlength(label, font=f_chip)) + 28
            if cx + cw > fx + fw:
                cx = fx
                cy += 44
                if cy + 36 > th - 24:
                    break
            draw.rounded_rectangle((cx, cy, cx + cw, cy + 36), radius=11, fill=(30, 41, 59), outline=(71, 85, 105), width=2)
            draw.text((cx + 14, cy + 7), label, font=f_chip, fill=(241, 245, 249))
            cx += cw + 10

    img.save(out_jpg, format="JPEG", quality=93)
    return out_jpg


def _render_long_video_16x9(job_dir: Path, script: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    """Fast 1920x1080 24fps CFR widescreen editorial renderer with right chapter sidebar & Premiere-style captions."""
    lw, lh, lfps = 1920, 1080, 24
    timeline = manifest["timeline"]
    total_dur_s = float(manifest["total_dur_s"])
    master_wav = Path(manifest["master_wav"])
    scene_domains = manifest.get("scene_domains") or [manifest.get("domain", "appextensionlab")] * len(timeline)
    shots = [Image.open(p).convert("RGB") for p in manifest["shot_paths"]]
    tools = script.get("tools") or []
    theme = _pick_theme(script["job_id"])
    accent = theme["accent"]

    # Build static 1920x1080 studio gradient backdrop ONCE
    y = np.linspace(0.0, 1.0, lh, dtype=np.float32)[:, None]
    top = np.array(theme["bg_top"], dtype=np.float32)
    bot = np.array(theme["bg_bot"], dtype=np.float32)
    arr = np.broadcast_to((top * (1.0 - y) + bot * y)[:, None, :], (lh, lw, 3)).astype(np.uint8).copy()
    yy, xx = np.ogrid[:lh, :lw]
    dist = np.sqrt(((xx - lw * 0.85) / 680.0) ** 2 + ((yy - lh * 0.22) / 520.0) ** 2)
    glow = np.clip(1.0 - dist, 0.0, 1.0) ** 2 * 0.08
    acc = np.array(accent, dtype=np.float32)
    arr = np.clip(arr.astype(np.float32) * (1.0 - glow[..., None]) + acc * glow[..., None], 0, 255).astype(np.uint8)
    base_bg = Image.fromarray(arr, mode="RGB")

    logo_rgba = _load_mini_logo(40)
    thumb_jpg = _render_long_thumbnail_1280x720(shots[0], script, theme, logo_rgba, job_dir / "thumbnail_1280x720.jpg")

    # Browser stage geometry (left main area)
    fx, fy, fw, fh, bar_h = 48, 46, 1344, 804, 52
    stage_shadow = _build_stage_shadow(fw, fh)
    stage_mask = Image.new("L", (fw, fh), 0)
    ImageDraw.Draw(stage_mask).rounded_rectangle((0, 0, fw - 1, fh - 1), radius=24, fill=255)

    # Pre-render static scene shell (background + right sidebar + domain bar chrome) ONCE per scene for blazing speed!
    sx0, sy0, sw, sh = 1424, 46, 448, 804
    scene_shells: list[Image.Image] = []
    f_sub = _font("extrabold", 36)
    scene_pages: list[list[list[list[dict[str, Any]]]]] = []

    for sc_idx, entry in enumerate(timeline):
        meta = entry["meta"]
        ti = max(0, min(len(tools) - 1, int(meta.get("tool_index", 0)))) if tools else 0
        role = meta.get("role", "")

        shell = base_bg.copy()
        shell.paste(stage_shadow, (fx - 18, fy - 14), stage_shadow)
        draw = ImageDraw.Draw(shell)

        # Right Editorial Sidebar Card
        draw.rounded_rectangle((sx0, sy0, sx0 + sw, sy0 + sh), radius=26, fill=(255, 255, 255), outline=PALETTE["border"], width=2)
        shell.paste(logo_rgba, (sx0 + 24, sy0 + 24), logo_rgba)
        draw.text((sx0 + 76, sy0 + 30), CHANNEL_NAME, font=_font("bold", 22), fill=PALETTE["ink_dark"])
        draw.line((sx0 + 24, sy0 + 82, sx0 + sw - 24, sy0 + 82), fill=PALETTE["border"], width=2)

        # Active Badge & Chapter Header
        badge_txt = (meta.get("badge_text") or script.get("pillar_label", "CÔNG CỤ HAY")).upper()[:22]
        f_b = _font("bold", 20)
        bw = min(sw - 48, int(draw.textlength(badge_txt, font=f_b)) + 36)
        draw.rounded_rectangle((sx0 + 24, sy0 + 102, sx0 + 24 + bw, sy0 + 144), radius=12, fill=theme["accent_soft"], outline=theme["accent_border"], width=2)
        draw.text((sx0 + 42, sy0 + 111), badge_txt, font=f_b, fill=accent)

        chap_title = (meta.get("chapter_title") or (tools[ti]["name"].split("—")[0].strip() if tools else script["video_title"]))[:42]
        f_ct = _font("extrabold", 28)
        ct_lines = _wrap_text_lines(draw, chap_title, f_ct, max_w=sw - 48, max_lines=2)
        for li, line in enumerate(ct_lines):
            draw.text((sx0 + 24, sy0 + 162 + li * 38), line, font=f_ct, fill=PALETTE["ink_dark"])

        # Key Takeaway Card
        kp = (meta.get("key_point") or meta.get("display_text", ""))[:88]
        kp_y = sy0 + 252
        draw.rounded_rectangle((sx0 + 24, kp_y, sx0 + sw - 24, kp_y + 118), radius=18, fill=(248, 250, 252), outline=PALETTE["border"], width=2)
        f_kp = _font("semibold", 21)
        for li, line in enumerate(_wrap_text_lines(draw, kp, f_kp, max_w=sw - 80, max_lines=3)):
            draw.text((sx0 + 40, kp_y + 16 + li * 30), line, font=f_kp, fill=PALETTE["ink_muted"])

        # Optional Stat Chip
        sv = (meta.get("stat_value") or "").strip()[:14]
        sl = (meta.get("stat_label") or "").strip()[:22]
        list_y = kp_y + 140
        if sv:
            draw.rounded_rectangle((sx0 + 24, list_y, sx0 + sw - 24, list_y + 68), radius=16, fill=PALETTE["card_dark"])
            draw.rounded_rectangle((sx0 + 38, list_y + 18, sx0 + 46, list_y + 50), radius=4, fill=accent)
            draw.text((sx0 + 62, list_y + 18), f"{sv}  {sl}".strip(), font=_font("bold", 24), fill=(255, 255, 255))
            list_y += 88

        # Live Checklist of all Tools in the Compilation
        draw.text((sx0 + 24, list_y), "DANH SÁCH TRONG VIDEO", font=_font("mono", 16), fill=PALETTE["ink_muted"])
        list_y += 30
        for idx_t, tool_item in enumerate(tools[:4]):
            is_cur = (idx_t == ti) and role in ("tool_intro", "tool_demo")
            row_fill = theme["accent_soft"] if is_cur else (255, 255, 255)
            row_out = accent if is_cur else PALETTE["border"]
            draw.rounded_rectangle((sx0 + 24, list_y, sx0 + sw - 24, list_y + 58), radius=14, fill=row_fill, outline=row_out, width=2)
            num_fill = accent if is_cur else (100, 116, 139)
            draw.rounded_rectangle((sx0 + 36, list_y + 12, sx0 + 70, list_y + 46), radius=10, fill=num_fill)
            draw.text((sx0 + 47, list_y + 16), str(idx_t + 1), font=_font("bold", 20), fill=(255, 255, 255))
            raw_t = tool_item["name"].split("—")[0].split("(")[0].strip()
            f_row = _font("bold" if is_cur else "semibold", 20)
            max_row_w = sw - 122
            if draw.textlength(raw_t, font=f_row) <= max_row_w:
                t_short = raw_t
            else:
                kept: list[str] = []
                for w_tok in raw_t.split():
                    cand = " ".join(kept + [w_tok]) + "…"
                    if draw.textlength(cand, font=f_row) <= max_row_w:
                        kept.append(w_tok)
                    else:
                        break
                t_short = (" ".join(kept) + "…") if kept else (raw_t[:18].rstrip() + "…")
            draw.text((sx0 + 84, list_y + 17), t_short, font=f_row, fill=PALETTE["ink_dark"] if is_cur else PALETTE["ink_muted"])
            list_y += 68

        scene_shells.append(shell)
        scene_pages.append(_chunk_balanced_karaoke_pages(entry["words"], f_sub, max_w=1620, max_words_per_line=7))

    out_mp4 = job_dir / f"{script['job_id']}.mp4"
    total_frames = int(math.ceil(total_dur_s * lfps))
    xfade_s = 0.20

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
        live_readers[vp] = FFmpegFrameReader(vp, fw, fh - bar_h)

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
            scene_t = max(0.0, t_s - entry["start_s"])
            sc_prog = min(1.0, max(0.0, scene_t / max(0.01, entry["dur_s"])))
            dom = scene_domains[active_idx % len(scene_domains)]

            frame = scene_shells[active_idx].copy()
            # Draw 16:9 Browser Stage with REAL live Chromium recording during tool_demo & smooth stage-only dissolve
            s_frame = Image.new("RGBA", (fw, fh), (255, 255, 255, 255))
            fd = ImageDraw.Draw(s_frame)
            fd.rectangle((0, 0, fw, bar_h), fill=(248, 250, 252, 255))
            fd.line((0, bar_h - 1, fw, bar_h - 1), fill=(226, 232, 240, 255), width=2)
            for i, col in enumerate([(239, 68, 68), (245, 158, 11), (16, 185, 129)]):
                fd.ellipse((24 + i * 22 - 6, 20, 24 + i * 22 + 6, 32), fill=col)
            fd.rounded_rectangle((112, 10, fw - 112, bar_h - 10), radius=10, fill=(255, 255, 255, 255), outline=(226, 232, 240, 255), width=2)
            f_dom = _font("mono", 18)
            db = fd.textbbox((0, 0), dom[:48], font=f_dom)
            fd.text(((fw - (db[2] - db[0])) // 2, 14), dom[:48], font=f_dom, fill=PALETTE["ink_muted"])

            live_vp = scene_live_videos[active_idx] if active_idx < len(scene_live_videos) else ""
            live_frame = live_readers[live_vp].next_frame() if live_vp in live_readers else None
            if live_frame is not None:
                cur_view = live_frame
            else:
                foc = "ui_zoom" if entry["meta"].get("role") == "tool_demo" else "ui_top"
                cur_view = _prepare_stage_shot(shots[active_idx % len(shots)], fw, fh - bar_h, sc_prog, foc)
            if active_idx > 0 and scene_t < xfade_s and (active_idx - 1) in prev_stage_views:
                alpha = ease_out_cubic(scene_t / xfade_s)
                s_frame.paste(Image.blend(prev_stage_views[active_idx - 1], cur_view, alpha), (0, bar_h))
            else:
                s_frame.paste(cur_view, (0, bar_h))
            prev_stage_views[active_idx] = cur_view
            frame.paste(s_frame, (fx, fy), stage_mask)
            draw = ImageDraw.Draw(frame)
            draw.rounded_rectangle((fx, fy, fx + fw - 1, fy + fh - 1), radius=24, outline=(203, 213, 225), width=3)

            # Live cursor during tool_demo scenes (subtle even on live recordings to emphasize focal tap)
            if entry["meta"].get("role") == "tool_demo" and live_frame is None:
                _draw_desktop_cursor(frame, fx, fy, fw, fh, (active_idx % 3) + 1, sc_prog, accent)

            # Bottom Premiere-style Floating Captions (Y=888..1038)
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
                line_h = 64
                start_y = 892 + (140 - len(active_page) * line_h) // 2
                gap = 14
                for li, line in enumerate(active_page):
                    widths = [int(draw.textlength(w["text"], font=f_sub)) for w in line]
                    total_w = sum(widths) + gap * (len(line) - 1)
                    x = (lw - total_w) // 2
                    cy = start_y + li * line_h
                    draw.rounded_rectangle((max(48, x - 24), cy - 8, min(lw - 48, x + total_w + 24), cy + 50), radius=15, fill=(255, 255, 255), outline=(226, 232, 240), width=2)
                    for w, tw in zip(line, widths):
                        ws, we = w["offset_s"], w["offset_s"] + max(0.12, w["duration_s"])
                        if ws - 0.04 <= scene_t <= we + 0.06:
                            draw.rounded_rectangle((x - 8, cy - 4, x + tw + 8, cy + 46), radius=11, fill=accent)
                            draw.text((x, cy), w["text"], font=f_sub, fill=(255, 255, 255))
                        else:
                            draw.text((x, cy), w["text"], font=f_sub, fill=PALETTE["ink_dark"] if scene_t >= ws else (71, 85, 105))
                        x += tw + gap

            # Subtle bottom progress rail
            draw.rectangle((0, lh - 8, lw, lh), fill=(226, 232, 240))
            draw.rectangle((0, lh - 8, max(8, int(lw * min(1.0, t_s / max(0.1, total_dur_s)))), lh), fill=accent)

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
    theme = _pick_theme(script["job_id"])
    accent = theme["accent"]

    base_bg = _build_base_canvas(theme)
    logo_rgba = _load_mini_logo(44)
    top_pill = script.get("series_tag") or script.get("pillar_label", "APP & EXTENSION")
    _draw_top_bar(base_bg, logo_rgba, top_pill, theme)
    cached_shadow = _build_stage_shadow(1024, 974)
    cached_mask = Image.new("L", (1024, 974), 0)
    ImageDraw.Draw(cached_mask).rounded_rectangle((0, 0, 1023, 973), radius=30, fill=255)

    live_video_path = manifest.get("live_video_path") or ""
    live_reader = FFmpegFrameReader(live_video_path, 1024, 934) if (live_video_path and Path(live_video_path).exists()) else None
    has_ba_hook = bool((script.get("hook_before") or "").strip() and (script.get("hook_after") or "").strip())
    hook_card_dur = min(2.35, float(timeline[0]["dur_s"]) * 0.70) if (has_ba_hook and timeline) else 0.0

    f_sub = _font("extrabold", 64)
    scene_pages = [_chunk_balanced_karaoke_pages(entry["words"], f_sub, max_w=830, max_words_per_line=3) for entry in timeline]
    # ALWAYS render dedicated giant-text Shock Cover Thumbnail at Frame 0..11 (0.00s-0.40s) for mobile Shorts thumbnail picker!
    shock_cover_img = _render_shock_thumbnail_frame(shots[0], script, domain, theme)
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
        nonlocal last_full_hook_frame
        ent = timeline[sc_idx]
        sc_prog = min(1.0, max(0.0, sc_t / max(0.01, ent["dur_s"])))
        meta = ent["meta"]

        # FULL-BLEED CINEMATIC HOOK SCREEN (0.0s -> 2.45s): zero chrome, giant 76-80px hook typography!
        if sc_idx == 0 and has_ba_hook and sc_t < hook_card_dur:
            hk_fr = _render_fullbleed_hook_frame(shots[0], script, sc_t, theme, scene_pages[0], progress_frac=prog_frac)
            last_full_hook_frame = hk_fr
            return hk_fr, None

        fr = base_bg.copy()
        s_img = shots[sc_idx % len(shots)]
        foc = meta.get("visual_focus") or (["ui_top", "ui_zoom", "ui_center", "ui_zoom", "hero_card"][sc_idx % 5])

        override_v: Image.Image | None = None
        is_live_playing = False
        if live_reader is not None:
            lv = live_reader.next_frame()
            if lv is not None:
                override_v = lv
                is_live_playing = True

        cur_view = _draw_browser_stage(
            fr, s_img, domain, sc_prog, foc, cached_shadow, cached_mask,
            prev_view=prev_view, xfade_alpha=alpha, override_view=override_v,
        )
        if script.get("item_url") and not is_live_playing:
            _draw_desktop_cursor(fr, 28, 244, 1024, 974, sc_idx, sc_prog, accent)
        _draw_callout_row(fr, meta, sc_t, theme)
        _draw_karaoke_subtitles(fr, scene_pages[sc_idx], sc_t, theme)

        # Thin glowing progress bar
        draw = ImageDraw.Draw(fr)
        draw.rounded_rectangle((48, 1564, 916, 1572), radius=4, fill=(30, 41, 59))
        fw_bar = max(14, int(868 * min(1.0, prog_frac)))
        draw.rounded_rectangle((48, 1564, 48 + fw_bar, 1572), radius=4, fill=(250, 204, 21))

        # Smooth 0.22s whole-frame dissolve coming OUT of Full-Bleed Hook into Live Stage!
        if sc_idx == 0 and has_ba_hook and last_full_hook_frame is not None and (sc_t - hook_card_dur) < xfade_s:
            blend_a = ease_out_cubic((sc_t - hook_card_dur) / xfade_s)
            fr = Image.blend(last_full_hook_frame, fr, blend_a)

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
