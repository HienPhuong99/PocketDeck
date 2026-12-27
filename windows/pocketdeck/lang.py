"""Vietnamese <-> English UI translations for PocketDeck on Windows.

Source strings in code remain Vietnamese so the default language ("vi") is unchanged.
Calling `use("en")` activates English translations via `t(...)`.
"""
from __future__ import annotations

import re

LANGUAGES: tuple[tuple[str, str], ...] = (
    ("Tiếng Việt", "vi"),
    ("English", "en"),
)

EN: dict[str, str] = {
    # Main PhoneWindow & standby
    "Chiếu màn hình • Điều khiển • Truyền File": "Mirroring • Control • File Transfer",
    "Đang kết nối: {}": "Connected: {}",
    "ID CỦA MÁY NÀY (BẤM ĐỂ SAO CHÉP)": "THIS PC ID (CLICK TO COPY)",
    "Mật khẩu phiên:  {}   •   Cổng {}": "Session password:  {}   •   Port {}",
    "Sẵn sàng nhận kết nối": "Ready for connections",
    "Chế độ: {}": "Mode: {}",
    "Kết nối Điện thoại (Ctrl+K)": "Connect Phone (Ctrl+K)",
    "Truyền File 2 chiều (Ctrl+F)": "Dual-Pane File Transfer (Ctrl+F)",
    "Hướng dẫn USB / Cài APK": "USB Setup / Install APK",
    "Cài đặt Chất lượng & Bảo mật": "Quality & Security Settings",
    "Chuột phải mở Menu  •  Kéo thả file vào đây để gửi": "Right-click for Menu  •  Drop files here to send",
    "Tệp ⇄": "Files ⇄",
    "Kết nối": "Connect",
    "◁ Quay lại": "◁ Back",
    "○ Home": "○ Home",
    "□ Đa nhiệm": "□ Recents",
    # Context menu
    "🔌 Kết nối Điện thoại / Đối tác... (Ctrl+K)": "🔌 Connect Phone / Partner... (Ctrl+K)",
    "📂 Truyền File 2 chiều & Chat kiểu UltraViewer (Ctrl+F)": "📂 Dual-Pane File Transfer & Chat (Ctrl+F)",
    "🚀 Mở ứng dụng / link... (Ctrl+O)": "🚀 Open App / Link... (Ctrl+O)",
    "🖼️ Chép ảnh & video mới (ADB)...": "🖼️ Copy New Photos & Videos (ADB)...",
    "🖥️ Mở ứng dụng trong màn hình phụ (ADB)...": "🖥️ Open App in Virtual Display (ADB)...",
    "📷 Xem máy ảnh điện thoại (Android 12+)": "📷 View Phone Camera (Android 12+)",
    "Camera sau": "Rear Camera",
    "Camera trước": "Front Camera",
    "❌ Ngắt kết nối ({})": "❌ Disconnect ({})",
    "🖱️ Bật điều khiển chuột & bàn phím": "🖱️ Enable Mouse & Keyboard Control",
    "📸 Chụp màn hình PNG (Ctrl+S)": "📸 Save Screenshot PNG (Ctrl+S)",
    "⏹️ Dừng quay màn hình MP4 (Ctrl+R)": "⏹️ Stop Recording MP4 (Ctrl+R)",
    "🔴 Quay video màn hình MP4 (Ctrl+R)": "🔴 Record Screen MP4 (Ctrl+R)",
    "🔄 Xoay màn hình điện thoại": "🔄 Rotate Phone Screen",
    "🔊 Tăng âm lượng (Ctrl+↑)": "🔊 Volume Up (Ctrl+↑)",
    "🔉 Giảm âm lượng (Ctrl+↓)": "🔉 Volume Down (Ctrl+↓)",
    "🌙 Tắt màn hình điện thoại, vẫn chiếu": "🌙 Turn Off Phone Screen While Mirroring",
    "💡 Bật lại màn hình điện thoại": "💡 Turn Phone Screen Back On",
    "📌 Luôn nổi trên cùng (Always on Top)": "📌 Always on Top",
    "📊 Hiện thông số luồng H.264 (Ctrl+I)": "📊 Show H.264 Stream Stats (Ctrl+I)",
    "🔔 Hiện thông báo điện thoại trên PC": "🔔 Show Phone Notifications on This PC",
    "🖥️ Cho phép điện thoại điều khiển PC này": "🖥️ Allow Phone to Control This PC",
    "🌗 Độ trong suốt cửa sổ": "🌗 Window Opacity",
    "🛠️ Hướng dẫn USB / Cài PocketDeck.apk...": "🛠️ USB Setup / Install PocketDeck.apk...",
    "⚙️ Cài đặt...": "⚙️ Settings...",
    "Thoát PocketDeck": "Quit PocketDeck",
    # Hints
    "Đã sao chép ID & Mật khẩu vào Clipboard": "Copied ID & Password to Clipboard",
    "Đã đồng bộ Clipboard từ điện thoại": "Clipboard synced from phone",
    "Đã dán văn bản sang điện thoại": "Text pasted to phone",
    "Đã tắt tiếng điện thoại": "Phone audio muted",
    "Đã bật tiếng điện thoại": "Phone audio unmuted",
    "Đã ghim cửa sổ luôn nổi": "Window pinned on top",
    "Đã bỏ ghim cửa sổ": "Window unpinned",
    "Chưa có hình ảnh trực tiếp để chụp": "No live frame to capture yet",
    "Đã chép ảnh màn hình vào Clipboard": "Screenshot copied to Clipboard",
    "Đã lưu ảnh: {}": "Screenshot saved: {}",
    "Hãy kết nối màn hình điện thoại trước khi quay video": "Connect to a phone before recording",
    "Đang quay màn hình MP4 (Ctrl+R để dừng)": "Recording MP4 (Ctrl+R to stop)",
    "Đã lưu video: {}": "Video saved: {}",
    "Đã bật hiện thông báo điện thoại (cần bật cả trong app Android)": "Phone notifications enabled (also enable inside Android app)",
    "Đã tắt hiện thông báo điện thoại": "Phone notifications disabled",
    "Cần kết nối ADB (cáp USB hoặc ADB Wi-Fi) để mở ứng dụng / link": "Connect via ADB (USB or Wi-Fi ADB) to open apps / links",
    "Cần kết nối điện thoại qua cáp USB / ADB để chép ảnh": "Connect a phone over USB / ADB to copy photos",
    "Cần kết nối điện thoại qua ADB để mở màn hình phụ": "Connect a phone over ADB to open a virtual display",
    "Cần kết nối điện thoại qua ADB (Android 12+) để xem máy ảnh": "Connect a phone over ADB (Android 12+) to view camera",
    "Đã bật cho phép điều khiển PC (luôn hỏi trước mỗi kết nối)": "PC remote control enabled (always asks before allowing)",
    "Đã tắt cho phép điều khiển PC": "PC remote control disabled",
    "Đã từ chối yêu cầu điều khiển PC": "Denied PC remote control request",
    "Đã ngắt điều khiển PC từ xa": "Stopped remote PC control",
    # SettingsDialog
    "Cài đặt PocketDeck": "PocketDeck Settings",
    "Thiết bị & Bảo mật kiểu UltraViewer": "Device & Security",
    "Ngôn ngữ / Language:": "Language / Ngôn ngữ:",
    "Tên máy tính hiển thị:": "Display PC name:",
    "Sử dụng mật khẩu cố định để truy cập không cần người trực": "Use a fixed password for unattended access",
    "Nhập 6 chữ số hoặc mật khẩu riêng...": "Enter 6 digits or custom password...",
    "Mật khẩu cố định:": "Fixed password:",
    "Chọn...": "Browse...",
    "Thư mục nhận file:": "Download folder:",
    "Chất lượng Hình ảnh, Âm thanh & Cửa sổ": "Video, Audio & Window Quality",
    "720p (Nhẹ, tiết kiệm pin)": "720p (Light, battery saver)",
    "1080p Full HD (Khuyên dùng)": "1080p Full HD (Recommended)",
    "1440p 2K (Siêu nét)": "1440p 2K (Ultra sharp)",
    "Độ phân giải luồng:": "Stream resolution:",
    "60 FPS (Mượt nhất)": "60 FPS (Smoothest)",
    "30 FPS (Nhẹ máy)": "30 FPS (Lighter)",
    "Tốc độ khung hình:": "Frame rate:",
    "Bitrate tối đa:": "Max bitrate:",
    "Phát âm thanh điện thoại ra loa máy tính": "Play phone audio on PC speakers",
    "Hiện thông báo từ điện thoại trên PC (mặc định tắt)": "Show phone notifications on this PC (off by default)",
    "Cho phép điện thoại xem & điều khiển PC này (mặc định tắt, luôn hỏi trước)": "Allow phone to view & control this PC (off by default, always asks)",
    "Hiện thanh nút điều hướng Android (◁ Quay lại  ○ Home  □ Đa nhiệm)": "Show Android navigation bar (◁ Back  ○ Home  □ Recents)",
    "Giữ máy tính không tự ngủ khi đang phản chiếu": "Keep PC awake while mirroring",
    "Khởi động ngầm cùng Windows dưới khay hệ thống": "Start minimized in Windows tray on login",
    "Huỷ": "Cancel",
    "Lưu cài đặt": "Save Settings",
    "Chọn thư mục nhận file": "Choose Download Folder",
    # ConnectDialog
    "Kết nối PocketDeck — Điều khiển & Truyền File": "Connect PocketDeck — Control & File Transfer",
    "Cho phép điều khiển / nhận file": "Allow Control / Receive Files",
    "ID của bạn": "Your ID",
    "Sao chép": "Copy",
    "Mật khẩu phiên (6 số)": "Session Password (6 digits)",
    "Đổi mới": "Refresh",
    "Điều khiển / Truyền file tới Đối tác": "Control / Transfer Files to Partner",
    "Nhập ID 9 số (vd: 482 910 375) hoặc IP:Cổng": "Enter 9-digit ID (e.g. 482 910 375) or IP:Port",
    "ID đối tác:": "Partner ID:",
    "Nhập mật khẩu 6 số hiển thị trên điện thoại": "Enter the 6-digit password shown on phone",
    "Mật khẩu:": "Password:",
    "Chiếu màn hình & Điều khiển từ xa": "Mirror Screen & Remote Control",
    "Mở ngay cửa sổ Truyền File 2 chiều (kiểu UltraViewer)": "Open Dual-Pane File Transfer Window directly",
    "Kết nối tới đối tác  →": "Connect to Partner  →",
    "Thiết bị phát hiện tự động trong mạng Wi-Fi & Cáp USB (ADB)": "Auto-Discovered Wi-Fi & USB (ADB) Devices",
    "Quét lại thiết bị": "Rescan Devices",
    "Kết nối thiết bị đang chọn": "Connect Selected Device",
    "Hướng dẫn USB / Cài PocketDeck.apk...": "USB Setup / Install PocketDeck.apk...",
    "Đóng": "Close",
    "Thiếu ID đối tác": "Missing Partner ID",
    "Vui lòng nhập ID 9 chữ số hoặc địa chỉ IP của thiết bị Android.": "Please enter the 9-digit ID or IP address of the Android device.",
    "Thiếu mật khẩu": "Missing Password",
    "Vui lòng nhập mật khẩu phiên (6 chữ số) hiển thị trên thiết bị đối tác.": "Please enter the 6-digit session password shown on the partner device.",
    # SetupWizardDialog
    "Hướng dẫn Kết nối & Cài đặt Android": "Android Connection & Setup Guide",
    "Chiếu & Điều khiển ngay qua ADB": "Mirror & Control via ADB Now",
    "Cài PocketDeck.apk sang điện thoại (1 chạm)": "Install PocketDeck.apk (1-click)",
    "Chuyển USB sang Không dây (TCP 5555)": "Switch USB to Wireless (TCP 5555)",
    "Ghép đôi Gỡ lỗi Không dây (Android 11+ không cần cắm cáp)": "Pair Wireless Debugging (Android 11+, cable-free)",
    "1. Ghép đôi (Pair)": "1. Pair",
    "2. Kết nối Wi-Fi ADB": "2. Connect Wi-Fi ADB",
    # FileTransferWindow
    "Truyền File & Chat kiểu UltraViewer — {}": "File Transfer & Chat — {}",
    "💻 Máy tính của bạn (Windows)": "💻 This PC (Windows)",
    "📱 Thiết bị đối tác ({})": "📱 Partner Device ({})",
    "Vị trí nhanh:": "Quick jump:",
    "⬆ Lên": "⬆ Up",
    "Làm mới": "Refresh",
    "+ Thư mục": "+ Folder",
    "Đổi tên": "Rename",
    "Xoá": "Delete",
    "Gửi sang  →": "Send  →",
    "←  Tải về": "←  Pull",
    "Kéo-thả file từ\nExplorer vào khung\nbên phải để gửi": "Drop files from\nExplorer into the\nright pane to send",
    "Tên": "Name",
    "Kích thước": "Size",
    "Ngày sửa": "Modified",
    "Chiều": "Dir",
    "Tên file": "Filename",
    "Dung lượng": "Size",
    "Tiến độ": "Progress",
    "Tốc độ": "Speed",
    "Còn lại": "ETA",
    "Trạng thái": "Status",
    "Tạm dừng / Tiếp tục": "Pause / Resume",
    "Huỷ luồng chọn": "Cancel Selected",
    "Mở thư mục máy tính": "Open Local Folder",
    "Xoá mục hoàn tất": "Clear Completed",
    "Trò chuyện nhanh (Chat)": "Quick Chat",
    "Gửi": "Send",
    # G1 AppLauncherDialog
    "Mở ứng dụng hoặc link": "Open App or Link",
    "Tên ứng dụng hoặc địa chỉ web...": "App name or web address...",
    "Đang đọc danh sách ứng dụng...": "Loading apps...",
    "Không tìm thấy ứng dụng nào trên thiết bị.": "No launchable apps found on device.",
    "Khớp {} / {} ứng dụng": "Matched {} / {} apps",
    "{} ứng dụng • Enter để mở, Esc để đóng": "{} apps • Enter to open, Esc to close",
    # G2 PhotosDialog
    "Chép ảnh & video từ điện thoại (chỉ đọc)": "Copy Photos & Videos from Phone (read-only)",
    "Lưu vào: {}": "Save to: {}",
    "Đổi thư mục...": "Change folder...",
    "Mở thư mục": "Open folder",
    "Chưa chép về PC": "Not on this PC yet",
    "7 ngày qua": "Last 7 days",
    "30 ngày qua": "Last 30 days",
    "Tất cả": "All",
    "Đọc lại": "Read Again",
    "Chép": "Copy",
    "Dừng": "Stop",
    "Đang quét ảnh & video trên điện thoại...": "Scanning photos & videos on phone...",
    "Không thấy ảnh hay video nào trong DCIM, Pictures, Movies.": "No photos or videos found in DCIM, Pictures, or Movies.",
    "Mọi ảnh và video đều đã được chép về PC.": "Everything is already copied to this PC.",
    "Đã chọn {} mục ({}). Lưu vào {}": "{} selected ({}). Saving to {}",
    "Chế độ chỉ đọc: tuyệt đối không xoá hay sửa tệp trên điện thoại.": "Read-only mode: never modifies or deletes files on the phone.",
    # G4 ExtraDisplay
    "Mở ứng dụng trong màn hình phụ": "Open App in Virtual Display",
    "Tìm ứng dụng để mở riêng...": "Search app to open...",
    "Kích thước màn hình phụ:": "Virtual display size:",
    "Mở màn hình phụ": "Open Virtual Display",
    "— Màn hình phụ trống —": "— Blank Virtual Display —",
    "Xoay hình": "Rotate Picture",
    "Đổi camera trước / sau": "Switch Front / Rear Camera",
    "Chụp ảnh": "Snapshot",
    # G6 PC Control Banner & Consent
    "Yêu cầu điều khiển PC": "PC Control Request",
    "{} (ID: {}, IP: {}) muốn xem màn hình và điều khiển PC này.\nBạn có cho phép không?": "{} (ID: {}, IP: {}) wants to view and control this PC.\nAllow it?",
    "Cho phép": "Allow",
    "Từ chối": "Deny",
    "🔴 Đang bị điều khiển bởi: {}": "🔴 Being controlled by: {}",
    "Ngắt điều khiển ngay": "Stop Control Now",
}

_PATTERNS = [
    (re.compile("(.*?)".join(map(re.escape, key.split("{}")))), val)
    for key, val in EN.items()
    if "{}" in key
]

current = "vi"


def use(code: str) -> str:
    """Activate 'vi' or 'en' (any other value follows Windows system locale)."""
    global current
    if code in ("vi", "en"):
        current = code
    else:
        from PySide6.QtCore import QLocale

        current = "vi" if QLocale.system().language() == QLocale.Language.Vietnamese else "en"
    return current


def t(text: str) -> str:
    """Translate a Vietnamese UI string to English when current language is 'en'."""
    if current != "en" or not text:
        return text
    if text in EN:
        return EN[text]
    for sep in ("\n", "\t"):
        if sep in text:
            return sep.join(t(part) for part in text.split(sep))
    for pattern, template in _PATTERNS:
        m = pattern.fullmatch(text)
        if m:
            return template.format(*m.groups())
    return text
