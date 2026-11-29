# Bàn giao: lớp bảo mật và các thay đổi của phần C (để đồng nghiệp làm tiếp)

Người bàn giao: Nam (C). Ngày: 29/11/2026.
Dành cho: Hoàng (discovery, UI, `lanchat.py`), Huy (`protocol.py`, `chat.py`), và bất kỳ ai tiếp tục sửa dự án.

File này tự đủ để bắt đầu làm việc mà không cần hỏi lại. Nó dựa trên **những gì đã push**, và đối chiếu với `origin/main` lúc viết.

Quy ước nhãn:

- **[Đã chạy thật]**: đã chạy lệnh hoặc test và thấy kết quả.
- **[Suy ra từ code]**: kết luận từ việc đọc code, chưa tái hiện.
- **[Chưa chắc]**: chưa kiểm chứng.

---

## 1. Trạng thái trên remote (đã kiểm tra bằng Git)

| Mục | Giá trị |
|---|---|
| `origin/main` | `34ae435` = merge **PR #9** (`c-security`) |
| `origin/c-security` | `e218811`, **đã nằm trong `main`** |
| Các commit của phần này | `a31d017` (filetransfer), `79bc29a` (test tích hợp), `d42099a` (README, checklist, Wireshark, báo cáo), `09d6b57` (bảo mật: code), `d4041f2` (CONTRACT), `e218811` (docs bảo mật) |

Nghĩa là: **code bảo mật đã có trên `main`**. Bạn chỉ cần `git pull origin main` rồi làm tiếp trên nhánh mới.

### Baseline đã kiểm chứng [Đã chạy thật]

Tôi xuất đúng bản `origin/main` (`34ae435`) ra một thư mục tạm rồi chạy toàn bộ test:

| Kiểm tra | Kết quả |
|---|---|
| Biên dịch mọi file trong `src/` | Không lỗi |
| `test_secure.py` | OK (14 test) |
| `test_filetransfer.py` | OK (18 test) |
| `test_protocol.py`, `test_chat.py` | OK |
| `test_discovery.py` | OK (35 kiểm tra) |
| `test_integration.py` | **27/27 PASS** (3 chương trình thật có mã hóa + 1 chương trình sai khóa) |

Môi trường: Windows 11, Python 3.15.2. **Chưa kiểm chứng** trên Linux/macOS, trên bản Python khác, hoặc trên hai máy thật.

### Những gì KHÔNG nằm trên remote

- Các file ghi chú cá nhân của Nam (nhật ký học tập, file tiến độ). Không cần dùng.
- `lanchat.key`: cố ý không push, xem mục 6.
- Một thay đổi cục bộ của Nam trong `src/ui.py` (ký tự lạ ở dòng 1) **chưa commit**, nên bản trên remote không bị lỗi. Nếu bạn nhận file từ máy Nam chứ không phải từ Git, hãy chắc dòng đầu `ui.py` là `"""`.

---

## 2. Việc cần làm ngay (ưu tiên từ cao xuống thấp)

| # | Việc | Vì sao | Ai |
|---|---|---|---|
| 1 | **Thêm dòng `lanchat.key` vào `.gitignore` rồi push** | **Bản `.gitignore` trên `main` chưa có dòng này** [Đã chạy thật]: nó chỉ có `downloads/`, `*.part`, `__pycache__/`, `.venv/`, `.vscode/`, `.firecrawl/`, `CLAUDE.md`, `_stubs/`. Ai chạy `--gen-key` rồi `git add .` sẽ đẩy **khóa nhóm lên GitHub** | Bất kỳ ai, càng sớm càng tốt, **trước khi ai tạo khóa** |
| 2 | Tạo khóa và phát cho cả nhóm | Không có khóa thì chương trình dừng: `python src/lanchat.py --gen-key` trên một máy, chép `lanchat.key` sang thư mục gốc repo của mọi máy | Một người |
| 3 | Kiểm tra Python của từng máy hỗ trợ TLS-PSK | Máy Nam chạy 3.15.2 có `ssl.SSLContext.set_psk_server_callback`. **[Chưa chắc]** bản thấp nhất có API này (nhớ là 3.13, chưa kiểm chứng). Máy thiếu thì chương trình dừng với lỗi "bản Python này không hỗ trợ TLS-PSK" | Từng người |
| 4 | Chạy thử trên **2 máy thật** theo mục 4 của `docs/checklist-kiem-thu.md` | Chưa ai chạy: có khóa, đồng bộ giờ, một máy sai khóa, gõ dở một câu khi tin tới | Hai người |
| 5 | Chụp ảnh Wireshark theo `docs/wireshark/HUONG-DAN.md` | Đề bài bắt buộc (UDP broadcast, TCP three-way handshake). Chưa có ảnh nào | Một người cài Wireshark |
| 6 | Cập nhật CONTRACT cho khớp code: tên file tạm | CONTRACT §5, phần "Quy tắc nhận file", vẫn ghi `downloads/<tên>.part`, code dùng `downloads/recv-xxxx.part` (tên ngẫu nhiên, để hai file cùng tên nhận đồng thời không ghi đè nhau). Muốn sửa CONTRACT cần cả nhóm đồng ý | Cả nhóm |
| 7 | Hoàng ghép `docs/report/phan-C-protocol-va-file.md` vào báo cáo chung | Phần C đã viết xong (mục 5 là phần bảo mật) | Hoàng |

---

## 3. Bảo mật hoạt động thế nào (tóm tắt)

Thiết kế đầy đủ, lỗ hổng và ví dụ: `docs/bao-mat-thiet-ke.md`. Đây là bản rút gọn.

**Mô hình đe dọa:** kẻ gian là một máy cùng LAN, nghe được gói và gửi được gói, nhưng không có file khóa.

**Một khóa chung 32 byte** của cả nhóm, nằm trong file `lanchat.key` ở thư mục gốc repo (hoặc biến môi trường `LANCHAT_KEY`, 64 ký tự hex). Chương trình tự đọc, **không hỏi mật khẩu**.

| Lớp | Cơ chế | Chống được |
|---|---|---|
| TCP (chat và file) | **TLS 1.3 với khóa chia sẻ trước (TLS-PSK)**, dùng `ssl` của thư viện chuẩn, mã hóa `TLS_CHACHA20_POLY1305_SHA256` | Nghe lén, giả danh `HI\|Quan\|`, chèn/sửa dữ liệu giữa đường |
| UDP (`HELLO`) | Thêm giờ gửi và HMAC-SHA256: `HELLO\|name\|port\|status\|timestamp\|mac`; lệch giờ quá `state.HELLO_MAX_SKEW` (30 giây) hoặc sai mã thì **bỏ im lặng** | Người ngoài tiêm gói `HELLO` giả |
| Hiển thị | `ui.clean()` thay ký tự điều khiển (xuống dòng, ESC...) bằng `?` trong tin chat, tên người gửi file, tên file | Giả dòng thông báo `[*] ...` |

Lớp TCP mới là chỗ bảo vệ thật. Kẻ gian phát lại gói `HELLO` hợp lệ trong 30 giây có thể làm danh sách trỏ nhầm IP tạm thời, nhưng khi `/chat` nối tới nó thì bắt tay TLS thất bại.

**Các quy tắc thiết kế đừng phá vỡ:**

1. **Không bao giờ tự lùi về không mã hóa** khi bắt tay lỗi hoặc thiếu khóa. Tự lùi nghĩa là kẻ gian phá bắt tay là ép được hai bên nói chuyện dạng chữ thường. Chỉ `--insecure` (người dùng tự gõ, cả hai bên) mới chạy không mã hóa, để chụp Wireshark.
2. **Bắt tay TLS phía nhận nằm trong `chat._worker`, không nằm trong `_accept_loop`.** Làm trong vòng `accept` thì một kết nối im lặng chặn mọi người (CONTRACT yêu cầu acceptor không đọc dữ liệu).
3. **Giữ `num_tickets = 0`** trong `secure.enable()`. Không có dòng này, trên Windows bên nhận thỉnh thoảng mất phần cuối dữ liệu: đo trên bản thử **25/30 lần hỏng khi có session ticket, 30/30 lần đạt khi tắt** [Đã chạy thật]. Nguyên nhân: bên gửi file gửi xong đóng ngay mà chưa đọc ticket, Windows gửi RST thay vì FIN. App không dùng kết nối lại nhanh nên tắt không mất gì.
4. Mọi đường TCP mới (chat, file, hoặc tính năng khác) **phải** đi qua `secure.wrap_client` hoặc `secure.wrap_server`.

---

## 4. Bản đồ code

### `src/secure.py` (mới, Nam)

| Hàm | Mô tả |
|---|---|
| `gen_key(path=KEY_FILE)` | Tạo file khóa; đã có file thì `FileExistsError` (tránh lỡ tay đổi khóa của cả nhóm) |
| `load_key(path=KEY_FILE)` | Đọc `LANCHAT_KEY`, không có thì đọc file. Không có cả hai thì `None`; sai định dạng thì `ValueError` |
| `enable(key)` | Bật bảo mật. Python không hỗ trợ TLS-PSK thì `RuntimeError` |
| `wrap_server(sock)`, `wrap_client(sock)` | Bắt tay TLS, dùng timeout đang đặt trên `sock`. Lỗi là `ssl.SSLError`, **là lớp con của `OSError`** nên các khối `except (OSError, ProtocolError)` có sẵn tự bắt |
| `tag(sock)` | `" [TLSv1.3]"` hoặc `""` |
| `sign_hello(text)`, `verify_hello(text)` | Thêm / kiểm tra `\|timestamp\|mac`; sai thì `verify_hello` trả `None` |

Chưa gọi `enable()` thì mọi hàm để dữ liệu đi nguyên. Nhờ vậy các test cũ chạy được ở chế độ không mã hóa. `KEY_FILE` được tính từ vị trí `secure.py`, nên khóa luôn nằm ở thư mục gốc repo dù chạy lệnh từ đâu.

### Các chỗ gọi `secure` trong file của người khác

| File (người phụ trách) | Chỗ gọi | Mục đích |
|---|---|---|
| `chat.py` (Huy) | `_worker`: `secure.wrap_server(conn)` ngay sau `settimeout(HEADER_TIMEOUT)` | Bắt tay phía nhận (cả chat lẫn file) |
| `chat.py` | `open_chat`: `secure.wrap_client(sock)`, rồi `tls = secure.tag(sock)` | Bắt tay phía mở; lấy phiên bản **ngay** vì kết nối thua (quy tắc kết nối trùng) bị đóng ở dòng sau |
| `chat.py` | `_deliver`: `ui.clean(...)` | Làm sạch tin chat |
| `filetransfer.py` (Nam) | `_send_worker`: `secure.wrap_client(raw)` | Bắt tay khi gửi file. Phía nhận không phải sửa, vì đã qua `_worker` |
| `discovery.py` (Hoàng) | `_send_hello`: `secure.sign_hello(...)`; `_parse_hello`: `secure.verify_hello(...)` | Ký và kiểm tra `HELLO` |
| `lanchat.py` (Hoàng) | `setup_security()`, `--gen-key`, `--insecure`, `warn_if_alone()` (hẹn 15 giây) | Nạp khóa, thiếu thì dừng, nhắc khi chưa thấy ai |
| `ui.py` (Hoàng) | `clean(text)` | Hàm làm sạch dùng chung |
| `state.py` | `HELLO_MAX_SKEW = 30` | Ngưỡng lệch giờ |

### `src/filetransfer.py` (phần Nam, đã đổi trong phiên này)

- `RECV_TIMEOUT = 30`: bên gửi im lặng quá 30 giây thì hủy, xóa file tạm. Hằng số nội bộ, chưa nằm trong `state.py`.
- `safe_filename()`: bỏ đường dẫn; thay `<>:"/\|?*` và ký tự điều khiển bằng `_` (`:` tạo "luồng dữ liệu ẩn" trên NTFS); cắt dấu chấm/khoảng trắng cuối; thêm `_` trước tên thiết bị Windows (`CON`, `NUL`, `COM1`...); tên rỗng thì từ chối.
- Từ chối file lớn hơn dung lượng đĩa còn trống (`shutil.disk_usage`). Giới hạn `size` cứng vẫn là `1 << 40` (1 TB), **chưa được nhóm xác nhận**.
- Nhận ghi vào file tạm tên ngẫu nhiên (`tempfile`), nhận đủ mới đổi tên, trùng tên thì `tên (1).ext`.

### Test

| File | Số lượng | Chạy |
|---|---|---|
| `test_secure.py` | 14 test | `python src/test_secure.py` |
| `test_filetransfer.py` | 18 test | `python src/test_filetransfer.py` |
| `test_protocol.py`, `test_chat.py`, `test_discovery.py` | (của Huy, Hoàng) | `python src/test_<tên>.py` |
| `test_integration.py` | **27 ca**, 3 chương trình thật cùng khóa + 1 chương trình sai khóa | `python src/test_integration.py` (1–2 phút) |

Chạy mọi lệnh từ **gốc repo**. `test_integration.py` dùng cổng TCP 5101–5104 và UDP 9999, tạm dùng khoảng 400 MB đĩa, và **không chạy được khi đang mở `lanchat.py` khác**. Nó truyền khóa qua biến môi trường `LANCHAT_KEY` nên không cần file khóa.

---

## 5. Cách làm các việc hay gặp

| Muốn | Làm |
|---|---|
| Chạy chương trình | `python src/lanchat.py --name Nam` (có `lanchat.key`). PowerShell, cmd hoặc terminal VS Code; **không chạy trong Git Bash** (`prompt_toolkit`) |
| Thử nhiều instance trên một máy | `--port 5001`, `--port 5002`, thêm `--broadcast 127.255.255.255`, cùng một `lanchat.key` |
| Chạy không mã hóa để chụp khung `MSG`/`FILE` | `--insecure` ở **cả hai** máy (hai máy khác chế độ thì không thấy nhau) |
| Đổi ngưỡng lệch giờ `HELLO` | `state.HELLO_MAX_SKEW`; phải lớn hơn độ lệch đồng hồ thực tế giữa các máy |
| Đổi khóa của nhóm | Xóa `lanchat.key`, chạy `--gen-key`, chép lại cho **mọi máy** |
| Thêm trường vào `HELLO` | Sửa `discovery.py`, sửa `sign_hello`/`verify_hello` trong `secure.py` (chữ ký tính trên toàn bộ phần trước `\|mac`), cập nhật test và CONTRACT §2 |
| Thêm kết nối TCP mới | Bọc bằng `secure.wrap_client` / `secure.wrap_server`; bắt tay trong thread riêng, không trong acceptor |
| Sửa test cũ khi đổi code | Mặc định `secure` **tắt** nên test unit chạy không mã hóa; `test_integration.py` mới bật |

### Khi lỗi, xem đây

| Triệu chứng | Nguyên nhân thường gặp |
|---|---|
| Chương trình dừng: "Không tìm thấy khóa nhóm" | Thiếu `lanchat.key` ở gốc repo và chưa đặt `LANCHAT_KEY` |
| "Không bật được bảo mật: non-hexadecimal..." | `LANCHAT_KEY` hoặc nội dung file không phải 64 ký tự hex |
| "bản Python này không hỗ trợ TLS-PSK" | Python quá cũ |
| Chương trình chạy nhưng `/list` trống, sau 15 giây có dòng nhắc | Khác khóa, **hoặc đồng hồ hai máy lệch quá 30 giây**, hoặc tường lửa chặn broadcast. Gói `HELLO` bị bỏ **im lặng** (quy ước CONTRACT §2) nên không có thông báo lỗi nào khác |
| `SSLError ... BINDER_DOES_NOT_VERIFY` (bên nhận) / `TLSV1_ALERT_DECRYPT_ERROR` (bên gọi) | Hai máy khác khóa |
| `/chat` báo không kết nối được dù thấy nhau | Khác khóa, hoặc khác chế độ (một bên `--insecure`), hoặc cổng bị chặn |
| Nhận file thỉnh thoảng bị cụt | Đã có `num_tickets = 0`; kiểm tra có ai gỡ dòng này không |
| Đồng hồ lệch | Windows: Settings → Time & language → Date & time → Sync now |

---

## 6. Rủi ro, giới hạn và việc chưa làm

### Giới hạn của thiết kế (đã biết, đã ghi trong báo cáo)

- **Cả nhóm dùng chung một khóa**: người có `lanchat.key` giả được thành viên khác. Chống được người ngoài, không chống được người trong. Muốn phân biệt từng người cần khóa riêng cho mỗi người (ví dụ mỗi máy một chứng chỉ, nhớ "dấu vân tay" lần đầu gặp như SSH). Hướng này cần thư viện ngoài để tạo chứng chỉ và chưa thử.
- Lộ file khóa là lộ hết; phải tạo khóa mới và chép lại cho cả nhóm.
- Phát lại gói `HELLO` trong 30 giây vẫn lọt (hậu quả đã nêu ở mục 3).
- Wireshark vẫn thấy ai nối với ai, kích thước và thời điểm gói. Gói `HELLO` vẫn là chữ thường.
- **[Chưa chắc]** Có forward secrecy hay không (lộ khóa sau này có giải mã được gói đã ghi từ trước không).

### Lỗ hổng đã tìm thấy nhưng **chưa sửa**

| Vấn đề | Chi tiết |
|---|---|
| Không giới hạn số kết nối, số peer, độ dài lịch sử | Mỗi kết nối một thread, `state.history` không cắt. **[Suy ra từ code]** Có thể làm tràn thread/bộ nhớ, nhưng chưa thử. Người trong nhóm (có khóa) vẫn gây ra được |
| Nhận file không hỏi xác nhận | Người có khóa gửi được file tùy ý vào `downloads/` |
| Bên gửi file vẫn `settimeout(None)` | Bên nhận ngừng đọc thì thread gửi treo (CONTRACT §6 quy định như vậy). Ảnh hưởng nhỏ: một thread daemon |
| Giới hạn `size` 1 TB | Chưa được nhóm xác nhận |

### Chưa kiểm chứng

- **Hai máy thật**, đồng hồ thật, tường lửa thật.
- **Đọc và ghi đồng thời trên một socket TLS** (thread nhận chờ `recv`, luồng chính gọi `send`). [Chưa chắc] Python/OpenSSL xử lý an toàn không. Các ca 7, 10, 18 của `test_integration.py` (chat hai chiều, chat khi gửi file 200 MB, hai bên `/chat` cùng lúc) đạt ở mọi lần chạy, nhưng không chứng minh được là không bao giờ lỗi.
- Tốc độ gửi file lớn qua TLS trên mạng thật; chỉ biết file 200 MB qua loopback xong trong thời hạn của test.
- Wireshark có tự nhận ra TLS trên cổng 5000 không. Hướng dẫn ghi cách "Decode As", **chưa thử**.
- Hiển thị khi đang gõ dở thì tin tới (đề mục 4.3): test tự động không kiểm được, cần terminal thật.
- Linux/macOS và các bản Python khác.

### Ngoài phạm vi

GUI, SQLite, voice, Network Monitor, Protocol Inspector, Protocol 2.0: chỉ có trong tài liệu `docs/LANLink_2.0_SCOPE.md` (đánh dấu "chưa chốt"), **chưa có code ở nhánh nào**. CONTRACT §9 vẫn ghi không làm GUI, chat nhóm, gửi tiếp file bị đứt, khóa riêng cho từng người.

---

## 7. Quy ước làm việc để không dẫm chân nhau

1. `git pull origin main`, tạo nhánh mới từ `main`, đừng làm trực tiếp trên `main`.
2. **CONTRACT đã nói**: mỗi người chỉ sửa file của mình, `state.py` và `CONTRACT.md` chỉ sửa khi cả nhóm đồng ý. Phần bảo mật vừa rồi đã chạm vào `chat.py`, `discovery.py`, `lanchat.py`, `ui.py`, `state.py` và CONTRACT (đã merge qua PR #9). Huy và Hoàng nên đọc lại các chỗ gọi `secure` ở mục 4.
3. Chạy đủ test ở mục 4 trước khi mở PR; sửa protocol thì sửa cả CONTRACT §2/§3/§10 và test.
4. Đừng bao giờ commit `lanchat.key`, `downloads/`, `*.part`. Kiểm tra `git status` sau mỗi lần `git add`.
5. Code bảo mật được viết với sự hỗ trợ của trợ lý AI và đã qua test, nhưng hãy review như mọi PR khác.

---

## 8. Đọc thêm

| File | Nội dung |
|---|---|
| `docs/CONTRACT.md` | Protocol, chữ ký hàm, quy ước. Mục §10 là `secure.py` |
| `docs/bao-mat-thiet-ke.md` | Lỗ hổng kèm ví dụ, thiết kế, phương án đã cân nhắc, kết quả cài đặt, lỗi session ticket |
| `docs/checklist-kiem-thu.md` | Ca thử và kết quả, việc làm tay trên 2 máy |
| `docs/wireshark/HUONG-DAN.md` | Cách chụp 4 ảnh, mẫu giải thích |
| `docs/report/phan-C-protocol-va-file.md` | Phần báo cáo của C, mục 5 là bảo mật |
| `README.md` | Cài đặt, chạy, khóa nhóm, lệnh |

---

## 9. Các lệnh để bắt đầu

Từ gốc repo:

```
git pull origin main
pip install -r requirements.txt

# Một người, một lần:
python src/lanchat.py --gen-key          # tạo lanchat.key rồi chép cho mọi máy
                                         # (nhớ thêm "lanchat.key" vào .gitignore TRƯỚC khi chạy)

# Chạy:
python src/lanchat.py --name Nam

# Kiểm tra:
python src/test_secure.py
python src/test_filetransfer.py
python src/test_protocol.py
python src/test_chat.py
python src/test_discovery.py
python src/test_integration.py           # 27 ca, 1-2 phút

git log --oneline -8                     # các commit của phần này
```
