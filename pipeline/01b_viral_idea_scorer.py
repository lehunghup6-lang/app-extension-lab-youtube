"""Stage 1B — Strict AI Viral Idea Scorer & Quality Gatekeeper.

Standalone CLI:
    python -m pipeline.01b_viral_idea_scorer --audit-all
    python -m pipeline.01b_viral_idea_scorer --only-unscored

Evaluates every organic candidate idea in `state/content_hub.db` on a strict 100-point
Vietnamese YouTube Shorts viral rubric:
  - Mass Appeal in Vietnam (0-25): relevant to everyday PC/office/student users (rejects niche dev/CLI toys!)
  - 3-Second Hook Curiosity / Shock / Pain (0-25): fear of malware, huge time-saver, free crack killer, or mind-blowing fun fact
  - Mobile Visual Clarity (0-20): clear Before/After or visual trick on a 6-inch phone screen
  - Comment / Share / Rewatch Trigger (0-15): viewers want to test it immediately or debate in comments
  - Free Utility & Channel Fit (0-15): 100% safe, free, fits App & Extension Lab

Gate Rule:
  - score >= MIN_VIRAL_SCORE (82) -> kept active (`status = 'new'`), priority & score calibrated by real viral strength
  - score < 82 -> archived (`status = 'rejected_low_viral'`) so the channel NEVER wastes a daily upload on boring low-view topics!
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
from typing import Any

from .dedup_store import export_git_registries, get_conn, init_store

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

MIN_VIRAL_SCORE = 82
PROTECTED_SOURCES = {"my_app_promo", "priority_promo", "vn_mass_pain", "vn_fun_fact"}


def _score_batch_with_gemini(batch: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    s2 = importlib.import_module("pipeline.02_plan_and_script")
    compact = [
        {
            "id": r["id"],
            "pillar": r["pillar"],
            "source": r["source"],
            "title": r["title"][:95],
            "summary": (r["summary"] or "")[:160],
        }
        for r in batch
    ]
    prompt = f"""Bạn là Giám đốc Nội dung YouTube Shorts công nghệ tại Việt Nam (mục tiêu video đạt 50K–500K views).
Hãy chấm điểm KHẮT KHE (thang 0–100) mức độ DỄ VIRAL & HẤP DẪN trên YouTube Shorts Việt Nam cho danh sách ý tưởng sau:

{json.dumps(compact, ensure_ascii=False, indent=1)}

TIÊU CHÍ CHẤM ĐIỂM NGHIÊM NGẶT (tổng 100đ):
1. Đại chúng tại Việt Nam (0–25đ): Dân văn phòng, sinh viên, người dùng PC/Chrome/Laptop phổ thông đều quan tâm.
   - CHẤM THẤP (<65đ) NGAY LẬP TỨC cho: công cụ lập trình ngách, CLI/DevOps, framework code, startup Product Hunt lạ hoắc không ai cần, web tiếng Anh khó hiểu.
   - CHẤM CAO (85–98đ) cho: Cảnh báo virus/lừa đảo/lộ dữ liệu, Thay thế phần mềm crack (IDM/Office/WinRAR/Photoshop/Adobe), Fun Fact công nghệ / Sự thật bất ngờ / Trò ẩn PC, Mẹo cứu ổ C / tăng tốc RAM / phím tắt Windows/Chrome cực tiện, công cụ AI miễn phí ai cũng dùng được.
2. Sức hút Hook 3 giây (0–25đ): Có câu mở đầu gây sốc/tò mò/nỗi đau rõ ràng khiến người xem dừng lướt ngay.
3. Độ rõ ràng trên màn hình điện thoại (0–20đ): Dễ minh họa Before/After rõ ràng, không phải đọc trang docs chữ nhỏ.
4. Kích bình luận & xem lại (0–15đ): Khiến người xem muốn thử ngay trên máy, tranh luận hoặc gửi cho đồng nghiệp.
5. Miễn phí & hợp kênh công nghệ (0–15đ).

Trả về DUY NHẤT 1 JSON:
{{"results": [{{"id": 123, "viral_score": 88, "reason": "ngắn gọn <= 12 từ"}}]}}"""

    data = s2.call_gemini_json(prompt, temperature=0.25)
    out: dict[int, dict[str, Any]] = {}
    for item in data.get("results", []):
        try:
            iid = int(item["id"])
            sc = max(0, min(100, int(item.get("viral_score", 60))))
            out[iid] = {"viral_score": sc, "reason": str(item.get("reason", ""))[:100]}
        except Exception:
            continue
    return out


def score_ideas(*, audit_all: bool = False, min_score: int = MIN_VIRAL_SCORE, max_items: int = 400) -> dict[str, Any]:
    init_store()
    with get_conn() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM items WHERE status = 'new' ORDER BY priority DESC, id ASC"
            ).fetchall()
        ]

    targets: list[dict[str, Any]] = []
    skipped_protected = 0
    for r in rows:
        if r["source"] in PROTECTED_SOURCES or int(r.get("priority", 0)) >= 100:
            skipped_protected += 1
            continue
        ex = json.loads(r.get("extra_json") or "{}")
        if (not audit_all) and ("viral_score" in ex):
            continue
        targets.append(r)

    targets = targets[:max_items]
    kept, rejected, failed_batches = 0, 0, 0
    batch_size = 25

    for i in range(0, len(targets), batch_size):
        batch = targets[i : i + batch_size]
        try:
            scored = _score_batch_with_gemini(batch)
        except Exception as exc:
            print(f"[viral-scorer] batch {i//batch_size + 1} warn: {exc}")
            failed_batches += 1
            continue

        with get_conn() as conn:
            for r in batch:
                info = scored.get(r["id"])
                if not info:
                    continue
                vs = int(info["viral_score"])
                ex = json.loads(r.get("extra_json") or "{}")
                ex["viral_score"] = vs
                ex["viral_reason"] = info["reason"]

                if vs >= min_score:
                    # Calibrate priority smoothly: 92+ -> priority 64, 86+ -> 52, 82+ -> 40 (below own apps & curated VN bangers, above raw seeds)
                    new_prio = 64 if vs >= 92 else (52 if vs >= 86 else 40)
                    final_prio = max(int(r.get("priority", 10)), new_prio)
                    conn.execute(
                        "UPDATE items SET score = ?, priority = ?, extra_json = ? WHERE id = ?",
                        (float(vs), final_prio, json.dumps(ex, ensure_ascii=False), r["id"]),
                    )
                    kept += 1
                else:
                    conn.execute(
                        "UPDATE items SET status = 'rejected_low_viral', score = ?, extra_json = ? WHERE id = ?",
                        (float(vs), json.dumps(ex, ensure_ascii=False), r["id"]),
                    )
                    rejected += 1

    export_git_registries()
    return {
        "stage": "01b_viral_idea_scorer",
        "evaluated": len(targets),
        "kept_high_viral": kept,
        "rejected_low_viral": rejected,
        "protected_kept": skipped_protected,
        "min_viral_score": min_score,
        "failed_batches": failed_batches,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 1B: Strict AI Viral Potential Gatekeeper")
    parser.add_argument("--audit-all", action="store_true", help="Re-evaluate ALL organic 'new' items in the idea bank")
    parser.add_argument("--min-score", type=int, default=MIN_VIRAL_SCORE)
    parser.add_argument("--max-items", type=int, default=400)
    args = parser.parse_args()
    res = score_ideas(audit_all=args.audit_all, min_score=args.min_score, max_items=args.max_items)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
