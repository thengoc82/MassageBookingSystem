# Chương 2: Phân tích Yêu cầu và Nghiệp vụ Hệ thống

## 2.1. Tác nhân hệ thống (Actors)

1. **Khách hàng (Customer)**: Không cần tạo tài khoản mật khẩu; được định danh theo số điện thoại (`phone_number`). Có quyền tra cứu chi nhánh/dịch vụ/giờ trống, đặt lịch, thanh toán, mua gói thành viên, xem điểm tích lũy và xác thực bằng mã OTP 6 chữ số để xem/sửa/hủy lịch của chính mình.
2. **Kỹ thuật viên (Therapist)**: Đăng nhập bằng tài khoản phân quyền JWT (`role: therapist`), xem lịch làm việc cá nhân, danh sách lịch hẹn được phân công, thực hiện check-in/check-out và cập nhật hồ sơ cá nhân.
3. **Quản trị viên (Admin)**: Đăng nhập bằng tài khoản JWT (`role: admin`), quản lý toàn bộ chi nhánh, giường, dịch vụ, kỹ thuật viên và chứng chỉ chuyên môn, ca làm việc tuần, lịch hẹn, thu tiền mặt, đối soát giao dịch ngân hàng, danh sách hạn chế (NG List), gói thành viên và liên kết hồ sơ khách hàng.

## 2.2. Yêu cầu chức năng (Functional Requirements)

- **FR-01 — Khám phá chi nhánh và dịch vụ**: Hiển thị danh sách chi nhánh đang mở (`status = Open`), dịch vụ chính (`course_type = main`) và dịch vụ bổ sung (`course_type = addon`) đang hoạt động (`active`) với các tùy chọn thời lượng và đơn giá (`durations_json`).
- **FR-02 — Kiểm tra lịch trống theo thời gian thực**: Tính toán các khung giờ 15 phút khả dụng dựa trên giờ mở/đóng cửa, ca làm việc KTV (`TherapistShift`), trình độ chuyên môn (`therapist_courses`), số giường trống (`Bed`), các lịch hẹn đang hoạt động (`Booked`, `CheckedIn`, `IN_SERVICE`) và các giữ chỗ tạm thời (`AppointmentHold`).
- **FR-03 — Đặt lịch cá nhân và đặt lịch nhóm**: Hỗ trợ đặt 1 người (có thể chọn KTV cụ thể hoặc giới tính KTV) và đặt nhóm $\ge 2$ người (hệ thống tự động phân công các KTV riêng biệt, không cho phép chỉ định một KTV duy nhất cho cả nhóm).
- **FR-04 — Kiểm tra điều kiện và chống trùng lịch**: Từ chối đặt lịch nếu khách hàng nằm trong NG List (`CustomerRestriction` đang hoạt động) hoặc đã có lịch hẹn trùng khung giờ trên cùng số điện thoại (bao gồm các biến thể đầu số `+84` / `84` / `0`).
- **FR-05 — Quản lý vòng đời lịch hẹn & thanh toán**: Hỗ trợ các trạng thái `Booked` → `CheckedIn` → `IN_SERVICE` → `CheckedOut` (hoặc `Booked` → `Cancelled` / `NO_SHOW`); theo dõi hủy muộn (`late_cancel`); hỗ trợ thanh toán tiền mặt, QR SePay với giữ chỗ nguyên tử (`AppointmentHold`) và hóa đơn chi tiết.
- **FR-06 — Chương trình khách hàng thân thiết & Gói thành viên**: Tự động tích điểm và nâng hạng (`Silver`, `Gold`, `Platinum`) khi hoàn tất thanh toán; cho phép đổi điểm giảm giá; hỗ trợ mua và sử dụng gói liệu trình định kỳ (`MembershipPackage`).
- **FR-07 — Trợ lý Chatbot AI & RAG**: Hỗ trợ hội thoại đặt/sửa/hủy lịch qua ngôn ngữ tự nhiên tiếng Việt/Anh, nút chọn tương tác có kiểu dữ liệu rõ ràng (`choices`), nhập liệu giọng nói trên trình duyệt (`useVoice`), và hỏi đáp chính sách spa qua RAG có trích dẫn nguồn.

## 2.3. Yêu cầu phi chức năng (Non-Functional Requirements)

- **NFR-01 — Toàn vẹn dữ liệu đồng thời (Concurrency Safety)**: Ngăn chặn đặt trùng KTV cuối cùng hoặc giường cuối cùng khi có nhiều yêu cầu đồng thời bằng khóa giao dịch cơ sở dữ liệu (`BEGIN IMMEDIATE` trên SQLite hoặc khóa dòng trên PostgreSQL).
- **NFR-02 — Bảo mật và Kiểm soát truy cập**:
  - Khách hàng chỉ xem/sửa/hủy lịch sau khi xác thực số điện thoại qua token ngắn hạn (30 phút); mã OTP có thời hạn 5 phút và được băm trước khi lưu Redis.
  - Quản trị viên và KTV sử dụng JWT phân quyền (`@admin_required`, `@therapist_required`).
  - Phiên chatbot ẩn danh được bảo vệ bằng khóa bí mật phiên (`Authorization: Bearer <session_secret>`).
- **NFR-03 — Tính bất biến của thao tác ghi (Idempotency)**: Các thao tác tạo, sửa, hủy lịch và tạo thanh toán hỗ trợ khóa `idempotency_key` để tránh tạo trùng bản ghi khi mạng chậm hoặc người dùng gửi lại yêu cầu.
- **NFR-04 — Song ngữ và Trải nghiệm người dùng**: Giao diện mặc định tiếng Việt, chuyển đổi linh hoạt sang tiếng Anh mà không làm sai lệch giá trị chuẩn hóa lưu trong cơ sở dữ liệu.

## 2.4. Quy tắc nghiệp vụ cốt lõi

1. **Mỗi khách hàng trong một đơn đặt lịch** chọn tối thiểu 1 dịch vụ chính (`main`) và 0 hoặc nhiều dịch vụ bổ sung (`addon`); tổng thời lượng các dịch vụ đã chọn quyết định `end_time` của lịch hẹn.
2. **Tính khả dụng lạc quan (Optimistic Availability)**: Danh sách khung giờ hiển thị là ảnh chụp tại thời điểm truy vấn; tính khả dụng cuối cùng được kiểm tra lại nguyên tử khi ghi nhận đặt lịch hoặc tạo `AppointmentHold`.
3. **Năng lực phục vụ tại thời điểm $t$**:
   $$\text{Sức chứa khả dụng} = \min(\text{Số KTV đủ điều kiện đang rảnh}, \; \text{Số giường đang rảnh})$$
4. **Phân công KTV tự động**: Ưu tiên các KTV đủ chứng chỉ (`therapist_courses`), có ca làm việc bao phủ toàn bộ khoảng thời gian đặt lịch, sắp xếp theo tổng số phút đã phục vụ trong ngày tăng dần để cân bằng tải.
5. **Chỉnh sửa và Hủy lịch**: Khách hàng chỉ có thể sửa hoặc hủy lịch khi trạng thái là `Booked`; hủy sát giờ hẹn vượt ngưỡng quy định sẽ đánh dấu cờ `late_cancel = True`.
