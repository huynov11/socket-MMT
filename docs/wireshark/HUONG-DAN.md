# Hướng dẫn chụp Wireshark

Đề bài (mục 7.3) yêu cầu: ảnh **gói UDP broadcast** và **TCP three-way handshake**, kèm giải thích ngắn.
Ảnh lưu vào thư mục này với tên:

| File | Nội dung | Bắt buộc |
|---|---|---|
| `01-udp-broadcast.png` | Gói `HELLO` gửi broadcast | Có |
| `02-tcp-handshake.png` | 3 gói SYN, SYN-ACK, ACK khi `/chat` | Có |
| `03-tcp-frames.png` | Frame `HI`, `MSG`, `FILE` trong luồng TCP | Không (minh họa phần protocol) |

## Chuẩn bị

1. Cài Wireshark từ wireshark.org. Bộ cài kèm **Npcap**: giữ dấu chọn *Support loopback traffic capture* nếu muốn thử trên một máy.
2. **Nên chụp trên 2 máy thật** cùng Wi-Fi/LAN: ảnh có đủ lớp Ethernet và IP thật, giải thích dễ hơn.
   Một máy: chọn interface *Adapter for loopback traffic capture* và chạy với `--broadcast 127.255.255.255`. Khi đó ảnh không có lớp Ethernet.
3. Cho Python qua Windows Firewall (chọn Allow khi Windows hỏi), nếu không gói broadcast sẽ bị chặn.

## Ảnh 1 – UDP broadcast

1. Mở Wireshark, chọn card mạng đang dùng (Wi-Fi hoặc Ethernet), bấm bắt gói.
2. Gõ bộ lọc: `udp.port == 9999`
3. Chạy trên máy A: `python src/lanchat.py --name Nam`. Chờ khoảng 10 giây.
4. Chọn một gói, mở phần chi tiết ở giữa màn hình. Chụp sao cho thấy:
   - cột **Time**: các gói cách nhau khoảng 3 giây;
   - **Ethernet II, Dst**: `Broadcast (ff:ff:ff:ff:ff:ff)`;
   - **Internet Protocol, Dst**: `255.255.255.255`;
   - **User Datagram Protocol, Dst Port**: `9999`;
   - phần dữ liệu (khung dưới cùng): `HELLO|Nam|5000|online`.
5. Gõ `/status away` trong chương trình: một gói `HELLO|Nam|5000|away` xuất hiện **ngay**, không chờ đủ 3 giây.

Mẫu giải thích:

> Mỗi máy gửi gói `HELLO|<tên>|<cổng TCP>|<trạng thái>` mỗi 3 giây tới địa chỉ broadcast `255.255.255.255`, cổng UDP 9999. Địa chỉ MAC đích `ff:ff:ff:ff:ff:ff` khiến mọi máy trong mạng LAN đều nhận gói, nên không cần biết trước IP của ai. UDP phù hợp vì gói nhỏ, gửi lặp lại liên tục, mất một gói cũng không sao: gói sau sẽ cập nhật lại. IP của người gửi không nằm trong gói mà lấy từ địa chỉ nguồn của gói UDP (`recvfrom`). Nếu 10 giây không nhận được gói nào từ một người, người đó bị coi là offline.

## Ảnh 2 – TCP three-way handshake

1. Chạy chương trình trên máy A (`--name Nam`) và máy B (`--name Hoang`, cổng mặc định 5000).
2. Bắt gói với bộ lọc: `tcp.port == 5000`
3. Trên máy A gõ `/list` rồi `/chat Hoang`.
4. Ba gói đầu tiên là bắt tay ba bước. Chụp sao cho thấy cột **Info**:

| Gói | Chiều | Cờ (Flags) | Wireshark hiển thị |
|---|---|---|---|
| 1 | A → B | SYN | `Seq=0` |
| 2 | B → A | SYN, ACK | `Seq=0 Ack=1` |
| 3 | A → B | ACK | `Seq=1 Ack=1` |

Wireshark hiển thị số thứ tự **tương đối** (bắt đầu từ 0) cho dễ đọc. Số thật là số ngẫu nhiên lớn.

Mẫu giải thích:

> Khi gõ `/chat Hoang`, chương trình gọi `socket.create_connection` tới cổng TCP 5000 của Hoang. Hệ điều hành thực hiện bắt tay ba bước: (1) A gửi SYN kèm số thứ tự ban đầu; (2) B trả SYN-ACK, vừa xác nhận số của A vừa gửi số của mình; (3) A gửi ACK xác nhận số của B. Sau ba gói này kết nối được thiết lập và hai bên mới gửi dữ liệu (`HI|Nam|`, rồi các `MSG`). TCP được dùng cho chat và file vì đảm bảo dữ liệu đến đủ, đúng thứ tự, không mất.

## Ảnh 3 (không bắt buộc) – frame của protocol

1. Vẫn bộ lọc `tcp.port == 5000`. Nhắn vài tin, rồi `/send` một file nhỏ.
2. Chuột phải vào một gói của kết nối chat → **Follow → TCP Stream**. Sẽ thấy: `HI|Nam|MSG|8|xin chao`.
3. Làm tương tự với kết nối gửi file: `FILE|Nam|a.txt|1234|<nội dung>`.

Mẫu giải thích:

> TCP là dòng byte liên tục, không có ranh giới tin nhắn, nên mỗi tin bắt đầu bằng header cho biết loại và độ dài (`MSG|<số byte>|`). Bên nhận đọc header tới dấu `|`, rồi đọc đúng số byte đã khai, kể cả khi dữ liệu đến thành nhiều gói TCP. Ảnh này cũng cho thấy nội dung **không được mã hóa**: ai bắt được gói trong cùng mạng đều đọc được (xem phần hạn chế trong báo cáo).
