"""Stage 1 — Multi-Source Data Scraper & Perpetual AI Idea Refill.

Standalone CLI:
    python -m pipeline.01_scrape_ideas
    python -m pipeline.01_scrape_ideas --refill-threshold 10

Data Sources (100% Free, Zero Paid APIs):
  1. Priority Promo Queue (`state/priority_promos.json`) — User's own apps/extensions (Priority 200)
  2. Product Hunt Atom Feed (`producthunt.com/feed`) — Trending new apps, extensions & AI tools
  3. GitHub Trending Weekly (`github.com/trending?since=weekly`) — High-star open-source tools
  4. Hacker News "Show HN" API (`hn.algolia.com`) — Developer & power-user utilities/extensions
  5. Curated Evergreen Seed Bank — High-retention verified tools & Windows/Mac tips
  6. Gemini Perpetual Auto-Refill — Auto-generates fresh non-duplicate topics whenever any pillar < threshold

All items pass through 3-layer deduplication (`dedup_store.add_item_dedup`) and sync to `state/registry_items.json`.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any

import requests
from bs4 import BeautifulSoup

from .common import GEMINI_MODELS, PROMOS_PATH, STATE_DIR, load_gemini_keys
from .dedup_store import (
    add_item_dedup,
    export_git_registries,
    get_all_titles,
    get_store_stats,
    init_store,
)
from .promo_multiplier import expand_my_apps_to_store
from .seed_multiyear_bank import export_master_csv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
}

CURATED_SEED: list[dict[str, Any]] = [
    # Chrome Extensions
    {"pillar": "extensions", "title": "OneTab", "url": "https://www.one-tab.com/", "summary": "Gom hàng chục tab Chrome vào 1 danh sách chỉ với 1 click, giảm ngay tới 95% RAM trình duyệt.", "score": 95},
    {"pillar": "extensions", "title": "Dark Reader", "url": "https://darkreader.org/", "summary": "Bật Dark Mode dịu mắt cho mọi trang web với thanh chỉnh tương phản, độ sáng và lọc ánh sáng xanh.", "score": 93},
    {"pillar": "extensions", "title": "Bitwarden Password Manager", "url": "https://bitwarden.com/", "summary": "Quản lý mật khẩu mã nguồn mở miễn phí, đồng bộ không giới hạn thiết bị và tự động điền siêu an toàn.", "score": 92},
    {"pillar": "extensions", "title": "GoFullPage", "url": "https://gofullpage.com/", "summary": "Chụp ảnh trọn vẹn toàn bộ trang web dài từ đầu đến cuối chỉ bằng 1 click, xuất PNG/PDF sắc nét.", "score": 91},
    {"pillar": "extensions", "title": "SponsorBlock for YouTube", "url": "https://sponsor.ajay.app/", "summary": "Tiện ích mã nguồn mở tự động tua nhanh qua đoạn intro thừa và đoạn tài trợ chèn trong video YouTube.", "score": 94},
    {"pillar": "extensions", "title": "Raindrop.io", "url": "https://raindrop.io/", "summary": "Quản lý Bookmark trực quan như Pinterest cho dân công việc, tìm kiếm toàn văn và đồng bộ mọi thiết bị.", "score": 90},
    {"pillar": "extensions", "title": "Scribe — Tự động tạo hướng dẫn thao tác", "url": "https://scribehow.com/", "summary": "Tự ghi lại từng cú click trên trình duyệt và xuất thành tài liệu hướng dẫn kèm ảnh chụp từng bước.", "score": 91},
    {"pillar": "extensions", "title": "uBlock Origin Lite", "url": "https://github.com/gorhill/uBlock", "summary": "Chặn quảng cáo & trình theo dõi siêu nhẹ chuẩn Manifest V3 cho Chrome, giúp tải trang nhanh hơn rõ rệt.", "score": 96},
    {"pillar": "extensions", "title": "LanguageTool", "url": "https://languagetool.org/", "summary": "Kiểm tra ngữ pháp, chính tả và gợi ý viết chuyên nghiệp ngay trên Gmail, Google Docs và mạng xã hội.", "score": 89},
    {"pillar": "extensions", "title": "Toby for Tabs", "url": "https://www.gettoby.com/", "summary": "Quản lý không gian làm việc theo dự án ngay trên trang New Tab Chrome, mở lại cả bộ tab trong 1 giây.", "score": 88},
    # Desktop Apps
    {"pillar": "apps", "title": "Microsoft PowerToys", "url": "https://learn.microsoft.com/en-us/windows/powertoys/", "summary": "Bộ công cụ miễn phí chính chủ Microsoft: chia màn hình FancyZones, lấy chữ từ ảnh OCR, tìm nhanh Alt+Space.", "score": 97},
    {"pillar": "apps", "title": "Everything Search", "url": "https://www.voidtools.com/", "summary": "Tìm file trên Windows nhanh gấp 100 lần Windows Search mặc định — gõ tên ra kết quả trong 0.1 giây.", "score": 97},
    {"pillar": "apps", "title": "LocalSend", "url": "https://localsend.org/", "summary": "Truyền file tốc độ cao qua Wi-Fi nội bộ như AirDrop giữa Windows, macOS, iPhone và Android hoàn toàn miễn phí.", "score": 97},
    {"pillar": "apps", "title": "WizTree", "url": "https://diskanalyzer.com/", "summary": "Quét toàn bộ ổ cứng trong 3 giây và hiển thị bản đồ dung lượng để tìm và xóa file rác ngốn ổ C ngay.", "score": 95},
    {"pillar": "apps", "title": "UniGetUI", "url": "https://www.marticliment.com/unigetui/", "summary": "Cài đặt và cập nhật đồng loạt mọi phần mềm Windows bằng 1 click, không lo dính phần mềm rác đi kèm.", "score": 94},
    {"pillar": "apps", "title": "ShareX", "url": "https://getsharex.com/", "summary": "Chụp màn hình cuộn trang, quay GIF/MP4, lấy chữ OCR và chú thích siêu mạnh, miễn phí không đóng dấu.", "score": 93},
    {"pillar": "apps", "title": "Obsidian", "url": "https://obsidian.md/", "summary": "Ứng dụng ghi chú Markdown siêu nhanh lưu cục bộ với bản đồ kiến thức Graph View và hàng nghìn plugin.", "score": 92},
    # AI Tools
    {"pillar": "ai_tools", "title": "NotebookLM", "url": "https://notebooklm.google.com/", "summary": "AI miễn phí của Google cho phép nạp hàng chục file PDF/link YouTube để hỏi đáp trích dẫn chuẩn và tạo Podcast.", "score": 98},
    {"pillar": "ai_tools", "title": "Perplexity AI", "url": "https://www.perplexity.ai/", "summary": "Tìm kiếm AI tổng hợp câu trả lời trực tiếp kèm nguồn trích dẫn uy tín, tiết kiệm 80% thời gian tra cứu.", "score": 95},
    {"pillar": "ai_tools", "title": "Napkin AI", "url": "https://www.napkin.ai/", "summary": "Dán đoạn văn bản là tự vẽ biểu đồ, infographic và sơ đồ tư duy cực đẹp chèn thẳng vào slide báo cáo.", "score": 94},
    {"pillar": "ai_tools", "title": "Gamma App", "url": "https://gamma.app/", "summary": "Tạo trọn bộ slide thuyết trình tối giản đẹp như thiết kế chỉ từ 1 dòng ý tưởng hoặc tài liệu có sẵn.", "score": 92},
    # PC Tips
    {"pillar": "pc_tips", "title": "Phím tắt Win + V mở Lịch sử Clipboard", "url": "", "summary": "Bấm Windows + V bật Clipboard History lưu tới 25 mục đã copy gồm chữ và ảnh để dán lại bất cứ lúc nào.", "extra": {"shortcut": "Win + V", "command": "Clipboard History -> Turn On", "platform": "Windows 10 / 11"}, "score": 98},
    {"pillar": "pc_tips", "title": "Lệnh winget upgrade --all cập nhật toàn bộ phần mềm", "url": "", "summary": "Gõ 1 dòng lệnh winget upgrade --all trong Terminal để tự cập nhật toàn bộ ứng dụng Windows lên bản mới nhất.", "extra": {"shortcut": "Win + X -> Terminal", "command": "winget upgrade --all", "platform": "Windows 10 / 11"}, "score": 97},
    {"pillar": "pc_tips", "title": "Phím tắt Win + Ctrl + Shift + B cứu màn hình bị đơ", "url": "", "summary": "Khởi động lại driver card đồ họa trong 1 giây khi máy bị đen hoặc treo hình mà không mất dữ liệu đang làm.", "extra": {"shortcut": "Win + Ctrl + Shift + B", "command": "Restart GPU Graphics Driver", "platform": "Windows 10 / 11"}, "score": 97},
    {"pillar": "pc_tips", "title": "Phím tắt Win + Shift + S chụp màn hình & copy chữ từ ảnh", "url": "", "summary": "Chụp nhanh vùng màn hình rồi dùng Text Actions trong Snipping Tool để trích xuất văn bản ngay lập tức.", "extra": {"shortcut": "Win + Shift + S", "command": "Snipping Tool -> Text Actions (OCR)", "platform": "Windows 11"}, "score": 96},
    {"pillar": "pc_tips", "title": "Tổ hợp Ctrl + Shift + T khôi phục tab vừa lỡ tắt", "url": "", "summary": "Cứu lại ngay tab hoặc cả cửa sổ trình duyệt vừa lỡ tay đóng nhầm chỉ bằng 1 tổ hợp phím.", "extra": {"shortcut": "Ctrl + Shift + T", "command": "Reopen Closed Tab / Window", "platform": "Chrome / Edge / Firefox"}, "score": 95},
    {"pillar": "pc_tips", "title": "Tắt Startup Apps tăng tốc khởi động Windows gấp đôi", "url": "", "summary": "Mở Task Manager bằng Ctrl + Shift + Esc, vào Startup Apps và tắt các ứng dụng Impact High chạy ngầm.", "extra": {"shortcut": "Ctrl + Shift + Esc", "command": "Task Manager -> Startup Apps -> Disable", "platform": "Windows 10 / 11"}, "score": 94},
    {"pillar": "pc_tips", "title": "Bật Storage Sense tự động dọn rác ổ C mỗi tuần", "url": "", "summary": "Kích hoạt Storage Sense trong Windows Settings để máy tự xóa file tạm và giải phóng hàng chục GB dung lượng.", "extra": {"shortcut": "Win + I", "command": "Settings -> System -> Storage -> Storage Sense", "platform": "Windows 10 / 11"}, "score": 93},
    {"pillar": "pc_tips", "title": "Phím tắt Win + Z chia 4 cửa sổ làm việc chuyên nghiệp", "url": "", "summary": "Bấm Win + Z bật Snap Layouts trên Windows 11 để chia đôi, chia ba hoặc chia tư màn hình cực gọn trong 1 giây.", "extra": {"shortcut": "Win + Z", "command": "Windows 11 Snap Layouts", "platform": "Windows 11"}, "score": 94},
]


def load_priority_promos() -> int:
    if not PROMOS_PATH.exists():
        return 0
    try:
        data = json.loads(PROMOS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return 0
    added = 0
    for p in data.get("promos", []):
        if not p.get("enabled"):
            continue
        ok, _ = add_item_dedup(
            title=p["title"],
            pillar=p.get("pillar", "apps"),
            source="priority_promo",
            url=p.get("url", ""),
            summary=p.get("summary", ""),
            extra={"cta_note": p.get("cta_note", ""), "is_promo": True},
            priority=int(p.get("priority", 200)),
            score=100.0,
        )
        if ok:
            added += 1
    return added


def seed_curated() -> int:
    added = 0
    for r in CURATED_SEED:
        ok, _ = add_item_dedup(
            title=r["title"],
            pillar=r["pillar"],
            source="curated_seed",
            url=r.get("url", ""),
            summary=r.get("summary", ""),
            extra=r.get("extra", {}),
            priority=30,
            score=float(r.get("score", 90)),
        )
        if ok:
            added += 1
    return added


def _classify_pillar(text: str) -> str:
    low = text.lower()
    if any(k in low for k in ["chrome", "extension", "browser", "firefox", "bookmark", "tab"]):
        return "extensions"
    if any(k in low for k in ["ai", "llm", "gpt", "claude", "gemini", "agent", "prompt", "voice", "ocr"]):
        return "ai_tools"
    return "apps"


def scrape_product_hunt(limit: int = 12) -> int:
    added = 0
    try:
        resp = requests.get("https://www.producthunt.com/feed", headers=HEADERS, timeout=15)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.findall("atom:entry", ns)[:limit]:
            title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
            link_el = entry.find("atom:link", ns)
            url = link_el.attrib.get("href", "") if link_el is not None else ""
            raw = entry.findtext("atom:content", default="", namespaces=ns) or ""
            summary = re.sub(r"\s+", " ", BeautifulSoup(raw, "html.parser").get_text(" ", strip=True))[:360]
            if not title or len(summary) < 15:
                continue
            ok, _ = add_item_dedup(
                title=title,
                pillar=_classify_pillar(f"{title} {summary}"),
                source="product_hunt",
                url=url,
                summary=summary,
                priority=25,
                score=83.0,
            )
            if ok:
                added += 1
    except Exception as exc:
        print(f"[stage1] product_hunt warn: {exc}")
    return added


def scrape_github_trending(limit: int = 12) -> int:
    added = 0
    try:
        resp = requests.get("https://github.com/trending?since=weekly", headers=HEADERS, timeout=15)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for art in soup.select("article.Box-row")[:limit]:
            a = art.select_one("h2 a")
            if not a:
                continue
            repo_path = a.get("href", "").strip("/")
            repo_name = repo_path.split("/")[-1]
            url = f"https://github.com/{repo_path}"
            p = art.select_one("p")
            desc = p.get_text(" ", strip=True) if p else ""
            if len(desc) < 20:
                continue
            low = f"{repo_name} {desc}".lower()
            if not any(k in low for k in ["app", "desktop", "extension", "browser", "windows", "mac", "tool", "ai", "agent", "note", "pdf", "screen", "cli", "productivity", "editor", "video"]):
                continue
            ok, _ = add_item_dedup(
                title=f"{repo_name} (Open Source)",
                pillar=_classify_pillar(low),
                source="github_trending",
                url=url,
                summary=desc[:360],
                extra={"repo": repo_path},
                priority=22,
                score=85.0,
            )
            if ok:
                added += 1
    except Exception as exc:
        print(f"[stage1] github_trending warn: {exc}")
    return added


def scrape_show_hn(limit: int = 10) -> int:
    """Scrape popular 'Show HN' practical apps/extensions/tools via free Algolia HN API."""
    added = 0
    try:
        resp = requests.get(
            "https://hn.algolia.com/api/v1/search?tags=show_hn&numericFilters=points>80&hitsPerPage=15",
            headers=HEADERS,
            timeout=15,
        )
        resp.raise_for_status()
        for hit in resp.json().get("hits", [])[:limit]:
            raw_title = (hit.get("title") or "").replace("Show HN:", "").strip()
            url = (hit.get("url") or "").strip()
            if not raw_title or not url or "github.com" not in url and "." not in url:
                continue
            low = raw_title.lower()
            if not any(k in low for k in ["app", "extension", "chrome", "browser", "windows", "mac", "desktop", "ai", "tool", "pdf", "clipboard", "terminal", "productivity", "open-source", "open source"]):
                continue
            ok, _ = add_item_dedup(
                title=raw_title[:80],
                pillar=_classify_pillar(raw_title),
                source="show_hn",
                url=url,
                summary=f"{raw_title} — Dự án công cụ công nghệ nổi bật trên Hacker News ({hit.get('points', 80)}+ điểm bình chọn).",
                priority=20,
                score=81.0,
            )
            if ok:
                added += 1
    except Exception as exc:
        print(f"[stage1] show_hn warn: {exc}")
    return added


def ai_perpetual_refill(pillar: str, count: int = 8) -> int:
    """When any pillar drops below threshold, Gemini generates fresh non-duplicate PC tips/tools."""
    keys = load_gemini_keys()
    if not keys:
        return 0
    existing = get_all_titles()
    prompt = f"""Bạn là chuyên gia nội dung kênh YouTube công nghệ tiếng Việt "App & Extension Lab".
Kho chủ đề nhóm "{pillar}" đang cạn. Hãy đề xuất ĐÚNG {count} ý tưởng MỚI HOÀN TOÀN, thực tế 100%, không bịa tên phần mềm giả, và TUYỆT ĐỐI KHÔNG TRÙNG với danh sách đã có dưới đây:
Danh sách đã có: {json.dumps(existing[:120], ensure_ascii=False)}

Nếu pillar == "pc_tips": đề xuất phím tắt Windows 11/macOS, lệnh CMD/PowerShell/Winget thực tế, mẹo trình duyệt Chrome/Edge/Excel/PDF cực hữu ích (url để rỗng "", extra gồm shortcut, command, platform).
Nếu pillar là extensions/apps/ai_tools: chỉ đề xuất công cụ THẬT, nổi tiếng, miễn phí/freemium kèm đúng trang chủ chính thức (https://...).

Trả về JSON:
{{"items": [{{"title": "...", "url": "...", "summary": "2 câu tiếng Việt rõ lợi ích", "extra": {{"shortcut": "", "command": "", "platform": ""}}, "score": 88}}]}}"""

    for model in GEMINI_MODELS[:2]:
        for _, api_key in keys[:2]:
            try:
                req = urllib.request.Request(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
                    data=json.dumps(
                        {
                            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                            "generationConfig": {"temperature": 0.85, "responseMimeType": "application/json"},
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=40) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                txt = "".join(p.get("text", "") for p in raw["candidates"][0]["content"]["parts"]).strip()
                txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt)
                data = json.loads(txt)
                added = 0
                for it in data.get("items", []):
                    ok, _ = add_item_dedup(
                        title=it["title"],
                        pillar=pillar,
                        source="ai_perpetual_refill",
                        url=it.get("url", ""),
                        summary=it.get("summary", ""),
                        extra=it.get("extra", {}),
                        priority=18,
                        score=float(it.get("score", 85)),
                    )
                    if ok:
                        added += 1
                return added
            except Exception:
                continue
    return 0


def scrape_competitor_youtube_rss(per_channel: int = 5) -> int:
    """Monitor public YouTube Atom feeds of top global & VN tech channels as a trend radar."""
    cfg_path = STATE_DIR / "competitor_channels.json"
    if not cfg_path.exists():
        return 0
    try:
        channels = json.loads(cfg_path.read_text(encoding="utf-8")).get("channels", [])
    except Exception:
        return 0

    tech_keywords = [
        "app", "software", "extension", "chrome", "windows", "mac", "pc", "tip", "trick",
        "shortcut", "website", "free", "ai", "tool", "browser", "pdf", "excel", "word",
        "phần mềm", "ứng dụng", "tiện ích", "mẹo", "thủ thuật", "máy tính", "miễn phí", "công cụ",
    ]
    ns = {"atom": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    added = 0
    for ch in channels:
        cid = ch.get("channel_id", "").strip()
        if not cid:
            continue
        try:
            resp = requests.get(
                f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}",
                headers=HEADERS,
                timeout=12,
            )
            if resp.status_code != 200:
                continue
            root = ET.fromstring(resp.content)
            for entry in root.findall("atom:entry", ns)[:per_channel]:
                raw_title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
                if not raw_title or len(raw_title) < 12:
                    continue
                low = raw_title.lower()
                if not any(k in low for k in tech_keywords):
                    continue
                # Skip hardware-only unboxing/phone reviews
                if any(hw in low for hw in ["iphone 1", "galaxy s2", "unboxing", "đánh giá điện thoại", "mở hộp", "camera test"]):
                    continue
                if any(k in low for k in ["shortcut", "tip", "trick", "windows", "mẹo", "thủ thuật", "phím tắt"]):
                    pillar = "pc_tips"
                else:
                    pillar = _classify_pillar(raw_title)

                ok, _ = add_item_dedup(
                    title=f"[Trend] {raw_title[:82]}",
                    pillar=pillar,
                    source=f"competitor_rss_{ch['name'].split()[0].lower()}",
                    url="",
                    summary=f"Chủ đề công nghệ đang nổi bật từ radar xu hướng ({ch['name']}): {raw_title}. Hãy chuyển hóa thành góc nhìn thực chiến tiếng Việt hoàn toàn mới.",
                    extra={"trend_ref_channel": ch["name"], "trend_original_title": raw_title},
                    priority=16,
                    score=80.0,
                )
                if ok:
                    added += 1
        except Exception as exc:
            print(f"[stage1] competitor RSS warn ({ch.get('name')}): {exc}")
    return added


def load_vn_mass_pain_seeds() -> int:
    """Seed high-CTR Vietnamese mass-appeal PC/Chrome/No-Crack topics from state/vn_mass_pain_seeds.json."""
    seed_path = STATE_DIR / "vn_mass_pain_seeds.json"
    if not seed_path.exists():
        return 0
    try:
        rows = json.loads(seed_path.read_text(encoding="utf-8")).get("vn_mass_pain_ideas", [])
    except Exception:
        return 0
    added = 0
    for it in rows:
        ok, _ = add_item_dedup(
            title=it["title"],
            pillar=it.get("pillar", "apps"),
            source="vn_mass_pain",
            url=it.get("url", ""),
            summary=it.get("summary", ""),
            extra=it.get("extra", {}),
            priority=int(it.get("priority", 70)),
            score=float(it.get("score", 98.0)),
        )
        if ok:
            added += 1
    return added


def scrape_reddit_viral_tech(max_ideas: int = 12) -> dict[str, Any]:
    """Unified Trusted Multi-Source Daily Harvester (Zero-VPN Reddit + 6 VN Reputable Press + 11 Global Security/Tech Press).
    Uses Gemini editorial curation to convert raw Reddit & press leads into crisp, non-duplicate Vietnamese viral video ideas,
    preserving exact source provenance (`reddit_*`, `vn_*`, `global_*`)."""
    import importlib
    from .trusted_sources import harvest_all_trusted_leads

    pools = harvest_all_trusted_leads(reddit_per_sub=4, vn_per_feed=5, global_per_feed=4)
    reddit_leads = pools["reddit"][:14]
    vn_leads = pools["vn_press"][:16]
    global_leads = pools["global_press"][:14]
    combined = reddit_leads + vn_leads + global_leads
    if not combined:
        return {"added": 0, "raw_leads": 0, "by_pool": {"reddit": 0, "vn_press": 0, "global_press": 0}}

    keys = load_gemini_keys()
    if not keys:
        return {"added": 0, "raw_leads": len(combined), "note": "missing_gemini_keys"}

    existing_titles = get_all_titles()[:220]
    compact_leads = [
        {
            "idx": i,
            "source_id": x["source_id"],
            "source": x["source"],
            "region": x["region"],
            "pillar_hint": x["pillar_hint"],
            "title": x["title"][:130],
            "summary": (x.get("summary") or "")[:180],
            "url": x.get("url") or "",
        }
        for i, x in enumerate(combined)
    ]

    prompt = f"""Bạn là Biên tập viên Tuyển chọn Ý tưởng Viral cho kênh YouTube công nghệ tiếng Việt "App & Extension Lab" (khán giả đại chúng VN: dân văn phòng, sinh viên, người dùng Windows/Chrome/điện thoại phổ thông).

Dưới đây là {len(compact_leads)} tin/chủ đề mới nhất từ 3 nguồn uy tín (Reddit qua ArcticShift/PullPush, 6 báo công nghệ VN: Quản Trị Mạng/AnonyViet/GenK/VnExpress/Tinh tế, và 11 trang bảo mật/công nghệ quốc tế: Malwarebytes/The Hacker News/Windows Latest/gHacks/AlternativeTo/9to5Google/It's FOSS):
{json.dumps(compact_leads, ensure_ascii=False, indent=1)}

DANH SÁCH Ý TƯỞNG ĐÃ CÓ TRONG KHO (TUYỆT ĐỐI KHÔNG CHỌN TRÙNG CHỦ ĐỀ HOẶC CÔNG CỤ):
{chr(10).join('- ' + t for t in existing_titles)}

NHIỆM VỤ:
- Chọn tối đa {max_ideas} chủ đề ĐÁNG LÀM VIDEO NHẤT (cân bằng giữa cả 3 nhóm: Reddit + Báo công nghệ VN + Báo bảo mật/công nghệ Quốc tế).
- Ưu tiên tuyệt đối:
  1. Cảnh báo lỗ hổng bảo mật / virus / lừa đảo / cài đặt ngầm gây hao RAM-SSD-pin mà người dùng phổ thông VN cần sửa NGAY.
  2. Mẹo / tính năng ẩn hữu ích trên Windows 11, Chrome, Google Maps, Facebook, Zalo, iPhone/Android.
  3. Phần mềm/web/tiện ích miễn phí 100% thay thế app trả phí hoặc giải quyết nỗi đau thực tế.
- LOẠI BỎ NGAY: tin đồn doanh nghiệp, review phần cứng/điện thoại, lỗ hổng máy chủ doanh nghiệp, bài hỏi đáp vu vơ, hoặc chủ đề trùng với danh sách đã có.
- Viết lại thành ý tưởng video tiếng Việt hoàn toàn nguyên bản, tiêu đề tự nhiên sắc bén (38–78 ký tự).
- Với `pc_tips` hoặc cảnh báo cài đặt: để `"url": ""` và điền `shortcut` / `command` / `platform` ngắn gọn (dùng `→` thay vì `->`).
- Với `apps` / `extensions` / `ai_tools`: CHỈ điền URL trang chủ CHÍNH THỨC CÓ THẬT (`https://...`) của phần mềm/web đó (TUYỆT ĐỐI KHÔNG điền link bài báo tin tức làm `url` công cụ!).

Trả về DUY NHẤT 1 JSON hợp lệ:
{{
  "ideas": [
    {{
      "lead_idx": 0,
      "source_id": "vn_genk_thuthuat",
      "pillar": "pc_tips",
      "title": "...",
      "url": "",
      "summary": "2 câu tiếng Việt nêu rõ vấn đề/cảnh báo thật và cách xử lý cụ thể trong 30 giây.",
      "extra": {{"shortcut": "", "command": "", "platform": "Windows 11"}}
    }}
  ]
}}"""

    s2 = importlib.import_module("pipeline.02_plan_and_script")
    try:
        res = s2.call_gemini_json(prompt, temperature=0.35)
    except Exception as exc:
        print(f"[stage1] trusted multi-source curation warn: {exc}")
        return {"added": 0, "raw_leads": len(combined), "error": str(exc)[:140]}

    valid_pillars = {"extensions", "apps", "pc_tips", "ai_tools"}
    added = 0
    added_by_source: dict[str, int] = {}
    for it in (res.get("ideas") or [])[:max_ideas]:
        title = (it.get("title") or "").strip()
        if len(title) < 18:
            continue
        pillar = it.get("pillar", "pc_tips")
        if pillar not in valid_pillars:
            pillar = "pc_tips"
        src_id = (it.get("source_id") or "").strip()
        lead_idx = it.get("lead_idx")
        ref_lead = combined[lead_idx] if isinstance(lead_idx, int) and 0 <= lead_idx < len(combined) else None
        if not src_id and ref_lead:
            src_id = ref_lead["source_id"]
        src_id = src_id or "trusted_multi_source"

        # Never store a news article link as a tool URL
        cand_url = (it.get("url") or "").strip()
        news_hosts = ("genk.vn", "vnexpress.net", "tinhte.vn", "quantrimang.com", "anonyviet.com", "malwarebytes.com", "thehackernews.com", "krebsonsecurity.com", "windowslatest.com", "ghacks.net", "9to5google.com", "arstechnica.com", "lifehacker.com", "zdnet.com", "itsfoss.com", "reddit.com")
        if any(nh in cand_url.lower() for nh in news_hosts):
            cand_url = ""

        ex = dict(it.get("extra") or {})
        if ref_lead:
            ex["inspired_by"] = f"{ref_lead['source']}: {ref_lead['title'][:90]}"
        ok, _ = add_item_dedup(
            title=title,
            pillar=pillar,
            source=src_id,
            url=cand_url,
            summary=(it.get("summary") or "").strip()[:360],
            extra=ex,
            priority=46,
            score=88.0,
        )
        if ok:
            added += 1
            added_by_source[src_id] = added_by_source.get(src_id, 0) + 1

    return {
        "added": added,
        "raw_leads": len(combined),
        "by_pool": {"reddit": len(reddit_leads), "vn_press": len(vn_leads), "global_press": len(global_leads)},
        "added_by_source": added_by_source,
    }


def run_stage_1(refill_threshold: int = 8) -> dict[str, Any]:
    init_store()
    my_apps_res = expand_my_apps_to_store()
    counts = {
        "my_apps_angles": my_apps_res["angles_added"],
        "vn_mass_pain": load_vn_mass_pain_seeds(),
        "priority_promos": load_priority_promos(),
        "curated_seed": seed_curated(),
        "trusted_multi_source": scrape_reddit_viral_tech(max_ideas=12),
        # Raw YouTube RSS clickbait titles without concrete tool details are handled cleanly by Stage 8 Outlier Radar!
        "competitor_youtube_rss": 0,
        "ai_refill": {},
    }
    stats = get_store_stats()
    for pillar in ("extensions", "apps", "pc_tips", "ai_tools"):
        avail = stats["available_by_pillar"].get(pillar, 0)
        if avail < refill_threshold:
            counts["ai_refill"][pillar] = ai_perpetual_refill(pillar, count=8)

    # Strict AI Viral Gatekeeper: evaluate all unscored scraped ideas & auto-reject boring low-viral topics (<82/100)
    try:
        import importlib
        s1b = importlib.import_module("pipeline.01b_viral_idea_scorer")
        counts["viral_gate"] = s1b.score_ideas(audit_all=False, min_score=82, max_items=100)
    except Exception as exc:
        print(f"[stage1] viral gate warn (non-fatal): {exc}")

    export_git_registries()
    export_master_csv(STATE_DIR / "master_idea_bank.csv")
    final_stats = get_store_stats()
    return {"stage": "01_scrape_ideas", "added": counts, "store_stats": final_stats}


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 1: Multi-source idea harvester & anti-dup store updater")
    parser.add_argument("--refill-threshold", type=int, default=8)
    args = parser.parse_args()
    res = run_stage_1(refill_threshold=args.refill_threshold)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
