"""Cross-platform configuration, secret loader, and font/browser resolver (Windows + Ubuntu GitHub Actions)."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

# Auto-resolve repository root cleanly on both Windows and Linux GitHub Actions
ROOT_DIR = Path(__file__).resolve().parent.parent
PIPELINE_DIR = ROOT_DIR / "pipeline"
STATE_DIR = ROOT_DIR / "state"
JOBS_DIR = ROOT_DIR / "jobs"
ASSETS_DIR = ROOT_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
DOCS_DIR = ROOT_DIR / "docs"
PROMOS_PATH = STATE_DIR / "priority_promos.json"

for _d in (STATE_DIR, JOBS_DIR, ASSETS_DIR, FONTS_DIR, DOCS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DB_PATH = STATE_DIR / "content_hub.db"
REGISTRY_ITEMS_JSON = STATE_DIR / "registry_items.json"
REGISTRY_VIDEOS_JSON = STATE_DIR / "registry_videos.json"

# Channel Identity
CHANNEL_NAME = os.environ.get("YT_CHANNEL_NAME", "App & Extension Lab")
CHANNEL_HANDLE = os.environ.get("YT_CHANNEL_HANDLE", "@AppExtensionLab")
CHANNEL_ID = os.environ.get("YT_CHANNEL_ID", "UCd0X8v7CIn812Tzb04xijkA")
CONTACT_EMAIL = os.environ.get("YT_CONTACT_EMAIL", "")
HUB_URL = os.environ.get("YT_HUB_URL", "https://appextensionlab.pages.dev")
GROWTH_INSIGHTS_PATH = STATE_DIR / "growth_insights.json"
STUDIO_CHANNEL_URL = f"https://studio.youtube.com/channel/{CHANNEL_ID}"

# 4 Content Pillars -> Exact Live YouTube Playlists
PILLAR_PLAYLISTS = {
    "extensions": "Chrome Extension & Tiện Ích Trình Duyệt",
    "apps": "Phần Mềm & App Máy Tính Đáng Dùng",
    "pc_tips": "Mẹo Kỹ Thuật & Thủ Thuật Máy Tính",
    "ai_tools": "Công Cụ AI & Tự Động Hóa Công Việc",
}

PILLAR_LABELS_VI = {
    "extensions": "CHROME EXTENSION",
    "apps": "APP & PHẦN MỀM",
    "pc_tips": "MẸO MÁY TÍNH",
    "ai_tools": "CÔNG CỤ AI",
}

# Target pillar mix & daily schedule (GMT+7 Vietnam)
# Auto-Throttle Growth Plan:
#   - Launch Phase (30 days: 2026-11-28 -> 2026-12-27): 3 Shorts/day + 1 Long Video (16:9)/day
#   - Steady Phase (after 1 month, >= 2026-12-28):      2 Shorts/day + 2 Long Videos/week (Wed & Sun)
LAUNCH_START_DATE = os.environ.get("YT_LAUNCH_START_DATE", "2026-11-28")
LAUNCH_DAYS = int(os.environ.get("YT_LAUNCH_DAYS", "30"))

DAILY_SLOTS_LAUNCH = [
    {"slot": 1, "time_vn": "11:30", "preferred_pillars": ["extensions", "apps"]},
    {"slot": 2, "time_vn": "17:30", "preferred_pillars": ["pc_tips", "extensions", "ai_tools"]},
    {"slot": 3, "time_vn": "20:30", "preferred_pillars": ["apps", "ai_tools", "extensions"]},
]

DAILY_SLOTS_STEADY = [
    {"slot": 1, "time_vn": "11:30", "preferred_pillars": ["extensions", "apps"]},
    {"slot": 2, "time_vn": "19:30", "preferred_pillars": ["pc_tips", "ai_tools", "extensions"]},
]

LONG_SLOT_TIME_VN = "19:00"
LONG_TOPICS_PATH = STATE_DIR / "long_topics.json"


def get_active_daily_plan(today_vn: "datetime | None" = None) -> dict[str, object]:
    """Return active daily cadence automatically: 3 Shorts + 1 Long in first 30 days, then 2 Shorts + 2 Long/week."""
    from datetime import date, datetime, timedelta, timezone

    vn_tz = timezone(timedelta(hours=7))
    now_vn = today_vn or datetime.now(vn_tz)
    start_d = date.fromisoformat(LAUNCH_START_DATE)
    days_elapsed = (now_vn.date() - start_d).days
    in_launch = days_elapsed < LAUNCH_DAYS

    if in_launch:
        return {
            "phase": "launch_30d",
            "days_elapsed": max(0, days_elapsed),
            "days_remaining": max(0, LAUNCH_DAYS - max(0, days_elapsed)),
            "shorts_count": 3,
            "long_count": 1,
            "short_slots": DAILY_SLOTS_LAUNCH,
            "long_time_vn": LONG_SLOT_TIME_VN,
            "long_weekdays": [0, 1, 2, 3, 4, 5, 6],  # Daily
        }
    # Steady phase: 2 Shorts/day + Long Video on Wednesday (2) & Sunday (6)
    is_long_day = now_vn.weekday() in (2, 6)
    return {
        "phase": "steady",
        "days_elapsed": days_elapsed,
        "days_remaining": 0,
        "shorts_count": 2,
        "long_count": 1 if is_long_day else 0,
        "short_slots": DAILY_SLOTS_STEADY,
        "long_time_vn": LONG_SLOT_TIME_VN,
        "long_weekdays": [2, 6],  # Wed & Sun
    }


DAILY_SLOTS = get_active_daily_plan()["short_slots"]

# 7 Rotating High-Retention Shorts Hook Frameworks (Anti-Repetition Marketing Doctrine)
HOOK_FRAMEWORKS = [
    {
        "id": "hidden_gem",
        "name": "Tính năng ít người để ý",
        "instruction": "Mở đầu bằng tình huống thực tế ít người để ý dù dùng máy tính mỗi ngày (KHÔNG dùng chữ 'bí mật').",
    },
    {
        "id": "stop_doing_wrong",
        "name": "Đừng làm cách cũ nữa",
        "instruction": "Mở đầu bằng câu chặn trực diện: 'Đừng ... thủ công nữa!' rồi đối chiếu sự tốn thời gian của cách cũ.",
    },
    {
        "id": "time_saved_metric",
        "name": "Con số tiết kiệm gây sốc",
        "instruction": "Mở đầu bằng 1 con số cụ thể (giảm 95% RAM, xong trong 0.1 giây, tiết kiệm 2 giờ mỗi ngày).",
    },
    {
        "id": "pain_point_agitation",
        "name": "Chạm thẳng nỗi đau PC",
        "instruction": "Mô tả tình huống cực kỳ khó chịu ai dùng máy tính cũng gặp (mở 30 tab bị lag, lỡ tắt tab, quên copy).",
    },
    {
        "id": "pro_vs_rookie",
        "name": "Dân chuyên vs người mới",
        "instruction": "So sánh cách người mới loay hoay 5 bước với cách dân công nghệ bấm đúng 1 phím/1 click.",
    },
    {
        "id": "free_killer",
        "name": "Bản miễn phí thay thế phần mềm đắt tiền",
        "instruction": "Nhấn mạnh đây là giải pháp miễn phí 100% / mã nguồn mở thay thế gọn các app thu phí đắt đỏ.",
    },
    {
        "id": "instant_challenge",
        "name": "Thử ngay trên máy của bạn",
        "instruction": "Thách người xem thử ngay 1 thao tác hoặc cài ngay tiện ích trong 10 giây để thấy kết quả tức thì.",
    },
]

# Voice settings (Free Microsoft Neural Vietnamese TTS via edge-tts)
TTS_VOICE_PRIMARY = os.environ.get("TTS_VOICE_PRIMARY", "vi-VN-NamMinhNeural")
TTS_VOICE_SECONDARY = os.environ.get("TTS_VOICE_SECONDARY", "vi-VN-HoaiMyNeural")
TTS_RATE_SHORT = os.environ.get("TTS_RATE_SHORT", "+22%")
TTS_RATE_LONG = os.environ.get("TTS_RATE_LONG", "+14%")

# Gemini Free Tier Models (verified working)
GEMINI_MODELS = [
    "gemini-3.5-flash",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-3-flash-preview",
]
LOCAL_GEMINI_KEYS_DIR = str(Path.home() / ".gemini" / "config" / "skills" / "gemini-api-keys" / "scripts")
LOCAL_GEMINI_KEY_IDS = ["key_10", "key_02", "key_03", "key_04", "key_01"]

# Minimal Clean Pro Visual Palette (Consistent across Avatar, Banner, Shorts, Long-Form & Thumbnails)
PALETTE = {
    "bg_top": (255, 255, 255),
    "bg_mid": (248, 250, 252),
    "bg_bot": (241, 245, 249),
    "ink_dark": (15, 23, 42),       # #0F172A
    "ink_muted": (71, 85, 105),     # #475569
    "card_dark": (15, 23, 42),      # #0F172A
    "accent_blue": (37, 99, 235),   # #2563EB
    "accent_sky": (59, 130, 246),   # #3B82F6
    "accent_soft": (239, 246, 255), # #EFF6FF
    "border": (226, 232, 240),      # #E2E8F0
    "success": (16, 185, 129),      # #10B981
    "amber": (245, 158, 11),        # #F59E0B
}


def resolve_font(weight: str = "bold") -> str:
    """Resolve bundled Vietnamese-safe TTF first, then OS fallback (works identically on Windows & Ubuntu Linux)."""
    bundled = {
        "extrabold": FONTS_DIR / "BeVietnamPro-ExtraBold.ttf",
        "bold": FONTS_DIR / "BeVietnamPro-Bold.ttf",
        "semibold": FONTS_DIR / "BeVietnamPro-SemiBold.ttf",
        "mono": FONTS_DIR / "JetBrainsMono-Bold.ttf",
    }
    p = bundled.get(weight, bundled["bold"])
    if p.exists() and p.stat().st_size > 10_000:
        return str(p)

    # OS fallbacks
    win_map = {
        "extrabold": r"C:\Windows\Fonts\segoeuib.ttf",
        "bold": r"C:\Windows\Fonts\segoeuib.ttf",
        "semibold": r"C:\Windows\Fonts\seguisb.ttf",
        "mono": r"C:\Windows\Fonts\consolab.ttf",
    }
    linux_map = {
        "extrabold": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "bold": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "semibold": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "mono": "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    }
    cand = win_map.get(weight) if sys.platform == "win32" else linux_map.get(weight)
    if cand and Path(cand).exists():
        return cand
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def resolve_chrome_executable() -> str | None:
    """Return system Chrome/Chromium path if available, else None (Playwright uses its bundled Chromium)."""
    env_bin = os.environ.get("CHROME_EXECUTABLE")
    if env_bin and Path(env_bin).exists():
        return env_bin
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    return shutil.which("google-chrome") or shutil.which("chromium")


def load_gemini_keys() -> list[tuple[str, str]]:
    """Load Gemini API keys cleanly: GitHub Actions Env (`GEMINI_API_KEYS` / `GEMINI_API_KEY`) first, then local manager."""
    pairs: list[tuple[str, str]] = []
    # 1. Cloud / GitHub Actions comma-separated pool
    raw_pool = os.environ.get("GEMINI_API_KEYS", "").strip()
    if raw_pool:
        for i, k in enumerate([x.strip() for x in raw_pool.split(",") if x.strip()], start=1):
            pairs.append((f"env_pool_{i}", k))
    single = os.environ.get("GEMINI_API_KEY", "").strip()
    if single and all(k != single for _, k in pairs):
        pairs.append(("env_single", single))

    # 2. Local Windows developer key vault (never committed to Git)
    if not pairs and Path(LOCAL_GEMINI_KEYS_DIR).exists():
        if LOCAL_GEMINI_KEYS_DIR not in sys.path:
            sys.path.insert(0, LOCAL_GEMINI_KEYS_DIR)
        try:
            from gemini_keys import get_key  # type: ignore

            for kid in LOCAL_GEMINI_KEY_IDS:
                try:
                    val = get_key(kid)
                    if val:
                        pairs.append((kid, val))
                except Exception:
                    continue
        except Exception:
            pass
    return pairs
