# Chiến Lược Nội Dung Nhiều Năm, Giải Mã Kênh Đối Thủ & Động Cơ Quảng Bá App Riêng

## 1. Giải Mã 8 Kênh Đối Thủ Tham Khảo (Đã Tích Hợp Radar RSS Tự Động Trong Stage 1)

Hệ thống [01_scrape_ideas.py](../pipeline/01_scrape_ideas.py) tự động quét nguồn RSS công khai (`youtube.com/feeds/videos.xml`) của **8 kênh lớn** lưu tại [competitor_channels.json](../state/competitor_channels.json) để bắt nhịp xu hướng app/extension/mẹo PC mới nhất (chỉ lấy ý tưởng xu hướng, viết mới 100% tiếng Việt):

| Kênh tham khảo | Thị trường | Thế mạnh hút view | Công thức học hỏi áp dụng cho `App & Extension Lab` |
| :--- | :---: | :--- | :--- |
| **Matty McTech (SetupSpawn)** | Global | *"Websites that feel illegal to know"*, Chrome Extensions, mẹo PC siêu nhanh `25–35s` | Mở đầu chặn trực diện + kho **Series Hidden Websites** (Photopea, TinyWow, PairDrop, Wormhole...) — tỷ lệ lưu video cực cao. |
| **ThioJoe** | Global | Tính năng ẩn Windows, bảo mật, công cụ mã nguồn mở sâu | Series **Mẹo hệ thống Windows** (`God Mode`, `Windows Sandbox`, `sfc /scannow`, `winget`) thu hút tệp kỹ thuật & IT. |
| **Brett In Tech** | Global | Top phần mềm PC miễn phí, tiện ích trình duyệt | Chuỗi tổng hợp **Top 3 / Top 5 theo ngữ cảnh** (mua laptop mới, sinh viên, máy RAM 8GB). |
| **Kevin Stratvert** | Global | Thủ thuật Microsoft Office (Excel, Word, PowerPoint), Windows & AI | Chèn thêm mảng **mẹo Excel/Word/PowerPoint thực chiến** (dân văn phòng VN cực mê, tỷ lệ share cao). |
| **Howfinity** | Global | Tutorial AI & app mới cực gọn không dài dòng | Nhịp cắt gãy gọn, chỉ tập trung 1–2 tính năng ăn tiền nhất mỗi Short. |
| **Setapp** | Global | Ứng dụng năng suất tối giản trên macOS | Phong cách hình ảnh **Minimal Clean Pro** + thêm nhóm mẹo & app miễn phí cho MacBook (`Raycast`, `Rectangle`, `Shottr`). |
| **Vật Vờ Studio** | Việt Nam | Xu hướng công nghệ đại chúng, app & extension team sử dụng | Góc tiếp cận gần gũi người dùng Việt (`LocalSend vs Zalo`, `BeeCost`, `Immersive Translate`). |
| **Duy Luân Dễ Thương** | Việt Nam | Công cụ AI, tự động hóa công việc, mẹo PC/Mac thực tế | Lồng ghép công cụ AI ứng dụng thật (`NotebookLM`, `Napkin AI`, `Perplexity`, `n8n`). |

---

## 2. Kho Ý Tưởng Dùng Cho Nhiều Năm (`state/master_idea_bank.csv` + Bơm Tự Động)

- **Kho nền đã nạp sẵn (360+ chủ đề thực chiến, 0 trùng lặp):** Xuất đầy đủ ra bảng Excel tiếng Việt [master_idea_bank.csv](../state/master_idea_bank.csv) và nạp đồng bộ vào [content_hub.db](../state/content_hub.db), chia thành **6 Series bền vững**:
  1. **Chrome & Browser Extensions (100+ tiện ích thật)**
  2. **Free & Open-Source Desktop Apps Windows/Mac (100+ phần mềm thật)**
  3. **Hidden Websites "Feel Illegal to Know" (50+ trang web miễn phí cực đỉnh)**
  4. **AI Tools & Automation Workflows (45+ công cụ AI thực chiến)**
  5. **PC Tech Tips, Shortcuts, Terminal, Chrome/Edge & Office Hacks (105+ mẹo)**
  6. **VS / So Sánh & Top 3 Combo (30+ chủ đề CTR cao — dùng tốt cho cả Shorts lẫn Video dài Top 5!)**
- **Tuổi thọ nội dung thực tế (3–5+ năm không cạn, không trùng):**
  - Kho nền sẵn có + Product Hunt + GitHub Trending + Show HN + 8 kênh RSS đối thủ ≈ **420+ chủ đề ngay ngày đầu** (~7 tháng liên tục 2 Shorts/ngày).
  - Hàng tuần (`weekly_long.yml`), nếu bất kỳ trụ cột nào tụt dưới `12` ý tưởng mới, **Gemini Perpetual Auto-Refill** tự bơm thêm ý tưởng mới (truyền kèm danh sách toàn bộ tiêu đề lịch sử và lọc qua **3 lớp chống trùng lặp**) → duy trì **730+ Shorts/năm × nhiều năm** hoàn toàn tự động.

---

## 3. Chiến Lược Đẩy Mạnh App / Extension Của Riêng Bạn (`promo_multiplier.py`)

Thay vì mỗi app của bạn chỉ làm được 1 video rồi hết, module [promo_multiplier.py](../pipeline/promo_multiplier.py) biến **MỖI 1 APP/EXTENSION** bạn khai báo trong [my_apps.json](../state/my_apps.json) thành **15 GÓC QUAY VIRAL KHÁC NHAU**:

1. **Đánh thẳng nỗi đau (`pain_point`)**
2. **So sánh Trước / Sau (`before_after`)**
3. **Soi Tính năng ăn tiền #1 (`feature_1`)**
4. **Tính năng ẩn ít ai biết #2 (`feature_2`)**
5. **Độ nhẹ máy / Miễn phí #3 (`feature_3`)**
6. **Thử thách bấm giờ 10 giây (`speed_challenge`)**
7. **Hướng dẫn cài & bật trong 20 giây (`quick_setup`)**
8. **Góc dùng cho Dân văn phòng (`usecase_office`)**
9. **Góc dùng cho Sinh viên / Tự học (`usecase_student`)**
10. **Góc dùng cho Creator / Marketer (`usecase_creator`)**
11. **Thay thế phần mềm trả phí đắt đỏ (`free_alternative`)**
12. **Combo phím tắt PC + App của bạn (`combo_workflow`)**
13. **90% người dùng PC đang làm sai (`common_mistake`)**
14. **Review thẳng thắn / Giải đáp FAQ (`faq_review`)**
15. **1 công cụ cài đầu tiên khi mua máy mới (`must_have_spotlight`)**

### Quy tắc điều phối thông minh (Smart 35% Promo Pacing — đã lập trình sẵn trong `dedup_store.py`):
- **Tỷ lệ vàng:** Khoảng **33–35% video trên kênh** (~4–5 Shorts/tuần) sẽ giới thiệu App/Extension của riêng bạn, xen kẽ tự nhiên với **9–10 Shorts giá trị công nghệ chung** kéo đề xuất mạnh.
- **Chống spam cùng 1 app:** Hệ thống tự động khóa khoảng nghỉ tối thiểu **3 video** giữa 2 lần nhắc cùng 1 `app_id`, tránh gây phản cảm cho người đăng ký.
- **Ví dụ:** Chỉ cần bạn nhập **5 App/Extension của mình** vào `state/my_apps.json` → hệ thống lập tức đẻ ra **75 video Shorts quảng bá độc bản** trải đều suốt **4 tháng** (cứ ra thêm tính năng mới hoặc app mới là lại tự cộng thêm 15 video!).
