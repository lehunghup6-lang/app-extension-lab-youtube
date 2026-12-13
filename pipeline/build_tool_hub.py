"""Static SEO Tool Hub Generator for Cloudflare Pages (`https://appextensionlab.pages.dev`).

Standalone CLI:
    python -m pipeline.build_tool_hub

Generates a clean, low-text, production-grade Light Mode hub (`frontend-ui-pro` standard):
  - `hub/dist/index.html` (Compact Hero, Featured Products Grid, 4 Visual Video Thumbnails, 12-item Paginated Searchable Directory)
  - `hub/dist/cong-cu/<slug>/index.html` (Dedicated SEO detail pages with embedded YouTube videos & JSON-LD schema)
  - `hub/dist/<showcase>/index.html` (Standalone interactive showcases like `/meshcloud-cam/`)
  - `hub/dist/sitemap.xml`, `hub/dist/robots.txt`, `hub/dist/logo.png`
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .common import (
    ASSETS_DIR,
    CHANNEL_HANDLE,
    CHANNEL_NAME,
    HUB_URL,
    REGISTRY_ITEMS_JSON,
    REGISTRY_VIDEOS_JSON,
    ROOT_DIR,
    STATE_DIR,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HUB_DIST = ROOT_DIR / "hub" / "dist"
SHOWCASE_DIR = ROOT_DIR / "showcase"
VN_TZ = timezone(timedelta(hours=7))

# Crisp Lucide-style inline SVGs (stroke-width=1.85, zero emojis!)
ICO_PLAY = '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>'
ICO_EXT = '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>'
ICO_ARROW = '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg>'
ICO_BACK = '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="19" y1="12" x2="5" y2="12"/><polyline points="12 19 5 12 12 5"/></svg>'
ICO_SEARCH = '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>'
ICO_CHECK = '<svg class="ico-sm" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>'
ICO_GRID = '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/></svg>'
ICO_VIDEO = '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="5" width="15" height="14" rx="2"/><polygon points="22 7 17 10.5 17 13.5 22 17 22 7"/></svg>'
ICO_STAR = '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>'


def _slugify(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D"))
    s = "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return re.sub(r"-+", "-", s).strip("-")[:72] or "tool"


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _short_blurb(text: str, max_len: int = 108) -> str:
    """Keep homepage card copy scannable (1 concise phrase, never a wall of text)."""
    s = re.sub(r"\s+", " ", (text or "").strip())
    if len(s) <= max_len:
        return s
    cut = s[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-—–")
    return f"{cut}…"


def _parse_publish_dt_vn(v: dict[str, Any]) -> datetime | None:
    raw = (v.get("scheduled_for") or v.get("created_at") or "").strip()
    m = re.match(r"(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})(?::(\d{2}))?", raw)
    if not m:
        return None
    try:
        sec = int(m.group(3) or 0)
        hh, mm = map(int, m.group(2).split(":"))
        yy, mo, dd = map(int, m.group(1).split("-"))
        return datetime(yy, mo, dd, hh, mm, sec, tzinfo=VN_TZ)
    except Exception:
        return None


def _thumb_is_live(vid_id: str) -> bool:
    import urllib.request

    try:
        req = urllib.request.Request(f"https://i.ytimg.com/vi/{vid_id}/mqdefault.jpg", method="HEAD")
        with urllib.request.urlopen(req, timeout=4) as resp:
            return resp.status == 200
    except Exception:
        return False


def _match_video_for_tool(name: str, videos: list[dict[str, Any]]) -> dict[str, Any] | None:
    tokens = [
        t for t in _slugify(name).split("-")
        if len(t) >= 3 and t not in ("chrome", "google", "tren", "may", "tinh", "cho", "voi", "tien", "ich")
    ]
    if not tokens:
        return None
    best, best_hits = None, 0
    for v in videos:
        vt = _slugify(v.get("title", "") + " " + v.get("job_id", ""))
        hits = sum(1 for tok in tokens if tok in vt)
        if hits > best_hits:
            best_hits = hits
            best = v
    return best if best_hits >= 2 or (len(tokens) == 1 and best_hits == 1) else None


def _render_detail_page(
    *,
    slug: str,
    title: str,
    tagline: str,
    pillar_label: str,
    url: str,
    store_url: str,
    features: list[str],
    pain_point: str,
    free_note: str,
    video: dict[str, Any] | None,
    is_own: bool,
    updated_vn: str,
    related_links: list[tuple[str, str]],
) -> str:
    canonical = f"{HUB_URL}/cong-cu/{slug}/"
    yt_embed = ""
    if video and video.get("youtube_video_id"):
        vid_id = html.escape(video["youtube_video_id"])
        is_short = video.get("format", "short") == "short"
        ratio_cls = "yt-wrap yt-short" if is_short else "yt-wrap"
        yt_embed = f"""
        <section class="card" style="margin-top:18px;">
          <h2 class="sec-h">{ICO_VIDEO}<span>Video hướng dẫn thực tế</span></h2>
          <p class="sub" style="margin-bottom:14px;">{html.escape(video.get('title', title))}</p>
          <div class="{ratio_cls}">
            <iframe src="https://www.youtube.com/embed/{vid_id}" title="{html.escape(title)}" frameborder="0" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture" allowfullscreen loading="lazy"></iframe>
          </div>
        </section>
        """

    feats_html = "".join(f"<li>{html.escape(f)}</li>" for f in features[:5] if f)
    pain_html = f'<div class="pain-box"><strong>Giải quyết vấn đề:</strong> {html.escape(pain_point)}</div>' if pain_point else ""
    raw_primary = (store_url or url or f"https://www.youtube.com/{CHANNEL_HANDLE}").strip()
    is_internal = raw_primary.startswith(f"{HUB_URL}/")
    primary_href = html.escape(raw_primary[len(HUB_URL):] if is_internal else raw_primary)
    primary_attrs = "" if is_internal else ' target="_blank" rel="noopener"'
    if "chromewebstore" in raw_primary:
        primary_lbl = f"<span>Cài trên Chrome Web Store</span>{ICO_EXT}"
    elif is_internal:
        primary_lbl = f"<span>Xem Demo tương tác</span>{ICO_ARROW}"
    else:
        primary_lbl = f"<span>Mở trang chính thức</span>{ICO_EXT}"
    secondary_btn = (
        f'<a class="btn-ghost" href="{html.escape(url)}" target="_blank" rel="noopener"><span>Trang giới thiệu</span>{ICO_EXT}</a>'
        if url and store_url and url != store_url
        else ""
    )
    rel_html = "".join(
        f'<a class="rel-chip" href="/cong-cu/{html.escape(rs)}/">{html.escape(rt)}</a>'
        for rs, rt in related_links[:6]
        if rs != slug
    )
    ld_json = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "SoftwareApplication",
            "name": title,
            "applicationCategory": "UtilitiesApplication",
            "operatingSystem": "Windows, macOS, Chrome",
            "offers": {"@type": "Offer", "price": "0", "priceCurrency": "VND"},
            "description": tagline,
            "url": canonical,
        },
        ensure_ascii=False,
    )

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} | {html.escape(CHANNEL_NAME)}</title>
  <meta name="description" content="{html.escape(tagline[:155])}" />
  <link rel="canonical" href="{canonical}" />
  <link rel="icon" type="image/png" href="/logo.png" />
  <meta property="og:title" content="{html.escape(title)} | {html.escape(CHANNEL_NAME)}" />
  <meta property="og:description" content="{html.escape(tagline[:155])}" />
  <meta property="og:url" content="{canonical}" />
  <meta property="og:type" content="article" />
  <script type="application/ld+json">{ld_json}</script>
  <style>
    :root {{
      --bg:#F6F8FB; --surface:#FFFFFF; --subtle:#F1F5F9; --border:#E2E8F0;
      --ink:#0F172A; --ink-2:#334155; --muted:#64748B;
      --primary:#2563EB; --primary-h:#1D4ED8; --primary-soft:#EFF6FF;
      --live:#059669; --live-bg:#ECFDF5; --live-text:#065F46;
    }}
    *, *::before, *::after {{ box-sizing:border-box; margin:0; padding:0; }}
    body {{ font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--ink); line-height:1.55; -webkit-font-smoothing:antialiased; }}
    :focus-visible {{ outline:2px solid var(--primary); outline-offset:2px; }}
    .ico {{ width:18px; height:18px; flex-shrink:0; }}
    .ico-sm {{ width:15px; height:15px; flex-shrink:0; }}
    .wrap {{ max-width:820px; margin:0 auto; padding:20px 16px 56px; }}
    .nav {{ display:flex; align-items:center; justify-content:space-between; margin-bottom:20px; gap:12px; flex-wrap:wrap; }}
    .back {{ display:inline-flex; align-items:center; gap:6px; text-decoration:none; color:var(--ink-2); font-weight:600; font-size:14px; padding:7px 11px; border-radius:10px; background:var(--surface); border:1px solid var(--border); transition:border-color .14s, color .14s; }}
    .back:hover {{ border-color:var(--primary); color:var(--primary); }}
    .yt-pill {{ display:inline-flex; align-items:center; gap:7px; text-decoration:none; background:var(--ink); color:#FFF; padding:8px 14px; border-radius:999px; font-weight:600; font-size:13px; transition:background-color .14s; }}
    .yt-pill:hover {{ background:#DC2626; }}
    .card {{ background:var(--surface); border:1px solid var(--border); border-radius:16px; padding:22px; box-shadow:0 1px 2px rgba(15,23,42,.04),0 4px 12px rgba(15,23,42,.03); }}
    .badges {{ display:flex; gap:8px; flex-wrap:wrap; margin-bottom:12px; }}
    .b-own {{ background:var(--live-bg); color:var(--live-text); border:1px solid #A7F3D0; padding:3px 10px; border-radius:999px; font-size:12px; font-weight:700; }}
    .b-cat {{ background:var(--primary-soft); color:var(--primary); padding:3px 10px; border-radius:999px; font-size:12px; font-weight:600; }}
    h1 {{ font-size:clamp(22px,3.2vw,30px); font-weight:700; letter-spacing:-0.02em; line-height:1.22; margin-bottom:10px; }}
    .lead {{ font-size:15px; color:var(--ink-2); margin-bottom:16px; }}
    .sub {{ font-size:14px; color:var(--muted); }}
    .pain-box {{ background:#FFF1F2; border-left:3px solid #E11D48; padding:11px 14px; border-radius:10px; font-size:14px; color:#881337; margin-bottom:16px; }}
    .sec-h {{ display:flex; align-items:center; gap:8px; font-size:17px; font-weight:700; letter-spacing:-0.015em; margin-bottom:10px; }}
    ul.feats {{ padding-left:18px; display:flex; flex-direction:column; gap:7px; margin:10px 0 18px; color:var(--ink-2); font-size:14.5px; }}
    .free-row {{ display:inline-flex; align-items:center; gap:6px; font-size:13.5px; color:var(--live-text); font-weight:600; }}
    .cta-row {{ display:flex; gap:10px; flex-wrap:wrap; margin-top:16px; }}
    .btn-primary {{ display:inline-flex; align-items:center; gap:7px; background:var(--primary); color:#FFF; text-decoration:none; padding:11px 18px; border-radius:11px; font-weight:600; font-size:14.5px; transition:background-color .14s; }}
    .btn-primary:hover {{ background:var(--primary-h); }}
    .btn-ghost {{ display:inline-flex; align-items:center; gap:7px; background:var(--subtle); color:var(--ink); text-decoration:none; padding:11px 16px; border-radius:11px; font-weight:600; font-size:14.5px; border:1px solid var(--border); transition:border-color .14s; }}
    .btn-ghost:hover {{ border-color:var(--primary); color:var(--primary); }}
    .yt-wrap {{ position:relative; width:100%; padding-bottom:56.25%; border-radius:12px; overflow:hidden; background:#0F172A; }}
    .yt-wrap.yt-short {{ max-width:330px; padding-bottom:0; height:586px; margin:0 auto; }}
    .yt-wrap iframe {{ position:absolute; inset:0; width:100%; height:100%; }}
    .rel-row {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:10px; }}
    .rel-chip {{ text-decoration:none; background:var(--subtle); color:var(--ink-2); padding:7px 12px; border-radius:9px; font-size:13px; font-weight:600; border:1px solid var(--border); transition:border-color .14s, color .14s; }}
    .rel-chip:hover {{ border-color:var(--primary); color:var(--primary); }}
    footer {{ margin-top:32px; text-align:center; font-size:12.5px; color:var(--muted); }}
  </style>
</head>
<body>
  <div class="wrap">
    <nav class="nav">
      <a class="back" href="/">{ICO_BACK}<span>Kho công cụ</span></a>
      <a class="yt-pill" href="https://www.youtube.com/{html.escape(CHANNEL_HANDLE)}?sub_confirmation=1" target="_blank" rel="noopener">{ICO_PLAY}<span>YouTube</span></a>
    </nav>
    <article class="card">
      <div class="badges">
        {'<span class="b-own">Chính chủ · Miễn phí</span>' if is_own else ''}
        <span class="b-cat">{html.escape(pillar_label)}</span>
      </div>
      <h1>{html.escape(title)}</h1>
      <p class="lead">{html.escape(tagline)}</p>
      {pain_html}
      {'<h2 class="sec-h">Điểm nổi bật</h2><ul class="feats">' + feats_html + '</ul>' if feats_html else ''}
      <div class="free-row">{ICO_CHECK}<span>{html.escape(free_note or 'Miễn phí · Link chính thức')}</span></div>
      <div class="cta-row">
        <a class="btn-primary" href="{primary_href}"{primary_attrs}>{primary_lbl}</a>
        {secondary_btn}
      </div>
    </article>
    {yt_embed}
    <section class="card" style="margin-top:18px;">
      <h2 class="sec-h">{ICO_GRID}<span>Công cụ khác</span></h2>
      <div class="rel-row">{rel_html}</div>
    </section>
    <footer>Cập nhật {updated_vn} · {html.escape(CHANNEL_NAME)}</footer>
  </div>
</body>
</html>
"""


def build_tool_hub() -> dict[str, Any]:
    HUB_DIST.mkdir(parents=True, exist_ok=True)
    detail_dir = HUB_DIST / "cong-cu"
    if detail_dir.exists():
        shutil.rmtree(detail_dir)
    detail_dir.mkdir(parents=True, exist_ok=True)

    logo_src = ASSETS_DIR / "avatar_800x800.png"
    if logo_src.exists():
        shutil.copy2(logo_src, HUB_DIST / "logo.png")

    my_apps_raw = _load_json(STATE_DIR / "my_apps.json", {}).get("my_apps", [])
    my_apps = [a for a in my_apps_raw if a.get("enabled", True)]

    now_vn = datetime.now(VN_TZ)
    videos_raw = _load_json(REGISTRY_VIDEOS_JSON, [])
    public_videos: list[dict[str, Any]] = []
    for v in videos_raw:
        if not (v.get("youtube_video_id") and v.get("status") == "uploaded"):
            continue
        pub_dt = _parse_publish_dt_vn(v)
        # Skip future-scheduled private videos so visitors never hit 404 thumbnails or Private links!
        if pub_dt and pub_dt > now_vn:
            continue
        v["_pub_sort"] = pub_dt.isoformat() if pub_dt else (v.get("created_at") or "")
        public_videos.append(v)
    public_videos.sort(key=lambda x: x.get("_pub_sort", ""), reverse=True)

    items_raw = _load_json(REGISTRY_ITEMS_JSON, [])
    seen_urls: set[str] = {a.get("url", "").rstrip("/").lower() for a in my_apps if a.get("url")}
    directory: list[dict[str, Any]] = []
    for it in sorted(items_raw, key=lambda x: (-int(x.get("priority", 0)), -float(x.get("score", 0)))):
        if it.get("source") in ("my_app_promo", "priority_promo"):
            continue
        if it.get("status") in ("rejected_low_viral", "rejected_duplicate", "paused_over_promoted"):
            continue
        url = (it.get("url") or "").strip()
        if url and url.rstrip("/").lower() in seen_urls:
            continue
        if url:
            seen_urls.add(url.rstrip("/").lower())
        extra = it.get("extra") or {}
        t_clean = it.get("title", "").strip()
        if not t_clean:
            continue
        directory.append(
            {
                "slug": _slugify(t_clean),
                "title": t_clean,
                "pillar": it.get("pillar", "apps"),
                "url": url,
                "summary": _short_blurb(it.get("summary") or "", 96),
                "full_summary": (it.get("summary") or "").strip(),
                "shortcut": (extra.get("shortcut") or "").replace("->", "→").replace("<-", "←"),
                "platform": extra.get("platform", ""),
                "used": it.get("status", "new") != "new",
            }
        )
        if len(directory) >= 120:
            break

    pillar_meta = {
        "extensions": {"label": "Extension", "color": "#1D4ED8", "bg": "#EFF6FF"},
        "apps": {"label": "Phần mềm", "color": "#065F46", "bg": "#ECFDF5"},
        "ai_tools": {"label": "Công cụ AI", "color": "#4338CA", "bg": "#EEF2FF"},
        "pc_tips": {"label": "Mẹo PC", "color": "#92400E", "bg": "#FFFBEB"},
    }

    updated_vn = datetime.now(VN_TZ).strftime("%d/%m/%Y")
    lastmod_iso = datetime.now(VN_TZ).strftime("%Y-%m-%d")

    seo_pages_urls: list[str] = [f"{HUB_URL}/"]

    # Copy tracked standalone showcase landing pages (e.g. `showcase/meshcloud-cam/index.html` -> `hub/dist/meshcloud-cam/`)
    showcase_count = 0
    if SHOWCASE_DIR.is_dir():
        for src_dir in sorted(SHOWCASE_DIR.iterdir()):
            if not src_dir.is_dir() or not (src_dir / "index.html").is_file():
                continue
            pslug = _slugify(src_dir.name)
            dst_dir = HUB_DIST / pslug
            if dst_dir.exists():
                shutil.rmtree(dst_dir)
            shutil.copytree(src_dir, dst_dir)
            seo_pages_urls.append(f"{HUB_URL}/{pslug}/")
            showcase_count += 1

    related_pool: list[tuple[str, str]] = [(_slugify(a["name"]), a["name"].split("—")[0].strip()) for a in my_apps]
    for it in directory[:24]:
        related_pool.append((it["slug"], it["title"].split("—")[0].strip()[:44]))

    seo_count = 0
    for app in my_apps:
        sl = _slugify(app["name"])
        app["_slug"] = sl
        vid_match = _match_video_for_tool(app["name"], public_videos)
        d_html = _render_detail_page(
            slug=sl,
            title=app["name"],
            tagline=app.get("tagline", ""),
            pillar_label=pillar_meta.get(app.get("pillar", "extensions"), pillar_meta["extensions"])["label"],
            url=app.get("url", ""),
            store_url=app.get("store_url", ""),
            features=app.get("key_features") or [],
            pain_point=app.get("pain_point", ""),
            free_note=app.get("free_tier_note", "Miễn phí 100%"),
            video=vid_match,
            is_own=True,
            updated_vn=updated_vn,
            related_links=related_pool,
        )
        pdir = detail_dir / sl
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "index.html").write_text(d_html, encoding="utf-8")
        seo_pages_urls.append(f"{HUB_URL}/cong-cu/{sl}/")
        seo_count += 1

    generated_slugs = {a["_slug"] for a in my_apps}
    for it in directory[:36]:
        sl = it["slug"]
        if sl in generated_slugs:
            continue
        generated_slugs.add(sl)
        it["detail_path"] = f"/cong-cu/{sl}/"
        vid_match = _match_video_for_tool(it["title"], public_videos)
        feats = [it["full_summary"]] if it["full_summary"] else []
        if it.get("shortcut"):
            feats.append(f"Phím tắt: {it['shortcut']}")
        if it.get("platform"):
            feats.append(f"Hỗ trợ: {it['platform']}")
        d_html = _render_detail_page(
            slug=sl,
            title=it["title"],
            tagline=it["full_summary"],
            pillar_label=pillar_meta.get(it["pillar"], pillar_meta["apps"])["label"],
            url=it["url"],
            store_url="",
            features=feats,
            pain_point="",
            free_note="Miễn phí · Link chính thức an toàn",
            video=vid_match,
            is_own=False,
            updated_vn=updated_vn,
            related_links=related_pool,
        )
        pdir = detail_dir / sl
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "index.html").write_text(d_html, encoding="utf-8")
        seo_pages_urls.append(f"{HUB_URL}/cong-cu/{sl}/")
        seo_count += 1

    # Strip full_summary from client JSON to keep payload lean
    client_dir = [{k: v for k, v in it.items() if k != "full_summary"} for it in directory]

    # Streamlined Featured Cards: 1-line title + 2-line concise summary + 2 clean buttons (ZERO bullet walls!)
    featured_cards = []
    for app in my_apps:
        short_name = app["name"].split("—")[0].strip()
        blurb = _short_blurb(app.get("tagline", ""), 104)
        raw_store = (app.get("store_url", "") or app.get("url", "")).strip()
        detail_href = f"/cong-cu/{html.escape(app['_slug'])}/"
        is_internal = raw_store.startswith(f"{HUB_URL}/")
        card_href = html.escape(raw_store[len(HUB_URL):]) if is_internal else detail_href
        if is_internal:
            primary_btn = f'<a class="btn-primary" href="{card_href}"><span>Xem Demo</span>{ICO_ARROW}</a>'
            cat_lbl = "Giải pháp 0đ"
        elif raw_store:
            lbl = "Cài miễn phí" if "chromewebstore" in raw_store else "Mở công cụ"
            primary_btn = f'<a class="btn-primary" href="{html.escape(raw_store)}" target="_blank" rel="noopener"><span>{lbl}</span>{ICO_EXT}</a>'
            cat_lbl = pillar_meta.get(app.get("pillar", "extensions"), pillar_meta["extensions"])["label"]
        else:
            primary_btn = ""
            cat_lbl = pillar_meta.get(app.get("pillar", "apps"), pillar_meta["apps"])["label"]
        secondary_btn = f'<a class="btn-ghost" href="{detail_href}">Chi tiết</a>'
        featured_cards.append(
            f"""
            <article class="app-card">
              <div class="card-top">
                <span class="pill-own">Miễn phí</span>
                <span class="pill-cat">{html.escape(cat_lbl)}</span>
              </div>
              <h3><a href="{card_href}">{html.escape(short_name)}</a></h3>
              <p class="card-desc">{html.escape(blurb)}</p>
              <div class="card-actions">{primary_btn}{secondary_btn}</div>
            </article>
            """
        )

    # Compact 4-card Visual Video Strip with VERIFIED live YouTube thumbnails (zero 404 private placeholders!)
    video_cards = []
    for v in public_videos[:16]:
        if len(video_cards) >= 4:
            break
        vid_id = html.escape(v["youtube_video_id"])
        if not _thumb_is_live(v["youtube_video_id"]):
            continue
        v_url = html.escape(v.get("youtube_url") or f"https://youtu.be/{vid_id}")
        v_title = html.escape(re.sub(r"\s*#shorts\b", "", v.get("title", ""), flags=re.IGNORECASE).strip())
        is_long = v.get("format") == "long"
        v_fmt = "Video 16:9" if is_long else "Shorts"
        video_cards.append(
            f"""
            <a class="vid-card" href="{v_url}" target="_blank" rel="noopener">
              <div class="vid-thumb">
                <img src="https://i.ytimg.com/vi/{vid_id}/mqdefault.jpg" alt="{v_title}" loading="lazy" />
                <span class="vid-badge {'long' if is_long else ''}">{v_fmt}</span>
              </div>
              <h4>{v_title}</h4>
            </a>
            """
        )

    dir_json = json.dumps(client_dir, ensure_ascii=False).replace("</", "<\\/")

    page_html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(CHANNEL_NAME)} — Kho Công Cụ &amp; Tiện Ích Miễn Phí</title>
  <meta name="description" content="Kho tiện ích Chrome chính chủ, phần mềm PC miễn phí, công cụ AI và mẹo máy tính từ kênh {html.escape(CHANNEL_NAME)}." />
  <link rel="canonical" href="{html.escape(HUB_URL)}/" />
  <link rel="icon" type="image/png" href="/logo.png" />
  <style>
    :root {{
      --bg:#F6F8FB; --surface:#FFFFFF; --subtle:#F1F5F9; --border:#E2E8F0; --border-s:#CBD5E1;
      --ink:#0F172A; --ink-2:#334155; --muted:#64748B;
      --primary:#2563EB; --primary-h:#1D4ED8; --primary-soft:#EFF6FF; --primary-b:#BFDBFE;
      --live-bg:#ECFDF5; --live-b:#A7F3D0; --live-t:#065F46;
      --sh-sm:0 1px 2px rgba(15,23,42,.04), 0 4px 12px rgba(15,23,42,.03);
      --sh-md:0 2px 6px rgba(15,23,42,.05), 0 12px 28px rgba(15,23,42,.06);
    }}
    *, *::before, *::after {{ box-sizing:border-box; margin:0; padding:0; }}
    body {{
      font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
      background:var(--bg); color:var(--ink); line-height:1.48;
      -webkit-font-smoothing:antialiased; overflow-x:hidden;
    }}
    a {{ color:inherit; text-decoration:none; }}
    button {{ font-family:inherit; }}
    :focus-visible {{ outline:2px solid var(--primary); outline-offset:2px; }}
    .num {{ font-variant-numeric:tabular-nums; }}
    .ico {{ width:17px; height:17px; flex-shrink:0; }}
    .ico-sm {{ width:14px; height:14px; flex-shrink:0; }}

    .topbar {{
      position:sticky; top:0; z-index:30;
      background:rgba(255,255,255,.9); backdrop-filter:blur(12px); -webkit-backdrop-filter:blur(12px);
      border-bottom:1px solid var(--border);
    }}
    .topbar-in {{
      max-width:1120px; margin:0 auto; padding:10px 20px;
      display:flex; align-items:center; justify-content:space-between; gap:12px;
    }}
    .brand {{ display:inline-flex; align-items:center; gap:10px; font-weight:700; font-size:15.5px; letter-spacing:-0.015em; }}
    .brand img {{ width:32px; height:32px; border-radius:9px; }}
    .yt-btn {{
      display:inline-flex; align-items:center; gap:7px; height:36px; padding:0 14px;
      border-radius:999px; background:var(--ink); color:#FFF; font-weight:600; font-size:13.5px;
      transition:background-color .14s;
    }}
    .yt-btn:hover {{ background:#DC2626; }}

    .wrap {{ max-width:1120px; margin:0 auto; padding:0 20px 64px; }}
    .hero {{ padding:36px 0 28px; display:flex; flex-direction:column; align-items:flex-start; gap:10px; }}
    h1 {{ font-size:clamp(24px,3.4vw,34px); font-weight:700; letter-spacing:-0.025em; line-height:1.18; }}
    .hero p {{ color:var(--muted); font-size:15px; max-width:560px; }}

    .sec-head {{
      display:flex; align-items:center; justify-content:space-between; gap:12px;
      margin:28px 0 14px; flex-wrap:wrap;
    }}
    .sec-title {{ display:inline-flex; align-items:center; gap:8px; font-size:18px; font-weight:700; letter-spacing:-0.015em; }}
    .sec-link {{ display:inline-flex; align-items:center; gap:5px; font-size:13.5px; font-weight:600; color:var(--primary); }}
    .sec-link:hover {{ text-decoration:underline; }}

    /* Featured Own Products — Airy 3-col cards, zero bullet walls */
    .feat-grid {{ display:grid; grid-template-columns:repeat(3,1fr); gap:14px; }}
    .app-card {{
      background:var(--surface); border:1px solid var(--border); border-radius:14px;
      padding:16px; display:flex; flex-direction:column; gap:9px; box-shadow:var(--sh-sm);
      transition:border-color .14s, transform .14s;
    }}
    .app-card:hover {{ border-color:var(--primary-b); transform:translateY(-2px); }}
    .card-top {{ display:flex; align-items:center; justify-content:space-between; gap:8px; }}
    .pill-own {{
      font-size:11px; font-weight:700; padding:2px 8px; border-radius:999px;
      background:var(--live-bg); color:var(--live-t); border:1px solid var(--live-b);
    }}
    .pill-cat {{ font-size:11.5px; font-weight:600; color:var(--muted); }}
    .app-card h3 {{ font-size:15.5px; font-weight:700; letter-spacing:-0.012em; line-height:1.3; }}
    .app-card h3 a:hover {{ color:var(--primary); }}
    .card-desc {{
      font-size:13.5px; color:var(--ink-2);
      display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden;
    }}
    .card-actions {{ margin-top:auto; padding-top:8px; display:flex; gap:8px; }}
    .btn-primary {{
      flex:1; height:36px; padding:0 12px; border-radius:9px; background:var(--primary); color:#FFF;
      font-size:13px; font-weight:600; display:inline-flex; align-items:center; justify-content:center; gap:6px;
      transition:background-color .14s;
    }}
    .btn-primary:hover {{ background:var(--primary-h); }}
    .btn-ghost {{
      height:36px; padding:0 12px; border-radius:9px; background:var(--subtle); color:var(--ink-2);
      border:1px solid var(--border); font-size:13px; font-weight:600;
      display:inline-flex; align-items:center; justify-content:center;
      transition:border-color .14s, color .14s;
    }}
    .btn-ghost:hover {{ border-color:var(--primary); color:var(--primary); }}

    /* Visual 4-card Video Row */
    .vid-grid {{ display:grid; grid-template-columns:repeat(4,1fr); gap:14px; }}
    .vid-card {{
      background:var(--surface); border:1px solid var(--border); border-radius:14px;
      overflow:hidden; display:flex; flex-direction:column; box-shadow:var(--sh-sm);
      transition:border-color .14s, transform .14s;
    }}
    .vid-card:hover {{ border-color:var(--border-s); transform:translateY(-2px); }}
    .vid-thumb {{ position:relative; aspect-ratio:16/9; background:#0F172A; overflow:hidden; }}
    .vid-thumb img {{ width:100%; height:100%; object-fit:cover; display:block; }}
    .vid-badge {{
      position:absolute; top:8px; left:8px; font-size:11px; font-weight:700;
      padding:2px 8px; border-radius:999px; background:rgba(225,29,72,.92); color:#FFF;
    }}
    .vid-badge.long {{ background:rgba(37,99,235,.92); }}
    .vid-card h4 {{
      padding:11px 12px 13px; font-size:13.5px; font-weight:600; line-height:1.38; color:var(--ink);
      display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden;
    }}

    /* Searchable Compact Directory (12 at a time) */
    .toolbar {{
      display:flex; gap:10px; flex-wrap:wrap; align-items:center; margin-bottom:14px;
      background:var(--surface); padding:10px 12px; border-radius:14px; border:1px solid var(--border);
      box-shadow:var(--sh-sm);
    }}
    .search-wrap {{ flex:1; min-width:210px; position:relative; display:flex; align-items:center; }}
    .search-wrap svg {{ position:absolute; left:12px; color:var(--muted); pointer-events:none; }}
    .search-box {{
      width:100%; height:38px; padding:0 12px 0 36px; border-radius:9px;
      border:1px solid var(--border); background:var(--subtle); font-family:inherit; font-size:14px; color:var(--ink);
      transition:border-color .14s, background-color .14s;
    }}
    .search-box:focus {{ outline:none; border-color:var(--primary); background:var(--surface); }}
    .tabs {{ display:flex; gap:4px; padding:3px; background:var(--subtle); border-radius:10px; flex-wrap:wrap; }}
    .tab {{
      height:32px; padding:0 11px; border-radius:7px; border:none; background:transparent;
      color:var(--ink-2); font-size:13px; font-weight:600; cursor:pointer;
      transition:background-color .14s, color .14s;
    }}
    .tab.active {{ background:var(--surface); color:var(--primary); box-shadow:0 1px 2px rgba(15,23,42,.06); }}

    .dir-grid {{ display:grid; grid-template-columns:repeat(3,1fr); gap:12px; }}
    .tool-card {{
      background:var(--surface); border:1px solid var(--border); border-radius:13px;
      padding:14px 15px; display:flex; flex-direction:column; gap:7px; box-shadow:var(--sh-sm);
      transition:border-color .14s;
    }}
    .tool-card:hover {{ border-color:var(--border-s); }}
    .p-badge {{
      align-self:flex-start; font-size:11px; font-weight:700; padding:2px 8px; border-radius:999px;
    }}
    .tool-card h4 {{
      font-size:14.5px; font-weight:700; line-height:1.32;
      display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden;
    }}
    .tool-card p {{
      font-size:13px; color:var(--muted);
      display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden;
    }}
    .tool-foot {{
      margin-top:auto; padding-top:8px; display:flex; align-items:center; justify-content:space-between; gap:8px;
      font-size:12.5px; font-weight:600;
    }}
    .tool-link {{ color:var(--primary); display:inline-flex; align-items:center; gap:4px; }}
    .tool-link:hover {{ text-decoration:underline; }}
    .tool-detail {{ color:var(--muted); }}
    .tool-detail:hover {{ color:var(--ink); }}
    .shortcut-pill {{
      font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:11.5px; font-weight:600;
      padding:2px 8px; border-radius:6px; background:var(--subtle); color:var(--ink-2); border:1px solid var(--border);
    }}
    .more-wrap {{ text-align:center; margin-top:16px; }}
    .more-btn {{
      height:38px; padding:0 18px; border-radius:10px; border:1px solid var(--border-s);
      background:var(--surface); color:var(--ink); font-size:13.5px; font-weight:600; cursor:pointer;
      transition:border-color .14s, color .14s;
    }}
    .more-btn:hover {{ border-color:var(--primary); color:var(--primary); }}

    footer {{ margin-top:44px; padding-top:18px; border-top:1px solid var(--border); text-align:center; font-size:12.5px; color:var(--muted); }}

    @media (max-width:960px) {{
      .feat-grid, .dir-grid {{ grid-template-columns:repeat(2,1fr); }}
      .vid-grid {{ grid-template-columns:repeat(2,1fr); }}
    }}
    @media (max-width:640px) {{
      .topbar-in {{ padding:9px 14px; }}
      .wrap {{ padding:0 14px 48px; }}
      .hero {{ padding:24px 0 18px; }}
      .feat-grid, .dir-grid, .vid-grid {{ grid-template-columns:1fr; }}
    }}
    @media (prefers-reduced-motion:reduce) {{
      * {{ transition-duration:.01ms !important; }}
    }}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-in">
      <a class="brand" href="/">
        <img src="/logo.png" alt="{html.escape(CHANNEL_NAME)}" />
        <span>{html.escape(CHANNEL_NAME)}</span>
      </a>
      <a class="yt-btn" href="https://www.youtube.com/{html.escape(CHANNEL_HANDLE)}?sub_confirmation=1" target="_blank" rel="noopener">
        {ICO_PLAY}<span>YouTube</span>
      </a>
    </div>
  </header>

  <main class="wrap">
    <section class="hero">
      <h1>Kho công cụ &amp; tiện ích miễn phí</h1>
      <p>Tổng hợp link chính thức các tiện ích, phần mềm và mẹo máy tính trên kênh {html.escape(CHANNEL_NAME)}.</p>
    </section>

    <div class="sec-head">
      <h2 class="sec-title">{ICO_STAR}<span>Sản phẩm chính chủ (<span class="num">{len(my_apps)}</span>)</span></h2>
    </div>
    <section class="feat-grid">{''.join(featured_cards)}</section>

    <div class="sec-head">
      <h2 class="sec-title">{ICO_VIDEO}<span>Video mới nhất</span></h2>
      <a class="sec-link" href="https://www.youtube.com/{html.escape(CHANNEL_HANDLE)}/videos" target="_blank" rel="noopener">
        <span>Xem tất cả</span>{ICO_EXT}
      </a>
    </div>
    <section class="vid-grid">{''.join(video_cards)}</section>

    <div class="sec-head">
      <h2 class="sec-title">{ICO_GRID}<span>Danh bạ công cụ (<span class="num" id="countLbl">{len(client_dir)}</span>)</span></h2>
    </div>
    <div class="toolbar">
      <div class="search-wrap">
        {ICO_SEARCH}
        <input id="q" class="search-box" type="search" placeholder="Tìm nhanh (PDF, RAM, AI, Zalo, Wi-Fi...)" autocomplete="off" aria-label="Tìm công cụ" />
      </div>
      <div class="tabs" id="tabs" role="tablist">
        <button class="tab active" type="button" data-p="all">Tất cả</button>
        <button class="tab" type="button" data-p="extensions">Extension</button>
        <button class="tab" type="button" data-p="apps">Phần mềm</button>
        <button class="tab" type="button" data-p="ai_tools">AI</button>
        <button class="tab" type="button" data-p="pc_tips">Mẹo PC</button>
      </div>
    </div>
    <section class="dir-grid" id="dirGrid"></section>
    <div class="more-wrap" id="moreWrap"></div>

    <footer>{html.escape(CHANNEL_NAME)} ({html.escape(CHANNEL_HANDLE)}) · Cập nhật {updated_vn}</footer>
  </main>

  <script>
    const ITEMS = {dir_json};
    const META = {json.dumps(pillar_meta, ensure_ascii=False)};
    let activePillar = "all";
    let visibleLimit = 12;

    const esc = (s) => String(s || "").replace(/[&<>"']/g, (c) => ({{"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;","'":"&#39;"}}[c]));
    const norm = (s) => String(s || "").normalize("NFD").replace(/[\\u0300-\\u036f]/g, "").toLowerCase();

    function render() {{
      const kw = norm(document.getElementById("q").value.trim());
      const rows = ITEMS.filter((it) => {{
        if (activePillar !== "all" && it.pillar !== activePillar) return false;
        if (!kw) return true;
        return norm(it.title + " " + it.summary + " " + it.shortcut).includes(kw);
      }});
      document.getElementById("countLbl").textContent = rows.length;
      const grid = document.getElementById("dirGrid");
      const moreWrap = document.getElementById("moreWrap");
      if (!rows.length) {{
        grid.innerHTML = '<div style="grid-column:1/-1;text-align:center;padding:28px;color:#64748B;font-size:14px;">Không tìm thấy công cụ khớp từ khóa.</div>';
        moreWrap.innerHTML = "";
        return;
      }}
      const slice = rows.slice(0, visibleLimit);
      grid.innerHTML = slice.map((it) => {{
        const m = META[it.pillar] || META.apps;
        const left = it.url
          ? `<a class="tool-link" href="${{esc(it.url)}}" target="_blank" rel="noopener">Mở trang ↗</a>`
          : (it.shortcut ? `<span class="shortcut-pill">${{esc(it.shortcut)}}</span>` : "<span></span>");
        const right = it.detail_path ? `<a class="tool-detail" href="${{esc(it.detail_path)}}">Chi tiết →</a>` : "";
        return `<article class="tool-card">
          <span class="p-badge" style="background:${{m.bg}};color:${{m.color}};">${{m.label}}</span>
          <h4>${{esc(it.title)}}</h4>
          <p>${{esc(it.summary)}}</p>
          <div class="tool-foot">${{left}}${{right}}</div>
        </article>`;
      }}).join("");
      const rem = rows.length - slice.length;
      moreWrap.innerHTML = rem > 0
        ? `<button class="more-btn" type="button" id="loadMoreBtn">Xem thêm (${{Math.min(12, rem)}} / còn ${{rem}})</button>`
        : "";
      const btn = document.getElementById("loadMoreBtn");
      if (btn) btn.addEventListener("click", () => {{ visibleLimit += 12; render(); }});
    }}

    document.getElementById("q").addEventListener("input", () => {{ visibleLimit = 12; render(); }});
    document.getElementById("tabs").addEventListener("click", (e) => {{
      const btn = e.target.closest(".tab");
      if (!btn) return;
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activePillar = btn.dataset.p;
      visibleLimit = 12;
      render();
    }});
    render();
  </script>
</body>
</html>
"""
    (HUB_DIST / "index.html").write_text(page_html, encoding="utf-8")
    (HUB_DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {HUB_URL}/sitemap.xml\n", encoding="utf-8")
    sitemap_entries = "".join(
        f"<url><loc>{html.escape(u)}</loc><lastmod>{lastmod_iso}</lastmod></url>"
        for u in seo_pages_urls
    )
    (HUB_DIST / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sitemap_entries}</urlset>\n',
        encoding="utf-8",
    )
    return {
        "dist_dir": str(HUB_DIST),
        "featured_apps": len(my_apps),
        "directory_tools": len(client_dir),
        "seo_detail_pages": seo_count,
        "showcase_pages": showcase_count,
        "sitemap_urls": len(seo_pages_urls),
        "videos_listed": len(public_videos[:4]),
        "hub_url": HUB_URL,
    }


def main() -> None:
    res = build_tool_hub()
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
