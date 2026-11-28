"""Stage 7 — Closed-Loop YouTube Growth Analytics, Voice A/B Tracker & Instant Comment Watcher.

Standalone CLI:
    python -m pipeline.07_analytics_feedback
    python -m pipeline.07_analytics_feedback --check-comments
    python -m pipeline.07_analytics_feedback --no-notify
"""
from __future__ import annotations

import argparse
import base64
import importlib
import json
import os
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .common import CHANNEL_NAME, GROWTH_INSIGHTS_PATH, HUB_URL, REGISTRY_VIDEOS_JSON, STATE_DIR

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

VN_TZ = timezone(timedelta(hours=7))


def _load_yt_client() -> Any:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    scopes = [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube",
    ]
    raw = os.environ.get("YT_OAUTH_TOKEN_B64", "").strip()
    if raw:
        tok_path = Path(tempfile.gettempdir()) / "yt_oauth_analytics.json"
        tok_path.write_bytes(base64.b64decode(raw))
    else:
        tok_path = STATE_DIR / "yt_oauth_token.json"

    if not tok_path.exists():
        raise FileNotFoundError("Thiếu YT_OAUTH_TOKEN_B64 hoặc state/yt_oauth_token.json.")

    creds = Credentials.from_authorized_user_file(str(tok_path), scopes)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        tok_path.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def _fetch_latest_comment_snippet(yt: Any, video_id: str) -> str:
    """Optionally fetch latest comment text if OAuth token has youtube.force-ssl scope."""
    try:
        res = yt.commentThreads().list(part="snippet", videoId=video_id, order="time", maxResults=2).execute()
        lines = []
        for it in res.get("items", []):
            sn = it["snippet"]["topLevelComment"]["snippet"]
            lines.append(f'   └ {sn.get("authorDisplayName", "User")}: "{sn.get("textDisplay", "")[:120]}"')
        return "\n".join(lines)
    except Exception:
        return ""


def run_analytics_feedback(notify: bool = True, comments_only: bool = False) -> dict[str, Any]:
    yt = _load_yt_client()
    prev_insights: dict[str, Any] = {}
    if GROWTH_INSIGHTS_PATH.exists():
        try:
            prev_insights = json.loads(GROWTH_INSIGHTS_PATH.read_text(encoding="utf-8"))
        except Exception:
            prev_insights = {}
    prev_cmt_map: dict[str, int] = dict(prev_insights.get("last_comment_counts") or {})

    ch_items = yt.channels().list(part="snippet,statistics", mine=True).execute().get("items", [])
    ch_stats = ch_items[0]["statistics"] if ch_items else {}

    reg_videos: list[dict[str, Any]] = []
    if REGISTRY_VIDEOS_JSON.exists():
        reg_videos = json.loads(REGISTRY_VIDEOS_JSON.read_text(encoding="utf-8"))

    by_vid = {v["youtube_video_id"]: v for v in reg_videos if v.get("youtube_video_id")}
    vid_ids = list(by_vid.keys())

    metrics: list[dict[str, Any]] = []
    new_comments_found: list[dict[str, Any]] = []
    cur_cmt_map: dict[str, int] = dict(prev_cmt_map)

    for i in range(0, len(vid_ids), 50):
        chunk = vid_ids[i : i + 50]
        resp = yt.videos().list(part="snippet,statistics,status", id=",".join(chunk)).execute()
        for item in resp.get("items", []):
            vid_id = item["id"]
            st = item.get("statistics", {})
            status = item.get("status", {})
            if status.get("privacyStatus") != "public":
                continue
            views = int(st.get("viewCount", 0))
            likes = int(st.get("likeCount", 0))
            comments = int(st.get("commentCount", 0))
            reg = by_vid.get(vid_id, {})
            eng_rate = round(((likes + comments * 3) / max(1, views)) * 100.0, 2)
            title = item["snippet"].get("title", reg.get("title", ""))

            prev_c = int(prev_cmt_map.get(vid_id, 0))
            if comments > prev_c:
                new_comments_found.append(
                    {
                        "video_id": vid_id,
                        "title": title,
                        "delta": comments - prev_c,
                        "total": comments,
                        "views": views,
                        "studio_url": f"https://studio.youtube.com/video/{vid_id}/comments",
                        "snippet": _fetch_latest_comment_snippet(yt, vid_id),
                    }
                )
            cur_cmt_map[vid_id] = comments

            metrics.append(
                {
                    "video_id": vid_id,
                    "title": title,
                    "format": reg.get("format", "short"),
                    "pillar": reg.get("pillar", "apps"),
                    "hook_id": reg.get("hook_id", ""),
                    "voice_id": reg.get("voice_id", ""),
                    "views": views,
                    "likes": likes,
                    "comments": comments,
                    "eng_rate": eng_rate,
                    "published_at": item["snippet"].get("publishedAt", ""),
                }
            )

    metrics.sort(key=lambda x: (x["views"], x["likes"] + x["comments"]), reverse=True)

    hook_buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    pillar_buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    voice_buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in metrics:
        if m["hook_id"] and m["format"] == "short":
            hook_buckets[m["hook_id"]].append(m)
        if m["pillar"]:
            pillar_buckets[m["pillar"]].append(m)
        if m["voice_id"] and m["format"] == "short":
            voice_buckets[m["voice_id"]].append(m)

    top_hooks = sorted(
        [
            {
                "hook_id": hk,
                "videos": len(rows),
                "avg_views": round(sum(r["views"] for r in rows) / len(rows), 1),
                "avg_eng": round(sum(r["eng_rate"] for r in rows) / len(rows), 2),
            }
            for hk, rows in hook_buckets.items()
        ],
        key=lambda x: (x["avg_views"], x["avg_eng"]),
        reverse=True,
    )

    top_pillars = sorted(
        [
            {
                "pillar": pl,
                "videos": len(rows),
                "avg_views": round(sum(r["views"] for r in rows) / len(rows), 1),
                "total_views": sum(r["views"] for r in rows),
            }
            for pl, rows in pillar_buckets.items()
        ],
        key=lambda x: x["avg_views"],
        reverse=True,
    )

    top_voices = sorted(
        [
            {
                "voice_id": vid,
                "videos": len(rows),
                "avg_views": round(sum(r["views"] for r in rows) / len(rows), 1),
                "avg_eng": round(sum(r["eng_rate"] for r in rows) / len(rows), 2),
            }
            for vid, rows in voice_buckets.items()
        ],
        key=lambda x: (x["avg_views"], x["avg_eng"]),
        reverse=True,
    )

    now_vn = datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M GMT+7")
    insights = {
        "updated_at": now_vn,
        "channel_stats": {
            "subscribers": int(ch_stats.get("subscriberCount", 0)),
            "total_views": int(ch_stats.get("viewCount", 0)),
            "public_videos": len(metrics),
            "total_views_tracked": sum(m["views"] for m in metrics),
        },
        "last_comment_counts": cur_cmt_map,
        "new_comments_detected": len(new_comments_found),
        "top_hooks": top_hooks,
        "top_pillars": top_pillars,
        "top_voices": top_voices,
        "top_videos": metrics[:10],
        "all_public_metrics": metrics,
    }
    GROWTH_INSIGHTS_PATH.write_text(json.dumps(insights, ensure_ascii=False, indent=2), encoding="utf-8")

    s6 = importlib.import_module("pipeline.06_publish_and_notify")

    # Instant Golden-Hour Comment Alert via Telegram!
    if notify and new_comments_found:
        c_lines = []
        for nc in new_comments_found:
            sn_block = f"\n{nc['snippet']}" if nc.get("snippet") else ""
            c_lines.append(
                f"• +{nc['delta']} bình luận mới (tổng {nc['total']} | {nc['views']:,} views)\n"
                f"  Video: {nc['title'][:64]}\n"
                f"  👉 Trả lời ngay: {nc['studio_url']}{sn_block}"
            )
        s6.send_telegram_alert(
            f"💬 CẢNH BÁO BÌNH LUẬN MỚI (GIỜ VÀNG) — {CHANNEL_NAME}\n"
            + "\n\n".join(c_lines)
            + "\n\n⚡ Trả lời sớm + thả tim giúp kéo người xem quay lại & kích đề xuất mạnh!"
        )

    if notify and not comments_only:
        top_lines = "\n".join(
            f"  {idx+1}. {v['title'][:46]} — {v['views']:,} views | {v['likes']} likes | {v['comments']} cmt"
            for idx, v in enumerate(metrics[:5])
        ) or "  (Chưa có video công khai đủ dữ liệu)"
        hook_line = ", ".join(f"{h['hook_id']} ({h['avg_views']} views/vid)" for h in top_hooks[:3]) or "Đang thu thập"
        pillar_line = ", ".join(f"{p['pillar']} ({p['avg_views']} views/vid)" for p in top_pillars[:3]) or "Đang thu thập"
        voice_line = ", ".join(f"{v['voice_id'].replace('vi-VN-','').replace('Neural','')} ({v['avg_views']} views)" for v in top_voices[:2]) or "Đang test A/B"
        msg = (
            f"📊 BÁO CÁO TĂNG TRƯỞNG — {CHANNEL_NAME}\n"
            f"• Thời điểm: {now_vn}\n"
            f"• Subscribers: {insights['channel_stats']['subscribers']:,} | Tổng views công khai: {insights['channel_stats']['total_views_tracked']:,} ({len(metrics)} videos)\n\n"
            f"🏆 Top video hiệu quả nhất:\n{top_lines}\n\n"
            f"🎯 Tự động tối ưu tuần tới:\n"
            f"• Hook ưu tiên: {hook_line}\n"
            f"• Trụ cột mạnh nhất: {pillar_line}\n"
            f"• A/B Giọng đọc: {voice_line}\n"
            f"• Tool Hub: {HUB_URL}"
        )
        s6.send_telegram_alert(msg)

    return insights


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 7: Weekly YouTube Analytics, Voice A/B & Instant Comment Alerts")
    parser.add_argument("--no-notify", action="store_true")
    parser.add_argument("--check-comments", action="store_true", help="Only send Telegram alert if new comments appeared")
    args = parser.parse_args()
    res = run_analytics_feedback(notify=not args.no_notify, comments_only=args.check_comments)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
