# Kịch bản Thuyết trình Bảo vệ Khóa luận Tốt nghiệp (PowerPoint Blueprint)

- **Đối tượng**: Hội đồng Chấm Khóa luận Tốt nghiệp ngành Khoa học Máy tính (Computer Science)
- **Cấu trúc**: **17 Slides chính** (~18–20 phút trình bày) + **5 Slides Phụ lục** (A1–A5 cho phần Demo / Hỏi – Đáp)
- **Ngôn ngữ**: Tiếng Việt (giữ nguyên tên định danh kỹ thuật, thuật toán, tập dữ liệu và tệp mã nguồn để bảo đảm tính truy xuất)

> [!TIP]
> **Nguyên tắc thiết kế Slide từ Blueprint này**: Slides 1–8 giữ cố định theo bộ slide đã dựng; từ Slide 9 trở đi mỗi slide chỉ giữ **1 thông điệp kỹ thuật trọng tâm** + **sơ đồ/bảng/biểu đồ** + **1 dòng ghi chú giới hạn phương pháp luận**. Đường dẫn tệp mã nguồn và tên hàm đặt ở **Speaker Notes** hoặc **Phụ lục**.

---

## Phân bổ Thời gian & Bản đồ Cấu trúc (17 Slides Chính — ~18–20 Phút)

| Nhóm mục lục (Slide 2) | Slide(s) | Nội dung | Thời lượng |
| --- | :---: | --- | :---: |
| **Mở đầu** | **1–2** | Trang bìa & Nội dung trình bày (5 phần) | ~1.0 phút |
| **1. Vấn đề & động lực** | **3** | Hạn chế quản lý đặt lịch truyền thống & động lực | ~1.0 phút |
| **2. Tổng quan hệ thống** | **4–5** | Kiến trúc tổng quan & Sơ đồ giao tiếp 3 dịch vụ | ~2.0 phút |
| **2. Tổng quan hệ thống** | **6** | Công nghệ sử dụng (Frontend, Backend, AI, Dữ liệu, Kiểm thử) | ~1.0 phút |
| **2. Tổng quan hệ thống** | **7–8** | Thiết kế 19 bảng dữ liệu, 5 ràng buộc nghiệp vụ & Sơ đồ ERD | ~2.0 phút |
| **2. Tổng quan (API)** | **9** | Cơ chế API Lập lịch Đa tài nguyên & Kiểm soát Đồng thời | ~1.5 phút |
| **3. Trợ lý AI hội thoại** | **10** | Kiến trúc Hội thoại Lai & Cổng Xác nhận An toàn (`PendingAction`) | ~1.5 phút |
| **3. Trợ lý AI hội thoại** | **11** | Kiến trúc RAG Lai & Cổng Kiểm chứng Bằng chứng (`pgvector` + BM25) | ~1.5 phút |
| **3. Trợ lý AI hội thoại** | **12–13** | Thực nghiệm AI: NLU (`nlu_holdout_v4`) & RAG Ablation (`rag_final_holdout_v1`) | ~3.0 phút |
| **4. Triển khai & Kiểm thử** | **14** | Thực nghiệm E2E (40/40), Redis+Flask thật & Đồng thời SQLite (400 req) | ~1.5 phút |
| **4. Triển khai & Kiểm thử** | **15** | Bảo mật Thanh toán VietQR & SePay Test Mode (HMAC-SHA256) | ~1.0 phút |
| **4. Triển khai & Kiểm thử** | **16** | Kết quả Kiểm thử Toàn hệ thống (`Pytest` & `Jest`) | ~1.0 phút |
| **5. Đánh giá & Phát triển** | **17** | Đánh giá Đóng góp, Giới hạn & Hướng Phát triển | ~1.0 phút |

---

## PHẦN NỘI DUNG CHÍNH (17 SLIDES)

### Slide 1: Trang Bìa *(Cố định theo bản đã làm)*
- **Nội dung trên Slide**:
  - **Tên đề tài**: Hệ thống đặt lịch Massage thông minh tích hợp trí tuệ nhân tạo hội thoại.
  - Tên sinh viên thực hiện.
  - Giảng viên hướng dẫn.
  - Ngành Khoa học máy tính.
- **Khi thuyết trình**: Giới thiệu tên đề tài, nhóm thực hiện và mục tiêu tổng quát. Không cần giải thích kỹ thuật ở slide này.

### Slide 2: Nội dung Trình bày *(Cố định theo bản đã làm)*
- **Nội dung trên Slide** (5 mục lục):
  1. Vấn đề và động lực.
  2. Tổng quan hệ thống: kiến trúc, công nghệ, dữ liệu, API.
  3. Trợ lý AI hội thoại.
  4. Tiến độ triển khai và kết quả kiểm thử thực tế.
  5. Đánh giá và hướng phát triển.
- **Khi thuyết trình**: Nói ngắn gọn về trình tự trình bày, đặc biệt nhấn mạnh hai trọng tâm: **hệ thống đặt lịch** và **trợ lý AI hội thoại**.

### Slide 3: Vấn đề và Động lực *(Cố định theo bản đã làm)*
- **Nội dung trên Slide** — Hạn chế của phương pháp quản lý đặt lịch truyền thống:
  - Đặt lịch qua điện thoại hoặc sổ sách dễ gây trùng lịch.
  - Khó theo dõi thời gian trống và chuyên môn của nhân viên.
  - Dữ liệu khách hàng phân tán giữa các chi nhánh.
  - Khó quản lý khách hàng không đến theo lịch (no-show).
  - Không có khả năng tư vấn tự động ngoài giờ hành chính.
- **Thông điệp chính**: Hệ thống cần giải quyết đồng thời bài toán **quản lý đặt lịch đa chi nhánh** và **hỗ trợ khách hàng thông qua AI hội thoại**.

### Slide 4: Kiến trúc Hệ thống Tổng quan *(Cố định theo bản đã làm)*
- **Nội dung trên Slide** — Ba thành phần chính:
  - **Frontend**: Next.js, React — cung cấp giao diện khách hàng, quản trị và nhân viên.
  - **API nghiệp vụ**: Flask, SQLAlchemy — xử lý đặt lịch, quản lý dữ liệu và các quy tắc nghiệp vụ.
  - **Chatbot AI**: FastAPI, GPT-4o — tiếp nhận yêu cầu hội thoại và gọi API nghiệp vụ để hỗ trợ người dùng.
- **Thông điệp chính**: **Chatbot không thay thế backend.** Backend vẫn là nơi chịu trách nhiệm xử lý và xác thực nghiệp vụ đặt lịch.
- **Speaker Notes**: Nhấn mạnh thêm cho Hội đồng: `GPT-4o` đóng vai trò tùy chọn sinh/diễn đạt ngôn ngữ khi có API key; toàn bộ bộ phân loại NLU (`TF-IDF + LinearSVC`) và RAG (`all-MiniLM-L6-v2 + BM25 + Evidence Gate`) chạy tất định cục bộ để đo lường thực nghiệm độc lập.

### Slide 5: Sơ đồ Kiến trúc Tổng thể Ba Dịch vụ *(Cố định theo bản đã làm)*
- **Nội dung trên Slide** (Sơ đồ trực quan giải thích giao tiếp giữa 3 dịch vụ):
  1. Người dùng tương tác với hệ thống thông qua Frontend.
  2. Frontend gửi yêu cầu đến API nghiệp vụ (hoặc tới Chatbot qua `/chat`).
  3. Chatbot tiếp nhận hội thoại và gọi các API nghiệp vụ cần thiết.
  4. API nghiệp vụ kiểm tra điều kiện và xử lý dữ liệu.
  5. Kết quả được trả về cho giao diện người dùng.
- **Lưu ý trình bày**: Slide 4 trả lời câu hỏi *hệ thống gồm những thành phần nào*; Slide 5 giải thích *chúng giao tiếp với nhau như thế nào*.

### Slide 6: Công nghệ Sử dụng *(Cố định theo bản đã làm)*
- **Nội dung trên Slide**:

| Nhóm | Công nghệ |
| --- | --- |
| **Frontend** | Next.js, React, Tailwind CSS |
| **Backend** | Flask, SQLAlchemy, Alembic |
| **Chatbot** | FastAPI, OpenAI GPT-4o, Pydantic |
| **Dữ liệu** | SQLite, PostgreSQL + pgvector |
| **Session và OTP** | Redis |
| **Kiểm thử** | Pytest, Jest, Playwright |

- **Khi thuyết trình**: Không đọc liệt kê toàn bộ tên công nghệ; tập trung giải thích vai trò: **SQLite** dùng cho dữ liệu đặt lịch trong môi trường hiện tại, **PostgreSQL + `pgvector`** phục vụ kho tri thức RAG, còn **Redis** quản lý session hội thoại và OTP.
- **Speaker Notes**: Nếu Hội đồng hỏi về `Playwright` và `GPT-4o`: Playwright phục vụ kiểm thử giao diện trình duyệt, còn toàn bộ số liệu định lượng báo cáo ở Slides 13–16 được đo bằng `Pytest` và `Jest`; toàn bộ benchmark NLU/RAG chạy offline không phụ thuộc API `GPT-4o`.

### Slide 7: Thiết kế Dữ liệu và Ràng buộc Nghiệp vụ *(Cố định theo bản đã làm)*
- **Nội dung trên Slide** — 19 bảng dữ liệu chia thành 4 nhóm:
  1. **Danh mục và nhân sự**: Chi nhánh, giường, dịch vụ, nhân viên, chuyên môn và ca làm.
  2. **Khách hàng và đặt lịch**: Khách hàng, danh sách hạn chế, lịch đặt và chi tiết lịch.
  3. **Thanh toán và hội viên**: Thanh toán, điểm thưởng, gói hội viên và giữ lịch.
  4. **Điều phối và tài khoản**: Điều chuyển nhân viên và tài khoản người dùng.
- **5 ràng buộc nghiệp vụ quan trọng**:
  - Nhân viên phải có chuyên môn phù hợp.
  - Nhân viên phải đang trong ca làm việc.
  - Không được phân bổ nhân viên hoặc giường đã có lịch.
  - Khách hàng vi phạm chính sách hủy trễ có thể bị đưa vào NG List.
  - Điểm thưởng được sử dụng theo FIFO.
- **Thông điệp chính**: Đây không đơn thuần là hệ thống CRUD — dữ liệu và nghiệp vụ có nhiều ràng buộc liên hoàn cần được kiểm soát chặt chẽ.

### Slide 8: Sơ đồ Thực thể - Quan hệ (ERD) *(Cố định theo bản đã làm)*
- **Nội dung trên Slide**: Trình bày sơ đồ ERD tổng thể gồm 19 bảng và 4 khối nghiệp vụ ([05_database_erd.drawio](diagrams/examples/05_database_erd.drawio)).
- **Khi thuyết trình** (không giải thích từng bảng):
  - Chỉ ra các thực thể trung tâm: `Customer`, `Booking`, `Therapist`, `Shop`, `Bed`.
  - Giải thích quan hệ giữa khách hàng, lịch đặt, nhân viên và chi nhánh (`booking_therapists` liên kết đồng thời KTV và giường).
  - Chỉ ra các bảng hỗ trợ: thanh toán (`payments`, `payment_attempts`, `bank_transactions` có `UNIQUE(external_id)`), điểm thưởng (`loyalty_entries`) và gói hội viên (`membership_packages`).
  - Nhấn mạnh cách mô hình dữ liệu hỗ trợ trực tiếp các ràng buộc nghiệp vụ ở Slide 7.
- **Thông điệp chính**: ERD thể hiện cách dữ liệu được tổ chức và liên kết để bảo đảm toàn vẹn cho toàn bộ quy trình đặt lịch.

---

### Slide 9: Cơ chế API Lập lịch Đa tài nguyên & Kiểm soát Đồng thời
*(Khép lại Mục 2 "Tổng quan hệ thống: API" — giải thích thuật toán phía sau các ràng buộc ở Slide 7–8)*
- **Luồng thực thi thực tế trong `BookingService.create`**:
  `Yêu cầu đặt lịch` → **`BEGIN IMMEDIATE` (tuần tự hóa giao dịch ghi SQLite)** → `Kiểm tra NG List & trùng lịch SĐT` → `Tìm KTV rảnh đủ chứng chỉ & gán theo tải tối thiểu` → `Kiểm tra & gán giường trống` → `Commit (hoặc Rollback nếu thiếu tài nguyên)`
- **Cận trên lý thuyết về sức chứa tại thời điểm $t$**:
  $$\text{Capacity}_{\text{upper}}(t) = \min\Big(|T_{\text{qualified,free}}(t)|,\; |B_{\text{free}}(t)|\Big)$$
  *(Trong đó $T_{\text{qualified,free}}(t)$ là tập KTV có ca trực phù hợp, đủ chứng chỉ dịch vụ và còn rảnh. Sức chứa thực tế phụ thuộc khả năng ghép cặp KTV–giường: với 2 KTV và 2 giường trống nhưng chỉ 1 KTV đủ chứng chỉ, sức chứa thực tế là **1**. Hệ thống dùng chiến lược gán tham lam theo tải tối thiểu trong giao dịch đơn nút `BEGIN IMMEDIATE`, thay cho bài toán ghép cặp hai phía tổng quát.)*
- **Phân tách 4 cơ chế**: (1) Tính khả dụng động, (2) Phân công cân bằng tải, (3) Khóa giao dịch (`BEGIN IMMEDIATE` + `AppointmentHold` 10 phút; môi trường PostgreSQL cần `SELECT ... FOR UPDATE`), (4) Chống ghi trùng (`idempotency_key`, `booking_write_operations`).
- **Speaker Notes**: Nếu Hội đồng hỏi luồng chi tiết khi mất slot hoặc khôi phục, dẫn chiếu Phụ lục A3 ([02_uml_activity.drawio](diagrams/examples/02_uml_activity.drawio)).

### Slide 10: Kiến trúc Hội thoại Lai & Cổng Xác nhận An toàn (`PendingAction`)
*(Mở đầu Mục 3 "Trợ lý AI hội thoại" — chứng minh Chatbot không chỉ là wrapper gọi `GPT-4o`)*
- **Kiến trúc định tuyến 2 nhánh trên trạng thái Redis**:
  1. **Nhánh hỏi thông tin chỉ đọc**: Trả lời giá, dịch vụ, FAQ/RAG mà **không làm mất bản nháp đặt lịch** đang nhập trong `ConversationState`.
  2. **Nhánh đặt / sửa / hủy lịch**: Trích xuất ý định & nhiều thực thể → xử lý sửa đổi giữa chừng → lập kế hoạch bước tiếp theo → điều phối công cụ gọi Flask API.
- **Ranh giới an toàn 3 tầng trách nhiệm**:
  - **NLU / LLM**: Chỉ đề xuất ý định và thực thể đầu vào (không có quyền truy cập trực tiếp CSDL).
  - **`PendingAction` (Cổng xác nhận)**: Chặn mọi thao tác ghi cho đến khi khách xác nhận tường minh; mọi chỉnh sửa bản nháp hoặc hết hạn xác nhận đều **hủy `PendingAction` cũ** và cấp `idempotency_key` mới; xem/sửa/hủy yêu cầu OTP xác thực SĐT giống Web.
  - **Flask API**: Kiểm tra lại toàn bộ quy tắc nghiệp vụ và thực thi ghi nguyên tử.
- **Speaker Notes**: `RedisSessionStore` (`session/store.py`), `inquiries.py`, `intent_extractor.py`, `draft_changes.py`, `planner.py`, `tool_orchestrator.py`, `chat_endpoint.py`. Sơ đồ tuần tự 8 bước đầy đủ ([03_uml_sequence.drawio](diagrams/examples/03_uml_sequence.drawio)) đặt ở Phụ lục A3.

### Slide 11: Kiến trúc RAG Lai & Cổng Kiểm chứng Bằng chứng (`pgvector` + BM25)
- **Lập chỉ mục (`index_knowledge_base.py`)**: Tài liệu Markdown song ngữ (`docs/knowledge/`, `66` chunks), nhúng bằng **`all-MiniLM-L6-v2`** (384 chiều) lưu trên **PostgreSQL `pgvector`**.
- **Truy xuất Lai & Xếp hạng lại (`knowledge_service.py`)**: Kết hợp **Dense `pgvector`** + **Okapi BM25** (có cache & trọng số tiêu đề $2\times$) + **Heading/Content Reranking** (`0.45*vec + 0.30*bm25 + 0.15*h_cov + 0.10*b_cov`).
- **Evidence Gate (`answering.py`)**: Chuẩn hóa từ đồng nghĩa Việt–Anh; chỉ trả lời khi đạt ngưỡng tin cậy (`min_score >= 0.48`, `ratio >= 0.55`), nếu thiếu bằng chứng → **từ chối suy đoán (abstention)**.
- **Tách biệt tri thức tĩnh – động**: Chính sách/FAQ dùng RAG có trích dẫn; giá, giờ mở cửa và lịch trống luôn gọi trực tiếp Flask API.

### Slide 12: Thực nghiệm NLU, Trích xuất Thực thể & Hiệu chuẩn Độ tin cậy
- **Cấu hình đánh giá** (Chạy hoàn toàn không phụ thuộc LLM trả phí: **TF-IDF Word+Char song ngữ + Calibrated LinearSVC**, huấn luyện/CV trên `350` mẫu Train+Dev; tích hợp ngưỡng tin cậy $\ge 0.26$, bộ chặn slot ngắn/SĐT/OTP và sửa chuẩn hóa giờ/thời lượng như `11:00 trưa`, `9 rưỡi`, `16h30`, `nửa tiếng`):

| Tập đánh giá (0 trùng lặp / rò rỉ) | Vai trò | Baseline Intent | **Integrated Intent** | **Macro-F1** | Baseline Slot | **Final Slot (Entity F1)** |
| --- | --- | :---: | :---: | :---: | :---: | :---: |
| **`nlu_holdout_v2.jsonl` (`n=100`)** | Holdout lịch sử | 29.00% | **87.00%** | 71.73% *(toàn bộ nhãn)* | 82.00% | **86.00%** (90.83%) |
| **`nlu_final_holdout_v3.jsonl` (`n=100`)** | Holdout mở rộng | 31.00% | **94.00%** | 79.11% *(toàn bộ nhãn)* | 60.00% | **86.00%** (86.96%) |
| **`nlu_holdout_v4.jsonl` (`n=66`, đóng băng)** | **Final Blind Holdout** | — | **89.39%** (`59/66`) | **89.26%** *(10 lớp)* | — | **92.42%** (`61/66`, F1 **96.55%**) |

- **Hiệu chuẩn Độ tin cậy (5-fold CV, `n=350`)**: Uncalibrated Softmax (`ECE=0.5306`, `Brier=0.5676`) $\rightarrow$ **Platt Sigmoid đang chạy runtime** (`ECE=0.1942`, `Brier=0.2801`) $\rightarrow$ Isotonic (`ECE=0.0674`) $\rightarrow$ **Temperature-Scaled Sigmoid (đánh giá post-hoc CV: `ECE=0.0282`, `Brier=0.2301`)**.
- **Gợi ý trực quan Slide**: Biểu đồ cột nhóm **Baseline vs. Integrated (`29%→87%`, `31%→94%`, `v4: 89.39%`)** + đường nâng cấp **Slot (`60%→86%`, `v4: 92.42%`)**.

### Slide 13: Thực nghiệm RAG & Nghiên cứu Loại bỏ Thành phần (Ablation)
- **Quy trình kiểm toán dữ liệu**: Kiểm toán `66` chunks thật từ `pgvector` qua `validate_rag_annotations.py`; sửa `21` nhãn sai ở `rag_holdout_v3` $\rightarrow$ `v3_corrected` (`90.0%` Hit@5, `70.0%` Cov, `90.0%` Abs), sau đó đánh giá **1 lần duy nhất** trên tập độc lập mới **`rag_final_holdout_v1.jsonl` (`n=100`: `70` hỗ trợ, `30` ngoài phạm vi)**:

| Cấu hình trên `rag_final_holdout_v1` (`70/30`) | Hit@5 | Recall@5 | MRR | Supported Coverage | Unsupported Abstention | False Accept | P50 / P95 |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Dense-only (`all-MiniLM-L6-v2`)** | 88.6% | 45.7% | 0.681 | 50.0% (`35/70`) | **90.0%** (`27/30`) | **10.0%** (`3/30`) | 12.0 / 30.2 ms |
| **BM25-only (Okapi BM25)** | 95.7% | **65.7%** | 0.801 | **71.4%** (`50/70`) | 56.7% (`17/30`) | 43.3% (`13/30`) | 0.3 / 1.3 ms |
| **Hybrid (không Rerank)** | **97.1%** | 55.0% | **0.836** | 68.6% (`48/70`) | 66.7% (`20/30`) | 33.3% (`10/30`) | 12.2 / 14.7 ms |
| **Frozen Integrated (Hybrid + Rerank + Gate)** | **97.1%** (`68/70`) | 57.9% | 0.819 | 64.3% (`45/70`) | 83.3% (`25/30`) | 16.7% (`5/30`) | 26.9 / 61.0 ms |

- **Gợi ý trực quan Slide**: Biểu đồ đánh đổi **Hit@5 vs. False Accept** qua 4 cấu hình (BM25 nâng Hit@5 tiếng Việt `88.6% → 97.1%`, còn Rerank + Evidence Gate giảm False Accept **2,6×**: `43.3% → 16.7%`).
- **Giải thích trung thực**: Mỗi câu hỗ trợ gán cả 2 nhãn ngôn ngữ (`VI + EN`), hệ thống ưu tiên đúng ngôn ngữ câu hỏi nên đạt **Hit@5 = 97.1%** dù `Recall@5 = 57.9%`; `all-MiniLM-L6-v2` thiên về tiếng Anh nên **Okapi BM25** giữ vai trò quyết định cho truy vấn tiếng Việt *(mốc `rag_holdout_v2` `90/10` trước kiểm toán: `87.8%` Hit@5, `67.8%` Cov, `50.0%` Abs)*.

---

### Slide 14: Thực nghiệm Hội thoại Đa lượt (E2E) & Tranh chấp Đồng thời
*(Mở đầu Mục 4 "Tiến độ triển khai và kết quả kiểm thử thực tế" — tách bạch 3 nguồn bằng chứng)*
- **1. Hội thoại đa lượt mở rộng (`e2e_scenarios_v2.jsonl`, 40 kịch bản, 8 nhóm, Flask mock)**:
  - Đạt **40 / 40 kịch bản** với **0 ghi dữ liệu chưa xác nhận** (`basic_booking` 8/8, `booking_modification` 6/6, `booking_cancellation` 5/5, `multi_guest_service` 5/5, `missing_clarification` 5/5, `faq_interruption` 4/4, `confirm_expire_retry` 4/4, `invalid_unsupported` 3/3).
- **2. Workload 100 lượt (Mock Flask) vs. Tích hợp Redis + Flask thật**:
  - **10 kịch bản $\times$ 10 lần lặp = 100 lượt**: **100/100** hoàn thành, **100/100** nhất quán bất biến trạng thái; **p50 = 23.39 ms**, **p95 = 48.90 ms**, **36.87 runs/s**.
  - **Redis thật + Flask thật (`TA12_REDIS_FLASK=1`)**: **1/1 passed** — kiểm chứng phiên Redis thật + cấp/xác thực OTP thật qua Flask (từ chối OTP sai `000000`, chấp nhận OTP đúng, tạo booking DB, xóa session Redis vẫn giữ nguyên booking).
- **3. Benchmark Đồng thời 400 Request trên SQLite (File-backed, Barrier 100 luồng/kịch bản)**:
  - `same_idempotency_key` (100 req): **100 $\times$ HTTP 201**, **1 dòng DB**, **0 trùng** (`0.386 s`).
  - `final_qualified_therapist` (100 req): **1 $\times$ 201**, **99 $\times$ 422**, **0 trùng KTV** (`6.613 s`).
  - `final_available_bed` (100 req): **1 $\times$ 201**, **99 $\times$ 422**, **0 trùng giường** (`10.333 s`).
  - `create_vs_modify_race` (50 POST + 50 PATCH): **1 $\times$ 201**, **99 $\times$ 422**, **0 chồng lấn slot** (`7.254 s`).
- **Giới hạn**: Benchmark 400 request chứng minh tính đúng đắn giao dịch trên **SQLite file-backed**, **không** thay thế benchmark tải PostgreSQL (`SELECT ... FOR UPDATE`) trong môi trường Production.

### Slide 15: Bảo mật Thanh toán QR & SePay Test Mode (3 Giai đoạn)
- **Quy trình 3 giai đoạn**:
  1. **Tạo VietQR**: Flask tạo `AppointmentHold` (10 phút) + `PaymentAttempt` và sinh URL ảnh VietQR từ `qr.sepay.vn/img`.
  2. **SePay Test Mode**: Gửi webhook giả lập qua Cloudflare Tunnel tới `POST /api/payments/sepay`.
  3. **Flask Webhook Verification**:
     - Đọc `raw_body` nguyên bản; kiểm tra `X-SePay-Timestamp` (cửa sổ 300s) và `X-SePay-Signature` (`sha256={hex}`) bằng `hmac.compare_digest`:
       $$\text{Expected} = \text{HMAC-SHA256}\big(\text{secret},\; \text{timestamp} + \texttt{"."} + \text{raw\_body}\big)$$
     - Kiểm tra tiền vào (`transferType == 'in'`), số tiền, tài khoản (`accountNumber` / `subAccount` VA), thời hạn hold và chống trùng `external_id` (`UNIQUE(external_id)` + xử lý `IntegrityError` khi webhook đến đồng thời) → chỉ khi hợp lệ mới chuyển `Booking` → `CONFIRMED`.
- **Ghi chú trình bày**: Khẳng định đây là **tích hợp SePay Test Mode**, không phải thanh toán ngân hàng thật trên Production.

### Slide 16: Kết quả Kiểm thử Toàn hệ thống (`Pytest` & `Jest`)
- **Tổng hợp kết quả chạy bộ kiểm thử (`Pytest` & `Jest`)**:

| Phân hệ (Chạy toàn bộ test suite) | Kết quả đo được | Phân loại kết quả & trạng thái khắc phục |
| --- | --- | --- |
| **Flask Backend (`spa-booking-api/tests/`)** | **265 / 265 passed** *(22 skipped)* | Đã vá 3 lỗi ca biên SePay (`'   '` `external_id`, `IntegrityError` đồng thời, retry gói) và 2 lỗi auth `test_observability.py` → **84/84** thanh toán/HMAC/observability đạt. |
| **Frontend (`spa-booking-frontend`)** | **150 / 150 passed** (`39 / 39` suites) | Đã bổ sung `useRouter` mock (`app/packages/page.test.tsx`) và đồng bộ khóa i18n (`messages.test.ts`). |
| **Tích hợp thật (Redis + Flask)** | **1 / 1 passed** (`TA12_REDIS_FLASK=1`) | OTP `terminal` + Redis DB 15 + Flask thật đạt; `pgvector` lập chỉ mục & truy xuất ổn định `66` chunks song ngữ. |
| **Chatbot AI (`chatbot/tests/`)** | **671 / 671 passed** *(0 failed)* | Toàn bộ `chatbot/tests/` đạt **100%** (`20.13s`), bao gồm NLU, RAG, Safety, `test_self_service.py` (**29/29**) và toàn bộ luồng async/OTP. |

---

### Slide 17: Đánh giá Đóng góp, Giới hạn & Hướng Phát triển
*(Mục 5 "Đánh giá và hướng phát triển")*
- **Tổng kết 2 Đóng góp Chính & Thành phần Hỗ trợ**:

| Vai trò trong khóa luận | Nội dung & Bằng chứng kiểm chứng | Giới hạn & Hướng phát triển |
| --- | --- | --- |
| **Đóng góp chính 1**: Điều phối đặt lịch đa tài nguyên & kiểm soát đồng thời | Phân công KTV + giường kết hợp `BEGIN IMMEDIATE`, `AppointmentHold` và `idempotency_key`; **400/400** request cạnh tranh (4 kịch bản $\times$ 100 luồng trên SQLite) giữ vững **0 trùng lặp, 0 chồng lấn KTV/giường**. | Chưa benchmark tải PostgreSQL (`SELECT ... FOR UPDATE`); kết quả SQLite chứng minh tính đúng đắn, không chứng minh thông lượng cao. |
| **Đóng góp chính 2**: Kiến trúc hội thoại lai an toàn & RAG có kiểm chứng | Ranh giới 3 tầng (`NLU/LLM` $\rightarrow$ `PendingAction` $\rightarrow$ `Flask API`); Integrated NLU đạt **89.39%** (`89.26%` Macro-F1, **92.42%** slot trên `v4`); RAG `final_holdout_v1` (`n=100`) đạt **97.1% Hit@5**, **83.3% abstention**; **40/40** E2E, **100/100** workload, **1/1** Redis+Flask thật & **671/671** Chatbot tests. | Nâng cấp embedding từ `all-MiniLM-L6-v2` sang đa ngôn ngữ (`BAAI/bge-m3` / `multilingual-e5`) để cải thiện coverage (**64.3%**). |
| **Thành phần hỗ trợ**: Thanh toán QR & xác thực webhook | SePay Test Mode HMAC-SHA256 (`subAccount` VA, `UNIQUE(external_id)`, chống `IntegrityError` & retry gói); **84/84** test thanh toán/HMAC/observability đạt. | Tích hợp SMS/Zalo OA cho OTP Production; hoàn thiện tổng đài giọng nói thời gian thực (`voice_booking/`). |

---

## PHỤ LỤC: SƠ ĐỒ & TÀI LIỆU DỰ PHÒNG (A1–A5)

### Phụ lục A1: Kịch bản Minh họa (Khuyến nghị Dùng Chuỗi Ảnh Chụp / Video Ngắn)
1. Khách hàng đặt lịch qua Web hoặc Chatbot (hiển thị bước xác nhận `PendingAction`).
2. Hệ thống sinh trạng thái `PENDING_PAYMENT`, `AppointmentHold` và ảnh VietQR từ `qr.sepay.vn`.
3. Gửi giao dịch giả lập trên SePay Test Mode qua Cloudflare Tunnel tới `POST /api/payments/sepay`.
4. Flask xác thực HMAC-SHA256, ghi `BankTransaction` (`matched`), chuyển `Booking` → `CONFIRMED`; UI tự động cập nhật trong 4 giây.

### Phụ lục A2: Tổng kết Thực nghiệm Phase 3 (`docs/experiments/phase3_validation/`)

| Thực nghiệm | Mốc ban đầu | Kết quả Phase 3 (đã đóng băng mã nguồn) | Ghi chú phương pháp |
| --- | :---: | :---: | --- |
| **NLU Integrated (`v2` / `v3` / `v4`)** | 29% / 31% | **87.0% / 94.0% / 89.39%** (`89.26%` Macro-F1, **92.42%** slot trên `v4`) | TF-IDF + LinearSVC (`C=8.0`), runtime Platt `ECE=0.1942` (post-hoc CV Temperature-Scaled `ECE=0.0282`), 0 trùng lặp |
| **RAG (`all-MiniLM-L6-v2` + BM25 + Gate)** | 80.6% R@5 / 40% Abs | **`final_holdout_v1` (`n=100`)**: **97.1% Hit@5**, **64.3% Cov**, **83.3% Abs** | Kiểm toán `66` chunks thật (`errors=0`); sửa `21` nhãn sai ở `v3_corrected` |
| **E2E & Workload** | 8 kịch bản / 15 runs | **40/40 E2E** (`0` unconfirmed) · **100/100 Workload** (p50 **23.39 ms**) | Tách biệt mock Flask vs. Redis+Flask thật (**1/1 passed**) |
| **Concurrency (SQLite)** | 2–10 req | **400 requests** (4 $\times$ 100 barrier threads) | **4/4** bất biến đạt (**0** trùng, **0** chồng lấn KTV/giường) |
| **Full Regression Suites** | — | Flask **265/265** *(22 skipped)* · Frontend **150/150** · Chatbot **671/671** | Đạt **100%** trên toàn bộ test suites Flask, Frontend, Chatbot & Redis+Flask thật (**0** failed) |

### Phụ lục A3: Sơ đồ Tuần tự & Hoạt động Quy trình Đặt lịch (Backup)
- **Sơ đồ Tuần tự (Sequence)**: [03_uml_sequence.drawio](diagrams/examples/03_uml_sequence.drawio) — Minh họa 8 bước giao tiếp chi tiết Frontend → Chatbot `/chat` → Redis `ConversationState` → NLU → Flask kiểm tra trống → `PendingAction` → `POST /api/bookings` (`idempotency_key`) → trả `bookingCode`.
- **Sơ đồ Hoạt động (Activity)**: [02_uml_activity.drawio](diagrams/examples/02_uml_activity.drawio) — Minh họa luồng chọn chi nhánh, dịch vụ, kiểm tra slot và gợi ý khung giờ thay thế khi mất slot.

### Phụ lục A4: Sơ đồ Lớp Miền Nghiệp vụ (Backup)
- Tham chiếu: [04_uml_class.drawio](diagrams/examples/04_uml_class.drawio) — Minh họa cấu trúc các lớp miền (`Customer`, `Shop`, `Course`, `Therapist`, `Booking`, `BookingTherapist`, `Payment`) cho các câu hỏi sâu về thiết kế hướng đối tượng.

### Phụ lục A5: 5 Câu hỏi Phản biện Trọng tâm & Gợi ý Trả lời
1. **Hỏi (Đóng góp CS)**: *Nếu bỏ LLM (`GPT-4o`) và các framework, cơ chế nào có giá trị kỹ thuật độc lập?*
   - **Đáp**: (1) Thuật toán điều phối đa tài nguyên KTV–giường kết hợp `BEGIN IMMEDIATE` + `AppointmentHold` + `idempotency_key` (chứng minh qua **400/400** SQLite race tests ở Slide 14); (2) Kiến trúc hội thoại lai tách biệt NLU (`TF-IDF + LinearSVC`, **89.39%** trên `v4`) khỏi thực thi ghi bằng `PendingAction` (Slide 10) và RAG lai BM25 + Evidence Gate (**97.1% Hit@5**, **83.3% abstention**, Slide 13).
2. **Hỏi (Lập lịch)**: *Hai KTV và hai giường trống, chỉ 1 KTV đủ chứng chỉ → sức chứa là bao nhiêu? Hai request cùng đặt giường cuối với 2 KTV khác nhau thì sao?*
   - **Đáp**: Sức chứa thực tế là **1** vì bước lọc chứng chỉ (`therapist_courses`) loại KTV không đạt chuẩn trước khi gán. Khi 2 request cạnh tranh giường cuối cùng, `BEGIN IMMEDIATE` tuần tự hóa giao dịch ghi từ đầu `BookingService.create`: luồng 1 gán giường và commit; luồng 2 kiểm tra `BedService.free_beds` thấy 0 giường và trả `NO_BED_AVAILABLE`. Đã kiểm chứng thực nghiệm bằng kịch bản `final_available_bed` (**100** luồng đồng thời trên SQLite): **1 × HTTP 201**, **99 × HTTP 422**, **0 trùng giường** (`10.333 s`).
3. **Hỏi (Chatbot Safety)**: *LLM/NLU trả về yêu cầu đặt lịch hợp lệ nhưng khách chưa xác nhận — thành phần nào chặn ghi? Khách sửa giờ sau khi xác nhận thì sao?*
   - **Đáp**: `tool_orchestrator.py` chỉ gọi API ghi khi `PendingAction` đã được người dùng xác nhận tường minh. Nếu khách sửa giờ (`draft_changes.py`), `PendingAction` cũ bị hủy ngay lập tức, hệ thống kiểm tra lại khung giờ mới qua Flask và tạo bản tóm tắt xác nhận mới kèm `idempotency_key` mới.
4. **Hỏi (RAG)**: *Vì sao Hit@5 đạt 97.1% trên `rag_final_holdout_v1` nhưng Supported Coverage là 64.3% (45/70) và Recall@5 là 57.9%?*
   - **Đáp**: Thứ nhất, mỗi câu hỗ trợ gán cả 2 tiêu đề `VI + EN`, trong khi hệ thống ưu tiên trả đúng ngôn ngữ câu hỏi nên `Recall@5` ở mức `57.9%` dù `Hit@5 = 97.1%`. Thứ hai, `all-MiniLM-L6-v2` (384 chiều) thiên về tiếng Anh và Evidence Gate ưu tiên **tránh trả lời sai** (**83.3% abstention** trên 30 câu ngoài phạm vi, giảm False Accept từ `43.3%` của BM25-only xuống `16.7%`) thay vì hạ ngưỡng để trả lời bừa.
5. **Hỏi (Idempotency Webhook)**: *Chứng minh hai webhook giống nhau không kích hoạt 2 lần gói thành viên hoặc 2 lần xác nhận booking?*
   - **Đáp**: Thứ nhất, bảng `bank_transactions` đặt ràng buộc **`UNIQUE(external_id)`** và `sepay_webhook()` kiểm tra trùng `external_id` ngay đầu hàm (bắt `IntegrityError` trả `200` nếu đến đồng thời). Thứ hai, `_sepay_match` chỉ khớp tối đa 1 mục tiêu (`Payment` / `PaymentAttempt` / `MembershipPackage` theo mã riêng biệt `BK`/`SP` vs `PK`). Thứ ba, `confirm_attempt_from_sepay` và `PaymentService.confirm` khóa giao dịch và kiểm tra trạng thái đã thanh toán (`PAID`/`paid`) trước khi ghi.
