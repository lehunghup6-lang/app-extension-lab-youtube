"""My-Apps Multi-Angle Promo Engine — Expands each of YOUR own apps/extensions into 15 distinct viral Shorts!

Standalone CLI:
    python -m pipeline.promo_multiplier

Reads `state/my_apps.json`. For every enabled app, automatically creates up to 15 unique,
non-repetitive angles in `state/content_hub.db` (tagged `source='my_app_promo'`, `priority=180`),
with built-in cooldown metadata (`app_id`) so Stage 2 paces your promos naturally (~30-35% of uploads,
never posting the exact same app back-to-back!).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from .common import STATE_DIR
from .dedup_store import add_item_dedup, export_git_registries, init_store

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

MY_APPS_PATH = STATE_DIR / "my_apps.json"

PROMO_ANGLES: list[dict[str, str]] = [
    {
        "angle_id": "pain_point",
        "title_tpl": "{name} — Cách xử lý dứt điểm lỗi {pain_short}",
        "summary_tpl": "Giải quyết ngay nỗi đau {pain_point} chỉ bằng 1 công cụ gọn nhẹ: {name}. {tagline}.",
        "hook_hint": "pain_point_agitation",
    },
    {
        "angle_id": "before_after",
        "title_tpl": "Trước và Sau khi dùng {name} ({speed_metric})",
        "summary_tpl": "So sánh trực tiếp cách làm thủ công rườm rà với tốc độ {speed_metric} khi dùng {name}.",
        "hook_hint": "stop_doing_wrong",
    },
    {
        "angle_id": "feature_1",
        "title_tpl": "Tính năng ăn tiền nhất của {name}: {feat_0}",
        "summary_tpl": "Đi sâu vào điểm mạnh số 1 trên {name}: {feat_0}. Phù hợp cho {audience}.",
        "hook_hint": "hidden_gem",
    },
    {
        "angle_id": "feature_2",
        "title_tpl": "Bí mật tính năng thứ 2 trên {name}: {feat_1}",
        "summary_tpl": "Nhiều người cài {name} nhưng chưa khai thác hết sức mạnh của {feat_1} giúp tiết kiệm hàng giờ mỗi tuần.",
        "hook_hint": "pro_vs_rookie",
    },
    {
        "angle_id": "feature_3",
        "title_tpl": "Vì sao {name} cực nhẹ máy: {feat_2}",
        "summary_tpl": "Đánh giá thực tế tính năng {feat_2} trên {name} — {free_note}.",
        "hook_hint": "free_killer",
    },
    {
        "angle_id": "speed_challenge",
        "title_tpl": "Thử thách 10 giây với {name} — {speed_metric}",
        "summary_tpl": "Bấm giờ thực tế hiệu quả của {name}: {speed_metric}. {tagline}.",
        "hook_hint": "time_saved_metric",
    },
    {
        "angle_id": "quick_setup",
        "title_tpl": "Hướng dẫn cài và bật {name} chuẩn nhất trong 20 giây",
        "summary_tpl": "Cách cài đặt nhanh {name} và cấu hình 2 bước cơ bản để dùng mượt ngay lập tức. {free_note}.",
        "hook_hint": "instant_challenge",
    },
    {
        "angle_id": "usecase_office",
        "title_tpl": "Dân văn phòng tiết kiệm 1 tiếng mỗi ngày nhờ {name}",
        "summary_tpl": "Tình huống thực tế dân văn phòng hay gặp ({pain_point}) và cách {name} tự động hóa gọn trong 1 click.",
        "hook_hint": "time_saved_metric",
    },
    {
        "angle_id": "usecase_student",
        "title_tpl": "Sinh viên & người tự học không nên bỏ qua {name}",
        "summary_tpl": "Cách tận dụng {name} cho việc học tập, nghiên cứu và làm đồ án nhanh gọn hơn hẳn. {free_note}.",
        "hook_hint": "hidden_gem",
    },
    {
        "angle_id": "usecase_creator",
        "title_tpl": "Mẹo tăng tốc workflow cho Creator & Marketer bằng {name}",
        "summary_tpl": "Ứng dụng {name} ({feat_0}) vào quy trình làm việc hằng ngày để giảm thao tác lặp lại.",
        "hook_hint": "pro_vs_rookie",
    },
    {
        "angle_id": "free_alternative",
        "title_tpl": "Thay thế phần mềm đắt tiền bằng {name} ({free_note})",
        "summary_tpl": "Không cần tốn tiền mua bộ công cụ cồng kềnh — {name} đáp ứng trọn vẹn {tagline} và {free_note}.",
        "hook_hint": "free_killer",
    },
    {
        "angle_id": "combo_workflow",
        "title_tpl": "Combo hủy diệt: Phím tắt máy tính + {name}",
        "summary_tpl": "Kết hợp phím tắt Windows/Chrome cùng {name} ({feat_1}) để đẩy tốc độ xử lý công việc lên tối đa.",
        "hook_hint": "pro_vs_rookie",
    },
    {
        "angle_id": "common_mistake",
        "title_tpl": "90% người dùng PC vẫn làm thủ công việc này thay vì dùng {name}",
        "summary_tpl": "Sai lầm khiến bạn mất thời gian mỗi ngày: {pain_point}. Cài ngay {name} để xử lý tự động.",
        "hook_hint": "stop_doing_wrong",
    },
    {
        "angle_id": "faq_review",
        "title_tpl": "Review thẳng thắn {name}: Có thật sự đáng cài không?",
        "summary_tpl": "Giải đáp nhanh câu hỏi hay gặp về {name}: độ nhẹ máy, tính bảo mật, {feat_0} và {free_note}.",
        "hook_hint": "instant_challenge",
    },
    {
        "angle_id": "must_have_spotlight",
        "title_tpl": "1 công cụ cài đầu tiên mỗi khi mua máy tính mới: {name}",
        "summary_tpl": "Trong danh sách công cụ bắt buộc phải có cho {audience}, {name} luôn đứng đầu nhờ {tagline}.",
        "hook_hint": "hidden_gem",
    },
]


def expand_my_apps_to_store(apps_path: Path = MY_APPS_PATH) -> dict[str, Any]:
    """Expand every enabled user-owned app in `state/my_apps.json` into 15 distinct promo angles."""
    init_store()
    if not apps_path.exists():
        return {"enabled_apps": 0, "angles_added": 0, "details": []}

    cfg = json.loads(apps_path.read_text(encoding="utf-8"))
    enabled_apps = [a for a in cfg.get("my_apps", []) if a.get("enabled")]
    total_added = 0
    details = []

    for app in enabled_apps:
        app_id = app.get("id") or app["name"].lower().replace(" ", "_")
        feats = app.get("key_features") or [app.get("tagline", "Tăng tốc làm việc")]
        while len(feats) < 3:
            feats.append(feats[0])

        ctx = {
            "name": app["name"],
            "tagline": app.get("tagline", ""),
            "audience": app.get("target_audience", "người dùng máy tính"),
            "pain_point": app.get("pain_point", "thao tác thủ công mất thời gian"),
            "pain_short": (app.get("pain_point") or "làm thủ công")[:38],
            "speed_metric": app.get("speed_metric", "nhanh gấp 5 lần"),
            "free_note": app.get("free_tier_note", "dùng miễn phí cực tiện"),
            "feat_0": feats[0],
            "feat_1": feats[1],
            "feat_2": feats[2],
        }

        app_added = 0
        app_updated = 0
        custom_angles = app.get("custom_angles") or []
        angle_specs: list[dict[str, str]] = []
        if custom_angles:
            for ca in custom_angles:
                angle_specs.append(
                    {
                        "angle_id": ca["angle_id"],
                        "title": ca["title"],
                        "summary": ca["summary"],
                        "hook_hint": ca.get("hook_hint", "pain_point_agitation"),
                    }
                )
        else:
            for ang in PROMO_ANGLES:
                angle_specs.append(
                    {
                        "angle_id": ang["angle_id"],
                        "title": ang["title_tpl"].format(**ctx),
                        "summary": ang["summary_tpl"].format(**ctx),
                        "hook_hint": ang["hook_hint"],
                    }
                )

        active_slugs: set[str] = set()
        for idx, ang in enumerate(angle_specs):
            slug = f"myapp-{app_id}-{ang['angle_id']}"
            active_slugs.add(slug)
            ex_payload: dict[str, Any] = {
                "is_my_app": True,
                "app_id": app_id,
                "app_name": app["name"],
                "store_url": app.get("store_url", ""),
                "angle_id": ang["angle_id"],
                "preferred_hook": ang["hook_hint"],
                "cta_keyword": app.get("cta_keyword", app["name"]),
            }
            if app.get("extension_status"):
                ex_payload["extension_status"] = app["extension_status"]
            if app.get("marketing_guidelines"):
                ex_payload["marketing_guidelines"] = app["marketing_guidelines"]
            res_mode = _upsert_promo_angle(
                slug=slug,
                pillar=app.get("pillar", "apps"),
                title=ang["title"],
                url=app.get("url", ""),
                summary=ang["summary"],
                extra=ex_payload,
                priority=int(app.get("priority", 180)) - idx,
                score=99.0 - idx * 0.2,
            )
            if res_mode == "inserted":
                app_added += 1
                total_added += 1
            elif res_mode == "updated":
                app_updated += 1

        pruned = _prune_obsolete_new_angles(app_id, active_slugs)
        details.append(
            {"app_id": app_id, "name": app["name"], "angles_added": app_added, "angles_updated": app_updated, "obsolete_pruned": pruned}
        )

    export_git_registries()
    return {"enabled_apps": len(enabled_apps), "angles_added": total_added, "details": details}


def _prune_obsolete_new_angles(app_id: str, active_slugs: set[str]) -> int:
    """Remove outdated unused (status='new') promo angles for app_id when replaced by custom_angles (never touches used/uploaded!)."""
    from .dedup_store import get_conn

    prefix = f"myapp-{app_id}-"
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, slug FROM items WHERE source = 'my_app_promo' AND status = 'new' AND slug LIKE ?",
            (f"{prefix}%",),
        ).fetchall()
        del_ids = [r["id"] for r in rows if r["slug"] not in active_slugs]
        if del_ids:
            conn.execute(f"DELETE FROM items WHERE id IN ({','.join('?' for _ in del_ids)})", del_ids)
        return len(del_ids)


def _upsert_promo_angle(
    *,
    slug: str,
    pillar: str,
    title: str,
    url: str,
    summary: str,
    extra: dict[str, Any],
    priority: int,
    score: float,
) -> str:
    """Insert or refresh an unused (`status='new'`) promo angle for a user-owned app."""
    from datetime import datetime
    from .dedup_store import canonical_url, get_conn

    url_norm = canonical_url(url)
    extra_str = json.dumps(extra, ensure_ascii=False)
    with get_conn() as conn:
        existing = conn.execute("SELECT id, status, title, summary, extra_json, priority FROM items WHERE slug = ?", (slug,)).fetchone()
        if existing:
            if existing["status"] == "new" and (
                existing["title"] != title.strip()
                or existing["summary"] != summary.strip()
                or existing["extra_json"] != extra_str
                or int(existing["priority"]) != int(priority)
            ):
                conn.execute(
                    """
                    UPDATE items
                    SET url_norm = ?, pillar = ?, title = ?, url = ?, summary = ?, extra_json = ?, priority = ?, score = ?
                    WHERE id = ?
                    """,
                    (url_norm, pillar, title.strip(), url.strip(), summary.strip(), extra_str, priority, score, existing["id"]),
                )
                return "updated"
            return "unchanged"
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """
            INSERT INTO items (
                slug, url_norm, entity_key, pillar, source, title, url, summary,
                extra_json, priority, score, status, created_at
            ) VALUES (?, ?, '', ?, 'my_app_promo', ?, ?, ?, ?, ?, ?, 'new', ?)
            """,
            (
                slug,
                url_norm,
                pillar,
                title.strip(),
                url.strip(),
                summary.strip(),
                extra_str,
                priority,
                score,
                now,
            ),
        )
        return "inserted"


if __name__ == "__main__":
    print(json.dumps(expand_my_apps_to_store(), ensure_ascii=False, indent=2))
