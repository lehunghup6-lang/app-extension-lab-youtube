"""Stage 5 — Dual Quality Gate: Self-Contained Technical QC + 100-Point Marketing & Growth Audit.

Standalone CLI:
    python -m pipeline.05_qc_and_mkt_audit --job-dir jobs/<job_id>

Zero external local dependencies — runs identically on Windows and Ubuntu GitHub Actions:
  1. Technical QC (`ffprobe` + `ffmpeg ebur128` + 3x3 Safe-Zone Contact Sheet)
  2. Marketing & Growth Audit (100-point rubric: Hook, Pacing, Readability, Engagement CTA, SEO, Privacy/No-Email)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from .common import resolve_font
from .dedup_store import export_git_registries, upsert_video_record

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def probe_media(mp4_path: Path) -> dict[str, Any]:
    cmd = ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(mp4_path)]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=True)
    data = json.loads(res.stdout)
    vs = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    aus = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    fmt = data.get("format", {})

    def _fps(s: str) -> float:
        if "/" not in s:
            return 0.0
        a, b = s.split("/", 1)
        return round(float(a) / max(1.0, float(b)), 3)

    r_fps = _fps(vs.get("r_frame_rate", "0/1"))
    avg_fps = _fps(vs.get("avg_frame_rate", "0/1"))
    return {
        "width": int(vs.get("width", 0)),
        "height": int(vs.get("height", 0)),
        "video_codec": vs.get("codec_name", ""),
        "pix_fmt": vs.get("pix_fmt", ""),
        "r_fps": r_fps,
        "avg_fps": avg_fps,
        "is_cfr": abs(r_fps - avg_fps) <= 0.5,
        "audio_codec": aus.get("codec_name", ""),
        "duration_s": round(float(fmt.get("duration", 0.0)), 2),
        "size_mb": round(mp4_path.stat().st_size / (1024 * 1024), 2),
    }


def measure_loudness(mp4_path: Path) -> dict[str, float | None]:
    cmd = ["ffmpeg", "-nostats", "-i", str(mp4_path), "-filter_complex", "ebur128=peak=true", "-f", "null", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    txt = res.stderr
    lufs = None
    tp = None
    m1 = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", txt)
    if m1:
        lufs = float(m1[-1])
    m2 = re.findall(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", txt)
    if m2:
        tp = float(m2[-1])
    return {"integrated_lufs": lufs, "true_peak_dbfs": tp}


def build_contact_sheet(mp4_path: Path, dur_s: float, out_png: Path, is_vertical: bool = True) -> Path:
    """Extract 9 evenly spaced frames with YouTube Safe Zone overlays into a 3x3 visual audit sheet."""
    tw, th = (360, 640) if is_vertical else (480, 270)
    timestamps = [min(0.08, dur_s * 0.02)] + [dur_s * (i / 9.2) for i in range(1, 9)]
    font = ImageFont.truetype(resolve_font("bold"), 18)
    pad = 16
    header_h = 54
    sheet = Image.new("RGB", (pad * 4 + tw * 3, header_h + pad * 4 + (th + 30) * 3), (15, 23, 42))
    sdraw = ImageDraw.Draw(sheet)
    sdraw.text((pad, 16), f"QC SHEET · {mp4_path.name} ({dur_s:.1f}s) — Red/Orange = UI Danger Zone | Green = Caption Safe", font=font, fill=(248, 250, 252))

    with tempfile.TemporaryDirectory() as tmpd:
        for idx, ts in enumerate(timestamps):
            fp = Path(tmpd) / f"f_{idx}.png"
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{ts:.3f}", "-i", str(mp4_path), "-frames:v", "1", str(fp)],
                check=False,
            )
            if not fp.exists():
                continue
            im = Image.open(fp).convert("RGBA").resize((tw, th), Image.Resampling.LANCZOS)
            ov = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
            od = ImageDraw.Draw(ov)
            if is_vertical:
                # Top system bar zone
                od.rectangle((0, 0, tw, int(th * 0.08)), fill=(239, 68, 68, 42))
                # Bottom YouTube title/channel zone
                od.rectangle((0, int(th * 0.83), tw, th), fill=(239, 68, 68, 48))
                # Right side Like/Comment/Share buttons zone
                od.rectangle((int(tw * 0.85), int(th * 0.45), tw, int(th * 0.83)), fill=(245, 158, 11, 55))
                # Green Caption Safe Box (Y=1296..1534 -> 0.675..0.80, X=48..916 -> 0.044..0.848)
                od.rectangle((int(tw * 0.044), int(th * 0.675), int(tw * 0.848), int(th * 0.802)), outline=(16, 185, 129, 210), width=2)
            im = Image.alpha_composite(im, ov).convert("RGB")
            r, c = divmod(idx, 3)
            x = pad + c * (tw + pad)
            y = header_h + pad + r * (th + 30 + pad)
            sheet.paste(im, (x, y))
            lbl = f"#{idx + 1} · t={ts:.2f}s" + (" (COVER)" if idx == 0 else "")
            sdraw.text((x, y + th + 5), lbl, font=font, fill=(203, 213, 225))

    sheet.save(out_png)
    return out_png


def evaluate_marketing_rubric(script: dict[str, Any], manifest: dict[str, Any], media: dict[str, Any]) -> dict[str, Any]:
    """100-Point Marketing, Retention, SEO & Channel-Growth Audit."""
    breakdown: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    scenes = script.get("scenes", [])
    timeline = manifest.get("timeline", [])
    dur_s = float(media["duration_s"])
    title = script.get("video_title", "")
    desc = script.get("video_description", "")

    is_long = script.get("format") == "long"

    # 1. Hook & Cover Stopping Power (25 pts)
    hook_pts = 0
    hook_text = scenes[0]["display_text"] if scenes else ""
    hook_dur = float(timeline[0]["dur_s"]) if timeline else 9.9
    max_hook = 18.0 if is_long else 6.0
    if hook_dur <= max_hook:
        hook_pts += 8
    else:
        warnings.append(f"Hook scene too slow ({hook_dur:.1f}s > {max_hook:.1f}s)")
    if not any(g in hook_text.lower() for g in ["xin chào", "chào các bạn", "chào mừng"]):
        hook_pts += 7
    else:
        warnings.append("Hook contains slow generic greeting ('Xin chào')")
    cov_src = (script.get("thumb_headline") if is_long else script.get("cover_headline")) or ""
    cov_words = len(cov_src.split())
    if 2 <= cov_words <= 6:
        hook_pts += 5
    else:
        warnings.append(f"Cover/Thumb headline word count={cov_words} (ideal 2-6)")
    if script.get("hook_id"):
        hook_pts += 5
    breakdown["hook_power"] = {"score": hook_pts, "max": 25}

    # 2. Retention Pacing & Visual Variety (20 pts)
    pace_pts = 0
    if is_long:
        if 105.0 <= dur_s <= 480.0:
            pace_pts += 10
        elif 75.0 <= dur_s <= 600.0:
            pace_pts += 6
            warnings.append(f"Long video duration {dur_s}s slightly outside sweet spot 105-480s")
        else:
            warnings.append(f"Long video duration {dur_s}s far from sweet spot")
    else:
        if 24.0 <= dur_s <= 48.0:
            pace_pts += 10
        elif 18.0 <= dur_s <= 58.0:
            pace_pts += 6
            warnings.append(f"Duration {dur_s}s slightly outside sweet spot 24-48s")
        else:
            warnings.append(f"Duration {dur_s}s far from Shorts sweet spot")
    total_words = sum(len(s.get("display_text", "").split()) for s in scenes)
    wpm = (total_words / max(1.0, dur_s)) * 60.0
    if 125 <= wpm <= 255:
        pace_pts += 5
    else:
        warnings.append(f"Speaking cadence {wpm:.0f} WPM outside ideal 125-255 WPM")
    unique_shots = len(set(manifest.get("shot_paths", [])))
    if unique_shots >= 3:
        pace_pts += 5
    else:
        warnings.append(f"Only {unique_shots} unique visuals (recommend >= 3)")
    breakdown["pacing_visual_variety"] = {"score": pace_pts, "max": 20, "wpm": round(wpm, 1), "unique_visuals": unique_shots}

    # 3. Readability, Natural Human Tone & Brand Hygiene (15 pts)
    read_pts = 15
    if "[" in desc and "]" in desc:
        read_pts -= 8
        warnings.append("Unfilled template bracket '[...]' detected in description!")
    if "@" in desc and "gmail.com" in desc.lower():
        read_pts -= 10
        warnings.append("PRIVACY ALERT: Personal email address found in video description!")
    if any(meta_leak in desc.lower() for meta_leak in ["mở đầu bằng", "kịch bản", "cảnh 1", "khung hook"]):
        read_pts -= 8
        warnings.append("META-PROMPT LEAK: Scriptwriting meta-text leaked into description!")
    all_spoken = " ".join(s.get("display_text", "") for s in scenes).lower()
    ai_cliches = [c for c in ["nâng tầm hiệu suất", "trong thế giới số", "khám phá ngay", "siêu đỉnh", "không thể tin nổi"] if c in all_spoken or c in title.lower()]
    if ai_cliches:
        read_pts -= 3
        warnings.append(f"AI-cliché phrasing detected: {ai_cliches}")
    if len(scenes) < 4:
        read_pts -= 5
        warnings.append("Fewer than 4 scenes")
    breakdown["readability_hygiene"] = {"score": max(0, read_pts), "max": 15}

    # 4. Engagement, CTA & Conversion Funnel (20 pts)
    eng_pts = 0
    cta_txt = scenes[-1]["display_text"] if scenes else ""
    pinned = script.get("pinned_comment", "")
    if "?" in cta_txt or "?" in pinned:
        eng_pts += 8
    else:
        warnings.append("Missing comment-bait question in CTA / pinned comment")
    if any(k in cta_txt.lower() for k in ["đăng ký", "lưu", "subscribe", "comment", "bình luận", "theo dõi", "mô tả", "bio", "dùng thử", "thử ngay", "cách nào", "bao nhiêu", "tranh luận", "team", "bạn chọn", "kỷ lục", "bạn đã", "bạn từng", "có đang"]):
        eng_pts += 6
    if "http" in desc or "Thao tác" in desc or "Phím tắt" in desc:
        eng_pts += 6
    else:
        warnings.append("Missing official link or actionable shortcut in description")
    breakdown["engagement_conversion"] = {"score": eng_pts, "max": 20}

    # 5. SEO & Algorithm Packaging (20 pts)
    seo_pts = 0
    if is_long:
        if 30 <= len(title) <= 95 and "#shorts" not in title.lower():
            seo_pts += 7
        else:
            warnings.append(f"Long title length={len(title)} or contains #Shorts")
        if "00:00" in desc:
            seo_pts += 4
        else:
            warnings.append("Long video missing 00:00 YouTube Chapters in description")
        if len(script.get("tags", [])) >= 8:
            seo_pts += 5
        if script.get("playlist"):
            seo_pts += 4
    else:
        if 25 <= len(title) <= 72 and "#shorts" in title.lower():
            seo_pts += 7
        else:
            warnings.append(f"Title length={len(title)} or missing #Shorts")
        if len(script.get("tags", [])) >= 8:
            seo_pts += 5
        if "#AppExtensionLab" in desc:
            seo_pts += 4
        if script.get("playlist"):
            seo_pts += 4
    breakdown["seo_packaging"] = {"score": seo_pts, "max": 20}

    total_score = sum(v["score"] for v in breakdown.values())
    grade = "A+" if total_score >= 92 else ("A" if total_score >= 85 else ("B" if total_score >= 75 else "NEEDS_FIX"))
    return {
        "total_score": total_score,
        "grade": grade,
        "passed": total_score >= 75,
        "breakdown": breakdown,
        "warnings": warnings,
    }


def run_stage_5(job_dir: Path) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    manifest = json.loads((job_dir / "media_manifest.json").read_text(encoding="utf-8"))
    mp4_path = job_dir / f"{script['job_id']}.mp4"
    if not mp4_path.exists():
        raise FileNotFoundError(f"Rendered MP4 not found: {mp4_path}")

    media = probe_media(mp4_path)
    loud = measure_loudness(mp4_path)
    is_vert = script.get("format", "short") == "short"
    qc_sheet = build_contact_sheet(mp4_path, media["duration_s"], job_dir / "qc_sheet_3x3.png", is_vertical=is_vert)

    tech_issues: list[str] = []
    exp_w, exp_h = (1080, 1920) if is_vert else (1920, 1080)
    if (media["width"], media["height"]) != (exp_w, exp_h):
        tech_issues.append(f"Resolution mismatch: {media['width']}x{media['height']} != {exp_w}x{exp_h}")
    if media["video_codec"] != "h264" or media["pix_fmt"] != "yuv420p":
        tech_issues.append(f"Codec/pix_fmt non-standard: {media['video_codec']}/{media['pix_fmt']}")
    if not media["is_cfr"]:
        tech_issues.append(f"Non-CFR frame rate: {media['r_fps']} vs {media['avg_fps']}")
    lufs = loud.get("integrated_lufs")
    if lufs is not None and not (-18.5 <= lufs <= -11.0):
        tech_issues.append(f"Loudness outside YouTube sweet spot: {lufs} LUFS")
    if media["size_mb"] > 90:
        tech_issues.append(f"File too large: {media['size_mb']} MB")

    tech_passed = len(tech_issues) == 0
    mkt = evaluate_marketing_rubric(script, manifest, media)
    overall_pass = tech_passed and mkt["passed"]

    report = {
        "stage": "05_qc_and_mkt_audit",
        "job_id": script["job_id"],
        "overall_passed": overall_pass,
        "tech_qc": {"passed": tech_passed, "media": media, "loudness": loud, "issues": tech_issues},
        "marketing_audit": mkt,
        "qc_sheet_path": str(qc_sheet),
    }
    (job_dir / "qc_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    upsert_video_record(
        {
            "job_id": script["job_id"],
            "tech_qc_passed": tech_passed,
            "mkt_score": mkt["total_score"],
            "qc_report": report,
            "status": "qc_passed" if overall_pass else "qc_failed",
        }
    )
    export_git_registries()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 5: Technical QC + 100-Point Marketing Audit")
    parser.add_argument("--job-dir", type=str, required=True)
    args = parser.parse_args()
    res = run_stage_5(Path(args.job_dir))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if not res["overall_passed"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
