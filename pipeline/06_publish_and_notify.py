r"""Stage 6 — Multi-Backend Cloud YouTube Publisher & Telegram Telemetry.

Standalone CLI:
    python -m pipeline.06_publish_and_notify --job-dir jobs/<job_id> --backend dry-run
    python -m pipeline.06_publish_and_notify --job-dir jobs/<job_id> --backend api --mode scheduled
    python -m pipeline.06_publish_and_notify --job-dir jobs/<job_id> --backend studio --mode scheduled

Cloud Backends (100% GitHub Actions Compatible via Base64 Secrets):
  - `api`     : Official YouTube Data API v3 (`YT_OAUTH_TOKEN_B64` + `YT_CLIENT_SECRETS_B64`) — fastest,
                zero CAPTCHA/IP issues on cloud runners; supports Scheduled `publishAt`, Playlist, Thumbnail.
  - `studio`  : Playwright YouTube Studio (`YT_STUDIO_STORAGE_B64` cookie state exported once via `--export-state`).
  - `dry-run` : Validates QC report, logs payload, and delivers MP4/QC sheet via Telegram without uploading.

Notifications:
  - Cloud: Official Telegram Bot API (`TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`)
  - Local fallback: `~/.gemini/config/telegram/send_telegram.py` (if present on local dev machine)
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from .common import CHANNEL_NAME, PILLAR_PLAYLISTS, STATE_DIR, STUDIO_CHANNEL_URL, resolve_chrome_executable
from .dedup_store import export_git_registries, mark_item_status, upsert_video_record

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

VN_TZ = timezone(timedelta(hours=7))
LOCAL_TELEGRAM_SCRIPT = Path.home() / ".gemini" / "config" / "telegram" / "send_telegram.py"


def _sanitize_youtube_text(text: str) -> str:
    """YouTube Data API v3 rejects '<' and '>' in snippet.title / description / tags (HTTP 400 invalidDescription)."""
    if not text:
        return ""
    s = str(text)
    s = s.replace("<->", "↔").replace("->", "→").replace("<-", "←")
    s = s.replace("=>", "⇒").replace("<=", "≤").replace(">=", "≥")
    s = s.replace("<", "").replace(">", "")
    lines = [ln for ln in s.splitlines() if ln.strip() != "-"]
    return "\n".join(lines).strip()


def compute_schedule_iso(time_vn: str = "11:30", fmt: str = "short") -> tuple[datetime, str]:
    """
    Pick the earliest FREE upcoming golden-hour slot (>= 30 mins ahead) matching the active Growth Phase:
      - Launch Phase (30 days): Shorts at 11:30 / 17:30 / 20:30 daily; Long Videos at 19:00 daily.
      - Steady Phase (after 30 days): Shorts at 11:30 / 19:30 daily; Long Videos at 19:00 on Wed & Sun.
    Prevents slot collisions cleanly across multi-day rolling buffers!
    """
    from .common import get_active_daily_plan

    now_vn = datetime.now(VN_TZ)
    booked: set[str] = set()
    booked_by_day: dict[str, int] = {}
    reg_path = STATE_DIR / "registry_videos.json"
    if reg_path.exists():
        try:
            for v in json.loads(reg_path.read_text(encoding="utf-8")):
                if v.get("status") == "uploaded" and v.get("scheduled_for"):
                    v_fmt = v.get("format", "short")
                    if v_fmt == fmt:
                        norm = v["scheduled_for"].replace(" GMT+7", "").strip()
                        booked.add(norm)
                        day_k = norm[:10]
                        booked_by_day[day_k] = booked_by_day.get(day_k, 0) + 1
        except Exception:
            pass

    for day_offset in range(0, 90):
        base_day = now_vn + timedelta(days=day_offset)
        plan = get_active_daily_plan(base_day)
        day_str = base_day.strftime("%Y-%m-%d")
        if fmt == "long":
            if base_day.weekday() not in plan["long_weekdays"]:
                continue
            slot_times = [str(plan["long_time_vn"])]
        else:
            slot_times = sorted(set(s["time_vn"] for s in plan["short_slots"]))
        if booked_by_day.get(day_str, 0) >= len(slot_times):
            continue

        for st_str in slot_times:
            hh, mm = map(int, st_str.split(":"))
            cand = base_day.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if cand <= now_vn + timedelta(minutes=30):
                continue
            key = cand.strftime("%Y-%m-%d %H:%M")
            if key not in booked:
                return cand, cand.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    hh, mm = map(int, time_vn.split(":"))
    target = (now_vn + timedelta(days=1)).replace(hour=hh, minute=mm, second=0, microsecond=0)
    return target, target.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def send_telegram_alert(message: str, files: list[Path] | None = None) -> bool:
    """Send report via Telegram Bot API (GitHub Actions) or local Telethon script (Windows)."""
    bot_tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if bot_tok and chat_id:
        try:
            requests.post(
                f"https://api.telegram.org/bot{bot_tok}/sendMessage",
                json={"chat_id": chat_id, "text": message, "disable_web_page_preview": False},
                timeout=20,
            )
            for f in files or []:
                if not f.exists() or f.stat().st_size > 48 * 1024 * 1024:
                    continue
                endpoint = "sendPhoto" if f.suffix.lower() in {".png", ".jpg", ".jpeg"} else "sendDocument"
                field = "photo" if endpoint == "sendPhoto" else "document"
                with open(f, "rb") as fh:
                    requests.post(
                        f"https://api.telegram.org/bot{bot_tok}/{endpoint}",
                        data={"chat_id": chat_id},
                        files={field: fh},
                        timeout=60,
                    )
            return True
        except Exception as exc:
            print(f"[stage6] Telegram Bot warn: {exc}")
            return False

    if LOCAL_TELEGRAM_SCRIPT.exists():
        cmd = ["python", str(LOCAL_TELEGRAM_SCRIPT), "--message", message]
        valid = [str(f) for f in (files or []) if f.exists()]
        if valid:
            cmd.extend(["--files", *valid])
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        return res.returncode == 0
    return False


def _materialize_b64_secret(env_var: str, local_fallback: Path) -> Path | None:
    raw = os.environ.get(env_var, "").strip()
    if raw:
        tmp = Path(tempfile.gettempdir()) / f"{env_var.lower()}.json"
        tmp.write_bytes(base64.b64decode(raw))
        return tmp
    return local_fallback if local_fallback.exists() else None


def publish_via_youtube_api(
    mp4_path: Path,
    script: dict[str, Any],
    mode: str = "scheduled",
) -> dict[str, Any]:
    """Upload via official YouTube Data API v3 (ideal for headless GitHub Actions)."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    scopes = [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube",
    ]
    token_path = _materialize_b64_secret("YT_OAUTH_TOKEN_B64", STATE_DIR / "yt_oauth_token.json")
    if not token_path:
        raise FileNotFoundError(
            "Thiếu YT_OAUTH_TOKEN_B64 (GitHub Secret) hoặc state/yt_oauth_token.json. "
            "Chạy `python -m pipeline.06_publish_and_notify --auth-api` trên máy 1 lần để tạo token."
        )

    creds = Credentials.from_authorized_user_file(str(token_path), scopes)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")

    yt = build("youtube", "v3", credentials=creds)
    publish_at_iso = None
    sched_str = ""
    fmt = script.get("format", "short")
    if mode == "scheduled":
        dt_vn, publish_at_iso = compute_schedule_iso(script.get("scheduled_time_vn", "11:30"), fmt=fmt)
        sched_str = dt_vn.strftime("%Y-%m-%d %H:%M GMT+7")

    safe_title = _sanitize_youtube_text(script.get("video_title", ""))[:100]
    safe_desc = _sanitize_youtube_text(script.get("video_description", ""))[:4900]
    safe_tags = [
        t for t in (_sanitize_youtube_text(x)[:100] for x in script.get("tags", [])[:15])
        if t
    ]
    body: dict[str, Any] = {
        "snippet": {
            "title": safe_title,
            "description": safe_desc,
            "tags": safe_tags,
            "categoryId": "28",  # Science & Technology
            "defaultLanguage": "vi",
        },
        "status": {
            "privacyStatus": "private" if publish_at_iso else mode,
            "selfDeclaredMadeForKids": False,
        },
    }
    if publish_at_iso:
        body["status"]["publishAt"] = publish_at_iso

    media = MediaFileUpload(str(mp4_path), chunksize=8 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    resp = yt.videos().insert(part="snippet,status", body=body, media_body=media).execute()
    vid_id = resp["id"]
    actual_privacy = resp.get("status", {}).get("privacyStatus", mode)
    print(f"[stage6] YouTube Data API v3 upload OK: vid_id={vid_id} | actual_privacy={actual_privacy}")

    # Auto-assign to matching Playlist
    target_pl = script.get("playlist", "")
    playlist_assigned = False
    if target_pl:
        try:
            pls = yt.playlists().list(part="snippet", mine=True, maxResults=25).execute().get("items", [])
            pl_match = next((p for p in pls if p["snippet"]["title"].strip() == target_pl.strip()), None)
            if pl_match:
                yt.playlistItems().insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "playlistId": pl_match["id"],
                            "resourceId": {"kind": "youtube#video", "videoId": vid_id},
                        }
                    },
                ).execute()
                playlist_assigned = True
        except Exception as exc:
            print(f"[stage6] playlist assign warn: {exc}")

    # Auto-upload custom 1280x720 Thumbnail for Long-Form 16:9 videos (graceful catch if channel needs phone verify)
    thumb_uploaded = False
    thumb_file = mp4_path.parent / "thumbnail_1280x720.jpg"
    if fmt == "long" and thumb_file.exists():
        try:
            yt.thumbnails().set(
                videoId=vid_id,
                media_body=MediaFileUpload(str(thumb_file), mimetype="image/jpeg"),
            ).execute()
            thumb_uploaded = True
            print(f"[stage6] Uploaded custom 1280x720 thumbnail for {vid_id}")
        except Exception as exc:
            print(f"[stage6] custom thumbnail warn (non-fatal): {exc}")

    # Auto-upload Vietnamese .srt captions via YouTube Data API v3 (boosts YouTube Search SEO; graceful catch if token lacks force-ssl)
    srt_uploaded = False
    srt_file = mp4_path.parent / "captions_vi.srt"
    if srt_file.exists() and srt_file.stat().st_size > 20:
        try:
            yt.captions().insert(
                part="snippet",
                body={"snippet": {"videoId": vid_id, "language": "vi", "name": "Tiếng Việt", "isDraft": False}},
                media_body=MediaFileUpload(str(srt_file), mimetype="application/octet-stream"),
            ).execute()
            srt_uploaded = True
            print(f"[stage6] Uploaded Vietnamese SRT captions for {vid_id}")
        except Exception as exc:
            print(f"[stage6] SRT caption upload skipped (non-fatal): {exc}")

    url = f"https://youtube.com/shorts/{vid_id}" if fmt == "short" else f"https://youtu.be/{vid_id}"
    return {
        "ok": True,
        "backend": "api",
        "youtube_video_id": vid_id,
        "youtube_url": url,
        "studio_edit_url": f"https://studio.youtube.com/video/{vid_id}/edit",
        "actual_privacy": actual_privacy,
        "playlist_assigned": playlist_assigned,
        "thumb_uploaded": thumb_uploaded,
        "srt_uploaded": srt_uploaded,
        "scheduled_for": sched_str,
        "publish_mode": mode,
    }


def publish_via_studio_storage(
    mp4_path: Path,
    script: dict[str, Any],
    mode: str = "scheduled",
) -> dict[str, Any]:
    """Upload via Playwright headless/headed YouTube Studio using saved storage_state.json."""
    from playwright.sync_api import sync_playwright

    storage_path = _materialize_b64_secret("YT_STUDIO_STORAGE_B64", STATE_DIR / "yt_studio_storage.json")
    if not storage_path:
        raise FileNotFoundError(
            "Thiếu YT_STUDIO_STORAGE_B64 hoặc state/yt_studio_storage.json. "
            "Chạy `python -m pipeline.06_publish_and_notify --export-state` trên máy 1 lần để lưu phiên Studio."
        )

    dt_vn, _ = compute_schedule_iso(script.get("scheduled_time_vn", "11:30"))
    exe = resolve_chrome_executable()
    desktop_ua = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/136.0.0.0 Safari/537.36"
    )
    with sync_playwright() as p:
        kwargs: dict[str, Any] = {
            "headless": True,
            "args": ["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        }
        if exe:
            kwargs["executable_path"] = exe
        else:
            kwargs["channel"] = "chromium"
        browser = p.chromium.launch(**kwargs)
        ctx = browser.new_context(
            storage_state=str(storage_path),
            viewport={"width": 1366, "height": 900},
            user_agent=desktop_ua,
            locale="vi-VN",
        )
        page = ctx.new_page()
        try:
            page.goto(f"{STUDIO_CHANNEL_URL}/videos/upload?d=ud", wait_until="domcontentloaded", timeout=45000)
            try:
                page.locator("ytcp-uploads-file-picker, #select-files-button, #upload-icon, #create-icon, ytcp-welcome-dialog").first.wait_for(state="attached", timeout=15000)
            except Exception:
                pass
            page.wait_for_timeout(3000)
            print(f"[stage6] Studio loaded (exe={exe or 'bundled-chromium'}): url={page.url} | title={page.title()}")
            if not page.url.startswith("https://studio.youtube.com"):
                raise RuntimeError(
                    "Google yêu cầu xác minh danh tính lại trên IP máy chủ cloud (chuyển hướng sang accounts.google.com). "
                    "Hãy cấu hình YT_OAUTH_TOKEN_B64 (YouTube Data API v3 chính chủ) để upload 24/7 không bao giờ bị chặn IP."
                )
        except Exception:
            browser.close()
            raise

        # Dismiss any welcome/consent dialogs on fresh headless runner
        for txt in ["Continue", "Tiếp tục", "Dismiss", "Bỏ qua", "Close", "Đóng", "Got it", "Đã hiểu"]:
            try:
                btn = page.locator(f"ytcp-welcome-dialog button:has-text('{txt}'), tp-yt-paper-dialog button:has-text('{txt}')").first
                if btn.is_visible(timeout=800):
                    btn.click()
                    page.wait_for_timeout(800)
            except Exception:
                pass

        # Ensure upload picker dialog is open; click Create/Upload if ?d=ud didn't auto-open it
        fin = page.locator("ytcp-uploads-file-picker input[type='file'], input[name='Filedata'], input[type='file']").first
        if fin.count() == 0:
            for sel in [
                "#upload-icon",
                "#create-icon",
                "ytcp-button#create-icon",
                "button:has-text('Upload videos')",
                "button:has-text('Tải video lên')",
                "button:has-text('Create')",
                "button:has-text('Tạo')",
            ]:
                try:
                    loc = page.locator(sel).first
                    if loc.count() > 0 and loc.is_visible(timeout=1200):
                        loc.click(timeout=8000)
                        page.wait_for_timeout(1200)
                        up_mi = page.locator("tp-yt-paper-item:has-text('Upload videos'), tp-yt-paper-item:has-text('Tải video lên')").first
                        if up_mi.count() > 0 and up_mi.is_visible(timeout=1500):
                            up_mi.click(timeout=8000)
                            page.wait_for_timeout(1800)
                        break
                except Exception:
                    continue
            fin = page.locator("ytcp-uploads-file-picker input[type='file'], input[name='Filedata'], input[type='file']").first

        if fin.count() > 0:
            fin.set_input_files(str(mp4_path.resolve()))
        else:
            # Use Playwright file chooser directly via Select files button (handles lazy shadow DOM inputs)
            sel_btn = page.locator("#select-files-button, button:has-text('Select files'), button:has-text('Chọn tệp')").first
            try:
                sel_btn.wait_for(state="visible", timeout=15000)
            except Exception as exc:
                snippet = page.locator("body").inner_text()[:300].replace("\n", " ")
                browser.close()
                raise RuntimeError(f"Không thấy nút upload trên Studio ({page.url}): {snippet}") from exc
            with page.expect_file_chooser(timeout=15000) as fc_info:
                sel_btn.click()
            fc_info.value.set_files(str(mp4_path.resolve()))
        page.wait_for_timeout(6000)

        # Log every open dialog/overlay & immediately detect Google Re-Auth / Verify prompts on cloud IPs
        def _dump_overlays(tag_name: str) -> list[dict[str, Any]]:
            info = page.evaluate("""() => {
                const res = [];
                for (const el of document.querySelectorAll('tp-yt-paper-dialog, ytcp-dialog, ytcp-uploads-dialog, ytcp-confirmation-dialog, ytcp-reauth-dialog, [role="dialog"]')) {
                    const r = el.getBoundingClientRect();
                    const st = getComputedStyle(el);
                    if ((r.width > 0 && r.height > 0) || el.hasAttribute('opened')) {
                        res.push({
                            tag: el.tagName,
                            id: el.id || '',
                            cls: (el.className || '').toString().slice(0, 70),
                            z: st.zIndex,
                            w: Math.round(r.width),
                            h: Math.round(r.height),
                            txt: (el.innerText || '').slice(0, 220).replace(/\\s+/g, ' ')
                        });
                    }
                }
                return res;
            }""")
            print(f"[stage6] overlays({tag_name}): {json.dumps(info, ensure_ascii=False)}")
            return info

        overlays = _dump_overlays("after_attach")
        for dlg in overlays:
            low_txt = (dlg.get("txt") or "").lower()
            if any(k in low_txt for k in ["xác minh đó là bạn", "verify it's you", "xác minh danh tính", "confirm it's you", "đăng nhập lại", "sign in again"]):
                browser.close()
                raise RuntimeError(
                    "Google yêu cầu xác minh danh tính (Re-Auth) trên IP máy chủ cloud. "
                    "Dùng YT_OAUTH_TOKEN_B64 (YouTube Data API v3 chính chủ) để upload cloud không bao giờ bị chặn IP."
                )

        def _safe_click(loc, label: str = "el", timeout_ms: int = 8000) -> None:
            try:
                loc.click(timeout=min(timeout_ms, 5000))
            except Exception:
                # Dismiss any benign Studio tooltip/onboarding dialog above upload modal
                for txt in ["Đã hiểu", "Got it", "Đóng", "Close", "Bỏ qua", "Dismiss", "Tiếp tục", "Continue"]:
                    try:
                        ob = page.locator(
                            f"ytcp-welcome-dialog button:has-text('{txt}'), "
                            f"ytcp-onboarding-dialog button:has-text('{txt}'), "
                            f"ytcp-confirmation-dialog button:has-text('{txt}'), "
                            f"ytcp-feature-discovery-dialog button:has-text('{txt}')"
                        ).first
                        if ob.count() > 0 and ob.is_visible(timeout=500):
                            ob.click(force=True, timeout=3000)
                            page.wait_for_timeout(400)
                    except Exception:
                        pass
                try:
                    loc.click(force=True, timeout=timeout_ms)
                except Exception:
                    loc.evaluate("el => el.click()", timeout=timeout_ms)
                print(f"[stage6] _safe_click fallback used for {label}")

        def _set_contenteditable(loc, text: str, label: str) -> None:
            _safe_click(loc, label, timeout_ms=10000)
            loc.evaluate("el => el.focus()")
            page.keyboard.press("Control+A")
            page.keyboard.press("Backspace")
            page.keyboard.insert_text(text)
            page.wait_for_timeout(400)
            cur = (loc.inner_text() or "").strip()
            if text[:15].strip() not in cur:
                loc.evaluate(
                    """(el, val) => {
                        el.focus();
                        const sel = window.getSelection();
                        const range = document.createRange();
                        range.selectNodeContents(el);
                        sel.removeAllRanges();
                        sel.addRange(range);
                        document.execCommand('insertText', false, val);
                        el.dispatchEvent(new Event('input', { bubbles: true, composed: true }));
                    }""",
                    text,
                )
                page.wait_for_timeout(400)
                print(f"[stage6] DOM execCommand fallback applied for {label}")

        tbox = page.locator("ytcp-social-suggestions-textbox#title-textarea #textbox").first
        tbox.wait_for(state="visible", timeout=30000)
        _set_contenteditable(tbox, script["video_title"][:100], "title-textbox")

        dbox = page.locator("ytcp-social-suggestions-textbox#description-textarea #textbox").first
        _set_contenteditable(dbox, script["video_description"][:4900], "description-textbox")
        page.wait_for_timeout(500)

        # Assign matching Playlist (works on both Vietnamese & English Studio UI)
        target_pl = script.get("playlist", "")
        if target_pl:
            try:
                pl_trig = page.locator("ytcp-video-metadata-playlists ytcp-dropdown-trigger").first
                pl_trig.scroll_into_view_if_needed()
                _safe_click(pl_trig, "playlist-trigger", timeout_ms=6000)
                page.wait_for_timeout(1000)
                if page.locator("ytcp-playlist-dialog").count() > 0:
                    pl_lbl = page.locator(f"ytcp-playlist-dialog label:has-text('{target_pl}')").first
                    if pl_lbl.count() > 0:
                        _safe_click(pl_lbl, "playlist-item", timeout_ms=5000)
                        page.wait_for_timeout(400)
                    pl_done = page.locator("ytcp-playlist-dialog ytcp-button.done-button, ytcp-playlist-dialog button:has-text('Xong'), ytcp-playlist-dialog button:has-text('Done')").first
                    if pl_done.count() > 0:
                        _safe_click(pl_done, "playlist-done", timeout_ms=5000)
                        page.wait_for_timeout(500)
            except Exception as exc:
                print(f"[stage6] studio playlist warn: {exc}")

        # Ensure Not made for kids
        try:
            nfk = page.locator("tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']").first
            nfk.scroll_into_view_if_needed()
            _safe_click(nfk, "not-made-for-kids", timeout_ms=5000)
        except Exception:
            pass

        def _extract_yt_url() -> str:
            for sel in [
                "a.ytcp-video-info[href*='youtu']",
                "a[href*='youtube.com/shorts/']",
                "a[href*='youtu.be/']",
            ]:
                try:
                    loc = page.locator(sel).first
                    if loc.count() > 0:
                        href = (loc.get_attribute("href") or "").strip()
                        if href and ("youtu.be/" in href or "/shorts/" in href):
                            return href
                except Exception:
                    continue
            return ""

        yt_url = _extract_yt_url()

        for step_idx in range(3):
            _safe_click(page.locator("#next-button button, #next-button").first, f"next-button-{step_idx+1}", timeout_ms=10000)
            page.wait_for_timeout(1200)

        if not yt_url:
            yt_url = _extract_yt_url()

        try:
            if mode == "scheduled":
                try:
                    _safe_click(page.locator("#schedule-radio-button, tp-yt-paper-radio-button[name='SCHEDULE']").first, "schedule-radio", timeout_ms=8000)
                    page.wait_for_timeout(800)
                    time_inp = page.locator("ytcp-datetime-picker #time-of-day-trigger input, input[aria-label*='Giờ'], input[aria-label*='Time']").first
                    if time_inp.count() > 0:
                        _safe_click(time_inp, "schedule-time", timeout_ms=6000)
                        page.keyboard.press("Control+A")
                        page.keyboard.press("Backspace")
                        page.keyboard.type(dt_vn.strftime("%H:%M"))
                        page.keyboard.press("Enter")
                        page.wait_for_timeout(500)
                except Exception as exc:
                    print(f"[stage6] schedule picker fallback -> PUBLIC: {exc}")
                    _safe_click(page.locator("tp-yt-paper-radio-button[name='PUBLIC']").first, "public-fallback", timeout_ms=8000)
            elif mode == "public":
                _safe_click(page.locator("tp-yt-paper-radio-button[name='PUBLIC']").first, "public-radio", timeout_ms=10000)
            elif mode == "private":
                _safe_click(page.locator("tp-yt-paper-radio-button[name='PRIVATE']").first, "private-radio", timeout_ms=10000)
            else:
                _safe_click(page.locator("tp-yt-paper-radio-button[name='UNLISTED']").first, "unlisted-radio", timeout_ms=10000)
        except Exception:
            _dump_overlays("visibility_error")
            browser.close()
            raise

        # Wait for file upload transfer to finish before clicking Save/Publish
        for _ in range(40):
            if not yt_url:
                yt_url = _extract_yt_url()
            ptxt = ""
            try:
                if page.locator("ytcp-video-upload-progress").count() > 0:
                    ptxt = page.locator("ytcp-video-upload-progress").inner_text()
            except Exception:
                pass
            if any(
                ok_w in ptxt
                for ok_w in [
                    "100%",
                    "Kiểm tra xong",
                    "Checks complete",
                    "Đã tải lên",
                    "Upload complete",
                    "Finished processing",
                    "Đã xử lý xong",
                    "Chưa phát hiện vấn đề nào",
                    "No issues found",
                ]
            ):
                break
            page.wait_for_timeout(1500)

        if not yt_url:
            yt_url = _extract_yt_url()

        done_btn = page.locator("#done-button").first
        done_btn.wait_for(state="visible", timeout=15000)
        _safe_click(done_btn, "done-button", timeout_ms=15000)
        page.wait_for_timeout(6000)

        if not yt_url:
            yt_url = _extract_yt_url()
        print(f"[stage6] Studio upload completed! youtube_url={yt_url} | mode={mode}")
        browser.close()

    vid_id = yt_url.rstrip("/").split("/")[-1] if yt_url else ""
    return {
        "ok": True,
        "backend": "studio",
        "youtube_video_id": vid_id,
        "youtube_url": yt_url,
        "scheduled_for": dt_vn.strftime("%Y-%m-%d %H:%M GMT+7") if mode == "scheduled" else "",
        "publish_mode": mode,
    }


def run_stage_6(job_dir: Path, backend: str = "dry-run", mode: str = "scheduled", notify: bool = True) -> dict[str, Any]:
    script = json.loads((job_dir / "script.json").read_text(encoding="utf-8"))
    qc_path = job_dir / "qc_report.json"
    qc = json.loads(qc_path.read_text(encoding="utf-8")) if qc_path.exists() else {"overall_passed": True, "marketing_audit": {"total_score": 0}}
    if not qc.get("overall_passed"):
        raise RuntimeError(f"Job {script['job_id']} did NOT pass Stage 5 QC Gate. Refusing to publish.")

    mp4_path = job_dir / f"{script['job_id']}.mp4"
    upload_err = ""
    if backend == "api":
        try:
            res = publish_via_youtube_api(mp4_path, script, mode=mode)
        except Exception as exc:
            upload_err = str(exc)
            res = {"ok": False, "backend": "api_fallback_telegram", "error": upload_err, "youtube_video_id": "", "youtube_url": "", "publish_mode": mode}
    elif backend == "studio":
        try:
            res = publish_via_studio_storage(mp4_path, script, mode=mode)
        except Exception as exc:
            upload_err = str(exc)
            res = {"ok": False, "backend": "studio_fallback_telegram", "error": upload_err, "youtube_video_id": "", "youtube_url": "", "publish_mode": mode}
    else:
        res = {"ok": True, "backend": "dry-run", "youtube_video_id": "", "youtube_url": "", "publish_mode": mode}

    uploaded_ok = bool(res.get("ok")) and backend != "dry-run"
    upsert_video_record(
        {
            "job_id": script["job_id"],
            "youtube_video_id": res.get("youtube_video_id", ""),
            "youtube_url": res.get("youtube_url", ""),
            "publish_mode": mode,
            "scheduled_for": res.get("scheduled_for", ""),
            "status": "uploaded" if uploaded_ok else ("upload_fallback" if upload_err else "ready_dry_run"),
        }
    )
    if uploaded_ok and script.get("item_id"):
        mark_item_status(int(script["item_id"]), "uploaded")
    export_git_registries()

    if notify:
        mkt_score = qc.get("marketing_audit", {}).get("total_score", 0)
        status_icon = "✅ ĐÃ TỰ ĐỘNG ĐĂNG" if uploaded_ok else ("⚠️ CẦN ĐĂNG THỦ CÔNG (Đã đính kèm MP4)" if upload_err else "🧪 CHẾ ĐỘ DRY-RUN")
        err_line = f"\n• Ghi chú upload: {upload_err[:180]}" if upload_err else ""
        sched_line = f"\n• Lịch tự công khai: {res['scheduled_for']}" if res.get("scheduled_for") else ""
        studio_line = f"\n• YouTube Studio: {res['studio_edit_url']} (Chế độ: {res.get('actual_privacy', mode)})" if res.get("studio_edit_url") else ""
        fmt_badge = "VIDEO DÀI 16:9" if script.get("format") == "long" else "SHORTS 9:16"
        voice_short = (script.get("voice_id") or "NamMinh").replace("vi-VN-", "").replace("Neural", "")
        srt_tag = " | SRT: ✅" if res.get("srt_uploaded") else ""
        reels_cap = ""
        if script.get("format", "short") == "short":
            tags_line = " ".join(h for h in script.get("hashtags", ["#MeoMayTinh", "#AppExtensionLab"]) if h.lower() != "#shorts")
            reels_cap = (
                f"\n• 🖼️ Thumbnail Shock nằm sẵn ở đầu video (0:00–0:00.40) -> mở app YouTube kéo thanh chọn ảnh bìa về sát bên trái!"
                f"\n\n📱 Caption copy nhanh cho TikTok / FB Reels:\n"
                f"{script['video_title'].replace('#Shorts', '').replace('#shorts', '').strip()}\n"
                f"Link công cụ ở bio: https://appextensionlab.pages.dev\n{tags_line}"
            )
        msg = (
            f"🎬 {CHANNEL_NAME} [{fmt_badge}] — {status_icon}\n"
            f"• Tiêu đề: {script['video_title']}\n"
            f"• Trụ cột: {script['pillar']} | Giọng: {voice_short} | MKT/QC: {mkt_score}/100{srt_tag}\n"
            f"• Playlist: {script.get('playlist', '')}\n"
            f"• Link: {res.get('youtube_url') or mp4_path.name}{sched_line}{studio_line}{err_line}{reels_cap}"
        )
        attach = [job_dir / "qc_sheet_3x3.png"]
        if script.get("format", "short") == "short" and (job_dir / "cover_preview.png").exists():
            attach.insert(0, job_dir / "cover_preview.png")
        if (job_dir / "thumbnail_1280x720.jpg").exists():
            attach.append(job_dir / "thumbnail_1280x720.jpg")
        # Always attach clean vertical MP4 (<= 48MB) for Shorts so user can cross-post to TikTok/Reels in 10 seconds!
        if (not uploaded_ok) or (script.get("format", "short") == "short" and mp4_path.exists() and mp4_path.stat().st_size <= 46 * 1024 * 1024):
            attach.append(mp4_path)
        send_telegram_alert(msg, files=[p for p in attach if p.exists()])

    return {"stage": "06_publish_and_notify", "job_id": script["job_id"], **res}


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 6: Cloud YouTube Publisher & Telegram Telemetry")
    parser.add_argument("--job-dir", type=str, default="")
    parser.add_argument("--backend", choices=["api", "studio", "dry-run"], default="dry-run")
    parser.add_argument("--mode", choices=["scheduled", "public", "unlisted", "private"], default="scheduled")
    parser.add_argument("--no-notify", action="store_true")
    parser.add_argument("--auth-api", action="store_true", help="Run 1-time local OAuth flow to generate state/yt_oauth_token.json + Base64 for GitHub Secret")
    parser.add_argument("--export-state", action="store_true", help="Login to YouTube Studio once locally and export state/yt_studio_storage.json + Base64 for GitHub Secret")
    args = parser.parse_args()

    if args.auth_api:
        from google_auth_oauthlib.flow import InstalledAppFlow

        secrets = STATE_DIR / "client_secrets.json"
        if not secrets.exists():
            raise FileNotFoundError(f"Đặt file OAuth client_secrets.json tại {secrets} rồi chạy lại.")
        flow = InstalledAppFlow.from_client_secrets_file(
            str(secrets),
            [
                "https://www.googleapis.com/auth/youtube.upload",
                "https://www.googleapis.com/auth/youtube",
                "https://www.googleapis.com/auth/youtube.force-ssl",
            ],
        )
        creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
        tok_out = STATE_DIR / "yt_oauth_token.json"
        tok_out.write_text(creds.to_json(), encoding="utf-8")
        b64 = base64.b64encode(tok_out.read_bytes()).decode("ascii")
        print(f"\nSaved: {tok_out}\nGitHub Secret YT_OAUTH_TOKEN_B64 length={len(b64)} (copy từ {tok_out.with_suffix('.b64')})")
        tok_out.with_suffix(".b64").write_text(b64, encoding="utf-8")
        return

    if args.export_state:
        from playwright.sync_api import sync_playwright

        out = STATE_DIR / "yt_studio_storage.json"
        exe = resolve_chrome_executable()
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(STATE_DIR / "_export_tmp_profile"),
                executable_path=exe,
                headless=False,
                ignore_default_args=["--enable-automation"],
                args=["--disable-blink-features=AutomationControlled", "--start-maximized"],
                no_viewport=True,
            )
            pg = ctx.new_page()
            pg.goto(STUDIO_CHANNEL_URL, wait_until="domcontentloaded")
            print("Đăng nhập YouTube Studio trong cửa sổ Chrome vừa mở...")
            pg.wait_for_url(lambda u: u.startswith("https://studio.youtube.com"), timeout=300000)
            pg.wait_for_timeout(4000)
            ctx.storage_state(path=str(out))
            ctx.close()
        b64 = base64.b64encode(out.read_bytes()).decode("ascii")
        out.with_suffix(".b64").write_text(b64, encoding="utf-8")
        print(f"Đã xuất phiên Studio tại {out} và bản Base64 tại {out.with_suffix('.b64')} để dán vào GitHub Secret YT_STUDIO_STORAGE_B64!")
        return

    if not args.job_dir:
        parser.error("--job-dir is required")
    res = run_stage_6(Path(args.job_dir), backend=args.backend, mode=args.mode, notify=not args.no_notify)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
