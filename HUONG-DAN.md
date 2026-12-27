# Hướng dẫn dùng PocketDeck

Tải hai file ở trang [Bản phát hành](https://github.com/HienPhuong99/PocketDeck/releases/latest): file `.zip` cho máy tính, file `.apk` cho điện thoại.

## 1. Cài đặt

**Máy tính (Windows 10 trở lên):** giải nén file `.zip`, mở `PocketDeck.exe`. Windows hỏi về tường lửa thì chọn *Cho phép* với mạng riêng.

**Điện thoại (Android 8 trở lên):**
1. Chép file `.apk` sang điện thoại và mở nó để cài. Đang có bản cũ mà máy báo lỗi chữ ký thì gỡ bản cũ trước.
2. Mở PocketDeck, bấm dòng *Bấm để bật Trợ năng*, rồi bật **PocketDeck**. Quyền này cho máy tính chạm và gõ trên điện thoại.
   - Android 13 trở lên có thể ẩn mục này. Khi đó vào *Cài đặt > Ứng dụng > PocketDeck > dấu ⋮ > Cho phép cài đặt bị hạn chế*, rồi bật lại.

## 2. Chiếu và điều khiển điện thoại

1. Hai máy dùng chung Wi-Fi.
2. Trên điện thoại, bấm **Chia sẻ màn hình**.
3. Trên máy tính, bấm **Kết nối điện thoại**. Chọn điện thoại trong *Thiết bị tìm thấy*, hoặc nhập ID, rồi nhập mật khẩu 6 số và bấm **Kết nối**.

Trên cửa sổ điện thoại: chuột trái để chạm và vuốt, con lăn để cuộn, chuột phải để quay lại, gõ phím như bình thường. Nút `≡` mở menu.

Mật khẩu đổi mỗi lần mở app. Muốn giữ nguyên một mật khẩu thì đặt *Mật khẩu cố định* trong *Cài đặt* của điện thoại.

## 3. Gửi file và trò chuyện

- **Từ máy tính:** kéo file thả vào cửa sổ điện thoại, hoặc bấm **Tệp** (`Ctrl+F`) để mở hai ngăn, chọn file rồi bấm **Gửi sang** hay **Tải về**.
- **Từ điện thoại:** mở mục **Tệp**, chọn file rồi bấm **Gửi sang máy kia** hay **Tải về máy này**.
- **Với iPhone hoặc máy không cài app:** trên điện thoại Android, mở **Tệp > Trình duyệt**, bật công tắc, rồi quét mã QR.

Mất mạng giữa chừng thì lần gửi sau nối tiếp phần còn dở. File nhận xong được kiểm tra đúng từng byte.

## 4. Dùng khi hai máy ở xa nhau

PocketDeck không có máy chủ riêng. Hai máy ở hai mạng khác nhau cần một mạng riêng ảo; [Tailscale](https://tailscale.com/download) là loại dễ cài và có gói miễn phí.

1. Cài Tailscale trên cả máy tính và điện thoại, đăng nhập **cùng một tài khoản**, rồi bật nó.
2. Mở lại PocketDeck. Dưới ID có thêm dòng **Ở xa: 100.x.x.x**.
3. Trên máy tính, nhập địa chỉ *Ở xa* của điện thoại vào ô *ID đối tác*, rồi nhập mật khẩu như thường. ID 9 số chỉ dùng được khi chung Wi-Fi.

Nếu bị giật, giảm *Độ nét* và *Băng thông* trong *Cài đặt* của điện thoại. Không mở cổng 7200 trên router ra Internet.

## 5. Dùng cáp USB, không cần cài app

1. Trên điện thoại, vào *Cài đặt > Giới thiệu điện thoại*, chạm 7 lần vào *Số bản dựng*. Sau đó vào *Tuỳ chọn nhà phát triển*, bật **Gỡ lỗi USB**.
2. Cắm cáp, bấm *Cho phép* trên điện thoại.
3. Trên máy tính, bấm **Cài app lên điện thoại**. Ở đó có nút **Chiếu và điều khiển**, nút cài app, và nút **Dùng qua Wi-Fi, không cần cáp**.

Chỉ cách này mới dùng được: mở ứng dụng trong màn hình phụ, xem máy ảnh điện thoại (Android 12 trở lên), tắt màn hình điện thoại mà vẫn chiếu, và chép ảnh mới.

## 6. Nhận màn hình iPhone trên Android

1. iPhone và máy Android dùng chung Wi-Fi.
2. Trên PocketDeck Android, mở mục **AirPlay** và bật công tắc.
3. Trên iPhone, mở *Trung tâm điều khiển > Phản chiếu màn hình*, chọn tên máy Android.

## 7. Cho AI dùng điện thoại

AI đọc chữ và nút trên màn hình, rồi chạm, vuốt, gõ giúp bạn. Điện thoại cần bật Trợ năng; chỉ khi AI cần xem hình mới phải *Chia sẻ màn hình*.

1. Trên điện thoại, đặt *Mật khẩu cố định* trong *Cài đặt*.
2. Với Claude Code, chạy lệnh này trên máy tính, thay đường dẫn, địa chỉ IP và mật khẩu của bạn:

```bat
claude mcp add pocketdeck -e POCKETDECK_HOST=192.168.1.20 -e POCKETDECK_PASSWORD=matkhau -- "C:\PocketDeck\PocketDeck.exe" --mcp
```

Chữ và hình trên màn hình điện thoại được gửi cho nhà cung cấp AI bạn dùng. AI được dặn phải hỏi trước khi gửi, mua hay xoá, nhưng vẫn có thể nhầm: hãy nhìn khi nó làm.

## 8. Khi gặp trục trặc

- **Không thấy điện thoại trong danh sách:** kiểm tra hai máy có chung Wi-Fi không; mạng dành cho khách thường chặn. Vẫn không được thì nhập địa chỉ ở dòng *Cùng Wi-Fi*.
- **Thấy hình nhưng không bấm được:** bật Trợ năng cho PocketDeck trên điện thoại.
- **Phím Enter không có tác dụng:** Android 10 trở xuống không cho app gửi Enter vào ô một dòng. Hãy bấm nút trên màn hình.
