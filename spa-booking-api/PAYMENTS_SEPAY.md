# Thanh toán thật qua SePay

Có **hai cách** để đơn được xác nhận. Cách A không cần tunnel/domain nên đồng đội chạy local dùng được ngay.

## Cách A (khuyên dùng khi chạy local): nút "Tôi đã chuyển khoản - kiểm tra"

Khách chuyển khoản xong bấm nút này, API gọi SePay **đúng một lần** để lấy các giao dịch mới nhất, khớp mã `BK…`/`PK…` + số tiền rồi tự xác nhận đơn. Không có tiến trình nền.

Mỗi người chạy API trên máy mình chỉ cần thêm vào `spa-booking-api/.env` (không commit):

```
SEPAY_API_TOKEN=<token chỉ-đọc, lấy ở my.sepay.vn > API Access>
SEPAY_ACCOUNT_NUMBER=<số tài khoản ngân hàng đã liên kết SePay>
```

Token là bí mật: chủ dự án gửi riêng cho đồng đội, không đưa lên git hay nhóm công khai. Không có `SEPAY_API_TOKEN` thì nút báo lỗi "chưa bật".
API chỉ gọi SePay tối đa 1 lần / 3 giây, bấm liên tục cũng không bị chặn.

## Cách B: webhook (cần URL public)

Tiền khách chuyển vào tài khoản ngân hàng → SePay gọi webhook về API → đơn tự chuyển sang **đã thanh toán**.

```
Khách chuyển khoản ──► Ngân hàng ──► SePay ──► POST <URL tunnel>/api/payments/sepay ──► API trên MÁY CHỦ
```

## Nguyên tắc: cả nhóm dùng CHUNG một API

SePay chỉ gọi về **một URL duy nhất**, và máy chạy local thì SePay không gọi tới được nếu không có tunnel. Vì vậy:

- **Một người (gọi là "máy chủ")** chạy API + tunnel, giữ key SePay và là nơi nhận webhook.
- **Mọi người còn lại không cần cài cloudflared, không cần tài khoản SePay, không cần key.**
  Họ chỉ trỏ frontend vào URL tunnel của máy chủ (mục 2).
- Nếu ai đó tự chạy API trên máy mình thì đơn của họ **không** được SePay xác nhận. Khi đó dùng chế độ giả lập (mục 4).

## 1. Dành cho "máy chủ" (chủ dự án)

### 1.1 Cấu hình `.env` của API (file này không có trong git)

```
SEPAY_API_KEY=<chuỗi bí mật, tự đặt>
SEPAY_ACCOUNT_NUMBER=<số tài khoản ngân hàng đã liên kết SePay>
```

### 1.2 Mỗi lần demo, chạy 2 cửa sổ terminal

Terminal 1, chạy API (cổng 5000):

```powershell
cd spa-booking-api
.\venv\Scripts\python.exe run.py
```

Terminal 2, mở tunnel (cài một lần: `winget install Cloudflare.cloudflared`):

```powershell
cloudflared tunnel --url http://localhost:5000
```

Terminal 2 sẽ in ra địa chỉ dạng `https://xxxx-xxxx-xxxx.trycloudflare.com`. Đó là **URL tunnel**.

> Nếu gõ `cloudflared` báo không nhận ra lệnh: mở terminal mới, hoặc dùng
> `& "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --url http://localhost:5000`

### 1.3 Cập nhật webhook trên SePay (mỗi lần URL tunnel đổi)

URL tunnel nhanh **đổi mỗi lần chạy lại cloudflared**, nên mỗi lần phải sửa lại:

1. https://my.sepay.vn → **Tích hợp Webhooks** → sửa webhook của dự án.
2. **Gọi đến URL:** `<URL tunnel>/api/payments/sepay`
3. Các trường còn lại giữ nguyên:

| Trường | Giá trị |
|---|---|
| Kiểu chứng thực | **API Key** (đúng chuỗi `SEPAY_API_KEY`) |
| Sự kiện | Có tiền vào |
| Dùng để xác thực thanh toán | Bật |
| Chỉ gửi khi có mã thanh toán | **Tắt** (code tự tìm mã `BK…`/`PK…` trong nội dung chuyển khoản) |
| Content type | `application/json` |

### 1.4 Kiểm tra nhanh (không ghi dữ liệu)

```powershell
curl.exe -X POST <URL tunnel>/api/payments/sepay -H "Content-Type: application/json" -d "{}"
# kỳ vọng: 401 Invalid API key  → endpoint đang bật và tunnel thông
```

### 1.5 Gửi URL tunnel cho cả nhóm

Gửi `<URL tunnel>` (không phải key) vào nhóm chat để mọi người đặt vào frontend. Mỗi lần chạy lại tunnel, gửi URL mới.

Giữ cả hai terminal mở suốt lúc cả nhóm test. Tắt máy hoặc tắt tunnel là thanh toán dừng.

## 2. Dành cho đồng đội

Không cài thêm gì. Trong `spa-booking-frontend/.env.local`:

```
NEXT_PUBLIC_API_URL=<URL tunnel>/api
```

Ví dụ: `NEXT_PUBLIC_API_URL=https://xxxx-xxxx-xxxx.trycloudflare.com/api`

Rồi **chạy lại frontend** (Next.js chỉ đọc biến môi trường lúc khởi động). Khi máy chủ đổi URL tunnel, sửa lại dòng này và chạy lại.

Lúc này đồng đội **không** chạy API local nữa, vì dùng API của máy chủ (dữ liệu và đơn hàng nằm chung trên máy chủ).

## 3. Cách test thanh toán thật

1. Tạo đơn đặt lịch hoặc mua gói, chọn QR/chuyển khoản. Đơn có mã dạng `BK20261205xxxx` hoặc `PK20261205xxxx`.
2. Chuyển **đúng số tiền** vào tài khoản đã liên kết, nội dung chứa mã đơn.
3. Vài giây sau đơn tự chuyển sang đã thanh toán.

Giao dịch không khớp đơn nào (sai mã, sai số tiền) được lưu ở bảng `bank_transactions` với kết quả `unmatched` hoặc `amount_mismatch` để admin xử lý tay.

## 4. Tự chạy API riêng, không dùng SePay thật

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

- `SEPAY_API_KEY` chỉ nằm trên máy chủ, **không commit, không gửi vào chat/nhóm công khai**.
  Ai có key đều giả được thông báo "đã nhận tiền" và xác nhận đơn miễn phí.
- URL tunnel thì chia sẻ trong nhóm được, nhưng ai biết URL đều gọi được API của bạn, nên đừng đăng công khai.
- Nghi ngờ lộ key: đổi key mới trên SePay và cập nhật `.env` của máy chủ.
