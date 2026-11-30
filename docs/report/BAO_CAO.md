# BÁO CÁO ĐỒ ÁN SOCKET – LANLink 2.0 (LAN Chat & File Sharing)

| Mục | Nội dung |
|---|---|
| Môn học | Mạng máy tính – CQ2025/5 |
| Nhóm | Nam - Huy - Hoàng |
| Thành viên | Nguyễn Minh Hoàng – 25120321; Lê Nhật Nam – 25120384; Trương Quang Huy – 25120344 |
| Mã nguồn | github.com/huynov11/socket-MMT, nhánh `main` |
| Ngôn ngữ | Python 3.13, socket API chuẩn (`socket`, `ssl`, `threading`); giao diện PySide6 |

## 1. Giới thiệu

LANLink là ứng dụng chat và gửi file **ngang hàng (P2P)** trong mạng LAN. Mọi người chạy cùng một chương trình, không có máy chủ trung tâm. Chương trình tự tìm những người đang online trong mạng, cho chọn người để chat, gửi file và gọi thoại.

Đồ án dùng cả hai giao thức tầng vận chuyển, mỗi loại cho đúng việc nó làm tốt:

- **UDP** cho tìm người và báo trạng thái: gói nhỏ, gửi lặp lại; mất một gói không sao vì 3 giây sau có gói mới.
- **TCP** cho chat và file: dữ liệu phải đến đủ, đúng thứ tự, không được mất.

Đề cho phép giao diện dòng lệnh hoặc GUI. Nhóm làm hai bản: bản dòng lệnh 1.0 (tag `v1.0-cli`, đủ các lệnh `/list`, `/chat`, `/send`…) và bản nộp chính là **LANLink 2.0 có GUI**. Báo cáo này mô tả bản 2.0.

## 2. Kiến trúc

Mỗi máy (peer) có bốn tầng giống nhau và tự giữ dữ liệu của mình:

![Kiến trúc P2P của LANLink 2.0](../assets/08-architecture.png)

Mã nguồn nằm trong `src/`, mỗi file một việc:

| File | Việc | Gọi tới |
|---|---|---|
| `state.py` | Hằng số và dữ liệu dùng chung (danh sách peer, unread, kết nối), một `state.lock` | – |
| `events.py` | Kênh sự kiện từ tầng mạng lên giao diện | – |
| `protocol.py` | Đóng gói và đọc frame, kiểm tra dữ liệu, ném `ProtocolError` khi sai | state |
| `secure.py` | Khóa nhóm, TLS-PSK cho TCP, ký gói HELLO2 | state |
| `discovery.py` | UDP broadcast, danh sách peer, timeout | protocol, secure, events, state |
| `chat.py` | Nhận kết nối TCP, kết nối chat, ACK, PING/PONG | filetransfer, protocol, secure, storage, events |
| `filetransfer.py` | Kết nối gửi/nhận file, hỏi người nhận, tiến độ, hủy | protocol, secure, storage, events |
| `storage.py`, `auth.py` | SQLite (tin, lịch sử file, cài đặt), tài khoản cục bộ | state |
| `monitor.py`, `inspector.py`, `voice.py` | Đo mạng, xem frame, gọi thoại | chat, protocol, events |
| `gui_*.py` | Giao diện PySide6 | mọi module trên |

Quy tắc của nhóm (ghi trong `docs/CONTRACT_V2.md`): hằng số chỉ khai báo trong `state.py`; import một file không được tự mở socket hay thread; tầng mạng **không bao giờ** gọi thẳng vào giao diện mà chỉ phát sự kiện qua `events.py`.

## 3. Mô hình thread

| Thread | Chờ gì | Làm gì |
|---|---|---|
| GUI (thread chính) | Sự kiện Qt (chuột, phím) | Vẽ giao diện; không gọi hàm mạng có thể bị treo |
| Lệnh (`gui-jobs`) | Hàng đợi lệnh | Chạy lần lượt các việc như kết nối, gửi tin |
| UDP broadcaster | Hẹn giờ 3 giây | Gửi gói HELLO2 |
| UDP listener | Gói UDP | Kiểm tra gói, cập nhật danh sách peer |
| UDP reaper | Hẹn giờ 1 giây | Xóa peer im quá 10 giây |
| TCP acceptor | `accept()` | Nhận kết nối mới, giao ngay cho worker |
| Worker / receiver (mỗi kết nối 1 thread) | Socket của peer đó | Bắt tay TLS, đọc frame, trả ACK2/PONG2 |
| File sender / receiver (mỗi file 1 thread) | File và socket | Gửi/nhận file mà không chặn chat |
| Monitor | Hẹn giờ 1 giây | Gửi PING2 để đo độ trễ |
| Voice (chỉ khi đang gọi) | Micro, gói UDP | Gửi/nhận âm thanh |

So với bảng thread của đề (main, broadcaster, listener, acceptor, receiver mỗi peer, sender mỗi file), nhóm giữ đủ và thêm reaper, thread lệnh, monitor, voice.

### 3.1. Dữ liệu dùng chung và lock

Danh sách peer, số tin chưa đọc và bảng kết nối được nhiều thread đọc/ghi cùng lúc, nên đều được bảo vệ bằng `state.lock`. Nhóm theo ba quy tắc:

1. Giữ lock càng ngắn càng tốt: chép dữ liệu ra rồi thả lock ngay.
2. **Không gửi mạng, không phát sự kiện khi đang giữ lock.** Ví dụ trong `discovery.handle_packet`: danh sách IP của máy được tính **trước** khi giữ lock (vì có thể chạm mạng), các thông báo được gom lại và chỉ phát **sau khi** thả lock. Nếu vừa giữ lock vừa làm việc chậm, mọi thread khác phải đứng chờ.
3. Mỗi kết nối có `send_lock` riêng, mỗi frame gửi bằng một lần `send()` trong lock đó, để hai thread không ghi xen kẽ byte vào cùng một socket.

### 3.2. Tin đến khi người dùng đang gõ

Đề yêu cầu tin đến không được làm hỏng dòng đang gõ. Với GUI, vấn đề trở thành: **thread mạng không được sửa giao diện**, vì Qt chỉ cho thread chính đụng vào cửa sổ; hai thread cùng vẽ có thể làm chương trình crash ngẫu nhiên. Đường đi của một tin nhắn đến:

```
thread nhận tin → events.emit("message_added", msg=...)
   → gui_app._forward → Bridge.event (Qt Signal, kiểu queued)
   → Qt xếp vào hàng đợi của thread GUI → thread GUI vẽ tin vào khung chat
```

Ô soạn tin là một widget riêng, không bị vẽ lại, nên chữ đang gõ được giữ nguyên. Chiều ngược lại, khi người dùng bấm Gửi, thread GUI **không** tự gửi qua mạng mà đẩy việc vào hàng đợi của thread lệnh (`run_bg`), nhờ vậy cửa sổ không bao giờ bị đơ khi mạng chậm.

Ở bản dòng lệnh 1.0, nhóm giải bài toán này bằng `prompt_toolkit` với `patch_stdout()` (cách (a) trong đề), kèm một lock cho việc in ra màn hình.

## 4. Thiết kế protocol

Mọi trường header là UTF-8 và **kết thúc bằng `|`**. Tên frame có hậu tố `2` để bản 1.0 gặp frame lạ thì đóng kết nối thay vì đọc nhầm. Dữ liệu sai bất kỳ chỗ nào thì `protocol.py` ném `ProtocolError`, chỉ kết nối đó bị đóng, chương trình không crash.

### 4.1. Tìm người (UDP, cổng 9999)

```
HELLO2|<user_id>|<tên>|<tcp_port>|<status>|<caps>|<timestamp>|<mac>|
ví dụ: HELLO2|3f2b...|Hoang|5000|online|chat,file,monitor,voice|1796010000|9f2c...|
```

| Trường | Ý nghĩa |
|---|---|
| `user_id` | UUID tạo khi đăng ký; định danh bằng ID chứ không bằng tên, nên hai người được trùng tên |
| `tcp_port`, `status` | Cổng TCP để kết nối tới; `online` hoặc `away` |
| `caps` | Máy làm được gì: `chat,file,monitor,voice` (không có micro thì không ghi `voice`) |
| `timestamp`, `mac` | Giờ gửi và chữ ký HMAC-SHA256 bằng khóa nhóm (mục 7) |

- Gửi mỗi 3 giây và gửi **ngay** khi đổi trạng thái hoặc tên.
- IP **không** nằm trong gói mà lấy từ địa chỉ nguồn khi nhận (`recvfrom`), nên không khai man IP được.
- Gói sai chữ ký, sai số trường, port ngoài 1–65535 hoặc dài quá 1200 byte thì bỏ qua im lặng.
- Quá 10 giây không nghe thấy một người thì xóa khỏi danh sách.

### 4.2. Đóng khung (framing) trên TCP

TCP là **dòng byte**, không giữ ranh giới giữa các lần gửi: hai tin gửi liền nhau có thể đến chung một lần `recv()`, một tin dài có thể bị cắt thành nhiều lần. Vì vậy mỗi frame có header cho biết loại và độ dài. Bên nhận đọc header tới dấu `|`, rồi **lặp `recv()` cho tới khi đủ đúng số byte đã khai**. Do đọc theo độ dài, nội dung tin được phép chứa `|`. Độ dài tính theo **byte UTF-8**, không theo ký tự: "chào" có 4 ký tự nhưng 5 byte.

Frame đầu tiên của một kết nối cho biết loại kết nối: `HI2` là chat, `FILE2` là file, loại khác thì đóng.

**Kết nối chat** (mỗi cặp peer một kết nối, dùng hai chiều):

| Frame | Ý nghĩa |
|---|---|
| `HI2\|<user_id>\|<tên>\|` | Chào hỏi, hai bên đều gửi; bên mở kiểm tra ID trả về đúng người mình muốn gặp |
| `MSG2\|<message_id>\|<length>\|<nội dung>` | Một tin nhắn, nội dung đúng `length` byte, tối đa 65 536 |
| `ACK2\|<message_id>\|` | Bên nhận xác nhận **sau khi đã lưu** tin, giao diện hiện "Đã nhận" |
| `PING2` / `PONG2` | Đo độ trễ |
| `CALL_*2` | Báo hiệu gọi thoại |
| `BYE2\|` | Ngắt kết nối |

**Kết nối file** (mỗi file một kết nối riêng, nên gửi file lớn không chặn tin chat):

```
Gửi → Nhận   FILE2|<sender_id>|<transfer_id>|<tên file>|<size>|
Nhận → Gửi   FILE_ACCEPT2|<transfer_id>|      hoặc   FILE_REJECT2|<transfer_id>|<lý do>|
Gửi → Nhận   <size> byte thô của file
Nhận → Gửi   FILE_RESULT2|<transfer_id>|ok|...|
```

So với ví dụ của đề (`MSG|len|text`, `FILE|tên|size|`), nhóm thêm `message_id` để xác nhận và chống lưu trùng, thêm `sender_id` vì kết nối file là kết nối mới nên bên nhận cần biết file của ai, và thêm bước hỏi người nhận.

## 5. Tìm người và giao diện

### 5.1. Máy có nhiều card mạng

Khi thử trên máy thật, nhóm gặp lỗi: máy có cả Wi-Fi và card ảo của Radmin VPN (`26.x.x.x`). Gửi tới `255.255.255.255` thì hệ điều hành chỉ cho gói đi ra **một** card, và có lúc đó là card VPN, nên máy bạn cùng Wi-Fi không thấy mình.

Cách giải trong `discovery.send_hello`: lấy danh sách IP của máy trên từng card, mở mỗi card một socket UDP, `bind((ip, 0))` vào IP đó rồi mới gửi broadcast. Gói vì vậy đi ra **mọi** card.

Hệ quả là bên nhận nghe thấy cùng một người từ nhiều IP, và IP trong danh sách nhảy qua lại. Hàm `_choose_ip` chọn IP theo thứ tự: IP đang dùng nếu còn "sống" và cùng mạng LAN (/24) với mình → IP khác cùng LAN → IP đang dùng nếu còn sống → IP nghe thấy gần nhất. Nhờ vậy IP ổn định và là IP kết nối TCP được.

### 5.2. Giao diện

![Chạy thật 2 cửa sổ trên 1 máy: Hoang A gửi tin, Hoang B nhận được; bên gửi hiện "Đã nhận", thanh dưới ghi TLS 1.3](img/chat-that-2-cua-so.png)

- Danh sách bên trái hiện tên, trạng thái (chấm màu) và số tin chưa đọc của từng người; thanh dưới cùng ghi số peer online, cổng TCP/UDP và "TLS 1.3". Khi có người mới online hoặc quá 10 s không thấy (offline), chương trình báo "X vừa online" / "X vừa offline" (thông báo hệ điều hành, hoặc thanh trạng thái khi cửa sổ đang mở).
- Đổi trạng thái online/away ở menu tài khoản; gói HELLO2 được gửi ngay.
- Tin từ người không phải người đang chat được lưu và hiện huy hiệu số chưa đọc, kèm thông báo của hệ điều hành.
- Trang Truyền file hiện thanh tiến độ %, tốc độ, thời gian còn lại, nút Hủy.

## 6. Chat và truyền file

### 6.1. Chat

- Bấm vào một người thì mở kết nối TCP tới IP:port lấy từ discovery, bắt tay TLS, trao đổi `HI2`.
- **Hai bên mở kết nối cùng lúc:** giữ kết nối do bên có `user_id` nhỏ hơn mở, kết nối kia bị đóng. Hai bên tự quyết giống nhau mà không cần hỏi nhau.
- **Trạng thái tin gửi:** đang gửi → đã gửi (gửi xong) → đã nhận (có `ACK2`) hoặc lỗi. Trạng thái không đi lùi: `ACK2` đến trước khi kịp đánh "đã gửi" thì vẫn giữ "đã nhận". Tin lỗi gửi lại được, dùng **cùng** `message_id`, nên bên nhận không lưu trùng.
- Tin được lưu trong SQLite, mở lại chương trình vẫn còn lịch sử; tìm kiếm được.

### 6.2. Truyền file

- Bên gửi kiểm tra file tồn tại rồi chạy một thread riêng cho lần gửi đó.
- Bên nhận chỉ nhận file từ người đang có trong danh sách và đúng IP; hỏi người dùng Nhận/Từ chối, quá 30 giây thì tự từ chối.
- **Tên file được làm sạch:** từ chối tên rỗng, `..`, chứa `/ \ : * ? " < > |`, tên thiết bị của Windows (`CON`, `NUL`, `COM1`…), để file gửi tới không ghi ra ngoài thư mục nhận.
- File được ghi vào `downloads/recv-<transfer_id>.part`, nhận đủ mới đổi sang tên thật; trùng tên thì thành `tên (1).ext`. Đứt kết nối hoặc hủy thì **xóa file `.part`**.
- Bên gửi chỉ báo "hoàn tất" khi nhận `FILE_RESULT2 ok`.

## 7. Bảo mật (phần làm thêm)

Đề không yêu cầu bảo mật. Khi tự kiểm thử, nhóm thấy bất kỳ ai trong mạng cũng có thể giả gói HELLO2 để ghi đè thông tin người khác, giả danh người khác gửi file hoặc tin nhắn, và đọc toàn bộ nội dung bằng Wireshark. Nhóm thêm ba lớp:

| Lớp | Cách làm | Chặn được |
|---|---|---|
| Khóa nhóm | 32 byte ngẫu nhiên trong `data/lanlink.key`, tạo bằng `--gen-key`, chép tay cho các máy, không đưa lên Git | Người ngoài nhóm |
| UDP | Gói HELLO2 kèm giờ gửi và HMAC-SHA256; sai chữ ký hoặc lệch giờ quá 30 giây thì bỏ | Giả gói HELLO2, phát lại gói cũ |
| TCP | TLS 1.3 với khóa chia sẻ trước (TLS-PSK), module `ssl` chuẩn; không cần chứng chỉ | Nghe lén, sửa dữ liệu, giả danh khi kết nối |
| Chống ngập | Tối đa 4 kết nối chưa xác thực mỗi IP, phải bắt tay xong trong 3 giây | Kết nối im lặng chiếm hết thread |

Giới hạn còn lại: cả nhóm dùng chung một khóa nên người trong nhóm vẫn giả được nhau; âm thanh cuộc gọi chưa mã hóa; Wireshark vẫn thấy ai nói chuyện với ai. Cờ `--insecure` (bật tay ở mọi máy) tắt mã hóa, chỉ dùng để chụp Wireshark.

## 8. Vấn đề gặp phải và cách giải quyết

| Vấn đề | Nguyên nhân | Cách giải quyết |
|---|---|---|
| Máy bạn cùng Wi-Fi không thấy mình | Máy có nhiều card mạng (Wi-Fi + VPN), broadcast chỉ đi ra một card | Gửi riêng qua từng card bằng socket `bind` vào IP của card đó (mục 5.1) |
| IP của một người nhảy qua lại | Nghe cùng một người từ nhiều card | `_choose_ip`: giữ IP ổn định, ưu tiên IP cùng LAN |
| Tin bị dính hoặc bị cắt | TCP là dòng byte, không có ranh giới tin | Header có độ dài, lặp `recv()` cho đủ byte (mục 4.2) |
| Hai bên bấm chat cùng lúc tạo hai kết nối | Mỗi bên đều mở một kết nối | Giữ kết nối do bên có `user_id` nhỏ hơn mở |
| Hai file cùng tên nhận đồng thời ghi đè nhau | Cùng ghi vào một tên file tạm | File tạm theo `transfer_id`; giữ chỗ tên cuối bằng `open(path, "x")` |
| Bên gửi file đôi khi làm mất phần cuối dữ liệu | TLS 1.3 gửi "session ticket" sau bắt tay; bên gửi đóng socket khi chưa đọc nó, Windows gửi RST. Đo: hỏng 25/30 lần | Tắt session ticket (`num_tickets = 0`): đạt 30/30 lần |
| Kết nối mở rồi im lặng giữ thread mãi | Đọc header không có hạn chờ | Hạn 3 giây cho bắt tay, 10 giây cho frame đầu; tối đa 4 kết nối chưa xác thực mỗi IP |
| Máy chạy Python 3.10 không bật được bảo mật | `ssl.SSLContext.set_psk_server_callback` chưa có ở 3.10 (kiểm tra ra `False`) | Cài Python 3.13 (ra `True`); dùng lệnh `py` vì `python` trên máy vẫn trỏ tới 3.10 |
| Gõ dở bị tin đến chen vào (bản dòng lệnh) | `input()` và `print()` của hai thread cùng ghi một dòng | `prompt_toolkit` + `patch_stdout()`; bản GUI dùng Qt Signal (mục 3.2) |
| Giao diện bị đơ hoặc crash khi tin đến | Thread mạng sửa thẳng widget Qt | Chỉ phát sự kiện; thread GUI tự vẽ |

## 9. Kiểm thử và Wireshark

### 9.1. Kiểm thử tự động

Chạy từ gốc repo, mỗi file in `OK` khi đạt. Chạy lại ngày 30/11/2026 trên Windows 11, Python 3.13.17: **11/11 file đạt**.

| File test | Kiểm tra |
|---|---|
| `test_protocol.py` | Đóng gói/đọc frame, dữ liệu sai bị từ chối |
| `test_discovery.py` | Gói HELLO2 hợp lệ/rác, timeout 10 giây, trùng ID |
| `test_chat.py` | Chat hai chiều, ACK, kết nối trùng, unread |
| `test_filetransfer.py` | File rỗng, file lớn, tên `../x`, trùng tên, đứt giữa chừng xóa `.part` |
| `test_storage.py`, `test_monitor.py`, `test_voice.py` | Lưu SQLite, đo RTT, gói âm thanh |
| `test_secure.py`, `test_security.py` | Khóa, ký HELLO2, bắt tay TLS-PSK; các lỗ hổng đã tìm phải bị chặn |
| `test_gui.py` | Giao diện thật chạy ở chế độ không màn hình |
| `test_e2e.py` | Hai tiến trình thật nói chuyện qua TLS |

Thử bằng tay trên một máy (hai cửa sổ, `--broadcast 127.255.255.255`): đăng ký, hai bên thấy nhau, gửi tin tiếng Việt, hiện "Đã nhận" và "TLS 1.3".

### 9.2. Wireshark

![Ảnh 1 – bộ lọc udp.port == 9999: các gói HELLO2 gửi tới 127.255.255.255:9999; khung dưới là nội dung gói 493](img/01-udp-broadcast.png)

**Ảnh 1 – UDP broadcast.** Thử trên một máy nên địa chỉ broadcast là `127.255.255.255` (trên LAN thật là `255.255.255.255`). Mỗi cửa sổ gửi một datagram tới cổng 9999 khoảng 3 giây một lần (cột Time: 372,8 → 375,8 → 378,8…; hai gói gần nhau là của hai cửa sổ). Không có bắt tay hay xác nhận: UDP gửi là xong, mất gói thì gói sau bù lại. Gói 493 dài 164 byte dữ liệu, đọc được trực tiếp vì gói UDP chỉ được ký chứ không mã hóa: `HELLO2|<user_id>|Hoang B|5000|online|chat,file,monitor,voice|1796017333|<chữ ký HMAC>|`. Cổng nguồn đổi mỗi lần vì mỗi lần gửi chương trình mở socket mới cho từng card mạng (mục 5.1).

![Ảnh 2 – bộ lọc tcp.port == 5000: bắt tay 3 bước (gói 494–496) rồi bắt tay TLS 1.3 (Client Hello, Server Hello)](img/02-tcp-handshake.png)

**Ảnh 2 – bắt tay 3 bước TCP.** Khi Hoang A mở chat với Hoang B (cổng 5000): gói 494 A gửi `SYN` (`Seq=0`), gói 495 B trả `SYN, ACK` (`Ack=1`), gói 496 A trả `ACK`; từ đây kết nối mới được dùng. Ngay sau đó là bắt tay TLS 1.3 (gói 497 `Client Hello`, 499 `Server Hello`), rồi các frame `HI2`/`MSG2` đi trong gói `Application Data` đã mã hóa. Vì cổng 5000 không phải cổng TLS quen thuộc, nhóm dùng Decode As → TLS để Wireshark nhận đúng giao thức.


## 10. Phần làm thêm ngoài đề

| Phần | Mô tả |
|---|---|
| Giao diện đồ họa | PySide6, chế độ sáng/tối, thông báo hệ thống, khay hệ thống, avatar |
| Tài khoản cục bộ | Đăng ký/đăng nhập, mật khẩu băm scrypt, không gửi qua mạng |
| Lưu lịch sử | SQLite: tin nhắn, lịch sử file, lịch sử cuộc gọi; tìm kiếm |
| Xác nhận đã nhận, gửi lại tin lỗi | `ACK2`, không lưu trùng nhờ `message_id` |
| Hỏi trước khi nhận file, hủy giữa chừng | `FILE_ACCEPT2`/`FILE_REJECT2`, tốc độ và thời gian còn lại |
| Đo chất lượng mạng | Độ trễ (RTT), độ dao động, % mất gói, thông lượng |
| Xem frame giao thức | Liệt kê từng frame gửi/nhận, header và hex; nội dung tin ẩn mặc định |
| Gọi thoại 1-1 | Báo hiệu trên TCP, âm thanh PCM 16 kHz qua UDP, bộ đệm chống giật |
| Bảo mật | TLS-PSK, ký HMAC gói HELLO2, chống ngập kết nối (mục 7) |
| Kiểm thử tự động | 11 file test, gồm test GUI và test hai tiến trình |

## 11. Kết luận và phân công

Nhóm hoàn thành đủ các yêu cầu chức năng của đề: tìm người bằng UDP broadcast kèm thông báo khi có người online/offline, trạng thái online/away, chat TCP với nhiều người kèm đếm tin chưa đọc, gửi file có tiến độ phần trăm trong thread riêng, protocol có header độ dài, xử lý lỗi không làm chương trình crash; giao diện GUI không bị tin đến làm hỏng. Ngoài đề, nhóm thêm lưu lịch sử, xác nhận đã nhận, gọi thoại, đo mạng và lớp bảo mật.

Hạn chế: chưa thử nhiều trên hai máy thật trong các mạng khác nhau; danh sách peer đôi khi chỉ hiện người mới sau khi người đó nhắn tin tới; âm thanh cuộc gọi chưa mã hóa.

| Thành viên | Phụ trách |
|---|---|
| Hoàng | Tìm người qua UDP (`discovery.py`), giao diện dòng lệnh bản 1.0, xử lý nhiều card mạng, ghép báo cáo |
| Huy | Protocol và chat TCP (`protocol.py`, `chat.py`), thiết kế `CONTRACT_V2`, giao diện bản 2.0 |
| Nam | Truyền file (`filetransfer.py`), lớp bảo mật (`secure.py`), kiểm thử, Wireshark |

**Tài liệu tham khảo:** đề bài "LAN Chat & File Sharing"; Beej's Guide to Network Programming; tài liệu Python `socket`, `ssl`, `threading`; tài liệu PySide6 (Qt for Python).
