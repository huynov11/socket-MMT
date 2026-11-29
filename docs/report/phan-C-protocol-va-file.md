# Phần báo cáo của Nam (C): Protocol và truyền file

> Phần này để Hoàng ghép vào báo cáo chung. Số liệu kiểm thử lấy từ lần chạy ngày 29/11/2026 (Windows 11, Python 3.15.2).

## 1. Thiết kế protocol tầng ứng dụng

Chương trình dùng hai protocol tầng vận chuyển, mỗi loại cho đúng việc nó làm tốt:

| | UDP | TCP |
|---|---|---|
| Dùng cho | Tìm người, báo trạng thái | Chat, gửi file |
| Lý do | Gói nhỏ, gửi lặp lại; mất một gói không sao vì gói sau sẽ cập nhật lại | Dữ liệu phải đến đủ, đúng thứ tự, không được mất |
| Đơn vị dữ liệu | Datagram (giữ ranh giới gói) | Dòng byte (không có ranh giới) |

### 1.1. Gói tìm người (UDP, cổng 9999)

```
HELLO|<name>|<tcp_port>|<status>        ví dụ: HELLO|Nam|5000|online
```

- Gửi broadcast mỗi 3 giây; gửi ngay khi người dùng đổi trạng thái bằng `/status`.
- Bên nhận chỉ chấp nhận gói đủ 4 trường, trường đầu là `HELLO`, port từ 1 đến 65535, status là `online` hoặc `away`. Gói sai bị bỏ qua, không báo lỗi.
- IP không nằm trong gói mà lấy từ địa chỉ nguồn khi nhận (`recvfrom`). Nhờ vậy gói ngắn và không khai sai IP được.
- Quá 10 giây không nghe thấy một người thì xóa khỏi danh sách và báo offline.

### 1.2. Đóng khung (framing) trên TCP

TCP chỉ đảm bảo các byte đến đúng thứ tự, **không** giữ ranh giới giữa các lần gửi. Hai tin gửi liền nhau có thể đến chung một lần `recv()`, và một tin dài có thể bị tách thành nhiều lần. Vì vậy mỗi tin phải có header cho biết loại tin và độ dài:

```
Kết nối chat:   HI|<sender>|   MSG|<length>|<length byte UTF-8>   ...   BYE|
Kết nối file:   FILE|<sender>|<filename>|<size>|<size byte thô>
```

- Mỗi trường header kết thúc bằng `|`. `length` và `size` tính theo **byte**, không theo số ký tự: chữ `"chào"` có 4 ký tự nhưng 5 byte UTF-8.
- **Frame đầu tiên của một kết nối cho biết đó là kết nối chat (`HI`) hay kết nối file (`FILE`).** Mỗi file đi trên một kết nối riêng, nên gửi file lớn không chặn tin chat.
- Bên nhận đọc header tới dấu `|`, rồi đọc **đúng** `length`/`size` byte bằng cách lặp `recv()` cho đủ. Vì đọc theo độ dài, nội dung tin nhắn được phép chứa `|`.
- So với ví dụ trong đề (`FILE|<filename>|<size>|`), nhóm thêm trường `<sender>` vì kết nối file là kết nối mới, bên nhận cần biết file của ai.

Kiểm tra dữ liệu: vi phạm bất kỳ điều nào dưới đây thì ném `ProtocolError` và đóng kết nối đó, chương trình không crash:

- trường header dài quá 255 byte (chặn kết nối gửi mãi không có `|`);
- `length`/`size` có ký tự không phải chữ số;
- `length` lớn hơn 65536 byte;
- loại frame lạ;
- tên file không dùng được sau khi làm sạch (mục 2.3).

Ba hàm đọc dùng chung (trong `protocol.py`, do Huy viết): `recv_exact(sock, n)` lặp `recv` tới khi đủ `n` byte; `read_until_bar(sock)` đọc một trường header; `read_size(sock, limit)` đọc trường số và kiểm tra giới hạn.

## 2. Truyền file

### 2.1. Gửi (`/send <file>`)

```
Luồng chính                        Thread gửi (mỗi file một thread)
-----------                        ---------------------------------
kiểm tra file tồn tại
kiểm tra tên (không có |, <=255 B)
lấy người nhận = chat.get_current()
khởi chạy thread  ───────────────► mở kết nối TCP mới tới người nhận
quay lại nhận lệnh ngay            gửi  FILE|Nam|slides.pdf|2516582|
                                   gửi nội dung theo khối 64 KB
                                   mỗi 10% in "[*] Sending ... 40%"
                                   in "... 100% Done."
```

- Người nhận được lấy **ngay lúc gõ lệnh**. Nếu người dùng chuyển sang chat với người khác khi file đang gửi, file vẫn đến đúng người ban đầu.
- Vòng gửi dừng khi đã gửi đúng `size` byte đã khai trong header. Nếu file bị sửa ngắn đi trong lúc gửi thì báo lỗi, thay vì gửi thiếu làm bên nhận chờ mãi.

### 2.2. Nhận

Thread worker của `chat.py` đọc trường đầu tiên; gặp `FILE` thì gọi `filetransfer.handle_incoming_file(sock, addr)`:

1. Đặt timeout 30 giây cho socket: nếu bên gửi im lặng quá lâu thì hủy, không để thread treo mãi.
2. Đọc `sender`, `filename`, `size`; làm sạch tên file (mục 2.3).
3. Từ chối nếu `size` lớn hơn dung lượng đĩa còn trống.
4. Ghi nội dung vào một **file tạm có tên ngẫu nhiên** `downloads/recv-xxxx.part`, in tiến độ mỗi 10%.
5. Nhận đủ thì đổi tên thành tên thật. Nếu trùng tên thì lưu `tên (1).ext`, `tên (2).ext`...
6. Lỗi ở bất kỳ bước nào (đứt kết nối, hết thời gian chờ): xóa file tạm, báo `[!]`, rồi ném lỗi cho worker đóng kết nối.

### 2.3. Làm sạch tên file

Tên file do **người khác** gửi tới, nên không được tin. Trước khi lưu, tên file được xử lý như sau:

| Tên gửi tới | Lưu thành | Lý do |
|---|---|---|
| `../../x.txt`, `..\..\x.txt` | `x.txt` | Chỉ giữ phần tên, không cho ghi ra ngoài `downloads/` |
| `evil.txt:stream` | `evil.txt_stream` | Trên Windows (NTFS), `:` tạo "luồng dữ liệu ẩn" gắn vào file khác |
| `a<xuống dòng>b.txt` | `a_b.txt` | Ký tự điều khiển có thể in dòng giả lên màn hình |
| `CON.txt`, `NUL`, `COM1`... | `_CON.txt`... | Tên thiết bị đặc biệt của Windows, không tạo file thường được |
| `bad. ` | `bad` | Windows tự cắt dấu chấm và khoảng trắng cuối tên |
| `..`, `.` | từ chối | Không còn tên dùng được |

Tên người gửi cũng được thay ký tự điều khiển bằng `?` trước khi in.

## 3. Vấn đề gặp phải và cách giải quyết

| Vấn đề | Nguyên nhân | Cách giải quyết |
|---|---|---|
| Hai file **cùng tên** nhận đồng thời ghi đè lên nhau | Cả hai cùng ghi vào `downloads/<tên>.part` | Mỗi lần nhận dùng file tạm tên ngẫu nhiên (`tempfile`). Bước chọn tên cuối và đổi tên nằm trong một lock, để hai luồng không chọn trùng `tên (1)` |
| Dòng `100%` in hai lần | Hàm tiến độ in mốc 100% và dòng `Done.` cũng in 100% | Hàm tiến độ chỉ in các mốc dưới 100% |
| Bên nhận treo mãi | Kết nối gửi header rồi im lặng; socket không có timeout khi đọc nội dung | Timeout 30 giây khi nhận |
| Tên file đặc biệt của Windows | Chỉ dùng `basename` là chưa đủ | Thêm bước làm sạch ở mục 2.3. Phát hiện khi tự kiểm thử bằng tên có xuống dòng và rà soát các quy tắc đặt tên của Windows |
| Code lệch quy ước nhóm | Tự khai báo lại hằng số, `from ui import out` | Dùng `state.CHUNK`, `state.DOWNLOAD_DIR`, `import ui` theo CONTRACT. Kéo theo việc sửa test: phải thay thế hàm trên module `protocol` thay vì trên `filetransfer` |

Ghi chú: CONTRACT ghi file tạm là `downloads/<tên>.part`, còn code dùng tên ngẫu nhiên `recv-xxxx.part` để sửa lỗi ghi đè ở dòng đầu bảng. Nhóm cần cập nhật CONTRACT cho khớp.

## 4. Kiểm thử

| Loại | Số ca | Kết quả |
|---|---|---|
| Unit test `filetransfer.py` | 18 | 18 đạt |
| Kiểm thử tích hợp: 3 instance thật trên một máy (`src/test_integration.py`) | 22 | 22 đạt |

Các ca tích hợp gồm: tìm người, `/list`, chat hai chiều tiếng Việt có `|`, unread khi nhiều người nhắn, gửi file 5 MB (SHA-256 khớp), **chat trong lúc gửi file 200 MB** (tin chat đến trước khi file xong), gói rác TCP/UDP, tên file `../../x`, đứt kết nối khi nhận, kết nối im lặng, hai bên `/chat` cùng lúc, tắt đột ngột khi đang gửi file. Chi tiết từng ca: `docs/checklist-kiem-thu.md`.

Chưa kiểm thử tự động được: hiển thị khi đang gõ dở (cần terminal thật) và chạy trên hai máy thật. Hai phần này kiểm tra tay trước buổi demo.

## 5. Bảo mật

Đề không yêu cầu bảo mật; đây là phần nhóm làm thêm. Thiết kế đầy đủ: `docs/bao-mat-thiet-ke.md`.

### 5.1. Lỗ hổng tìm ra khi tự kiểm thử

Nhóm đưa gói giả mạo vào chính các hàm của chương trình (chạy cục bộ). Trước khi có lớp bảo mật:

| Lỗ hổng | Kết quả thử |
|---|---|
| Gói `HELLO` không có xác thực | Gói `HELLO` mang tên người khác ghi đè được cổng của người đó (và có thể cả IP nếu kẻ gian cùng dải mạng); `/chat`, `/send` đi tới máy kẻ giả mạo |
| `HI\|<tên>\|` không có bằng chứng danh tính | Kết nối gửi `HI\|Quan\|` được nhận là Quan |
| Không mã hóa | Đọc được toàn bộ tin nhắn và file bằng Wireshark |
| Tin chat chứa xuống dòng | Giả được dòng thông báo `[*] ...` |

### 5.2. Cách khắc phục đã cài đặt

- **Khóa nhóm:** 32 byte ngẫu nhiên trong file `lanchat.key` (tạo bằng `--gen-key`, chép tay sang các máy, không đưa lên Git). Chương trình tự đọc, không hỏi mật khẩu; thiếu khóa thì dừng.
- **TCP – TLS 1.3 với khóa chia sẻ trước (TLS-PSK)**, dùng module `ssl` của thư viện chuẩn. Khi bắt tay, bên mở gửi một mã (*binder*) tính từ khóa; bên nhận tự tính lại, khác thì hủy. Sau đó mọi dữ liệu được mã hóa kèm thẻ xác thực (`TLS_CHACHA20_POLY1305_SHA256`), nên người không có khóa không vào được, không đọc được và không sửa được dữ liệu. Bắt tay phía nhận làm trong thread worker, để một kết nối im lặng không chặn acceptor.
- **UDP – gói `HELLO` thêm giờ gửi và mã HMAC-SHA256:** `HELLO|name|port|status|timestamp|mac`. Sai mã hoặc lệch giờ quá 30 giây thì bỏ im lặng. Phát lại trong 30 giây vẫn lọt, nhưng khi `/chat` tới máy kẻ gian thì bắt tay TLS thất bại, nên lớp TCP mới là chỗ bảo vệ chính.
- **Làm sạch** ký tự điều khiển trong tin chat, tên người gửi, tên file trước khi in.
- `--insecure` (bật tay, cả hai bên) chỉ để chụp Wireshark khung `MSG`/`FILE`; chương trình không bao giờ tự lùi về không mã hóa.

### 5.3. Vấn đề gặp khi cài và cách giải quyết

| Vấn đề | Nguyên nhân | Cách giải quyết |
|---|---|---|
| Thỉnh thoảng bên nhận mất phần cuối dữ liệu | Server TLS 1.3 gửi "session ticket" sau bắt tay; bên gửi file gửi xong đóng ngay mà chưa đọc ticket; trên Windows, đóng socket khi còn dữ liệu chưa đọc sinh RST. Đo: 25/30 lần hỏng | Tắt session ticket (`num_tickets = 0`): 30/30 lần đạt |
| Dòng `Connected to ... [None]` khi hai bên `/chat` cùng lúc | Kết nối thua (quy tắc kết nối trùng) bị đóng trước khi lấy phiên bản TLS | Lấy phiên bản ngay sau bắt tay |

### 5.4. Kiểm thử

`test_secure.py` 14/14; `test_integration.py` 27/27 (thêm 5 ca bảo mật: khác khóa không thấy nhau, dòng nhắc khi sai khóa, giả danh không TLS bị từ chối, TLS sai khóa bị từ chối, khóa hỏng thì dừng). Các test cũ vẫn đạt ở chế độ không mã hóa.

### 5.5. Giới hạn còn lại

- Cả nhóm dùng **chung** một khóa: người có `lanchat.key` vẫn giả được thành viên khác. Muốn phân biệt từng người cần khóa riêng (ví dụ mỗi máy một chứng chỉ, ghi nhớ "dấu vân tay" lần đầu gặp như SSH).
- Lộ file khóa là lộ hết; phải tạo khóa mới và chép lại.
- Wireshark vẫn thấy ai nói chuyện với ai, kích thước và thời điểm gói; gói `HELLO` vẫn là chữ thường.
- Chưa kiểm tra: phiên bản Python thấp nhất hỗ trợ TLS-PSK, có forward secrecy hay không.

## 6. Hướng phát triển khác

| Hạn chế | Hậu quả | Hướng khắc phục |
|---|---|---|
| Không hỏi trước khi nhận file; giới hạn kích thước rất lớn (1 TB) | Người trong nhóm gửi file tùy ý (đã chặn trường hợp vượt dung lượng đĩa) | Hỏi xác nhận `y/n`, giới hạn kích thước do người dùng đặt |
| Không gửi tiếp được file bị đứt | Phải gửi lại từ đầu | Thêm trường vị trí bắt đầu (offset) vào frame `FILE` |
