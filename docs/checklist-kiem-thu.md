# Checklist kiểm thử – LAN Chat & File Sharing

Người phụ trách: Nam (C). Cập nhật: 29/11/2026.

Môi trường đã chạy: Windows 11, Python 3.15.2, **một máy**, nhiều instance trên loopback (`--broadcast 127.255.255.255`).
Phần chạy trên **2 máy thật** (mục 4) chưa làm, phải làm trước buổi demo.

---

## 1. Unit test

Chạy từ gốc repo:

| Lệnh | Phạm vi | Kết quả |
|---|---|---|
| `python src/test_protocol.py` | `protocol.py`: đọc đủ byte, header sai, giới hạn | OK |
| `python src/test_chat.py` | `chat.py`: chat, unread, kết nối trùng | OK |
| `python src/test_discovery.py` | `discovery.py`: gói HELLO, timeout, loopback thật | 35/35 OK |
| `python src/test_filetransfer.py` | `filetransfer.py` | 18/18 OK |
| `python src/test_secure.py` | `secure.py`: khóa nhóm, ký/kiểm tra HELLO, chống phát lại, bắt tay TLS đúng/sai khóa | 14/14 OK (lặp 15 lần) |

Các ca của `test_filetransfer.py`:

| # | Ca | Kết quả mong đợi |
|---|---|---|
| 1 | Nhận file rỗng (`size = 0`) | Tạo file rỗng |
| 2 | Nhận file 1 MB | SHA-256 khớp file gốc |
| 3 | Tên file `../x` | Chỉ lưu `downloads/x` |
| 4 | Ba file trùng tên | `a.txt`, `a (1).txt`, `a (2).txt` |
| 5 | `size` là `12a` | `ProtocolError`, không tạo file |
| 6 | Đứt kết nối giữa chừng | `ConnectionError`, xóa file tạm |
| 7 | Gửi file rỗng | Header đúng, 0 byte nội dung |
| 8 | Gửi file 1 MB | Header đúng, SHA-256 khớp |
| 9 | `/send` file không tồn tại | Báo `[!] Không tìm thấy file`, không mở thread |
| 10 | `/send` khi chưa chat với ai | Báo `[!] Chưa chat với ai` |
| 11 | Tên file chứa `\|` | Từ chối |
| 12 | Tên file dài quá 255 byte | Từ chối |
| 13 | Hai file cùng tên nhận đồng thời | Hai file riêng, không ghi đè nhau |
| 14 | Bên gửi im lặng giữa chừng | Hết `RECV_TIMEOUT` thì hủy, xóa file tạm |
| 15 | Tên file nguy hiểm: `evil.txt:stream`, `a\nb.txt`, `CON.txt`, `..\..\x.txt`, `bad. ` | Lưu thành `evil.txt_stream`, `a_b.txt`, `_CON.txt`, `x.txt`, `bad` |
| 16 | Tên file `..` | Từ chối |
| 17 | `size` lớn hơn dung lượng đĩa còn trống | Từ chối, không tạo file |
| 18 | Tên người gửi chứa xuống dòng | Thông báo không bị tách thành dòng giả |

---

## 2. Kiểm thử tích hợp tự động (3 instance thật)

Lệnh: `python src/test_integration.py`. Script chạy 3 instance `lanchat.py` (Nam, Hoang, Huy) dùng chung một khóa nhóm ngẫu nhiên, và instance Evil dùng khóa khác, trên loopback; gõ lệnh qua bàn phím giả lập rồi đọc màn hình. Mọi kết nối TCP chạy trong TLS 1.3; các frame tự tạo (ca 14–16) gửi qua TLS bằng đúng khóa.
Kết quả ngày 29/11/2026 (nhánh `c-security`): **27/27 PASS**, chạy 2 lần.

| # | Ca | Cách thử | Kết quả thực tế |
|---|---|---|---|
| 1 | Khởi động | 3 instance, port 5101–5103 | In `[*] Listening on TCP port ...` |
| 2 | Discovery | Chờ broadcast | `[*] Hoang is online`, `[*] Huy is online` |
| 3 | `/list` | Nam gõ `/list` | Hiện đủ Hoang, Huy |
| 4 | `/chat` qua TLS | `/chat Hoang` | `[*] Connected to Hoang (127.0.0.1:5102) [TLSv1.3]` |
| 5 | Unread | Nam nhắn khi Hoang chưa mở chat | `[*] New message from Nam (1 unread)` |
| 6 | Xem tin chưa đọc | Hoang `/chat Nam` | In lại `[Nam] xin chào \| có dấu` (UTF-8 có dấu, có `\|`) |
| 7 | Chat hai chiều | Hoang trả lời | Nam nhận `[Hoang] ok nhận rồi` |
| 8 | Nhiều người | Huy nhắn Nam khi Nam đang chat Hoang | `[*] New message from Huy (1 unread)` |
| 9 | Gửi file 5 MB | `/send slides.bin` | 10 dòng tiến độ 10%…100%, SHA-256 khớp |
| 10 | Chat khi đang gửi file | Gửi file 200 MB rồi nhắn ngay | Tin chat đến **trước** khi file xong |
| 11 | File không tồn tại | `/send khong_co_file.txt` | `[!] Không tìm thấy file` |
| 12 | `/status away` | Nam đổi trạng thái | Hoang thấy ngay `[*] Nam is now away` |
| 13 | Lệnh sai | `/abc` | `[!] Lệnh không hợp lệ` + hướng dẫn |
| 14 | Gói rác | TCP: rác, `MSG\|abc\|`; UDP: HELLO thiếu trường, port 99999, status lạ, byte rác | Bỏ qua, không crash, không thêm peer giả |
| 15 | Path traversal | Frame `FILE\|Evil\|../../x_traversal.txt\|3\|abc` | Chỉ lưu `downloads/x_traversal.txt` |
| 16 | Đứt khi nhận | Khai 1 MB, gửi 100 KB rồi đóng | `[!] Nhận dut.bin thất bại`, không sót `.part` |
| 17 | Kết nối im lặng (kiểu `nc`) | Mở TCP không gửi gì | Server vẫn phục vụ người khác |
| 18 | Hai bên `/chat` cùng lúc | Hoang và Huy cùng `/chat` nhau | Còn chat hai chiều được |
| 19 | `/leave` | Hoang `/leave` | Huy thấy `[*] Hoang left the chat` |
| 20 | Tắt đột ngột khi đang gửi file | Kill tiến trình Nam lúc đang gửi 200 MB | Hoang báo `[!] ... thất bại`, không sót `.part` |
| 21 | Peer chết | Sau khi kill Nam | `[!] Lost connection to Nam`, rồi `[*] Nam went offline` |
| 22 | `/quit` | Huy `/quit` | Thoát, mã 0 |
| 23 | Khác khóa | Evil chạy với khóa khác suốt bài test | Không ai thấy Evil, Evil không thấy ai |
| 24 | Nhắc khi sai khóa | Chờ 15 giây | Evil in `[*] Chưa thấy ai online sau 15 giây: kiểm tra ... lanchat.key ...` |
| 25 | Giả danh không TLS | Gửi `HI\|Quan\|MSG\|5\|hello` dạng chữ thường | Bị từ chối ở bắt tay, Hoang không hiện gì |
| 26 | Giả danh qua TLS sai khóa | Như ca 25 nhưng qua TLS với khóa khác | Bắt tay thất bại (`TLSV1_ALERT_DECRYPT_ERROR`) |
| 27 | Khóa hỏng | `LANCHAT_KEY=zz` | Chương trình dừng, mã 1, in `[!] Không bật được bảo mật` |

---

## 3. Kiểm thử bảo mật (giả mạo, dữ liệu độc)

Chạy cục bộ ngày 29/11/2026 bằng script gọi thẳng các hàm của dự án, **trước** khi có lớp bảo mật. Không thuộc yêu cầu đề bài. Thiết kế khắc phục: `docs/bao-mat-thiet-ke.md`.

| Ca | Kết quả | Trạng thái |
|---|---|---|
| Gói `HELLO` giả tên người đang online, từ IP khác | Ghi đè được **port** của peer thật. Trên cùng mạng LAN, IP giả cũng được chọn vì `_choose_ip` ưu tiên IP cùng subnet (suy ra từ code) | **Đã khắc phục** trên `c-security`: ký HMAC + giờ gửi (ca 23) |
| Kết nối TCP gửi `HI\|<tên người khác>\|` | Được nhận là người đó, không cần bằng chứng | **Đã khắc phục** trên `c-security`: TLS-PSK (ca 25, 26) |
| Header rác, trường dài > 255 byte | `ProtocolError`, không crash | OK |
| Khai `FILE` ~1 TB rồi im lặng | Trước khi sửa: thread treo mãi. Sau khi sửa: hủy sau `RECV_TIMEOUT` (unit test 14) | Đã sửa |
| Tên file chứa `\n`, `:`, tên thiết bị Windows | Đã làm sạch (unit test 15, 18) | Đã sửa |
| Tin chat chứa `\n` | Được in nguyên văn, giả được dòng `[*] ...` khi xem lại tin chưa đọc | **Đã khắc phục** trên `c-security`: `ui.clean` trong `chat._deliver` |

---

## 4. Cần làm tay trên 2 máy thật (trước demo)

- [ ] Chép cùng một file `lanchat.key` vào thư mục gốc repo trên cả hai máy; đồng bộ giờ Windows (lệch quá 30 giây thì không thấy nhau).
- [ ] Hai máy cùng Wi-Fi/LAN thấy nhau trong vòng 3 giây; cho Python qua Windows Firewall.
- [ ] Dòng `Connected to ...` có `[TLSv1.3]`. Thử một máy dùng khóa khác: hai bên không thấy nhau, sau 15 giây có dòng nhắc.
- [ ] `/chat`, nhắn tiếng Việt có dấu hai chiều.
- [ ] **Gõ dở một câu rồi bên kia nhắn tới**: dòng đang gõ không bị vỡ (đề mục 4.3; test tự động không kiểm được vì không có terminal thật).
- [ ] Gửi một file thật (PDF, ảnh) vài chục MB, mở được file nhận.
- [ ] Rút mạng/tắt Wi-Fi một máy: máy kia báo `went offline` sau khoảng 10 giây.
- [ ] Gửi rác bằng `nc` nếu có: `nc <ip> 5000` rồi gõ bừa; `nc -u -b 255.255.255.255 9999`.
- [ ] Chụp Wireshark (xem `docs/wireshark/HUONG-DAN.md`).
