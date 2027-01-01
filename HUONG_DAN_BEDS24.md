# Kết nối Beds24: các bước cần làm

**Trạng thái:** code đã viết xong và đã có trên `main`, nhưng **chưa thử với tài khoản Beds24 thật**.

App chỉ nhận booking **từ Beds24 về**. Phòng bán tại quầy không tự đóng trên Beds24, nên phải chỉnh tồn phòng bên đó bằng tay để tránh đặt trùng.

## Các bước

- [ ] **1. Chuẩn bị app.** Chạy `setup.bat` một lần.

- [ ] **2. Đăng ký Beds24** (dùng thử 14 ngày, sau đó trả phí) và tạo khách sạn Parkside Sunline Hotel.

- [ ] **3. Tạo hạng phòng** trên Beds24, đặt giá và số phòng.
  Tên hạng phòng phải **trùng với app** (không phân biệt hoa thường). App hiện có `Standard`, `Deluxe`, `Suite`; báo cáo ghi `Superior`, `Deluxe`, `Executive`. Nếu muốn theo báo cáo, đổi tên ở màn hình **Loại phòng** của app.

- [ ] **4. Tạo invite code** trên Beds24: **Settings → Marketplace → API**, chọn quyền đọc:
  `bookings`, `bookings-personal`, `bookings-financial`, `properties`.
  Mã hết hạn sau 24 giờ, và không đổi được quyền sau khi tạo.

- [ ] **5. Kết nối.** Lấy ID khách sạn (property ID) trên Beds24, rồi chạy:

  ```
  cd backend
  .venv\Scripts\python manage.py beds24_connect <ID khách sạn> <invite code>
  ```

  Kết quả đúng: hiện `Connected`, mỗi hạng phòng có chữ `OK`, kèm địa chỉ và header bí mật cho webhook.
  Nếu hạng phòng báo `no room type of this name here`, sửa tên cho trùng rồi chạy lại lệnh, **không cần invite code**:
  `.venv\Scripts\python manage.py beds24_connect <ID khách sạn>`

  Không gửi invite code hay header bí mật cho người khác, không đưa vào git.

- [ ] **6. Thử đồng bộ.** Tạo một booking thử trên Beds24 (ngày đến trong tương lai). Trong app, đăng nhập admin, vào **Kết nối OTA → Đồng bộ ngay**.
  Kiểm tra booking hiện ở **Đặt phòng** và chuông báo. Sau đó sửa ngày, rồi hủy trên Beds24, đồng bộ lại và kiểm tra.
  Nếu không thấy, xem **Nhật ký đồng bộ** và **Xung đột đặt phòng**.

- [ ] **7. Tự động đồng bộ.** Chạy `start_periodic.bat` (hoặc `start.bat`): app kéo booking 15 phút một lần.

## Webhook (làm sau, để nhận booking ngay)

Cần một địa chỉ HTTPS công khai trỏ về app.

> **Chưa được mở app ra Internet với cấu hình hiện tại:** chế độ DEBUG đang bật và mật khẩu mẫu (`admin123`, `staff123`) vẫn dùng được. Phải tắt DEBUG, đặt `SECRET_KEY` mới, thêm tên miền vào `ALLOWED_HOSTS` và đổi mật khẩu trước. Khi đặt `SECRET_KEY` mới, phải giữ `FIELD_ENCRYPTION_KEY` bằng khóa đang dùng, nếu không sẽ không đọc được số CCCD/hộ chiếu đã lưu.

Sau khi đã an toàn, trên Beds24 vào **Settings → Properties → Access → Booking webhook**:

| Mục | Giá trị |
|---|---|
| Version | 2 |
| URL | `https://<địa chỉ công khai>/api/ota/beds24/` |
| Custom header | `X-Webhook-Key: <giá trị do lệnh ở bước 5 in ra>` |

Webhook của Beds24 đang ở giai đoạn thử nghiệm, nên vẫn để bước 7 chạy song song.

## Tài liệu

- Đặc tả API: https://beds24.com/api/v2/apiV2.yaml
- Wiki API V2: https://wiki.beds24.com/index.php/Category:API_V2
