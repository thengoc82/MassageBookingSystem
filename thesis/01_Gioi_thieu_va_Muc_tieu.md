# Chương 1: Giới thiệu và Mục tiêu Đề tài

## 1.1. Đặt vấn đề

Trong lĩnh vực dịch vụ chăm sóc sức khỏe và spa massage, việc quản lý lịch hẹn thủ công qua điện thoại hoặc sổ sách thường phát sinh nhiều hạn chế: dễ xảy ra trùng lịch kỹ thuật viên (KTV) hoặc trùng giường dịch vụ vào giờ cao điểm, khó kiểm soát ca làm việc theo chi nhánh, thiếu cơ chế chặn khách hàng vi phạm (NG List) và không có công cụ tự động hóa tư vấn dịch vụ ngoài giờ hành chính.

Đề tài **Hệ thống Đặt lịch Massage Tích hợp Chatbot AI (AI Massage Booking System)** được xây dựng nhằm giải quyết các bài toán trên thông qua một kiến trúc web hiện đại kết hợp giữa giao diện đặt lịch trực quan, máy chủ nghiệp vụ đảm bảo tính toàn vẹn dữ liệu đồng thời (concurrency-safe) và trợ lý ảo AI hỗ trợ hội thoại song ngữ (tiếng Việt và tiếng Anh).

## 1.2. Mục tiêu đề tài

1. **Xây dựng hệ thống đặt lịch đa chi nhánh đầy đủ nghiệp vụ**: Cho phép khách hàng tra cứu chi nhánh (`Shop`), dịch vụ chính (`main`) và dịch vụ bổ sung (`addon`), xem lịch trống theo thời gian thực (Gantt chart), đặt lịch cá nhân hoặc theo nhóm và quản lý lịch hẹn qua xác thực số điện thoại.
2. **Đảm bảo tính nhất quán tài nguyên đồng thời**: Tính toán sức chứa dựa trên đồng thời **KTV đạt chuẩn chuyên môn đang trong ca làm việc** và **số giường khả dụng (`Bed`)**; áp dụng khóa giao dịch nguyên tử khi ghi nhận đặt lịch và giữ chỗ tạm thời (`AppointmentHold`) trong quá trình thanh toán QR.
3. **Tích hợp thanh toán, khách hàng thân thiết và gói thành viên**: Hỗ trợ thu tiền mặt tại quầy, đối soát chuyển khoản VietQR qua webhook **SePay** (`POST /api/payments/sepay`), tích điểm/nâng hạng thành viên (`Silver`, `Gold`, `Platinum`), liên kết nhiều số điện thoại và quản lý gói dịch vụ định kỳ (`MembershipPackage`).
4. **Phát triển Chatbot AI an toàn nghiệp vụ**: Xây dựng dịch vụ hội thoại sử dụng FastAPI kết hợp trích xuất ý định, lập kế hoạch, điều phối công cụ gọi API Flask và cơ chế **cổng xác nhận bắt buộc (confirmation gate)** trước mọi thao tác ghi dữ liệu, đồng thời tích hợp kỹ thuật **RAG (Retrieval-Augmented Generation)** trên PostgreSQL `pgvector` để trả lời câu hỏi chính sách có trích dẫn nguồn.

## 1.3. Phạm vi hệ thống: Đã triển khai và Đề xuất mở rộng

Bảng dưới đây phân tách rõ các tính năng **đã triển khai trong mã nguồn** và các hạng mục **đề xuất hoặc đang hoàn thiện cho môi trường triển khai thực tế**:

| Nhóm chức năng | Trạng thái trong mã nguồn | Ghi chú kỹ thuật |
| --- | --- | --- |
| Đặt lịch Web, Gantt KTV, kiểm tra NG List, sửa/hủy lịch | **Đã triển khai** | Next.js + Flask REST API + SQLAlchemy |
| Xác thực khách hàng bằng mã 6 chữ số qua SĐT | **Đã triển khai cho môi trường phát triển** | Sinh mã qua Redis (`terminal` provider khi `FLASK_ENV=development`); môi trường production trả về `503` cho tới khi tích hợp nhà cung cấp SMS/OTP. |
| Thanh toán tiền mặt & đối soát VietQR SePay | **Đã triển khai** | Hỗ trợ `POST /api/payments/sepay` (khi cấu hình `SEPAY_API_KEY`) và endpoint mô phỏng (`/payment/simulate`, `/payments/webhook`) cho kiểm thử cục bộ. |
| Khách hàng thân thiết, gói thành viên, liên kết SĐT | **Đã triển khai** | Quản lý đầy đủ ở API và giao diện Admin/Khách hàng. |
| Chatbot AI đa lượt & RAG `pgvector` | **Đã triển khai** | Hỗ trợ tiếng Việt/Anh, nhập liệu giọng nói trên trình duyệt (`useVoice.ts`). |
| Tổng đài đặt lịch qua điện thoại (Twilio + GPT-4o Voice Agent) | **Đề xuất / Chưa triển khai** | Chỉ có khung route `app/blueprints/voice_booking/` ở mức phác thảo; không thuộc luồng hoạt động hiện tại. |
| Điều chuyển nhân sự liên chi nhánh | **Đã loại bỏ** | Đã gỡ bỏ khỏi API và giao diện vận hành; chỉ còn bảng `staff_transfers` trong migration lịch sử. |
