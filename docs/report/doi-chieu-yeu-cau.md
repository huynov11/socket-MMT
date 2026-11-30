# Đối chiếu yêu cầu đề bài với sản phẩm LANLink 2.0

Kiểm tra trên nhánh `main` (commit `738181b`, PR #12: V2 GUI + bảo mật thay bản CLI), ngày 30/11/2026.
Đề bài: `LAN_Chat_Socket_Project.docx.pdf` (5 trang). Mục 7.4 (demo trực tiếp) không xét ở đây.

Ký hiệu: **Đạt** = có trong code, chỉ ra được chỗ · **Một phần** = có nhưng khác ý đề · **Thiếu** = chưa có.

---

## 1. Yêu cầu chức năng (đề mục 3)

| # | Yêu cầu của đề | Kết quả | Bằng chứng trong code |
|---|---|---|---|
| 3.1 | Broadcast hiện diện mỗi 3 s trên cổng UDP cố định | **Đạt** | `state.BROADCAST_INTERVAL = 3`, `UDP_PORT = 9999`; `discovery._broadcaster` |
| 3.1 | Nghe cổng đó, giữ danh sách online (tên, IP, TCP port, status) | **Đạt** | `discovery.handle_packet` → `state.peers`; IP lấy từ `recvfrom` |
| 3.1 | Im quá 10 s thì xóa khỏi danh sách | **Đạt** | `state.PEER_TIMEOUT = 10`; `discovery.remove_expired`, thread reaper chạy mỗi 1 s |
| 3.1 | Báo khi có người online / offline | **Một phần** | Danh sách và số "N peer online" ở thanh trạng thái cập nhật ngay (`gui_main.py:1097`), nhưng **không có thông báo riêng** kiểu "Minh is online" như ví dụ của đề |
| 3.2 | Đặt trạng thái online / away | **Đạt** | Menu đổi trạng thái → `discovery.set_status` (`gui_main.py:1021`), gửi HELLO2 ngay |
| 3.2 | Trạng thái nằm trong gói broadcast và hiện trong danh sách | **Đạt** | Trường `<status>` của `HELLO2`; chấm màu trạng thái cạnh tên |
| 3.3 | Chọn peer thì mở kết nối TCP | **Đạt** | `chat.open_chat` (bắt tay `HI2`) |
| 3.3 | Gửi tin bất kỳ lúc nào, mỗi tin một dòng | **Đạt** | Ô soạn tin, Enter để gửi |
| 3.3 | Tin đến hiện ngay cả khi đang gõ | **Đạt** | GUI: tin đến vẽ vào khung chat, ô đang gõ không bị ảnh hưởng (`events` → Qt Signal) |
| 3.3 | Tin từ người không phải người đang chat: lưu + đếm unread | **Đạt** | `state.unread`, huy hiệu số trên danh sách (`gui_main.py:149`), thông báo "Tin nhắn mới" |
| 3.4 | Gửi file cho người đang chat | **Đạt** | Nút Gửi file / kéo thả → `filetransfer.send_file` |
| 3.4 | Hiện tiến độ (%) | **Đạt** | `QProgressBar` + nhãn `%` (`gui_transfer.py:121,159`), kèm tốc độ và thời gian còn lại |
| 3.4 | File nhận lưu trong `downloads/` | **Đạt** | `data/<tên>/downloads/` (đổi được trong Cài đặt) |
| 3.4 | Chat vẫn chạy khi đang gửi file (thread riêng) | **Đạt** | Mỗi file một kết nối TCP riêng và một thread (`filetransfer.py:160`) |

## 2. Giao diện (đề mục 4)

Đề cho phép **console hoặc GUI**; bảng chấm điểm ghi "Console UI … **Or your GUI**". Nhóm nộp bản GUI (PySide6).

| Yêu cầu của đề | Kết quả | Ghi chú |
|---|---|---|
| 4.1 Bảng lệnh `/list /chat /send /leave /status /help /quit` | **Không áp dụng cho GUI** | Mỗi lệnh có nút tương ứng trong giao diện. Bản dòng lệnh đầy đủ các lệnh này vẫn còn ở tag `v1.0-cli` |
| 4.3 Gõ dở không bị tin đến làm hỏng | **Đạt** (theo kiểu GUI) | Thread mạng không đụng vào giao diện; sự kiện đi qua `events.emit` → Qt Signal (queued) → thread GUI |
| 4.3 Có lock bảo vệ màn hình | **Đạt** (theo kiểu GUI) | Chỉ thread GUI vẽ màn hình, nên không cần lock in ra như bản console |

## 3. Yêu cầu kỹ thuật (đề mục 5)

| Yêu cầu của đề | Kết quả | Bằng chứng |
|---|---|---|
| 5.1 Thread chính | **Đạt** | Thread GUI (Qt) + thread lệnh `gui-jobs` (`gui_app.py:231`) để GUI không bị treo |
| 5.1 UDP broadcaster / listener | **Đạt** | `discovery.py:219` (broadcaster, listener, reaper) |
| 5.1 TCP acceptor | **Đạt** | `chat.py:177` |
| 5.1 TCP receiver, mỗi peer một thread | **Đạt** | `chat.py:203` (worker), `chat.py:334` (receive loop) |
| 5.1 File sender, mỗi lần gửi một thread | **Đạt** | `filetransfer.py:160` |
| 5.1 Dữ liệu dùng chung có lock | **Đạt** | `state.lock` cho peers, unread, kết nối; mỗi kết nối có `send_lock` riêng |
| 5.2 Gói UDP dạng văn bản, một datagram | **Đạt** | `HELLO2\|user_id\|tên\|port\|status\|caps\|timestamp\|mac\|` |
| 5.2 Mỗi frame TCP có header (loại + độ dài) | **Đạt** | `MSG2\|id\|length\|…`, `FILE2\|sender\|id\|tên\|size\|…`, `BYE2\|` |
| 5.2 Đọc đúng `length`/`size` byte (lặp `recv`) | **Đạt** | `protocol.py` đọc theo độ dài, nội dung được chứa `\|` |
| 5.3 Peer đóng hoặc crash: báo, không treo | **Đạt** | `connection_changed … closed` → GUI hiện trạng thái kết nối |
| 5.3 Kết nối tới người đã offline: báo lỗi, không crash | **Đạt** | `chat.py:312` (`failed`, lý do `offline`) |
| 5.3 Không có file / đứt giữa chừng: báo lỗi, xóa file dở | **Đạt** | Ghi `recv-<id>.part`, lỗi thì `os.remove` (`filetransfer.py:273,301`) |
| 5.3 Lệnh sai thì hiện trợ giúp ngắn | **Không áp dụng cho GUI** | GUI không có ô gõ lệnh; bản CLI ở tag `v1.0-cli` có |

## 4. Sản phẩm phải nộp (đề mục 7)

| Sản phẩm | Kết quả | Việc còn lại |
|---|---|---|
| 7.1 Source code + README (cài, chạy, test) | **Đạt** | `README.md` có cài đặt, chạy, khóa nhóm, cách chạy 11 file test |
| 7.2 Báo cáo 5–10 trang (kiến trúc, thread model, protocol, vấn đề và cách giải) | **Đạt** | `docs/report/BAO_CAO.docx` (10 trang, viết theo V2) |
| 7.3 Ảnh Wireshark: gói UDP broadcast + bắt tay 3 bước TCP, có giải thích | **Đạt** | Mục 9.2 của báo cáo, ảnh ở `docs/report/img/01-udp-broadcast.png`, `02-tcp-handshake.png` |
| 7.4 Demo | — | Không xét |

## 5. Kiểm thử đã chạy

Chạy lại trên `main`, Python 3.13.17, ngày 30/11/2026:

| File test | Kết quả |
|---|---|
| `test_protocol`, `test_storage`, `test_chat`, `test_discovery` | OK |
| `test_filetransfer`, `test_monitor`, `test_voice` | OK |
| `test_secure` (16 ca), `test_security` (các lỗ hổng đã tìm phải bị chặn) | OK |
| `test_gui` (GUI chạy offscreen), `test_e2e` (2 tiến trình nói chuyện qua TLS) | OK |

Cả 11/11 file đạt.

Thử tay giao diện (2 cửa sổ trên 1 máy, `--broadcast 127.255.255.255`): đăng ký, thấy nhau, gửi tin tiếng Việt, có "Đã nhận", TLS 1.3. Lỗi nhỏ thấy được: cửa sổ B ghi "1 peer online" nhưng danh sách bên trái trống cho tới khi A nhắn tin tới.

**Chưa kiểm:** chạy trên 2 máy thật; gửi file và gọi thoại bằng tay.

---

## 6. Phần làm thêm ngoài đề

Đề không yêu cầu những phần dưới đây. Nên ghi rõ trong báo cáo là phần mở rộng.

| Phần làm thêm | Mô tả ngắn | File |
|---|---|---|
| Giao diện đồ họa | PySide6, sáng/tối, khay hệ thống, thông báo, avatar | `gui_*.py` |
| Tài khoản cục bộ | Đăng ký / đăng nhập, mật khẩu băm scrypt, không gửi qua mạng | `auth.py` |
| Lịch sử lưu trên đĩa | SQLite: tin nhắn, lịch sử file, lịch sử gọi, tìm kiếm | `storage.py` |
| Định danh bằng `user_id` | UUID thay cho tên, nên hai người được trùng tên | `discovery.py`, `chat.py` |
| Xác nhận đã nhận tin | `ACK2` sau khi bên kia lưu tin; trạng thái gửi → đã gửi → đã nhận; gửi lại tin lỗi | `chat.py` |
| Hỏi trước khi nhận file | `FILE_ACCEPT2` / `FILE_REJECT2`, chờ tối đa 30 s; hủy giữa chừng; tốc độ, thời gian còn lại; tự đổi tên khi trùng; chặn tên file nguy hiểm | `filetransfer.py`, `gui_transfer.py` |
| Đo chất lượng mạng | RTT bằng `PING2`/`PONG2`, độ dao động, % mất gói, thông lượng | `monitor.py`, `gui_monitor.py` |
| Xem frame giao thức | Liệt kê từng frame gửi/nhận, header, hex; nội dung tin ẩn mặc định | `inspector.py`, `gui_inspector.py` |
| Gọi thoại 1-1 | Báo hiệu trên TCP, âm thanh PCM 16 kHz qua UDP, bộ đệm jitter, tắt micro | `voice.py`, `gui_call.py` |
| Bảo mật | TLS 1.3 với khóa nhóm (TLS-PSK) cho chat và file; gói HELLO2 ký HMAC-SHA256 kèm giờ gửi (chống phát lại); giới hạn kết nối chưa xác thực mỗi IP. Âm thanh **chưa** mã hóa | `secure.py`, `docs/bao-mat-thiet-ke-v2.md` |
| Nhiều card mạng | Gửi HELLO riêng qua từng card (Wi-Fi, VPN…), chọn IP cùng mạng LAN | `discovery.py` |
| Kiểm thử tự động | 11 file test, gồm test GUI không cần màn hình và test 2 tiến trình nói chuyện qua TLS | `src/test_*.py` |

## 7. Việc cần làm trước khi nộp

1. ~~Ảnh Wireshark~~ — đã có (mục 9.2 báo cáo).
2. ~~Báo cáo~~ — đã xong (`docs/report/BAO_CAO.docx`).
3. Nên có: thông báo riêng khi có người online / offline (đề mục 3.1); sửa lỗi danh sách trống ở cửa sổ B.
