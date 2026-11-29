# Bảo mật cho LAN Chat: lỗ hổng, cách khắc phục (thiết kế đề xuất)

Người viết: Nam (C). Ngày: 29/11/2026. Trạng thái: **đã cài đặt trên nhánh `c-security`** (code: `src/secure.py` và các chỗ gọi trong `chat.py`, `filetransfer.py`, `discovery.py`, `lanchat.py`). Kết quả cài đặt và kiểm thử: mục 12.

Quy ước đánh dấu trong file này:

- **[Đã chạy thật]**: tôi đã chạy thử trên máy và thấy kết quả.
- **[Suy ra từ code]**: kết luận từ việc đọc code, chưa tái hiện.
- **[Chưa chắc]**: chưa kiểm chứng.

Bối cảnh: đề bài không nhắc mã hóa hay bảo mật, rubric không chấm bảo mật. CONTRACT §9 của nhóm đang ghi "không làm mã hóa". Task này là phần được giao thêm, nên muốn cài đặt thì phải sửa CONTRACT (xem mục 7).

---

## 1. Mô hình đe dọa

Kẻ gian là **một máy khác trong cùng mạng LAN**:

- nghe được các gói trên mạng (ví dụ bằng Wireshark);
- gửi được gói UDP và mở được kết nối TCP tới các cổng của chương trình;
- **không có** file khóa `lanchat.key` của nhóm.

Ngoài phạm vi: kẻ gian đã chiếm máy của một thành viên, hoặc người trong nhóm cố tình phá.

---

## 2. Các lỗ hổng (trước khi cài đặt; đã khắc phục, xem mục 12)

### Lỗ hổng 1: Giả mạo gói UDP `HELLO`

Gói `HELLO|Quan|6000|online` không có gì chứng minh người gửi đúng là Quan. Máy nhận chỉ kiểm tra định dạng (đủ 4 trường, port hợp lệ, status hợp lệ).

**Ví dụ [Đã chạy thật].** Quan đang online với cổng 6000. Kẻ gian gửi `HELLO|Quan|9999|online`:

- danh sách người online đổi cổng của Quan từ 6000 thành 9999;
- địa chỉ IP trong thí nghiệm giữ nguyên, vì hàm `_choose_ip` của `discovery.py` ưu tiên IP đã thấy gần đây nếu IP mới không cùng dải mạng với máy mình;
- **[Suy ra từ code]** nếu máy kẻ gian ở cùng dải mạng với máy nạn nhân, `_choose_ip` ưu tiên IP cùng dải, nên cả IP lẫn cổng đều có thể bị chiếm. Khi đó `/chat Quan` hoặc `/send` sẽ nối tới máy kẻ gian.

### Lỗ hổng 2: Giả danh khi mở kết nối TCP

Kết nối chat mở bằng `HI|<tên>|`. Hàm `_worker` trong `chat.py` chỉ kiểm tra tên đúng cú pháp (`discovery.valid_name`) và khác tên của chính mình. Không kiểm tra người gửi có đúng là người đó không.

**Ví dụ [Đã chạy thật].** Kẻ gian kết nối vào cổng chat và gửi `HI|Quan|`. Chương trình ghi `state.chats["Quan"]` là kết nối của kẻ gian. Từ đó mọi tin nó gửi hiện ra dạng `[Quan] ...`, và người dùng không có cách nào biết đó không phải Quan.

### Lỗ hổng 3: Không mã hóa, không chống sửa nội dung

Chat và file đi qua mạng dạng chữ thường, không có chữ ký trên từng gói.

**Ví dụ.** Kẻ gian mở Wireshark, lọc `tcp.port == 5000`, chọn Follow TCP Stream và đọc được nguyên văn `MSG|8|xin chao` cùng nội dung file. Kẻ gian đứng trên đường đi còn có thể **chèn hoặc sửa tin** mà hai bên không phát hiện. Phần đọc nội dung là hệ quả trực tiếp của việc không mã hóa. Phần chèn/sửa là **[Suy ra từ thiết kế]**, chưa tái hiện.

### Lỗ hổng 4: Giả dòng thông báo qua ký tự xuống dòng

Nội dung tin chat được in nguyên văn lên màn hình, kể cả ký tự xuống dòng.

**Ví dụ.** Kẻ gian gửi tin `chào\n[*] Quan went offline`. Khi người dùng mở lại tin chưa đọc, màn hình hiện một dòng trông y hệt thông báo hệ thống thật. Lỗi nằm ở `chat.py` (hàm `_deliver`, sau đó `open_chat` in lại các dòng lưu trong `history`). **[Suy ra từ code]**, ca thử tự động chỉ xác nhận chuỗi nhiều dòng được lưu và chuyển cho `ui.out`.
Ban đầu chỉ sửa cho tên file và tên người gửi trong `filetransfer.py`; nay nội dung tin chat cũng được làm sạch bằng `ui.clean` trong `chat._deliver`.

### Lỗ hổng 5: Treo tài nguyên khi nhận file (**đã sửa**)

Trước đây, kẻ gian gửi header file rồi im lặng thì thread nhận chờ mãi, file tạm `.part` nằm lại. **[Đã chạy thật]** Đã sửa bằng timeout 30 giây (`RECV_TIMEOUT` trong `filetransfer.py`) và có unit test (`test_14`).

### Kết quả các ca kiểm thử không phải lỗ hổng

| Ca | Kết quả |
|---|---|
| Header rác hoặc trường dài hơn 255 byte | `ProtocolError`, không crash [Đã chạy thật] |
| Tên file `../../x` | Chỉ lưu trong `downloads/` [Đã chạy thật] |
| Gói UDP rác, port 99999, status lạ | Bỏ qua, không crash, không thêm peer giả [Đã chạy thật, ca 14 của `test_integration.py`] |

---

## 3. Nền tảng chung: một khóa ngẫu nhiên của nhóm

- Lệnh `python src/lanchat.py --gen-key` tạo file `lanchat.key` chứa 32 byte ngẫu nhiên do máy sinh ra.
- Cả nhóm dùng **chung** một file này. Chép một lần sang các máy còn lại (USB hoặc nhắn riêng), đặt ở thư mục gốc repo.
- File được thêm vào `.gitignore`, nên `git clone` mới sẽ **không** kèm theo; máy mới phải chép lại.
- Chương trình tự đọc khi chạy; có biến môi trường `LANCHAT_KEY` thì dùng biến đó thay file. **Không phải gõ mật khẩu** mỗi lần bật chương trình.
- Thiếu cả file lẫn biến môi trường thì chương trình dừng và in hướng dẫn. Nó **không tự sinh khóa mới**, vì mỗi máy một khóa khác nhau sẽ không thấy nhau mà không có thông báo lỗi.

### Lúc demo

Chép file khóa là bước làm ở nhà, một lần. Lúc demo không phải làm lại, **trừ** ba trường hợp:

| Trường hợp | Lý do |
|---|---|
| Demo trên máy khác máy đã chép (máy phòng lab, máy giảng viên) | Chưa có file khóa |
| `git clone` repo mới về một máy | File bị `.gitignore` chặn nên không đi theo Git |
| Ai đó chạy lại `--gen-key` | Tạo khóa mới, các máy còn lại giữ khóa cũ nên không thấy nhau |

Nên mang file khóa trong USB làm dự phòng và chạy thử trước buổi demo bằng đúng hai máy sẽ dùng.

---

## 4. Khắc phục UDP: ký gói `HELLO` bằng HMAC

Định dạng mới:
```
HELLO|<name>|<port>|<status>|<timestamp>|<mac>
mac = HMAC-SHA256(khóa, "HELLO|<name>|<port>|<status>|<timestamp>")
```

- **HMAC** là mã xác thực: không có khóa thì không tính ra mã đúng, và nội dung đổi dù một chữ thì mã sai. Dùng `hmac`, `hashlib` có sẵn trong thư viện chuẩn, so sánh bằng `hmac.compare_digest`.
- **`timestamp`** là giờ lúc gửi. Bên nhận từ chối gói có giờ lệch quá **30 giây** so với đồng hồ máy mình, để kẻ gian ghi lại một gói hợp lệ rồi phát lại muộn thì bị bỏ qua (chống **replay**).
- Gói sai chữ ký hoặc sai giờ thì **bỏ qua im lặng**, đúng quy ước CONTRACT §2.
- Gói vẫn nhỏ (dưới 200 byte), nằm trong bộ đệm `recvfrom(2048)` hiện có.

**Giới hạn.** Kẻ gian phát lại một gói hợp lệ **ngay trong 30 giây** vẫn lọt. Hậu quả bị giới hạn: danh sách có thể trỏ nhầm IP tạm thời. Nhưng khi người dùng `/chat` tới IP sai, lớp TCP (mục 5) từ chối bắt tay, nên kẻ gian không thu được gì. Vì vậy **lớp TCP mới là chỗ bảo vệ thật**, lớp UDP chủ yếu giảm quấy rối và giả mạo từ người ngoài.

**Đồng hồ.** Mức lệch đồng hồ giữa các máy phải nhỏ hơn 30 giây. Nếu lớn hơn, hai máy không thấy nhau mà không có thông báo lỗi. **[Chưa chắc]** Độ lệch thực tế của máy trong nhóm, chưa đo. Trước demo cần đồng bộ giờ Windows (Settings → Time & language → Date & time → Sync now).

---

## 5. Khắc phục TCP: TLS-PSK

**TLS** là giao thức mã hóa nằm trên TCP. **PSK** (pre-shared key, khóa chia sẻ trước) nghĩa là hai bên đã có sẵn cùng một khóa nên không cần chứng chỉ. Module `ssl` của thư viện chuẩn Python hỗ trợ qua `set_psk_client_callback` và `set_psk_server_callback`.

### Cách hoạt động khi mở kết nối

1. Máy gọi gửi lời chào kèm một **binder**, tính từ khóa chung và nội dung bắt tay.
2. Máy nhận tự tính lại binder bằng khóa của mình. **Khác nhau thì hủy kết nối.** Đây là bước chứng minh danh tính: không có khóa thì không qua được.
3. Hai bên dẫn xuất khóa phiên từ khóa chung và số ngẫu nhiên của kết nối này, rồi mã hóa mọi dữ liệu sau đó bằng thuật toán **AEAD** (mã hóa kèm thẻ xác thực): sửa dù một bit giữa đường thì bên nhận phát hiện và hủy.

### Bằng chứng từ bản thử [Đã chạy thật]

Bản thử chạy trên loopback giữa hai socket, có proxy ghi lại byte trên dây (Python 3.15.2, OpenSSL 3.5.9):

| Ca | Kết quả |
|---|---|
| Hai bên cùng khóa | Bắt tay thành công, **TLS 1.3**, mã hóa `TLS_CHACHA20_POLY1305_SHA256`, server nhận đúng nội dung. Trên dây không thấy chữ `bí mật` hay `HI\|Nam` dạng chữ thường |
| Client dùng sai khóa | Bắt tay thất bại: `BINDER_DOES_NOT_VERIFY` ở server, `TLSV1_ALERT_DECRYPT_ERROR` ở client |

Bản thử chưa nằm trong repo; nó chỉ chứng minh cơ chế chạy được, chưa tích hợp vào `chat.py`.

### Hiệu quả với từng lỗ hổng

| Lỗ hổng | Sau khi có TLS-PSK |
|---|---|
| 2. Giả danh `HI\|Quan\|` | Kẻ gian không có khóa nên không qua được bắt tay; tin của nó không bao giờ tới `_worker` |
| 3. Nghe lén bằng Wireshark | Chỉ thấy dữ liệu mã hóa |
| 3. Chèn hoặc sửa tin giữa đường | Thẻ xác thực sai, bên nhận hủy kết nối |
| 1. `HELLO` bị phát lại dẫn `/chat` tới máy kẻ gian | Kẻ gian không có khóa nên bắt tay thất bại |

### Thiết kế khi cài vào code

| Vấn đề | Cách xử lý dự kiến |
|---|---|
| Bắt tay TLS nằm ở đâu: nếu làm trong vòng `accept`, một kết nối im lặng chặn mọi người (CONTRACT yêu cầu acceptor không đọc dữ liệu) | Bắt tay trong thread `_worker`, nơi đã có timeout 10 giây (`HEADER_TIMEOUT`) |
| Lỗi bắt tay có làm chết thread không | `ssl.SSLError` là lớp con của `OSError`; các khối `except (OSError, ProtocolError)` có sẵn trong `chat.py` tự bắt |
| Gửi file đi qua đâu | `_send_worker` bọc socket sau `create_connection`; phía nhận đi qua acceptor của `chat.py` nên được bọc cùng một lần |
| Chụp Wireshark khung `MSG`/`FILE` dạng chữ | Cờ `--insecure` bật tay, cả hai bên cùng bật, in cảnh báo `[!] Chạy KHÔNG mã hóa`. **Không bao giờ tự lùi** về không mã hóa khi bắt tay lỗi, vì kẻ gian sẽ phá bắt tay để ép lùi |
| Biết mã hóa đang bật | Thêm hậu tố `[TLS 1.3]` vào dòng `Connected to ...` |

---

## 6. Hai việc nhỏ đi kèm

1. **Lọc ký tự điều khiển trong nội dung tin chat** (sửa lỗ hổng 4), để tin chứa xuống dòng không giả được dòng `[*] ...`. Nằm trong `chat.py`.
2. **Dòng nhắc khi chưa thấy ai** sau 15 giây: `[*] Chưa thấy ai: kiểm tra file khóa lanchat.key và giờ hệ thống`. Cần vì sai khóa hoặc lệch giờ đều dẫn tới "không thấy nhau" mà không có thông báo lỗi nào.

---

## 7. Những gì vẫn KHÔNG được bảo vệ

- **Người có file `lanchat.key` vẫn giả được người khác trong nhóm**, vì cả nhóm dùng chung một khóa. Cơ chế này chống được người ngoài, không chống được người trong. Muốn phân biệt từng người cần khóa riêng cho mỗi người (xem mục 9).
- **Lộ file khóa là lộ hết.** Phải chạy `--gen-key` lại rồi chép cho cả nhóm. Độ an toàn của file bằng độ an toàn của cách chép nó.
- Wireshark vẫn thấy: ai nối với ai, kích thước và thời điểm gói, chuỗi `lanchat` trong lời chào TLS. Không thấy nội dung.
- Gói `HELLO` vẫn là chữ thường (thông tin hiện diện không bí mật; giờ nó chỉ không giả được).
- **[Chưa chắc]** Có **forward secrecy** hay không (lộ khóa sau này có giải mã được gói đã ghi từ trước không): chưa kiểm tra OpenSSL dùng chế độ nào.

---

## 8. Điểm kỹ thuật cần kiểm chứng khi làm

| Rủi ro | Cách kiểm chứng |
|---|---|
| **Đọc và ghi đồng thời trên một socket TLS**: thread nhận chờ `recv` trong khi luồng chính `send`. **[Chưa chắc]** Python/OpenSSL xử lý an toàn không | Ca "chat trong lúc gửi file 200 MB" (ca 10) của `test_integration.py` |
| Test cũ gửi `HELLO` không ký và nối TCP thẳng | Cập nhật `test_discovery.py`, `test_chat.py`; `test_integration.py` truyền file khóa cho 3 instance |
| Tốc độ gửi file lớn qua TLS | Đo bằng ca gửi 200 MB |
| Phiên bản Python của các máy trong nhóm | Máy tác giả là 3.15.2 có `set_psk_*_callback`. **[Chưa chắc]** Bản thấp nhất có API này (nhớ là 3.13, chưa kiểm chứng). CONTRACT hiện ghi Python 3.10+ |
| Hiển thị khi đang gõ dở (đề mục 4.3) | Kiểm tra tay trên terminal thật sau khi cài |

---

## 9. Phương án đã cân nhắc nhưng không chọn

| Phương án | Vì sao không chọn |
|---|---|
| Chỉ ký `HI` và `HELLO` bằng HMAC, không mã hóa TCP | Kẻ gian vẫn đọc được nội dung, và có thể chen vào luồng TCP sau bắt tay |
| TLS có chứng chỉ | Phải tạo và phân phối chứng chỉ; thư viện chuẩn không tạo được chứng chỉ, máy nhóm chưa chắc có `openssl` |
| Thư viện ngoài (`PyNaCl`, `cryptography`) | Thêm dependency; đề ghi dùng socket API gốc của ngôn ngữ (**[Chưa chắc]** có cho phép không, nên hỏi giảng viên) |
| Mỗi máy tự tạo khóa riêng, nhớ "dấu vân tay" ở lần gặp đầu (TOFU, giống SSH) | Cần thư viện ngoài để tạo chứng chỉ; với chat hai chiều thì bên nhận cũng phải kiểm tra bên gọi (**[Chưa chắc]** làm gọn được bằng `ssl` thư viện chuẩn không, chưa thử); lần gặp đầu vẫn có thể bị giả mạo. Phù hợp làm **hướng phát triển** vì phân biệt được từng người |
| Hỏi mật khẩu mỗi lần bật chương trình | Phiền người dùng; khóa ngẫu nhiên trong file cũng mạnh hơn mật khẩu gõ tay |
| Ghi cứng khóa trong mã nguồn | Khóa nằm luôn trong Git, ai có repo là có khóa |

---

## 10. Các quyết định thiết kế đã chốt

| # | Quyết định | Chốt |
|---|---|---|
| 1 | Cách đưa khóa vào | File `lanchat.key`, hoặc biến môi trường `LANCHAT_KEY`; không gõ tay. Lệnh `--gen-key` |
| 2 | Chạy không mã hóa | Bắt buộc có khóa; `--insecure` bật tay cả hai bên, chỉ để chụp Wireshark; không tự lùi |
| 3 | Lệch giờ cho phép của `HELLO` | 30 giây |
| 4 | Thông báo mã hóa | Hậu tố `[TLS 1.3]` trong dòng `Connected to` |
| 5 | Phần UDP | Đã đồng ý |
| 6 | Hướng TCP | Hướng TLS-PSK với file khóa đã được người làm đồng ý để tiếp tục |

Việc cần nhóm quyết định **trước khi merge**: có sửa CONTRACT hay không (§0 thêm `secure.py`, §2 định dạng `HELLO`, §3 TLS cho TCP, §9 bỏ mục "không làm mã hóa"), và mọi máy có Python đủ mới không.

---

## 11. Kế hoạch cài đặt (nhánh `c-security`)

| Bước | Việc | File |
|---|---|---|
| 1 | Tạo `secure.py`: đọc khóa, `--gen-key`, ngữ cảnh TLS phía server/client, hàm ký và kiểm tra `HELLO`; test riêng | `src/secure.py`, `src/test_secure.py` |
| 2 | TCP chat dùng TLS-PSK; lọc ký tự điều khiển trong tin chat | `src/chat.py` |
| 3 | Gửi file dùng TLS-PSK | `src/filetransfer.py` |
| 4 | Ký và kiểm tra `HELLO`; dòng nhắc khi chưa thấy ai | `src/discovery.py`, `src/lanchat.py` |
| 5 | Cập nhật test; chạy `test_integration.py` với file khóa | các `test_*.py` |
| 6 | Cập nhật CONTRACT, README, hướng dẫn Wireshark, báo cáo | `docs/`, `README.md` |

Mỗi bước chạy test trước khi sang bước sau. Các file test hiện có là cơ sở để biết bước nào làm hỏng gì.

---

## 12. Kết quả cài đặt (29/11/2026)

### Đã làm

| File | Thay đổi |
|---|---|
| `src/secure.py` (mới) | `gen_key`, `load_key`, `enable`, `wrap_server`, `wrap_client`, `tag`, `sign_hello`, `verify_hello` |
| `src/state.py` | `HELLO_MAX_SKEW = 30` |
| `src/chat.py` | Bắt tay TLS phía nhận trong `_worker`, phía gọi trong `open_chat`; dòng `Connected to ... [TLSv1.3]`; làm sạch nội dung tin (`ui.clean`) |
| `src/filetransfer.py` | Bắt tay TLS trong `_send_worker`; dùng `ui.clean` thay hàm riêng |
| `src/discovery.py` | Ký gói khi gửi, kiểm tra khi nhận |
| `src/ui.py` | Hàm `clean()` dùng chung |
| `src/lanchat.py` | `--gen-key`, `--insecure`, nạp khóa (thiếu thì dừng), dòng nhắc sau 15 giây |
| `.gitignore` | `lanchat.key` |
| `src/test_secure.py` (mới), `src/test_integration.py` | Test cho phần bảo mật |

### Kiểm thử [Đã chạy thật]

| Bộ test | Kết quả |
|---|---|
| `test_secure.py` (14 test: khóa, ký HELLO, chống phát lại, bắt tay đúng/sai khóa) | 14/14, chạy lặp 15 lần đều đạt |
| `test_integration.py` (27 ca, instance thật có mã hóa) | 27/27, chạy 2 lần liên tiếp |
| `test_protocol`, `test_chat`, `test_discovery`, `test_filetransfer` (chế độ không mã hóa) | Đều đạt, không phải sửa |
| `--gen-key` từ dòng lệnh: tạo, không ghi đè, nằm trong `.gitignore`; thiếu khóa thì dừng mã 1 | Đúng |

Các ca bảo mật mới trong `test_integration.py`: 23 instance khác khóa không thấy ai; 24 có dòng nhắc sau 15 giây; 25 `HI|Quan|` không TLS bị từ chối; 26 TLS sai khóa bị từ chối (`TLSV1_ALERT_DECRYPT_ERROR`); 27 khóa sai định dạng thì chương trình dừng.

### Lỗi tìm ra trong lúc cài (đã sửa)

1. **Session ticket của TLS 1.3 làm mất dữ liệu cuối trên Windows.** Sau bắt tay, server TLS 1.3 gửi thêm "session ticket". Bên gửi file gửi xong là đóng mà chưa đọc ticket; trên Windows, đóng socket khi còn dữ liệu chưa đọc sinh ra RST, bên nhận có thể mất phần cuối. Đo trên bản thử: **có ticket 25/30 lần hỏng, tắt ticket (`num_tickets = 0`) 30/30 lần đạt**. App không dùng tính năng kết nối lại nhanh nên tắt không mất gì.
2. **Dòng `Connected to ... [None]`** khi hai bên `/chat` nhau cùng lúc: kết nối thua bị đóng trước khi lấy phiên bản TLS. Sửa: lấy phiên bản ngay sau bắt tay.
3. **Lỗi trong test** (không phải app): ca 8 gõ `/chat Nam` khi Huy chưa nhận được `HELLO` của Nam. Sửa: ca 2 chờ mọi người thấy đủ nhau.

### Cập nhật các điểm ở mục 8

| Rủi ro | Trạng thái |
|---|---|
| Đọc và ghi đồng thời trên một socket TLS | Ca 7, 10, 18 (chat hai chiều, chat trong lúc gửi file 200 MB) đạt ở cả 2 lần chạy; chưa thấy lỗi, nhưng test không chứng minh được là không bao giờ lỗi |
| Tốc độ file lớn qua TLS | File 200 MB qua loopback vẫn xong trong thời hạn của test; chưa đo con số cụ thể |
| Phiên bản Python tối thiểu, forward secrecy | **[Chưa chắc]**, chưa kiểm tra |
| Hai máy thật, đồng hồ lệch, Wireshark nhận ra TLS trên cổng 5000 | Chưa làm, cần thử tay |

---

## 13. Cách tự kiểm chứng các kết quả trong file này

- Lỗ hổng 1, 2 và ca "treo tài nguyên": script kiểm thử gọi thẳng các hàm của `discovery.py`, `chat.py`, `filetransfer.py` bằng `socketpair`. Script tạm, **không nằm trong repo**.
- Bản thử TLS-PSK: script tạm, **không nằm trong repo**.
- Các ca còn lại: `python src/test_integration.py` và các `python src/test_*.py` (xem `docs/checklist-kiem-thu.md`).
