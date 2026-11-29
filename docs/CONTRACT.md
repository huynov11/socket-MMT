# CONTRACT – Các điểm nhóm đã chốt

Tài liệu này quy định những chỗ mà code của người này chạm vào code của người khác: protocol, dữ liệu dùng chung, chữ ký hàm và quy ước. Những gì nằm **bên trong** phần của mỗi người thì người đó tự quyết.
Muốn sửa bất kỳ mục nào ở đây thì **cả nhóm phải đồng ý**.

Phân công (theo `work.md`): **Hoàng**: discovery + UI · **Huy**: chat TCP · **Nam**: truyền file + kiểm thử.

---

## 0. Cấu trúc dự án

```
LAN-Chat/
├── README.md · requirements.txt · .gitignore   ← chỉ 3 file này ở gốc
├── src/                    ← toàn bộ code, để phẳng (không thư mục con, không __init__.py)
│   ├── lanchat.py          Hoàng  file chạy chính
│   ├── state.py            cả nhóm  hằng số + dữ liệu dùng chung + lock
│   ├── ui.py               Hoàng
│   ├── discovery.py        Hoàng
│   ├── protocol.py         Huy
│   ├── chat.py             Huy
│   ├── filetransfer.py     Nam
│   ├── secure.py           Nam  khóa nhóm, TLS-PSK, ký HELLO (xem §10)
│   └── test_*.py           test của từng người
└── docs/
    ├── CONTRACT.md · work.md
    ├── LANLink_2.0_SCOPE.md   đề xuất GUI 2.0 (chưa chốt) · assets/ ảnh mockup
    ├── report/             báo cáo (Hoàng ghép)
    └── wireshark/          ảnh chụp (Nam)
```
Luôn chạy lệnh từ **gốc repo**: `python src/lanchat.py ...`, `python src/test_protocol.py`. Thư mục `downloads/` được tạo ở gốc repo và không đẩy lên git.

**File nào import file nào**
```
                 lanchat.py
       ┌──────────┼──────────┬──────────────┐
       ▼          ▼          ▼              ▼
  discovery.py  chat.py ◄──► filetransfer.py   ui.py
       │          │   └──────┬──────┘          │
       │          ▼          ▼                 │
       │       protocol.py                     │
       └──────────┴──────► state.py ◄──────────┘
```
`state.py` và `protocol.py` không import file nào khác của dự án. `chat.py` và `filetransfer.py` import lẫn nhau, xem quy tắc 1.

**Quy tắc**
1. Với file của dự án, luôn viết `import chat` rồi gọi `chat.get_current()`. **Không** viết `from chat import get_current`: cách đó làm hỏng import vòng tròn giữa `chat` và `filetransfer`, và làm gán `state.current = ...` không có tác dụng.
2. Hằng số chỉ khai báo trong `state.py`; dùng `state.MAX_MSG`, không tự gõ số.
3. Import một file không được làm gì: không mở socket, không chạy thread ở cấp module. Mọi thứ chỉ khởi động khi `lanchat.py` gọi.
4. Không dùng `print`; dùng `ui.out()`. Chỉ `ui.py` được `print`.
5. Mỗi người chỉ sửa file của mình. `state.py` và CONTRACT.md chỉ sửa khi cả nhóm đồng ý.

---

## 1. Môi trường & hằng số

- Python có hỗ trợ TLS-PSK trong module `ssl` (`SSLContext.set_psk_server_callback`; đã chạy trên 3.15.2, bản thấp nhất chưa kiểm chứng). Chỉ dùng thư viện chuẩn (`socket`, `threading`, `os`, `time`, `argparse`, `ssl`, `hmac`) + `prompt_toolkit` (`pip install prompt_toolkit`).
- Chạy chương trình:
  ```
  python src/lanchat.py --name Quan [--port 5000] [--broadcast <broadcast>]
  ```
  Khi test nhiều instance trên 1 máy không có mạng: `--broadcast 127.255.255.255`, mỗi instance một `--port` khác nhau.

| Hằng số | Giá trị | Ghi chú |
|---|---|---|
| `UDP_PORT` | 9999 | cổng discovery |
| `BROADCAST_INTERVAL` | 3 s | chu kỳ gửi HELLO |
| `PEER_TIMEOUT` | 10 s | quá thời gian này không nghe thấy → offline |
| `DEFAULT_TCP_PORT` | 5000 | |
| `MAX_FIELD` | 255 byte | độ dài tối đa của một trường header |
| `MAX_MSG` | 65536 byte | độ dài tối đa một tin chat |
| `CHUNK` | 65536 byte | kích thước khối khi gửi file |
| `CONNECT_TIMEOUT` | 3 s | kết nối + bắt tay TLS |
| `HELLO_MAX_SKEW` | 30 s | gói `HELLO` lệch giờ hơn mức này thì bỏ |
| `DOWNLOAD_DIR` | `downloads/` | |

- **Tên người dùng:** 1–32 ký tự, **không chứa `|` và xuống dòng**, phải duy nhất trong LAN. Tiếng Việt có dấu được phép.
- **Trạng thái:** `online` hoặc `away`.

---

## 2. Protocol UDP – discovery (Hoàng)

```
HELLO|<name>|<tcp_port>|<status>|<timestamp>|<mac>
ví dụ: HELLO|Quan|5000|online|1795897200|9f2c...(64 ký tự hex)
mac = HMAC-SHA256(khóa nhóm, "HELLO|<name>|<tcp_port>|<status>|<timestamp>")
```
Mã hóa UTF-8, gửi trong một datagram. `timestamp` là giây Unix lúc gửi. Chạy `--insecure` thì gói chỉ có 4 trường đầu như cũ.

**Gửi**
- Mỗi 3 giây gửi một lần. Khi người dùng gõ `/status` thì **gửi ngay**, không chờ đến chu kỳ tiếp theo.
- Socket UDP: bật `SO_REUSEADDR` và `SO_BROADCAST`, bind vào `""`.

**Nhận**
- Kiểm tra `mac` (bằng `hmac.compare_digest`) và `timestamp` lệch giờ máy mình không quá `HELLO_MAX_SKEW` (`secure.verify_hello`).
- Tách phần còn lại bằng `|`. Gói chỉ hợp lệ khi:
  - có đủ 4 trường, trường đầu là `HELLO`;
  - port là số từ 1 đến 65535;
  - status là `online` hoặc `away`.
- Gói sai thì **bỏ qua, không báo gì**.
- IP lấy từ địa chỉ trả về của `recvfrom`, không gửi IP trong gói.
- Gói có cùng name **và** cùng port với mình là gói của chính mình, bỏ qua. Cùng name nhưng khác port thì in `[!] Tên <name> bị trùng`.
- Khi có người mới xuất hiện: `[*] <name> is online`. Khi quá 10 s không nghe thấy họ: xóa khỏi `peers` và in `[*] <name> went offline`.

---

## 3. Protocol TCP – chat & file (Huy định nghĩa, Nam dùng)

- Mỗi trường header kết thúc bằng `|`.
- `length` và `size` tính theo **byte**, không tính theo số ký tự. Ví dụ `"chào"` có 4 ký tự nhưng là 5 byte UTF-8.
- **Mọi kết nối TCP (chat và file) chạy trong TLS 1.3 với khóa chia sẻ trước (TLS-PSK)**: bên mở gọi `secure.wrap_client` ngay sau `create_connection`, bên nhận gọi `secure.wrap_server` trong thread worker (không trong acceptor). Khóa sai thì bắt tay thất bại, đóng kết nối. Các frame dưới đây đi bên trong TLS.
- **Frame đầu tiên của một kết nối cho biết đó là kết nối chat hay kết nối file.**

### Kết nối chat
Mỗi cặp người dùng chung **một kết nối**, gửi được cả hai chiều.
```
HI|<sender_name>|                   ← bên mở kết nối gửi đầu tiên
MSG|<length>|<length byte UTF-8>    ← lặp lại, cả hai chiều
BYE|                                ← khi /leave hoặc /quit
```

### Kết nối file
Mỗi file đi trên **một kết nối riêng**, không dùng chung với socket chat.
```
FILE|<sender_name>|<filename>|<size>|<size byte thô>
```
Gửi xong thì bên gửi đóng kết nối.

### Kiểm tra dữ liệu
Vi phạm bất kỳ điều nào dưới đây → ném `ProtocolError` → đóng kết nối đó. Chương trình **không được crash**.
- Một trường dài quá `MAX_FIELD` byte.
- `length` hoặc `size` có ký tự không phải chữ số.
- `length` lớn hơn `MAX_MSG`.
- Loại frame lạ, không phải `HI`, `MSG`, `BYE` hoặc `FILE`.
- `filename` phải đi qua `os.path.basename()`. Nếu kết quả rỗng, là `.` hoặc `..` thì từ chối nhận.

Nội dung của `MSG` được phép chứa `|`, vì bên nhận đọc theo `length` chứ không tìm dấu `|`.

---

## 4. Dữ liệu dùng chung – `state.py`

Toàn bộ dữ liệu dùng chung được bảo vệ bằng **một lock duy nhất: `state.lock`**.

| Biến | Kiểu | Ai được ghi |
|---|---|---|
| `me` | `{"name": str, "port": int, "status": str}` | Hoàng |
| `peers` | `name → {"ip": str, "port": int, "status": str, "last_seen": float}` | Hoàng |
| `last_list` | `list[str]`: danh sách tên theo đúng thứ tự của lần `/list` gần nhất | Hoàng |
| `chats` | `name → socket`: các kết nối chat đang mở | Huy |
| `history` | `name → list[str]`: các dòng đã định dạng, ví dụ `[Minh] hi` | Huy |
| `unread` | `name → int` | Huy |
| `current` | `str` hoặc `None`: người đang chat | Huy |

**Quy tắc**
1. Đọc hoặc ghi bất kỳ biến nào ở trên đều phải nằm trong `with state.lock:`.
2. **Không** gọi `send`, `recv`, `connect` hay `out()` khi đang giữ lock. Hãy copy dữ liệu cần dùng ra ngoài, thoát khỏi lock rồi mới làm.
3. Chỉ người phụ trách (cột "Ai được ghi") mới ghi vào biến đó. Người khác muốn thay đổi thì gọi hàm của người phụ trách.

---

## 5. Chữ ký hàm giữa các người

### `ui.py` (Hoàng)
| Hàm | Mô tả |
|---|---|
| `out(text: str) -> None` | An toàn khi nhiều thread cùng gọi. In một dòng phía trên dòng đang gõ. **Mọi thông báo của cả nhóm đều phải đi qua hàm này**, không ai được tự gọi `print` |
| `read_line() -> str` | Chờ người dùng nhập một dòng, dùng `PromptSession().prompt("> ")`. Nếu gặp `EOFError` hoặc `KeyboardInterrupt` thì xử lý như `/quit` |

Hàm `main` bọc toàn bộ vòng lặp nhập lệnh trong `with patch_stdout():`.

### `discovery.py` (Hoàng)
| Hàm | Mô tả |
|---|---|
| `start_discovery() -> None` | Khởi động 3 thread daemon: broadcaster, listener, quét timeout |
| `list_peers() -> list[dict]` | Trả về danh sách người online và cập nhật `last_list` |
| `get_peer(key: str) -> dict \| None` | `key` là tên hoặc số thứ tự (theo `last_list`). Trả về **bản copy** `{"name", "ip", "port", "status"}`, không tìm thấy thì trả `None` |
| `set_status(status: str) -> None` | Đổi trạng thái của mình và broadcast ngay |

### `protocol.py` (Huy)
| Hàm | Mô tả |
|---|---|
| `class ProtocolError(Exception)` | Báo dữ liệu nhận được sai định dạng |
| `recv_exact(sock, n) -> bytes` | Lặp `recv` cho đến khi đủ `n` byte. Nếu kết nối đóng giữa chừng thì ném `ConnectionError` |
| `read_until_bar(sock) -> str` | Đọc một trường header đến dấu `\|`. Dài quá `MAX_FIELD` thì ném `ProtocolError` |
| `read_size(sock, limit) -> int` | Đọc một trường số, kiểm tra chỉ gồm chữ số và không vượt `limit`. Dùng chung cho `MSG` và `FILE` |
| `send_hi(sock, name)` / `send_msg(sock, text)` / `send_bye(sock)` | Đóng gói frame và gửi bằng `sendall` |
| `read_chat_frame(sock) -> tuple` | Trả về `("MSG", text)` hoặc `("BYE", None)` |

### `chat.py` (Huy)
| Hàm | Mô tả |
|---|---|
| `start_server(port) -> None` | Chạy thread acceptor. Mỗi lần `accept()` xong thì **giao ngay** socket cho một thread worker. Acceptor **không** tự đọc dữ liệu |
| `open_chat(key) -> None` | Xử lý `/chat <name\|number>` |
| `send_text(text) -> None` | Gửi tin cho người đang chat |
| `leave() -> None` | Xử lý `/leave` |
| `close_all() -> None` | Gửi `BYE` tới mọi kết nối chat rồi đóng, dùng khi `/quit` |
| `get_current() -> dict \| None` | Trả thông tin người đang chat `{"name", "ip", "port"}` |

**Thread worker** đọc trường đầu tiên của kết nối:
- `HI` → chạy vòng nhận tin chat;
- `FILE` → gọi `filetransfer.handle_incoming_file(sock, addr)`;
- giá trị khác → đóng kết nối.

**Kết nối trùng:** nếu đã có kết nối với X mà lại có thêm một kết nối nữa (ví dụ hai bên cùng gõ `/chat` một lúc) thì **giữ kết nối do người có tên nhỏ hơn mở** (so sánh chuỗi), đóng kết nối còn lại. Hai bên áp dụng cùng một quy tắc nên luôn giữ lại cùng một kết nối.

**Unread:** tin từ người không phải `current` thì lưu vào `history`, tăng `unread` và in `[*] New message from <name> (<n> unread)`. Khi `/chat` chuyển sang người đó thì in lại các tin chưa đọc và đặt `unread` về 0.

### `filetransfer.py` (Nam)
| Hàm | Mô tả |
|---|---|
| `send_file(path) -> None` | Kiểm tra file tồn tại **ngay lúc gọi**, lỗi thì báo bằng `out`. Lấy người nhận từ `chat.get_current()` **tại thời điểm gõ lệnh**, sau đó chạy thread gửi |
| `handle_incoming_file(sock, addr) -> None` | Huy gọi hàm này sau khi đã đọc trường `FILE`. Hàm đọc tiếp các trường còn lại rồi nhận nội dung file |

**Quy tắc nhận file**
- Ghi vào `downloads/<tên>.part`, nhận đủ `size` byte rồi mới đổi tên thành tên thật.
- Trùng tên thì lưu thành `tên (1).ext`, `tên (2).ext`, …
- Lỗi giữa chừng thì xóa file `.part` và báo `[!]`.
- File rỗng (`size = 0`) vẫn phải nhận được bình thường.

### `lanchat.py` (Hoàng)
Đọc tham số dòng lệnh, khởi động discovery và server, chạy vòng lặp đọc lệnh rồi gọi hàm tương ứng:

| Lệnh | Gọi tới |
|---|---|
| `/list` | `discovery.list_peers()` |
| `/chat <name\|number>` | `chat.open_chat(key)` |
| `<text thường>` | `chat.send_text(text)` |
| `/send <file>` | `filetransfer.send_file(path)` |
| `/leave` | `chat.leave()` |
| `/status <online\|away>` | `discovery.set_status(status)` |
| `/help` | in danh sách lệnh |
| `/quit` | `chat.close_all()` rồi thoát |
| lệnh sai | in hướng dẫn ngắn |

---

## 6. Quy ước lỗi & hiển thị

**Lỗi**
- Các hàm mạng chỉ ném 2 loại exception:
  - `ConnectionError`, bao gồm cả `OSError` và timeout;
  - `ProtocolError`.
- Thread worker bắt cả hai loại, sau đó: báo bằng `out` → dọn dữ liệu trong `state` → đóng socket.
- **Không exception nào được phép làm chết thread chính.**
- Khi kết nối: dùng `socket.create_connection((ip, port), timeout=3)`, kết nối xong thì gọi `settimeout(None)`.

**Hiển thị**
- Tiền tố: `[*]` cho thông tin, `[!]` cho lỗi, `[Tên] nội dung` cho tin chat.
- Mẫu câu (theo đề bài):
  ```
  [*] Listening on TCP port 5000
  [*] Broadcasting presence on UDP port 9999
  [*] Connected to Minh (192.168.1.12:6000) [TLSv1.3]
  [*] New message from Huy (1 unread)
  [*] Switched to Quan — 2 unread:
  [*] Sending slides.pdf (2.4 MB) ... 40%      ← in mỗi 10%
  [*] Sending slides.pdf (2.4 MB) ... 100% Done.
  ```

---

## 7. Thread model (đề mục 5.1)

| Thread | Chờ gì | Người phụ trách |
|---|---|---|
| Main | bàn phím | Hoàng |
| UDP broadcaster | hẹn giờ 3 s | Hoàng |
| UDP listener | gói UDP | Hoàng |
| Quét timeout | hẹn giờ | Hoàng |
| TCP acceptor | kết nối mới | Huy |
| Worker / receiver (mỗi kết nối một thread) | socket của peer | Huy (chat), Nam (file) |
| File sender (mỗi lần gửi một thread) | — | Nam |

---

## 8. Đối chiếu yêu cầu đề → người phụ trách

| Mục trong đề | Người |
|---|---|
| 3.1 Peer discovery, 3.2 Online status | Hoàng |
| 4.1 Lệnh, 4.3 Gõ phím khi có tin đến | Hoàng |
| 3.3 Chat, 5.2 Framing | Huy |
| 3.4 File transfer | Nam |
| 5.3 Xử lý lỗi | mỗi người phần của mình |
| Wireshark, README, checklist kiểm thử | Nam |
| Báo cáo | mỗi người viết phần của mình, **Hoàng ghép** thành bản cuối |

---

## 9. Không làm

GUI, chat nhóm, gửi tiếp file bị đứt, gói `BYE` qua UDP (đã có timeout 10 s), khóa riêng cho từng người (cả nhóm dùng chung một khóa).

---

## 10. Bảo mật – `secure.py` (Nam)

Thiết kế, lỗ hổng và giới hạn: `docs/bao-mat-thiet-ke.md`.

- Cả nhóm dùng chung một khóa 32 byte: file `lanchat.key` ở gốc repo (tạo bằng `python src/lanchat.py --gen-key`, chép tay sang các máy, **không đưa lên Git**) hoặc biến môi trường `LANCHAT_KEY` (64 ký tự hex).
- `lanchat.py` nạp khóa lúc khởi động. Thiếu hoặc sai định dạng thì **dừng**. Chỉ chạy không mã hóa khi người dùng tự thêm `--insecure` (để chụp Wireshark); **không bao giờ tự lùi** về không mã hóa khi bắt tay lỗi.
- Nội dung do người khác gửi tới (tin chat, tên người gửi, tên file) được thay ký tự điều khiển trước khi in (`ui.clean`).

| Hàm | Mô tả |
|---|---|
| `gen_key(path=KEY_FILE)` | Tạo file khóa; đã có thì ném `FileExistsError` |
| `load_key(path=KEY_FILE) -> bytes \| None` | Đọc `LANCHAT_KEY`, không có thì đọc file; không có cả hai thì `None`; sai định dạng thì `ValueError` |
| `enable(key)` | Bật TLS-PSK và ký `HELLO`. Python không hỗ trợ TLS-PSK thì `RuntimeError` |
| `wrap_server(sock)` / `wrap_client(sock)` | Bắt tay TLS (dùng timeout đang đặt trên `sock`); lỗi là `ssl.SSLError`, lớp con của `OSError` |
| `tag(sock) -> str` | `" [TLSv1.3]"` hoặc `""` |
| `sign_hello(text)` / `verify_hello(text)` | Thêm / kiểm tra `\|<timestamp>\|<mac>`; sai thì `verify_hello` trả `None` |

Chưa gọi `enable()` thì mọi hàm để dữ liệu đi nguyên. Nhờ vậy các unit test cũ chạy ở chế độ không mã hóa.
