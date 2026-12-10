"""Shared Anti-Duplication Repository (`state/content_hub.db` + Git-tracked JSON snapshots).

3-Layer Anti-Duplication Guarantee (Long-Term 365+ Day Operation):
  Layer 1: Exact canonical slug + canonical URL (domain + path normalized)
  Layer 2: Core normalized entity key (strips filler words like "Open Source", "Windows 11", "Extension")
  Layer 3: Fuzzy title similarity (SequenceMatcher >= 0.78 against all historical items)

Every mutation can also sync to `state/registry_items.json` and `state/registry_videos.json`
so the entire history is transparent, inspectable, and safely committed back to GitHub Actions!
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import unicodedata
from datetime import datetime
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import urlparse

from .common import (
    DB_PATH,
    HOOK_FRAMEWORKS,
    REGISTRY_ITEMS_JSON,
    REGISTRY_VIDEOS_JSON,
    STATE_DIR,
)

STOP_TOKENS = {
    "open", "source", "app", "extension", "chrome", "windows", "macos", "mac", "free",
    "microsoft", "google", "apple", "edge", "firefox", "brave", "10", "11", "pc",
    "miễn", "phí", "phần", "mềm", "tiện", "ích", "công", "cụ", "mẹo", "thủ", "thuật",
    "máy", "tính", "phím", "tắt", "trên", "cho", "của", "với", "giúp", "siêu", "nhanh",
    "tiện", "dụng", "hay", "nhất", "2025", "2026", "ai", "tool", "pro", "lite", "for",
    "mien", "phi", "phan", "mem", "tien", "ich", "cong", "cu", "meo", "thu", "thuat",
    "may", "tinh", "phim", "tat", "tren", "cua", "voi", "giup", "sieu", "dung", "nhat",
    "manager", "search", "history", "youtube", "tabs", "reader", "password", "clipboard",
}


def strip_accents(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", s.replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def slugify(text: str) -> str:
    s = strip_accents(text).lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return re.sub(r"-+", "-", s).strip("-")[:88]


def canonical_url(url: str) -> str:
    u = (url or "").strip().lower()
    if not u:
        return ""
    p = urlparse(u)
    host = p.netloc.replace("www.", "")
    path = p.path.rstrip("/")
    return f"{host}{path}"


def entity_fingerprint(title: str) -> str:
    """Extract normalized core brand/entity signature to prevent near-duplicate topics."""
    head = title.split("—")[0].split("-")[0].split(":")[0]
    cleaned = strip_accents(head).lower()
    tokens = [t for t in re.findall(r"[a-z0-9]+", cleaned) if t not in STOP_TOKENS and len(t) > 1]
    if not tokens:
        tokens = re.findall(r"[a-z0-9]+", strip_accents(title).lower())
    return " ".join(sorted(set(tokens))[:5])


def get_conn() -> sqlite3.Connection:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_store() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                url_norm TEXT DEFAULT '',
                entity_key TEXT DEFAULT '',
                pillar TEXT NOT NULL,
                source TEXT NOT NULL,
                title TEXT NOT NULL,
                url TEXT DEFAULT '',
                summary TEXT DEFAULT '',
                extra_json TEXT DEFAULT '{}',
                priority INTEGER DEFAULT 10,
                score REAL DEFAULT 50.0,
                status TEXT DEFAULT 'new',
                created_at TEXT NOT NULL,
                used_at TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS videos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT UNIQUE NOT NULL,
                item_id INTEGER,
                format TEXT NOT NULL,
                pillar TEXT DEFAULT '',
                hook_id TEXT DEFAULT '',
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                pinned_comment TEXT DEFAULT '',
                tags_json TEXT DEFAULT '[]',
                playlist TEXT DEFAULT '',
                mp4_path TEXT DEFAULT '',
                thumb_path TEXT DEFAULT '',
                duration_s REAL DEFAULT 0.0,
                tech_qc_passed INTEGER DEFAULT 0,
                mkt_score INTEGER DEFAULT 0,
                qc_report_json TEXT DEFAULT '{}',
                youtube_video_id TEXT DEFAULT '',
                youtube_url TEXT DEFAULT '',
                publish_mode TEXT DEFAULT 'unlisted',
                scheduled_for TEXT DEFAULT '',
                status TEXT DEFAULT 'planned',
                created_at TEXT NOT NULL,
                FOREIGN KEY (item_id) REFERENCES items(id)
            );
            """
        )
        # Safe additive migration for voice_id A/B tracking
        cols = {r[1] for r in conn.execute("PRAGMA table_info(videos)").fetchall()}
        if "voice_id" not in cols:
            conn.execute("ALTER TABLE videos ADD COLUMN voice_id TEXT DEFAULT ''")
    # Hydrate from Git-tracked JSON if DB was freshly created on a clean GitHub runner
    _hydrate_from_json_if_empty()


def _hydrate_from_json_if_empty() -> None:
    with get_conn() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        if cnt > 0:
            return
        if REGISTRY_ITEMS_JSON.exists():
            try:
                rows = json.loads(REGISTRY_ITEMS_JSON.read_text(encoding="utf-8"))
                for r in rows:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO items (
                            slug, url_norm, entity_key, pillar, source, title, url, summary,
                            extra_json, priority, score, status, created_at, used_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            r["slug"], r.get("url_norm", ""), r.get("entity_key", ""),
                            r["pillar"], r["source"], r["title"], r.get("url", ""),
                            r.get("summary", ""), json.dumps(r.get("extra", {}), ensure_ascii=False),
                            int(r.get("priority", 10)), float(r.get("score", 50.0)),
                            r.get("status", "new"), r.get("created_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                            r.get("used_at", ""),
                        ),
                    )
            except Exception as exc:
                print(f"[store] hydrate items warn: {exc}")

        if REGISTRY_VIDEOS_JSON.exists():
            try:
                vrows = json.loads(REGISTRY_VIDEOS_JSON.read_text(encoding="utf-8"))
                for v in vrows:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO videos (
                            job_id, format, pillar, hook_id, title, playlist,
                            duration_s, tech_qc_passed, mkt_score, youtube_video_id,
                            youtube_url, publish_mode, scheduled_for, status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            v["job_id"], v["format"], v.get("pillar", ""), v.get("hook_id", ""),
                            v["title"], v.get("playlist", ""), float(v.get("duration_s", 0)),
                            int(v.get("tech_qc_passed", 0)), int(v.get("mkt_score", 0)),
                            v.get("youtube_video_id", ""), v.get("youtube_url", ""),
                            v.get("publish_mode", "unlisted"), v.get("scheduled_for", ""),
                            v.get("status", "uploaded"), v.get("created_at", ""),
                        ),
                    )
            except Exception as exc:
                print(f"[store] hydrate videos warn: {exc}")


def export_git_registries() -> None:
    """Export lightweight, clean JSON registries into `state/` for Git persistence & auditing."""
    with get_conn() as conn:
        items = [dict(r) for r in conn.execute("SELECT * FROM items ORDER BY id ASC").fetchall()]
        for it in items:
            it["extra"] = json.loads(it.pop("extra_json", "{}") or "{}")
        REGISTRY_ITEMS_JSON.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

        videos = [
            {
                "job_id": r["job_id"],
                "format": r["format"],
                "pillar": r["pillar"],
                "hook_id": r["hook_id"],
                "voice_id": r["voice_id"] if "voice_id" in r.keys() else "",
                "title": r["title"],
                "playlist": r["playlist"],
                "duration_s": r["duration_s"],
                "tech_qc_passed": bool(r["tech_qc_passed"]),
                "mkt_score": r["mkt_score"],
                "youtube_video_id": r["youtube_video_id"],
                "youtube_url": r["youtube_url"],
                "publish_mode": r["publish_mode"],
                "scheduled_for": r["scheduled_for"],
                "status": r["status"],
                "created_at": r["created_at"],
            }
            for r in conn.execute("SELECT * FROM videos ORDER BY id ASC").fetchall()
        ]
        REGISTRY_VIDEOS_JSON.write_text(json.dumps(videos, ensure_ascii=False, indent=2), encoding="utf-8")


def is_duplicate_candidate(conn: sqlite3.Connection, title: str, url: str) -> tuple[bool, str]:
    """3-Layer Anti-Duplication check against ALL historical items (used or unused)."""
    slug = slugify(title)
    unorm = canonical_url(url)
    ekey = entity_fingerprint(title)

    # Layer 1: Exact slug or canonical URL match
    if conn.execute("SELECT 1 FROM items WHERE slug = ?", (slug,)).fetchone():
        return True, f"exact_slug:{slug}"
    if unorm and conn.execute("SELECT 1 FROM items WHERE url_norm = ? AND url_norm != ''", (unorm,)).fetchone():
        return True, f"exact_url:{unorm}"

    # Layer 2: Core entity fingerprint match OR distinctive brand-token overlap (e.g. "PowerToys Windows 11 Pro" vs "Microsoft PowerToys")
    new_brand_tokens = {t for t in ekey.split() if len(t) >= 6}
    if ekey and len(ekey) >= 4:
        row = conn.execute("SELECT title FROM items WHERE entity_key = ? AND entity_key != ''", (ekey,)).fetchone()
        if row:
            return True, f"entity_match:{row['title']}"
        if new_brand_tokens:
            for r in conn.execute("SELECT title, entity_key FROM items WHERE entity_key != ''").fetchall():
                old_tokens = {t for t in (r["entity_key"] or "").split() if len(t) >= 6}
                overlap = new_brand_tokens & old_tokens
                if overlap:
                    return True, f"brand_token_overlap({','.join(sorted(overlap))}):{r['title']}"

    # Layer 3: Fuzzy title similarity >= 0.78
    norm_new = strip_accents(title).lower()
    for r in conn.execute("SELECT title FROM items").fetchall():
        ratio = SequenceMatcher(None, norm_new, strip_accents(r["title"]).lower()).ratio()
        if ratio >= 0.78:
            return True, f"fuzzy_{ratio:.2f}:{r['title']}"

    return False, ""


def add_item_dedup(
    *,
    title: str,
    pillar: str,
    source: str,
    url: str = "",
    summary: str = "",
    extra: dict[str, Any] | None = None,
    priority: int = 10,
    score: float = 50.0,
) -> tuple[bool, str]:
    """Insert candidate only if it passes all 3 anti-duplication layers."""
    init_store()
    with get_conn() as conn:
        dup, reason = is_duplicate_candidate(conn, title, url)
        if dup:
            return False, reason
        slug = slugify(title)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """
            INSERT INTO items (
                slug, url_norm, entity_key, pillar, source, title, url, summary,
                extra_json, priority, score, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?)
            """,
            (
                slug,
                canonical_url(url),
                entity_fingerprint(title),
                pillar,
                source,
                title.strip(),
                url.strip(),
                summary.strip(),
                json.dumps(extra or {}, ensure_ascii=False),
                int(priority),
                float(score),
                now,
            ),
        )
        return True, slug


_GENERIC_MULTI_HOSTS = {
    "github.com",
    "chromewebstore.google.com",
    "reddit.com",
    "youtube.com",
    "youtu.be",
    "google.com",
    "support.google.com",
    "microsoft.com",
    "support.microsoft.com",
    "apps.microsoft.com",
}


def _url_cooldown_key(url_norm: str) -> tuple[str, str]:
    u = (url_norm or "").strip().lower()
    if not u:
        return "", ""
    host = u.split("/", 1)[0]
    host_key = "" if host in _GENERIC_MULTI_HOSTS else host
    return u, host_key


def pick_next_item(preferred_pillars: list[str] | None = None, exclude_ids: set[int] | None = None) -> dict[str, Any] | None:
    """Organic-First Smart Selector (~10% Max Promo Cap + 30-Short Per-App Cooldown + Lifetime Tool Dedup):
    - Prioritizes 90% pure viral organic value (security alerts, PC fun facts, free tools) so YouTube NEVER
      throttles the channel for repetitive self-promotion!
    - Allows AT MOST 1 self-promo Short after every 9 organic Shorts (~10% share = 1-2 promos/week).
    - Enforces a 30-Short cooldown per `app_id` AND picks the LEAST-PROMOTED app first (never loops the same 2 apps!).
    - Blocks organic items whose URL, dedicated app host, or core entity has EVER been uploaded before!
    """
    init_store()
    excl = list(exclude_ids or set())
    excl_sql = f"AND id NOT IN ({','.join('?' for _ in excl)})" if excl else ""
    with get_conn() as conn:
        # 1. Inspect recent 30 SHORTS ONLY (never confused by Long Videos with item_id=NULL!)
        recent_shorts = conn.execute(
            """
            SELECT v.item_id, i.source, i.extra_json, i.url_norm
            FROM videos v
            LEFT JOIN items i ON v.item_id = i.id
            WHERE v.format = 'short'
            ORDER BY v.id DESC LIMIT 30
            """
        ).fetchall()
        recent_promo_flags = [
            (r["source"] in ("my_app_promo", "priority_promo")) for r in recent_shorts
        ]
        recent_app_ids_30: set[str] = set()
        for r in recent_shorts:
            try:
                ex = json.loads(r["extra_json"] or "{}")
                if ex.get("app_id"):
                    recent_app_ids_30.add(ex["app_id"])
            except Exception:
                pass

        # Historical per-app upload count so least-promoted apps ALWAYS go before over-promoted ones!
        app_hist_counts: dict[str, int] = {}
        for r in conn.execute(
            """
            SELECT i.extra_json FROM videos v
            JOIN items i ON v.item_id = i.id
            WHERE i.source IN ('my_app_promo', 'priority_promo')
            """
        ).fetchall():
            try:
                aid = json.loads(r["extra_json"] or "{}").get("app_id")
                if aid:
                    app_hist_counts[aid] = app_hist_counts.get(aid, 0) + 1
            except Exception:
                pass

        # 2. Lifetime uploaded organic URL / dedicated-host / entity_key blocklist (ZERO duplicate tools!)
        used_urls: set[str] = set()
        used_hosts: set[str] = set()
        used_entities: set[str] = set()
        for r in conn.execute(
            """
            SELECT i.url_norm, i.entity_key, i.source
            FROM videos v JOIN items i ON v.item_id = i.id
            WHERE v.status IN ('uploaded', 'scripted', 'rendered') AND i.status != 'new'
            """
        ).fetchall():
            u, hk = _url_cooldown_key(r["url_norm"] or "")
            if u:
                used_urls.add(u)
            if hk:
                used_hosts.add(hk)
            if r["source"] not in ("my_app_promo", "priority_promo") and (r["entity_key"] or "").strip():
                used_entities.add(r["entity_key"].strip())

        # Also block URLs/apps/entities already picked earlier in the same daily batch (`exclude_ids`)
        batch_app_ids: set[str] = set()
        batch_has_promo = False
        if excl:
            for r in conn.execute(
                f"SELECT source, url_norm, entity_key, extra_json FROM items WHERE id IN ({','.join('?' for _ in excl)})",
                excl,
            ).fetchall():
                if r["source"] in ("my_app_promo", "priority_promo"):
                    batch_has_promo = True
                u, hk = _url_cooldown_key(r["url_norm"] or "")
                if u:
                    used_urls.add(u)
                if hk:
                    used_hosts.add(hk)
                if (r["entity_key"] or "").strip():
                    used_entities.add(r["entity_key"].strip())
                try:
                    aid = json.loads(r["extra_json"] or "{}").get("app_id")
                    if aid:
                        batch_app_ids.add(aid)
                except Exception:
                    pass

        # 3. STRICT 10% PROMO CAP: At most 1 self-promo Short after 9 consecutive organic Shorts (and max 1 per batch!)
        promo_due = (not batch_has_promo) and (len(recent_promo_flags) >= 9) and (not any(recent_promo_flags[:9]))
        if promo_due:
            promo_cands = conn.execute(
                f"SELECT * FROM items WHERE status = 'new' AND priority >= 100 {excl_sql} ORDER BY priority DESC, score DESC, id ASC LIMIT 80",
                excl,
            ).fetchall()
            eligible_promos = []
            for cand in promo_cands:
                try:
                    aid = json.loads(cand["extra_json"] or "{}").get("app_id", "")
                except Exception:
                    aid = ""
                if aid and (aid in recent_app_ids_30 or aid in batch_app_ids):
                    continue
                eligible_promos.append((app_hist_counts.get(aid, 0), -int(cand["priority"]), -float(cand["score"]), cand))
            if eligible_promos:
                eligible_promos.sort(key=lambda x: (x[0], x[1], x[2]))
                return dict(eligible_promos[0][3])

        # 4. 90% ORGANIC VIRAL FIRST: strictly skip any URL, dedicated app host, or entity_key EVER uploaded before!
        def _is_organic_duplicate(cand: Any) -> bool:
            u, hk = _url_cooldown_key(cand["url_norm"] or "")
            if u and u in used_urls:
                return True
            if hk and hk in used_hosts:
                return True
            ek = (cand["entity_key"] or "").strip()
            if ek and ek in used_entities:
                return True
            return False

        if preferred_pillars:
            ph = ",".join("?" for _ in preferred_pillars)
            org_cands = conn.execute(
                f"SELECT * FROM items WHERE status = 'new' AND priority < 100 AND pillar IN ({ph}) {excl_sql} ORDER BY priority DESC, score DESC, id ASC LIMIT 60",
                [*preferred_pillars, *excl],
            ).fetchall()
            for cand in org_cands:
                if not _is_organic_duplicate(cand):
                    return dict(cand)

        # Fallback: ANY fresh unused organic item across all pillars (NEVER fall back to spamming promos!)
        fb_org = conn.execute(
            f"SELECT * FROM items WHERE status = 'new' AND priority < 100 {excl_sql} ORDER BY priority DESC, score DESC, id ASC LIMIT 80",
            excl,
        ).fetchall()
        for cand in fb_org:
            if not _is_organic_duplicate(cand):
                return dict(cand)

        # Last-resort fallback only if entire organic bank is 100% exhausted
        fb_any = conn.execute(
            f"SELECT * FROM items WHERE status = 'new' {excl_sql} ORDER BY score DESC, id ASC LIMIT 1",
            excl,
        ).fetchone()
        return dict(fb_any) if fb_any else None


def pick_next_hook() -> dict[str, str]:
    """Rotate across 7 viral Hook frameworks, prioritizing top-performing hooks learned from weekly YouTube Analytics."""
    init_store()
    from .common import GROWTH_INSIGHTS_PATH

    with get_conn() as conn:
        recent = [
            r["hook_id"]
            for r in conn.execute("SELECT hook_id FROM videos WHERE hook_id != '' ORDER BY id DESC LIMIT 4").fetchall()
        ]
    ordered = list(HOOK_FRAMEWORKS)
    if GROWTH_INSIGHTS_PATH.exists():
        try:
            ins = json.loads(GROWTH_INSIGHTS_PATH.read_text(encoding="utf-8"))
            ranked_ids = [h["hook_id"] for h in ins.get("top_hooks", []) if h.get("hook_id")]
            if ranked_ids:
                ordered.sort(key=lambda h: ranked_ids.index(h["id"]) if h["id"] in ranked_ids else 99)
        except Exception:
            pass
    for h in ordered:
        if h["id"] not in recent:
            return h
    return ordered[len(recent) % len(ordered)]


def get_all_titles() -> list[str]:
    init_store()
    with get_conn() as conn:
        return [r["title"] for r in conn.execute("SELECT title FROM items ORDER BY id DESC LIMIT 200").fetchall()]


def mark_item_status(item_id: int, status: str) -> None:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_conn() as conn:
        conn.execute("UPDATE items SET status = ?, used_at = ? WHERE id = ?", (status, now, item_id))


def upsert_video_record(data: dict[str, Any]) -> None:
    init_store()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_conn() as conn:
        exists = conn.execute("SELECT id FROM videos WHERE job_id = ?", (data["job_id"],)).fetchone()
        if not exists:
            conn.execute(
                """
                INSERT INTO videos (
                    job_id, item_id, format, pillar, hook_id, voice_id, title, description,
                    pinned_comment, tags_json, playlist, mp4_path, thumb_path,
                    duration_s, tech_qc_passed, mkt_score, qc_report_json,
                    youtube_video_id, youtube_url, publish_mode, scheduled_for, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["job_id"],
                    data.get("item_id"),
                    data.get("format", "short"),
                    data.get("pillar", ""),
                    data.get("hook_id", ""),
                    data.get("voice_id", ""),
                    data.get("title", ""),
                    data.get("description", ""),
                    data.get("pinned_comment", ""),
                    json.dumps(data.get("tags", []), ensure_ascii=False),
                    data.get("playlist", ""),
                    data.get("mp4_path", ""),
                    data.get("thumb_path", ""),
                    float(data.get("duration_s", 0.0)),
                    1 if data.get("tech_qc_passed") else 0,
                    int(data.get("mkt_score", 0)),
                    json.dumps(data.get("qc_report", {}), ensure_ascii=False),
                    data.get("youtube_video_id", ""),
                    data.get("youtube_url", ""),
                    data.get("publish_mode", "unlisted"),
                    data.get("scheduled_for", ""),
                    data.get("status", "planned"),
                    now,
                ),
            )
        else:
            fields = [
                "title", "description", "pinned_comment", "playlist", "mp4_path", "thumb_path",
                "duration_s", "tech_qc_passed", "mkt_score", "youtube_video_id",
                "youtube_url", "publish_mode", "scheduled_for", "status",
            ]
            sets, vals = [], []
            for f in fields:
                if f in data:
                    sets.append(f"{f} = ?")
                    vals.append(1 if (f == "tech_qc_passed" and data[f]) else (0 if f == "tech_qc_passed" else data[f]))
            if "qc_report" in data:
                sets.append("qc_report_json = ?")
                vals.append(json.dumps(data["qc_report"], ensure_ascii=False))
            if sets:
                vals.append(data["job_id"])
                conn.execute(f"UPDATE videos SET {', '.join(sets)} WHERE job_id = ?", vals)


def get_store_stats() -> dict[str, Any]:
    init_store()
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        avail = {
            r["pillar"]: r["c"]
            for r in conn.execute("SELECT pillar, COUNT(*) AS c FROM items WHERE status = 'new' GROUP BY pillar").fetchall()
        }
        used = conn.execute("SELECT COUNT(*) FROM items WHERE status != 'new'").fetchone()[0]
        vids = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
    return {"total_items": total, "used_items": used, "available_by_pillar": avail, "total_videos": vids}
