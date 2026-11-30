# CONTRACT V2 – LANLink 2.0 (bản thử nghiệm của Huy)

Tài liệu này chốt những chỗ các module chạm vào nhau ở bản 2.0: cấu trúc file, protocol V2, dữ liệu dùng chung, sự kiện gửi lên GUI, thread và lỗi.
Phạm vi tính năng và lý do thiết kế xem `LANLink_2.0_SCOPE.md`; tài liệu này là **luật để code theo**, ngắn hơn và cụ thể hơn.

- Làm trên nhánh `v2` → repo `huynov11/LanLink`. Bản CLI 1.0 giữ ở tag `v1.0-cli` (repo `socket-MMT`), **không** tương thích với V2.
- Mọi mục dưới đây đã **Chốt** và đã có code + test (M1–M7). Muốn đổi: sửa tài liệu này trước rồi mới sửa code.

---

## 0. Cấu trúc dự án

Giữ `src/` **phẳng** như V1 (không package, không `__init__.py`): ít đổi import, test chạy cùng một kiểu `python src/test_x.py`.

```
LanLink/
├── README.md · requirements.txt · .gitignore
├── src/
│   ├── state.py          hằng số + dữ liệu runtime dùng chung + state.lock
│   ├── secure.py         khóa nhóm, TLS-PSK cho TCP, ký HELLO2 (§11)
│   ├── events.py         phát/nhận sự kiện (thay ui.out của V1)
│   ├── protocol.py       đóng gói / đọc frame V2, kiểm tra dữ liệu, điểm móc inspector (tap)
│   ├── discovery.py      UDP HELLO2, danh sách peer, timeout
│   ├── chat.py           acceptor, worker, kết nối chat, ACK, PING/PONG, chuyển CALL_* cho voice
│   ├── filetransfer.py   kết nối file, accept/reject, tiến độ, hủy
│   ├── storage.py        SQLite: tài khoản, cài đặt, peer đã biết, tin, lịch sử file, lịch sử gọi
│   ├── auth.py           đăng ký / đăng nhập / đổi mật khẩu cục bộ (scrypt)
│   ├── monitor.py        RTT, biến động RTT, % probe timeout, thông lượng
│   ├── inspector.py      bộ đệm vòng các frame TX/RX
│   ├── voice.py          gọi thoại 1-1: báo hiệu CALL_*, âm thanh UDP, bộ đệm jitter
│   ├── gui_app.py        file chạy chính: tham số, Bridge, run_bg, bật/tắt phiên
│   ├── gui_theme.py      màu dark/light + Qt stylesheet
│   ├── gui_widgets.py    avatar, biểu đồ đường, thẻ số liệu, hàm định dạng
│   ├── gui_login.py      đăng nhập / đăng ký
│   ├── gui_main.py       cửa sổ chính, trang chat, tray, thông báo, hộp thoại nhận file
│   ├── gui_transfer.py   Trung tâm truyền file + thẻ file dùng chung với chat
│   ├── gui_monitor.py · gui_inspector.py · gui_settings.py · gui_call.py
│   └── test_*.py
├── data/                 dữ liệu mỗi instance (lanlink.db, gui.ini, downloads/) + khóa nhóm data/lanlink.key — gitignore
└── docs/  CONTRACT_V2.md · LANLink_2.0_SCOPE.md · assets/
```
`lanchat.py` và `ui.py` của V1 **bị bỏ** trên nhánh `v2` (CLI nằm ở tag `v1.0-cli`).

**Chạy** (từ gốc repo):
```
python src/gui_app.py --data data/huy [--port 5000] [--broadcast 127.255.255.255] [--insecure]
python src/gui_app.py --gen-key        # một lần cho cả nhóm: tạo data/lanlink.key rồi thoát
```
- `--data`: thư mục dữ liệu riêng của instance (DB, file nhận). Khóa bằng `lanlink.lock`: 2 cửa sổ không dùng chung 1 thư mục.
- Tên hiển thị và `user_id` lấy từ **tài khoản** (màn hình đăng nhập/đăng ký), không còn tham số `--name`.
- `--port`: bỏ trống → lấy cổng trống đầu tiên từ 5000 (2 cửa sổ trên 1 máy không cần tự chọn cổng).
- `--broadcast 127.255.255.255`: test nhiều cửa sổ trên 1 máy không có mạng.
- Thư mục nhận file mặc định `downloads/` **tính theo `--data`** (ví dụ `data/huy/downloads`).
- Khóa nhóm: `data/lanlink.key` ở gốc repo (chung cho mọi `--data`) hoặc biến môi trường `LANLINK_KEY`. Thiếu → hộp thoại báo lỗi, app dừng. `--insecure`: chạy không mã hóa, chỉ để chụp Wireshark (§11).

**Ai import ai**
```
gui_*.py      ──► mọi module bên dưới
voice.py      ──► chat, protocol, storage, events, state
monitor.py    ──► chat, protocol, events, state
chat.py       ──► filetransfer (giao kết nối FILE2), protocol, secure, storage, events, state
filetransfer.py ──► protocol, secure, storage, events, state
discovery.py  ──► protocol, secure, events, state
inspector.py  ──► protocol, events, state
secure.py     ──► state
auth.py       ──► protocol, storage
storage.py, protocol.py ──► state (protocol chỉ lấy hằng số; storage không import file nào của dự án)
events.py, state.py ──► (không import file nào của dự án)
```
Không có import vòng: `filetransfer` không import `chat`; `chat` gọi `monitor`/`voice` qua 2 biến móc `chat.on_pong`, `chat.on_call` (monitor/voice tự gán khi `start()`).

**Quy tắc**
1. Import module rồi gọi qua tên module (`import chat` → `chat.send_text(...)`), không `from chat import ...` (trừ widget của `gui_widgets`).
2. Hằng số chỉ khai báo trong `state.py`.
3. Import một file không mở socket, không chạy thread, không mở DB.
4. Module mạng **không** biết đến Qt và **không** `print`: mọi thông báo đi qua `events.emit(...)`.
5. Hàm có thể **chặn** (kết nối TCP, gửi tin, gọi) chạy qua `gui_app.run_bg(fn, *args)`.
   Truy vấn SQLite ngắn (tải lịch sử, lưu cài đặt) được gọi thẳng trên thread GUI — DB cục bộ, mỗi lệnh vài ms.

---

## 1. Môi trường & hằng số

- Python 3.11+ **có TLS-PSK** trong `ssl` (`ssl.SSLContext.set_psk_server_callback`; kiểm tra: `python -c "import ssl; print(hasattr(ssl.SSLContext,'set_psk_server_callback'))"`; đã chạy trên 3.15.2, bản thấp nhất chưa kiểm chứng). Thư viện ngoài (ghi trong `requirements.txt`): `PySide6==6.12.0` (GUI), `sounddevice==0.5.6` (micro/loa; thiếu thì vẫn chạy, chỉ tắt gọi thoại).
- Thư viện chuẩn: `socket`, `ssl`, `threading`, `queue`, `sqlite3`, `uuid`, `hashlib`, `hmac`, `secrets`, `struct`, `time`, `os`, `argparse`.

| Hằng số | Giá trị | Ghi chú |
|---|---|---|
| `UDP_PORT` | 9999 | discovery (đề bài) |
| `BROADCAST_INTERVAL` | 3 s | đề bài |
| `PEER_TIMEOUT` | 10 s | đề bài, so bằng `time.monotonic()`, quét mỗi 0,2 s |
| `DEFAULT_TCP_PORT` | 5000 | |
| `CONNECT_TIMEOUT` | 3 s | |
| `HEADER_TIMEOUT` | 10 s | kết nối mới phải gửi xong frame đầu trong thời gian này |
| `MAX_FIELD` | 255 byte | một trường header |
| `MAX_NAME` | 32 ký tự | tên hiển thị |
| `MAX_MSG` | 65536 byte | nội dung một tin |
| `MAX_DATAGRAM` | 1200 byte | gói UDP tối đa |
| `CHUNK` | 65536 byte | khối gửi file |
| `MAX_FILE_SIZE` | 2 GiB | file lớn hơn → `FILE_REJECT2 ... too_large` |
| `ACCEPT_TIMEOUT` / `RESULT_TIMEOUT` | 30 s / 30 s | chờ người nhận bấm Nhận / chờ `FILE_RESULT2` |
| `PROBE_INTERVAL` / `PROBE_TIMEOUT` | 1 s / 3 s | monitor |
| `MAX_WORKERS` | 64 | kết nối đang xử lý cùng lúc; quá → đóng ngay |
| `MAX_INSPECTOR_EVENTS` | 2000 | bộ đệm vòng của inspector |
| `CALL_RING_TIMEOUT` / `MEDIA_IDLE_TIMEOUT` | 30 s / 5 s | đổ chuông (2 bên hiện đếm ngược, hết giờ tự ngắt) / không còn gói âm thanh |
| `AUDIO_FORMAT` | `pcm16le-16000-mono-20ms` | 320 mẫu = 640 byte mỗi khung |
| `JITTER_PREBUFFER` / `JITTER_MAX` | 3 / 10 khung | 60 ms / 200 ms |
| `DOWNLOAD_DIR` | `downloads/` | đề bài (tính theo `--data`) |
| `HELLO_MAX_SKEW` | 30 s | `HELLO2` lệch giờ hơn mức này → bỏ (chống phát lại) |
| `PREAUTH_TIMEOUT` | 3 s | bắt tay TLS + đọc loại frame đầu phải xong trong thời gian này (lấy `min` với `HEADER_TIMEOUT`) |
| `MAX_PREAUTH_PER_IP` | 4 | kết nối chưa xác thực cùng lúc từ 1 IP; quá → đóng ngay |

**Định danh**
- `user_id`: UUID4 dạng chuẩn chữ thường có gạch, 36 ký tự. **Mọi dict và bảng đều lấy khóa theo `user_id`**, không theo tên, không theo IP. Tạo khi đăng ký tài khoản, không đổi khi đổi tên.
- Tên hiển thị: 1–32 ký tự, không chứa `|`, CR, LF hay ký tự điều khiển. **Được trùng** giữa các máy.
- Username (đăng nhập cục bộ): `[a-z0-9_.-]{3,32}`, không bao giờ gửi qua mạng.
- Trạng thái: `online` | `away`.
- ID khác (`message_id`, `transfer_id`, `probe_id`, `call_id`): cùng dạng UUID4.

---

## 2. Quy tắc chung của frame V2

- Mọi trường header là UTF-8, **kết thúc bằng `|`** (kể cả trường cuối, kể cả gói UDP).
- Trường không được rỗng (trừ khi ghi rõ), không dài quá `MAX_FIELD` byte, không chứa CR/LF.
- Trường số: chỉ chữ số ASCII (`isascii() and isdecimal()`), nằm trong giới hạn ghi ở từng frame.
- Trường ID: đúng dạng UUID4 chuẩn ở mục 1.
- Phần nội dung (`MSG2`, byte file) đọc **theo độ dài**, không tìm `|` → nội dung được chứa `|`.
- Tên loại frame có hậu tố `2`: peer V1 gặp `HI2`/`HELLO2` sẽ thấy loại lạ và đóng kết nối, không đọc nhầm.
- Sai bất kỳ điều nào → `protocol.ProtocolError` → đóng **đúng** kết nối đó, phát `service_error`. Không crash.

---

## 3. UDP discovery

```
HELLO2|<user_id>|<display_name>|<tcp_port>|<status>|<caps>|<timestamp>|<mac>|
ví dụ: HELLO2|3f2b...-...|Huy|5001|online|chat,file,monitor,voice|1795897200|9f2c...(64 hex)|
mac = HMAC-SHA256(khóa nhóm, mọi byte đứng trước mac, tính cả "<timestamp>|")
```
- Nhận: `secure.verify_hello` kiểm tra `mac` (`hmac.compare_digest`) và `|giờ máy − timestamp| ≤ HELLO_MAX_SKEW` **trước** `protocol.parse_hello`; sai → bỏ im lặng. `--insecure`: gói chỉ có 6 trường đầu như cũ (hai chế độ không thấy nhau).
- `caps`: token ASCII nối bằng `,` trong số `chat,file,monitor,voice`. `voice` chỉ có khi máy mở được micro + loa.
- Gửi mỗi 3 s và **ngay khi** đổi status/tên. Socket: `SO_REUSEADDR` + `SO_BROADCAST`. Broadcast mặc định gửi riêng qua từng card mạng (giữ cách V1). Sau mỗi lần broadcast, gửi thêm cùng gói đó **thẳng tới IP của từng peer đã thấy** (mạng có thể làm mất broadcast ở một chiều); không làm vậy khi `--broadcast` là `127.x`. **Không** trả lời ngay khi nhận `HELLO2` (tránh vòng lặp vô tận).
- Nhận: gói sai hoặc dài quá `MAX_DATAGRAM` → bỏ qua im lặng. IP lấy từ `recvfrom`, không tin IP trong gói. 1 peer nghe từ nhiều IP → giữ IP ổn định, ưu tiên IP cùng LAN.
- `user_id` của chính mình → bỏ qua. Cùng ID mà khác port → `service_error` "trùng ID" (1 lần), không gộp.
- Peer mới → `peer_online`; đổi tên/status/endpoint → `peer_updated`; quá `PEER_TIMEOUT` → xóa khỏi `state.peers` + `peer_offline`.
- Chỉ quảng bá **sau khi** TCP listener đã bind thành công.

---

## 4. TCP

**Mọi kết nối TCP (chat và file) chạy trong TLS 1.3 với khóa chia sẻ trước (TLS-PSK).** Bên mở gọi `secure.wrap_client` ngay sau `create_connection` (trong hạn `CONNECT_TIMEOUT`); bên nhận gọi `secure.wrap_server` trong **worker**, không trong acceptor. Khóa sai → bắt tay thất bại (`ssl.SSLError`, lớp con của `OSError`) → đóng. Mọi frame dưới đây đi bên trong TLS.

Frame đầu tiên của kết nối quyết định loại: `HI2` = chat, `FILE2` = file, khác → đóng.
Acceptor không đọc gì, chỉ giao socket cho worker (tối đa `MAX_WORKERS`, và tối đa `MAX_PREAUTH_PER_IP` kết nối **chưa xác thực** mỗi IP; quá → đóng ngay). Worker bắt tay TLS + đọc loại frame đầu trong `min(PREAUTH_TIMEOUT, HEADER_TIMEOUT)`, phần còn lại của frame đầu trong `HEADER_TIMEOUT`.

### 4.1 Kết nối chat (mỗi cặp peer một kết nối, hai chiều)
```
A → B   HI2|<A_user_id>|<A_display_name>|          bên mở gửi trước
B → A   HI2|<B_user_id>|<B_display_name>|          bên nhận trả lời ngay
        ── từ đây hai chiều, bất kỳ lúc nào ──
MSG2|<message_id>|<length>|<length byte UTF-8>     length ≤ MAX_MSG
ACK2|<message_id>|                                 bên nhận trả SAU KHI đã lưu tin
PING2|<probe_id>|                                  monitor
PONG2|<probe_id>|                                  trả ngay khi nhận PING2
CALL_*2 ...                                        báo hiệu gọi thoại (mục 4.4)
BYE2|                                              ngắt kết nối hoặc thoát
```
- A kiểm tra `B_user_id` trả về đúng ID mong đợi (lấy từ discovery); sai → đóng, báo lỗi.
- B kiểm tra `A_user_id` không phải ID của mình.
- **Kết nối trùng:** giữ kết nối do bên có `user_id` nhỏ hơn (so chuỗi) **mở**; cùng một bên mở lại thì kết nối mới thay kết nối cũ. Dọn theo đúng đối tượng `Conn` (`is`).
- **Ghi socket:** mỗi kết nối có `send_lock` riêng; mọi frame gửi bằng **một** `protocol.send()` trong `send_lock`. Không giữ `state.lock` khi gửi.
- **Trạng thái tin gửi:** `pending` → `sent` (sendall xong) → `delivered` (nhận ACK2). Lỗi → `failed`. Trạng thái **không đi lùi** (ACK2 tới trước khi kịp đánh `sent` vẫn giữ `delivered`). Gửi lại tin `failed` dùng **cùng** `message_id`.
- **Tin nhận:** nếu `message_id` đã có → không lưu lại, vẫn trả ACK2. Lưu DB lỗi → **không** ACK.
- Khởi động lại app: tin còn `pending` → `failed` (không còn thread nào gửi).

### 4.2 Kết nối file (mỗi file một kết nối riêng)
```
S → R   FILE2|<sender_id>|<transfer_id>|<filename>|<size>|
R → S   FILE_ACCEPT2|<transfer_id>|
   hoặc FILE_REJECT2|<transfer_id>|<reason>|      → S đóng kết nối
S → R   <size> byte thô
R → S   FILE_RESULT2|<transfer_id>|<ok|error>|<reason>|
```
- R chỉ nhận file từ `sender_id` đang có trong `state.peers` (hoặc đang có kết nối chat) **và** đúng IP đó; sai → `invalid`, không hỏi người dùng.
- `size` ≤ `MAX_FILE_SIZE` (sai → `too_large`); ổ đĩa không đủ chỗ → `io_error`.
- `filename`: từ chối nếu rỗng, `.`, `..`, chứa `/ \ : * ? " < > |` hay ký tự điều khiển, tên thiết bị Windows (`CON`, `PRN`, `AUX`, `NUL`, `COM1–9`, `LPT1–9`), kết thúc bằng dấu chấm/khoảng trắng, dài quá `MAX_FIELD` byte.
- R hỏi người dùng (sự kiện `file_offer`), quá `ACCEPT_TIMEOUT` → `FILE_REJECT2|...|timeout|`.
- R ghi `<download_dir>/recv-<transfer_id>.part`, nhận đủ mới đổi tên; trùng tên → `tên (1).ext` (giữ chỗ bằng `open(path, "x")` nên 2 file cùng tên nhận cùng lúc không đè nhau). Lỗi/hủy → xóa `.part`.
- S chỉ báo **completed** khi nhận `FILE_RESULT2 ok`; gửi hết byte mà không có kết quả → `unconfirmed`.
- **Hủy:** bên nào hủy thì `shutdown` socket; bên kia thấy đứt kết nối → `failed`/`cancelled`.
- Trạng thái transfer: `queued → connecting → waiting` (S) / `offered` (R) `→ transferring → verifying → completed | failed | rejected | cancelled | unconfirmed`.

### 4.3 Giá trị kiểm tra — tóm tắt
| Trường | Giới hạn |
|---|---|
| `length` (MSG2) | 0 … `MAX_MSG` |
| `size` (FILE2) | 0 … `MAX_FILE_SIZE` (frame chấp nhận tới 10^15, filetransfer kiểm tra giới hạn thật) |
| `tcp_port`, `udp_port` | 1 … 65535 |
| loại frame trên kết nối chat | `MSG2, ACK2, PING2, PONG2, BYE2, CALL_OFFER2, CALL_ACCEPT2, CALL_REJECT2, CALL_BUSY2, CALL_CANCEL2, CALL_END2` |
| `reason` | `ok, rejected, timeout, too_large, invalid, io_error, cancelled, busy, unsupported, hangup, lost` |

### 4.4 Gọi thoại
Báo hiệu đi trên kết nối chat (tin cậy):
```
A → B   CALL_OFFER2|<call_id>|<udp_port của A>|<format>|
B → A   CALL_ACCEPT2|<call_id>|<udp_port của B>|<format>|      hoặc
        CALL_REJECT2|<call_id>|<reason>|   CALL_BUSY2|<call_id>|
A → B   CALL_CANCEL2|<call_id>|                                 A hủy khi đang đổ chuông / hết 30 s
↔       CALL_END2|<call_id>|<reason>|                           hangup | lost | io_error | unsupported
```
Âm thanh đi **UDP unicast** giữa 2 cổng động (không dùng 9999), mỗi gói 1 khung 20 ms. **Gói âm thanh KHÔNG mã hóa, KHÔNG xác thực** (nhóm quyết định bỏ qua; chỉ báo hiệu `CALL_*` được TLS bảo vệ):
```
header 30 byte (struct "!2sBB16sIIH"): magic "LL" | version 1 | type 1 | call_id (16 byte) | seq | timestamp | payload_len
payload 640 byte PCM16 little-endian, mono, 16 kHz
```
- Chỉ **1** cuộc gọi mỗi instance; đang bận → `CALL_BUSY2`. `format` khác `AUDIO_FORMAT` hoặc không có micro/loa → `CALL_REJECT2 ... unsupported`.
- Luôn dùng micro/loa **mặc định của hệ thống**, app không cho chọn. Micro chỉ mở **sau khi** đã chấp nhận. Không ghi âm, không lưu âm thanh.
- Bên nhận chỉ nhận gói đúng `call_id` **và** đúng IP/cổng của peer; gói khác bị đếm `bad` và bỏ.
- Tắt micro vẫn gửi khung im lặng (seq liên tục). Mất gói → phát im lặng, không gửi lại. Bộ đệm jitter tối đa `JITTER_MAX` khung: đầy thì bỏ khung cũ nhất để độ trễ không tăng mãi.
- Không nhận gói âm thanh quá `MEDIA_IDLE_TIMEOUT` hoặc kết nối chat đóng → kết thúc với `lost`.
- Lịch sử cuộc gọi lưu trong bảng `call_history`.

---

## 5. Dữ liệu runtime – `state.py`

Một lock: `state.lock`. Mọi đọc/ghi các biến dưới đây nằm trong `with state.lock:`; **không** gửi/nhận socket, truy vấn DB hay `events.emit` khi đang giữ lock (copy ra rồi thả lock).

| Biến | Kiểu | Module ghi |
|---|---|---|
| `me` | `{"user_id", "name", "port", "status", "caps"}` | gui_app (đăng nhập), discovery (status/tên) |
| `peers` | `user_id → {"name", "ip", "port", "status", "caps", "last_seen"(monotonic)}` | discovery |
| `chats` | `user_id → chat.Conn` (`sock`, `send_lock`, `opener`, `ip`) | chat |
| `current` | `user_id` hoặc `None`: cuộc trò chuyện **đang thật sự được xem** | chat (`set_current`, GUI gọi) |
| `unread` | `user_id → int` | chat |
| `transfers` | `transfer_id → dict` (mục 4.2 + `sock`, `cancel`, `answer`, `answered`) | filetransfer |
| `traffic` | `user_id → [tx_bytes, rx_bytes]` payload ứng dụng | chat, filetransfer (`state.add_traffic`) |
| `download_dir` | đường dẫn thư mục nhận file | gui_app, gui_settings |

`state.reset()` xóa toàn bộ khi đăng xuất. Tin nhắn luôn có dạng:
```
{"id", "peer_id", "dir": "in"|"out", "text", "ts"(epoch UTC, float), "status"}
```

---

## 6. Sự kiện – `events.py`

Module mạng gọi `events.emit(kind, **data)`; GUI đăng ký 1 lần (`gui_app._forward`) và chuyển sang thread GUI bằng Qt signal (queued). `emit` an toàn đa thread, không chặn, nuốt lỗi của người nghe.

| `kind` | `data` | Ai phát |
|---|---|---|
| `peer_online` / `peer_updated` | `peer_id`, `peer` (bản copy) | discovery |
| `peer_offline` | `peer_id` | discovery |
| `connection_changed` | `peer_id`, `state` (`connecting/connected/closed/failed`), `reason` | chat |
| `message_added` | `msg` (dict mục 5) — cả tin đến và tin mình vừa tạo | chat |
| `message_status` | `msg_id`, `peer_id`, `status` | chat |
| `unread_changed` | `peer_id`, `count` | chat |
| `file_offer` | `transfer_id`, `peer_id`, `name`, `size`, `ip` | filetransfer |
| `transfer_updated` | `transfer` = `{id, peer_id, dir, name, size, done, status, reason, speed(B/s), path, ts}` | filetransfer (tối đa 5 lần/s mỗi transfer) |
| `monitor_sample` | `sample` = `{peer_id, t, rtt_ms, rtt_avg, rtt_var, timeout_pct, tx_bps, rx_bps, stale, tx_total, rx_total}` (thiếu dữ liệu → `None`) | monitor (1 lần/s mỗi peer có kết nối) |
| `protocol_event` | `event` = `{id, t, transport, dir, peer, type, header_len, payload_len, total, hex, text, hidden}` | inspector |
| `call_state` | `call` = `{id, peer_id, dir, state(ringing_out/ringing_in/active/ended), reason, mute, started, connected}` | voice |
| `call_stats` | `stats` = `{id, level_in, level_out, sent, recv, lost, late, dup, buffer, duration}` | voice (2 lần/s khi đang gọi) |
| `service_error` | `where`, `message` | mọi module; lỗi trong `run_bg` có `where` = tên hàm |

Inspector **không** làm protocol import nó: `protocol.tap = None`; khác `None` thì `protocol.send()`, các hàm đọc frame và discovery gọi `tap(transport, dir, where, frame)`. Byte file và gói âm thanh **không** đi qua tap. Nội dung `MSG2` ẩn mặc định (`inspector.show_payload`).

---

## 7. Chữ ký hàm chính

### `protocol.py`
| Hàm | Mô tả |
|---|---|
| `ProtocolError` | dữ liệu sai định dạng |
| `recv_exact`, `read_until_bar`, `read_size`, `read_id`, `read_name` | đọc + kiểm tra trường |
| `valid_id(s)`, `valid_name(s)` → `bool` | dùng lại ở discovery, auth, GUI |
| `send(sock, frame, lock=None)` | `sendall` 1 frame (trong `lock`); lỗi → `ConnectionError`. Chỗ duy nhất ghi socket chat |
| `encode_hi / msg / ack / ping / pong / bye`, `read_hi(sock, kind=None)` | chat |
| `read_chat_frame(sock)` → tuple `(kind, ...)` | mọi frame sau `HI2`, gồm `CALL_*` |
| `encode_file`, `read_file_header`, `encode_file_accept / reject`, `read_file_reply`, `encode_file_result`, `read_file_result` | file |
| `encode_call_offer / accept / reject / busy / cancel / end` | gọi thoại |
| `encode_hello`, `parse_hello(data) -> dict`, `encode_media`, `parse_media(data)` | UDP |

### `chat.py`
`start_server(port)`, `stop()`, `open_chat(peer_id) -> bool`, `send_text(peer_id, text, mid=None) -> msg` (mid = gửi lại), `send_frame(peer_id, frame) -> bool`, `leave(peer_id)`, `close_all()`, `set_current(peer_id | None)`, `load_unread(owner)`, `history(peer_id, limit=200, before_ts=None)`, `get_conn(peer_id)`.

### `discovery.py`
`start_discovery(broadcast)`, `stop_discovery()`, `send_hello()`, `list_peers()`, `get_peer(peer_id)`, `set_status(status)`, `set_name(name)`.

### `filetransfer.py`
`send_file(peer_id, path) -> transfer_id` (lỗi kiểm tra ngay → `ValueError`), `answer_offer(tid, accept)`, `cancel(tid)`, `cancel_all()`, `active_count()`, `handle_incoming_file(sock, addr)`, `safe_filename(name)`, `human_size(n)`.

### `storage.py` / `auth.py`
`open_db(path)`, `close()`; users, settings (`DEFAULT_SETTINGS`), `upsert_peer`, `known_peers`, `add_message`, `set_message_status`, `load_messages`, `mark_read`, `unread_counts`, `search_peers`, `add/update/load_transfer(s)`, `add/update/load_call(s)`.
`auth.register(username, display_name, password, confirm)`, `auth.login(username, password)`, `auth.change_password(uid, old, new)` → lỗi `AuthError`.

### `monitor.py` / `inspector.py` / `voice.py`
`monitor.start() / stop()`, `monitor.sample(peer_id)`. `inspector.start() / stop() / snapshot() / clear()`.
`voice.start() / stop()`, `voice.call(peer_id) -> call_id` (chặn, qua `run_bg`), `accept()`, `reject()`, `hangup()`, `set_mute(bool)`, `current()`, `available()`, `list_devices()`.

### `gui_app.py`
`run_bg(fn, *args, done=None)`: chạy trên thread lệnh; lỗi → `service_error`; `done(kết quả)` gọi lại trên thread GUI.
`App.start_session(user)` / `stop_session()`: bật/tắt server TCP, discovery, inspector, monitor, voice theo thứ tự. Sau `PEER_TIMEOUT` (10 s) chưa thấy peer nào → `service_error` (`where="security"`) nhắc kiểm tra khóa / giờ / tường lửa.
`security_problem(insecure)`: nạp khóa + `secure.enable`; trả câu lỗi hoặc `None` (gọi trong `main()` trước màn hình đăng nhập).

### `secure.py`
`gen_key(path=KEY_FILE)` (đã có → `FileExistsError`), `load_key(path=KEY_FILE) -> bytes | None` (sai định dạng → `ValueError`), `enable(key)` (Python thiếu TLS-PSK → `RuntimeError`), `disable()` (test), `enabled()`, `wrap_server(sock)`, `wrap_client(sock)`, `sign_hello(data) -> bytes`, `verify_hello(data) -> bytes | None`. Chưa `enable()` thì mọi hàm để dữ liệu đi nguyên.

---

## 8. Thread

| Thread | Chờ gì | Ghi chú |
|---|---|---|
| GUI (main) | sự kiện Qt | không gọi hàm mạng có thể chặn |
| Lệnh (`run_bg`) | hàng đợi lệnh | connect, gửi tin, gọi… chạy tuần tự |
| UDP broadcaster / listener / reaper | hẹn giờ / gói UDP / hẹn giờ 1 s | discovery |
| TCP acceptor | `accept()` | giao ngay cho worker |
| Worker → receiver | socket | 1 thread mỗi kết nối; chat: đọc frame, trả ACK2/PONG2, chuyển CALL_* |
| File sender / receiver | file + socket | 1 thread mỗi transfer |
| Monitor | hẹn giờ 1 s | PING2 mọi peer đang có kết nối chat |
| Voice: sender / receiver / watchdog + callback sounddevice | hàng đợi / UDP / hẹn giờ 0,5 s | chỉ khi đang gọi; callback âm thanh không làm I/O mạng |

Đăng xuất / thoát: `voice.stop` (CALL_END2) → hủy file → `monitor.stop` → `discovery.stop` → `chat.stop` (BYE2, hạn 1 s) → `inspector.stop` → `state.reset`; thoát hẳn thì đóng DB. Không `join()` trên thread GUI.

---

## 9. Mốc

| Mốc | Nội dung | Kiểm chứng |
|---|---|---|
| M1 | `protocol.py` V2 | `test_protocol.py` |
| M2 | `state`, `events`, `discovery`, `chat` + GUI | `test_discovery.py`, `test_chat.py`, `test_gui.py` |
| M3 | `storage.py` | `test_storage.py` |
| M4 | File V2 + Trung tâm truyền file | `test_filetransfer.py`, `test_gui.py` |
| M5 | Monitor + Inspector | `test_monitor.py`, `test_gui.py` |
| M6 | Auth, theme, settings | `test_storage.py`, `test_gui.py` |
| M7 | Voice | `test_voice.py`, `test_e2e.py` |
| M8 | Bảo mật: TLS-PSK, ký HELLO2, giới hạn kết nối chưa xác thực | `test_secure.py`, `test_security.py`, `test_e2e.py` (có khóa) |
| — | 2 instance thật, 2 tiến trình | `test_e2e.py` |

---

## 10. Không làm

Server trung tâm, Internet/NAT, chat nhóm, video, gửi tiếp file bị đứt, mã hóa/xác thực **gói âm thanh**, khóa riêng cho từng người (cả nhóm chung 1 khóa), hàng đợi tin khi peer offline, tương thích ngược với V1, CLI trên nhánh `v2`, sao lưu/khôi phục (P2), avatar ảnh (mọi nơi dùng chữ cái đầu; cột `users.avatar_path` không còn dùng), thu nhỏ xuống khay khi đóng cửa sổ (nút X thoát app; icon khay chỉ để hiện thông báo và menu mở/thoát), chọn micro/loa trong app.

---

## 11. Bảo mật

Thiết kế, lỗ hổng đã tìm thấy (kèm kết quả chạy thật) và giới hạn: `docs/bao-mat-thiet-ke-v2.md`.

- **Khóa nhóm:** 32 byte ngẫu nhiên, `data/lanlink.key` (tạo bằng `--gen-key`, chép tay sang mọi máy; `data/` đã gitignore) hoặc `LANLINK_KEY` (64 hex). `gui_app` nạp khóa trước màn hình đăng nhập; thiếu/sai → dừng. Không bao giờ tự sinh khóa, không bao giờ tự lùi về không mã hóa; chỉ `--insecure` (người dùng tự bật, mọi máy cùng bật) mới tắt.
- **TCP:** TLS 1.3 + PSK, không chứng chỉ (`CERT_NONE`, `check_hostname=False`), `num_tickets = 0` (bên đóng trước mà chưa đọc session ticket → Windows gửi RST, bên kia có thể mất dữ liệu cuối).
- **UDP `HELLO2`:** `timestamp` + HMAC-SHA256 (§3).
- **Chống quá tải:** §4 (`MAX_PREAUTH_PER_IP`, `PREAUTH_TIMEOUT`).
- **Không bảo vệ:** gói âm thanh; người có khóa vẫn giả được người khác trong nhóm; metadata (ai nối ai, kích thước, thời điểm); dữ liệu lưu trên đĩa (`lanlink.db`).
- **Inspector** đọc ở tầng frame (trước khi mã hóa) nên vẫn hiện frame dạng chữ; Wireshark mới thấy dữ liệu đã mã hóa.
- Test: `test_secure.py` (hàm của `secure`), `test_security.py` (6 lỗ hổng phải bị chặn), `test_e2e.py` (2 tiến trình chạy có khóa).
