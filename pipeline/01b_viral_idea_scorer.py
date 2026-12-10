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


def _get_uploaded_history_titles() -> list[str]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT title FROM videos WHERE status = 'uploaded' ORDER BY id DESC LIMIT 120"
        ).fetchall()
    return [r["title"] for r in rows if r["title"]]


def _score_batch_with_gemini(batch: list[dict[str, Any]], uploaded_titles: list[str]) -> dict[int, dict[str, Any]]:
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
    hist_block = "\n".join(f"- {t}" for t in uploaded_titles[:220])
    prompt = f"""Bạn là Giám đốc Nội dung YouTube Shorts công nghệ tại Việt Nam (mục tiêu video đạt 50K–500K views, TUYỆT ĐỐI KHÔNG TRÙNG Ý TƯỞNG).

DANH SÁCH VIDEO ĐÃ ĐĂNG TRÊN KÊNH (NẾU Ý TƯỞNG MỚI TRÙNG CÔNG CỤ, TRÙNG MẸO, HOẶC TRÙNG CHỦ ĐỀ CỐT LÕI VỚI BẤT KỲ VIDEO NÀO DƯỚI ĐÂY -> ĐÁNH `is_duplicate: true` VÀ `viral_score: 0`!):
{hist_block}

DANH SÁCH Ý TƯỞNG CẦN CHẤM ĐIỂM & LỌC TRÙNG NGỮ NGHĨA (nếu 2 ý tưởng trong danh sách này trùng nhau -> chỉ giữ 1 ý tưởng hay nhất, ý kia đánh `is_duplicate: true`):
{json.dumps(compact, ensure_ascii=False, indent=1)}

TIÊU CHÍ CHẤM ĐIỂM NGHIÊM NGẶT (tổng 100đ):
0. Kiểm tra trùng ngữ nghĩa (BẮT BUỘC): Trùng công cụ / trùng chức năng / trùng mẹo Windows-Chrome với video đã đăng hoặc trùng ý trong batch -> `is_duplicate: true`, `viral_score: 0`.
1. Đại chúng tại Việt Nam (0–25đ): Dân văn phòng, sinh viên, người dùng PC/Chrome/Laptop phổ thông đều quan tâm.
   - CHẤM THẤP (<65đ) NGAY LẬP TỨC cho: công cụ lập trình ngách, CLI/DevOps, framework code, startup lạ hoắc không ai cần, web tiếng Anh khó hiểu.
   - CHẤM CAO (85–98đ) cho: Cảnh báo virus/lừa đảo/lộ dữ liệu, Thay thế phần mềm crack (IDM/Office/WinRAR/Photoshop/Adobe), Fun Fact công nghệ / Sự thật bất ngờ / Trò ẩn PC, Mẹo cứu ổ C / tăng tốc RAM / phím tắt Windows/Chrome cực tiện, công cụ AI miễn phí ai cũng dùng được.
2. Sức hút Hook 3 giây (0–25đ): Có câu mở đầu gây sốc/tò mò/nỗi đau rõ ràng khiến người xem dừng lướt ngay.
3. Độ rõ ràng trên màn hình điện thoại (0–20đ): Dễ minh họa Before/After rõ ràng, không phải đọc trang docs chữ nhỏ.
4. Kích bình luận & xem lại (0–15đ): Khiến người xem muốn thử ngay trên máy, tranh luận hoặc gửi cho đồng nghiệp.
5. Miễn phí & hợp kênh công nghệ (0–15đ).

Trả về DUY NHẤT 1 JSON:
{{"results": [{{"id": 123, "viral_score": 88, "is_duplicate": false, "reason": "ngắn gọn <= 12 từ"}}]}}"""

    data = s2.call_gemini_json(prompt, temperature=0.20)
    out: dict[int, dict[str, Any]] = {}
    for item in data.get("results", []):
        try:
            iid = int(item["id"])
            is_dup = bool(item.get("is_duplicate", False))
            sc = 0 if is_dup else max(0, min(100, int(item.get("viral_score", 60))))
            out[iid] = {"viral_score": sc, "is_duplicate": is_dup, "reason": str(item.get("reason", ""))[:100]}
        except Exception:
            continue
    return out


def semantic_dedup_queue(max_items: int = 300) -> dict[str, Any]:
    """Layer-4 AI Semantic Deduplicator: audits ALL active organic `new` items (including vn_mass_pain!)
    against all uploaded videos AND cross-dedups duplicates inside the queue itself."""
    init_store()
    uploaded_titles = _get_uploaded_history_titles()
    with get_conn() as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM items WHERE status = 'new' AND priority < 100 ORDER BY priority DESC, score DESC, id ASC"
            ).fetchall()
        ][:max_items]

    kept_titles = list(uploaded_titles)
    dups_removed, kept_clean, failed_batches = 0, 0, 0
    batch_size = 25
    removed_list: list[tuple[int, str, str]] = []

    for i in range(0, len(rows), batch_size):
        batch = rows[i : i + batch_size]
        try:
            scored = _score_batch_with_gemini(batch, kept_titles)
        except Exception as exc:
            print(f"[semantic-dedup] batch {i//batch_size + 1} warn: {exc}")
            failed_batches += 1
            continue

        with get_conn() as conn:
            for r in batch:
                info = scored.get(r["id"])
                if not info:
                    continue
                if info.get("is_duplicate"):
                    ex = json.loads(r.get("extra_json") or "{}")
                    ex["dup_reason"] = info["reason"]
                    conn.execute(
                        "UPDATE items SET status = 'rejected_duplicate', extra_json = ? WHERE id = ?",
                        (json.dumps(ex, ensure_ascii=False), r["id"]),
                    )
                    dups_removed += 1
                    removed_list.append((r["id"], r["title"][:64], info["reason"]))
                else:
                    kept_titles.append(r["title"])
                    kept_clean += 1

    export_git_registries()
    return {
        "stage": "01b_semantic_dedup_queue",
        "audited": len(rows),
        "kept_unique": kept_clean,
        "duplicates_removed": dups_removed,
        "failed_batches": failed_batches,
        "sample_removed": removed_list[:20],
    }


def score_ideas(*, audit_all: bool = False, min_score: int = MIN_VIRAL_SCORE, max_items: int = 400) -> dict[str, Any]:
    init_store()
    uploaded_titles = _get_uploaded_history_titles()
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
    kept, rejected, dup_rejected, failed_batches = 0, 0, 0, 0
    batch_size = 25

    for i in range(0, len(targets), batch_size):
        batch = targets[i : i + batch_size]
        try:
            scored = _score_batch_with_gemini(batch, uploaded_titles)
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
                is_dup = bool(info.get("is_duplicate", False))
                ex = json.loads(r.get("extra_json") or "{}")
                ex["viral_score"] = vs
                ex["viral_reason"] = info["reason"]

                if is_dup:
                    conn.execute(
                        "UPDATE items SET status = 'rejected_duplicate', score = 0, extra_json = ? WHERE id = ?",
                        (json.dumps(ex, ensure_ascii=False), r["id"]),
                    )
                    dup_rejected += 1
                elif vs >= min_score:
                    new_prio = 64 if vs >= 92 else (52 if vs >= 86 else 40)
                    final_prio = max(int(r.get("priority", 10)), new_prio)
                    conn.execute(
                        "UPDATE items SET score = ?, priority = ?, extra_json = ? WHERE id = ?",
                        (float(vs), final_prio, json.dumps(ex, ensure_ascii=False), r["id"]),
                    )
                    uploaded_titles.append(r["title"])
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
        "rejected_duplicate": dup_rejected,
        "protected_kept": skipped_protected,
        "min_viral_score": min_score,
        "failed_batches": failed_batches,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 1B: Strict AI Viral Potential Gatekeeper + Layer-4 Semantic Dedup")
    parser.add_argument("--audit-all", action="store_true", help="Re-evaluate ALL organic 'new' items in the idea bank")
    parser.add_argument("--dedup-queue", action="store_true", help="Run Layer-4 AI Semantic Dedup across ALL active organic items")
    parser.add_argument("--min-score", type=int, default=MIN_VIRAL_SCORE)
    parser.add_argument("--max-items", type=int, default=400)
    args = parser.parse_args()
    if args.dedup_queue:
        res = semantic_dedup_queue(max_items=args.max_items)
    else:
        res = score_ideas(audit_all=args.audit_all, min_score=args.min_score, max_items=args.max_items)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
