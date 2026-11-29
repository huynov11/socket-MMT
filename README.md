# LAN Chat & File Sharing

Ứng dụng chat ngang hàng (peer-to-peer) chạy trên dòng lệnh, trong mạng LAN:

- **UDP broadcast** để tự tìm người cùng mạng và báo trạng thái `online`/`away`.
- **TCP** để chat và gửi file. Mỗi file đi trên một kết nối riêng nên vẫn chat được trong lúc gửi.

Không cần server trung tâm: mọi người chạy cùng một chương trình.

## Yêu cầu

- Python **3.10** trở lên.
- Thư viện `prompt_toolkit` (để vừa gõ vừa nhận tin mà dòng đang gõ không bị vỡ).
- Các máy cùng một mạng LAN hoặc Wi-Fi. Có thể chạy nhiều instance trên một máy để thử.

## Cài đặt

```bash
git clone https://github.com/huynov11/socket-MMT.git
cd socket-MMT
pip install -r requirements.txt
```

Lần đầu chạy, Windows có thể hỏi quyền mạng cho Python: chọn **Allow** (cả Private network). Nếu chặn, các máy sẽ không thấy nhau vì gói broadcast bị firewall chặn.

### Khóa nhóm (làm một lần)

Mọi kết nối được mã hóa (TLS 1.3) và gói tìm người được ký bằng một **khóa chung của nhóm**. Chương trình tự đọc khóa khi chạy, không hỏi mật khẩu.

1. Một máy chạy: `python src/lanchat.py --gen-key` → tạo file `lanchat.key` ở thư mục gốc repo.
2. Chép file `lanchat.key` sang thư mục gốc repo trên **mọi máy** trong nhóm (USB, nhắn riêng). File này nằm trong `.gitignore`: `git clone` sẽ không kèm theo, máy mới phải chép lại.

Thay cho file, có thể đặt biến môi trường `LANCHAT_KEY` (64 ký tự hex). Hai máy khác khóa thì **không thấy nhau**; sau 15 giây chương trình in dòng nhắc kiểm tra khóa và giờ hệ thống (gói tìm người lệch giờ quá 30 giây bị bỏ).

## Chạy

Luôn chạy từ **thư mục gốc** của repo, trong PowerShell, cmd hoặc terminal của VS Code (`prompt_toolkit` không chạy trong Git Bash):

```bash
python src/lanchat.py --name Nam
```

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `--name` | (bắt buộc) | Tên hiển thị, 1–32 ký tự, không chứa `\|`, không trùng người khác |
| `--port` | `5000` | Cổng TCP để nhận chat và file |
| `--broadcast` | `255.255.255.255` | Địa chỉ broadcast cho gói tìm người |
| `--gen-key` | | Tạo file khóa nhóm `lanchat.key` rồi thoát (không ghi đè file đã có) |
| `--insecure` | | Chạy **không mã hóa**, chỉ để chụp Wireshark; mọi máy cùng bật mới thấy nhau |

### Thử nhiều instance trên một máy (không cần mạng)

Mở 2–3 cửa sổ terminal, mỗi cửa sổ một tên và một cổng khác nhau:

```bash
python src/lanchat.py --name Nam   --port 5001 --broadcast 127.255.255.255
python src/lanchat.py --name Hoang --port 5002 --broadcast 127.255.255.255
```

File nhận được lưu vào `downloads/` **trong thư mục đang đứng khi chạy lệnh**. Nếu nhiều instance chạy cùng thư mục thì dùng chung `downloads/`.

## Lệnh

| Lệnh | Tác dụng |
|---|---|
| `/list` | Xem ai đang online (số thứ tự, tên, IP, trạng thái) |
| `/chat <tên\|số>` | Mở chat với một người; số là thứ tự trong lần `/list` gần nhất |
| `<chữ bất kỳ>` | Gửi tin cho người đang chat |
| `/send <file>` | Gửi file cho người đang chat, có hiện phần trăm |
| `/leave` | Đóng chat hiện tại |
| `/status <online\|away>` | Đổi trạng thái của mình |
| `/help` | Xem danh sách lệnh |
| `/quit` | Thoát (Ctrl+C hoặc Ctrl+D cũng được) |

Ví dụ:

```
> /list
  1. Hoang        (192.168.1.12)  online
> /chat 1
[*] Connected to Hoang (192.168.1.12:5000) [TLSv1.3]
> chào Hoang
[Nam] chào Hoang
[Hoang] chào Nam
> /send slides.pdf
[*] Sending slides.pdf (2.4 MB) ... 40%
[*] Sending slides.pdf (2.4 MB) ... 100% Done.
```

Tin của người không phải người đang chat sẽ hiện thông báo `[*] New message from <tên> (<n> unread)`. Gõ `/chat <tên>` để xem.

## Kiểm thử

Chạy từ gốc repo:

```bash
python src/test_protocol.py        # đóng gói/đọc frame TCP
python src/test_chat.py            # chat, unread, kết nối trùng
python src/test_discovery.py       # gói HELLO, phát hiện offline
python src/test_filetransfer.py    # gửi/nhận file, tên file nguy hiểm, đứt kết nối
python src/test_secure.py          # khóa nhóm, ký HELLO, bắt tay TLS-PSK
python src/test_integration.py     # instance thật trên loopback, có mã hóa, 27 ca (1–2 phút)
```

Danh sách ca thử, kết quả và các việc cần làm tay trên 2 máy: [docs/checklist-kiem-thu.md](docs/checklist-kiem-thu.md).

## Cấu trúc

```
src/
  lanchat.py        file chạy chính, đọc lệnh
  ui.py             in ra màn hình, đọc dòng nhập (prompt_toolkit)
  discovery.py      UDP broadcast: tìm người, trạng thái, offline
  protocol.py       đóng gói và đọc frame TCP
  chat.py           kết nối và chat TCP
  filetransfer.py   gửi/nhận file
  secure.py         khóa nhóm, TLS-PSK cho TCP, ký gói HELLO
  state.py          hằng số và dữ liệu dùng chung (có lock)
  test_*.py         kiểm thử
docs/
  CONTRACT.md       protocol, chữ ký hàm, quy ước nhóm đã chốt
  work.md           phân công
```

Protocol (tóm tắt, chi tiết trong [docs/CONTRACT.md](docs/CONTRACT.md)):

```
UDP :9999   HELLO|<name>|<tcp_port>|<status>|<timestamp>|<HMAC>
TCP chat    (trong TLS 1.3)  HI|<name>|   MSG|<length>|<bytes>   BYE|
TCP file    (trong TLS 1.3)  FILE|<sender>|<filename>|<size>|<bytes>
```

## Bảo mật và hạn chế

- Người ngoài (không có `lanchat.key`) không đọc được tin nhắn/file, không giả được tên người khác, không sửa được dữ liệu trên đường đi. Chi tiết: [docs/bao-mat-thiet-ke.md](docs/bao-mat-thiet-ke.md).
- Cả nhóm dùng **chung** một khóa: người có `lanchat.key` vẫn giả được thành viên khác. Lộ file khóa thì phải tạo khóa mới và chép lại cho cả nhóm.
- Wireshark vẫn thấy ai nói chuyện với ai, kích thước và thời điểm gói; gói tìm người vẫn là chữ thường (chỉ không giả được).
- Không có chat nhóm, không gửi tiếp được file bị đứt.
