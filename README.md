# PocketDeck

> **Chiếu màn hình, điều khiển từ xa, nhận AirPlay từ iPhone và Truyền File 2 chiều + Chat kiểu UltraViewer** cho **Android & Windows** — lấy cảm hứng từ [PocketPane](https://github.com/HienPhuong99/pocketpane) nhưng được thiết kế trọn bộ cho hệ sinh thái Android và Windows.

---

## Điểm nổi bật

PocketDeck cung cấp **cả 2 phiên bản đầy đủ** trong cùng một kho mã nguồn, nói chuyện trực tiếp với nhau qua giao thức ghép kênh bảo mật **DeckLink v2 (`AES-256-GCM`)**:

| Tính năng | PocketDeck for Windows (`windows/`) | PocketDeck for Android (`android/`) |
| :--- | :---: | :---: |
| **Cửa sổ nổi hình điện thoại** (tự xoay dọc/ngang, ghim trên cùng, PiP) | Có (`PhoneWindow` không viền) | Có (`ViewerActivity` + Picture-in-Picture) |
| **Kết nối ID 9 số + Mật khẩu 6 số kiểu UltraViewer** | Có (Máy khách & Máy chủ) | Có (Máy chủ chia sẻ & Máy khách điều khiển) |
| **Truyền File 2 ngăn + Chat trực tiếp kiểu UltraViewer** | Có (`FileTransferWindow`, `Ctrl+F`) | Có (`FileTransferTab` 2 ngăn + Hàng đợi + Chat) |
| **Kiểm tra toàn vẹn SHA-256 & Tự nối tiếp file dở (`.pocketdeck.part`)** | Có (khối `256 KiB`) | Có (khối `256 KiB`) |
| **Kết nối qua USB / Wireless Debugging không cần cài app trước** | Có (`ADB` + `scrcpy-server` v5.0.1) | Hỗ trợ nhận lệnh từ Windows |
| **Cài APK sang điện thoại 1 chạm qua cáp USB** | Có (`SetupWizard` nhúng sẵn APK) | File APK dựng sẵn tại [Bản phát hành](https://github.com/HienPhuong99/PocketDeck/releases/latest) |
| **Đầu nhận phản chiếu iPhone / iPad (AirPlay Receiver + FairPlay SAP)** | Đã có trên [PocketPane](https://github.com/HienPhuong99/pocketpane) | **Có sẵn ngay trên Android!** (`AirPlayReceiver` + `PlayFair.kt`) |
| **Cổng Web QR + PIN truyền file nhanh với iPhone / Trình duyệt** | — | Có (`WebFilePortal` HTTP LAN + mã PIN 4 số) |
| **Quay video màn hình `.mp4` (Fragmented MP4 an toàn) & Chụp ảnh `.png`** | Có (`Recorder` tự tách file khi xoay màn hình) | — |
| **Gõ Tiếng Việt có dấu đầy đủ (Unicode)** | Có (qua DeckLink & ADB Clipboard IME) | Có (`AccessibilityService` `ACTION_SET_TEXT`) |

---

## Kiến trúc Tổng quan

```mermaid
flowchart LR
    subgraph Win["PocketDeck for Windows (.exe / PySide6)"]
        PW["PhoneWindow (Cửa sổ nổi)"]
        FW["FileTransferWindow (2 ngăn UltraViewer + Chat)"]
        ADB["ADB + scrcpy-server v5.0.1"]
    end

    subgraph And["PocketDeck for Android (.apk / Jetpack Compose)"]
        SS["ScreenShareService (MediaProjection H.264 + Audio)"]
        RC["RemoteControlService (Accessibility Chạm/Vuốt/Tiếng Việt)"]
        FT["FileTransferEngine + Chat + WebFilePortal (QR/PIN)"]
        AP["AirPlayReceiver (RTSP + FairPlay SAP + MediaCodec)"]
    end

    subgraph IOS["iPhone / iPad"]
        SM["Screen Mirroring (AirPlay)"]
        SAF["Safari (Quét QR truyền file)"]
    end

    PW <-->|"DeckLink v2 TCP (ID 9 số + MK 6 số, AES-256-GCM)"| SS
    FW <-->|"DeckLink CH_FILE_CTRL / CH_FILE_DATA / CH_CHAT"| FT
    PW -->|"DeckLink CH_CONTROL"| RC
    ADB <-->|"USB / Wireless Debugging"| And
    SM -->|"AirPlay + FairPlay"| AP
    SAF <-->|"HTTP LAN + PIN 4 số"| FT
```

---

## Bắt đầu nhanh

### 1. Cài đặt lên điện thoại / máy tính bảng / Android TV
- Tải file `.apk` ở trang **[Bản phát hành](https://github.com/HienPhuong99/PocketDeck/releases/latest)** (Android 8.0 trở lên). Bản Windows đóng gói sẵn (`.zip`) cũng ở đó: giải nén rồi mở `PocketDeck.exe`.
- **Lưu ý:** đừng dùng file cũ `dist-apk/PocketDeck-release.apk` (1.1.0): nó dùng giao thức DeckLink v1 nên **không kết nối được** với bản Windows hiện tại. Đang cài bản đó thì gỡ ra trước, vì chữ ký khác nhau.
- Chép file `.apk` sang điện thoại để cài đặt, **hoặc** cắm cáp USB vào máy tính và bấm **Trợ lý Cài đặt APK 1 chạm** ngay trong ứng dụng Windows.

### 2. Chạy PocketDeck trên Windows
- **Cách 1 — Tự động cài đặt & tạo biểu tượng Desktop**:
  Nháy đúp vào [`install.bat`](install.bat), sau đó mở **PocketDeck** ngoài màn hình Desktop hoặc chạy [`run.bat`](run.bat).
- **Cách 2 — Đóng gói ra file chạy độc lập `PocketDeck.exe`** (nhúng sẵn cả `PocketDeck-android.apk` + `adb.exe` + `scrcpy-server`):
  ```bat
  build.bat
  ```
  File thực thi độc lập sẽ nằm tại `dist\PocketDeck\PocketDeck.exe`.

### 3. Tự biên dịch lại APK Android từ mã nguồn
```bat
build-android.bat
```
Lệnh trên tự động chạy bộ kiểm thử JUnit (gồm cả 21 vector giải mã FairPlay thực tế từ iPhone) và xuất file APK mới ra `dist-apk\PocketDeck-debug.apk`.

**Bản release có ký**: tạo `android/keystore.properties` (đã nằm trong `.gitignore`) gồm `storeFile`, `storePassword`, `keyAlias`, `keyPassword`, rồi chạy `android\gradlew.bat assembleRelease`. Không có file này thì bản release không được ký.

**Phát hành tự động**: đẩy một tag dạng `v1.1.0` lên GitHub, workflow [`release.yml`](.github/workflows/release.yml) sẽ build APK + gói `PocketDeck.exe` và tạo GitHub Release. Để APK được ký bằng khoá release, khai báo 4 secret của repo: `POCKETDECK_KEYSTORE_BASE64`, `POCKETDECK_KEYSTORE_PASSWORD`, `POCKETDECK_KEY_ALIAS`, `POCKETDECK_KEY_PASSWORD`.

**AirPlay H.265 / 4K (thử nghiệm)**: bật trong *Cài đặt* của ứng dụng Android rồi tắt/bật lại đầu nhận AirPlay. Mặc định tắt vì chưa được kiểm chứng trên iPhone thật.

### 4. Chạy toàn bộ Kiểm thử Tự động (Android + Windows + Cầu nối trực tiếp Python ↔ Kotlin)
```bat
test-all.bat
```

---

## Phím tắt trên Cửa sổ Điện thoại Windows (`PhoneWindow`)

| Phím tắt | Chức năng |
| :--- | :--- |
| **Chuột trái / Kéo chuột** | Chạm (`Tap`) / Vuốt (`Swipe`): màn hình đi theo tay ngay khi đang kéo |
| **`Ctrl` + kéo chuột** | Hai ngón đối xứng qua giữa màn hình: phóng to, thu nhỏ, xoay |
| **Con lăn chuột** | Cuộn trang (`Scroll`) |
| **Chuột phải** hoặc nút Back bên hông / **Chuột giữa** | Nút **Quay lại (Back)** / **Màn hình chính (Home)** |
| **Nút `≡` trên thanh công cụ**, hoặc chuột phải ngoài vùng hình | Mở menu |
| **Gõ bàn phím trực tiếp** | Nhập chữ (hỗ trợ đầy đủ Tiếng Việt Unicode) sang ô nhập trên Android |
| **`Ctrl + O`** | Tìm và mở ứng dụng hoặc liên kết trên điện thoại (chế độ ADB) |
| **`Ctrl + F`** | Mở cửa sổ **Truyền File 2 ngăn & Chat kiểu UltraViewer** |
| **`Ctrl + K`** | Mở bảng **Kết nối Đối tác** (ID + Mật khẩu / ADB / Quét mạng LAN) |
| **`Ctrl + S`** | Chụp ảnh màn hình điện thoại ra `.png` |
| **`Ctrl + R`** | Bắt đầu / Dừng quay video màn hình `.mp4` (có âm thanh) |
| **`Ctrl + T`** | Bật / Tắt ghim cửa sổ luôn nổi trên cùng (`Always on Top`) |
| **`Home` / `Backspace` / `Esc`** | Nút Màn hình chính (`Home`) / Xoá ký tự / Quay lại (`Back`) |
| **Mũi tên, `Delete`, `End`, `Tab`, `Page Up/Down`** | Như bàn phím nối với điện thoại; giữ `Shift` để chọn chữ. `Tab` chỉ có ở chế độ ADB |
| **`Ctrl + A / C / X / Z / V`** | Chọn hết / chép về PC / cắt / hoàn tác (chỉ ở chế độ ADB) / dán từ PC |
| **`Ctrl + H / B / J / N / L`** | Home / Quay lại / Đa nhiệm / Thông báo / Khoá màn hình |
| **`Ctrl + ↑ / ↓`** | Tăng / giảm âm lượng điện thoại (lần bấm đầu có thể chỉ hiện thanh âm lượng) |

Mất kết nối giữa chừng thì PocketDeck tự nối lại trong khoảng 2 phút rưỡi. Nếu bạn chủ động ngắt ở một trong hai máy thì không.

## Thêm trong menu (chuột phải ngoài vùng hình, hoặc nút `≡`)

| Tính năng | Cần gì |
| :--- | :--- |
| Chép ảnh, video mới từ điện thoại về PC, bỏ qua ảnh đã chép; không sửa hay xoá gì trên điện thoại | ADB |
| Mở ứng dụng trong màn hình phụ riêng trên PC | ADB |
| Xem camera trước, sau của điện thoại trên PC, xoay và chụp hình | ADB, Android 12 trở lên |
| Tắt màn hình điện thoại mà vẫn chiếu | ADB |
| Hiện thông báo của điện thoại trên PC (mặc định tắt, bật ở cả hai máy) | App trên điện thoại |
| Xem và điều khiển PC từ điện thoại (mặc định tắt; PC hỏi mỗi lần, luôn có thanh đỏ và nút ngắt) | App trên điện thoại |
| Giao diện Tiếng Việt / English | *Cài đặt* |

Cắm cáp một lần, mở *Trợ lý Cài đặt* và chuyển sang Wi-Fi: từ đó rút cáp thì PocketDeck tự nối tiếp qua Wi-Fi, mở lại ứng dụng cũng vậy, cho tới khi điện thoại khởi động lại. Trong thời gian đó cổng ADB 5555 của điện thoại mở trong mạng Wi-Fi, chỉ máy tính bạn đã *Cho phép gỡ lỗi* mới dùng được.

Trên Android 10 trở xuống, phím Enter gõ từ PC qua app chỉ xuống dòng được ở ô nhiều dòng, và không có tác dụng trong các ứng dụng viết bằng Jetpack Compose; những chỗ đó hãy bấm nút trên màn hình.

## Cho AI điều khiển điện thoại (MCP)

`windows/pocketdeck/mcp_server.py` cho trợ lý AI xem màn hình, chạm, vuốt, gõ chữ và bấm phím trên điện thoại qua Wi-Fi. Điện thoại cần đang *Chia sẻ màn hình* và đã bật quyền Trợ năng. Ví dụ với Claude Code, chạy trong thư mục `windows`:

```bat
claude mcp add pocketdeck -e POCKETDECK_HOST=192.168.1.20 -e POCKETDECK_PASSWORD=123456 -e PYTHONPATH=%CD% -- python -m pocketdeck.mcp_server
```

Hình màn hình điện thoại được gửi cho nhà cung cấp AI bạn dùng. AI được dặn phải hỏi trước khi gửi, mua, xoá, nhưng vẫn có thể nhầm: hãy nhìn khi nó làm.

---

## Cấu trúc Thư mục

```text
PocketDeck/
├── android/                  # Mã nguồn PocketDeck for Android (Kotlin + Jetpack Compose Material 3)
│   └── app/src/
│       ├── main/java/com/pocketdeck/android/
│       │   ├── airplay/      # Đầu nhận AirPlay RTSP, BinaryPlist, Pairing Ed25519/X25519 & PlayFair SAP
│       │   ├── discovery/    # Quảng bá & tìm thiết bị mạng LAN (JmDNS + UDP 7201)
│       │   ├── media/        # Giải mã H.264 phần cứng MediaCodec & phát âm thanh AudioTrack
│       │   ├── protocol/     # Lõi DeckLink v2, FileTransferEngine 2 chiều & WebFilePortal QR
│       │   ├── services/     # ScreenShareService (MediaProjection) & RemoteControlService (Accessibility)
│       │   ├── state/        # PocketDeckEngine quản lý trạng thái toàn cục
│       │   └── ui/           # Giao diện 4 tab Material 3 + ViewerActivity hỗ trợ Picture-in-Picture
│       └── test/             # Kiểm thử JUnit (DeckLink, Path traversal, 21 vector FairPlay, Cầu nối TCP)
├── windows/                  # Mã nguồn PocketDeck for Windows (Python 3.11+ / PySide6 / PyAV)
│   ├── pocketdeck/
│   │   ├── adb/              # Quản lý ADB, scrcpy v5.0.1 stream/control & hệ thống file ADB
│   │   ├── media/            # Giải mã H.264, phát âm thanh PCM/Opus/AAC & quay Fragmented MP4
│   │   ├── protocol/         # Giao thức DeckLink v2 & FileTransferManager 2 chiều kiểu UltraViewer
│   │   └── ui/               # PhoneWindow, FileTransferWindow, ConnectDialog, SetupWizard, Settings
│   ├── tools/                # Giả lập FakeAndroid, tạo icon .ico, tải công cụ Android & tạo shortcut
│   └── tests/                # Kiểm thử tự động (Unit, E2E, UI offscreen, Python<->Kotlin TCP Bridge)
├── dist-apk/                 # Chứa bản dựng sẵn PocketDeck-release.apk cài được ngay lên Android
├── docs/                     # Tài liệu kiến trúc (PLAN.md), giao thức (PROTOCOL.md), báo cáo (REPORT.md)
├── licenses/                 # Giấy phép thành phần mã nguồn mở (PlayFair GPL-3.0, scrcpy Apache-2.0)
├── HUONG-DAN.md              # Hướng dẫn sử dụng chi tiết từng bước bằng Tiếng Việt
├── install.bat               # Cài đặt tự động trên Windows
├── run.bat                   # Khởi chạy nhanh PocketDeck trên Windows
├── build.bat                 # Đóng gói PocketDeck.exe độc lập bằng PyInstaller
├── build-android.bat         # Biên dịch PocketDeck-debug.apk bằng Gradle Wrapper
└── test-all.bat              # Chạy trọn bộ kiểm thử tự động đa nền tảng
```

---

## Tài liệu Chi tiết
- [**Hướng dẫn Sử dụng Tiếng Việt từng bước (`HUONG-DAN.md`)**](HUONG-DAN.md)
- [**Kế hoạch & Kiến trúc Hệ thống (`docs/PLAN.md`)**](docs/PLAN.md)
- [**Đặc tả Giao thức DeckLink v2 (`docs/PROTOCOL.md`)**](docs/PROTOCOL.md)
- [**Báo cáo Kỹ thuật, Công cụ Đã cài & Kiểm định (`docs/REPORT.md`)**](docs/REPORT.md)

## Giấy phép & Ghi công
Dự án được phát hành theo giấy phép **[GNU General Public License v3.0 (`LICENSE`)](LICENSE)**:
- Thuật toán giải mã khóa phiên FairPlay SAP trên Android (`PlayFair.kt` / `FairPlayGarble.kt` / `FairPlayTables.kt`) được chuyển ngữ sang Kotlin từ thư viện PlayFair (GPL-3.0) và lấy cảm hứng từ [PocketPane](https://github.com/HienPhuong99/pocketpane) — xem [`licenses/playfair-LICENSE.md`](licenses/playfair-LICENSE.md).
- Chế độ kết nối USB / Gỡ lỗi không dây sử dụng `adb` và `scrcpy-server` từ dự án [Genymobile/scrcpy](https://github.com/Genymobile/scrcpy) (Apache-2.0) — xem [`licenses/scrcpy-LICENSE.txt`](licenses/scrcpy-LICENSE.txt).
