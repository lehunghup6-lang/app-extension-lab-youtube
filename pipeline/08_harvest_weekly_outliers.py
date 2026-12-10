"""Stage 8 — Weekly Self-Evolving Zero-Quota Outlier Radar & Pre-YouTube Tech Harvester (v2).

Implements `YOUTUBE_IDEA_MINING_PLAYBOOK.md` natively for App & Extension Lab (0 YouTube API units!):
  - TIER 1A (Watchlist RSS Outlier Scanner): Scans every channel in `state/outlier_watchlist.json`
    via public Atom RSS (`<media:statistics views="..."/>`), computes exact channel median &
    `outlier_ratio = views / max(median, 1500)`, detects >= 2.2x breakouts within 45 days.
  - TIER 1B (Global + VN Unknown-Channel Discovery + Self-Evolving Watchlist): Rotates 24 viral
    tech/PC/Chrome/AI/Fun-Fact search queries on YouTube Search (`This Month`), discovers brand-new
    small/mid breakout channels outside the watchlist, verifies true outlier ratio via RSS (>= 2.5x
    or >= 150k views), promotes up to 5 fresh breakout channels/week into `state/outlier_watchlist.json`,
    and prunes oldest cold channels above 48 so the radar NEVER goes stale!
  - TIER 2 (Pre-YouTube Tech & Security Leads — Beat VN competitors by 1-4 weeks!): Concurrently
    harvests How-To Geek, BleepingComputer, MakeUseOf, Lifehacker + top weekly Reddit
    (`r/Windows11`, `r/software`, `r/chrome`, `r/internetisbeautiful`).
  - UNIFIED GEMINI 4-AXIS ORIGINAL REMIX: Applies the 4-Axis Remix (Adjacent Tool, YOU/Warning,
    Myth/Tech Fun Fact, Free Paid-Killer) + 5-Point 30s Filter -> 3-layer dedup -> strict AI Viral
    Gatekeeper (`01b_viral_idea_scorer.py`, >= 82/100) -> Telegram weekly radar report.

Standalone CLI:
    python -m pipeline.08_harvest_weekly_outliers --count 16 --notify
    python -m pipeline.08_harvest_weekly_outliers --count 12
"""
from __future__ import annotations

import argparse
import concurrent.futures
import html
import importlib
import json
import math
import os
import re
import statistics
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from .common import GEMINI_MODELS, PILLAR_PLAYLISTS, STATE_DIR, load_gemini_keys
from .dedup_store import add_item_dedup, export_git_registries, get_all_titles, init_store
from .seed_multiyear_bank import export_master_csv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

OUTLIER_WATCHLIST_JSON = STATE_DIR / "outlier_watchlist.json"
WEEKLY_OUTLIERS_REPORT_JSON = STATE_DIR / "weekly_outliers_report.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/134.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
}
RSS_HEADERS = {"User-Agent": "AppExtensionLabOutlierRadar/2.0 (https://appextensionlab.pages.dev)"}
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "m": "http://search.yahoo.com/mrss/",
}
VALID_PILLARS = tuple(PILLAR_PLAYLISTS.keys())
MAX_WATCHLIST_CHANNELS = 48

# 24 rotating global + VN tech discovery queries (6 picked each week by ISO week number!)
GLOBAL_DISCOVERY_QUERIES: list[tuple[str, str]] = [
    ("chrome extensions you didn't know", "extensions"),
    ("free alternative to paid software", "apps"),
    ("windows 11 hidden setting you must change", "pc_tips"),
    ("websites that feel illegal to know", "extensions"),
    ("stop using this software windows", "apps"),
    ("ai tools nobody knows about free", "ai_tools"),
    ("why computers can't weird tech fact", "pc_tips"),
    ("pc tips and tricks nobody knows", "pc_tips"),
    ("best open source windows apps", "apps"),
    ("chrome hidden feature hack", "extensions"),
    ("free ai website replaces paid", "ai_tools"),
    ("mẹo máy tính ít người biết", "pc_tips"),
    ("tiện ích chrome miễn phí cực hay", "extensions"),
    ("thay thế phần mềm trả phí miễn phí", "apps"),
    ("công cụ ai miễn phí dân văn phòng", "ai_tools"),
    ("sự thật về máy tính windows ít ai biết", "pc_tips"),
    ("windows shortcut saves hours", "pc_tips"),
    ("browser extension productivity 2026", "extensions"),
    ("free software better than adobe", "apps"),
    ("google chrome speed up ram trick", "extensions"),
    ("laptop battery myth truth tech", "pc_tips"),
    ("cybersecurity warning malware browser", "extensions"),
    ("hidden windows command prompt trick", "pc_tips"),
    ("cảnh báo lừa đảo virus máy tính", "apps"),
]

# Reject hardware unboxings, gaming, politics, music, finance spam during discovery
DISCOVERY_REJECT_TOKENS = (
    "election", "trump", "biden", "putin", "israel", "gaza", "ukraine", "politics",
    "crypto", "bitcoin", "forex", "stock market", "minecraft", "roblox", "fortnite",
    "valorant", "gta", "gameplay", "fps boost gaming", "unboxing", "camera test",
    "iphone 16", "iphone 17", "galaxy s25", "galaxy s26", "music video", "lyrics",
    "movie recap", "asmr", "mukbang", "prank", "haul", "makeup", "celebrity",
    "drama", "podcast clip", "nfl", "nba", "football", "soccer", "anime",
)

# Pre-YouTube official zero-rate-limit Tech, Security & PC Tip feeds (beat VN YouTubers by 1-4 weeks!)
PRE_YOUTUBE_TECH_FEEDS: list[tuple[str, str, str]] = [
    ("Ghacks_Tech", "https://www.ghacks.net/feed/", "pc_tips"),
    ("BleepingComputer", "https://www.bleepingcomputer.com/feed/", "extensions"),
    ("ArsTechnica", "https://feeds.arstechnica.com/arstechnica/technology-lab", "apps"),
    ("HowToGeek", "https://www.howtogeek.com/feed/", "pc_tips"),
    ("MakeUseOf", "https://www.makeuseof.com/feed/", "apps"),
    ("Lifehacker", "https://lifehacker.com/rss", "pc_tips"),
]

REDDIT_TECH_SUBS: list[tuple[str, str, int]] = [
    ("Windows11", "pc_tips", 220),
    ("software", "apps", 180),
    ("chrome", "extensions", 120),
    ("internetisbeautiful", "ai_tools", 400),
]


def _parse_iso_dt(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except Exception:
        return None


def _parse_human_views(txt: str) -> int:
    s = (txt or "").lower().replace(",", "").strip()
    # Handle English ("1.2M views", "450K views") and Vietnamese ("1,2 Tr lượt xem", "450 N lượt xem")
    m = re.search(r"([\d.]+)\s*([kmb])?\s*view", s)
    if m:
        val = float(m.group(1))
        u = m.group(2)
        if u == "m":
            val *= 1_000_000
        elif u == "k":
            val *= 1_000
        elif u == "b":
            val *= 1_000_000_000
        return int(val)
    m_vi = re.search(r"([\d.,]+)\s*(tr|n|tỷ)?\s*lượt xem", s)
    if m_vi:
        val = float(m_vi.group(1).replace(",", "."))
        u = m_vi.group(2) or ""
        if u == "tr":
            val *= 1_000_000
        elif u == "n":
            val *= 1_000
        elif u == "tỷ":
            val *= 1_000_000_000
        return int(val)
    return 0


def _is_clean_tech_candidate(title: str, channel_name: str = "") -> bool:
    comb = f"{title} {channel_name}".lower()
    if not title or len(title) < 12:
        return False
    if any(bad in comb for bad in DISCOVERY_REJECT_TOKENS):
        return False
    # Allow Latin + Vietnamese characters; filter out unrelated Cyrillic/CJK/Arabic spam
    ok_chars = sum(1 for c in title if ord(c) < 0x0250 or (0x1E00 <= ord(c) <= 0x1EFF) or c in "—–“”’•…")
    return (ok_chars / max(1, len(title))) >= 0.80


# ==================== TIER 1A: WATCHLIST RSS OUTLIER SCANNER ====================

def _scan_one_channel(ch: dict[str, Any], max_age_days: int = 45) -> list[dict[str, Any]]:
    cid = ch.get("channel_id", "").strip()
    if not cid:
        return []
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    try:
        r = requests.get(url, headers=RSS_HEADERS, timeout=12)
        if r.status_code != 200 or "<entry>" not in r.text:
            return []
        root = ET.fromstring(r.text)
    except Exception:
        return []

    now = datetime.now(timezone.utc)
    entries: list[dict[str, Any]] = []
    for e in root.findall("a:entry", NS):
        vid = (e.findtext("yt:videoId", "", NS) or "").strip()
        title = re.sub(r"\s+", " ", (e.findtext("a:title", "", NS) or "")).strip()
        pub_raw = (e.findtext("a:published", "", NS) or "").strip()
        pub_dt = _parse_iso_dt(pub_raw)
        st = e.find("m:group/m:community/m:statistics", NS)
        views = int(st.attrib.get("views", "0")) if (st is not None and st.attrib.get("views", "").isdigit()) else 0
        if not vid or not title or not _is_clean_tech_candidate(title, ch.get("name", "")):
            continue
        age_days = max(0.1, (now - pub_dt).total_seconds() / 86400.0) if pub_dt else 999.0
        entries.append(
            {
                "video_id": vid,
                "title": title,
                "views": views,
                "published": pub_raw,
                "age_days": round(age_days, 1),
                "channel_id": cid,
                "channel_name": ch.get("name", ""),
                "pillar_hint": ch.get("pillar_hint", "pc_tips"),
                "format_focus": ch.get("format_focus", "shorts"),
            }
        )

    if len(entries) < 3:
        return []
    view_vals = [x["views"] for x in entries if x["views"] > 0]
    if not view_vals:
        return []
    median_v = max(1500.0, float(statistics.median(view_vals)))

    outliers: list[dict[str, Any]] = []
    for x in entries:
        if x["age_days"] > max_age_days:
            continue
        ratio = round(x["views"] / median_v, 2)
        if ratio >= 2.2 or x["views"] >= 200_000:
            x["channel_median_views"] = int(median_v)
            x["outlier_ratio"] = ratio
            x["breakout_score"] = round(min(ratio, 80.0) * math.log10(max(x["views"], 1000)), 2)
            outliers.append(x)
    return outliers


def scan_watchlist_outliers(max_age_days: int = 45) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not OUTLIER_WATCHLIST_JSON.exists():
        return [], {}
    wl = json.loads(OUTLIER_WATCHLIST_JSON.read_text(encoding="utf-8"))
    channels = wl.get("channels") or []
    all_outliers: list[dict[str, Any]] = []
    active_cids: set[str] = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(_scan_one_channel, ch, max_age_days) for ch in channels]
        for f in concurrent.futures.as_completed(futs):
            try:
                res = f.result()
                for o in res:
                    active_cids.add(o["channel_id"])
                all_outliers.extend(res)
            except Exception:
                continue
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for ch in channels:
        if ch.get("channel_id") in active_cids:
            ch["last_breakout_at"] = today_str
    all_outliers.sort(key=lambda x: (x["breakout_score"], x["views"]), reverse=True)
    return all_outliers, wl


# ==================== TIER 1B: GLOBAL + VN UNKNOWN-CHANNEL DISCOVERY ====================

def _resolve_channel_from_vid(vid: str) -> tuple[str, str] | None:
    try:
        r = requests.get(
            f"https://www.youtube.com/watch?v={vid}",
            headers=HEADERS,
            cookies={"CONSENT": "YES+cb", "PREF": "hl=en&gl=US"},
            timeout=10,
        )
        if r.status_code != 200:
            return None
        m_id = re.search(r'"channelId":"(UC[a-zA-Z0-9_-]{20,26})"', r.text)
        m_nm = re.search(r'"author":"([^"]+)"', r.text)
        if m_id:
            return m_id.group(1), (m_nm.group(1) if m_nm else "")
    except Exception:
        pass
    return None


def _search_youtube_global(query: str, pillar_hint: str) -> list[dict[str, Any]]:
    """Search YouTube (This Month, 0 API units) for both Long-form & Shorts tech breakouts."""
    url = f"https://www.youtube.com/results?search_query={requests.utils.quote(query)}&sp=EgIIBA%3D%3D"
    try:
        r = requests.get(
            url,
            headers=HEADERS,
            cookies={"CONSENT": "YES+cb", "PREF": "hl=en&gl=US"},
            timeout=14,
        )
        if r.status_code != 200:
            return []
        m = re.search(r"var ytInitialData = (\{.*?\});</script>", r.text)
        if not m:
            return []
        data = json.loads(m.group(1))
    except Exception:
        return []

    found: list[dict[str, Any]] = []

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            if "videoRenderer" in obj:
                vr = obj["videoRenderer"]
                vid = vr.get("videoId", "")
                title = "".join(x.get("text", "") for x in vr.get("title", {}).get("runs", [])).strip()
                vt = vr.get("viewCountText", {}).get("simpleText", "") or "".join(
                    x.get("text", "") for x in vr.get("viewCountText", {}).get("runs", [])
                )
                views = _parse_human_views(vt)
                ot = (vr.get("ownerText", {}).get("runs") or [{}])[0]
                ch_name = (ot.get("text") or "").strip()
                cid = ot.get("navigationEndpoint", {}).get("browseEndpoint", {}).get("browseId", "")
                if vid and cid and views >= 20_000 and _is_clean_tech_candidate(title, ch_name):
                    found.append(
                        {
                            "video_id": vid,
                            "channel_id": cid,
                            "channel_name": ch_name,
                            "title": title,
                            "views": views,
                            "pillar_hint": pillar_hint,
                            "format_focus": "long",
                            "query": query,
                        }
                    )
            if "shortsLockupViewModel" in obj:
                sl = obj["shortsLockupViewModel"]
                vid = sl.get("onTap", {}).get("innertubeCommand", {}).get("reelWatchEndpoint", {}).get("videoId", "")
                ov = sl.get("overlayMetadata", {})
                title = (ov.get("primaryText", {}).get("content") or "").strip()
                vt = (ov.get("secondaryText", {}).get("content") or "").strip()
                views = _parse_human_views(vt)
                if vid and views >= 30_000 and _is_clean_tech_candidate(title):
                    found.append(
                        {
                            "video_id": vid,
                            "channel_id": "",
                            "channel_name": "",
                            "title": title,
                            "views": views,
                            "pillar_hint": pillar_hint,
                            "format_focus": "shorts",
                            "query": query,
                        }
                    )
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for x in obj:
                walk(x)

    walk(data)
    return found


def discover_new_breakout_channels(
    watchlist_meta: dict[str, Any],
    *,
    num_queries: int = 6,
    max_promote: int = 5,
    max_age_days: int = 45,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Tier 1B: Discover unknown breakout tech channels & evolve `state/outlier_watchlist.json` automatically."""
    existing_channels = watchlist_meta.get("channels") or []
    known_cids = {c.get("channel_id") for c in existing_channels if c.get("channel_id")}

    iso_week = datetime.now(timezone.utc).isocalendar().week
    n_q = len(GLOBAL_DISCOVERY_QUERIES)
    start_idx = ((iso_week - 1) * num_queries) % n_q
    selected_queries = [GLOBAL_DISCOVERY_QUERIES[(start_idx + i) % n_q] for i in range(num_queries)]

    raw_candidates: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(_search_youtube_global, q, p) for q, p in selected_queries]
        for f in concurrent.futures.as_completed(futs):
            try:
                raw_candidates.extend(f.result())
            except Exception:
                continue

    raw_candidates.sort(key=lambda x: x["views"], reverse=True)
    to_check: list[dict[str, Any]] = []
    seen_new_cids: set[str] = set()
    shorts_resolved = 0

    for cand in raw_candidates:
        if len(to_check) >= 18:
            break
        cid = cand.get("channel_id", "")
        if not cid:
            if shorts_resolved >= 10:
                continue
            res = _resolve_channel_from_vid(cand["video_id"])
            shorts_resolved += 1
            if not res:
                continue
            cid, author = res
            cand["channel_id"] = cid
            cand["channel_name"] = author
            if not _is_clean_tech_candidate(cand["title"], author):
                continue
        if cid in known_cids or cid in seen_new_cids:
            continue
        seen_new_cids.add(cid)
        to_check.append(cand)

    discovered_outliers: list[dict[str, Any]] = []
    promoted_channels: list[dict[str, Any]] = []
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _validate_unknown(c: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        ch_stub = {
            "channel_id": c["channel_id"],
            "name": c["channel_name"],
            "pillar_hint": c["pillar_hint"],
            "format_focus": c["format_focus"],
        }
        return c, _scan_one_channel(ch_stub, max_age_days=max_age_days)

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(_validate_unknown, c) for c in to_check]
        for f in concurrent.futures.as_completed(futs):
            try:
                cand, ch_outliers = f.result()
            except Exception:
                continue
            if not ch_outliers:
                continue
            clean_outs = [o for o in ch_outliers if _is_clean_tech_candidate(o["title"], o["channel_name"])]
            if not clean_outs:
                continue
            best = max(clean_outs, key=lambda x: (x["breakout_score"], x["views"]))
            if best["outlier_ratio"] >= 2.5 or best["views"] >= 150_000:
                best["newly_discovered_channel"] = True
                discovered_outliers.append(best)
                if len(promoted_channels) < max_promote:
                    promoted_channels.append(
                        {
                            "channel_id": cand["channel_id"],
                            "name": cand["channel_name"] or best["channel_name"],
                            "pillar_hint": cand["pillar_hint"],
                            "format_focus": cand["format_focus"],
                            "seed_outlier_title": best["title"],
                            "discovered_via": "global_search",
                            "discovered_at": today_str,
                            "last_breakout_at": today_str,
                        }
                    )

    discovered_outliers.sort(key=lambda x: (x["breakout_score"], x["views"]), reverse=True)

    if promoted_channels and watchlist_meta:
        existing_channels.extend(promoted_channels)
        if len(existing_channels) > MAX_WATCHLIST_CHANNELS:
            existing_channels.sort(
                key=lambda c: (c.get("last_breakout_at") or "2000-01-01", c.get("discovered_at") or "2026-12-02"),
                reverse=True,
            )
            watchlist_meta["channels"] = existing_channels[:MAX_WATCHLIST_CHANNELS]
        else:
            watchlist_meta["channels"] = existing_channels
        watchlist_meta["updated_at"] = today_str
        OUTLIER_WATCHLIST_JSON.write_text(json.dumps(watchlist_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return discovered_outliers, promoted_channels


# ==================== TIER 2: PRE-YOUTUBE TECH & SECURITY LEADS ====================

def _strip_html(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", html.unescape(txt)).strip()


def _fetch_one_rss_feed(name: str, url: str, pillar_hint: str, limit: int = 7) -> list[dict[str, Any]]:
    try:
        r = requests.get(url, headers=HEADERS, timeout=14)
        if r.status_code != 200:
            return []
        root = ET.fromstring(r.text)
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
    for el in items:
        if len(out) >= limit:
            break
        title = _strip_html(el.findtext("title") or el.findtext("{http://www.w3.org/2005/Atom}title") or "")
        desc = _strip_html(el.findtext("description") or el.findtext("{http://www.w3.org/2005/Atom}summary") or "")[:240]
        if len(title) < 18 or not _is_clean_tech_candidate(title):
            continue
        out.append({"source": name, "pillar_hint": pillar_hint, "title": title, "summary": desc})
    return out


def _fetch_reddit_top(sub: str, pillar_hint: str, min_ups: int = 180, limit: int = 6) -> list[dict[str, Any]]:
    try:
        r = requests.get(
            f"https://www.reddit.com/r/{sub}/top.json?t=week&limit=20",
            headers={"User-Agent": "AppExtensionLabRadar/2.0"},
            timeout=12,
        )
        if r.status_code != 200:
            return []
        children = (r.json().get("data") or {}).get("children") or []
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    for ch in children:
        d = ch.get("data") or {}
        if d.get("stickied") or d.get("over_18") or int(d.get("ups", 0)) < min_ups:
            continue
        title = (d.get("title") or "").strip()
        if not _is_clean_tech_candidate(title):
            continue
        out.append(
            {
                "source": f"r/{sub}",
                "pillar_hint": pillar_hint,
                "title": title[:140],
                "summary": f"({d.get('ups')} upvotes) {(d.get('selftext') or '')[:180]}".strip(),
                "url": d.get("url_overridden_by_dest", ""),
            }
        )
        if len(out) >= limit:
            break
    return out


def harvest_pre_youtube_leads() -> list[dict[str, Any]]:
    """Tier 2: Pull fresh Pre-YouTube leads via unified trusted_sources (Zero-VPN Reddit ArcticShift+PullPush + 6 VN Tech Press + 11 Global Security/Tech Press)!"""
    from .trusted_sources import harvest_all_trusted_leads

    pools = harvest_all_trusted_leads(reddit_per_sub=4, vn_per_feed=5, global_per_feed=4)
    # Interleave evenly so Gemini sees balanced signal from Reddit + VN Press + Global Security/Tech Press!
    return pools["reddit"][:12] + pools["vn_press"][:12] + pools["global_press"][:12]


# ==================== UNIFIED GEMINI 4-AXIS ORIGINAL REMIX ====================

def synthesize_original_topics(
    watchlist_outliers: list[dict[str, Any]],
    discovered_outliers: list[dict[str, Any]],
    pre_youtube_leads: list[dict[str, Any]],
    watchlist_meta: dict[str, Any],
    count: int = 16,
) -> list[dict[str, Any]]:
    keys = load_gemini_keys()
    if not keys:
        return []

    sig_wl = [
        {"title": o["title"], "channel": o["channel_name"], "views": o["views"], "outlier_x": f"{o['outlier_ratio']}x"}
        for o in watchlist_outliers[:12]
    ]
    sig_new = [
        {"title": o["title"], "channel": o["channel_name"], "views": o["views"], "outlier_x": f"{o['outlier_ratio']}x"}
        for o in discovered_outliers[:8]
    ]
    sig_pre = [
        {"source": x["source"], "pillar_hint": x["pillar_hint"], "title": x["title"], "summary": x["summary"][:160]}
        for x in pre_youtube_leads[:34]
    ]
    from .dedup_store import get_conn
    with get_conn() as conn:
        existing = [
            r["title"]
            for r in conn.execute(
                "SELECT title FROM items WHERE status IN ('new', 'uploaded', 'rendered', 'scripted') ORDER BY priority DESC, id DESC LIMIT 280"
            ).fetchall()
            if r["title"]
        ]
    patterns = watchlist_meta.get("title_patterns") or {}

    prompt = f"""Bạn là Giám đốc Nghiên cứu Ý tưởng Viral cho kênh YouTube công nghệ tiếng Việt "App & Extension Lab" (khán giả đại chúng VN: dân văn phòng, sinh viên, người dùng Windows/Chrome/Laptop phổ thông).

Hãy kết hợp ĐỒNG THỜI 3 LUỒNG TÍN HIỆU THỰC TẾ dưới đây để tạo ra ĐÚNG {count} ý tưởng YouTube Shorts tiếng Việt NGUYÊN BẢN 100%, dễ viral 50K–500K views:

LUỒNG 1 — OUTLIERS BÙNG NỔ TỪ WATCHLIST (vượt 2.2x – 100x trung vị kênh):
{json.dumps(sig_wl, ensure_ascii=False)}

LUỒNG 2 — KÊNH NHỎ/MỚI VỪA BỨT PHÁ ĐƯỢC PHÁT HIỆN TOÀN CẦU TUẦN NÀY:
{json.dumps(sig_new, ensure_ascii=False)}

LUỒNG 3 — TIN/CÔNG CỤ TIỀN-YOUTUBE MỚI NÓNG (Reddit ArcticShift/PullPush + 6 báo công nghệ VN: Quản Trị Mạng/AnonyViet/GenK/VnExpress/Tinh tế + 11 trang bảo mật/công nghệ quốc tế: Malwarebytes/The Hacker News/Krebs/Windows Latest/gHacks/AlternativeTo/9to5Google/Ars Technica/It's FOSS — ĐI TRƯỚC ĐỐI THỦ VN 1–4 TUẦN!):
{json.dumps(sig_pre, ensure_ascii=False)}

KHUÔN TIÊU ĐỀ CTR CAO ĐÃ KIỂM CHỨNG:
{json.dumps(patterns, ensure_ascii=False)}

DANH SÁCH CHỦ ĐỀ ĐÃ CÓ TRONG KHO (TUYỆT ĐỐI KHÔNG TRÙNG LẶP HAY VIẾT LẠI Ý CŨ):
{chr(10).join('- ' + t for t in existing[:240])}

ÁP DỤNG CÔNG THỨC BIẾN HÓA 4 TRỤC & BỘ LỌC 30 GIÂY (BẮT BUỘC):
- ~50% khai thác trực tiếp Luồng 3 (cảnh báo bảo mật mới, tính năng ẩn Windows/Chrome mới, công cụ miễn phí mới nổi) trước khi kênh VN khác làm.
- ~50% biến hóa theo 4 Trục từ DNA bùng nổ của Luồng 1 & 2 (KHÔNG copy nguyên xi video đối thủ!):
  1. Đổi công cụ/đối tượng liền kề (Adjacent Object/Tool)
  2. Đánh thẳng vào NỖI ĐAU / CẢNH BÁO CÁ NHÂN người dùng VN (chặn lừa đảo, tránh phần mềm crack dính virus, cứu ổ C/RAM)
  3. Đảo ngược niềm tin / Tech Fun Fact cực dị dễ hiểu (những sự thật về Windows/USB/Wi-Fi/Pin/Browser mà 95% người hiểu sai)
  4. Thay thế phần mềm trả phí đắt đỏ bằng công cụ miễn phí 100% ai cũng dùng được.

QUY TẮC CHẶT CHẼ:
1. Phân bổ đều 4 trụ cột: {json.dumps(list(VALID_PILLARS))}.
2. CẤM công cụ lập trình ngách, CLI/DevOps, framework code, startup lạ hoắc không ai cần, hoặc phần mềm bịa đặt.
3. Chỉ gắn URL trang chủ CHÍNH THỨC CÓ THẬT (`https://...`) cho `extensions`, `apps`, `ai_tools`. Với `pc_tips` / Tech Fun Fact thì để `"url": ""` và điền `shortcut` / `command` / `platform` ngắn gọn trong `extra`.
4. Tiêu đề tiếng Việt tự nhiên, sắc bén, đánh thẳng tò mò hoặc cảnh báo (36–78 ký tự), đạt đủ 5/5 tiêu chí lọc 30s (hiểu trong 0.5s, có cú lật, dễ minh họa bằng hình 9:16, đại chúng VN, sạch chính sách 100%).

TRẢ VỀ DUY NHẤT 1 MẢNG JSON HỢP LỆ:
[
  {{
    "pillar": "pc_tips",
    "title": "...",
    "url": "",
    "summary": "2 câu tiếng Việt súc tích nêu rõ cơ chế/cú lật thật sự và lợi ích ngay lập tức.",
    "extra": {{"shortcut": "", "command": "", "platform": "Windows 11", "inspired_by": "Stream3: BleepingComputer"}}
  }}
]"""

    for kid, api_key in keys:
        for model in GEMINI_MODELS:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            try:
                r = requests.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.82,
                            "topP": 0.92,
                            "maxOutputTokens": 4096,
                            "responseMimeType": "application/json",
                        },
                    },
                    timeout=60,
                )
                if r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt.strip())
                    arr = json.loads(txt)
                    if isinstance(arr, list) and arr:
                        print(f"[08_outliers] Gemini synthesized {len(arr)} original VN ideas via {kid}/{model}", flush=True)
                        return arr
            except Exception:
                continue
    return []


def _send_telegram_summary(msg: str) -> None:
    bot = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not bot or not chat:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{bot}/sendMessage",
            json={"chat_id": chat, "text": msg[:3900], "disable_web_page_preview": True},
            timeout=15,
        )
    except Exception:
        pass


def run_harvest(
    *,
    count: int = 16,
    max_age_days: int = 45,
    evaluate: bool = True,
    notify: bool = False,
) -> dict[str, Any]:
    init_store()

    # TIER 1A: Watchlist RSS Outlier Scanner
    wl_outliers, wl_meta = scan_watchlist_outliers(max_age_days=max_age_days)
    print(f"[08_outliers] Tier 1A Watchlist: {len(wl_meta.get('channels') or [])} channels -> {len(wl_outliers)} outliers (0 API units)", flush=True)

    # TIER 1B: Global + VN Unknown-Channel Discovery & Auto-Evolving Watchlist
    disc_outliers, promoted = discover_new_breakout_channels(wl_meta, num_queries=6, max_promote=5, max_age_days=max_age_days)
    print(
        f"[08_outliers] Tier 1B Global+VN Discovery: {len(disc_outliers)} unknown breakouts | +{len(promoted)} new channels promoted -> watchlist now {len(wl_meta.get('channels') or [])}",
        flush=True,
    )

    # TIER 2: Pre-YouTube Official Tech & Security Feeds
    pre_leads = harvest_pre_youtube_leads()
    print(f"[08_outliers] Tier 2 Pre-YouTube Tech Feeds: {len(pre_leads)} fresh verified stories harvested (0 API units)", flush=True)

    # UNIFIED 4-AXIS GEMINI REMIX
    synthesized = synthesize_original_topics(wl_outliers, disc_outliers, pre_leads, wl_meta, count=count) if count > 0 else []
    inserted_ai: list[dict[str, Any]] = []
    skipped_dups = 0
    for it in synthesized:
        p = str(it.get("pillar", "")).strip().lower()
        if p not in VALID_PILLARS:
            p = "pc_tips"
        title = str(it.get("title", "")).strip()
        summary = str(it.get("summary", "")).strip()
        url = str(it.get("url", "")).strip()
        if url and not url.startswith("http"):
            url = ""
        extra = it.get("extra") if isinstance(it.get("extra"), dict) else {}
        if not title or len(title) < 12:
            continue
        ok, slug_or_reason = add_item_dedup(
            title=title,
            pillar=p,
            source="weekly_outlier_radar_v2",
            url=url,
            summary=summary,
            extra=extra,
            priority=28,
            score=90.0,
        )
        if ok:
            inserted_ai.append({"slug": slug_or_reason, "pillar": p, "title": title, "inspired_by": extra.get("inspired_by", "")})
        else:
            skipped_dups += 1

    # Strict AI Viral Gatekeeper (>= 82/100) so only high-viral gems stay active!
    viral_gate_summary: dict[str, Any] = {}
    if evaluate and inserted_ai:
        scorer = importlib.import_module("pipeline.01b_viral_idea_scorer")
        viral_gate_summary = scorer.score_ideas(audit_all=False, min_score=82, max_items=max(30, len(inserted_ai) + 10))

    export_git_registries()
    export_master_csv(STATE_DIR / "master_idea_bank.csv")

    report = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "watchlist_size": len(wl_meta.get("channels") or []),
        "watchlist_outliers_detected": len(wl_outliers),
        "global_unknown_breakouts": len(disc_outliers),
        "newly_promoted_channels": promoted,
        "pre_youtube_leads_harvested": len(pre_leads),
        "top_live_outliers": (disc_outliers[:6] + wl_outliers[:10]),
        "sample_pre_youtube_leads": pre_leads[:12],
        "ai_synthesized_inserted": len(inserted_ai),
        "skipped_duplicates": skipped_dups,
        "new_topics": inserted_ai,
        "viral_gate_summary": viral_gate_summary,
    }
    WEEKLY_OUTLIERS_REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if notify:
        new_ch_txt = ", ".join(c["name"] for c in promoted) if promoted else "không có kênh mới tuần này"
        top_lines = "\n".join(
            f"• [{o['outlier_ratio']}x | {o['views']:,}v] {o['channel_name']}: {o['title']}"
            for o in (disc_outliers[:3] + wl_outliers[:3])[:5]
        )
        kept = viral_gate_summary.get("kept_high_viral", len(inserted_ai))
        pruned = viral_gate_summary.get("rejected_low_viral", 0)
        msg = (
            f"📡 App & Extension Lab — Weekly Outlier Radar v2 (0 API units)\n"
            f"• Watchlist: {report['watchlist_size']} kênh (+{len(promoted)} mới: {new_ch_txt})\n"
            f"• Tín hiệu: {len(wl_outliers)} watchlist + {len(disc_outliers)} kênh lạ bứt phá + {len(pre_leads)} tin tiền-YouTube\n"
            f"• Ý tưởng mới nạp kho: +{len(inserted_ai)} (AI Viral Gate >=82đ giữ {kept}, loại {pruned})\n\n"
            f"🔥 Top Breakouts tuần này:\n{top_lines}"
        )
        _send_telegram_summary(msg)

    return report


def main() -> None:
    ap = argparse.ArgumentParser(description="Weekly Self-Evolving Zero-Quota Outlier Radar v2")
    ap.add_argument("--count", type=int, default=16, help="Number of AI-synthesized original VN ideas to harvest")
    ap.add_argument("--max-age-days", type=int, default=45, help="Max age in days for RSS outlier detection")
    ap.add_argument("--no-eval", action="store_true", help="Skip running 01b_viral_idea_scorer immediately")
    ap.add_argument("--notify", action="store_true", help="Send weekly radar summary to Telegram")
    args = ap.parse_args()
    res = run_harvest(
        count=args.count,
        max_age_days=args.max_age_days,
        evaluate=not args.no_eval,
        notify=args.notify,
    )
    print(
        json.dumps(
            {
                "stage": "08_harvest_weekly_outliers_v2",
                "watchlist_size": res["watchlist_size"],
                "watchlist_outliers_detected": res["watchlist_outliers_detected"],
                "global_unknown_breakouts": res["global_unknown_breakouts"],
                "newly_promoted_channels": [c["name"] for c in res["newly_promoted_channels"]],
                "pre_youtube_leads_harvested": res["pre_youtube_leads_harvested"],
                "ai_synthesized_inserted": res["ai_synthesized_inserted"],
                "skipped_duplicates": res["skipped_duplicates"],
                "viral_gate_summary": res["viral_gate_summary"],
                "new_topics": res["new_topics"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
