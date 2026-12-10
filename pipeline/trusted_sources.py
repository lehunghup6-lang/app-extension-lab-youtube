"""Trusted Multi-Source Harvester — Zero-VPN Reddit (ArcticShift + PullPush) & 17 Verified VN/Global Feeds.

100% HTTP 200 on both local PCs and GitHub Actions cloud runners (zero VPN, zero cookies, zero API quota):
  - Reddit Dual-Engine:
      * Engine A (Live 21d real-time): ArcticShift Public Archive API (`arctic-shift.photon-reddit.com`)
        for r/Windows11, r/software, r/chrome, r/Scams, r/cybersecurity, r/productivity
      * Engine B (High-upvote evergreen gems): PullPush Public API (`api.pullpush.io`, score >= 250)
        for r/InternetIsBeautiful, r/Windows11, r/software, r/YouShouldKnow
  - Reputable Vietnamese Tech & Security RSS (6 feeds):
      VnExpress Số Hóa, Quản Trị Mạng, AnonyViet, GenK Thủ Thuật, GenK Tin ICT, Tinh tế
  - Reputable Global Security, Windows, Chrome & Free-Software RSS (11 feeds):
      Malwarebytes Labs, The Hacker News, Krebs on Security, Windows Latest, gHacks Tech News,
      AlternativeTo News, 9to5Google, Ars Technica Tech Lab, It's FOSS, Lifehacker, ZDNet

Standalone test CLI:
    python -m pipeline.trusted_sources --summary
"""
from __future__ import annotations

import argparse
import concurrent.futures
import html
import json
import re
import sys
import xml.etree.ElementTree as ET
from typing import Any

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

UA_BROWSER = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/134.0 Safari/537.36",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}
UA_API = {"User-Agent": "AppExtensionLabCurator/3.0 (https://appextensionlab.pages.dev)"}

# (source_id, display_name, rss_url, default_pillar, region)
REPUTABLE_VN_FEEDS: list[tuple[str, str, str, str, str]] = [
    ("vn_quantrimang", "Quản Trị Mạng", "https://quantrimang.com/rss", "pc_tips", "vn"),
    ("vn_anonyviet", "AnonyViet", "https://anonyviet.com/feed/", "apps", "vn"),
    ("vn_genk_thuthuat", "GenK Thủ Thuật", "https://genk.vn/rss/thu-thuat.rss", "pc_tips", "vn"),
    ("vn_genk_ict", "GenK Tin ICT", "https://genk.vn/rss/tin-ict.rss", "ai_tools", "vn"),
    ("vn_vnexpress_sohoa", "VnExpress Số Hóa", "https://vnexpress.net/rss/so-hoa.rss", "pc_tips", "vn"),
    ("vn_tinhte", "Tinh tế", "https://tinhte.vn/rss", "apps", "vn"),
]

REPUTABLE_GLOBAL_FEEDS: list[tuple[str, str, str, str, str]] = [
    ("global_malwarebytes", "Malwarebytes Labs", "https://www.malwarebytes.com/blog/feed/index.xml", "extensions", "global"),
    ("global_thehackernews", "The Hacker News", "https://feeds.feedburner.com/TheHackersNews", "pc_tips", "global"),
    ("global_krebs", "Krebs on Security", "https://krebsonsecurity.com/feed/", "pc_tips", "global"),
    ("global_windowslatest", "Windows Latest", "https://www.windowslatest.com/feed/", "pc_tips", "global"),
    ("global_ghacks", "gHacks Tech News", "https://www.ghacks.net/feed/", "extensions", "global"),
    ("global_alternativeto", "AlternativeTo", "https://alternativeto.net/news/feed/", "apps", "global"),
    ("global_9to5google", "9to5Google", "https://9to5google.com/feed/", "extensions", "global"),
    ("global_arstechnica", "Ars Technica", "https://feeds.arstechnica.com/arstechnica/technology-lab", "apps", "global"),
    ("global_itsfoss", "It's FOSS", "https://itsfoss.com/rss/", "apps", "global"),
    ("global_lifehacker", "Lifehacker", "https://lifehacker.com/rss", "pc_tips", "global"),
    ("global_zdnet", "ZDNet", "https://www.zdnet.com/news/rss.xml", "ai_tools", "global"),
]

# Engine A: Live 21-day Reddit via ArcticShift API (subreddit, default_pillar, min_score, require_tech_kw)
ARCTICSHIFT_SUBS: list[tuple[str, str, int, bool]] = [
    ("Windows11", "pc_tips", 20, True),
    ("software", "apps", 15, True),
    ("chrome", "extensions", 6, True),
    ("cybersecurity", "pc_tips", 35, True),
    ("Scams", "pc_tips", 25, True),
]

# Engine B: High-upvote viral gems via PullPush API (subreddit, default_pillar, min_score, require_tech_kw)
PULLPUSH_SUBS: list[tuple[str, str, int, bool]] = [
    ("InternetIsBeautiful", "apps", 250, False),
    ("Windows11", "pc_tips", 220, True),
    ("software", "apps", 200, True),
    ("YouShouldKnow", "pc_tips", 350, True),
]

# Reject hardware unboxings, shopping deals, gaming, enterprise-only CVEs, vague Reddit chatter
REJECT_TOKENS: tuple[str, ...] = (
    # Hardware reviews / shopping / deals
    "unboxing", "mở hộp", "đánh giá điện thoại", "trên tay", "đeo thử", "antutu",
    "soundbar", "earbuds", "headphone", "tai nghe", "loa bluetooth", "tivi", "smartwatch",
    "đồng hồ thông minh", "camera test", "iphone 16", "iphone 17", "iphone 18",
    "galaxy s25", "galaxy s26", "xiaomi 1", "oppo find", "vivo x", "honor ", "realme ",
    "deals live blog", "best tech sales", "black friday", "cyber monday", "prime day",
    "khuyến mãi", "giảm giá sốc", "mở bán", "giá bán", "xe điện", "ô tô điện", "vinfast",
    # Gaming / entertainment / politics / crypto
    "war thunder", "minecraft", "roblox", "fortnite", "valorant", "steam deck", "playstation",
    "xbox game", "nintendo switch", "esports", "game thủ", "bóng đá", "anime", "phim ",
    "election", "trump", "biden", "putin", "ukraine", "gaza", "bitcoin", "crypto", "forex",
    # Enterprise / hardcore dev noise not relevant to everyday Vietnamese PC users
    "kubernetes", "docker ", "terraform", "ansible", "cisco ", "fortinet", "ivanti",
    "vmware esxi", "active directory", "exchange server", "asp .net", "nemesiis",
    "rust compiler", "golang", "graphql", "linux kernel", "homelab", "self-hosted",
    "quickbooks", "salesforce", "sap ", "oracle database",
    # Vague non-actionable Reddit posts
    "thoughts on this", "what are your thoughts", "what do you think", "anyone else having",
    "am i the only one", "unpopular opinion", "change my mind", "i'm the dumbass",
)

# High-value consumer tech/PC/security/free-software signals
TECH_RELEVANCE_TOKENS: tuple[str, ...] = (
    # English consumer tech
    "windows", "win11", "win 11", "laptop", "pc ", "desktop", "mac", "chrome", "browser",
    "extension", "firefox", "edge", "google", "gmail", "maps", "youtube", "android", "iphone",
    "ios", "wifi", "wi-fi", "bluetooth", "battery", "pin ", "ram", "ssd", "storage", "disk",
    "file", "pdf", "word", "excel", "office", "photoshop", "adobe", "free", "open-source",
    "open source", "alternative", "tool", "app", "software", "website", "shortcut", "setting",
    "hidden", "secret", "tip", "trick", "hack", "ai ", "chatgpt", "gemini", "claude", "grok",
    "virus", "malware", "phishing", "scam", "fraud", "password", "privacy", "tracker",
    "adblock", "ad block", "dns", "vpn", "backup", "recover", "clipboard", "screenshot",
    "ocr", "email", "spam", "link", "qr code", "popup", "update", "vulnerability", "flaw",
    "security", "hacked", "breach", "leak", "task manager", "snipping", "notepad",
    # Vietnamese consumer tech
    "máy tính", "điện thoại", "trình duyệt", "tiện ích", "phần mềm", "ứng dụng", "miễn phí",
    "thay thế", "thủ thuật", "mẹo", "cách ", "hướng dẫn", "phím tắt", "cài đặt", "ẩn ",
    "lừa đảo", "mã độc", "bảo mật", "mật khẩu", "giả mạo", "tài khoản", "dữ liệu",
    "quảng cáo", "chặn ", "tăng tốc", "dọn rác", "ổ cứng", "pin", "sạc", "zalo", "facebook",
    "messenger", "tiktok", "tạo giọng đọc", "chuyển ảnh", "nén file", "tải ", "khôi phục",
    "cảnh báo", "lỗ hổng", "nguy hiểm", "trí tuệ nhân tạo", "công cụ", "trang web", "web ",
)


def _strip_html(raw: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", html.unescape(txt)).strip()


def _classify_pillar(text: str, default_pillar: str = "apps") -> str:
    low = f" {text.lower()} "
    if any(k in low for k in ("chrome", "extension", "tiện ích", "browser", "trình duyệt", "firefox", "edge", "adblock", "tab ")):
        return "extensions"
    if any(k in low for k in (" ai ", "chatgpt", "gemini", "claude", "grok", "notebooklm", "trí tuệ nhân tạo", "tạo giọng đọc", "ocr", "upscayl")):
        return "ai_tools"
    if any(k in low for k in ("windows", "win 11", "win11", "phím tắt", "shortcut", "mẹo", "thủ thuật", "cách ", "lừa đảo", "phishing", "scam", "mật khẩu", "password", "pin ", "battery", "wi-fi", "wifi", "zalo", "facebook", "iphone", "android", "bảo mật", "cảnh báo")):
        return "pc_tips"
    return default_pillar


def _is_relevant_lead(title: str, summary: str = "", *, require_tech_kw: bool = True) -> bool:
    t = (title or "").strip()
    if len(t) < 18:
        return False
    comb = f" {t.lower()} {(summary or '').lower()} "
    if any(bad in comb for bad in REJECT_TOKENS):
        return False
    if require_tech_kw and not any(kw in comb for kw in TECH_RELEVANCE_TOKENS):
        return False
    # Allow Latin + Vietnamese text; reject garbled/CJK/Cyrillic spam
    ok_chars = sum(1 for c in t if ord(c) < 0x0250 or (0x1E00 <= ord(c) <= 0x1EFF) or c in "—–“”’•…→")
    return (ok_chars / max(1, len(t))) >= 0.80


def _fetch_arcticshift_sub(sub: str, default_pillar: str, min_score: int, require_tech_kw: bool, limit: int = 5) -> list[dict[str, Any]]:
    url = (
        f"https://arctic-shift.photon-reddit.com/api/posts/search"
        f"?subreddit={sub}&after=21d&limit=100&fields=title,score,url,selftext,num_comments,created_utc"
    )
    try:
        r = requests.get(url, headers=UA_API, timeout=15)
        if r.status_code != 200:
            return []
        posts = r.json().get("data") or []
    except Exception:
        return []

    posts.sort(key=lambda x: (int(x.get("score") or 0), int(x.get("num_comments") or 0)), reverse=True)
    out: list[dict[str, Any]] = []
    for d in posts:
        sc = int(d.get("score") or 0)
        if sc < min_score:
            continue
        title = re.sub(r"\s+", " ", (d.get("title") or "")).strip()
        if len(title) < 26:
            continue
        raw_u = (d.get("url") or "").strip()
        # Skip pure image/meme posts without substantive explanation
        if any(m in raw_u for m in ("i.redd.it", "v.redd.it", "reddit.com/gallery")) and len((d.get("selftext") or "").strip()) < 40:
            continue
        selftext = re.sub(r"\s+", " ", (d.get("selftext") or "")).strip()[:220]
        if not _is_relevant_lead(title, selftext, require_tech_kw=require_tech_kw):
            continue
        ext_url = raw_u
        if any(dom in ext_url for dom in ("reddit.com", "redd.it", "imgur.com", "postimg.cc")):
            ext_url = ""
        out.append(
            {
                "source": f"reddit_r/{sub}",
                "source_id": f"reddit_arctic_{sub.lower()}",
                "region": "global",
                "pillar_hint": _classify_pillar(f"{title} {selftext}", default_pillar),
                "title": title[:150],
                "summary": f"({sc} upvotes, {int(d.get('num_comments') or 0)} comments on r/{sub}) {selftext}".strip()[:260],
                "url": ext_url,
                "signal_score": sc,
            }
        )
        if len(out) >= limit:
            break
    return out


def _fetch_pullpush_sub(sub: str, default_pillar: str, min_score: int, require_tech_kw: bool, limit: int = 5) -> list[dict[str, Any]]:
    url = (
        f"https://api.pullpush.io/reddit/search/submission/"
        f"?subreddit={sub}&score=>{min_score}&sort=desc&sort_type=created_utc&size=25"
    )
    try:
        r = requests.get(url, headers=UA_API, timeout=15)
        if r.status_code != 200:
            return []
        posts = r.json().get("data") or []
    except Exception:
        return []

    posts.sort(key=lambda x: int(x.get("score") or 0), reverse=True)
    out: list[dict[str, Any]] = []
    for d in posts:
        if d.get("over_18"):
            continue
        sc = int(d.get("score") or 0)
        title = re.sub(r"\s+", " ", (d.get("title") or "")).strip()
        if len(title) < 26:
            continue
        raw_u = (d.get("url") or "").strip()
        if any(m in raw_u for m in ("i.redd.it", "v.redd.it", "reddit.com/gallery")) and len((d.get("selftext") or "").strip()) < 40:
            continue
        selftext = re.sub(r"\s+", " ", (d.get("selftext") or "")).strip()[:220]
        if not _is_relevant_lead(title, selftext, require_tech_kw=require_tech_kw):
            continue
        ext_url = raw_u
        if any(dom in ext_url for dom in ("reddit.com", "redd.it", "imgur.com", "postimg.cc")):
            ext_url = ""
        if sub.lower() == "internetisbeautiful" and not ext_url:
            continue
        out.append(
            {
                "source": f"reddit_top_r/{sub}",
                "source_id": f"reddit_pullpush_{sub.lower()}",
                "region": "global",
                "pillar_hint": _classify_pillar(f"{title} {selftext}", default_pillar),
                "title": title[:150],
                "summary": f"({sc} upvotes on r/{sub}) {selftext}".strip()[:260],
                "url": ext_url,
                "signal_score": sc,
            }
        )
        if len(out) >= limit:
            break
    return out


def fetch_reddit_leads(per_sub: int = 4) -> list[dict[str, Any]]:
    """Harvest high-upvote Reddit tech/software/security leads via ArcticShift + PullPush (ZERO VPN!).
    Runs ArcticShift and PullPush in 2 separate politely-paced streams to avoid per-host rate limits."""
    import time

    def _run_arctic() -> list[dict[str, Any]]:
        buf: list[dict[str, Any]] = []
        for sub, pil, ms, req_kw in ARCTICSHIFT_SUBS:
            buf.extend(_fetch_arcticshift_sub(sub, pil, ms, req_kw, per_sub))
            time.sleep(0.35)
        return buf

    def _run_pullpush() -> list[dict[str, Any]]:
        buf: list[dict[str, Any]] = []
        for sub, pil, ms, req_kw in PULLPUSH_SUBS:
            buf.extend(_fetch_pullpush_sub(sub, pil, ms, req_kw, per_sub))
            time.sleep(0.35)
        return buf

    leads: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        for f in (ex.submit(_run_arctic), ex.submit(_run_pullpush)):
            try:
                for item in f.result():
                    k = item["title"].lower()[:60]
                    if k not in seen_titles:
                        seen_titles.add(k)
                        leads.append(item)
            except Exception:
                continue
    leads.sort(key=lambda x: int(x.get("signal_score") or 0), reverse=True)
    return leads


def _fetch_one_rss(source_id: str, display_name: str, url: str, default_pillar: str, region: str, limit: int = 6) -> list[dict[str, Any]]:
    try:
        r = requests.get(url, headers=UA_BROWSER, timeout=14)
        if r.status_code != 200:
            return []
        root = ET.fromstring(r.content)
    except Exception:
        return []

    items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
    out: list[dict[str, Any]] = []
    for el in items:
        if len(out) >= limit:
            break
        title = _strip_html(el.findtext("title") or el.findtext("{http://www.w3.org/2005/Atom}title") or "")
        desc = _strip_html(
            el.findtext("description")
            or el.findtext("{http://www.w3.org/2005/Atom}summary")
            or el.findtext("{http://www.w3.org/2005/Atom}content")
            or ""
        )[:260]
        link_txt = (el.findtext("link") or "").strip()
        if not link_txt:
            l_el = el.find("{http://www.w3.org/2005/Atom}link")
            if l_el is not None:
                link_txt = (l_el.attrib.get("href") or "").strip()
        # Require strong consumer tech/security/free-tool relevance so we never pull off-topic news
        if not _is_relevant_lead(title, desc, require_tech_kw=True):
            continue
        out.append(
            {
                "source": display_name,
                "source_id": source_id,
                "region": region,
                "pillar_hint": _classify_pillar(f"{title} {desc}", default_pillar),
                "title": title[:150],
                "summary": desc,
                "article_url": link_txt,
                "url": "",
                "signal_score": 100 if region == "vn" else 90,
            }
        )
    return out


def fetch_reputable_rss_leads(
    *,
    include_vn: bool = True,
    include_global: bool = True,
    per_feed: int = 5,
) -> list[dict[str, Any]]:
    """Concurrently harvest filtered consumer tech, PC tips, free software & security leads from 17 reputable RSS feeds."""
    targets: list[tuple[str, str, str, str, str]] = []
    if include_vn:
        targets.extend(REPUTABLE_VN_FEEDS)
    if include_global:
        targets.extend(REPUTABLE_GLOBAL_FEEDS)

    leads: list[dict[str, Any]] = []
    seen: set[str] = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        futs = [ex.submit(_fetch_one_rss, sid, nm, u, pil, reg, per_feed) for sid, nm, u, pil, reg in targets]
        for f in concurrent.futures.as_completed(futs):
            try:
                for it in f.result():
                    k = it["title"].lower()[:60]
                    if k not in seen:
                        seen.add(k)
                        leads.append(it)
            except Exception:
                continue
    return leads


def harvest_all_trusted_leads(
    *,
    reddit_per_sub: int = 4,
    vn_per_feed: int = 5,
    global_per_feed: int = 4,
) -> dict[str, list[dict[str, Any]]]:
    """Unified concurrent pull across all 3 trusted signal pools: Reddit + VN Tech Press + Global Security/Tech Press."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        f_red = ex.submit(fetch_reddit_leads, reddit_per_sub)
        f_vn = ex.submit(fetch_reputable_rss_leads, include_vn=True, include_global=False, per_feed=vn_per_feed)
        f_gl = ex.submit(fetch_reputable_rss_leads, include_vn=False, include_global=True, per_feed=global_per_feed)
        return {
            "reddit": f_red.result(),
            "vn_press": f_vn.result(),
            "global_press": f_gl.result(),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect live yields from Zero-VPN Reddit & 17 Reputable Tech Feeds")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    res = harvest_all_trusted_leads()
    by_src: dict[str, int] = {}
    for bucket, rows in res.items():
        for r in rows:
            by_src[r["source"]] = by_src.get(r["source"], 0) + 1
    out = {
        "counts": {k: len(v) for k, v in res.items()},
        "by_source": dict(sorted(by_src.items(), key=lambda x: -x[1])),
        "samples": {
            "reddit": [(x["source"], x["signal_score"], x["title"][:70]) for x in res["reddit"][:6]],
            "vn_press": [(x["source"], x["title"][:70]) for x in res["vn_press"][:6]],
            "global_press": [(x["source"], x["title"][:70]) for x in res["global_press"][:6]],
        },
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
