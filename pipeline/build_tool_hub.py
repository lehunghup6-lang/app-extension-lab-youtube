"""Static Tool Hub Generator for Cloudflare Pages (`https://appextensionlab.pages.dev`).

Standalone CLI:
    python -m pipeline.build_tool_hub

Reads:
  - `state/my_apps.json` (User's 6 featured Chrome Extensions pinned at the top!)
  - `state/registry_videos.json` (Published YouTube videos linked straight to matching tools)
  - `state/registry_items.json` (Curated searchable directory of free tools & PC tips)
  - `assets/avatar_800x800.png` (Brand logo)

Outputs:
  - `hub/dist/index.html`, `hub/dist/logo.png`, `hub/dist/robots.txt`, `hub/dist/sitemap.xml`
  Zero personal email, zero tokens, zero trackers — 100% static blazing-fast HTML/CSS/JS.
"""
from __future__ import annotations

import html
import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .common import ASSETS_DIR, CHANNEL_HANDLE, CHANNEL_NAME, HUB_URL, REGISTRY_ITEMS_JSON, REGISTRY_VIDEOS_JSON, ROOT_DIR, STATE_DIR

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HUB_DIST = ROOT_DIR / "hub" / "dist"
VN_TZ = timezone(timedelta(hours=7))


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def build_tool_hub() -> dict[str, Any]:
    HUB_DIST.mkdir(parents=True, exist_ok=True)
    logo_src = ASSETS_DIR / "avatar_800x800.png"
    if logo_src.exists():
        shutil.copy2(logo_src, HUB_DIST / "logo.png")

    my_apps_raw = _load_json(STATE_DIR / "my_apps.json", {}).get("my_apps", [])
    my_apps = [a for a in my_apps_raw if a.get("enabled", True)]

    videos_raw = _load_json(REGISTRY_VIDEOS_JSON, [])
    public_videos = [
        v for v in videos_raw
        if v.get("youtube_video_id") and v.get("status") == "uploaded"
    ]
    public_videos.sort(key=lambda x: x.get("created_at", ""), reverse=True)

    items_raw = _load_json(REGISTRY_ITEMS_JSON, [])
    # Deduplicated clean directory items (skip redundant promo variations of the 6 featured apps)
    seen_urls: set[str] = {a.get("url", "").rstrip("/").lower() for a in my_apps}
    directory: list[dict[str, Any]] = []
    for it in sorted(items_raw, key=lambda x: (-int(x.get("priority", 0)), -float(x.get("score", 0)))):
        if it.get("source") in ("my_app_promo", "priority_promo"):
            continue
        url = (it.get("url") or "").strip()
        if url and url.rstrip("/").lower() in seen_urls:
            continue
        if url:
            seen_urls.add(url.rstrip("/").lower())
        extra = it.get("extra") or {}
        directory.append(
            {
                "title": it.get("title", "").strip(),
                "pillar": it.get("pillar", "apps"),
                "url": url,
                "summary": (it.get("summary") or "").strip(),
                "shortcut": extra.get("shortcut", ""),
                "platform": extra.get("platform", ""),
                "used": it.get("status", "new") != "new",
            }
        )
        if len(directory) >= 140:
            break

    pillar_meta = {
        "extensions": {"label": "Chrome Extension", "color": "#2563EB", "bg": "#EFF6FF"},
        "apps": {"label": "Phần mềm PC", "color": "#059669", "bg": "#ECFDF5"},
        "ai_tools": {"label": "Công cụ AI", "color": "#4F46E5", "bg": "#EEF2FF"},
        "pc_tips": {"label": "Mẹo máy tính", "color": "#D97706", "bg": "#FFFBEB"},
    }

    # Build Featured 6 Own Extensions HTML
    featured_cards = []
    for app in my_apps:
        name = html.escape(app["name"])
        tagline = html.escape(app.get("tagline", ""))
        free_note = html.escape(app.get("free_tier_note", "Miễn phí 100%"))
        url = html.escape(app.get("url", "#"))
        store_url = html.escape(app.get("store_url", "") or app.get("url", "#"))
        feats = "".join(f"<li>{html.escape(f)}</li>" for f in (app.get("key_features") or [])[:3])
        store_btn = (
            f'<a class="btn-primary" href="{store_url}" target="_blank" rel="noopener">Cài miễn phí ↗</a>'
            if store_url
            else ""
        )
        web_btn = (
            f'<a class="btn-ghost" href="{url}" target="_blank" rel="noopener">Xem chi tiết</a>'
            if url and url != store_url
            else ""
        )
        featured_cards.append(
            f"""
            <article class="app-card">
              <div class="app-head">
                <span class="badge-own">CHÍNH CHỦ · MIỄN PHÍ</span>
                <span class="badge-sub">{html.escape(pillar_meta.get(app.get('pillar', 'extensions'), pillar_meta['extensions'])['label'])}</span>
              </div>
              <h3>{name}</h3>
              <p class="app-tag">{tagline}</p>
              <ul class="feat-list">{feats}</ul>
              <div class="app-foot">
                <span class="free-note">{free_note}</span>
                <div class="btn-row">{store_btn}{web_btn}</div>
              </div>
            </article>
            """
        )

    # Build Recent YouTube Videos Strip
    video_cards = []
    for v in public_videos[:8]:
        v_url = html.escape(v.get("youtube_url") or f"https://youtu.be/{v['youtube_video_id']}")
        v_title = html.escape(v.get("title", ""))
        v_fmt = "Video Dài 16:9" if v.get("format") == "long" else "Shorts"
        v_pl = html.escape(v.get("playlist", ""))
        video_cards.append(
            f"""
            <a class="vid-card" href="{v_url}" target="_blank" rel="noopener">
              <span class="vid-pill {'vid-long' if v.get('format') == 'long' else ''}">{v_fmt}</span>
              <h4>{v_title}</h4>
              <span class="vid-pl">{v_pl}</span>
            </a>
            """
        )

    dir_json = json.dumps(directory, ensure_ascii=False).replace("</", "<\\/")
    updated_vn = datetime.now(VN_TZ).strftime("%d/%m/%Y")

    page_html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(CHANNEL_NAME)} — Kho Công Cụ, Extension &amp; Phần Mềm Miễn Phí</title>
  <meta name="description" content="Tổng hợp toàn bộ Chrome Extension chính chủ, phần mềm PC miễn phí, công cụ AI và mẹo máy tính đã review trên kênh YouTube {html.escape(CHANNEL_NAME)}." />
  <link rel="canonical" href="{html.escape(HUB_URL)}/" />
  <link rel="icon" type="image/png" href="/logo.png" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700;800&family=JetBrains+Mono:wght@600;700&display=swap" rel="stylesheet" />
  <style>
    :root {{
      --bg: #F8FAFC;
      --surface: #FFFFFF;
      --ink: #0F172A;
      --muted: #475569;
      --border: #E2E8F0;
      --accent: #2563EB;
      --accent-soft: #EFF6FF;
      --emerald: #059669;
      --radius: 20px;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: 'Be Vietnam Pro', system-ui, -apple-system, sans-serif;
      background:
        radial-gradient(circle at 85% 8%, rgba(37, 99, 235, 0.08), transparent 42%),
        radial-gradient(circle at 12% 16%, rgba(16, 185, 129, 0.07), transparent 36%),
        var(--bg);
      color: var(--ink);
      line-height: 1.55;
      min-height: 100vh;
    }}
    .wrap {{ max-width: 1140px; margin: 0 auto; padding: 24px 20px 72px; }}
    header {{
      display: flex; align-items: center; justify-content: space-between; gap: 16px;
      padding: 14px 20px; background: rgba(255,255,255,0.92); backdrop-filter: blur(12px);
      border: 1px solid var(--border); border-radius: 18px; position: sticky; top: 14px; z-index: 20;
      box-shadow: 0 10px 30px -18px rgba(15,23,42,0.18);
    }}
    .brand {{ display: flex; align-items: center; gap: 12px; text-decoration: none; color: var(--ink); }}
    .brand img {{ width: 42px; height: 42px; border-radius: 11px; }}
    .brand-name {{ font-weight: 800; font-size: 18px; letter-spacing: -0.02em; }}
    .brand-sub {{ font-size: 12px; color: var(--muted); }}
    .yt-btn {{
      display: inline-flex; align-items: center; gap: 8px; padding: 10px 18px;
      border-radius: 999px; background: #0F172A; color: #FFF; font-weight: 700;
      font-size: 14px; text-decoration: none; transition: transform .15s, background .15s;
    }}
    .yt-btn:hover {{ background: #DC2626; transform: translateY(-1px); }}
    .hero {{ text-align: center; padding: 54px 12px 36px; max-width: 780px; margin: 0 auto; }}
    .hero-pill {{
      display: inline-flex; align-items: center; gap: 8px; padding: 7px 16px;
      border-radius: 999px; background: var(--accent-soft); border: 1px solid #BFDBFE;
      color: var(--accent); font-weight: 700; font-size: 13px; margin-bottom: 18px;
    }}
    h1 {{ font-size: clamp(28px, 4.4vw, 44px); font-weight: 800; letter-spacing: -0.03em; line-height: 1.18; margin-bottom: 14px; }}
    .hero p {{ color: var(--muted); font-size: 17px; }}
    .sec-head {{ display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; margin: 40px 0 18px; flex-wrap: wrap; }}
    .sec-head h2 {{ font-size: 23px; font-weight: 800; letter-spacing: -0.02em; }}
    .sec-head span {{ font-size: 14px; color: var(--muted); }}
    .featured-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 18px; }}
    .app-card {{
      background: var(--surface); border: 1.5px solid var(--border); border-radius: var(--radius);
      padding: 22px; display: flex; flex-direction: column; gap: 12px;
      box-shadow: 0 14px 36px -24px rgba(15,23,42,0.22); transition: border-color .15s, transform .15s;
    }}
    .app-card:hover {{ border-color: #93C5FD; transform: translateY(-2px); }}
    .app-head {{ display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }}
    .badge-own {{
      font-family: 'JetBrains Mono', monospace; font-size: 11px; font-weight: 700;
      padding: 4px 10px; border-radius: 8px; background: #ECFDF5; color: #047857; border: 1px solid #A7F3D0;
    }}
    .badge-sub {{ font-size: 12px; font-weight: 600; color: var(--muted); }}
    .app-card h3 {{ font-size: 18px; font-weight: 800; line-height: 1.3; }}
    .app-tag {{ font-size: 14px; color: var(--muted); }}
    .feat-list {{ padding-left: 18px; font-size: 13.5px; color: #334155; display: flex; flex-direction: column; gap: 5px; }}
    .app-foot {{ margin-top: auto; padding-top: 12px; border-top: 1px solid #F1F5F9; display: flex; flex-direction: column; gap: 10px; }}
    .free-note {{ font-size: 12.5px; font-weight: 600; color: var(--emerald); }}
    .btn-row {{ display: flex; gap: 10px; flex-wrap: wrap; }}
    .btn-primary {{
      padding: 10px 16px; border-radius: 12px; background: var(--accent); color: #FFF;
      text-decoration: none; font-weight: 700; font-size: 14px; flex: 1; text-align: center;
    }}
    .btn-primary:hover {{ background: #1D4ED8; }}
    .btn-ghost {{
      padding: 10px 14px; border-radius: 12px; background: #F1F5F9; color: var(--ink);
      text-decoration: none; font-weight: 700; font-size: 14px; text-align: center;
    }}
    .btn-ghost:hover {{ background: #E2E8F0; }}
    .vid-strip {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 14px; }}
    .vid-card {{
      background: var(--surface); border: 1px solid var(--border); border-radius: 16px;
      padding: 16px; text-decoration: none; color: var(--ink); display: flex; flex-direction: column; gap: 8px;
      transition: border-color .15s, transform .15s;
    }}
    .vid-card:hover {{ border-color: #CBD5E1; transform: translateY(-2px); }}
    .vid-pill {{
      align-self: flex-start; font-size: 11px; font-weight: 800; padding: 3px 9px;
      border-radius: 999px; background: #FEE2E2; color: #B91C1C;
    }}
    .vid-pill.vid-long {{ background: #EFF6FF; color: #1D4ED8; }}
    .vid-card h4 {{ font-size: 14.5px; font-weight: 700; line-height: 1.35; }}
    .vid-pl {{ font-size: 12px; color: var(--muted); margin-top: auto; }}
    .toolbar {{
      display: flex; gap: 12px; flex-wrap: wrap; align-items: center; margin-bottom: 18px;
      background: var(--surface); padding: 14px; border-radius: 16px; border: 1px solid var(--border);
    }}
    .search-box {{
      flex: 1; min-width: 220px; padding: 11px 16px; border-radius: 12px;
      border: 1.5px solid var(--border); font-family: inherit; font-size: 15px; outline: none;
    }}
    .search-box:focus {{ border-color: var(--accent); }}
    .tabs {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    .tab {{
      padding: 9px 14px; border-radius: 11px; border: 1px solid var(--border);
      background: #F8FAFC; color: var(--muted); font-family: inherit; font-weight: 700;
      font-size: 13px; cursor: pointer;
    }}
    .tab.active {{ background: var(--ink); color: #FFF; border-color: var(--ink); }}
    .dir-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 14px; }}
    .tool-card {{
      background: var(--surface); border: 1px solid var(--border); border-radius: 16px;
      padding: 18px; display: flex; flex-direction: column; gap: 8px;
    }}
    .tool-top {{ display: flex; align-items: center; justify-content: space-between; gap: 8px; }}
    .p-badge {{ font-size: 11.5px; font-weight: 700; padding: 3px 10px; border-radius: 999px; }}
    .tool-card h4 {{ font-size: 16px; font-weight: 700; line-height: 1.3; }}
    .tool-card p {{ font-size: 13.5px; color: var(--muted); }}
    .tool-link {{
      margin-top: auto; padding-top: 8px; display: inline-flex; align-items: center; gap: 6px;
      color: var(--accent); font-weight: 700; font-size: 13.5px; text-decoration: none;
    }}
    .shortcut-pill {{
      margin-top: auto; align-self: flex-start; font-family: 'JetBrains Mono', monospace;
      font-size: 12.5px; font-weight: 700; padding: 5px 10px; border-radius: 8px;
      background: #F1F5F9; color: #0F172A; border: 1px solid #CBD5E1;
    }}
    footer {{
      margin-top: 56px; padding-top: 24px; border-top: 1px solid var(--border);
      text-align: center; font-size: 13.5px; color: var(--muted);
    }}
    @media (max-width: 600px) {{
      header {{ flex-direction: column; align-items: stretch; text-align: center; }}
      .brand {{ justify-content: center; }}
      .yt-btn {{ justify-content: center; }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <a class="brand" href="/">
        <img src="/logo.png" alt="{html.escape(CHANNEL_NAME)}" />
        <div>
          <div class="brand-name">{html.escape(CHANNEL_NAME)}</div>
          <div class="brand-sub">Kho công cụ &amp; tiện ích miễn phí</div>
        </div>
      </a>
      <a class="yt-btn" href="https://www.youtube.com/{html.escape(CHANNEL_HANDLE)}" target="_blank" rel="noopener">
        ▶ Kênh YouTube {html.escape(CHANNEL_HANDLE)}
      </a>
    </header>

    <section class="hero">
      <div class="hero-pill">⚡ Cập nhật liên tục · 100% link chính thức &amp; miễn phí</div>
      <h1>Kho Tiện Ích Chrome, Phần Mềm PC &amp; Công Cụ AI Đáng Dùng Nhất</h1>
      <p>Gom gọn toàn bộ extension chính chủ và công cụ thực chiến xuất hiện trên kênh <strong>{html.escape(CHANNEL_NAME)}</strong> — tìm phát thấy ngay, không quảng cáo rác.</p>
    </section>

    <div class="sec-head">
      <h2>⭐ Bộ {len(my_apps)} Chrome Extension Chính Chủ Miễn Phí</h2>
      <span>Cài trực tiếp trên Chrome / Edge / Cốc Cốc / Brave</span>
    </div>
    <section class="featured-grid">
      {''.join(featured_cards)}
    </section>

    <div class="sec-head">
      <h2>🎬 Video Mới Nhất Trên Kênh</h2>
      <a href="https://www.youtube.com/{html.escape(CHANNEL_HANDLE)}/videos" target="_blank" rel="noopener" style="color:var(--accent);font-weight:700;font-size:14px;text-decoration:none;">Xem tất cả trên YouTube ↗</a>
    </div>
    <section class="vid-strip">
      {''.join(video_cards)}
    </section>

    <div class="sec-head">
      <h2>🧰 Danh Bạ Công Cụ &amp; Mẹo Máy Tính (<span id="countLbl">{len(directory)}</span>)</h2>
      <span>Gõ tên công cụ hoặc nhu cầu (VD: PDF, RAM, Excel, AI...)</span>
    </div>
    <div class="toolbar">
      <input id="q" class="search-box" type="search" placeholder="Tìm nhanh tiện ích, phần mềm, phím tắt..." autocomplete="off" />
      <div class="tabs" id="tabs">
        <button class="tab active" data-p="all">Tất cả</button>
        <button class="tab" data-p="extensions">Chrome Extension</button>
        <button class="tab" data-p="apps">Phần mềm PC</button>
        <button class="tab" data-p="ai_tools">Công cụ AI</button>
        <button class="tab" data-p="pc_tips">Mẹo máy tính</button>
      </div>
    </div>
    <section class="dir-grid" id="dirGrid"></section>

    <footer>
      <p><strong>{html.escape(CHANNEL_NAME)}</strong> ({html.escape(CHANNEL_HANDLE)}) · Cập nhật ngày {updated_vn} · Toàn bộ đường dẫn đều trỏ tới trang chủ hoặc Chrome Web Store chính thức.</p>
    </footer>
  </div>

  <script>
    const ITEMS = {dir_json};
    const META = {json.dumps(pillar_meta, ensure_ascii=False)};
    let activePillar = "all";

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
      if (!rows.length) {{
        grid.innerHTML = '<div style="grid-column:1/-1;text-align:center;padding:32px;color:#64748B;">Không tìm thấy công cụ khớp từ khóa — thử từ khóa ngắn hơn nhé!</div>';
        return;
      }}
      grid.innerHTML = rows.slice(0, 80).map((it) => {{
        const m = META[it.pillar] || META.apps;
        const foot = it.url
          ? `<a class="tool-link" href="${{esc(it.url)}}" target="_blank" rel="noopener">Mở trang chính thức ↗</a>`
          : (it.shortcut ? `<span class="shortcut-pill">${{esc(it.shortcut)}}</span>` : "");
        return `<article class="tool-card">
          <div class="tool-top">
            <span class="p-badge" style="background:${{m.bg}};color:${{m.color}};">${{m.label}}</span>
          </div>
          <h4>${{esc(it.title)}}</h4>
          <p>${{esc(it.summary)}}</p>
          ${{foot}}
        </article>`;
      }}).join("");
    }}

    document.getElementById("q").addEventListener("input", render);
    document.getElementById("tabs").addEventListener("click", (e) => {{
      const btn = e.target.closest(".tab");
      if (!btn) return;
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activePillar = btn.dataset.p;
      render();
    }});
    render();
  </script>
</body>
</html>
"""
    (HUB_DIST / "index.html").write_text(page_html, encoding="utf-8")
    (HUB_DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {HUB_URL}/sitemap.xml\n", encoding="utf-8")
    (HUB_DIST / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f'<url><loc>{HUB_URL}/</loc><lastmod>{datetime.now(VN_TZ).strftime("%Y-%m-%d")}</lastmod></url></urlset>\n',
        encoding="utf-8",
    )
    return {
        "dist_dir": str(HUB_DIST),
        "featured_apps": len(my_apps),
        "directory_tools": len(directory),
        "videos_listed": len(public_videos[:8]),
        "hub_url": HUB_URL,
    }


def main() -> None:
    res = build_tool_hub()
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
