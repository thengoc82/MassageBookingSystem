# Chương 4: Thiết kế Cơ sở Dữ liệu

## 4.1. Tổng quan Mô hình Dữ liệu

Cơ sở dữ liệu nghiệp vụ của hệ thống được quản lý bằng **SQLAlchemy** và **Alembic** (`spa-booking-api/migrations/`), bao gồm **21 bảng hoạt động** (và 3 bảng di sản không còn sử dụng trong luồng nghiệp vụ). Trong môi trường phát triển, dữ liệu được lưu trên **SQLite**; trong môi trường triển khai, hệ thống sử dụng **PostgreSQL** thông qua biến `DATABASE_URL`. Riêng dịch vụ Chatbot AI sử dụng thêm một cơ sở dữ liệu **PostgreSQL + `pgvector`** để lưu trữ vector nhúng (embeddings) 384 chiều cho kho tri thức RAG.

Mọi giá trị tiền tệ được lưu dưới dạng số nguyên (`INTEGER`, đơn vị VND) để tránh sai số dấu phẩy động.

## 4.2. Sơ đồ Thực thể Kết hợp (ERD)

```mermaid
erDiagram
    shops ||--o{ beds : "có"
    shops ||--o{ courses : "cung cấp"
    shops ||--o{ therapists : "quản lý"
    shops ||--o{ bookings : "tiếp nhận"
    therapists ||--o{ therapist_shifts : "có ca"
    therapists }o--o{ courses : "đủ chuẩn (therapist_courses)"
    customers ||--o{ bookings : "đặt"
    customers ||--o{ customer_restrictions : "bị hạn chế (NG List)"
    customers ||--o{ loyalty_entries : "tích/đổi điểm"
    customers ||--o{ membership_packages : "sở hữu"
    customers ||--o{ customers : "liên kết hồ sơ (profile_id)"
    bookings ||--o{ booking_services : "dịch vụ chính"
    bookings ||--o{ booking_addons : "dịch vụ bổ sung"
    bookings ||--o{ booking_therapists : "phân công KTV & giường"
    bookings ||--o{ appointment_holds : "giữ chỗ QR"
    bookings ||--o{ payments : "thanh toán"
    package_plans ||--o{ membership_packages : "mẫu gói"
    membership_packages ||--o{ payments : "thanh toán gói"
    payments ||--o{ bank_transactions : "đối soát SePay"
    payments ||--o{ payment_attempts : "lượt QR"
```

## 4.3. Chi tiết Các nhóm Bảng Dữ liệu

### Nhóm 1: Chi nhánh, Giường, Dịch vụ và Nhân sự
- **`users`**: Tài khoản đăng nhập nhân viên (`username`, `password`, `role` thuộc `admin`/`therapist`, `ref_id` trỏ tới `therapists.id`, `is_active`).
- **`shops`**: Thông tin chi nhánh (`name`, `address`, `phone_number`, `status` `Open`/`Closed`, `open_time`, `close_time`, `image_url`, `description`).
- **`beds`**: Giường trị liệu tại từng chi nhánh (`shop_id`, `name`, `status` `active`/`inactive`). Sức chứa đồng thời bị giới hạn bởi số giường hoạt động.
- **`courses`**: Dịch vụ chính (`main`) và bổ sung (`addon`) theo chi nhánh, lưu danh sách tùy chọn thời lượng và giá trong `durations_json` (giữ `duration`, `price` để tương thích ngược).
- **`therapists`**: Hồ sơ KTV (`shop_id`, `name`, `gender`, `phone_number`, `status`, `experience_years`, `specialties`, `employee_code`, `languages`, `bio`).
- **`therapist_courses`**: Bảng trung gian nhiều-nhiều xác định chứng chỉ dịch vụ của từng KTV.
- **`therapist_shifts`**: Lịch trực tuần (`therapist_id`, `day_of_week`, `start_time`, `end_time`, `effective_from`).

### Nhóm 2: Khách hàng, Hạn chế và Liên kết Hồ sơ
- **`customers`**: Định danh qua `phone_number` (duy nhất), lưu `member_rank` (`Silver`, `Gold`, `Platinum`), `visit_count`, `is_blocked` và `profile_id` (tự tham chiếu tới hồ sơ chính khi liên kết nhiều số điện thoại).
- **`customer_restrictions`**: Lịch sử và trạng thái chặn khách hàng NG List (`customer_id`, `phone_number`, `reason`, `is_active`, `blocked_by`, `blocked_at`).

### Nhóm 3: Đặt lịch, Phân công và Giữ chỗ Nguyên tử
- **`bookings`**: Lưu thông tin đặt lịch (`booking_code`, `shop_id`, `customer_id`, `phone_number`, `booking_date`, `start_time`, `end_time`, `number_of_people`, `status`, `original_amount`, `loyalty_rank`, `discount_percent`, `discount_amount`, `total_amount`, `late_cancel`, `package_id`, `idempotency_key`, `creation_response_json`).
- **`booking_services` & `booking_addons`**: Chi tiết dịch vụ chính và bổ sung cho từng khách (`person_index`, `course_id`).
- **`booking_therapists`**: Phân công KTV và giường cụ thể cho từng khách (`person_index`, `therapist_id`, `bed_id`).
- **`booking_write_operations`**: Bộ nhớ đệm bất biến cho thao tác sửa/hủy lịch (`operation_id`, `booking_id`, `action`, `fingerprint`, `response_json`).
- **`appointment_holds`**: Giữ chỗ tạm thời trong quá trình chờ thanh toán QR (`hold_uid`, `booking_id`, `therapist_ids_json`, `bed_ids_json`, `status`, `expires_at`, `converted_at`, `released_at`).

### Nhóm 4: Thanh toán, Đối soát SePay, Khách hàng thân thiết và Gói thành viên
- **`payments`**: Hóa đơn thanh toán cho lịch hẹn hoặc gói thành viên (`method`, `status`, `subtotal`, `tier_name`, `tier_discount`, `points_used`, `points_discount`, `amount`, `reference`, `bill_number`, `paid_at`).
- **`payment_attempts`**: Các lượt tạo mã VietQR gắn với `hold_id` và `expires_at`.
- **`bank_transactions`**: Nhật ký webhook từ SePay (`provider='sepay'`, `external_id`, `amount`, `content`, `result` gồm `matched`/`unmatched`/`amount_mismatch`, `payment_id`, `package_id`, `resolved_by`).
- **`loyalty_entries`**: Sổ cái tích lũy/sử dụng điểm thưởng và chi tiêu theo từng giao dịch thanh toán.
- **`package_plans` & `membership_packages`**: Mẫu gói liệu trình định kỳ do admin cấu hình và các gói khách hàng đã mua (theo dõi `total_sessions`, `hold_days_used`, `makeup_credits`, `bonus_tickets_total`, `skip_dates_json`, `status`).

### Bảng di sản không sử dụng trong luồng hoạt động
- `staff_transfers`: Bảng còn lại từ tính năng điều chuyển nhân sự liên chi nhánh đã được loại bỏ.
- `time_slots` và `reservations`: Hai bảng từ migration khởi tạo ban đầu, đã bị loại bỏ theo thiết kế tính khả dụng lạc quan (ADR 0002).
