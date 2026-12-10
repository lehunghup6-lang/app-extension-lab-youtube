"""Stage 2 — Marketing Strategist & AI Scriptwriter (7 Rotating Viral Hook Frameworks).

Standalone CLI:
    python -m pipeline.02_plan_and_script --slot 1
    python -m pipeline.02_plan_and_script --pillar extensions

Outputs standardized contract into `jobs/<job_id>/`:
  - `job_meta.json` (item info, pillar, hook framework, target playlist, scheduled slot)
  - `script.json` (5-scene SHOTBOOK, A/B title candidates, SEO description, pinned comment CTA, tags)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from .common import (
    CHANNEL_NAME,
    CONTACT_EMAIL,
    DAILY_SLOTS,
    GEMINI_MODELS,
    GROWTH_INSIGHTS_PATH,
    HUB_URL,
    JOBS_DIR,
    LONG_SLOT_TIME_VN,
    LONG_TOPICS_PATH,
    PILLAR_LABELS_VI,
    PILLAR_PLAYLISTS,
    STATE_DIR,
    TTS_VOICE_PRIMARY,
    TTS_VOICE_SECONDARY,
    load_gemini_keys,
)
from .dedup_store import (
    export_git_registries,
    init_store,
    mark_item_status,
    pick_next_hook,
    pick_next_item,
    slugify,
    upsert_video_record,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def _extract_json(text: str) -> dict[str, Any]:
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    return json.loads(s)


def _sanitize_yt_meta(text: str) -> str:
    """YouTube Data API v3 rejects '<' and '>' in snippet.title / description (HTTP 400 invalidDescription)."""
    if not text:
        return ""
    s = str(text)
    s = s.replace("<->", "↔").replace("->", "→").replace("<-", "←")
    s = s.replace("=>", "⇒").replace("<=", "≤").replace(">=", "≥")
    s = s.replace("<", "").replace(">", "")
    lines = [ln for ln in s.splitlines() if ln.strip() != "-"]
    return "\n".join(lines).strip()


def call_gemini_json(prompt: str, temperature: float = 0.72) -> dict[str, Any]:
    keys = load_gemini_keys()
    if not keys:
        raise RuntimeError("No active Gemini API keys found (check GEMINI_API_KEYS secret or local vault).")
    last_err = ""
    for model in GEMINI_MODELS:
        for kid, api_key in keys:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
            payload = {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": temperature, "responseMimeType": "application/json"},
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=45) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                txt = "".join(p.get("text", "") for p in raw["candidates"][0]["content"]["parts"])
                data = _extract_json(txt)
                data["_meta_model"] = model
                data["_meta_key_id"] = kid
                return data
            except urllib.error.HTTPError as e:
                last_err = f"{model}/{kid} HTTP {e.code}: {e.read().decode('utf-8', errors='ignore')[:160]}"
            except Exception as e:
                last_err = f"{model}/{kid}: {e}"
    raise RuntimeError(f"All Gemini keys/models failed. Last error: {last_err}")


def _pick_ab_voice(pillar: str, slot: int, fmt: str = "short") -> str:
    """True 50/50 Voice A/B Test (NamMinhNeural vs HoaiMyNeural) with automatic winner lean once >=4 videos/voice."""
    if fmt == "long":
        return TTS_VOICE_PRIMARY
    if GROWTH_INSIGHTS_PATH.exists():
        try:
            ins = json.loads(GROWTH_INSIGHTS_PATH.read_text(encoding="utf-8"))
            vs = [v for v in ins.get("top_voices", []) if v.get("videos", 0) >= 4]
            if len(vs) >= 2 and vs[0]["avg_views"] >= vs[1]["avg_views"] * 1.30:
                return vs[0]["voice_id"] if slot != 3 else vs[1]["voice_id"]
        except Exception:
            pass
    # Guaranteed clean alternation: even slots / ai_tools -> HoaiMy (Female), odd slots -> NamMinh (Male)
    if slot % 2 == 0 or pillar == "ai_tools":
        return TTS_VOICE_SECONDARY
    return TTS_VOICE_PRIMARY


def plan_and_write_short(slot: int = 1, pillar_override: str = "", exclude_ids: set[int] | None = None) -> dict[str, Any]:
    init_store()
    slot_cfg = DAILY_SLOTS[(slot - 1) % len(DAILY_SLOTS)]
    preferred = [pillar_override] if pillar_override else slot_cfg["preferred_pillars"]
    item = pick_next_item(preferred_pillars=preferred, exclude_ids=exclude_ids)
    if not item:
        raise RuntimeError("Kho ý tưởng đã hết mục chưa dùng. Hãy chạy Stage 1 (`01_scrape_ideas.py`) trước!")

    extra = json.loads(item.get("extra_json") or "{}")
    preferred_hook_id = extra.get("preferred_hook", "")
    from .common import HOOK_FRAMEWORKS
    from .dedup_store import get_conn
    hook_fw = next((h for h in HOOK_FRAMEWORKS if h["id"] == preferred_hook_id), None) or pick_next_hook()
    pillar = item["pillar"]
    playlist = PILLAR_PLAYLISTS.get(pillar, PILLAR_PLAYLISTS["apps"])
    pillar_label = PILLAR_LABELS_VI.get(pillar, "CÔNG CỤ HAY")

    # Compute numbered bingeable Series Tag per pillar (e.g. "EXTENSION HAY #4", "MẸO MÁY TÍNH #2")
    series_names = {
        "extensions": "EXTENSION HAY",
        "apps": "APP ĐÁNG CÀI",
        "pc_tips": "MẸO MÁY TÍNH",
        "ai_tools": "CÔNG CỤ AI",
    }
    try:
        with get_conn() as conn:
            p_cnt = conn.execute(
                "SELECT COUNT(*) FROM videos WHERE format = 'short' AND pillar = ? AND status = 'uploaded'",
                (pillar,),
            ).fetchone()[0]
    except Exception:
        p_cnt = 0
    series_tag = f"{series_names.get(pillar, pillar_label)} #{int(p_cnt) + 1}"

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    job_id = f"{ts}_s{slot}_{slugify(item['title'])[:36]}"
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    prompt = f"""Bạn là một anh kỹ sư công nghệ / reviewer người Việt thật đang chia sẻ mẹo máy tính ngắn gọn cho bạn bè trên kênh "{CHANNEL_NAME}" (nói chuyện đời thường, tự nhiên, thẳng thắn, thực chiến).

NHIỆM VỤ: Viết kịch bản YouTube Short GIỮ CHÂN CỰC CAO (mục tiêu 26–34 giây, tổng 85–112 từ tiếng Việt) cho chủ đề:
- Nhóm nội dung / Series: {series_tag} ({pillar})
- Công cụ / Mẹo: {item['title']}
- URL chính thức: {item.get('url', '')}
- Tóm tắt gốc: {item.get('summary', '')}
- Dữ liệu bổ sung: {json.dumps(extra, ensure_ascii=False)}

KHUNG MỞ ĐẦU BẮT BUỘC CHO VIDEO NÀY (Chống lặp lại kênh):
- Kiểu Hook: [{hook_fw['name']}] — {hook_fw['instruction']}

QUY TẮC CHỐNG VĂN PHONG AI & TỐI ƯU REWATCH >100% (BẮT BUỘC):
- Viết câu nói tự nhiên như người Việt nói chuyện thật ("mình hay dùng cách này...", "anh em văn phòng rất hay dính...", "cài xong bấm một phát là ra...").
- TUYỆT ĐỐI CẤM từ sáo rỗng AI: "bí mật", "siêu đỉnh", "đỉnh cao", "nâng tầm hiệu suất", "trong thế giới số", "trong thời đại", "khám phá ngay", "thật bất ngờ", "không thể tin nổi", "đừng bỏ lỡ", "hãy like và đăng ký kênh".
- KHÔNG chào "Xin chào các bạn" ở đầu video.
- KỸ THUẬT VÒNG LẶP XEM LẠI (SEAMLESS LOOP): Cảnh 5 TUYỆT ĐỐI KHÔNG nói "nhớ lưu video nhé", "chào tạm biệt", "hết rồi" — mà kết dứt khoát bằng 1 câu chốt nối mượt quay lại nỗi đau ở Cảnh 1 HOẶC 1 câu hỏi mồi bình luận thật ngắn, tò mò (VD: "Anh em chấm món này mấy điểm trên 10? Link mình để gọn ở bio kênh — chứ cứ làm tay kiểu cũ là...").

CẤU TRÚC ĐÚNG 5 PHÂN CẢNH (scenes):
1. Cảnh 1 (`hook`, 9–14 từ, ~3.0–4.5 giây): Đánh thẳng vào nỗi đau cực cụ thể hoặc con số gây sốc theo khung [{hook_fw['name']}] để người xem KHÔNG lướt qua trong 2 giây đầu.
2. Cảnh 2 (`reveal`, 15–21 từ): Nêu thẳng tên công cụ/tiện ích/phím tắt + giải quyết gọn việc gì trong mấy giây.
3. Cảnh 3 (`feature_1`, 16–22 từ): Nói rõ thao tác thực tế khi dùng trên màn hình (nhấn ở đâu, kéo thế nào, kết quả ra sao).
4. Cảnh 4 (`feature_2`, 14–20 từ): Thêm 1 điểm đáng giá thật sự khi dùng hằng ngày (miễn phí 100%, không cần crack, nhẹ máy, phím tắt nhanh).
5. Cảnh 5 (`cta`, 11–16 từ): Câu kết ngắn gọn có câu hỏi mồi comment cụ thể (hỏi điểm số / thói quen thật của người xem) + nhắc link ở mô tả/bio, KHÔNG kéo dài lê thê để video tự lặp mượt về Cảnh 1.

ĐỊNH DẠNG MỖI CẢNH:
- "display_text": Tiếng Việt tự nhiên có dấu câu rõ, giữ nguyên tên tiếng Anh chuẩn (Chrome, Windows, RAM, PDF, Extension, Win + V...).
- "tts_text": Viết sao cho giọng đọc tiếng Việt đọc lên nghe TỰ NHIÊN NHẤT NHƯ NGƯỜI THẬT. KHÔNG phiên âm gượng gạo kiểu "Ích ten sần" hay "Cờ líp bo" — hãy thay bằng từ Việt tự nhiên ("tiện ích Chrome", "lịch sử sao chép", "trình duyệt", "công cụ"). Giữ nguyên từ quen thuộc giọng đọc chuẩn (Windows, Chrome, Google, Microsoft, RAM, AI, Mac, PDF, YouTube, App, Maps). Thay ký hiệu +, /, -> bằng chữ ("cộng", "hoặc", "vào").
- "badge_text": Nhãn ngắn 2–4 từ IN HOA thực tế (<= 22 ký tự).
- "highlight_word": 1 từ khóa chính nằm trong `display_text`.
- "visual_focus": chọn trong ["hero_card", "ui_top", "ui_center", "ui_zoom", "shortcut_card"].
- "stat_value": Con số / phím tắt ngắn (<= 11 ký tự, VD: "0đ", "Win + V", "2 giây", "95% RAM") hoặc "".
- "stat_label": Nhãn 2–3 từ dưới con số (<= 16 ký tự) hoặc "".

CÁC TRƯỜNG META, ẢNH BÌA SHOCK ĐẦU VIDEO (0:00 ĐỂ CHỌN THUMBNAIL TRÊN ĐIỆN THOẠI) & ẢNH MINH HỌA THỰC TẾ:
- "thumb_badge": 2–3 từ IN HOA gây chú ý tức thì trên cùng thumbnail (<= 16 ký tự, VD: "99% CHƯA BIẾT", "CẢNH BÁO GẤP!", "SỰ THẬT SỐC!", "ĐỪNG BỎ QUA!", "MẸO ĐỈNH 0Đ").
- "thumb_line1": ĐÚNG 2–3 từ IN HOA dòng 1 chữ KHỔNG LỒ màu TRẮNG trên thumbnail (<= 15 ký tự, VD: "WINDOWS CẤM", "MAPS MÁY TÍNH", "TẢI UNIKEY", "Ổ CỨNG 1TB", "DÙNG IDM CRACK").
- "thumb_line2": ĐÚNG 2–4 từ IN HOA dòng 2 chữ KHỔNG LỒ màu VÀNG NEON gây tò mò/cú twist (<= 18 ký tự, VD: "TẠO THƯ MỤC CON?!", "ẨN NÚT XE MÁY?!", "DÍNH VIRUS NGẦM!", "MẤT TIÊU 69GB?!", "BỎ NGAY ĐI!").
- "thumb_image_prompt": Mô tả BẰNG TIẾNG ANH (30–50 từ) cho 1 bức ảnh minh họa điện ảnh SIÊU THỰC, ĐÚNG CHỦ ĐỀ, cực kỳ thu hút (tỉ lệ dọc 9:16). Đặt chủ thể nổi bật ở NỬA GIỮA VÀ DƯỚI bức ảnh, phía trên cùng có không gian tối thoáng để đặt tiêu đề chữ to. BẮT BUỘC kết thúc bằng ", photorealistic cinematic dramatic lighting, 8k, strictly zero text, no words, no letters, no watermark".
- "scene_image_prompts": Mảng ĐÚNG 3 câu mô tả TIẾNG ANH ngắn gọn (25–40 từ/câu) cho 3 cảnh minh họa điện ảnh siêu thực theo diễn biến nội dung video (chủ thể rõ nét, góc chụp cận cảnh sống động, KHÔNG chữ trên ảnh, kết thúc bằng ", photorealistic cinematic lighting, strictly zero text, no letters").
- "hook_before": ĐÚNG 3–5 từ NGẮN GỌN, ĐÁNH THẲNG NỖI ĐAU hoặc CÂU HỎI TÒ MÒ (<= 24 ký tự, VD: "Maps PC thiếu xe máy?", "Tải Unikey dính virus!", "Windows cấm tên CON?").
- "hook_after": ĐÚNG 3–5 từ NGẮN GỌN, KẾT QUẢ BÙNG NỔ / CÚ TWIST (<= 24 ký tự, VD: "Hiện nút xe máy 1s!", "Tải đúng bản gốc 0đ", "Sự thật từ năm 1981!").
- "cover_headline": 2–4 từ GỌN MẠNH cho khung mở đầu (<= 22 ký tự, IN HOA, KHÔNG dùng chữ "BÍ MẬT").
- "cover_sub": 4–7 từ nói thẳng lợi ích thực tế (<= 40 ký tự).
- "video_title": Tiêu đề tự nhiên gây tò mò mạnh (<= 66 ký tự, kết thúc bằng " #Shorts", KHÔNG dùng "Bí Mật" hay "Siêu Đỉnh").
- "video_title_alt": 1 phương án tiêu đề khác góc tiếp cận (<= 66 ký tự, kết thúc bằng " #Shorts").
- "viewer_benefit_summary": ĐÚNG 1 câu ngắn (< 120 ký tự) nói thẳng công cụ này giúp việc gì (KHÔNG viết meta kiểu "Mở đầu bằng...").
- "pinned_comment": 1 câu bình luận ghim tự nhiên gồm tên chính xác của công cụ/tiện ích + 1 câu hỏi mồi tranh luận/chấm điểm ngắn.
- "tags": 10–12 từ khóa SEO tiếng Việt & tên công cụ.
- "hashtags": 4–5 hashtag bắt đầu bằng # (bắt buộc có #Shorts và #AppExtensionLab).

Trả về DUY NHẤT 1 JSON hợp lệ:
{{
  "thumb_badge": "...",
  "thumb_line1": "...",
  "thumb_line2": "...",
  "thumb_image_prompt": "...",
  "scene_image_prompts": ["...", "...", "..."],
  "hook_before": "...",
  "hook_after": "...",
  "cover_headline": "...",
  "cover_sub": "...",
  "video_title": "...",
  "video_title_alt": "...",
  "viewer_benefit_summary": "...",
  "pinned_comment": "...",
  "tags": ["..."],
  "hashtags": ["#Shorts", "#AppExtensionLab", "..."],
  "scenes": [
    {{
      "role": "hook",
      "display_text": "...",
      "tts_text": "...",
      "badge_text": "...",
      "highlight_word": "...",
      "visual_focus": "ui_top",
      "stat_value": "",
      "stat_label": ""
    }}
  ]
}}"""

    script = call_gemini_json(prompt, temperature=0.78)

    official_url = (item.get("url") or "").strip()
    store_url = (extra.get("store_url") or "").strip()
    raw_name_src = extra.get("app_name") or item["title"].split("—")[0].split(":")[0]
    clean_tool_name = re.sub(r"\s*\([^)]*\)\s*$", "", raw_name_src).strip()[:44] or item["title"][:40]
    if official_url or store_url:
        lines_u = []
        if store_url and store_url != official_url:
            lines_u.append(f"- Chrome Web Store: {store_url}")
        if official_url:
            lines_u.append(f"- Link {clean_tool_name}: {official_url}")
        lines_u.append(f"- Kho tổng hợp toàn bộ công cụ & tiện ích miễn phí: {HUB_URL}")
        link_block = "Link tải / dùng thử:\n" + "\n".join(lines_u) + "\n\n"
    else:
        shortcut_s = _sanitize_yt_meta(extra.get("shortcut", clean_tool_name))
        cmd_s = _sanitize_yt_meta(extra.get("command", ""))
        tip_lines = [f"- {shortcut_s}"] if shortcut_s else []
        if cmd_s and cmd_s != shortcut_s:
            tip_lines.append(f"- {cmd_s}")
        tip_lines.append(f"- Kho tổng hợp công cụ miễn phí của kênh: {HUB_URL}")
        link_block = "Thao tác nhanh:\n" + "\n".join(tip_lines) + "\n\n"
    hashtags_str = " ".join(script.get("hashtags", ["#Shorts", "#AppExtensionLab", "#ThuThuatMayTinh"]))
    summary_line = _sanitize_yt_meta(script.get("viewer_benefit_summary") or script.get("short_hook_summary") or item.get("summary", ""))
    pinned_q = _sanitize_yt_meta(script.get("pinned_comment", "Anh em chấm công cụ này mấy điểm trên 10? Comment bên dưới nhé."))

    # Rotate 4 natural human description structures so videos don't share an identical bot template
    desc_variant = abs(hash(job_id)) % 4
    if desc_variant == 0:
        description = f"{summary_line}\n\n{link_block}{pinned_q}\n\n{hashtags_str}"
    elif desc_variant == 1:
        description = f"{summary_line}\n\n{link_block}Theo dõi {CHANNEL_NAME} để xem thêm loạt {series_tag.lower()} gọn nhẹ.\n{pinned_q}\n\n{hashtags_str}"
    elif desc_variant == 2:
        description = f"{summary_line}\n\n{link_block}Câu hỏi nhỏ: {pinned_q}\n\n{hashtags_str}"
    else:
        description = f"{summary_line}\n\n{link_block}Xem đủ bộ công cụ mình gom sẵn tại {HUB_URL}. {pinned_q}\n\n{hashtags_str}"
    description = _sanitize_yt_meta(description)
    script["video_title"] = _sanitize_yt_meta(script.get("video_title") or item["title"])[:95]

    voice_id = _pick_ab_voice(pillar, slot, fmt="short")
    script.update(
        {
            "job_id": job_id,
            "item_id": item["id"],
            "format": "short",
            "slot": slot,
            "voice_id": voice_id,
            "scheduled_time_vn": slot_cfg["time_vn"],
            "hook_id": hook_fw["id"],
            "hook_name": hook_fw["name"],
            "series_tag": series_tag,
            "video_description": description,
            "playlist": playlist,
            "pillar": pillar,
            "pillar_label": pillar_label,
            "item_title": item["title"],
            "item_url": official_url,
            "extra": extra,
        }
    )

    (job_dir / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    (job_dir / "caption.txt").write_text(
        f"TITLE: {script['video_title']}\n"
        f"ALT TITLE (A/B): {script.get('video_title_alt', '')}\n"
        f"PLAYLIST: {playlist}\n"
        f"HOOK STYLE: {hook_fw['name']}\n\n"
        f"--- DESCRIPTION ---\n{description}\n\n"
        f"--- PINNED COMMENT ---\n{script.get('pinned_comment', '')}\n",
        encoding="utf-8",
    )

    mark_item_status(item["id"], "scripted")
    upsert_video_record(
        {
            "job_id": job_id,
            "item_id": item["id"],
            "format": "short",
            "pillar": pillar,
            "hook_id": hook_fw["id"],
            "voice_id": voice_id,
            "title": script["video_title"],
            "description": description,
            "pinned_comment": script.get("pinned_comment", ""),
            "tags": script.get("tags", []),
            "playlist": playlist,
            "scheduled_for": f"{datetime.now().strftime('%Y-%m-%d')} {slot_cfg['time_vn']}",
            "status": "scripted",
        }
    )
    export_git_registries()

    return {
        "stage": "02_plan_and_script",
        "job_id": job_id,
        "job_dir": str(job_dir),
        "item_title": item["title"],
        "pillar": pillar,
        "hook_id": hook_fw["id"],
        "video_title": script["video_title"],
        "model": script.get("_meta_model"),
    }


def _pick_next_long_topic() -> dict[str, Any]:
    """Pick the next unused compilation topic from state/long_topics.json, or auto-compose a fresh 4-tool topic."""
    data = {"long_topics": []}
    if LONG_TOPICS_PATH.exists():
        try:
            data = json.loads(LONG_TOPICS_PATH.read_text(encoding="utf-8"))
        except Exception:
            data = {"long_topics": []}

    topics = data.get("long_topics", [])
    for t in topics:
        if t.get("status", "new") == "new":
            t["status"] = "used"
            t["used_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            LONG_TOPICS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            return t

    # Auto-compose a focused Single-Topic Deep-Dive around 1 user-owned app (NEVER mash 4 random unrelated tools!)
    used_ids = {t.get("id", "") for t in topics}
    my_apps_path = STATE_DIR / "my_apps.json"
    my_apps = []
    if my_apps_path.exists():
        my_apps = [a for a in json.loads(my_apps_path.read_text(encoding="utf-8")).get("my_apps", []) if a.get("enabled", True)]

    idx_num = len(topics) + 1
    chosen_app = my_apps[(idx_num - 1) % len(my_apps)] if my_apps else None
    chapters: list[dict[str, str]] = []
    if chosen_app:
        feats = chosen_app.get("key_features") or [chosen_app.get("tagline", "")]
        chapters = [
            {"name": f"Phần 1: Nỗi đau thực tế & Vì sao cần {chosen_app['name'].split('—')[0].strip()}", "url": chosen_app.get("url", ""), "note": chosen_app.get("pain_point", "")},
            {"name": "Phần 2: Cài đặt & Kích hoạt chuẩn trong 10 giây", "url": chosen_app.get("store_url") or chosen_app.get("url", ""), "note": feats[0]},
            {"name": "Phần 3: Khai thác tính năng ăn tiền nhất hằng ngày", "url": chosen_app.get("url", ""), "note": feats[1] if len(feats) > 1 else feats[0]},
            {"name": "Phần 4: Mẹo tối ưu nâng cao & Lưu ý dùng hiệu quả", "url": chosen_app.get("url", ""), "note": feats[2] if len(feats) > 2 else chosen_app.get("free_tier_note", "")},
        ]
    pillar = chosen_app.get("pillar", "extensions") if chosen_app else "pc_tips"
    new_topic = {
        "id": f"deep_auto_{idx_num:03d}_{datetime.now().strftime('%Y%m%d')}",
        "mode": "deep_dive_howto",
        "pillar": pillar,
        "title": f"Hướng Dẫn Toàn Tập {chosen_app['name'].split('—')[0].strip()} Từ A Đến Z (Cập Nhật 2026)" if chosen_app else f"Hướng Dẫn Tối Ưu Windows 11 & Chrome Chuẩn Kỹ Sư (Phần {idx_num})",
        "angle": chosen_app.get("tagline", "Đi sâu 1 chủ đề duy nhất, rõ ràng từng bước làm được ngay") if chosen_app else "Giải quyết triệt để 1 vấn đề thực tế trên máy tính",
        "featured_my_app": chosen_app["id"] if chosen_app else "",
        "chapters": chapters,
        "status": "used",
        "used_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    if new_topic["id"] not in used_ids:
        topics.append(new_topic)
        data["long_topics"] = topics
        LONG_TOPICS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return new_topic


def plan_and_write_long() -> dict[str, Any]:
    """Generate a high-retention 3.0–4.5 minute 16:9 Single-Topic Deep-Dive Documentary / Masterclass script."""
    init_store()
    topic = _pick_next_long_topic()
    pillar = topic.get("pillar", "extensions")
    playlist = PILLAR_PLAYLISTS.get(pillar, PILLAR_PLAYLISTS["extensions"])
    pillar_label = PILLAR_LABELS_VI.get(pillar, "CÔNG CỤ HAY")
    # Support cohesive `chapters` (V5 Single-Topic Deep-Dive) or legacy `tools`
    chapters = (topic.get("chapters") or topic.get("tools") or [])[:4]

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    job_id = f"{ts}_long_{slugify(topic['title'])[:32]}"
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    long_mode = topic.get("mode", "deep_dive_howto")
    mode_directive = (
        "ĐỊNH DẠNG GIẢI MÃ / KỂ CHUYỆN CÔNG NGHỆ SÂU (TECH EXPLAINER): Dẫn dắt 1 mạch chuyện tò mò xuyên suốt, giải thích cơ chế thật bằng ví dụ dễ hình dung và cú lật ngược trực giác ở từng chương — KHÔNG liệt kê khô khan."
        if long_mode == "tech_explainer"
        else "ĐỊNH DẠNG HƯỚNG DẪN CHUYÊN SÂU 1 CHỦ ĐỀ (SINGLE-TOPIC MASTERCLASS): Giữ 100% nội dung xoay quanh ĐÚNG 1 vấn đề/công cụ duy nhất trong tiêu đề. Đi sâu từng bước cụ thể (nêu rõ phím tắt, đường dẫn cài đặt, lệnh thật, sai lầm cần tránh), KHÔNG lan man sang công cụ không liên quan!"
    )

    prompt = f"""Bạn là một anh kỹ sư công nghệ người Việt đang quay video YouTube ngang 16:9 CHUYÊN SÂU (phong cách tài liệu thực chiến, mạch lạc, đi sâu chi tiết như Duy Luân / Dương Dê / Veritasium) cho kênh "{CHANNEL_NAME}".

NHIỆM VỤ: Viết kịch bản Video Dài CHUYÊN SÂU 1 CHỦ ĐỀ (thời lượng mục tiêu 3.0 – 4.3 phút, tổng 440–560 từ tiếng Việt) cho:
- Chủ đề trọng tâm: {topic['title']}
- Định hướng nội dung: {topic.get('angle', '')}
- {mode_directive}
- Dàn ý ĐÚNG {len(chapters)} chương liền mạch (tool_index 0..{len(chapters)-1}):
{json.dumps(chapters, ensure_ascii=False, indent=2)}

QUY TẮC NỘI DUNG CHẤT LƯỢNG CAO & CHỐNG VĂN PHONG AI (BẮT BUỘC):
- TUYỆT ĐỐI KHÔNG đọc lướt quảng cáo sáo rỗng hay lặp lại mô tả trang chủ! Phải nói SÂU vào: **tại sao nó xảy ra / cơ chế thật / thao tác bấm chính xác ở đâu / con số thực tế / sai lầm 90% người dùng hay mắc / mẹo nâng cao ít ai để ý**.
- Nói tự nhiên như kỹ sư chia sẻ trực tiếp ("điểm dễ chết nhất ở bước này là...", "nhiều anh em tưởng tắt thế là xong nhưng thực ra...", "chỉ cần nhấn tổ hợp...").
- TUYỆT ĐỐI CẤM văn phong AI: "bí mật", "siêu đỉnh", "đỉnh cao", "nâng tầm hiệu suất", "trong thế giới số", "trong thời đại", "khám phá ngay", "thật bất ngờ", "không thể tin nổi", "đừng bỏ lỡ", "hãy like và đăng ký kênh".
- KHÔNG chào "Xin chào các bạn...". Ngay 5 giây đầu (`intro`) xác nhận thẳng lời hứa tiêu đề + đánh vào nỗi đau/cú sốc để chặn tụt view 30s đầu.
- NẾU nhắc tới Chrome Extension của `taitruyentuyoutube.pages.dev`, BẮT BUỘC ghi rõ "sắp ra mắt / đang chờ duyệt Chrome Web Store, dùng ngay bản Web miễn phí trong lúc chờ".

CẤU TRÚC ĐÚNG {len(chapters) * 2 + 2} PHÂN CẢNH (scenes — mỗi cảnh ~14–22 giây đổi hình liên tục giữ mắt người xem!):
1. Cảnh 0 (`role`: "intro", `tool_index`: 0, 32–42 từ): Cold Open đánh thẳng cú sốc/vấn đề của tiêu đề + hứa giải quyết trọn vẹn trong vài phút tới (KHÔNG liệt kê nhàm chán).
2. Với MỖI chương k từ 0 đến {len(chapters)-1}, viết ĐÚNG 2 cảnh liên tiếp (`tool_index`: k):
   - Cảnh `tool_intro` (46–58 từ): Giải thích sâu bản chất vấn đề / cơ chế thật / vì sao bước k+1 cực kỳ quan trọng (có con số hoặc tình huống cụ thể).
   - Cảnh `tool_demo` (48–62 từ): Hướng dẫn thao tác thực tế CHI TIẾT TỪNG BƯỚC (nêu rõ phím tắt, menu, đường dẫn, tên nút) + 1 Pattern Interrupt / mẹo ẩn hoặc cảnh báo lỗi hay gặp!
3. Cảnh cuối (`role`: "outro", `tool_index`: 0, 28–38 từ): Chốt lại 1 bài học/giá trị đọng nhất + 1 câu hỏi mở kích bình luận thực tế + gợi ý xem tiếp video liên quan trong phần mô tả.

ĐỊNH DẠNG MỖI CẢNH:
- "role": "intro" | "tool_intro" | "tool_demo" | "outro"
- "tool_index": số nguyên 0..{len(chapters)-1}
- "chapter_title": tên chương ngắn gọn cho mục lục YouTube (<= 40 ký tự)
- "display_text": Tiếng Việt tự nhiên có dấu câu rõ ràng.
- "tts_text": Viết tự nhiên để giọng đọc tiếng Việt đọc mượt (KHÔNG phiên âm gượng; đổi "extension" -> "tiện ích Chrome", thay +, /, -> bằng chữ).
- "badge_text": Nhãn ngắn 2–4 từ IN HOA cho phần đang nói (<= 22 ký tự).
- "stat_value": Phím tắt / Lệnh / Con số quan trọng nhất của cảnh để hiện nổi khối trên màn hình (<= 26 ký tự, dùng dấu `>` thay mũi tên Unicode, VD: "Win + R > mrt", "chrome://flags", "60 PHÚT OFFLINE", "5MB = 1 TẤN") hoặc "".
- "stat_label": Nhãn giải thích cực ngắn bên dưới (<= 24 ký tự) hoặc "".
- "key_point": 1 câu tóm tắt đắt giá (< 64 ký tự).
- "visual_prompt": Mô tả BẰNG TIẾNG ANH (25–40 từ) cho 1 khung hình minh họa điện ảnh 16:9 SIÊU THỰC đúng nội dung cảnh này (góc chụp sống động, ánh sáng điện ảnh tối sang trọng, kết thúc bằng ", widescreen 16:9 photorealistic cinema lighting, 8k, strictly zero text, no words, no letters").

CÁC TRƯỜNG META & THUMBNAIL 16:9 KHÔNG KHUNG CHUẨN SKILL (TUYỆT ĐỐI KHÔNG CÓ "#Shorts"):
- "video_title": Tiêu đề YouTube ngang hấp dẫn, tự nhiên (45–75 ký tự, KHÔNG có #Shorts).
- "thumb_kicker": 2–3 từ IN HOA ngắn gắt trên cùng (<= 14 ký tự, VD: "CẢNH BÁO PC!", "SỰ THẬT SỐC!", "LÀM NGAY!").
- "thumb_line1": ĐÚNG 1–3 từ IN HOA dòng 1 màu TRẮNG khổng lồ (<= 12 ký tự, KHÔNG lặp y hệt tiêu đề!).
- "thumb_line2": ĐÚNG 1–3 từ IN HOA dòng 2 màu VÀNG NEON gây tò mò mạnh (<= 12 ký tự).
- "thumb_line3": 0–2 từ IN HOA dòng 3 màu ĐỎ CAM nhấn sốc (<= 11 ký tự, hoặc "" nếu 2 dòng đã đủ mạnh).
- "thumb_image_prompt": Mô tả BẰNG TIẾNG ANH (35–55 từ) cho ảnh nền Thumbnail 16:9 (`1280x720`) SIÊU THỰC TRÀN VIỀN: đặt chủ thể kịch tính sáng rực ở **NỬA BÊN PHẢI khung hình**, chừa **NỬA BÊN TRÁI tối thoáng mượt** để đặt chữ khổng lồ, kết thúc bằng ", widescreen 16:9 dramatic cinema lighting, 8k editorial photography, strictly zero text, no words, no letters, no watermark".
- "viewer_benefit_summary": 2 câu trả lời trực tiếp chuẩn SEO/AEO (< 200 ký tự).
- "pinned_comment": 1 câu bình luận ghim tự nhiên khơi gợi người xem chia sẻ trải nghiệm thật.
- "tags": 12–15 từ khóa SEO tiếng Việt.
- "hashtags": 3–4 hashtag (KHÔNG có #Shorts, có #AppExtensionLab).

Trả về DUY NHẤT 1 JSON hợp lệ:
{{
  "video_title": "...",
  "thumb_kicker": "...",
  "thumb_line1": "...",
  "thumb_line2": "...",
  "thumb_line3": "...",
  "thumb_image_prompt": "...",
  "viewer_benefit_summary": "...",
  "pinned_comment": "...",
  "tags": ["..."],
  "hashtags": ["#AppExtensionLab", "..."],
  "scenes": [
    {{
      "role": "intro",
      "tool_index": 0,
      "chapter_title": "Mở đầu",
      "display_text": "...",
      "tts_text": "...",
      "badge_text": "...",
      "stat_value": "",
      "stat_label": "",
      "key_point": "...",
      "visual_prompt": "..."
    }}
  ]
}}"""

    script = call_gemini_json(prompt, temperature=0.76)

    # Keep thumb_headline populated cleanly for Stage 5 QC audit & compound packaging checks
    if not script.get("thumb_headline"):
        parts_h = [script.get("thumb_line1", ""), script.get("thumb_line2", ""), script.get("thumb_line3", "")]
        script["thumb_headline"] = " ".join(x.strip() for x in parts_h if x and x.strip())[:34]

    # Strip any accidental #Shorts from long-form title/hashtags and sanitize '<' / '>' for YouTube API
    raw_title = re.sub(r"\s*#shorts\b", "", script.get("video_title") or topic["title"], flags=re.IGNORECASE).strip()
    script["video_title"] = _sanitize_yt_meta(raw_title)[:95]
    clean_hashtags = [h for h in script.get("hashtags", ["#AppExtensionLab", "#PhanMemHay", "#ThuThuatMayTinh"]) if "#shorts" not in h.lower()]
    if "#AppExtensionLab" not in clean_hashtags:
        clean_hashtags.insert(0, "#AppExtensionLab")
    script["hashtags"] = clean_hashtags[:4]

    # Deduplicate tool/resource links so 1 single-app deep-dive doesn't repeat the same URL 4 times!
    link_lines = []
    seen_urls: set[str] = set()
    for t in chapters:
        u = (t.get("url") or "").strip()
        su = (t.get("store_url") or "").strip()
        if not u and not su:
            continue
        key = (u or su).lower().rstrip("/")
        if key in seen_urls:
            continue
        seen_urls.add(key)
        nm = re.sub(r"\s*\([^)]*\)\s*$", "", t["name"].split("—")[0].split(":")[-1]).strip() or t["name"]
        if su and su != u:
            link_lines.append(f"- {nm}: {u} (Chrome Web Store: {su})")
        elif u:
            link_lines.append(f"- {nm}: {u}")
    links_block = (
        ("Tài nguyên & công cụ chính thức trong video:\n" + "\n".join(link_lines) + "\n") if link_lines else ""
    ) + f"Kho tổng hợp toàn bộ công cụ miễn phí của kênh: {HUB_URL}"

    summary_line = _sanitize_yt_meta(script.get("viewer_benefit_summary") or topic.get("angle", ""))
    pinned_q = _sanitize_yt_meta(script.get("pinned_comment", "Anh em đã thử bước nào hiệu quả nhất? Comment chia sẻ bên dưới nhé."))
    description = _sanitize_yt_meta(
        f"{summary_line}\n\n"
        f"{links_block}\n\n"
        f"{{{{CHAPTERS}}}}\n\n"
        f"{pinned_q}\n\n"
        f"{' '.join(script['hashtags'])}"
    )

    long_voice = _pick_ab_voice(pillar, 1, fmt="long")
    script.update(
        {
            "job_id": job_id,
            "item_id": None,
            "long_topic_id": topic["id"],
            "format": "long",
            "slot": 1,
            "voice_id": long_voice,
            "long_mode": long_mode,
            "scheduled_time_vn": LONG_SLOT_TIME_VN,
            "hook_id": "long_deep_dive",
            "hook_name": "Single-Topic Deep-Dive Masterclass",
            "video_description": description,
            "playlist": playlist,
            "pillar": pillar,
            "pillar_label": pillar_label,
            "item_title": topic["title"],
            "item_url": next((c.get("url", "") for c in chapters if c.get("url")), ""),
            "tools": chapters,
            "extra": {"long_topic_id": topic["id"], "featured_my_app": topic.get("featured_my_app", "")},
        }
    )

    (job_dir / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    (job_dir / "caption.txt").write_text(
        f"TITLE: {script['video_title']}\nPLAYLIST: {playlist}\nFORMAT: LONG 16:9\n\n--- DESCRIPTION ---\n{description}\n",
        encoding="utf-8",
    )

    upsert_video_record(
        {
            "job_id": job_id,
            "format": "long",
            "pillar": pillar,
            "hook_id": "long_listicle",
            "voice_id": long_voice,
            "title": script["video_title"],
            "description": description,
            "pinned_comment": pinned_q,
            "tags": script.get("tags", []),
            "playlist": playlist,
            "scheduled_for": f"{datetime.now().strftime('%Y-%m-%d')} {LONG_SLOT_TIME_VN}",
            "status": "scripted",
        }
    )
    export_git_registries()

    return {
        "stage": "02_plan_and_script",
        "format": "long",
        "job_id": job_id,
        "job_dir": str(job_dir),
        "item_title": topic["title"],
        "pillar": pillar,
        "hook_id": "long_listicle",
        "video_title": script["video_title"],
        "model": script.get("_meta_model"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 2: Plan topic & generate viral Marketing SHOTBOOK script")
    parser.add_argument("--format", choices=["short", "long"], default="short")
    parser.add_argument("--slot", type=int, default=1, help="Daily slot (1=11:30, 2=17:30, 3=20:30)")
    parser.add_argument("--pillar", type=str, default="", help="Optional pillar override (extensions/apps/pc_tips/ai_tools)")
    args = parser.parse_args()
    res = plan_and_write_long() if args.format == "long" else plan_and_write_short(slot=args.slot, pillar_override=args.pillar)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
