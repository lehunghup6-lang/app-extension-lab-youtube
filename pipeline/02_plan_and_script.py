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
    JOBS_DIR,
    PILLAR_LABELS_VI,
    PILLAR_PLAYLISTS,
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
    hook_fw = next((h for h in HOOK_FRAMEWORKS if h["id"] == preferred_hook_id), None) or pick_next_hook()
    pillar = item["pillar"]
    playlist = PILLAR_PLAYLISTS.get(pillar, PILLAR_PLAYLISTS["apps"])
    pillar_label = PILLAR_LABELS_VI.get(pillar, "CÔNG CỤ HAY")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    job_id = f"{ts}_s{slot}_{slugify(item['title'])[:36]}"
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    prompt = f"""Bạn là Giám đốc Tăng trưởng YouTube Shorts & Biên kịch cho kênh công nghệ tiếng Việt "{CHANNEL_NAME}" (phong cách Apple/Notion: thông minh, thực chiến, ngắn gọn đắt giá, KHÔNG nói sáo rỗng).

NHIỆM VỤ: Viết kịch bản YouTube Short chuẩn Retention cao (thời lượng mục tiêu 30–38 giây, tổng 95–125 từ tiếng Việt) cho chủ đề:
- Nhóm nội dung: {pillar_label} ({pillar})
- Công cụ / Mẹo: {item['title']}
- URL chính thức: {item.get('url', '')}
- Tóm tắt gốc: {item.get('summary', '')}
- Dữ liệu bổ sung: {json.dumps(extra, ensure_ascii=False)}

KHUNG HOOK BẮT BUỘC CHO VIDEO NÀY (Chống lặp lại kênh):
- Kiểu Hook: [{hook_fw['name']}] — {hook_fw['instruction']}

QUY TẮC MARKETING & GIỮ CHÂN NGƯỜI XEM (BẮT BUỘC):
1. ĐÚNG 5 phân cảnh (scenes):
   - Cảnh 1 (`hook`): NGẮN GỌN SẮC BÉN **10–15 từ** (~3–4.5 giây vàng đầu tiên!) — đánh trúng nỗi đau hoặc con số gây tò mò theo đúng khung [{hook_fw['name']}]. CẤM chào "Xin chào các bạn".
   - Cảnh 2 (`reveal`, 16–22 từ): Bật mí tên công cụ/extension/phím tắt + giá trị cốt lõi rõ ràng nhất.
   - Cảnh 3 (`feature_1`, 16–22 từ): Demo lợi ích số 1 kèm con số hoặc tình huống thực tế trên máy tính.
   - Cảnh 4 (`feature_2`, 16–22 từ): Mẹo dùng nâng cao hoặc bước kích hoạt nhanh 1-2 giây.
   - Cảnh 5 (`cta`, 15–20 từ): Kết hợp **Comment Bait** tự nhiên (đặt 1 câu hỏi ngắn kích thích người xem bình luận tên app họ đang dùng hoặc chấm điểm) + kêu gọi Lưu video & Đăng ký `{CHANNEL_NAME}`.
2. Định dạng mỗi cảnh:
   - "display_text": Tiếng Việt chuẩn có dấu câu rõ ràng, giữ nguyên thuật ngữ tiếng Anh đúng chính tả (Chrome, RAM, Windows, Extension, OneTab, Win + V...).
   - "tts_text": Tối ưu cho giọng đọc `vi-VN-NamMinhNeural`. Giữ nguyên từ phổ biến giọng đọc mượt (Windows, Chrome, Google, Microsoft, RAM, AI, Mac, PDF, App, YouTube); chỉ phiên âm nhẹ tên ghép lạ (VD: OneTab -> Oăn Táp, PowerToys -> Pao ơ Toi, LocalSend -> Lô cồ Sen, Extension -> Ích ten sần, Clipboard -> Cờ líp bo, Bitwarden -> Bít goa đần). Thay ký hiệu +, /, -> bằng chữ ("cộng", "hoặc", "vào").
   - "badge_text": Nhãn siêu ngắn 2–4 từ IN HOA nổi bật (<= 22 ký tự).
   - "highlight_word": 1 từ khóa đắt giá nằm trong `display_text`.
   - "visual_focus": chọn trong ["hero_card", "ui_top", "ui_center", "ui_zoom", "shortcut_card"].
   - "stat_value": Con số / phím tắt ngắn (<= 11 ký tự, VD: "95% RAM", "0đ", "Win + V", "0.1 giây") hoặc "".
   - "stat_label": Nhãn 2–3 từ dưới con số (<= 16 ký tự) hoặc "".
3. "cover_headline": 2–4 từ CỰC MẠNH cho bìa 0.4s đầu (<= 22 ký tự, IN HOA).
4. "cover_sub": 4–7 từ giải thích lợi ích ngay lập tức (<= 40 ký tự).
5. "video_title": Tiêu đề tối ưu CTR (<= 66 ký tự, kết thúc bằng " #Shorts").
6. "video_title_alt": 1 phương án tiêu đề A/B test khác góc tiếp cận (<= 66 ký tự, kết thúc bằng " #Shorts").
7. "viewer_benefit_summary": ĐÚNG 1 câu ngắn gọn (< 120 ký tự) giới thiệu công cụ/lợi ích dành trực tiếp cho NGƯỜI XEM đọc ở đầu mô tả (TUYỆT ĐỐI KHÔNG viết lời giải thích kịch bản kiểu "Mở đầu bằng...").
8. "pinned_comment": 1 bình luận ghim sẵn kích thích tương tác (gồm tên chính xác của app/extension để người xem dễ copy tìm + 1 câu hỏi ngắn).
9. "tags": 10–12 từ khóa SEO tiếng Việt & tên công cụ.
10. "hashtags": 4–5 hashtag bắt đầu bằng # (bắt buộc có #Shorts và #AppExtensionLab).

Trả về DUY NHẤT 1 JSON hợp lệ:
{{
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

    script = call_gemini_json(prompt, temperature=0.74)

    official_url = (item.get("url") or "").strip()
    store_url = (extra.get("store_url") or "").strip()
    if official_url or store_url:
        lines_u = []
        if store_url and store_url != official_url:
            lines_u.append(f"• Cài trên Chrome Web Store: {store_url}")
        if official_url:
            lines_u.append(f"• Trang chủ / Hướng dẫn ({item['title'].split('—')[0].strip()}): {official_url}")
        link_block = "🔗 Link tải chính thức:\n" + "\n".join(lines_u) + "\n\n"
    else:
        link_block = (
            f"⌨️ Phím tắt / Thao tác:\n• {extra.get('shortcut', item['title'])}\n"
            f"• {extra.get('command', '')}\n\n"
        )
    hashtags_str = " ".join(script.get("hashtags", ["#Shorts", "#AppExtensionLab", "#ThuThuatMayTinh"]))
    summary_line = script.get("viewer_benefit_summary") or script.get("short_hook_summary") or item.get("summary", "")
    description = (
        f"🔎 {summary_line}\n\n"
        f"{link_block}"
        f"💬 {script.get('pinned_comment', 'Bạn đang dùng công cụ nào hay hơn? Bình luận bên dưới nhé!')}\n\n"
        f"📌 Đăng ký kênh {CHANNEL_NAME} để cập nhật 2 video mẹo máy tính, app hay & extension mỗi ngày!\n\n"
        f"{hashtags_str}"
    )

    script.update(
        {
            "job_id": job_id,
            "item_id": item["id"],
            "format": "short",
            "slot": slot,
            "scheduled_time_vn": slot_cfg["time_vn"],
            "hook_id": hook_fw["id"],
            "hook_name": hook_fw["name"],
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 2: Plan topic & generate viral Marketing SHOTBOOK script")
    parser.add_argument("--slot", type=int, default=1, help="Daily slot (1=11:30, 2=19:30)")
    parser.add_argument("--pillar", type=str, default="", help="Optional pillar override (extensions/apps/pc_tips/ai_tools)")
    args = parser.parse_args()
    res = plan_and_write_short(slot=args.slot, pillar_override=args.pillar)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
