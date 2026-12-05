# Chương 5: Kiến trúc Chatbot AI và Hệ thống RAG

## 5.1. Kiến trúc Xử lý Hội thoại (FastAPI Chatbot)

Dịch vụ Chatbot (`chatbot/`) được thiết kế theo kiến trúc hướng trạng thái (stateful conversation over stateless HTTP) kết hợp giữa **phân loại xác định (deterministic routing)** và **trích xuất ngôn ngữ tự nhiên bằng LLM (tùy chọn qua `CHATBOT_OPENAI_API_KEY`)**:

```mermaid
flowchart TD
    IN["POST /chat (message / choice, session_id)"] --> AUTH["Kiểm tra Bearer session_secret"]
    AUTH --> STATE["Tải ConversationState từ Redis (RedisSessionStore)"]
    STATE --> LANG["Nhận diện ngôn ngữ vi / en (language.py)"]
    LANG --> INQ{"Câu hỏi thông tin / FAQ?<br/>(inquiries.py)"}
    INQ -->|Có| RAG["Truy vấn Flask hoặc pgvector RAG<br/>(không làm thay đổi bản nháp đặt lịch)"]
    INQ -->|Không| EXT["Trích xuất ý định, chi tiết & chỉnh sửa<br/>(intent_extractor.py, draft_changes.py)"]
    EXT --> PLAN["Lập kế hoạch bước tiếp theo<br/>(planner.py)"]
    PLAN --> TOOL["Điều phối công cụ Flask API<br/>(tool_orchestrator.py → gateway/client.py)"]
    TOOL --> GATE{"Thao tác ghi<br/>(Tạo / Sửa / Hủy)?"}
    GATE -->|Chưa xác nhận| ASK["Trả về bản tóm tắt & nút xác nhận<br/>(PendingAction)"]
    GATE -->|Đã xác nhận| EXEC["Gọi API Flask kèm idempotency_key"]
    RAG --> RESP["Sinh phản hồi & nút chọn có kiểu<br/>(response_generator.py, chat_choices.py)"]
    ASK --> RESP
    EXEC --> RESP
    RESP --> SAVE["Lưu ConversationState vào Redis"]
```

### Các thành phần cốt lõi
1. **Quản lý phiên (`chatbot/session/store.py`)**: Lưu trữ `ConversationState` (chứa `BookingContext`, `PendingAction`, `InformationContext`, lịch sử hội thoại và ngôn ngữ) trong Redis. Mỗi phiên ẩn danh mới nhận một `session_secret` để ngăn truy cập chéo phiên.
2. **Định tuyến câu hỏi thông tin (`chatbot/conversation/inquiries.py`)**: Xử lý các câu hỏi về chi nhánh, dịch vụ, KTV hoặc chính sách spa mà không làm mất bản nháp đặt lịch đang thực hiện.
3. **Trích xuất và Chỉnh sửa bản nháp (`intent_extractor.py`, `booking_details.py`, `draft_changes.py`)**: Hỗ trợ người dùng nhập nhiều thông tin trong một câu hoặc quay lại chỉnh sửa chi nhánh, dịch vụ, ngày, giờ, số khách ngay giữa hội thoại.
4. **Cổng xác nhận bắt buộc (Confirmation Gate)**: Chatbot tuyệt đối không gọi các endpoint ghi (`POST /api/bookings`, `PATCH /api/bookings/{id}`, `PATCH /api/bookings/{id}/cancel`) khi chưa có `PendingAction` hợp lệ và sự xác nhận rõ ràng từ người dùng. Mọi yêu cầu tạo lịch từ chatbot đều kèm `idempotency_key` để chống tạo trùng.
5. **Lựa chọn tương tác có kiểu (`chatbot/app/chat_choices.py`)**: Trả về các nút chọn có cấu trúc (`shop`, `service`, `addon`, `date`, `time`, `therapist`, `confirm`) giúp giao diện hiển thị thẻ trực quan thay vì chỉ dựa vào nhập văn bản.

## 5.2. Kiến trúc RAG (Retrieval-Augmented Generation)

Hệ thống RAG chịu trách nhiệm trả lời các câu hỏi về chính sách spa, quy định hủy lịch, gói thành viên và câu hỏi thường gặp từ các tài liệu Markdown trong `docs/knowledge/`:

1. **Lập chỉ mục ngoại tuyến (`chatbot/scripts/index_knowledge_base.py`)**:
   - Đọc các tệp Markdown song ngữ (`faq.md`, `faq_vi.md`, `policies.md`, `policies_vi.md`, `packages.md`, `packages_vi.md`, `branches.md`, `branches_vi.md`, `services.md`, `services_vi.md`) qua `document_loader.py`.
   - Chia đoạn văn bản theo kích thước cấu hình (`CHATBOT_CHUNK_SIZE=500`, `CHATBOT_CHUNK_OVERLAP=50` trong `chunking.py`) kèm tiêu đề mục để trích dẫn.
   - Tạo vector nhúng 384 chiều bằng mô hình **`all-MiniLM-L6-v2`** (`embedding_service.py`) và lưu vào bảng vector trên **PostgreSQL (`pgvector_store.py`)**.
2. **Truy xuất và Cổng kiểm chứng bằng chứng (`knowledge_service.py`, `answering.py`)**:
   - Chuẩn hóa truy vấn (`query_normalization.py`) và tìm kiếm `top_k = 5` đoạn có độ tương đồng $\ge 0.35$.
   - **Cổng kiểm chứng (Evidence Gate)**: Kiểm tra xem đoạn trích tìm được có thực sự trả lời câu hỏi hay không. Nếu có `CHATBOT_OPENAI_API_KEY`, LLM tổng hợp câu trả lời ngắn gọn kèm trích dẫn nguồn; nếu không có khóa LLM, hệ thống trả về trực tiếp đoạn trích kèm trích dẫn; nếu không đủ bằng chứng, chatbot từ chối suy đoán (abstention).
   - Các thông tin biến động theo thời gian thực (giá hiện hành, giờ mở cửa, giờ trống) luôn được truy vấn trực tiếp từ Flask API thay vì đọc từ tài liệu tĩnh.

## 5.3. Nhập liệu giọng nói trên trình duyệt và Phạm vi Voice Agent

- **Đã triển khai**: Thành phần `useVoice.ts` (`spa-booking-frontend/lib/hooks/useVoice.ts`) tích hợp trong `ChatWidget` sử dụng Web Speech API của trình duyệt để chuyển giọng nói thành văn bản và gửi vào luồng `POST /chat`.
- **Chưa triển khai**: Mô-đun tổng đài gọi điện tự động qua Twilio/GPT-4o (`spa-booking-api/app/blueprints/voice_booking/`) mới chỉ dừng ở khung route phác thảo, chưa có logic xử lý hội thoại thoại thời gian thực.
