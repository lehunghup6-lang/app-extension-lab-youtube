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
from PIL import Image, ImageDraw, ImageFilter, ImageFont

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


def _build_base_canvas(theme: dict[str, tuple[int, int, int]]) -> Image.Image:
    y = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    top = np.array(theme["bg_top"], dtype=np.float32)
    bot = np.array(theme["bg_bot"], dtype=np.float32)
    arr = np.broadcast_to((top * (1.0 - y) + bot * y)[:, None, :], (H, W, 3)).astype(np.uint8).copy()

    yy, xx = np.ogrid[:H, :W]
    dist = np.sqrt(((xx - W * 0.80) / 580.0) ** 2 + ((yy - H * 0.24) / 640.0) ** 2)
    glow = np.clip(1.0 - dist, 0.0, 1.0) ** 2 * 0.075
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
    draw = ImageDraw.Draw(canvas)
    bx, by, bw, bh = 48, 108, 408, 66
    draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=20, fill=(255, 255, 255), outline=PALETTE["border"], width=2)
    canvas.paste(logo_rgba, (bx + 12, by + 11), logo_rgba)
    draw.text((bx + 68, by + 18), CHANNEL_NAME, font=_font("bold", 24), fill=PALETTE["ink_dark"])

    f_pill = _font("mono", 20)
    bbox = draw.textbbox((0, 0), pillar_label, font=f_pill)
    pw = (bbox[2] - bbox[0]) + 46
    px = W - 48 - pw
    draw.rounded_rectangle((px, by + 6, px + pw, by + bh - 6), radius=27, fill=theme["accent_soft"], outline=theme["accent_border"], width=2)
    draw.ellipse((px + 18, by + 27, px + 30, by + 39), fill=theme["accent"])
    draw.text((px + 38, by + 20), pillar_label, font=f_pill, fill=theme["accent"])


def _build_stage_shadow(fw: int = 984, fh: int = 916) -> Image.Image:
    shadow = Image.new("RGBA", (fw + 36, fh + 36), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((18, 22, fw + 18, fh + 22), radius=30, fill=(15, 23, 42, 34))
    return shadow.filter(ImageFilter.GaussianBlur(14))


def _prepare_stage_shot(src_img: Image.Image, stage_w: int, stage_h: int, progress: float, focus: str) -> Image.Image:
    sw, sh = src_img.size
    base_scale = max(stage_w / sw, stage_h / sh)
    t = ease_out_cubic(progress)
    if focus == "ui_zoom":
        zoom, cx, cy = 1.03 + 0.10 * t, 0.50, 0.45 + 0.05 * t
    elif focus == "ui_top":
        zoom, cx, cy = 1.01 + 0.07 * t, 0.50, 0.38 + 0.10 * t
    elif focus == "ui_center":
        zoom, cx, cy = 1.06 - 0.05 * t, 0.49 + 0.02 * t, 0.50
    else:
        zoom, cx, cy = 1.00 + 0.05 * t, 0.50, 0.50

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
) -> Image.Image:
    fx, fy, fw, fh = 48, 206, 984, 916
    bar_h = 62
    canvas.paste(cached_shadow, (fx - 18, fy - 14), cached_shadow)

    frame = Image.new("RGBA", (fw, fh), (255, 255, 255, 255))
    fd = ImageDraw.Draw(frame)
    fd.rectangle((0, 0, fw, bar_h), fill=(248, 250, 252, 255))
    fd.line((0, bar_h - 1, fw, bar_h - 1), fill=(226, 232, 240, 255), width=2)
    for i, col in enumerate([(239, 68, 68), (245, 158, 11), (16, 185, 129)]):
        fd.ellipse((28 + i * 24 - 7, 24, 28 + i * 24 + 7, 38), fill=col)

    ax0, ay0, ax1, ay1 = 128, 13, fw - 128, bar_h - 13
    fd.rounded_rectangle((ax0, ay0, ax1, ay1), radius=12, fill=(255, 255, 255, 255), outline=(226, 232, 240, 255), width=2)
    f_dom = _font("mono", 20)
    dom = domain[:40]
    db = fd.textbbox((0, 0), dom, font=f_dom)
    fd.text(((ax0 + ax1 - (db[2] - db[0])) // 2, ay0 + 6), dom, font=f_dom, fill=PALETTE["ink_muted"])

    view = _prepare_stage_shot(shot_img, fw, fh - bar_h, scene_progress, focus)
    if prev_view is not None and 0.0 <= xfade_alpha < 1.0:
        blended = Image.blend(prev_view, view, xfade_alpha)
        frame.paste(blended, (0, bar_h))
    else:
        frame.paste(view, (0, bar_h))
    canvas.paste(frame, (fx, fy), cached_mask)
    ImageDraw.Draw(canvas).rounded_rectangle((fx, fy, fx + fw - 1, fy + fh - 1), radius=28, outline=(203, 213, 225), width=3)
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
    badge_text = (meta.get("badge_text") or "").strip().upper()[:24]
    stat_val = (meta.get("stat_value") or "").strip()[:11]
    stat_lbl = (meta.get("stat_label") or "").strip()[:16]
    if not badge_text and not stat_val:
        return

    anim = ease_out_back(min(1.0, max(0.0, (scene_t - 0.04) / 0.28)))
    y0 = 1152 + int((1.0 - anim) * 24)
    h_box = 88
    x0, max_right = 48, 916
    accent = theme["accent"]

    draw = ImageDraw.Draw(canvas)
    f_badge = _font("bold", 30)
    f_stat = _font("extrabold", 28)
    f_slbl = _font("semibold", 16)

    stat_w = 0
    if stat_val:
        sb = draw.textbbox((0, 0), stat_val, font=f_stat)
        lb = draw.textbbox((0, 0), stat_lbl, font=f_slbl) if stat_lbl else (0, 0, 0, 0)
        stat_w = max(sb[2] - sb[0], lb[2] - lb[0]) + 48

    badge_max_w = (max_right - x0) - (stat_w + 14 if stat_w else 0)
    bb = draw.textbbox((0, 0), badge_text, font=f_badge)
    badge_w = min(badge_max_w, max(230, (bb[2] - bb[0]) + 68))

    # Clean editorial pill without repetitive "+" icon box
    draw.rounded_rectangle((x0, y0, x0 + badge_w, y0 + h_box), radius=22, fill=PALETTE["card_dark"])
    draw.rounded_rectangle((x0 + 18, y0 + 24, x0 + 28, y0 + h_box - 24), radius=5, fill=accent)
    draw.text((x0 + 44, y0 + 24), badge_text, font=f_badge, fill=(255, 255, 255))

    if stat_val and (x0 + badge_w + 14 + stat_w) <= max_right + 12:
        sx0 = x0 + badge_w + 14
        draw.rounded_rectangle((sx0, y0, sx0 + stat_w, y0 + h_box), radius=22, fill=(255, 255, 255), outline=accent, width=3)
        sb = draw.textbbox((0, 0), stat_val, font=f_stat)
        tx = sx0 + (stat_w - (sb[2] - sb[0])) // 2
        if stat_lbl:
            draw.text((tx, y0 + 12), stat_val, font=f_stat, fill=accent)
            lb = draw.textbbox((0, 0), stat_lbl, font=f_slbl)
            draw.text((sx0 + (stat_w - (lb[2] - lb[0])) // 2, y0 + 54), stat_lbl, font=f_slbl, fill=PALETTE["ink_muted"])
        else:
            draw.text((tx, y0 + 25), stat_val, font=f_stat, fill=accent)


def _chunk_balanced_karaoke_pages(words: list[dict[str, Any]], font: ImageFont.FreeTypeFont, max_w: int = 790) -> list[list[list[dict[str, Any]]]]:
    """Zero-Orphan Balanced Karaoke Wrapper: max 2 lines/page, NEVER leaves 1-2 lonely orphan words."""
    if not words:
        return []
    dummy = ImageDraw.Draw(Image.new("RGB", (10, 10)))

    def _pack_lines(word_list: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        lines: list[list[dict[str, Any]]] = []
        cur: list[dict[str, Any]] = []
        cur_w = 0
        sp_w = int(dummy.textlength(" ", font=font)) + 12
        for w in word_list:
            tw = int(dummy.textlength(w["text"], font=font)) + 14
            if cur and (cur_w + sp_w + tw > max_w or len(cur) >= 5):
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
        if len(last_words) <= 2:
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
    """Modern Premiere/CapCut floating per-line pill captions inside YouTube Shorts Safe Zone (no stiff giant box)."""
    if not pages:
        return
    active_page = pages[0]
    for pg in pages:
        first_w, last_w = pg[0][0], pg[-1][-1]
        if scene_t >= first_w["offset_s"] - 0.12:
            active_page = pg
        if first_w["offset_s"] - 0.12 <= scene_t <= last_w["offset_s"] + last_w["duration_s"] + 0.25:
            active_page = pg
            break

    f_sub = _font("extrabold", 44)
    draw = ImageDraw.Draw(canvas)
    bx0, by0, bx1, by1 = 48, 1296, 916, 1528
    accent = theme["accent"]

    line_h = 84
    total_h = len(active_page) * line_h
    start_y = by0 + ((by1 - by0) - total_h) // 2 + 4
    center_x = (bx0 + bx1) // 2
    gap = 16

    for li, line in enumerate(active_page):
        widths = [int(draw.textlength(w["text"], font=f_sub)) for w in line]
        total_w = sum(widths) + gap * (len(line) - 1)
        x = center_x - total_w // 2
        y = start_y + li * line_h

        # Tightly-fitted floating dark/light pill per line (looks like real CapCut/Premiere editing!)
        px0 = max(bx0, x - 24)
        px1 = min(bx1, x + total_w + 24)
        draw.rounded_rectangle((px0, y - 10, px1, y + 60), radius=18, fill=(255, 255, 255), outline=(226, 232, 240), width=2)

        for w, tw in zip(line, widths):
            ws, we = w["offset_s"], w["offset_s"] + max(0.12, w["duration_s"])
            if ws - 0.04 <= scene_t <= we + 0.06:
                draw.rounded_rectangle((x - 10, y - 6, x + tw + 10, y + 56), radius=13, fill=accent)
                draw.text((x, y), w["text"], font=f_sub, fill=(255, 255, 255))
            else:
                draw.text((x, y), w["text"], font=f_sub, fill=PALETTE["ink_dark"] if scene_t >= ws else (71, 85, 105))
            x += tw + gap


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


def run_stage_4(job_dir: Path) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    manifest = json.loads((job_dir / "media_manifest.json").read_text(encoding="utf-8"))

    timeline = manifest["timeline"]
    total_dur_s = float(manifest["total_dur_s"])
    cover_dur_s = float(manifest.get("cover_dur_s", 0.16))
    master_wav = Path(manifest["master_wav"])
    domain = manifest["domain"]
    shots = [Image.open(p).convert("RGB") for p in manifest["shot_paths"]]
    theme = _pick_theme(script["job_id"])
    accent = theme["accent"]

    base_bg = _build_base_canvas(theme)
    logo_rgba = _load_mini_logo(44)
    _draw_top_bar(base_bg, logo_rgba, script.get("pillar_label", "APP & EXTENSION"), theme)
    cached_shadow = _build_stage_shadow(984, 916)
    cached_mask = Image.new("L", (984, 916), 0)
    ImageDraw.Draw(cached_mask).rounded_rectangle((0, 0, 983, 915), radius=28, fill=255)

    f_sub = _font("extrabold", 44)
    scene_pages = [_chunk_balanced_karaoke_pages(entry["words"], f_sub, max_w=790) for entry in timeline]
    cover_preview = _render_cover_frame(_build_base_canvas(theme), logo_rgba, shots[0], script, domain, theme, zoom_prog=0.0)
    cover_png = job_dir / "cover_preview.png"
    cover_preview.save(cover_png)

    out_mp4 = job_dir / f"{script['job_id']}.mp4"
    total_frames = int(math.ceil(total_dur_s * FPS))
    cover_frames = int(round(cover_dur_s * FPS))
    xfade_s = 0.18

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

    def _render_scene_frame(sc_idx: int, sc_t: float, prev_view: Image.Image | None = None, alpha: float = 1.0) -> tuple[Image.Image, Image.Image]:
        ent = timeline[sc_idx]
        sc_prog = min(1.0, max(0.0, sc_t / max(0.01, ent["dur_s"])))
        meta = ent["meta"]
        fr = base_bg.copy()
        s_img = shots[sc_idx % len(shots)]
        foc = meta.get("visual_focus") or (["ui_top", "ui_zoom", "ui_center", "ui_zoom", "hero_card"][sc_idx % 5])
        cur_view = _draw_browser_stage(fr, s_img, domain, sc_prog, foc, cached_shadow, cached_mask, prev_view=prev_view, xfade_alpha=alpha)
        if script.get("item_url"):
            _draw_desktop_cursor(fr, 48, 206, 984, 916, sc_idx, sc_prog, accent)
        _draw_callout_row(fr, meta, sc_t, theme)
        _draw_karaoke_subtitles(fr, scene_pages[sc_idx], sc_t, theme)
        return fr, cur_view

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    raw_cover_bg = _build_base_canvas(theme)
    try:
        for fidx in range(total_frames):
            t_s = fidx / FPS
            if fidx < cover_frames:
                zp = fidx / max(1, cover_frames)
                cfr = _render_cover_frame(raw_cover_bg, logo_rgba, shots[0], script, domain, theme, zoom_prog=zp * 0.25)
                proc.stdin.write(cfr.tobytes())
                continue

            active_idx = len(timeline) - 1
            for idx, entry in enumerate(timeline):
                if entry["start_s"] <= t_s < entry["end_s"]:
                    active_idx = idx
                    break

            entry = timeline[active_idx]
            scene_t = max(0.0, t_s - entry["start_s"])

            # Smooth 0.18s dissolve ONLY on the Browser Stage (keeps subtitles & badges 100% razor-sharp!)
            pv = None
            alpha = 1.0
            if active_idx > 0 and scene_t < xfade_s and (active_idx - 1) in prev_stage_views:
                pv = prev_stage_views[active_idx - 1]
                alpha = ease_out_cubic(scene_t / xfade_s)

            frame, cur_view = _render_scene_frame(active_idx, scene_t, prev_view=pv, alpha=alpha)
            prev_stage_views[active_idx] = cur_view

            # Thin subtle progress bar
            draw = ImageDraw.Draw(frame)
            draw.rounded_rectangle((48, 1556, 916, 1564), radius=4, fill=(226, 232, 240))
            fw_bar = max(14, int(868 * min(1.0, t_s / max(0.1, total_dur_s))))
            draw.rounded_rectangle((48, 1556, 48 + fw_bar, 1564), radius=4, fill=accent)

            proc.stdin.write(frame.tobytes())
    finally:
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
