# Bảo mật cho LANLink 2.0 (nhánh `c-opnened`): lỗ hổng, thiết kế khắc phục, ví dụ

Người viết: Nam (C). Ngày: 29/11/2026.
Trạng thái: **đã cài đặt trên nhánh `c-opnened-security`** (30/11/2026), **trừ bảo vệ âm thanh** (nhóm quyết định bỏ qua). Kết quả cài đặt và kiểm thử: **mục 16**.

File này là bản V2 của `docs/bao-mat-thiet-ke.md` (đã làm cho bản CLI trên nhánh `c-security`). V2 khác bản CLI nhiều (giao thức mới, GUI, gọi thoại, SQLite), nên không chép lại được: các lỗ hổng, điểm gắn code và cả những việc phải làm thêm đều khác.

**Quy ước nhãn**

- **[Đã chạy thật]**: đã chạy lệnh hoặc test và thấy kết quả.
- **[Suy ra từ code]**: kết luận từ việc đọc code, chưa tái hiện.
- **[Chưa chắc]**: chưa kiểm chứng.

**Cách đọc file này**

| Bạn muốn... | Đọc mục |
|---|---|
| Hiểu vì sao cần bảo mật, bằng ví dụ | 1, 3 |
| Biết V2 đã có gì và còn thiếu gì | 2, 3, 4 |
| Hiểu cơ chế khắc phục | 5, 6, 7, 8 |
| Biết sửa ở file nào, dòng nào | 9 |
| Làm theo từng bước | 11, 12 |
| Tra từ khóa lạ | 14 |

---

## Mục lục

1. Bối cảnh và mô hình đe dọa
2. V2 là gì, và đã tự bảo vệ được những gì
3. Các lỗ hổng còn lại (kèm kết quả chạy thật và ví dụ)
4. Tổng hợp: lỗ hổng nào do cơ chế nào giải quyết
5. Nền tảng: khóa chung của nhóm
6. Khắc phục UDP: ký gói `HELLO2`
7. Khắc phục TCP: TLS-PSK cho chat và file
8. Khắc phục các phần còn lại: gọi thoại và quá tải
9. Điểm gắn code trong V2
10. Phần không đổi và tác động lên các tính năng khác
11. Kế hoạch theo pha
12. Kế hoạch kiểm thử
13. Những gì vẫn KHÔNG được bảo vệ, rủi ro chưa kiểm chứng
14. Bảng thuật ngữ và câu hỏi thường gặp
15. Các quyết định cần chốt
16. Kết quả cài đặt (đã làm, kết quả test, việc còn lại)

---

## 1. Bối cảnh và mô hình đe dọa

### 1.1. Ứng dụng làm gì

LANLink là ứng dụng chat, gửi file và gọi thoại giữa các máy trong cùng mạng LAN, không cần server. Mỗi máy:

- **tự giới thiệu** mình cho cả mạng bằng gói UDP `HELLO2` (cổng 9999, mỗi 3 giây);
- **mở kết nối TCP** riêng cho chat (`HI2`, `MSG2`...), cho mỗi file (`FILE2`);
- **gửi âm thanh qua UDP** khi gọi thoại.

### 1.2. Kẻ gian là ai

**Một máy khác trong cùng mạng LAN.** Ví dụ: người ngồi cùng quán cà phê dùng chung Wi-Fi, máy khác trong phòng lab, hoặc máy bị nhiễm mã độc trong mạng nhà.

Kẻ gian này làm được:

- nghe các gói đi qua mạng (ví dụ bằng Wireshark);
- gửi gói UDP bất kỳ tới cổng 9999 và tới cổng gọi thoại;
- mở kết nối TCP bất kỳ tới cổng chat của bạn.

Kẻ gian này **không có** khóa chung của nhóm.

**Ngoài phạm vi:** kẻ gian đã chiếm quyền trên chính máy của bạn; người trong nhóm cố ý phá hoại (vì họ có khóa); tấn công qua Internet (V2 chỉ chạy trong LAN).

### 1.3. Một câu chuyện làm ví dụ xuyên suốt

Cả file dùng ba nhân vật:

- **Nam**: người dùng đang cầm máy này.
- **Quan**: bạn của Nam, đang online. ID của Quan (rút gọn) là `3f2b…`, đang nghe cổng TCP **6000**, IP `192.168.1.50`.
- **Mallory**: kẻ gian ở cùng mạng, IP `192.168.1.77`.

Mallory muốn: (a) mạo danh Quan để lừa Nam; (b) nghe lén cuộc nói chuyện giữa Nam và Quan; (c) làm app của Nam tê liệt.

---

## 2. V2 là gì, và đã tự bảo vệ được những gì

### 2.1. Khác biệt cốt lõi so với bản CLI

| | Bản CLI (`main`, `c-security`) | V2 (`c-opnened`) |
|---|---|---|
| Giao diện | Dòng lệnh | GUI PySide6 (`gui_app.py`) |
| Định danh | Tên người dùng, **phải duy nhất** | `user_id` (UUID), tên có thể trùng |
| Gói tìm người | `HELLO\|name\|port\|status` | `HELLO2\|user_id\|name\|port\|status\|caps\|` |
| Chat | `HI\|`, `MSG\|` | `HI2\|`, `MSG2\|`, `ACK2\|`, `PING2\|`, `PONG2\|`, `CALL_*2\|` |
| File | `FILE\|`, tự lưu | `FILE2\|`, **hỏi người nhận**, `FILE_RESULT2` |
| Gọi thoại | Không có | Có (UDP, PCM 16 kHz) |
| Lưu trữ | Không | SQLite (`lanlink.db`), tài khoản cục bộ (mật khẩu băm bằng scrypt) |
| Chạy | `python src/lanchat.py --name Nam` | `python src/gui_app.py --data data/nam` |
| Python | 3.10+ | **3.11** (theo `CONTRACT_V2.md`) |

### 2.2. Những gì V2 đã làm tốt (đã đọc code, không phải lo thêm)

| Phòng thủ | Ở đâu | Bảo vệ khỏi |
|---|---|---|
| `MAX_WORKERS = 64` | `chat._accept_loop` | Tạo thread không giới hạn khi bị nhiều kết nối |
| `HEADER_TIMEOUT = 10` s | `chat._worker` | Kết nối mở rồi im lặng mãi |
| Hộp thoại hỏi trước khi nhận file | `filetransfer.handle_incoming_file` (`file_offer`, `ACCEPT_TIMEOUT = 30` s) | File tự lưu vào máy |
| Chỉ nhận file từ ID đang có trong `state.peers` và đúng IP | `filetransfer._peer_ip_ok` | Người lạ gửi file (nhưng xem lỗ hổng 3) |
| Giới hạn 2 GiB, kiểm tra ổ đĩa còn trống | `state.MAX_FILE_SIZE`, `shutil.disk_usage` | Làm đầy ổ đĩa |
| Tên file chặn `/ \ : * ? " < > \|`, ký tự điều khiển, tên thiết bị Windows | `filetransfer.safe_filename` | Ghi ra ngoài thư mục tải, luồng ẩn NTFS |
| Timeout 30 s khi nhận file | `handle_incoming_file` | Bên gửi treo làm thread kẹt mãi |
| Ghi file tạm `recv-<transfer_id>.part`, mở bằng chế độ `"x"` | `handle_incoming_file` | Hai file cùng tên đè lên nhau |
| `Qt.PlainText` cho mọi chữ lấy từ mạng | `gui_main`, `gui_call`, `gui_transfer`... | Chèn HTML vào tin nhắn hoặc tên người khác (đã `grep` xác nhận) |
| `FILE_RESULT2`: bên nhận báo kết quả sau khi lưu xong | `filetransfer` | Bên gửi chỉ báo "hoàn tất" khi chắc chắn |
| Bên gửi kiểm tra ID trả lời trong `HI2` khớp ID mong đợi | `chat.open_chat` | Nối nhầm máy (nhưng xem lỗ hổng 4) |
| Mật khẩu tài khoản cục bộ băm bằng scrypt, có salt | `auth.py` | Lộ mật khẩu nếu mất file DB |

### 2.3. Vẫn thiếu hai thứ nền tảng

- **Xác thực danh tính.** `user_id` là UUID nhưng nó được **phát công khai** trong mỗi gói `HELLO2`. Ai nghe cũng biết, nên không phải bí mật, và không dùng để chứng minh "tôi là Quan" được.
- **Mã hóa.** Tin nhắn, file và âm thanh đi dạng chữ thường.

---

## 3. Các lỗ hổng còn lại

Tôi đã chạy một script kiểm thử cục bộ vào các module V2 thật (trên bản xuất tạm của `c-opnened`, không gửi gói ra mạng thật, không ghi vào repo). **Cả 7 ca đều lộ lỗ hổng [Đã chạy thật].**

### 3.1. Lỗ hổng 1: `HELLO2` không xác thực, ghi đè được thông tin peer đang online

**Hiện tượng.** Gói `HELLO2` chỉ được kiểm tra **định dạng** (đủ 6 trường, port hợp lệ, status hợp lệ...). Không có gì chứng minh người gửi đúng là chủ của `user_id` đó. Khi nhận gói mang ID đã có, hàm `discovery.handle_packet` **ghi đè** tên, cổng, trạng thái, caps bằng giá trị trong gói.

**Ví dụ [Đã chạy thật].**

1. Quan online, gửi: `HELLO2|3f2b…|Quan|6000|online|chat,file|`. Máy Nam ghi: `Quan, 192.168.1.50:6000`.
2. Mallory gửi từ máy mình: `HELLO2|3f2b…|Giám đốc|9999|away|chat,file,voice|` (ID giống hệt, vì ai nghe được cũng biết).
3. Máy Nam giờ ghi: tên `Giám đốc`, cổng `9999`, trạng thái `away`, caps có thêm `voice`. **IP vẫn là `192.168.1.50`** vì hàm `_choose_ip` ưu tiên IP quen.

**Hậu quả:**

- Danh sách bạn bè hiện **"Giám đốc"** thay vì Quan (đánh lừa thị giác).
- Nam bấm chat với Quan thì app nối tới `192.168.1.50:9999`, cổng sai, nên **hỏng kết nối**: Mallory chặn được liên lạc mà không cần đụng tới máy Quan.
- [Suy ra từ code] Nếu Mallory ở cùng dải mạng với Nam, `_choose_ip` ưu tiên IP cùng dải, nên **cả IP lẫn cổng** có thể bị chiếm. Tôi chưa tái hiện (IP giả của tôi không cùng dải với máy thật).

### 3.2. Lỗ hổng 2: không giới hạn số peer và tốc độ

**Hiện tượng.** Mỗi `user_id` mới trong `HELLO2` tạo một peer mới trong `state.peers` và phát một sự kiện `peer_online` lên GUI. Không có trần số lượng hay tốc độ.

**Ví dụ [Đã chạy thật].** Gửi 2000 gói `HELLO2` mang 2000 ID ngẫu nhiên (`Bot0`, `Bot1`...). Kết quả: **2000 peer được thêm, 2000 sự kiện đẩy lên GUI**, xử lý hết 0,02 giây. Danh sách bạn bè của Nam đầy rác, và GUI phải xử lý 2000 sự kiện cùng lúc. [Chưa chắc] GUI có đơ không: chưa thử.

### 3.3. Lỗ hổng 3: giả danh người đang OFFLINE để hiện hộp thoại nhận file

**Hiện tượng.** V2 chỉ nhận file từ ID có trong `state.peers` và đúng IP (`_peer_ip_ok`). Nhưng `state.peers` do `HELLO2` điền, mà `HELLO2` không xác thực. Mallory **tạo ra** peer mang ID của một người quen đang offline, từ IP của chính Mallory. Khi đó Mallory vượt qua kiểm tra IP.

**Ví dụ [Đã chạy thật].**

1. Cô Lan (phòng Kế toán) đang tắt máy. Nam có ID của cô trong danh bạ.
2. Mallory gửi `HELLO2|<ID cô Lan>|Cô Lan (phòng Kế toán)|7000|online|chat,file|` từ `192.168.1.77`.
3. Mallory mở kết nối `FILE2|<ID cô Lan>|<transfer>|luong_thang_11.exe|1000|`.
4. **Hộp thoại "nhận file" hiện lên màn hình Nam**, ghi tên **"Cô Lan (phòng Kế toán)"** và tên file `luong_thang_11.exe`.

Nam vẫn phải bấm Nhận, nên chưa tự mất file nào. Nhưng đây là **kỹ nghệ xã hội** (lừa người dùng) rất thuyết phục: hộp thoại trông hoàn toàn thật. Với file `.exe`, nếu Nam bấm Nhận rồi mở, máy bị nhiễm.

### 3.4. Lỗ hổng 4: `HI2` giả danh đè lên kết nối chat thật

**Hiện tượng.** Hàm `chat._register` có quy tắc "cùng bên mở lại thì kết nối mới thay kết nối cũ". Nó so sánh **ID** của người mở, mà ID thì ai cũng khai báo được. Không có gì chứng minh kết nối mới là của Quan.

**Ví dụ [Đã chạy thật].**

1. Quan đang chat với Nam: máy Nam có `state.chats[Quan] = kết_nối_thật`.
2. Mallory mở kết nối TCP tới cổng chat của Nam và gửi `HI2|3f2b…|Quan|`.
3. Máy Nam đáp `HI2` rồi `_register` thấy "cùng người mở" nên **thay kết nối thật bằng kết nối của Mallory** và **ngắt kết nối thật của Quan**.

Quan thấy cuộc chat bị đứt. Nam vẫn thấy "Quan" đang kết nối, nhưng bên kia thực ra là Mallory.

**Điều kiện thắng của Mallory** (tôi thử trường hợp cả hai kết nối do Quan mở tới Nam, tức cùng `opener`):

- Nếu kết nối thật do **Quan** mở tới Nam: Mallory luôn thay được.
- Nếu kết nối thật do **Nam** mở tới Quan: quy tắc "giữ kết nối do bên có ID nhỏ hơn mở" quyết định, nên Mallory thắng khi ID của Quan nhỏ hơn ID của Nam (so chuỗi), tức khoảng một nửa số trường hợp. [Suy ra từ code]

### 3.5. Lỗ hổng 5: tin nhắn giả được lưu và xác nhận như tin thật

**Hiện tượng.** Sau khi chiếm kết nối (lỗ hổng 4), Mallory gửi `MSG2`. Máy Nam coi đó là tin từ Quan: lưu vào lịch sử chat với Quan và trả `ACK2` (xác nhận đã nhận).

**Ví dụ [Đã chạy thật].** Mallory gửi `MSG2|<id>|…|Mình đổi số tài khoản rồi, chuyển tiền vào 0123456789 nhé`. Kết quả: tin được lưu vào `lanlink.db` trong cuộc trò chuyện **với Quan**, hiện trong GUI ở khung chat của Quan, và Mallory nhận lại `ACK2`. Về sau mở lịch sử ra, **không có cách nào phân biệt** tin này với tin thật của Quan.

### 3.6. Lỗ hổng 6: kết nối im lặng chiếm hết suất worker (từ chối dịch vụ, DoS)

**Hiện tượng.** `chat._accept_loop` giới hạn 64 kết nối đang xử lý (`MAX_WORKERS`). Mỗi kết nối mới chiếm một suất ngay lúc accept, kể cả khi nó chưa gửi gì. Suất chỉ trả về sau khi `_worker` xong, tối đa `HEADER_TIMEOUT = 10` giây với kết nối im lặng.

**Ví dụ [Đã chạy thật].** Mallory mở **70 kết nối TCP tới cổng chat của Nam, không gửi byte nào**. Kết quả:

- 64 kết nối đầu chiếm hết suất; các kết nối còn lại bị đóng ngay.
- Quan thử chat với Nam: **bị từ chối** (`ConnectionError`).
- Mallory đóng hết kết nối thì app tự phục hồi (kết nối lại được).
- Mallory chỉ cần **lặp lại mỗi 10 giây** là Nam không nhận được kết nối nào mới.

**Không cần khóa** để làm điều này, và **mã hóa không chữa được** (xem mục 8.2).

### 3.7. Lỗ hổng 7: âm thanh UDP không mã hóa, không xác thực

**Hiện tượng.** Gói âm thanh (`voice.py`, `protocol.encode_media`) là: header 30 byte (`LL`, phiên bản, loại, `call_id`, `seq`, `timestamp`, độ dài) + 640 byte PCM. Không có mã xác thực, không mã hóa.

**Ví dụ [Đã chạy thật].** Gói media dài 670 byte, và 640 byte PCM **nằm nguyên văn** trong gói. Ai bắt được gói bằng Wireshark ghép các gói lại là nghe được cuộc gọi.

### 3.8. Chuỗi tấn công đáng chú ý (suy ra từ code, **chưa chạy**)

Ghép lỗ hổng 4 và 7:

1. Mallory chiếm kết nối chat như lỗ hổng 4.
2. Mallory gửi `CALL_OFFER2` mạo danh Quan. Nam thấy "Quan gọi".
3. Nam bấm nghe. `voice.on_frame` gán `c["remote"] = (conn.ip, port)`, mà `conn.ip` là **IP của kẻ giữ kết nối chat, tức Mallory**.
4. **Âm thanh Nam nói gửi thẳng về máy Mallory.** Nam nghĩ mình đang nói với Quan.

Đây là lỗ hổng thực chất nghiêm trọng nhất của V2, và nó là tổ hợp của các lỗ hổng ở trên.

### 3.9. Các giới hạn của lần kiểm thử

- Mọi kết nối trong ca 4, 5, 6 đều từ `127.0.0.1`. Kết quả chứng minh **logic code**, không chứng minh gói từ máy khác trên mạng thật.
- Chưa thử: gửi gói âm thanh giả (phải giả IP nguồn UDP), hiệu năng GUI với 2000 peer, và `_choose_ip` chọn IP kẻ gian khi cùng dải mạng.
- Script kiểm thử nằm ngoài repo (thư mục tạm). Ở pha 8 của kế hoạch, nó sẽ được chuyển thành test trong repo để chạy lại được.

---

## 4. Tổng hợp: lỗ hổng nào do cơ chế nào giải quyết

| # | Lỗ hổng | Cơ chế khắc phục | Mục | Còn lại sau khi sửa |
|---|---|---|---|---|
| 1 | `HELLO2` ghi đè peer | Ký HMAC + giờ | 6 | Người trong nhóm vẫn làm được; phát lại trong 30 giây |
| 2 | Ngập danh sách peer | Ký HMAC (người ngoài bị bỏ ngay, trước khi xử lý) | 6 | Người trong nhóm vẫn ngập được |
| 3 | Giả danh người offline để gửi file | TLS-PSK (người ngoài không mở được kết nối `FILE2`), cộng ký `HELLO2` | 6, 7 | Người trong nhóm vẫn giả được |
| 4 | `HI2` đè kết nối thật | TLS-PSK | 7 | Người trong nhóm vẫn giả được |
| 5 | Tin giả lưu như tin thật | TLS-PSK | 7 | Người trong nhóm vẫn giả được |
| 6 | Kết nối im lặng chiếm suất | **Không phải mã hóa.** Giới hạn theo IP, rút ngắn thời gian chờ chưa xác thực | 8.2 | Giảm, không xóa hẳn |
| 7 | Nghe lén âm thanh | Bảo vệ từng gói âm thanh (HMAC hoặc AEAD) | 8.1 | Tùy lựa chọn |

Điểm quan trọng: **lỗ hổng 6 không nằm trong thiết kế TLS-PSK**. Thậm chí bắt tay TLS diễn ra trong thread worker, nên mỗi kết nối chưa xác thực vẫn giữ một suất lúc bắt tay. Việc này cần xử lý riêng.

---

## 5. Nền tảng: khóa chung của nhóm

### 5.1. Ý tưởng

Cả nhóm dùng **chung một khóa ngẫu nhiên 32 byte**. Người có khóa: chứng minh được mình thuộc nhóm. Người không có: không qua được bất cứ lớp bảo vệ nào ở mục 6, 7, 8.

### 5.2. Khóa nằm ở đâu

| Thứ tự tìm | Nguồn | Ví dụ |
|---|---|---|
| 1 | Biến môi trường `LANLINK_KEY` (64 ký tự hex) | `$env:LANLINK_KEY="a3f9…"` |
| 2 | File `data/lanlink.key` | Nội dung: một dòng 64 ký tự hex |

**Vì sao `data/`:** thư mục `data/` **đã nằm sẵn trong `.gitignore`** của V2. Khóa không bao giờ bị commit nhầm. (Bản CLI phải thêm dòng riêng cho `lanchat.key`, và đã từng quên.)

**Lưu ý:** mỗi instance chạy với `--data` riêng (`data/nam`, `data/quan`...), nhưng khóa phải là **một** file dùng chung, nên đặt ở thư mục gốc `data/`, **không** đặt trong `data/nam/`.

### 5.3. Vòng đời của khóa (có ví dụ)

**Một lần, ở nhà:**

```
máy của Nam>  python src/gui_app.py --gen-key
              [*] Đã tạo data/lanlink.key. Chép file này sang thư mục data/ trên mọi máy trong nhóm.
```

File chứa ví dụ (64 ký tự hex, tức 32 byte):
```
a3f91c07d54e2b8f6a10c93e7b5d4f2188c0a6e93d7f1b4520ae8c63f9d17b04
```

Quan, Huy, Hoàng chép file này (USB, nhắn riêng) vào `data/lanlink.key` trên máy mình.

**Mỗi lần dùng:** bật app như bình thường, **không hỏi gì**.

**Lúc demo với giảng viên:** nếu dùng máy đã chép ở nhà thì không làm lại gì. Chỉ phải chép lại khi:

| Trường hợp | Lý do |
|---|---|
| Demo trên máy lạ (máy phòng lab, máy giảng viên) | Chưa có file khóa |
| `git clone` repo mới | `data/` bị `.gitignore` chặn nên file khóa không theo Git |
| Ai đó chạy `--gen-key` lại | Tạo khóa mới, các máy còn lại giữ khóa cũ nên không thấy nhau |

**Khi nghi lộ khóa:** xóa `data/lanlink.key`, chạy `--gen-key`, chép khóa mới cho cả nhóm.

### 5.4. Khi thiếu khóa

App **dừng** và hiện hộp thoại (thay cho dòng chữ ở terminal của bản CLI):

```
┌─ LANLink ──────────────────────────────────────────┐
│ Chưa có khóa nhóm.                                  │
│                                                     │
│ Một máy chạy:  python src/gui_app.py --gen-key     │
│ rồi chép data/lanlink.key sang mọi máy trong nhóm. │
│                                         [ Đóng ]    │
└─────────────────────────────────────────────────────┘
```

App **không tự sinh khóa mới** khi thiếu: nếu mỗi máy tự sinh, mỗi máy một khóa khác nhau sẽ không thấy nhau mà không có thông báo lỗi nào.

### 5.5. Chế độ `--insecure`

`python src/gui_app.py --insecure` chạy **không mã hóa**, in cảnh báo rõ. Chỉ dùng để chụp Wireshark khung `MSG2`/`FILE2` dạng chữ cho báo cáo. Quy tắc:

- **Phải bật tay ở cả hai máy.** Hai máy khác chế độ không thấy nhau (định dạng `HELLO2` khác nhau).
- **Không bao giờ tự lùi** về không mã hóa khi bắt tay lỗi hay thiếu khóa. Tự lùi nghĩa là kẻ gian chỉ cần phá bắt tay là ép được hai bên nói chuyện chữ thường.

---

## 6. Khắc phục UDP: ký gói `HELLO2`

### 6.1. Định dạng mới

**Trước:**
```
HELLO2|3f2b8c1e-5a4d-4f0e-9b7a-1c2d3e4f5a6b|Quan|6000|online|chat,file,monitor,voice|
```
**Sau (thêm hai trường cuối: giờ gửi và mã xác thực):**
```
HELLO2|3f2b8c1e-5a4d-4f0e-9b7a-1c2d3e4f5a6b|Quan|6000|online|chat,file,monitor,voice|1795897200|9f2c…(64 ký tự hex)|
```

- `1795897200`: giờ gửi (giây tính từ 1/1/1970, giờ UTC).
- `mac`: **HMAC-SHA256** của toàn bộ phần đứng trước nó (tính cả dấu `|` cuối cùng của `1795897200|`), dùng khóa nhóm.

**HMAC** là một mã được tính từ nội dung và một khóa bí mật. Không có khóa thì không tính ra mã đúng; nội dung đổi dù một chữ thì mã sai. Nó cho **người nhận biết** gói do người có khóa tạo ra và không bị sửa.

### 6.2. Quy trình gửi và nhận

**Gửi** (`discovery.send_hello`): `protocol.encode_hello(...)` như cũ → thêm `|<ts>|<mac>|` → gửi.

**Nhận** (`discovery.handle_packet`), thứ tự quan trọng:

1. Tách hai trường cuối (`ts`, `mac`) ra khỏi gói.
2. Tính lại HMAC trên phần còn lại, so bằng `hmac.compare_digest`. **Sai thì bỏ ngay, không làm gì thêm, không báo.**
3. Kiểm tra giờ: `|giờ máy mình − ts| ≤ 30 giây`. Quá thì bỏ.
4. Chỉ **sau đó** mới gọi `protocol.parse_hello` như cũ (kiểm tra định dạng ID, tên, cổng...).

Kiểm tra chữ ký **trước** khi xử lý là điểm mấu chốt: gói giả bị loại ở bước 2 nên không tạo peer, không tạo sự kiện, không tốn tài nguyên (giải quyết lỗ hổng 2).

### 6.3. Ví dụ: năm gói, năm kết quả

Giả sử máy Nam có giờ 1795897215 và nhóm dùng khóa `K`.

| # | Gói | Kết quả | Vì sao |
|---|---|---|---|
| 1 | Quan gửi, ký bằng `K`, `ts=1795897210` | **Chấp nhận** | Chữ ký đúng, lệch 5 giây |
| 2 | Mallory gửi `HELLO2\|3f2b…\|Giám đốc\|9999\|…` **không có** `ts` và `mac` | Bỏ | Thiếu trường, chữ ký không có |
| 3 | Mallory sao chép gói 1 và đổi cổng 6000 thành 9999 | Bỏ | Nội dung đổi nên HMAC sai |
| 4 | Mallory ký bằng khóa khác `K'` | Bỏ | Không có `K`, HMAC sai |
| 5 | Mallory **phát lại nguyên văn** gói 1 sau 40 giây | Bỏ | `ts` cũ hơn 30 giây |

Vậy lỗ hổng 1, 2 bị chặn trước người ngoài.

### 6.4. Giới hạn của lớp UDP (nói thẳng)

- **Phát lại trong 30 giây vẫn lọt.** Mallory bắt gói 1 rồi phát lại ngay lập tức từ máy mình. Máy Nam chấp nhận (vì giờ còn hợp lệ). Hậu quả: IP của Quan trong danh sách có thể tạm thời trỏ nhầm tới Mallory (nếu `_choose_ip` chọn nó). **Nhưng** khi Nam chat với Quan, kết nối tới Mallory phải qua bắt tay TLS (mục 7) mà Mallory không có khóa, nên **bắt tay thất bại**. Hậu quả chỉ là "không kết nối được tạm thời", không bị nghe lén hay mạo danh.
- **Lệch giờ giữa các máy** phải nhỏ hơn 30 giây. Nếu máy Quan chạy nhanh 2 phút so với máy Nam, gói của Quan bị bỏ **im lặng** (quy ước CONTRACT_V2 §3: gói sai bỏ im lặng), hai máy không thấy nhau. Cách sửa: Windows → Settings → Time & language → Date & time → **Sync now**. [Chưa chắc] Độ lệch thực tế giữa máy của nhóm, chưa đo.
- Người trong nhóm (có khóa) vẫn làm được lỗ hổng 1, 2.

### 6.4b. Kích thước gói

Gói `HELLO2` tối đa hiện nay (tên 32 ký tự UTF-8 tối đa 128 byte) khoảng 250 byte. Thêm giờ (10 ký tự) và HMAC (64 ký tự) vẫn khoảng 330 byte, nằm trong `MAX_DATAGRAM = 1200`. **[Suy ra từ code]**, sẽ kiểm tra khi cài.

---

## 7. Khắc phục TCP: TLS-PSK cho chat và file

### 7.1. TLS-PSK là gì

- **TLS** là giao thức mã hóa nằm trên TCP (cùng họ với `https://`).
- **PSK** (pre-shared key, khóa chia sẻ trước) nghĩa là hai bên **đã biết sẵn cùng một khóa** trước khi bắt đầu. Khác `https://` thông thường, **không cần chứng chỉ**.

Module `ssl` của thư viện chuẩn Python hỗ trợ qua `set_psk_client_callback` và `set_psk_server_callback`. Tôi đã chạy thử cơ chế này trên loopback với bản CLI, và nó chạy trên máy này (Python 3.15.2) [Đã chạy thật].

### 7.2. Điều kiện chặn: phiên bản Python

`CONTRACT_V2` ghi **Python 3.11**. **[Chưa chắc]** Python 3.11 có hai hàm `set_psk_*_callback` hay không: tôi nhớ chúng được thêm ở bản mới hơn nhưng chưa kiểm chứng. Cách kiểm tra, mỗi người trong nhóm chạy một lệnh:

```
python -c "import ssl,sys; print(sys.version.split()[0], hasattr(ssl.SSLContext,'set_psk_server_callback'))"
```

Ví dụ kết quả máy tác giả: `3.15.2 True`. Nếu một máy in `False`, TLS-PSK không dùng được trên máy đó. Phương án dự phòng:

| Phương án | Ý chính | Chi phí |
|---|---|---|
| Nâng Python của cả nhóm | Dùng bản có PSK | Đơn giản nhất; cần mọi người đổi |
| Kênh mã hóa tự dựng bằng `cryptography` | Tự bắt tay, mã hóa từng khung bằng ChaCha20-Poly1305 | Thêm thư viện; viết nhiều code hơn TLS |
| Chỉ ký HMAC, không mã hóa | Chặn giả danh nhưng không chống nghe lén | Yếu hơn; vẫn đủ để chặn lỗ hổng 3, 4, 5 nếu ký cả kết nối |

### 7.3. Cách hoạt động khi mở kết nối (có ví dụ)

Nam bấm chat với Quan. App gọi `chat.open_chat(Quan)`:

```
Nam (người gọi)                                    Quan (người nhận)
   │ 1. TCP: SYN, SYN-ACK, ACK    ───────────────►  │   (bắt tay TCP thông thường)
   │ 2. TLS ClientHello                              │
   │    + "identity = lanlink"                       │
   │    + binder = HMAC(khóa, nội dung bắt tay)      │
   │ ──────────────────────────────────────────────► │
   │                          3. Quan tính lại binder bằng khóa của mình
   │                             khác nhau → hủy kết nối (BINDER_DOES_NOT_VERIFY)
   │                             giống nhau → tiếp tục
   │ ◄────────────────────────────────────────────── │  4. ServerHello
   │ 5. Hai bên dẫn xuất KHÓA PHIÊN từ khóa chung + số ngẫu nhiên của kết nối này
   │ ═══════════ từ đây mọi byte được mã hóa ═══════════
   │ 6. HI2|<id Nam>|Nam|           (đã mã hóa)
   │ ◄── HI2|<id Quan>|Quan|        (đã mã hóa)
   │ 7. MSG2|… , ACK2|… , PING2|…   (đã mã hóa)
```

**Binder** là một mã HMAC tính từ khóa chung và nội dung bắt tay. Người không có khóa không tính ra binder đúng, nên **không qua được bước 3**: đó là bước "chứng minh danh tính".

**Mã hóa dữ liệu** dùng thuật toán **AEAD** (mã hóa kèm thẻ xác thực): ngoài việc giấu nội dung, mỗi khối dữ liệu có thẻ kiểm tra. Sửa dù một bit giữa đường thì bên nhận phát hiện và hủy kết nối. Nhờ đó kẻ gian không chen được dữ liệu vào luồng đang chạy.

### 7.4. Bằng chứng từ bản thử [Đã chạy thật]

Bản thử chạy trên loopback giữa hai socket, có proxy ghi lại mọi byte trên "dây" (tại bản CLI, Python 3.15.2, OpenSSL 3.5.9). Chưa thử trên code V2, nhưng cơ chế giống hệt:

| Ca | Kết quả |
|---|---|
| Hai bên cùng khóa | Bắt tay thành công, **TLS 1.3**, mã hóa `TLS_CHACHA20_POLY1305_SHA256`. Server nhận đúng nội dung. Proxy **không** thấy chữ `HI\|Nam` hay nội dung tin dạng chữ thường |
| Một bên dùng sai khóa | Bắt tay thất bại: `BINDER_DOES_NOT_VERIFY` ở bên nhận, `TLSV1_ALERT_DECRYPT_ERROR` ở bên gọi |

### 7.5. Kịch bản lỗ hổng 4 sau khi có TLS-PSK

Mallory mở kết nối tới cổng chat của Nam và gửi `HI2|3f2b…|Quan|`:

1. Máy Nam đang chờ ClientHello của TLS (vì `_worker` bọc TLS trước khi đọc `HI2`).
2. Dữ liệu Mallory gửi (`HI2|…` dạng chữ thường) **không phải ClientHello hợp lệ**. Bắt tay thất bại, `ssl.SSLError` (là lớp con của `OSError`, nên khối `except (OSError, ProtocolError)` có sẵn trong `_worker` bắt được), kết nối bị đóng.
3. **Dòng `HI2` của Mallory không bao giờ tới `chat._register`.** Kết nối thật của Quan không bị đụng tới.

Nếu Mallory có bắt tay TLS đúng định dạng nhưng sai khóa: thất bại ở bước 3 của sơ đồ.

Vậy lỗ hổng 3, 4, 5 bị chặn trước người ngoài. Mallory không có cách nào "nói chuyện" với tầng `HI2` hay `FILE2`.

### 7.6. Các quy tắc thiết kế không được phá

1. **Không bao giờ tự lùi về không mã hóa** (mục 5.5).
2. **Bắt tay TLS phía nhận nằm trong `chat._worker`, không nằm trong `_accept_loop`.** Làm trong vòng `accept` thì một kết nối im lặng chặn mọi người (CONTRACT_V2 §4 yêu cầu acceptor không đọc dữ liệu).
3. **Giữ `num_tickets = 0`** khi tạo ngữ cảnh TLS phía server. Ở bản CLI, nếu thiếu dòng này, trên Windows bên nhận **thỉnh thoảng mất phần cuối dữ liệu** (đo được 25/30 lần hỏng khi có "session ticket", 30/30 lần đạt khi tắt) [Đã chạy thật]. V2 có `FILE_RESULT2` nên bên gửi file luôn đọc xong trước khi đóng, giảm nguy cơ này. Vẫn giữ dòng này vì rẻ và an toàn.
4. Mọi đường TCP mới **phải** đi qua `secure.wrap_client` / `secure.wrap_server`.

### 7.7. Những gì TLS-PSK không làm

- Người trong nhóm (có khóa) vẫn **giả danh người khác trong nhóm** được. Vì mọi người dùng chung một khóa, `identity = lanlink` giống nhau, nên **TLS chứng minh "người này thuộc nhóm", không chứng minh "người này là Quan"**.
- Mallory (không có khóa) vẫn **thấy** được: ai nối với ai, kích thước và thời điểm các gói, cổng, và chữ `lanlink` trong lời chào TLS. Không thấy nội dung.
- **[Chưa chắc]** Có **forward secrecy** hay không (nếu khóa lộ về sau, gói đã ghi từ trước có bị giải mã lại không). Chưa kiểm tra OpenSSL dùng chế độ nào.

---

## 8. Khắc phục các phần còn lại: gọi thoại và quá tải

### 8.1. Bảo vệ âm thanh (lỗ hổng 7)

**Vì sao TLS cho TCP chưa đủ.** Báo hiệu cuộc gọi (`CALL_OFFER2`, `CALL_ACCEPT2`...) đi trên kết nối chat, nên được TLS bảo vệ. Nhưng **âm thanh đi qua UDP riêng**, không qua kết nối chat, nên vẫn là chữ thường. Cần bảo vệ riêng.

**Ý tưởng: khóa theo cuộc gọi.** Khi gọi, hai bên trao đổi hai số ngẫu nhiên (nonce) qua kênh báo hiệu đã mã hóa, rồi dẫn xuất khóa riêng cho cuộc gọi đó:

```
Nam → Quan   CALL_OFFER2|<call_id>|<udp_port Nam>|<format>|<nonce_A>|
Quan → Nam   CALL_ACCEPT2|<call_id>|<udp_port Quan>|<format>|<nonce_B>|
khóa_cuộc_gọi = HMAC-SHA256(khóa_nhóm, "voice" + call_id + nonce_A + nonce_B)
```

(Hai trường `nonce` là thêm mới vào protocol V2, nên cần sửa `CONTRACT_V2` §4.4 và `protocol.encode_call_offer/accept`.)

Mỗi cuộc gọi dùng khóa khác nhau, nên lộ một cuộc gọi không lộ cuộc gọi khác.

**Ba lựa chọn bảo vệ từng gói:**

| | A. HMAC từng gói (thư viện chuẩn) | B. Mã hóa AEAD (thêm `cryptography`) | C. Giữ nguyên |
|---|---|---|---|
| Chống nghe lén | **Không** | **Có** | Không |
| Chống chèn/sửa gói | Có | Có | Không |
| Thư viện | Chuẩn (`hmac`) | **Thêm `cryptography`** (hiện chưa cài; V2 đã có PySide6 và sounddevice) | Không |
| Kích thước gói | 670 + 16 = 686 byte | 670 + 16 = 686 byte | 670 byte |
| Độ khó | Thấp | Vừa | Không có |
| Ghi chú | Lỗ hổng "nghe lén" vẫn còn | Cần chấp nhận dependency mới; sửa `requirements.txt` | Ghi vào báo cáo là giới hạn |

**Ví dụ minh họa cho lựa chọn B** (bố cục gói):

```
Hiện tại:  [ header 30 byte ][ PCM 640 byte                  ]              = 670 byte
Sau (B):   [ header 30 byte ][ PCM mã hóa 640 byte ][ thẻ 16 byte ]          = 686 byte
```

- Header (30 byte) giữ nguyên, nhưng được đưa vào phần "dữ liệu kèm" của AEAD: sửa header cũng làm thẻ sai.
- **Nonce** (số dùng một lần của thuật toán, tuyệt đối không được lặp với cùng một khóa) = byte chiều (1 cho Nam→Quan, 2 cho Quan→Nam) + `seq` của gói. Hai chiều dùng nonce khác nhau nên không đụng nhau. `seq` quay vòng sau 2^32 gói (khoảng 2,7 năm với 50 gói/giây), không phải lo.
- 686 byte vẫn nằm trong `MAX_DATAGRAM = 1200`.

**Đề xuất ban đầu:** làm TCP và `HELLO2` trước (pha 1–4). Với âm thanh, chọn B nếu nhóm chấp nhận thêm `cryptography`, nếu không thì chọn A.

**Quyết định cuối (30/11/2026): C, bỏ qua bảo vệ âm thanh.** Gói âm thanh vẫn là chữ thường; đã ghi vào `CONTRACT_V2` §4.4 và §10. Hệ quả: lỗ hổng 7 (nghe lén cuộc gọi) **vẫn còn**. Chuỗi tấn công ở mục 3.8 thì **bị chặn ở bước 1**, vì kẻ gian không có khóa không chiếm được kết nối chat nữa.

### 8.2. Chống quá tải (lỗ hổng 6)

**Vì sao mã hóa không chữa được.** Kẻ gian không cần khóa để **mở** kết nối và **không gửi gì**. Kết nối đó đã chiếm một suất worker ngay lúc `accept()`. TLS chỉ làm việc **sau** khi suất đã bị chiếm. Thậm chí bắt tay TLS còn kéo dài thời gian giữ suất.

**Ví dụ (số liệu thật từ lần thử).** Mallory mở 70 kết nối im lặng. 64 suất bị chiếm trong tối đa 10 giây. Quan thật bị từ chối. Mallory đóng hết rồi mở lại sau 10 giây thì lặp lại.

**Đề xuất hai biện pháp (thêm hằng số vào `state.py`):**

| Biện pháp | Chi tiết | Ví dụ |
|---|---|---|
| **Giới hạn theo IP cho kết nối chưa xác thực** (`MAX_PREAUTH_PER_IP`, ví dụ 4) | Đếm số kết nối đang ở giai đoạn trước khi qua bắt tay + frame đầu, theo từng IP. Quá thì đóng ngay | Mallory mở 70 kết nối từ `192.168.1.77`: chỉ **4** được giữ, 66 bị đóng ngay. Quan (IP khác) vẫn kết nối được. 60 suất còn trống |
| **Rút ngắn thời gian chờ chưa xác thực** (`PREAUTH_TIMEOUT`, ví dụ 3 giây thay vì 10) | Gồm bắt tay TLS + frame đầu | Mỗi kết nối im lặng giữ suất **3 giây** thay vì 10 |

Cách tính: một kẻ gian từ một IP giờ chỉ chiếm tối đa 4 suất, trong tối đa 3 giây mỗi lần, thay vì 64 suất trong 10 giây.

**Giới hạn:** kẻ gian **dùng nhiều IP** (hoặc giả IP) vẫn tăng được số suất bị chiếm. Đây là bài toán khó của mọi dịch vụ mạng; thiết kế này chỉ làm tấn công rẻ **tốn kém hơn**, không xóa được. Ngoài ra, **người trong nhóm** có khóa vẫn gây quá tải được.

**Biện pháp phụ [Chưa quyết]:** chỉ nhận kết nối TCP từ IP có trong `state.peers`. Chặn máy quét ngẫu nhiên nhưng có thể chặn nhầm người dùng hợp lệ khi `HELLO2` của họ chưa kịp tới. Cần cân nhắc.

### 8.3. Hai việc nhỏ còn lại

- **Nhắc khi lâu không thấy ai.** Khi sai khóa hoặc lệch giờ, `HELLO2` bị bỏ **im lặng**. Người dùng chỉ thấy danh sách bạn bè trống, không biết vì sao. Thêm: sau 15 giây chưa thấy peer nào thì `events.error("security", "Chưa thấy ai: kiểm tra data/lanlink.key trùng nhau trên các máy, giờ hệ thống và tường lửa")`. GUI đã có chỗ hiển thị `service_error` (`gui_main`, dòng xử lý `service_error`).
- **Giới hạn số peer** (lỗ hổng 2) đối với **người trong nhóm**: đặt trần `MAX_PEERS` (ví dụ 256), quá thì bỏ gói mới. [Chưa quyết]

---

## 9. Điểm gắn code trong V2

### 9.1. File mới: `src/secure.py`

Chép từ `c-security` bằng một lệnh (vì là file mới, không xung đột):

```
git checkout origin/c-security -- src/secure.py src/test_secure.py
```

Rồi điều chỉnh cho V2:

| Hàm | Mô tả | Thay đổi so với bản CLI |
|---|---|---|
| `gen_key(path)` | Tạo file khóa; đã có thì `FileExistsError` | Đường dẫn mặc định `data/lanlink.key` |
| `load_key(path)` | Đọc `LANLINK_KEY` hoặc file; thiếu → `None`; sai định dạng → `ValueError` | Đổi tên biến môi trường |
| `enable(key)` | Bật bảo mật; Python thiếu PSK → `RuntimeError` | Giữ `num_tickets = 0` |
| `wrap_server(sock)`, `wrap_client(sock)` | Bắt tay TLS trên socket có sẵn | Giữ nguyên |
| `tag(sock)` | `" [TLSv1.3]"` hoặc `""` | Dùng cho GUI (mục 9.4) |
| `sign_hello(data: bytes)` / `verify_hello(data: bytes)` | Ký / kiểm tra | **Viết lại**: V2 dùng bytes, và `HELLO2` kết thúc bằng `\|` ở mọi trường nên phải thêm `ts\|mac\|` chứ không dùng `rpartition` như bản CLI |
| `derive_call_key(call_id, nonce_a, nonce_b)` | Khóa cuộc gọi | **Mới** (pha 6) |

Chưa gọi `enable()` thì mọi hàm để dữ liệu đi nguyên. Nhờ vậy các test hiện có (dùng socket thường) chạy không phải sửa.

### 9.2. TCP: ba chỗ

| File | Hàm | Việc làm | Vị trí hiện tại |
|---|---|---|---|
| `chat.py` | `_worker` | Ngay sau `sock.settimeout(state.HEADER_TIMEOUT)` thêm `sock = secure.wrap_server(sock)` | dòng ~160 |
| `chat.py` | `open_chat` | Ngay sau `socket.create_connection(...)` thêm `sock = secure.wrap_client(sock)` | dòng ~261 |
| `filetransfer.py` | `_send_worker` | `sock = secure.wrap_client(socket.create_connection(...))` | dòng ~167 |

Phía **nhận file không phải sửa**: kết nối `FILE2` đi qua `chat._worker`, đã được bọc TLS ở chỗ đầu tiên.

**Lưu ý khi lỗi bắt tay** (đã kiểm chứng ở bản CLI):

- Nếu `wrap_server`/`wrap_client` ném lỗi, biến `sock` vẫn trỏ tới socket thô, nên các `_close(sock)` có sẵn dọn được.
- `ssl.SSLError` là lớp con của `OSError`, nên các `except (OSError, protocol.ProtocolError)` có sẵn tự bắt lỗi bắt tay. Không cần viết thêm xử lý.

**Cần test riêng ở V2** (xem mục 13): `filetransfer.cancel()` và `chat._close()` gọi `shutdown()` từ thread khác lên socket TLS.

### 9.3. UDP: hai chỗ

| File | Hàm | Việc làm |
|---|---|---|
| `discovery.py` | `send_hello` | `msg = secure.sign_hello(protocol.encode_hello(...))` (dòng ~75) |
| `discovery.py` | `handle_packet` | Đầu hàm: `data = secure.verify_hello(data)`; `None` thì `return` im lặng; rồi `parse_hello` như cũ (dòng ~132) |

**Vì sao không sửa `protocol.parse_hello`:** CONTRACT_V2 §0 ghi `protocol.py` chỉ lấy hằng số từ `state`; thêm `secure` vào `protocol` phá quy tắc đó. Sửa ở `discovery` giữ nguyên `protocol`.

### 9.4. GUI (`gui_app.py`)

| Việc | Chi tiết |
|---|---|
| Thêm tham số | `--gen-key` (tạo khóa rồi thoát, **không cần Qt**), `--insecure` |
| Nạp khóa lúc khởi động | Trong `main()`, **trước** `app.show_login()`: `secure.load_key()`; thiếu thì hộp thoại mục 5.4 và `return 1` |
| Bật bảo mật | `secure.enable(key)` trong `main()` (một lần cho cả vòng đời chương trình, không theo phiên đăng nhập) |
| Nhắc sau 15 giây | Trong `start_session`: hẹn giờ 15 giây, nếu `state.peers` rỗng thì `events.error(...)` |
| Hiển thị khóa | Tùy chọn: thêm trường `secure` vào sự kiện `connection_changed` (hiện chỉ có `peer_id`, `state`, `reason`) để GUI hiện ổ khóa; đổi `CONTRACT_V2` §6 |

### 9.5. Gọi thoại (`voice.py`, `protocol.py`)

Làm ở pha 6 theo quyết định mục 8.1. Đụng: `protocol.encode_call_offer/accept` và bộ đọc tương ứng (thêm `nonce`), `voice.call`, `voice.on_frame`, `voice._sender`, `voice._receiver`, `protocol.encode_media/parse_media`.

### 9.6. Quá tải (`chat.py`, `state.py`)

`state.py`: thêm `MAX_PREAUTH_PER_IP`, `PREAUTH_TIMEOUT`. `chat._accept_loop`: đếm kết nối chưa xác thực theo IP (dùng `state.lock` hoặc khóa riêng, **không** gọi `accept`/`send`/`recv` khi giữ khóa); `chat._worker`: giảm bộ đếm khi qua bắt tay hoặc khi đóng.

### 9.7. Hằng số và tài liệu

- `state.py`: `HELLO_MAX_SKEW = 30`, `MAX_PREAUTH_PER_IP`, `PREAUTH_TIMEOUT` (và có thể `MAX_PEERS`).
- `docs/CONTRACT_V2.md` **phải sửa trước khi code** (tài liệu này tự ghi: *"Muốn đổi: sửa tài liệu này trước rồi mới sửa code"*): §0 thêm `secure.py`; §1 hằng số và yêu cầu Python; §3 `HELLO2` có chữ ký; §4 TCP trong TLS; §4.4 nonce cho `CALL_*`; §10 **bỏ "mã hóa" khỏi mục "Không làm"**.
- `requirements.txt`: thêm `cryptography` **nếu** chọn B ở mục 8.1.
- `README.md`: hướng dẫn khóa nhóm.

---

## 10. Phần không đổi và tác động lên các tính năng khác

| Tính năng | Ảnh hưởng | Ví dụ / giải thích |
|---|---|---|
| **Protocol Inspector** | Vẫn chạy, nhưng chỉ thấy tầng ứng dụng | `protocol.tap` móc ở tầng frame (trước khi mã hóa), nên Inspector vẫn hiện `MSG2`, `ACK2` dạng chữ. **Không** hiện lớp TLS. Wireshark mới thấy dữ liệu đã mã hóa. Nên ghi chú trong GUI hoặc README để khỏi hiểu nhầm là "đường truyền chưa mã hóa" |
| **Network Monitor** | Không đổi | `PING2`/`PONG2` đi trong TLS; RTT tăng thêm không đáng kể (microgiây) |
| **Gửi file** | Không đổi luồng | `FILE2`, `FILE_ACCEPT2`, `FILE_RESULT2` đi trong TLS; byte file cũng được mã hóa. Tốc độ: [Chưa chắc], chưa đo trên V2. Ở bản CLI, file 200 MB qua loopback xong trong thời hạn của test |
| **SQLite `lanlink.db`** | Không đổi | Dữ liệu **lưu trên đĩa** vẫn là chữ thường. Bảo mật lúc lưu trữ nằm ngoài phạm vi này |
| **Tài khoản cục bộ** (`auth.py`) | Không đổi | Mật khẩu đăng nhập khác hoàn toàn với khóa nhóm. Mật khẩu chỉ để vào app trên máy này, không đi qua mạng |
| **Wireshark cho báo cáo** | Phải chụp hai kiểu | Đề yêu cầu ảnh UDP broadcast và TCP three-way handshake: vẫn chụp được (bắt tay TCP vẫn thấy; `HELLO2` vẫn đọc được). Khung `MSG2`/`FILE2` dạng chữ chỉ chụp được khi chạy `--insecure` ở cả hai máy |

---

## 11. Kế hoạch theo pha

Mỗi pha làm xong thì chạy lại test của pha đó **và các bộ test cũ**, trước khi sang pha sau.

| Pha | Việc | File chính | Kiểm chứng |
|---|---|---|---|
| 0 | **Kiểm tra Python** của cả nhóm (mục 7.2); chốt quyết định mục 15; sửa `CONTRACT_V2` | docs | Mọi máy in `True` |
| 1 | Chép `secure.py` và `test_secure.py`; điều chỉnh cho V2; thêm hằng số | `secure.py`, `state.py` | `test_secure.py` |
| 2 | TCP chat và file qua TLS-PSK | `chat.py`, `filetransfer.py` | `test_chat`, `test_filetransfer`, ca đúng/sai khóa mới |
| 3 | Ký `HELLO2` | `discovery.py` | `test_discovery` + ca 5 gói ở mục 6.3 |
| 4 | `gui_app`: tham số, nạp khóa, hộp thoại, nhắc 15 giây | `gui_app.py` | `test_gui`, `test_e2e` có khóa |
| 5 | Chống quá tải | `chat.py`, `state.py` | Ca 70 kết nối im lặng |
| 6 | Bảo vệ âm thanh | `voice.py`, `protocol.py` | `test_voice` + ca nghe lén |
| 7 | Cập nhật tài liệu: README, hướng dẫn Wireshark, `CONTRACT_V2` | docs | Đọc lại |
| 8 | Chuyển 7 ca ở mục 3 thành test trong repo (đảo kết quả mong đợi) | `test_security.py` (mới) | 7/7 phải **bị chặn** |

Gợi ý: làm trên nhánh mới từ `c-opnened` (ví dụ `c-opnened-security`), mở PR từng pha nhỏ để dễ xem và ít xung đột. Đừng làm trực tiếp trên `c-opnened`.

---

## 12. Kế hoạch kiểm thử

### 12.1. Test mới theo từng lớp

| Test | Ca | Kết quả mong đợi |
|---|---|---|
| `test_secure.py` | Tạo/đọc khóa; không ghi đè; khóa hỏng; ký và kiểm tra `HELLO2` (bytes, có `\|` cuối); sai khóa; sai giờ; bắt tay đúng/sai khóa | Bản CLI đã có 14 ca tương tự; cần chuyển cho bytes và `HELLO2` |
| `test_discovery.py` | Gói đúng ký; gói không ký; gói sửa cổng; gói khóa khác; gói cũ 40 giây; ngập 2000 gói không ký | Chỉ gói đúng ký tạo peer. Ca ngập: **0 peer** được thêm |
| `test_chat.py` | `HI2` chữ thường tới server có bảo mật; `HI2` qua TLS sai khóa; `HI2` qua TLS đúng khóa | Hai ca đầu: không tạo kết nối trong `state.chats`; ca cuối: bình thường |
| `test_chat.py` | Chiếm kết nối (lỗ hổng 4 và 5) | `state.chats[Quan]` không đổi; tin giả không được lưu |
| `test_filetransfer.py` | `FILE2` mạo danh không qua TLS đúng khóa; hủy file khi đang truyền qua TLS (`cancel`) | Bị từ chối; hủy xong không có thread chết và không có file `.part` |
| `test_voice.py` | Gói media sai thẻ; gói media cũ; nghe lén (so PCM) | Gói giả bị đếm `bad` và bỏ; PCM không còn nguyên văn (nếu chọn B) |
| `test_e2e.py` | Hai tiến trình chung khóa chat, gửi file, gọi thoại; một tiến trình khác khóa | Hai tiến trình chung khóa chạy được như trước; tiến trình khác khóa không thấy ai |
| Ca quá tải | 70 kết nối im lặng từ một IP + 1 kết nối hợp lệ từ IP khác | Kết nối hợp lệ vẫn vào được |
| Ca đồng thời | Chat dồn dập + `PING2` mỗi giây + gửi file lớn + gọi thoại | Không crash, không mất tin |

### 12.2. Cách đo kết quả

- Chạy toàn bộ các bộ test sẵn có (9 bộ, hiện đều đạt trên `c-opnened`): `test_protocol`, `test_storage`, `test_chat`, `test_discovery`, `test_filetransfer`, `test_monitor`, `test_voice`, `test_e2e`, `test_gui`. **[Đã chạy thật]** Cả 9 đạt trên bản xuất của `c-opnened` ngày 29/11/2026 (Python 3.15.2, PySide6 6.12.0).
- Sau khi cài đặt: chạy lại cả 9 bộ cộng bộ mới. Cả hai lần chạy phải đạt.

---

## 13. Những gì vẫn KHÔNG được bảo vệ, rủi ro chưa kiểm chứng

### 13.1. Giới hạn của thiết kế

- **Người có khóa nhóm vẫn giả được người khác.** Cả nhóm dùng chung một khóa nên không phân biệt được từng người. Muốn phân biệt phải có khóa riêng cho mỗi người, ví dụ mỗi máy một cặp khóa, ghi nhớ "dấu vân tay" khi gặp lần đầu (như SSH). Hướng này cần thư viện ngoài và chưa thử.
- **Lộ khóa là lộ hết.** Phải tạo khóa mới và chép lại cho cả nhóm.
- **Dữ liệu đã lưu** (`lanlink.db`, file đã tải) là chữ thường trên đĩa.
- Mallory vẫn thấy **metadata** (ai nối với ai, kích thước, thời điểm).
- Gói `HELLO2` vẫn là chữ thường (thông tin hiện diện không bí mật, nhưng không giả được).
- **Phát lại** `HELLO2` trong 30 giây vẫn lọt (hậu quả tạm thời, mục 6.4).
- **Quá tải** bằng nhiều IP hoặc từ trong nhóm vẫn làm được (mục 8.2).

### 13.2. Chưa kiểm chứng

| Điều | Ghi chú |
|---|---|
| Python 3.11 có TLS-PSK không | Rất quan trọng, kiểm tra ở pha 0 |
| Đọc và ghi đồng thời trên một socket TLS | V2 có nhiều hơn bản CLI: `PING2` mỗi giây, `ACK2`, tin, `CALL_*` cùng lúc. Cần test dồn dập |
| `filetransfer.cancel()` / `chat._close()` gọi `shutdown` từ thread khác lên socket TLS | **[Chưa chắc]** Có phát sinh lỗi ngoài `OSError`/`ProtocolError` không. Nếu có, thread nhận chết im lặng. Cần test đường hủy file |
| Hiệu năng GUI khi có nhiều peer (lỗ hổng 2) | Chưa thử |
| Tốc độ gửi file lớn qua TLS trên V2 | Chưa đo |
| Forward secrecy | Chưa kiểm tra |
| Hai máy thật, đồng hồ thật, tường lửa thật | Chưa làm |
| Chuỗi tấn công nghe lén cuộc gọi (mục 3.8) | Suy ra từ code, chưa dựng thử |
| Gói âm thanh giả (cần giả IP nguồn UDP) | Chưa thử |

---

## 14. Bảng thuật ngữ và câu hỏi thường gặp

### 14.1. Thuật ngữ

| Từ | Nghĩa |
|---|---|
| **Xác thực** (authentication) | Chứng minh "tôi đúng là người tôi nói" |
| **Mã hóa** (encryption) | Biến dữ liệu thành dạng người khác không đọc được |
| **HMAC** | Mã tính từ nội dung và một khóa bí mật; dùng để biết nội dung do người có khóa tạo và không bị sửa |
| **TLS** | Giao thức mã hóa trên TCP (giống phần "s" của `https`) |
| **PSK** | Khóa hai bên đã biết sẵn trước khi bắt đầu |
| **Bắt tay** (handshake) | Các bước hai bên trao đổi ban đầu để thống nhất khóa và kiểm tra nhau |
| **Binder** | Mã HMAC trong lời chào TLS-PSK; sai thì bị từ chối |
| **AEAD** | Mã hóa kèm thẻ xác thực: giấu nội dung và phát hiện bị sửa |
| **Nonce** | Số chỉ dùng một lần; dùng lại với cùng khóa thì mất an toàn |
| **Replay** (phát lại) | Ghi lại gói hợp lệ rồi gửi lại sau |
| **DoS** | Làm dịch vụ không dùng được (chiếm hết tài nguyên) |
| **Forward secrecy** | Khóa lộ về sau không giải mã được dữ liệu đã ghi từ trước |
| **Kỹ nghệ xã hội** | Lừa người dùng (ví dụ hộp thoại giả mạo người quen) thay vì phá kỹ thuật |
| **Worker** | Thread xử lý một kết nối TCP mới (`chat._worker`) |
| **Metadata** | Thông tin "bên ngoài" nội dung: ai, khi nào, bao nhiêu byte |

### 14.2. Câu hỏi thường gặp

**Vì sao không dùng mật khẩu thay cho khóa trong file?**
Khóa ngẫu nhiên 32 byte mạnh hơn mật khẩu người nghĩ ra (không đoán dần được) và không phải gõ mỗi lần bật app. Nếu thích mật khẩu vẫn làm được bằng cách băm mật khẩu (scrypt) thành khóa, nhưng cần quyết định thêm.

**Mật khẩu đăng nhập của app và khóa nhóm khác nhau thế nào?**
Mật khẩu đăng nhập chỉ để vào tài khoản trên **máy này** (lưu băm scrypt trong `lanlink.db`), không đi qua mạng. Khóa nhóm là bí mật **chung** để các máy nhận ra nhau qua mạng. Hai thứ độc lập.

**Nếu Quan quên chép khóa thì sao?**
App của Quan hiện hộp thoại hướng dẫn và không chạy tiếp (mục 5.4).

**Nếu Quan chép nhầm khóa cũ thì sao?**
App chạy, nhưng Quan và Nam **không thấy nhau** (`HELLO2` sai chữ ký bị bỏ im lặng). Sau 15 giây có dòng nhắc kiểm tra khóa (mục 8.3).

**Lỗ hổng 1 trước đây còn nguy hiểm với IP không?**
Trong thí nghiệm chỉ đổi tên, cổng, trạng thái, caps; IP giữ nguyên vì `_choose_ip` ưu tiên IP quen. Trên LAN thật cùng dải mạng, IP cũng có thể bị đổi. Sau khi có ký `HELLO2`, người ngoài không làm được cả hai.

**Ký `HELLO2` rồi có cần TLS nữa không?**
Có. Ký `HELLO2` chặn người ngoài tiêm gói giả, nhưng không chặn kết nối TCP mạo danh (`HI2`), không bảo vệ nội dung chat và file. TLS-PSK mới làm việc đó. Hai lớp bổ sung cho nhau; lớp TCP là chỗ bảo vệ chính.

**Vì sao không mã hóa luôn gói `HELLO2`?**
Thông tin trong đó (tên, cổng, trạng thái) vốn để quảng bá cho cả mạng. Mục tiêu chỉ là **không giả được**, không cần giấu.

**Mã hóa có làm Protocol Inspector vô dụng không?**
Không. Inspector đọc ở tầng ứng dụng, trước khi mã hóa, nên vẫn thấy frame dạng chữ (mục 10).

---

## 15. Các quyết định cần chốt

| # | Quyết định | Phương án | Đề xuất |
|---|---|---|---|
| 1 | Python của nhóm có TLS-PSK không (mục 7.2) | Nâng Python / tự dựng bằng `cryptography` / chỉ ký HMAC | **Kiểm tra trước**, rồi quyết định |
| 2 | Bảo vệ âm thanh (mục 8.1) | A: HMAC; B: AEAD + `cryptography`; C: giữ nguyên | Làm TCP và `HELLO2` trước; sau đó B nếu nhóm chấp nhận dependency, nếu không thì A |
| 3 | Chỗ đặt khóa (mục 5.2) | `data/lanlink.key` + `LANLINK_KEY` / chỗ khác | `data/lanlink.key` (đã nằm trong `.gitignore`) |
| 4 | Chế độ `--insecure` (mục 5.5) | Có / không | Có, bật tay cả hai bên, để chụp Wireshark |
| 5 | Ngưỡng lệch giờ của `HELLO2` (mục 6.4) | 10 / 30 / 60 giây | 30 giây; đồng bộ giờ trước demo |
| 6 | Chống quá tải (mục 8.2) | `MAX_PREAUTH_PER_IP`, `PREAUTH_TIMEOUT`, chỉ nhận IP đã biết | 4 kết nối / IP và 3 giây; chưa chọn "chỉ nhận IP đã biết" |
| 7 | Hiển thị ổ khóa trong GUI (mục 9.4) | Có / không | Làm sau cùng, tùy thời gian |
| 8 | Nhánh làm | Nhánh mới `c-opnened-security` / thẳng trên `c-opnened` | Nhánh mới, PR từng pha nhỏ |
| 9 | Sửa `CONTRACT_V2` | Bắt buộc | Làm **đầu tiên**, trước khi viết code |
| 10 | Hỏi giảng viên | Đề ghi dùng socket API gốc của ngôn ngữ | Hỏi: có cho dùng `ssl` (và `cryptography` nếu chọn B) không |

**Thứ tự đề xuất:** (9) sửa `CONTRACT_V2` + (1) kiểm tra Python → (8) tạo nhánh → pha 1 → pha 2 → pha 3 → pha 4 → pha 5 → quyết định (2) rồi pha 6 → pha 7, 8.

---

## 16. Kết quả cài đặt (30/11/2026, nhánh `c-opnened-security`)

### 16.1. Đã làm

| File | Thay đổi |
|---|---|
| `src/secure.py` (mới) | `gen_key`, `load_key`, `enable`, `disable`, `enabled`, `wrap_server`, `wrap_client`, `sign_hello`, `verify_hello`. Khóa ở `data/lanlink.key` (gốc repo) hoặc `LANLINK_KEY`. `num_tickets = 0` |
| `src/state.py` | `HELLO_MAX_SKEW = 30`, `PREAUTH_TIMEOUT = 3`, `MAX_PREAUTH_PER_IP = 4` |
| `src/chat.py` | `_accept_loop`: đếm kết nối chưa xác thực theo IP (`_preauth_enter` / `_preauth_leave`). `_worker`: bắt tay TLS + đọc loại frame đầu trong `min(PREAUTH_TIMEOUT, HEADER_TIMEOUT)`, rồi mới trả suất "chưa xác thực". `open_chat`: bắt tay TLS ngay sau `create_connection` |
| `src/filetransfer.py` | `_send_worker`: bắt tay TLS ngay sau `create_connection`. Phía nhận không đổi (đã qua `_worker`) |
| `src/discovery.py` | `send_hello`: ký. `handle_packet`: kiểm tra chữ ký và giờ **trước** `parse_hello` |
| `src/gui_app.py` | `--gen-key`, `--insecure`; `security_problem()` nạp khóa trước màn hình đăng nhập, thiếu/sai thì hộp thoại và dừng; nhắc sau 15 giây nếu chưa thấy peer |
| `src/test_secure.py` (mới), `src/test_security.py` (mới) | Mục 16.2 |
| `src/test_e2e.py` | Hai tiến trình dùng chung khóa ngẫu nhiên qua `LANLINK_KEY`: mọi luồng chạy qua TLS và `HELLO2` có chữ ký |
| `src/test_gui.py` | Ca 18 (chạy `gui_app.py` thật) truyền `LANLINK_KEY` |
| `docs/CONTRACT_V2.md` | §0 (file, chạy, import), §1 (Python, hằng số), §3 (`HELLO2` có chữ ký), §4 (TLS, chống quá tải), §4.4 (âm thanh không bảo vệ), §7 (`secure`, `gui_app`), §9 (mốc M8), §10, §11 mới |
| `README.md` | Khóa nhóm, `--gen-key`, `--insecure`, test mới, giới hạn |

Không làm (theo quyết định hoặc chưa cần): bảo vệ âm thanh, ổ khóa trong GUI (mục 9.4), `MAX_PEERS` cho người trong nhóm (mục 8.3), "chỉ nhận IP đã biết" (mục 8.2).

### 16.2. Kiểm thử [Đã chạy thật]

Môi trường: Windows 11, Python 3.15.2, PySide6 6.12.0, OpenSSL 3.5.9.

| Bộ test | Kết quả |
|---|---|
| `test_secure.py` (16 test: khóa, ký/kiểm tra `HELLO2`, sửa gói, sai khóa, lệch giờ hai chiều, gói dài nhất vừa `MAX_DATAGRAM`, bắt tay đúng/sai khóa) | 16/16, chạy lặp 5 lần |
| `test_security.py` (mục 16.3) | OK, chạy lặp 5 lần |
| `test_protocol`, `test_storage`, `test_chat`, `test_discovery`, `test_filetransfer`, `test_monitor`, `test_voice` | Đều OK, **không phải sửa** (chạy ở chế độ chưa `enable()`) |
| `test_e2e.py` (2 tiến trình thật, chat + file + gọi thoại, **có khóa**) | OK |
| `test_gui.py` (GUI offscreen, có ca chạy `gui_app.py` thật với khóa) | OK |
| `--gen-key` từ dòng lệnh | Tạo được; lần 2 không ghi đè (mã 1); `git check-ignore` xác nhận `data/lanlink.key` bị bỏ qua; đọc lại được 32 byte. File thử đã xóa |

### 16.3. Sáu lỗ hổng giờ bị chặn (`test_security.py`)

| # | Lỗ hổng (mục 3) | Trước | Sau |
|---|---|---|---|
| 1 | `HELLO2` giả ghi đè peer | Tên, cổng, trạng thái, caps bị đổi | Gói không ký, ký sai khóa, gói bị sửa: **đều bị bỏ**; peer giữ nguyên |
| 2 | Ngập danh sách peer | 2000 gói → 2000 peer | 2000 gói (không ký / sai khóa) → **0 peer** |
| 3 | Giả người offline gửi file | Hộp thoại nhận file hiện ra | `HELLO2` không ký không tạo peer; `FILE2` không TLS bị đóng; TLS sai khóa thất bại; **không có hộp thoại nào** |
| 4 | `HI2` đè kết nối thật | Kết nối thật bị thay | `HI2` không TLS bị đóng; TLS sai khóa thất bại; kết nối thật (là `ssl.SSLSocket`) **giữ nguyên** |
| 5 | Tin giả lưu như tin thật | Được lưu và ACK | Không được lưu; tin thật vẫn đi và được ACK |
| 6 | Kết nối im lặng chiếm hết suất | 70 kết nối → người thật bị từ chối | 10 kết nối im lặng từ 1 IP → **6 bị đóng ngay**, 4 còn lại bị đóng sau `PREAUTH_TIMEOUT`; một máy khác (`127.0.0.2`) vẫn vào được ngay trong lúc đó |
| 7 | Nghe lén âm thanh | Chữ thường | **Vẫn chữ thường** (quyết định bỏ qua) |

Kiểm tra ngược: tắt bảo mật (thay `secure.enable` bằng hàm rỗng) thì `test_security.py` **hỏng**. Nó hỏng ngay ở bước chuẩn bị, vì gói `HELLO2` có chữ ký không đọc được ở chế độ không mã hóa, chứ không hỏng ở từng ca lỗ hổng. Bằng chứng "không có bảo mật thì lỗ hổng tồn tại" là lần kiểm thử ở mục 3 (7/7 ca lộ lỗ hổng).

### 16.4. Hai rủi ro ở mục 13.2 đã được kiểm chứng

| Rủi ro | Kết quả |
|---|---|
| `filetransfer.cancel()` gọi `shutdown` từ thread khác lên socket TLS đang nhận | Ca 7 của `test_security.py`: hủy file 50 MB khi đã nhận 1 MB qua TLS → trạng thái `cancelled`, **không còn file `.part`**, **không thread nào chết** (bắt bằng `threading.excepthook`) |
| Đọc và ghi đồng thời trên một socket TLS | `test_e2e.py` có khóa (chat hai chiều, `PING2` của monitor, gửi file, gọi thoại cùng lúc) đạt. Test không chứng minh được là không bao giờ lỗi, nhưng chưa thấy lỗi |

### 16.5. Vẫn chưa kiểm chứng

- **Python 3.11** (bản ghi trong `CONTRACT_V2`) có TLS-PSK không. Máy nào thiếu: app hiện "Không bật được bảo mật: bản Python này không hỗ trợ TLS-PSK" và dừng.
- Hai máy thật, đồng hồ thật, tường lửa thật.
- Hộp thoại thiếu khóa trong `gui_app` chưa được test tự động (hộp thoại chặn chờ người bấm).
- Tốc độ gửi file lớn qua TLS trên mạng thật.
- Forward secrecy.
