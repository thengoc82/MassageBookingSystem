# Chương 3: Kiến trúc Hệ thống và Luồng Xử lý Nghiệp vụ

## 3.1. Kiến trúc tổng thể ba dịch vụ

Hệ thống được thiết kế theo kiến trúc tách biệt ba dịch vụ độc lập, giao tiếp qua HTTP/REST:

```mermaid
flowchart LR
    User["Người dùng (Trình duyệt)"] --> FE["Next.js 16 Frontend<br/>(Cổng 3000)"]
    FE -->|REST / JWT| API["Flask 3 Booking API<br/>(Cổng 5000)"]
    FE -->|POST /chat + Voice STT| BOT["FastAPI AI Chatbot<br/>(Cổng 8001)"]
    BOT -->|HTTP Tools| API
    API --> DB[("Booking DB<br/>SQLite Dev / PostgreSQL Prod")]
    API --> REDIS[("Redis<br/>OTP & Rate Limit")]
    BOT --> REDIS
    BOT --> PGVEC[("PostgreSQL + pgvector<br/>Chỉ mục Tri thức RAG")]
    SEPAY["SePay Bank Webhook"] -->|POST /api/payments/sepay| API
```

### Trách nhiệm từng thành phần
- **Next.js 16 Frontend (`spa-booking-frontend`)**: Giao diện App Router (React 19, TypeScript, Tailwind CSS 4) phục vụ 3 nhóm người dùng: Khách hàng (`/shops`, `/dashboard`, `/reservation`, `/booking`, `/my-bookings`, `/packages`), Quản trị viên (`/admin/*`) và Kỹ thuật viên (`/therapist/*`), tích hợp `ChatWidget` hỗ trợ nhập liệu giọng nói trình duyệt (`useVoice.ts`).
- **Flask 3 Booking API (`spa-booking-api`)**: Nguồn chân lý duy nhất (Single Source of Truth) cho dữ liệu nghiệp vụ, quy tắc kiểm tra hợp lệ, tính toán lịch trống, khóa nguyên tử, quản lý thanh toán/SePay, điểm thưởng và phân quyền JWT.
- **FastAPI Chatbot (`chatbot`)**: Xử lý hội thoại tự nhiên, duy trì trạng thái phiên trong Redis, điều phối gọi API Flask để lấy dữ liệu thời gian thực và sử dụng `pgvector` để tra cứu tài liệu chính sách spa.

## 3.2. Cấu hình Cơ sở dữ liệu: Môi trường Phát triển và Triển khai

- **Môi trường phát triển cục bộ (Development)**:
  - Dịch vụ Flask sử dụng **SQLite** mặc định (`spa-booking-api/instance/dev.db` hoặc `demo_vi.db` khi thiết lập `DATABASE_URL`). Các thao tác ghi đặt lịch sử dụng `BEGIN IMMEDIATE` để tuần tự hóa giao dịch ghi.
  - Dịch vụ Chatbot kết nối **Redis** (`CHATBOT_REDIS_URL`) cho phiên hội thoại và **PostgreSQL + `pgvector`** (`CHATBOT_PG_DSN`) cho chỉ mục RAG.
- **Môi trường triển khai (Deployment)**:
  - Dịch vụ Flask nhận chuỗi kết nối PostgreSQL qua biến môi trường `DATABASE_URL` và chạy sau WSGI server (Gunicorn). Lưu ý: cơ chế khóa dòng (`SELECT ... FOR UPDATE`) trên PostgreSQL cần được kiểm thử tải thực tế trước khi vận hành quy mô lớn.
  - Dịch vụ OTP cần tích hợp nhà cung cấp SMS/OTP thực tế khi chạy ở chế độ `FLASK_ENV=production`.

## 3.3. Luồng đặt lịch và giữ chỗ nguyên tử

1. **Khám phá & Chọn khung giờ**: Giao diện gọi `GET /api/shops`, `GET /api/shops/{id}/courses`, và `GET /api/shops/{id}/available-slots`.
2. **Tạo lịch hẹn (`POST /api/bookings`)**:
   - Kiểm tra khóa `idempotency_key` nếu có.
   - Mở giao dịch khóa (`BEGIN IMMEDIATE` trên SQLite).
   - Xác thực giờ mở cửa, trạng thái dịch vụ, tính hợp lệ của NG List (`CustomerRestriction`) và chống trùng lịch khách hàng.
   - Tính tập KTV đủ điều kiện và số giường trống; gán `BookingTherapist` (kèm `bed_id`) cho từng khách.
   - Lưu `Booking` với trạng thái `Booked` và trả về `bookingCode`.
3. **Khôi phục khi mất khung giờ**: Nếu khung giờ vừa bị người khác đặt trước khi nhấn xác nhận, Flask trả về mã lỗi `SLOT_UNAVAILABLE` (`422`) hoặc `BOOKING_CONFLICT` (`409`); giao diện giữ nguyên thông tin đã nhập và gợi ý các khung giờ lân cận từ `GET /api/shops/{id}/suggest-slots`.

## 3.4. Luồng thanh toán và đối soát SePay QR

```mermaid
sequenceDiagram
    participant C as Khách hàng
    participant FE as Frontend
    participant API as Flask API
    participant SP as SePay Webhook

    C->>FE: Chọn thanh toán QR cho lịch hẹn / gói
    FE->>API: POST /api/bookings/{id}/payment/attempts
    API-->>FE: Tạo AppointmentHold + PaymentAttempt + mã VietQR
    Note over C,SP: Khách hàng chuyển khoản theo nội dung chứa mã tham chiếu
    SP->>API: POST /api/payments/sepay (Header: Apikey)
    API->>API: Lưu BankTransaction, đối soát số tiền & mã tham chiếu
    API->>API: Cập nhật Payment = paid, chuyển Hold thành hoàn tất & cộng điểm Loyalty
    FE->>API: Kiểm tra trạng thái thanh toán
    API-->>FE: Xác nhận đã thanh toán & xuất hóa đơn (bill_number)
```

- **Thanh toán thực tế qua SePay**: Endpoint `POST /api/payments/sepay` xác thực header `Authorization: Apikey <SEPAY_API_KEY>`, lọc giao dịch tiền vào (`transferType == "in"`), chống trùng lặp bằng `external_id` trong bảng `bank_transactions`, và tự động khớp với `Payment` hoặc `MembershipPackage` đang chờ theo mã tham chiếu. Các giao dịch lệch số tiền (`amount_mismatch`) hoặc không khớp (`unmatched`) được ghi lại để quản trị viên xử lý tại `/admin/bank-transactions`.
- **Thanh toán tiền mặt tại quầy**: Quản trị viên thực hiện qua `POST /api/admin/bookings/{id}/collect-cash`.
- **Chế độ mô phỏng cục bộ**: Các endpoint `/payment/simulate` và `/payments/webhook` chỉ phục vụ kiểm thử và trình diễn cục bộ khi chưa kết nối tài khoản ngân hàng thật.
