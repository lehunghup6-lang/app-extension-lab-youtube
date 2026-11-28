# App & Extension Lab — YouTube Channel Setup & Operations Kit

## 1. Thông tin kênh đã cấu hình (Live trên YouTube Studio)
- **Tên kênh:** `App & Extension Lab`
- **Handle (URL tùy chỉnh):** `https://www.youtube.com/@AppExtensionLab`
- **Channel ID:** `UCd0X8v7CIn812Tzb04xijkA`
- **Ngôn ngữ & Thị trường:** Tiếng Việt (`Việt Nam`) + đã thêm bản dịch Tiếng Anh (`App & Extension Lab`) cho phần Giới thiệu kênh.
- **Email liên hệ công khai:** Để trống theo yêu cầu bảo mật cá nhân.
- **Đối tượng người xem:** Không dành cho trẻ em (chuẩn COPPA).
- **Video cũ:** `Avengers: Endgame - Full Film Conversations` (2021) đã chuyển sang **Riêng tư (Private)** để làm sạch kênh mà vẫn giữ lịch sử hoạt động.
- **Kiểm duyệt cộng đồng:** Đã bật **Giữ lại các bình luận có chứa hashtag và URL để xem xét** (chặn link spam/lừa đảo dưới video phần mềm).

---

## 2. Bộ nhận diện thương hiệu (Minimal Clean Pro)
Toàn bộ file thiết kế chuẩn thông số YouTube đã xuất sẵn tại thư mục `assets/`:

| Hạng mục | File | Kích thước chuẩn | Vị trí tải lên trong YouTube Studio |
| :--- | :--- | :--- | :--- |
| **Ảnh biểu ngữ (Banner)** | `assets/banner_2560x1440.png` | `2560 × 1440 px` (Safe Area `1546 × 423 px`) | Tuỳ chỉnh → Hồ sơ → **Hình ảnh biểu ngữ** → Tải lên |
| **Ảnh đại diện (Avatar)** | `assets/avatar_800x800.png` | `800 × 800 px` (PNG sắc nét) | Tuỳ chỉnh → Hồ sơ → **Ảnh** → Thay đổi |
| **Hình mờ video (Watermark)** | `assets/watermark_150x150.png` | `150 × 150 px` (PNG nền trong suốt) | Tuỳ chỉnh → Hồ sơ → **Hình mờ cho video** → Tải lên → Chọn **Toàn bộ video** |

> Sau khi tải xong 3 ảnh trên, bấm nút **Xuất bản (Publish)** ở góc trên bên phải để áp dụng ngay.

---

## 3. Việc quan trọng cần làm tiếp (Mở khóa gắn link bấm được)
1. **Xác minh Tính năng nâng cao (Advanced Features):**
   - Vào **Cài đặt → Kênh → Điều kiện sử dụng tính năng → 3. Các tính năng nâng cao**.
   - Hiện kênh đang ở trạng thái **Đủ điều kiện**. Bạn cần xác minh nhanh bằng **Video khuôn mặt** hoặc **Giấy tờ tùy thân (CCCD/Hộ chiếu)** (thường duyệt trong 24 giờ).
   - **Lý do bắt buộc:** Chỉ khi bật *Tính năng nâng cao*, các **đường liên kết tải App / Extension / Affiliate trong phần mô tả video** mới **bấm trực tiếp (clickable)** được!
2. **Gắn Đường liên kết (External Links) khi có:**
   - Vào **Tuỳ chỉnh → Hồ sơ → Đường liên kết → Thêm đường liên kết** để gắn Website, Chrome Web Store, GitHub, Facebook, Telegram hoặc Link-in-bio của bạn.

---

## 4. Cấu hình Chế độ mặc định khi tải video lên (Upload Defaults)
Đã cài sẵn tự động cho mọi video mới tải lên:
- **Chế độ hiển thị mặc định:** `Không công khai` (*Unlisted* — giúp bạn kiểm tra kỹ Thumbnail, Link tải, Phân cảnh, Màn hình kết thúc trước khi chuyển sang Công khai).
- **Danh mục:** `Khoa học và công nghệ`
- **Ngôn ngữ video & Tiêu đề/Mô tả:** `Tiếng Việt`
- **Phân cảnh tự động:** Bật
- **Từ khóa kênh (19 từ khóa) & Thẻ mặc định (14 thẻ):** Phủ đều các nhóm từ khóa *app hay, phần mềm máy tính, chrome extension, tiện ích trình duyệt, thủ thuật máy tính, mẹo windows, công cụ AI, tối ưu PC*.
- **Mẫu mô tả (Description Template):** Đã gắn sẵn khung Link tải chính thức, Timestamps (`00:00`), Danh sách phát, CTA bình luận/Subscribe, Email hợp tác và Hashtags.

---

## 5. 4 Danh sách phát (Playlists) trụ cột đã tạo
1. **Chrome Extension & Tiện Ích Trình Duyệt**
2. **Phần Mềm & App Máy Tính Đáng Dùng**
3. **Mẹo Kỹ Thuật & Thủ Thuật Máy Tính**
4. **Công Cụ AI & Tự Động Hóa Công Việc**

---

## 6. Công thức Tiêu đề & Lưu ý chính sách khi quảng bá App / Extension
- **Công thức Tiêu đề Video dài (16:9):**
  - `[Con số] Chrome Extension CỰC ĐỈNH giúp bạn [Lợi ích cụ thể] (Miễn phí)`
  - `Đừng làm [Việc tốn thời gian] thủ công nữa! Dùng ngay App [Tên App] này`
  - `Review [Tên Phần Mềm]: Có đáng cài trên Windows/Mac không? (Hướng dẫn chi tiết)`
- **Công thức Shorts (9:16, 30–55 giây):**
  - 3 giây đầu: Nêu thẳng nỗi đau trên PC/trình duyệt + kết quả trước/sau.
  - 25–40 giây giữa: Demo trực tiếp thao tác màn hình phóng to (zoom 150–200%).
  - 5 giây cuối: CTA *"Tên app/extension mình để ở mô tả & bình luận ghim nhé!"*
- **Lưu ý chính sách YouTube:**
  - Nếu video có nhận tài trợ/quảng cáo trả phí từ nhà phát triển App/Extension, hãy tick mục **"Video của tôi có chứa nội dung quảng cáo được trả tiền"** trong phần cài đặt mở rộng của video để tuân thủ chính sách YouTube.
  - Không chia sẻ phần mềm crack/bẻ khóa/vi phạm bản quyền (dễ bị gậy cộng đồng & khóa kênh). Luôn dẫn link trang chủ, Chrome Web Store, Microsoft Store, App Store hoặc GitHub chính thức.
