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


def _font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(resolve_font(weight), size)


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1, c3 = 1.70158, 2.70158
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


def _build_base_canvas() -> Image.Image:
    y = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    top = np.array(PALETTE["bg_top"], dtype=np.float32)
    bot = np.array(PALETTE["bg_bot"], dtype=np.float32)
    arr = np.broadcast_to((top * (1.0 - y) + bot * y)[:, None, :], (H, W, 3)).astype(np.uint8).copy()

    yy, xx = np.ogrid[:H, :W]
    dist = np.sqrt(((xx - W * 0.82) / 560.0) ** 2 + ((yy - H * 0.22) / 620.0) ** 2)
    glow = np.clip(1.0 - dist, 0.0, 1.0) ** 2 * 0.09
    blue = np.array([37.0, 99.0, 235.0], dtype=np.float32)
    arr = np.clip(arr.astype(np.float32) * (1.0 - glow[..., None]) + blue * glow[..., None], 0, 255).astype(np.uint8)

    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)
    dot_c = (214, 222, 232)
    for dy in range(48, H - 40, 36):
        for dx in range(36, W - 20, 36):
            draw.ellipse((dx - 1, dy - 1, dx + 1, dy + 1), fill=dot_c)
    return img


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


def _draw_top_bar(canvas: Image.Image, logo_rgba: Image.Image, pillar_label: str) -> None:
    draw = ImageDraw.Draw(canvas)
    bx, by, bw, bh = 48, 108, 408, 66
    draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=20, fill=(255, 255, 255), outline=PALETTE["border"], width=2)
    canvas.paste(logo_rgba, (bx + 12, by + 11), logo_rgba)
    draw.text((bx + 68, by + 18), CHANNEL_NAME, font=_font("bold", 24), fill=PALETTE["ink_dark"])

    f_pill = _font("mono", 20)
    bbox = draw.textbbox((0, 0), pillar_label, font=f_pill)
    pw = (bbox[2] - bbox[0]) + 46
    px = W - 48 - pw
    draw.rounded_rectangle((px, by + 6, px + pw, by + bh - 6), radius=27, fill=PALETTE["accent_soft"], outline=(191, 219, 254), width=2)
    draw.ellipse((px + 18, by + 27, px + 30, by + 39), fill=PALETTE["accent_blue"])
    draw.text((px + 38, by + 20), pillar_label, font=f_pill, fill=PALETTE["accent_blue"])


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
) -> None:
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
    frame.paste(view, (0, bar_h))
    canvas.paste(frame, (fx, fy), cached_mask)
    ImageDraw.Draw(canvas).rounded_rectangle((fx, fy, fx + fw - 1, fy + fh - 1), radius=28, outline=(203, 213, 225), width=3)


def _draw_callout_row(canvas: Image.Image, meta: dict[str, Any], scene_t: float) -> None:
    badge_text = (meta.get("badge_text") or "").strip().upper()[:24]
    stat_val = (meta.get("stat_value") or "").strip()[:11]
    stat_lbl = (meta.get("stat_label") or "").strip()[:16]
    if not badge_text and not stat_val:
        return

    anim = ease_out_back(min(1.0, max(0.0, (scene_t - 0.06) / 0.32)))
    y0 = 1156 + int((1.0 - anim) * 30)
    h_box = 98
    x0, max_right = 48, 916

    draw = ImageDraw.Draw(canvas)
    f_badge = _font("bold", 32)
    f_stat = _font("extrabold", 30)
    f_slbl = _font("semibold", 17)

    stat_w = 0
    if stat_val:
        sb = draw.textbbox((0, 0), stat_val, font=f_stat)
        lb = draw.textbbox((0, 0), stat_lbl, font=f_slbl) if stat_lbl else (0, 0, 0, 0)
        stat_w = max(sb[2] - sb[0], lb[2] - lb[0]) + 52

    badge_max_w = (max_right - x0) - (stat_w + 16 if stat_w else 0)
    bb = draw.textbbox((0, 0), badge_text, font=f_badge)
    badge_w = min(badge_max_w, max(260, (bb[2] - bb[0]) + 110))

    draw.rounded_rectangle((x0, y0, x0 + badge_w, y0 + h_box), radius=24, fill=PALETTE["card_dark"])
    draw.rounded_rectangle((x0 + 16, y0 + 17, x0 + 80, y0 + 81), radius=16, fill=PALETTE["accent_blue"])
    cx, cy = x0 + 48, y0 + 49
    draw.line((cx, cy - 13, cx, cy + 13), fill=(255, 255, 255), width=5)
    draw.line((cx - 13, cy, cx + 13, cy), fill=(255, 255, 255), width=5)
    draw.text((x0 + 96, y0 + 28), badge_text, font=f_badge, fill=(255, 255, 255))

    if stat_val and (x0 + badge_w + 16 + stat_w) <= max_right + 12:
        sx0 = x0 + badge_w + 16
        draw.rounded_rectangle((sx0, y0, sx0 + stat_w, y0 + h_box), radius=24, fill=(255, 255, 255), outline=PALETTE["accent_blue"], width=3)
        sb = draw.textbbox((0, 0), stat_val, font=f_stat)
        tx = sx0 + (stat_w - (sb[2] - sb[0])) // 2
        if stat_lbl:
            draw.text((tx, y0 + 14), stat_val, font=f_stat, fill=PALETTE["accent_blue"])
            lb = draw.textbbox((0, 0), stat_lbl, font=f_slbl)
            draw.text((sx0 + (stat_w - (lb[2] - lb[0])) // 2, y0 + 60), stat_lbl, font=f_slbl, fill=PALETTE["ink_muted"])
        else:
            draw.text((tx, y0 + 28), stat_val, font=f_stat, fill=PALETTE["accent_blue"])


def _chunk_balanced_karaoke_pages(words: list[dict[str, Any]], font: ImageFont.FreeTypeFont, max_w: int = 800) -> list[list[list[dict[str, Any]]]]:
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
            tw = int(dummy.textlength(w["text"], font=font)) + 16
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

    # Rebalance last page if it has an ugly orphan (<= 2 words total) and there is a previous page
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
    cached_sub_card: Image.Image,
    cached_sub_mask: Image.Image,
) -> None:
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

    f_sub = _font("bold", 44)
    draw = ImageDraw.Draw(canvas)
    bx0, by0, bx1, by1 = 48, 1296, 916, 1534
    canvas.paste(cached_sub_card, (bx0, by0), cached_sub_mask)
    draw.rounded_rectangle((bx0, by0, bx1, by1), radius=28, outline=(226, 232, 240), width=2)

    line_h = 80
    total_h = len(active_page) * line_h
    start_y = by0 + ((by1 - by0) - total_h) // 2 + 4
    center_x = (bx0 + bx1) // 2
    gap = 18

    for li, line in enumerate(active_page):
        widths = [int(draw.textlength(w["text"], font=f_sub)) for w in line]
        total_w = sum(widths) + gap * (len(line) - 1)
        x = center_x - total_w // 2
        y = start_y + li * line_h
        for w, tw in zip(line, widths):
            ws, we = w["offset_s"], w["offset_s"] + max(0.12, w["duration_s"])
            if ws - 0.04 <= scene_t <= we + 0.06:
                draw.rounded_rectangle((x - 12, y - 8, x + tw + 12, y + 58), radius=14, fill=PALETTE["accent_blue"])
                draw.text((x, y), w["text"], font=f_sub, fill=(255, 255, 255))
            else:
                draw.text((x, y), w["text"], font=f_sub, fill=PALETTE["ink_dark"] if scene_t >= ws else (100, 116, 139))
            x += tw + gap


def _render_cover_frame(base_bg: Image.Image, logo_rgba: Image.Image, hero_shot: Image.Image, script: dict[str, Any], domain: str) -> Image.Image:
    img = base_bg.copy()
    _draw_top_bar(img, logo_rgba, script.get("pillar_label", "APP & EXTENSION"))
    draw = ImageDraw.Draw(img)

    headline = (script.get("cover_headline") or script.get("item_title", "CÔNG CỤ HAY")).upper()
    sub = script.get("cover_sub") or script.get("item_title", "")

    f_size = 90
    while f_size > 48:
        if draw.textlength(headline, font=_font("extrabold", f_size)) <= 960:
            break
        f_size -= 6
    f_head = _font("extrabold", f_size)
    draw.text(((W - draw.textlength(headline, font=f_head)) / 2, 232), headline, font=f_head, fill=PALETTE["ink_dark"])
    draw.rounded_rectangle((W // 2 - 110, 356, W // 2 + 110, 366), radius=5, fill=PALETTE["accent_blue"])

    f_sub = _font("semibold", 34)
    if draw.textlength(sub, font=f_sub) > 940:
        f_sub = _font("semibold", 28)
    draw.text(((W - draw.textlength(sub, font=f_sub)) / 2, 392), sub, font=f_sub, fill=PALETTE["ink_muted"])

    fx, fy, fw, fh, bar_h = 64, 482, 952, 824, 56
    frame = Image.new("RGBA", (fw, fh), (255, 255, 255, 255))
    fd = ImageDraw.Draw(frame)
    fd.rectangle((0, 0, fw, bar_h), fill=(15, 23, 42, 255))
    for i, col in enumerate([(239, 68, 68), (245, 158, 11), (16, 185, 129)]):
        fd.ellipse((26 + i * 24 - 7, 21, 26 + i * 24 + 7, 35), fill=col)
    fd.text((120, 16), domain[:42], font=_font("mono", 20), fill=(203, 213, 225))
    frame.paste(_prepare_stage_shot(hero_shot, fw, fh - bar_h, 0.0, "hero_card"), (0, bar_h))
    mask = Image.new("L", (fw, fh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fw - 1, fh - 1), radius=30, fill=255)
    img.paste(frame, (fx, fy), mask)
    draw.rounded_rectangle((fx, fy, fx + fw - 1, fy + fh - 1), radius=30, outline=PALETTE["accent_blue"], width=4)

    raw_cta = (script.get("item_title") or "").split("—")[0].strip()
    if len(raw_cta) > 30:
        raw_cta = raw_cta[:30].rsplit(" ", 1)[0].strip()
    cta = raw_cta or CHANNEL_NAME
    f_cta = _font("bold", 32)
    cw = min(840, int(draw.textlength(cta, font=f_cta)) + 112)
    cx0 = (W - cw) // 2
    draw.rounded_rectangle((cx0, 1368, cx0 + cw, 1460), radius=26, fill=PALETTE["card_dark"])
    draw.ellipse((cx0 + 34, 1402, cx0 + 58, 1426), fill=PALETTE["accent_sky"])
    draw.text((cx0 + 76, 1394), cta, font=f_cta, fill=(255, 255, 255))
    return img


def run_stage_4(job_dir: Path) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    manifest = json.loads((job_dir / "media_manifest.json").read_text(encoding="utf-8"))

    timeline = manifest["timeline"]
    total_dur_s = float(manifest["total_dur_s"])
    cover_dur_s = float(manifest.get("cover_dur_s", 0.40))
    master_wav = Path(manifest["master_wav"])
    domain = manifest["domain"]
    shots = [Image.open(p).convert("RGB") for p in manifest["shot_paths"]]

    # Pre-build ALL static layers ONCE for blazing render speed (~18-25s/video)
    base_bg = _build_base_canvas()
    logo_rgba = _load_mini_logo(44)
    _draw_top_bar(base_bg, logo_rgba, script.get("pillar_label", "APP & EXTENSION"))
    cached_shadow = _build_stage_shadow(984, 916)
    cached_mask = Image.new("L", (984, 916), 0)
    ImageDraw.Draw(cached_mask).rounded_rectangle((0, 0, 983, 915), radius=28, fill=255)
    cached_sub_card = Image.new("RGBA", (916 - 48, 1534 - 1296), (255, 255, 255, 236))
    cached_sub_mask = Image.new("L", (916 - 48, 1534 - 1296), 0)
    ImageDraw.Draw(cached_sub_mask).rounded_rectangle((0, 0, 916 - 49, 1534 - 1297), radius=28, fill=255)

    f_sub = _font("bold", 44)
    scene_pages = [_chunk_balanced_karaoke_pages(entry["words"], f_sub, max_w=800) for entry in timeline]
    cover_img = _render_cover_frame(_build_base_canvas(), logo_rgba, shots[0], script, domain)
    cover_bytes = cover_img.tobytes()

    # Save cover preview PNG alongside MP4
    cover_png = job_dir / "cover_preview.png"
    cover_img.save(cover_png)

    out_mp4 = job_dir / f"{script['job_id']}.mp4"
    total_frames = int(math.ceil(total_dur_s * FPS))
    cover_frames = int(round(cover_dur_s * FPS))

    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", str(master_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest",
        str(out_mp4),
    ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for fidx in range(total_frames):
            t_s = fidx / FPS
            if fidx < cover_frames:
                proc.stdin.write(cover_bytes)
                continue

            active_idx = len(timeline) - 1
            for idx, entry in enumerate(timeline):
                if entry["start_s"] <= t_s < entry["end_s"]:
                    active_idx = idx
                    break

            entry = timeline[active_idx]
            scene_t = max(0.0, t_s - entry["start_s"])
            scene_prog = min(1.0, scene_t / max(0.01, entry["dur_s"]))
            meta = entry["meta"]

            frame = base_bg.copy()
            shot_img = shots[active_idx % len(shots)]
            focus = meta.get("visual_focus") or (["ui_top", "hero_card", "ui_center", "ui_zoom", "hero_card"][active_idx % 5])
            _draw_browser_stage(frame, shot_img, domain, scene_prog, focus, cached_shadow, cached_mask)
            _draw_callout_row(frame, meta, scene_t)
            _draw_karaoke_subtitles(frame, scene_pages[active_idx], scene_t, cached_sub_card, cached_sub_mask)

            # Thin progress bar
            draw = ImageDraw.Draw(frame)
            draw.rounded_rectangle((48, 1560, 916, 1570), radius=5, fill=(226, 232, 240))
            fw_bar = max(14, int(868 * min(1.0, t_s / max(0.1, total_dur_s))))
            draw.rounded_rectangle((48, 1560, 48 + fw_bar, 1570), radius=5, fill=PALETTE["accent_blue"])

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
