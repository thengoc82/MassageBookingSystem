# Thanh toán thật qua SePay

Tiền khách chuyển vào tài khoản ngân hàng → SePay gọi webhook về API → đơn tự chuyển sang **đã thanh toán**.

```
Khách chuyển khoản ──► Ngân hàng ──► SePay ──► POST https://<API_DOMAIN>/api/payments/sepay ──► API xác nhận đơn
```

## Quan trọng: cả team dùng CHUNG một API

SePay chỉ gọi về **một URL duy nhất**. Vì vậy:

- Chỉ **một máy chủ API** (domain của chủ dự án) nhận webhook và giữ key SePay.
- **Đồng đội không cần cài cloudflared/ngrok, không cần tài khoản SePay, không cần key.**
  Họ chỉ trỏ frontend vào API chung (xem mục 2).
- Nếu mỗi người tự chạy API trên máy mình, SePay vẫn chỉ báo về server chung nên đơn của họ **không được xác nhận**. Khi đó dùng chế độ giả lập (mục 4).

## 1. Dành cho chủ dự án: cấu hình server

Đặt các biến sau trong **cài đặt môi trường của server** (hoặc file `.env` trên server). **Không commit** file `.env`.

```
SEPAY_API_KEY=<chuỗi bí mật, tự đặt>
SEPAY_ACCOUNT_NUMBER=<số tài khoản ngân hàng đã liên kết SePay>
```

Trên https://my.sepay.vn → *Tích hợp Webhooks* → *Thêm webhooks*:

| Trường | Giá trị |
|---|---|
| Gọi đến URL | `https://<API_DOMAIN>/api/payments/sepay` |
| Kiểu chứng thực | **API Key** (đúng chuỗi `SEPAY_API_KEY`) |
| Sự kiện | Có tiền vào |
| Tài khoản | tài khoản đã liên kết |
| Dùng để xác thực thanh toán | Bật |
| Chỉ gửi khi có mã thanh toán | **Tắt** (code tự tìm mã `BK…`/`PK…` trong nội dung chuyển khoản) |
| Content type | `application/json` |

Khởi động lại API sau khi đổi biến môi trường. Thiếu `SEPAY_API_KEY` thì endpoint trả 404.

Kiểm tra nhanh (không ghi dữ liệu):

```powershell
curl.exe -X POST https://<API_DOMAIN>/api/payments/sepay -H "Content-Type: application/json" -d "{}"
# kỳ vọng: 401 Invalid API key  → endpoint đang bật
```

> Chưa có domain? Có thể tạm dùng tunnel trên máy chủ chung:
> `cloudflared tunnel --url http://localhost:5000`. URL tunnel nhanh **đổi mỗi lần chạy lại** nên phải sửa lại trên SePay.

## 2. Dành cho đồng đội: dùng API chung

Chỉ cần trỏ frontend vào API chung. Trong `spa-booking-frontend/.env.local`:

```
NEXT_PUBLIC_API_URL=https://<API_DOMAIN>/api
```

Rồi chạy lại frontend. Không cần cài thêm gì khác.

## 3. Cách test thanh toán thật

1. Tạo đơn đặt lịch hoặc mua gói, chọn QR/chuyển khoản. Đơn có mã dạng `BK20261205xxxx` hoặc `PK20261205xxxx`.
2. Chuyển **đúng số tiền** vào tài khoản đã liên kết, nội dung chứa mã đơn.
3. Vài giây sau đơn tự chuyển sang đã thanh toán.

Giao dịch không khớp đơn nào (sai mã, sai số tiền) được lưu ở bảng `bank_transactions` với kết quả `unmatched` hoặc `amount_mismatch` để admin xử lý tay.

## 4. Chạy API riêng trên máy mình (không dùng SePay thật)

Dùng endpoint giả lập có sẵn. Trong `.env` của bạn:

```
PAYMENT_WEBHOOK_SECRET=<chuỗi bất kỳ>
```

Giả lập một khoản tiền vào:

```powershell
curl.exe -X POST http://localhost:5000/api/payments/webhook `
  -H "Content-Type: application/json" -H "X-Webhook-Secret: <chuỗi bất kỳ>" `
  -d "{\"reference\":\"BK20261205xxxx\",\"amount\":300000}"
```

## 5. Bảo mật

- `SEPAY_API_KEY` chỉ nằm trên server, **không commit, không gửi vào chat/nhóm công khai**.
  Ai có key đều giả được thông báo "đã nhận tiền" và xác nhận đơn miễn phí.
- Nghi ngờ lộ key: đổi key mới trên SePay, cập nhật lại biến môi trường trên server.
