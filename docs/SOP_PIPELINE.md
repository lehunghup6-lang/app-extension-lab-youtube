# Bộ Quy Chuẩn Thao Tác & Công Cụ Tự Động Hóa (`SOP_PIPELINE`) — App & Extension Lab

## 1. Kiến Trúc Kho Lưu Trữ Chung & 6 Công Đoạn Tách Biệt

Mọi script đều đọc/ghi vào **1 kho trạng thái dùng chung (`state/`)** và thư mục công việc theo từng video (`jobs/<job_id>/`). Khi chạy trên **GitHub Actions**, bước cuối cùng sẽ tự động `git commit && git push` thư mục `state/` (với `[skip ci]`) giúp hệ thống nhớ vĩnh viễn lịch sử hàng nghìn video mà **không cần bật máy tính cá nhân**.

| Công đoạn | Script độc lập | Đầu vào | Đầu ra chuẩn | Tiêu chuẩn bắt buộc |
| :--- | :--- | :--- | :--- | :--- |
| **Stage 1: Cào dữ liệu & Bơm ý tưởng** | `python -m pipeline.01_scrape_ideas` | Product Hunt, GitHub Trending, Show HN, `state/priority_promos.json` | `state/content_hub.db`, `state/registry_items.json` | Qua **3 lớp chống trùng lặp** (Exact Slug/URL → Core Entity Fingerprint → Fuzzy `>= 0.78`). Tự bơm ý tưởng bằng AI khi bất kỳ trụ cột nào `< 8` mục mới. |
| **Stage 2: Chiến lược MKT & Kịch bản AI** | `python -m pipeline.02_plan_and_script --slot 1` | Kho `state/` | `jobs/<id>/script.json`, `caption.txt` | Xoay vòng **7 khung Hook Viral** (cấm lặp 4 video gần nhất), tạo 2 tiêu đề A/B, có **Comment Bait**, có **Pinned Comment**, tuyệt đối **KHÔNG chèn email cá nhân**. |
| **Stage 3: Chụp UI thật & Âm thanh Master** | `python -m pipeline.03_produce_assets --job-dir jobs/<id>` | `script.json` | `visuals/*.png`, `audio/master_mix.wav`, `media_manifest.json` | Chụp web khổ gọn `860×780 @ 2x retina` (chữ to rõ trên điện thoại) + trộn xen kẽ Spotlight Card. Giọng `vi-VN-NamMinhNeural` + NumPy trim `-53dB` + 6 lớp SFX chuẩn `-14 LUFS`. |
| **Stage 4: Render Video & Bìa** | `python -m pipeline.04_render_video --job-dir jobs/<id>` | `script.json` + `media_manifest.json` | `<id>.mp4`, `cover_preview.png` | `1080×1920`, `30fps CFR`, `h264/yuv420p`, `+faststart`, font `Be Vietnam Pro` đóng gói sẵn (Windows = Ubuntu 100%), **Phụ đề Karaoke cân bằng 0 từ mồ côi**. |
| **Stage 5: Kiểm định Kỹ thuật + MKT 100 điểm** | `python -m pipeline.05_qc_and_mkt_audit --job-dir jobs/<id>` | `<id>.mp4`, `script.json` | `qc_report.json`, `qc_sheet_3x3.png` | Bắt buộc đạt **Tech QC = PASS** (`-18.5..-11 LUFS`, `CFR 30fps`) **VÀ** **MKT Score >= 75/100**. Video fail bị chặn cứng, không cho qua Stage 6. |
| **Stage 6: Đăng tải & Báo cáo Telegram** | `python -m pipeline.06_publish_and_notify --job-dir jobs/<id> --backend api` | `qc_report.json` (`PASS`) | Link YouTube + cập nhật `state/registry_videos.json` | Hỗ trợ 3 backend: `api` (YouTube Data API v3 trên GitHub Actions), `studio` (Playwright storage_state), `dry-run` (gửi MP4 & QC về Telegram). |

---

## 2. Thang Điểm Đánh Giá Marketing & Phát Triển Kênh (100 Điểm — Stage 5)

| Tiêu chí | Điểm tối đa | Điều kiện đạt điểm tuyệt đối |
| :--- | :---: | :--- |
| **1. Sức mạnh Hook & Bìa 0.4s** | 25 | Cảnh mở đầu `<= 6s`, cấm lời chào *"Xin chào"*, dùng 1 trong 7 khung Hook xoay vòng, Cover Headline 2–5 từ mạnh. |
| **2. Nhịp độ & Chống nhàm mắt** | 20 | Thời lượng vàng `24–48s`, tốc độ đọc `145–265 từ/phút`, tối thiểu `>= 3` hình ảnh/thẻ khác nhau (không tĩnh slide). |
| **3. Độ sạch nội dung & Quyền riêng tư** | 15 | Không còn ngoặc giữ chỗ `[Tên App]`, **tuyệt đối không lộ email cá nhân** trong mô tả, đủ 5 phân cảnh. |
| **4. Tương tác & Phễu chuyển đổi** | 20 | Có câu hỏi kích bình luận (**Comment Bait**) ở câu kết / bình luận ghim, có CTA Lưu/Đăng ký, có link chính thức hoặc phím tắt cụ thể. |
| **5. Đóng gói SEO & Thuật toán** | 20 | Tiêu đề `25–72 ký tự` kèm `#Shorts`, `>= 8` thẻ SEO, có `#AppExtensionLab`, gán đúng 1 trong 4 Playlist trụ cột. |

---

## 3. Hướng Dẫn Chạy 24/7 Trên GitHub Actions (Không Cần Bật Máy)

1. **Repo Public trên GitHub (`app-extension-lab-youtube`)** — Repo công khai nhận **KHÔNG GIỚI HẠN số phút chạy GitHub Actions miễn phí** (0đ/tháng mãi mãi). Mọi khóa/token nhạy cảm đều nằm trong GitHub Secrets mã hóa và bị chặn tuyệt đối bởi `.gitignore`.
   - Kích hoạt đúng giây chính xác bằng **cron-job.org** gọi GitHub REST API `workflow_dispatch` (khắc phục hoàn toàn lỗi trễ 15–60 phút và tự tạm dừng sau 60 ngày của GitHub Cron mặc định).
2. **Nạp tối đa 4 Secrets trong `Settings → Secrets and variables → Actions`:**
   - `GEMINI_API_KEYS`: Dán 2–3 Gemini API key Free Tier cách nhau bằng dấu phẩy `,` (hệ thống tự xoay vòng).
   - `YT_OAUTH_TOKEN_B64` *(cho `--backend api`)*: Chạy 1 lần trên máy `python -m pipeline.06_publish_and_notify --auth-api` rồi dán nội dung file `.b64` vào Secret.
   - *(Hoặc)* `YT_STUDIO_STORAGE_B64` *(cho `--backend studio`)*: Chạy 1 lần trên máy `python -m pipeline.06_publish_and_notify --export-state` rồi dán file `.b64`.
   - `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID`: Để nhận báo cáo + bảng QC hằng ngày qua Telegram Bot.
3. **Lịch tự động chạy ngầm trên đám mây:**
   - **07:00 sáng mỗi ngày (`daily_shorts.yml`):** Tự cào → tạo 2 Shorts (11:30 & 19:30) → kiểm định QC/MKT → Upload & hẹn giờ → commit `state/` chống trùng lặp → gửi báo cáo Telegram.
   - **09:00 sáng Chủ Nhật (`weekly_long.yml`):** Tự quét & bơm bổ sung kho ý tưởng đảm bảo mỗi trụ cột luôn sẵn `>= 12` chủ đề mới.
4. **Cách ưu tiên quảng bá App/Extension của riêng bạn bất cứ lúc nào:**
   - Sửa trực tiếp file `state/priority_promos.json` ngay trên giao diện web GitHub (bật `"enabled": true`, điền tên, link tải, lợi ích chính) → Commit là 07:00 sáng hôm sau hệ thống tự ưu tiên làm video quảng bá ngay!

---

## 4. Checklist Kiểm Tra Hàng Tuần Cho Chủ Kênh (5 Phút Mỗi Chủ Nhật)
1. Mở YouTube Studio → **Số liệu phân tích → Nội dung → Shorts**: xem chỉ số **Đã xem so với Đã lướt qua (Viewed vs Swiped away)** — mục tiêu `>= 65%` (nếu dưới `55%`, ưu tiên dùng nhiều hơn khung Hook *Con số gây sốc* & *Đừng làm cách cũ*).
2. Xem top 3 Short có lượt xem cao nhất tuần → ghi chú trụ cột nào đang hút view nhất để tăng tỷ trọng.
3. Dán sẵn **Bình luận ghim** từ `jobs/<id>/caption.txt` (nếu muốn tăng thêm 20–30% tương tác thảo luận).
