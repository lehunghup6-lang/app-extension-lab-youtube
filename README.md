# App & Extension Lab — Cloud-Native YouTube Automation Pipeline

Hệ thống tự động hóa toàn phần xây dựng kênh YouTube **`App & Extension Lab`** (`@AppExtensionLab`), thiết kế theo kiến trúc **6 công đoạn tách biệt (`pipeline/01..06`)** dùng chung kho lưu trữ chống trùng lặp (`state/`), chạy **24/7 trên GitHub Actions** mà không cần bật máy tính cá nhân.

## Cấu trúc kho lưu trữ

```text
├── .github/workflows/
│   ├── daily_shorts.yml          # Tự chạy 07:00 hằng ngày (tạo 2 Shorts + QC/MKT + Upload + sync state/)
│   └── weekly_long.yml           # Tự chạy Chủ Nhật 09:00 (bơm bổ sung ý tưởng dài hạn)
├── assets/
│   ├── avatar_800x800.png        # Nhận diện Minimal Clean Pro
│   ├── banner_2560x1440.png
│   ├── watermark_150x150.png
│   └── fonts/                    # Font Be Vietnam Pro & JetBrains Mono (Windows = Ubuntu 100%)
├── docs/
│   └── SOP_PIPELINE.md           # Bộ quy chuẩn thao tác, thang điểm MKT 100đ & hướng dẫn deploy
├── pipeline/
│   ├── common.py                 # Cấu hình đa nền tảng & 7 khung Hook Viral
│   ├── dedup_store.py            # Kho chung SQLite + JSON chống trùng lặp 3 lớp
│   ├── 01_scrape_ideas.py        # Stage 1: Cào Product Hunt, GitHub, Show HN, Promos + AI Refill
│   ├── 02_plan_and_script.py     # Stage 2: Chọn chủ đề, xoay Hook, viết kịch bản SHOTBOOK & SEO
│   ├── 03_produce_assets.py      # Stage 3: Playwright chụp UI retina 2x + edge-tts + 6 lớp SFX (-14 LUFS)
│   ├── 04_render_video.py        # Stage 4: Render 1080x1920 CFR 30fps + Karaoke cân bằng 0 từ mồ côi
│   ├── 05_qc_and_mkt_audit.py    # Stage 5: Cổng kiểm định Kỹ thuật + Marketing 100 điểm + 3x3 Sheet
│   ├── 06_publish_and_notify.py  # Stage 6: Upload YouTube (API v3 / Studio) + Báo cáo Telegram
│   └── run_pipeline.py           # Bộ điều phối chạy liền mạch 01 -> 06
└── state/
    ├── priority_promos.json      # Hàng đợi ưu tiên quảng bá App / Extension của riêng bạn
    ├── content_hub.db            # SQLite kho lưu trữ lịch sử & hàng đợi
    ├── registry_items.json       # Lịch sử chủ đề (Git-diffable)
    └── registry_videos.json      # Lịch sử video đã sản xuất & xuất bản
```

## Chạy nhanh từng công đoạn độc lập

```bash
# Stage 1: Cào dữ liệu & tự bơm ý tưởng chống trùng lặp
python -m pipeline.01_scrape_ideas

# Stage 2: Lên kịch bản & SEO (slot 1 = 11:30, slot 2 = 19:30)
python -m pipeline.02_plan_and_script --slot 1

# Stage 3: Chụp UI thật + tạo giọng đọc & 6 lớp SFX (-14 LUFS)
python -m pipeline.03_produce_assets --job-dir jobs/<job_id>

# Stage 4: Render video 1080x1920 chuẩn Minimal Clean Pro
python -m pipeline.04_render_video --job-dir jobs/<job_id>

# Stage 5: Kiểm định Kỹ thuật + Chấm điểm Marketing 100 điểm
python -m pipeline.05_qc_and_mkt_audit --job-dir jobs/<job_id>

# Stage 6: Đăng tải & thông báo Telegram
python -m pipeline.06_publish_and_notify --job-dir jobs/<job_id> --backend api --mode scheduled
```

Xem hướng dẫn chi tiết cài Secrets và bật chạy 24/7 không cần bật máy tại [docs/SOP_PIPELINE.md](docs/SOP_PIPELINE.md).
