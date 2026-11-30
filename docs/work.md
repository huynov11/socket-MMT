# Phân công – LANLink 2.0

Nhóm chia việc theo mảng của từng người từ bản CLI 1.0: **Hoàng phụ trách UDP, Huy phụ trách TCP và protocol, Nam phụ trách gửi file và bảo mật**. Các phần mới của bản 2.0 được chia tiếp theo ba mảng này.

**Phụ trách** nghĩa là hiểu phần code đó, sửa lỗi, chạy test, review PR liên quan và trả lời câu hỏi về phần đó khi demo. Bảng này không ghi ai đã viết từng dòng code; thông tin đó xem trong lịch sử Git.

## 1. Tổng quan

| Người | Mảng chính | Code (`src/`) | Test (`src/`) |
| --- | --- | --- | --- |
| **Hoàng** | UDP: tìm người, trạng thái, âm thanh cuộc gọi. Thêm: khởi động app, đăng nhập, cài đặt, giao diện chung | `discovery.py`, `voice.py`, `auth.py`, `gui_app.py`, `gui_login.py`, `gui_call.py`, `gui_settings.py`, `gui_theme.py`, `gui_widgets.py` | `test_discovery.py`, `test_voice.py` |
| **Huy** | Protocol và TCP: đóng khung, kết nối, chat. Thêm: lưu dữ liệu, cửa sổ chính, Monitor, Inspector | `protocol.py`, `chat.py`, `events.py`, `storage.py`, `monitor.py`, `inspector.py`, `gui_main.py`, `gui_monitor.py`, `gui_inspector.py` | `test_protocol.py`, `test_chat.py`, `test_storage.py`, `test_monitor.py` |
| **Nam** | Gửi file và bảo mật | `filetransfer.py`, `gui_transfer.py`, `secure.py` | `test_filetransfer.py`, `test_secure.py`, `test_security.py` |
| **Cả nhóm** | Phần dùng chung | `state.py` | `test_gui.py`, `test_e2e.py` |

---

## 2. Hoàng: UDP, khởi động app và giao diện chung

| Phần | Phải đảm bảo | Cách kiểm tra |
| --- | --- | --- |
| Gửi thông báo hiện diện (`discovery.py`) | Broadcast `HELLO2` mỗi 3 giây qua cổng UDP 9999, riêng trên từng card mạng. Sau đó gửi thẳng tới các máy đã thấy, phòng khi broadcast bị mất một chiều. Đổi tên hoặc trạng thái thì gửi ngay. | `test_discovery.py`. Trên 2 máy thật, hai bên thấy nhau khi chạy không kèm `--broadcast`. |
| Danh sách online (`discovery.py`) | Bỏ qua gói sai và gói của chính mình. Lấy IP từ `recvfrom`. Nếu một người có nhiều IP thì ưu tiên IP cùng LAN. | Gửi gói sai thì app không crash và danh sách không đổi. |
| Phát hiện offline (`discovery.py`) | Xóa người dùng sau 10 giây không nhận được `HELLO2`; kiểm tra mỗi 0,2 giây. | Tắt app trên một máy: máy kia báo offline trong khoảng 10 giây. |
| Gọi thoại (`voice.py`, `gui_call.py`) | Gọi, nhận, từ chối, báo bận. Đổ chuông tối đa 30 giây và có đếm ngược. Âm thanh PCM 16 kHz truyền qua UDP, có bộ đệm jitter. Micro tắt khi cuộc gọi kết thúc. | `test_voice.py`. Gọi thử cả 2 chiều giữa 2 máy, gồm một lần không bắt máy. |
| Khởi động và tài khoản (`gui_app.py`, `auth.py`, `gui_login.py`) | Bật và tắt các dịch vụ đúng thứ tự. Báo lỗi nếu thiếu khóa nhóm. Tài khoản chỉ lưu trên máy; mật khẩu băm bằng scrypt. | `test_storage.py` (phần tài khoản), `test_gui.py` (đăng ký, đăng nhập, đăng xuất). |
| Cài đặt và giao diện chung (`gui_settings.py`, `gui_theme.py`, `gui_widgets.py`) | Đổi tên, trạng thái, chủ đề, thông báo, thư mục nhận file và mật khẩu. Các trang dùng chung màu sắc và widget. | `test_gui.py`. Kiểm tra bằng mắt ở cả chế độ sáng và tối. |

**Cho phần khác dùng:** `discovery.get_peer`, `list_peers`, `set_status`, `set_name`; các sự kiện `peer_online`, `peer_offline`, `peer_updated`, `call_state`.

**Cần từ phần khác:** các hàm đóng gói và đọc gói UDP trong `protocol.py` (Huy); kết nối chat để báo hiệu cuộc gọi (Huy); hàm ký và kiểm tra `HELLO2` trong `secure.py` (Nam).

---

## 3. Huy: protocol, TCP, dữ liệu và cửa sổ chính

| Phần | Phải đảm bảo | Cách kiểm tra |
| --- | --- | --- |
| Protocol (`protocol.py`) | Định dạng mọi gói TCP và UDP. Đọc đủ số byte dù dữ liệu TCP đến thành nhiều phần. Kiểm tra giới hạn độ dài; header sai thì báo `ProtocolError`. | `test_protocol.py`, gồm dữ liệu đến từng phần, tin tiếng Việt và tin có ký tự `\|`. |
| Kết nối TCP (`chat.py`) | Nhận nhiều kết nối cùng lúc, mỗi kết nối một thread. Chuyển kết nối `HI2` sang chat và `FILE2` sang phần gửi file. Hai bên cùng mở kết nối thì giữ kết nối của bên có `user_id` nhỏ hơn. | `test_chat.py`, `test_e2e.py` (hai bên mở kết nối cùng lúc mà không mất tin). |
| Chat (`chat.py`) | Chat với nhiều người cùng lúc. Bên nhận lưu tin rồi mới gửi `ACK2`; sau đó bên gửi hiện "Đã nhận". Đếm tin chưa đọc, gửi lại tin lỗi và không lưu trùng tin. | `test_chat.py`. Ba máy chat chéo: không mất tin và đếm đúng tin chưa đọc. |
| Lưu dữ liệu và sự kiện (`storage.py`, `events.py`) | Lưu tài khoản, tin nhắn, lịch sử file, cuộc gọi và cài đặt bằng SQLite. Gửi sự kiện từ phần mạng lên giao diện. | `test_storage.py`. Mở lại app vẫn còn lịch sử. |
| Cửa sổ chính và trang chat (`gui_main.py`) | Tin mới không làm mất nội dung đang gõ. Chỉ thread giao diện được cập nhật cửa sổ. Người kia offline thì khóa ô nhập. Đổi cuộc chat thì không còn nội dung cũ. | `test_gui.py`. Đang gõ bằng Unikey/EVKey mà có tin đến thì vẫn gõ tiếp được. |
| Monitor và Inspector (`monitor.py`, `inspector.py`, `gui_monitor.py`, `gui_inspector.py`) | Đo RTT bằng `PING2`/`PONG2` qua kết nối chat. Hiện các gói app gửi và nhận; mặc định ẩn nội dung tin. | `test_monitor.py`, `test_gui.py`. |

**Cho phần khác dùng:** các hàm `encode_*`, `read_*`, `parse_*` trong `protocol.py`; `chat.open_chat`, `get_conn`, `send_frame`; `storage.*`; `events.emit`, `subscribe`.

**Cần từ phần khác:** IP và cổng của người nhận từ `discovery.py` (Hoàng); `secure.wrap_client` và `wrap_server` (Nam); `filetransfer.handle_incoming_file` (Nam).

---

## 4. Nam: gửi file và bảo mật

| Phần | Phải đảm bảo | Cách kiểm tra |
| --- | --- | --- |
| Gửi file (`filetransfer.py`) | Mỗi file dùng một kết nối TCP và thread riêng, nên vẫn chat được khi đang gửi. Giới hạn 2 GB. Hủy được giữa chừng. | `test_filetransfer.py`. Gửi file trên 100 MB trong lúc chat. |
| Nhận file (`filetransfer.py`) | Hỏi người nhận trước, chờ tối đa 30 giây. Ghi vào file `.part`, nhận đủ thì đổi tên; lỗi thì xóa. Trùng tên thì lưu thành `tên (1).ext`. Chặn tên file nguy hiểm như `../x`. | So sánh SHA-256 ở hai máy. Ngắt mạng khi đang gửi: không còn file `.part`. |
| Giao diện gửi file (`gui_transfer.py`) | Hiện phần trăm, tốc độ, thời gian còn lại, lịch sử và ảnh xem trước. | `test_gui.py`. Gửi, từ chối và hủy file ở cả 2 chiều. |
| Mã hóa TCP (`secure.py`) | Chat và file dùng TLS 1.3 với khóa chung của nhóm. Không tự chuyển sang chế độ không mã hóa khi gặp lỗi. | `test_secure.py`. Máy dùng sai khóa không kết nối được. |
| Xác thực gói tìm người (`secure.py`) | Ký `HELLO2` bằng HMAC-SHA256. Bỏ gói có chữ ký sai hoặc lệch giờ quá 30 giây. | `test_secure.py`. Hai máy khác khóa không thấy nhau. |
| Chống quá tải và test bảo mật (`test_security.py`) | Giới hạn kết nối chưa xác thực từ mỗi IP. Phần giới hạn này nằm trong `chat.py`, nên khi sửa cần Huy review. | `test_security.py`. |

**Cho phần khác dùng:** `filetransfer.send_file`, `handle_incoming_file`, `answer_offer`, `cancel`; `secure.wrap_client`, `wrap_server`, `sign_hello`, `verify_hello`.

**Cần từ phần khác:** các hàm xử lý gói file trong `protocol.py` và việc chuyển kết nối `FILE2` trong `chat.py` (Huy); IP và cổng của người nhận từ `discovery.py` (Hoàng).

**Giới hạn cần nêu khi demo:** âm thanh cuộc gọi chưa được mã hóa. Cả nhóm dùng chung một khóa, nên người có khóa có thể giả làm thành viên khác.

---

## 5. Phụ trách theo tiêu chí chấm điểm

| Tiêu chí | Điểm | Phụ trách chính | Phối hợp |
| --- | --- | --- | --- |
| Tìm người qua UDP, danh sách online, trạng thái | 15 | Hoàng | Huy (hiển thị danh sách) |
| Chat TCP | 20 | Huy | Nam (TLS) |
| Gửi file, có tiến độ, lưu đúng | 15 | Nam | Huy (protocol) |
| Giao diện | 15 | Huy (cửa sổ chính, chat), Hoàng (các phần ở mục 2) | Nam (gửi file) |
| Thiết kế protocol và đóng khung | 10 | Huy | Hoàng (gói UDP), Nam (gói file) |
| Xử lý lỗi và độ ổn định | 10 | Mỗi người trong phần của mình | Cả nhóm test chéo |
| Báo cáo | 10 | Hoàng ghép bản cuối | Huy và Nam viết, kiểm tra phần của mình |
| Demo và chất lượng code | 5 | Cả nhóm | |

---

## 6. Việc còn lại trước khi nộp

| Việc | Người làm | Xong khi |
| --- | --- | --- |
| Đưa nhánh `docs/bao-cao` vào `main` | Hoàng; Huy review `gui_main.py` | `main` có thông báo khi có người online hoặc offline (yêu cầu 3.1 của đề), báo cáo và ảnh Wireshark. |
| Cập nhật báo cáo theo bản mới nhất | Hoàng ghép; Huy và Nam kiểm tra phần của mình | Nội dung khớp với app, bảng phân công khớp với file này và báo cáo dài 5–10 trang. |
| Kiểm tra lại ảnh Wireshark | Hoàng (UDP broadcast), Huy (TCP three-way handshake) | Mỗi ảnh đúng nội dung và có giải thích ngắn. |
| Test trên 2 máy thật | Cả nhóm | Đạt các mục "Cách kiểm tra" cho 2 máy: thấy nhau, chat, gửi file và gọi thoại cả 2 chiều, báo offline. |
| Test trên 3 máy thật | Cả nhóm | Cả 3 máy thấy nhau và chat chéo được; người đang gọi sẽ báo bận khi có cuộc gọi khác. |
| Chuẩn bị mạng để demo | Hoàng | Đã test trước trên router hoặc hotspot sẽ dùng và có một mạng dự phòng. |
| Tập demo 10 phút | Cả nhóm | Demo trên ít nhất 2 máy; mỗi người trình bày được phần của mình. |

**Test chéo:** Hoàng test phần của Huy, Huy test phần của Nam, Nam test phần của Hoàng.

---

## 7. Quy tắc làm việc

1. Không push thẳng lên `main`. Mỗi thay đổi làm trên nhánh riêng và mở PR.
2. Người phụ trách file nào thì review thay đổi ở file đó. Khi sửa `state.py`, định dạng gói tin hoặc hàm mà phần khác đang dùng, cần cả nhóm đồng ý.
3. Trước khi mở PR, chạy đủ 11 file test theo hướng dẫn trong [README.md](../README.md#test).
4. Không đưa `data/`, `lanlink.key` hoặc mật khẩu lên Git.
5. Về file Markdown, chỉ đưa lên `README.md` và `docs/work.md`.
