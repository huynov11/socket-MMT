# LANLink 2.0

Chat, gửi file và gọi thoại P2P trong mạng LAN, không cần Internet hay server trung tâm.
Python + socket TCP/UDP tự thiết kế protocol (V2), GUI PySide6.

> Bản CLI 1.0 của đồ án nằm ở tag `v1.0-cli` (repo `huynov11/socket-MMT`).

## Cài và chạy

Cần **Python 3.13 trở lên** (TLS-PSK). Trên Windows nếu máy còn bản Python cũ, gõ `py` thay cho `python` trong các lệnh dưới (kiểm tra: `py --version`).

```
pip install -r requirements.txt
python src/gui_app.py --gen-key          # MỘT LẦN cho cả nhóm: tạo data/lanlink.key
python src/gui_app.py --data data/huy
```

**Khóa nhóm (bắt buộc).** Mọi kết nối được mã hóa (TLS 1.3) và gói tìm người được ký bằng một khóa chung của nhóm. Một máy chạy `--gen-key`, rồi chép file `data/lanlink.key` vào thư mục `data/` ở gốc repo trên **mọi máy** (USB, nhắn riêng). App tự đọc khóa, không hỏi mật khẩu. Thư mục `data/` không đưa lên Git, nên `git clone` mới phải chép lại khóa. Thay cho file có thể đặt biến môi trường `LANLINK_KEY` (64 ký tự hex). Thiếu khóa thì app báo lỗi và dừng. Hai máy khác khóa thì **không thấy nhau**; sau 15 giây app nhắc kiểm tra khóa, giờ hệ thống (lệch tối đa 30 giây) và tường lửa.

Lần đầu mở sẽ vào màn hình **Đăng ký** (tài khoản chỉ lưu trên máy này). Sau đó các máy cùng LAN tự thấy nhau.

| Tham số | Ý nghĩa |
|---|---|
| `--data THƯ_MỤC` | dữ liệu của instance: DB, file nhận (`downloads/`), avatar. Mỗi cửa sổ 1 thư mục |
| `--port N` | cổng TCP; bỏ trống = cổng trống đầu tiên từ 5000 |
| `--broadcast IP` | địa chỉ broadcast; `127.255.255.255` khi thử nhiều cửa sổ trên 1 máy không có mạng |
| `--gen-key` | tạo khóa nhóm `data/lanlink.key` rồi thoát (không ghi đè khóa đã có) |
| `--insecure` | chạy **không mã hóa**, chỉ để chụp Wireshark; mọi máy phải cùng bật mới thấy nhau |

**Thử trên 1 máy:** mở 2 terminal

```
python src/gui_app.py --data data/a --broadcast 127.255.255.255
python src/gui_app.py --data data/b --broadcast 127.255.255.255
```

File nhận được nằm ở `data/<tên>/downloads/` (đổi được trong Cài đặt).
Không có micro/loa thì app vẫn chạy, chỉ tắt nút gọi thoại.

## Tính năng

- Tìm peer bằng UDP broadcast (cổng 9999), trạng thái online / vắng mặt.
- Chat TCP có xác nhận "Đã nhận" (ACK sau khi bên kia lưu), gửi lại tin lỗi, lịch sử SQLite, số tin chưa đọc, tìm kiếm.
- Gửi file: hỏi người nhận, tiến độ / tốc độ / ETA, hủy, trùng tên tự đổi `tên (1).ext`, xem trước ảnh, kéo thả.
- Network Monitor: RTT (PING2/PONG2), biến động RTT, % probe timeout, thông lượng — đo ở tầng ứng dụng.
- Protocol Inspector: xem từng frame TX/RX, header/payload/hex; nội dung tin ẩn mặc định.
- Gọi thoại 1-1: báo hiệu trên TCP, âm thanh PCM 16 kHz qua UDP, bộ đệm jitter, tắt micro.
- Tài khoản cục bộ (scrypt), dark/light, thông báo, âm thanh, system tray, avatar, đổi thư mục nhận.
- Bảo mật: chat và file qua TLS 1.3 với khóa chung của nhóm (TLS-PSK), gói tìm người ký HMAC, giới hạn kết nối chưa xác thực theo IP. **Âm thanh gọi thoại chưa được mã hóa.** Chi tiết: [docs/bao-mat-thiet-ke-v2.md](docs/bao-mat-thiet-ke-v2.md).

## Test

Chạy từ gốc repo, mỗi file in `...: OK` khi qua:

```
python src/test_protocol.py      python src/test_storage.py     python src/test_chat.py
python src/test_discovery.py     python src/test_filetransfer.py
python src/test_monitor.py       python src/test_voice.py
python src/test_gui.py           # GUI thật ở chế độ offscreen, thêm --shots THƯ_MỤC để lưu ảnh từng trang
python src/test_e2e.py           # 2 instance thật ở 2 tiến trình nói chuyện qua mạng (có khóa, qua TLS)
python src/test_secure.py        # khóa nhóm, ký HELLO2, bắt tay TLS-PSK
python src/test_security.py      # 6 lỗ hổng đã tìm thấy phải bị chặn
```

## Tài liệu

- [docs/report/BAO_CAO.docx](docs/report/BAO_CAO.docx) — **báo cáo nộp** (10 trang, có ảnh Wireshark); bản đọc trên web: [BAO_CAO.md](docs/report/BAO_CAO.md)
- [docs/report/doi-chieu-yeu-cau.md](docs/report/doi-chieu-yeu-cau.md) — đối chiếu từng yêu cầu của đề với code
- [docs/CONTRACT_V2.md](docs/CONTRACT_V2.md) — protocol V2, module, sự kiện, thread (luật để code theo)
- [docs/LANLink_2.0_SCOPE.md](docs/LANLink_2.0_SCOPE.md) — phạm vi và thiết kế 2.0, mockup trong `docs/assets/`
- [docs/bao-mat-thiet-ke-v2.md](docs/bao-mat-thiet-ke-v2.md) — lỗ hổng, thiết kế bảo mật, giới hạn