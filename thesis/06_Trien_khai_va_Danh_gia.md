# Chương 6: Chi tiết Triển khai, Kiểm thử và Đánh giá

## 6.1. Chi tiết Triển khai Kỹ thuật

### 6.1.1. Backend (`spa-booking-api`)
- **Mô hình và Di trú Dữ liệu**: Sử dụng SQLAlchemy kết hợp Alembic với 28+ phiên bản migration (`spa-booking-api/migrations/versions/`), quản lý 21 bảng dữ liệu hoạt động.
- **Khóa giao dịch và Tính bất biến**:
  - `BookingService` và `HoldService` sử dụng `BEGIN IMMEDIATE` trên SQLite trước khi đọc/ghi khả dụng để ngăn ngừa xung đột đặt KTV cuối cùng hoặc giường cuối cùng.
  - Hỗ trợ `idempotency_key` trên `bookings` và `booking_write_operations` để chống lặp thao tác khi gửi lại yêu cầu.
- **Tích hợp Thanh toán & Khách hàng thân thiết**:
  - `QrPaymentService` sinh payload VietQR và quản lý `AppointmentHold` + `PaymentAttempt` có thời hạn (`expires_at`).
  - `POST /api/payments/sepay` xác thực webhook SePay bằng `SEPAY_API_KEY`, ghi nhận `BankTransaction`, đối soát theo mã tham chiếu và tự động kích hoạt `PaymentService.confirm` / `PackageService.confirm` cùng cộng điểm `LoyaltyService`.

### 6.1.2. Frontend (`spa-booking-frontend`)
- **App Router & TypeScript**: Giao diện phân tách theo vai trò gồm luồng Khách hàng (`/shops`, `/dashboard`, `/reservation`, `/booking`, `/my-bookings`, `/packages`), Quản trị viên (`/admin/*`) và Kỹ thuật viên (`/therapist/*`).
- **Biểu đồ Gantt Trực quan (`TherapistGantt.tsx`)**: Hiển thị trạng thái rảnh/bận theo từng KTV và khung giờ 15 phút, hỗ trợ lọc theo giới tính hoặc chọn KTV cụ thể cho đơn 1 khách.
- **Song ngữ & Giọng nói**: Sử dụng `LocaleContext` cùng từ điển `messages/vi.json` và `messages/en.json`; tích hợp nhập liệu giọng nói trên trình duyệt qua hook `useVoice.ts` trong `ChatWidget`.

### 6.1.3. Chatbot AI (`chatbot`)
- **Xử lý bất đồng bộ & Bền vững**: FastAPI phục vụ `POST /chat`, `GET /health`, `GET /metrics`; lưu trữ phiên hội thoại trong Redis (`RedisSessionStore`) kèm cơ chế bảo vệ `session_secret`.
- **RAG & Đánh giá**: Cung cấp các kịch bản đánh giá NLU, hội thoại và RAG (`chatbot/scripts/evaluate_nlu.py`, `evaluate_dialogue.py`, `evaluate_rag.py`) cùng bộ dữ liệu kiểm thử trong `chatbot/evaluation/`.

## 6.2. Phương pháp Kiểm thử và Kết quả Thực tế

Các bộ kiểm thử tự động đã được chạy trực tiếp trên mã nguồn hiện tại của kho lưu trữ:

| Thành phần | Công cụ & Lệnh kiểm thử | Kết quả quan sát được | Ghi chú |
| --- | --- | --- | --- |
| **Chatbot AI** | `pytest` (`chatbot/tests`) | **590 passed, 13 failed** (tổng 603 test cases) | 13 test thất bại tập trung ở một số kịch bản sửa dịch vụ/lựa chọn và `async` coroutine trong `test_chat_choices.py`, `test_confirmation_gate.py`, `test_phase2_conversation.py`, `test_booking_modification_flow.py`, `test_customer_experience.py`, `test_service_discovery.py`. |
| **Frontend** | `jest --runInBand` (`spa-booking-frontend`) | **38/39 test suites passed; 141/143 tests passed** | 1 suite thất bại (`app/packages/page.test.tsx`, 2 tests) do thiếu mock `useRouter` của Next.js App Router trong môi trường Jest. |
| **Backend API** | `pytest` (`spa-booking-api/tests`) | **Lỗi thu thập (21–22 collection errors)** | Gặp `ModuleNotFoundError: No module named 'tests.conftest'` khi chạy trực tiếp từ cấu hình hiện tại; các kết quả chạy toàn bộ luồng sống trước đây được lưu tham khảo trong `docs/internal/progress/task-12.md`. |

## 6.3. Đánh giá và Hướng phát triển

### Ưu điểm đạt được
1. Tách biệt rõ ràng trách nhiệm giữa giao diện (Next.js), nghiệp vụ lõi (Flask) và hội thoại AI (FastAPI), đảm bảo Chatbot không thể bỏ qua các quy tắc kiểm tra hợp lệ và khóa giao dịch của Backend.
2. Mô hình tính sức chứa kết hợp đồng thời KTV đủ chuẩn trong ca và giường vật lý (`Bed`), khắc phục được tình trạng nhận quá tải phòng trị liệu.
3. Kiến trúc RAG có cổng kiểm chứng bằng chứng (evidence gate) và trích dẫn nguồn từ `docs/knowledge/`, hạn chế tình trạng LLM bịa đặt thông tin chính sách.

### Hạn chế còn tồn tại và Hướng phát triển
1. **Giao nhận OTP trên môi trường Production**: Hiện mới có cơ chế xuất mã qua terminal ở chế độ phát triển; cần tích hợp nhà cung cấp SMS/Zalo OA thực tế để vận hành công khai.
2. **Kiểm thử đồng thời trên PostgreSQL**: Cơ chế khóa nguyên tử đã được kiểm chứng trên SQLite (`BEGIN IMMEDIATE`), cần bổ sung kiểm thử tải đồng thời trực tiếp trên PostgreSQL.
3. **Khắc phục các test đơn vị đang lỗi**: Cần đồng bộ lại mock `useRouter` cho `app/packages/page.test.tsx`, cấu hình `sys.path` cho `spa-booking-api/tests`, và cập nhật 13 test bất đồng bộ trong `chatbot/tests`.
4. **Tổng đài giọng nói (Phone Voice Agent)**: Phát triển hoàn thiện blueprint `voice_booking/` với Twilio và luồng hội thoại thời gian thực nếu triển khai kênh đặt lịch qua cuộc gọi điện thoại.
