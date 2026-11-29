# LANLink 2.0 — Project Scope & Technical Specification

> **Ứng dụng nhắn tin, chia sẻ file và gọi thoại ngang hàng trong mạng LAN**  
> Phiên bản tài liệu: 1.1 (29/11/2026: đối chiếu với source thực tế ở commit `109f8fa`, sửa các mô tả sai về bản CLI) · Trạng thái: Đề xuất phạm vi để nhóm thống nhất  
> Nền tảng: Python · PySide6 · SQLite · Native TCP/UDP Socket API

![Kiến trúc tổng thể LANLink 2.0](assets/08-architecture.png)

## 0. Cách sử dụng tài liệu

Tài liệu này định nghĩa phạm vi sản phẩm phiên bản 2.0, định hướng GUI, kiến trúc, các yêu cầu chức năng và phi chức năng, thiết kế dữ liệu/giao thức dự kiến, tiêu chí nghiệm thu, kiểm thử và kế hoạch triển khai. Có thể đưa tài liệu vào repository làm đầu vào cho Codex hoặc dùng làm cơ sở thảo luận nhóm. Đây **không phải** bản xác nhận rằng code hiện tại đã được triển khai theo thiết kế mới.

Các nguồn nội bộ được sử dụng:

- `LAN_Chat_Socket_Project.docx.pdf`: đề bài chính thức, mục 1–9, đặc biệt mục 3 (chức năng), mục 5 (kỹ thuật), mục 7–8 (bàn giao và chấm điểm).
- `docs/CONTRACT.md`: thiết kế và giao diện module của phiên bản CLI, gồm cấu trúc thư mục, protocol, dữ liệu chung, lock, thread model và phạm vi ban đầu.
- `docs/work.md`: phân công Hoàng (discovery/UI), Huy (TCP chat/protocol), Nam (file/kiểm thử), tiến độ ghi nhận ngày 28/11/2026.
- **Trạng thái bản CLI đã kiểm chứng (29/11/2026, `main` = `109f8fa`):** code của cả 3 người đã gộp vào `main`; `test_protocol`, `test_chat`, `test_filetransfer` (13 test), `test_discovery` (35 kiểm tra) đều PASS; chạy thật 2 tiến trình `lanchat.py` trên 1 máy (chat, unread, gửi file khớp SHA-256, `/quit`) PASS. Chưa thử trên 2 máy thật và chưa chụp Wireshark.
- Các lựa chọn đã trao đổi: giao diện LANLink phong cách desktop dark mode; Pure P2P + SQLite; Login/Register, lưu lịch sử, truyền file nâng cao, cá nhân hóa, Network Monitor, Protocol Inspector, Voice Chat.

**Quy ước mức độ ưu tiên:** P0 = nền tảng bắt buộc để phiên bản GUI chạy đúng đề và lưu dữ liệu; P1 = các tính năng mở rộng đã chọn, mục tiêu bàn giao 2.0; P2 = nâng cấp tùy thời gian, không phải tiêu chí bắt buộc của 2.0. Voice Chat có độ khó cao nhưng vẫn thuộc P1, được triển khai sau các tính năng nền tảng.

**Các hình bên dưới là mockup tĩnh 1440×900, số liệu và người dùng đều minh họa, không phải ảnh chụp ứng dụng đã chạy.** Giao thức trong một vài mockup được rút gọn cho dễ nhìn; đặc tả ở mục 8 là nguồn tham chiếu khi lập trình. Các dấu xác nhận nhận tin, tiến độ và chỉ số mạng chỉ được hiển thị là thật khi backend có dữ liệu tương ứng. Cụ thể: nhãn **"Đã nhận"** dưới tin nhắn/file chỉ làm được khi có `ACK` (protocol 1.0 không có), và huy hiệu **"LAN connected"** ở góc trên bên phải vi phạm quy tắc ở mục 4.1, nên khi lập trình thay bằng số peer đang thấy và trạng thái listener.

---

## 1. Tầm nhìn và mục tiêu

### 1.1. Tầm nhìn sản phẩm

LANLink là ứng dụng desktop giao tiếp trong cùng mạng LAN/Wi-Fi, hỗ trợ người dùng tìm thấy nhau tự động, trò chuyện cá nhân, trao đổi file và gọi thoại mà không cần kết nối Internet hoặc máy chủ trung tâm. Mỗi người chạy cùng một chương trình, vừa có khả năng chủ động kết nối đến peer khác, vừa lắng nghe kết nối đến máy mình.

Ứng dụng theo hướng **local-first**: hồ sơ, lịch sử chat, trạng thái gửi nhận và thiết lập được lưu trên thiết bị, có thể xem lại sau khi thoát chương trình hoặc khi không kết nối mạng. Chỉ những thao tác giao tiếp với peer mới phụ thuộc vào mạng LAN.

Điểm khác biệt trong bối cảnh đồ án Mạng máy tính là tích hợp công cụ quan sát giao thức và giám sát hiệu năng: người dùng có thể thấy việc trao đổi frame, các kết nối, độ trễ ứng dụng, thông lượng truyền file và thông số chất lượng cuộc gọi ngay trên GUI.

### 1.2. Mục tiêu học thuật

- Hiểu và minh họa UDP Broadcast, peer discovery, heartbeat, timeout, unicast, TCP three-way handshake, TCP full-duplex và demultiplexing.
- Xây dựng giao thức tầng ứng dụng trên TCP byte stream, đọc đúng header/payload kể cả khi dữ liệu bị chia nhỏ hoặc gộp lại.
- Xử lý nhiều kết nối đồng thời, phân biệt main thread, acceptor, worker, file sender, audio worker và cơ chế đồng bộ.
- Phân biệt dữ liệu yêu cầu độ tin cậy/thứ tự (chat, file, signaling) với dữ liệu thời gian thực chấp nhận mất gói (voice qua UDP).
- Đo chỉ số mạng thực tế ở tầng ứng dụng và phân biệt chúng với dữ liệu capture ở tầng giao vận.
- Tách GUI khỏi logic mạng, tổ chức dữ liệu lưu lâu dài, kiểm thử và xử lý lỗi có hệ thống.

### 1.3. Đối tượng và môi trường

Người dùng là sinh viên, nhóm làm việc hoặc người trong cùng mạng nội bộ muốn liên lạc và trao đổi file mà không phụ thuộc dịch vụ Internet. Nền tảng mục tiêu ban đầu là Windows 11 chạy Python desktop native; Linux là mục tiêu tương thích nếu có điều kiện kiểm thử. WSL2 có thể dùng để phát triển/test backend nhưng cần kiểm thử GUI, microphone, firewall và UDP broadcast trên môi trường chạy thực tế; không giả định mạng WSL2 giống mạng Windows host.

Mạng cần cho phép các máy truy cập lẫn nhau và nhận broadcast trong cùng miền broadcast. Guest Wi-Fi có client isolation, firewall, VPN, subnet khác nhau có thể khiến discovery/kết nối không hoạt động dù đều có Internet. LANLink không có nhiệm vụ vượt NAT hoặc kết nối các LAN qua Internet.

## 2. Đối chiếu đề bài và phạm vi 2.0

Đề bài chính thức cho phép CLI **hoặc GUI** (trang 1 và rubric trang 5), yêu cầu dùng native Socket API, peer discovery bằng UDP, chat và file bằng TCP, xử lý đồng thời, framing, lỗi và demo trên ít nhất hai máy. Mục 5.2 cho phép nhóm tự thiết kế protocol. Không có yêu cầu phải có tài khoản/database hoặc voice; các phần đó là mở rộng tự chọn. Đề không nói rõ cấm tuyệt đối server hỗ trợ, nhưng LANLink 2.0 chủ động chọn Pure P2P để giữ kiến trúc an toàn nhất đối với yêu cầu.

| Tiêu chí đề bài (trang 5) | Điểm | Cách đáp ứng trong 2.0 |
|---|---:|---|
| UDP discovery, online list, status | 15 | Broadcast 3 giây, timeout 10 giây, sidebar cập nhật |
| TCP chat hai chiều, nhiều peer | 20 | Chat trực tiếp, history/unread, worker độc lập |
| File transfer đúng, có tiến độ | 15 | Kết nối TCP riêng, progress, lưu file và dọn partial |
| Console UI hoặc GUI | 15 | PySide6 responsive; tin đến không làm mất nội dung đang nhập |
| Protocol/framing | 10 | Header, length theo byte, parser, kiểm tra lỗi |
| Error handling/stability | 10 | Timeout, cleanup, xử lý ngắt mạng, input không hợp lệ |
| Report | 10 | Kiến trúc, thread model, giao thức, vấn đề và cách giải quyết |
| Demo/code quality | 5 | Demo hai máy, test, README, tổ chức mã nguồn |
| **Tổng** | **100** | Các tính năng mới không có điểm riêng được công bố |

### 2.1. In scope

| ID | Hạng mục | Ưu tiên | Nội dung bàn giao |
|---|---|---|---|
| BASE-01 | Peer Discovery / Presence | P0 | UDP, online/away/offline, timeout, danh sách peer |
| BASE-02 | TCP Chat | P0 | Chat 1-1, nhiều cuộc trò chuyện, framing, unread |
| BASE-03 | TCP File Transfer | P0 | Gửi/nhận, phần trăm, file rỗng/trùng tên, cleanup |
| GUI-01 | Desktop GUI | P0 | Login, main shell, sidebar, chat, navigation |
| AUTH-01 | Local Authentication | P0 | Register, login, logout, định danh cố định, hash mật khẩu |
| DATA-01 | Persistent Storage | P0 | SQLite; lịch sử chat, peer, thiết lập, file/call metadata |
| FILE-01 | Advanced File Experience | P1 | Drag/drop, preview ảnh an toàn, tốc độ, ETA, cancel, history |
| UX-01 | Personalization | P1 | Avatar, dark/light, thư mục lưu, notifications, âm thanh, tray |
| MON-01 | Network Monitor | P1 | RTT, biến động RTT, probe timeout, thông lượng, đồ thị |
| INS-01 | Protocol Inspector | P1 | Log TX/RX, filter, frame details, hex, pause |
| VOICE-01 | Voice Chat | P1 | Gọi 1-1, accept/reject, mute, UDP audio, jitter buffer |
| DOC-01 | Bàn giao và kiểm thử | P0 | README, test, Wireshark, report 5–10 trang, live demo |
| OPT-01 | Backup/restore portable | P2 | Sao lưu/khôi phục tài khoản và dữ liệu cục bộ có bảo vệ |
| OPT-02 | Xác thực peer bằng khóa công khai / mã hóa | P2 | Nâng cấp trust model; cần trước khi sử dụng với dữ liệu nhạy cảm hoặc mạng không tin cậy |
| OPT-03 | Offline outbox / retry, reply, read receipt | P2 | Hàng đợi cục bộ, gửi lại có chống trùng; reply/read là mở rộng |

### 2.2. Ngoài phạm vi

Không triển khai server đăng ký tập trung, REST API server bắt buộc, cloud database, cloud sync, relay, NAT traversal, Internet chat, chat nhóm, video call, screen sharing, tiếp tục file từ offset bị đứt, lưu bản ghi âm cuộc gọi hoặc đảm bảo gửi tin khi cả hai peer không bao giờ online cùng lúc. Không giả định có xác thực danh tính toàn LAN chỉ nhờ UUID/password cục bộ. Không tuyên bố ứng dụng có end-to-end encryption ở bản cơ sở. Không xây dựng công cụ packet capture thay Wireshark; Inspector chỉ log dữ liệu ứng dụng có quyền quan sát.

**Giữ tính tương thích với đề:** bảo tồn phiên bản CLI đang chạy ở một tag/branch làm bản đối chứng. Việc chuyển đổi GUI, sửa protocol và cấu trúc repo là thay đổi đối với `CONTRACT.md` cũ; phải thống nhất hợp đồng 2.0 trước khi các thành viên cùng sửa.

## 3. Kiến trúc hệ thống

### 3.1. Pure Peer-to-Peer + Local Storage

![Hai peer trao đổi trực tiếp, database nằm trên từng máy](assets/08-architecture.png)

Mỗi peer là một tiến trình desktop chứa GUI, controller, các dịch vụ mạng và SQLite. Không có backend server trung tâm. TCP listening socket của mỗi peer vẫn là **server ở cấp kết nối**: peer A có thể gọi `connect()` đến peer B; peer B dùng `accept()` và giao connected socket cho worker. Hai socket sau đó truyền được hai chiều. A và B đồng thời vẫn lắng nghe các kết nối mới của các peer khác. Không có mâu thuẫn giữa việc dùng TCP server socket và kiến trúc P2P.

| Loại dữ liệu | Giao thức/cơ chế | Đích |
|---|---|---|
| Discovery / status | UDP broadcast | Miền broadcast LAN |
| Chat / ACK / call signaling | TCP unicast | Peer đang kết nối |
| File bytes | TCP unicast trên kết nối riêng | Peer nhận file |
| Audio media | UDP unicast, port media được thương lượng | Peer trong cuộc gọi |
| Ping/Pong | Frame TCP tầng ứng dụng | Peer có kết nối |
| Tài khoản, history, settings | SQLite + filesystem | Ổ đĩa cục bộ, không qua mạng |
| GUI events | Qt queued signal/slot | GUI thread của cùng process |

### 3.2. Phân lớp và trách nhiệm

| Layer | Trách nhiệm | Không được làm |
|---|---|---|
| Presentation | Widget, render state, nhận thao tác người dùng | `recv()`, `connect()` blocking, truy vấn DB dài, trực tiếp sửa widget từ worker |
| Application / Controller | Điều phối phiên đăng nhập, commands, chuyển event sang GUI, lifecycle | Phụ thuộc chi tiết layout, ghi mật khẩu vào log |
| Domain / Services | Auth, discovery, chat, transfer, voice, monitor, inspector | Trộn logic render; tự thay protocol chung |
| Network | Socket lifecycle, framing, kiểm tra giới hạn, định tuyến frame, gửi/nhận byte | Truy cập trực tiếp widget, giữ state lock trong I/O |
| Data | Repository, migration, SQL parameterized, transaction, file metadata | Mở SQLite ra cho peer từ xa truy cập |
| Infrastructure | OS, filesystem, audio device, clock, logging, configuration | Đòi hỏi Internet để chạy chức năng chính |

### 3.3. Luồng dữ liệu tổng thể

```mermaid
flowchart TD
    A[Khởi động ứng dụng] --> B[Khởi tạo SQLite và migration]
    B --> C{Tài khoản cục bộ}
    C -->|Chưa có| D[Đăng ký]
    C -->|Đã có| E[Đăng nhập]
    D --> E
    E --> F[Load history và settings]
    F --> G[Khởi tạo session và TCP listener]
    G --> H[UDP discovery và heartbeat]
    G --> I[GUI Main Window]
    H --> J[Cập nhật peer list]
    J --> I
    I --> K[Chọn peer]
    K --> L[TCP chat connection]
    L --> M[MSG và ACK, lưu SQLite]
    L --> N[File connection riêng]
    L --> O[Call signaling rồi UDP audio]
    L --> P[Network Monitor]
    H --> Q[Protocol Inspector]
    L --> Q
    N --> Q
    O --> Q
    I --> R[Logout hoặc Quit]
    R --> S[Stop services, flush DB, đóng socket]
```

TCP listener phải sẵn sàng trước khi quảng bá endpoint online để tránh peer nhận HELLO nhưng server chưa bind. Nếu bind thất bại, GUI báo lỗi cấu hình và không quảng bá endpoint lỗi; vẫn có thể cho phép xem dữ liệu cục bộ.

### 3.4. Công nghệ

| Thành phần | Lựa chọn đề xuất | Lý do |
|---|---|---|
| Python | 3.10+ (chốt phiên bản hỗ trợ khi làm requirements) | Tương thích nền tảng dự án cũ |
| GUI | PySide6 / Qt Widgets, QSS | Native desktop, signal/slot, drag/drop, tray |
| Socket | `socket` chuẩn Python | Đúng yêu cầu native API |
| Threads | `threading`, `queue`, `Event`, `Lock` | Tái sử dụng backend blocking I/O |
| Storage | `sqlite3`, `pathlib`, `uuid` | Không cần server database |
| Password | `hashlib.scrypt` hoặc Argon2id qua thư viện đã chọn | Password hashing chuyên dụng; salt ngẫu nhiên |
| Audio | `sounddevice`, PCM baseline, Opus khi đủ điều kiện | Capture/playback; UDP media; codec là lựa chọn triển khai |
| Monitor | `time.monotonic()`/`perf_counter()`, rolling window | Đo khoảng thời gian tránh sai do đồng hồ hệ thống |
| Inspector | `logging` và bounded event buffer | Log cấu trúc, lọc và giới hạn bộ nhớ |
| Chart GUI | Qt painting hoặc thư viện biểu đồ tương thích PySide6 | Cập nhật giới hạn tần suất, không block GUI |
| Kiểm thử | `unittest` hoặc `pytest`, socketpair, loopback, Wireshark | Unit/integration/network evidence |

Các dependency ngoài thư viện chuẩn phải được nhóm chấp thuận (CONTRACT 1.0 chỉ cho phép chuẩn Python + `prompt_toolkit`). Không dùng framework mạng thay thế TCP/UDP native API. Không chốt thư viện Opus hoặc công cụ biểu đồ cụ thể trước khi kiểm tra khả năng cài đặt trên Windows.

## 4. Đặc tả thiết kế GUI

### 4.1. Design system

Phong cách: desktop chat hiện đại kết hợp chat bubble, sidebar giống Telegram và công cụ mạng theo dạng dashboard. Tên sản phẩm **LANLink**; text tiếng Việt, thuật ngữ TCP/UDP/RTT giữ tiếng Anh. GUI ưu tiên đọc được, không tạo quá nhiều hiệu ứng ảnh hưởng hiệu năng. Màu dưới đây là token thiết kế, có thể áp dụng qua Qt stylesheet.

| Token | Dark | Light (đề xuất) | Ý nghĩa |
|---|---|---|---|
| Background | `#101622` | `#F2F5F9` | Nền cửa sổ |
| Surface | `#161F2E` | `#FFFFFF` | Sidebar, panel |
| Raised surface | `#1D293B` | `#E9EFF7` | Card, incoming bubble |
| Border | `#2B394E` | `#CBD5E1` | Viền/đường phân cách |
| Primary | `#3875F5` | `#2563EB` | Nút chính, outgoing bubble |
| Text | `#E9EEF7` | `#17263A` | Nội dung chính |
| Muted | `#9AAAC0` | `#52627A` | Metadata |
| Success / Online | `#36D399` | `#15803D` | Trạng thái tốt |
| Warning / Away | `#F6BD60` | `#A16207` | Cảnh báo |
| Danger | `#FB7185` | `#B91C1C` | Lỗi, cancel, end call |

- Typography: font hệ thống hỗ trợ tiếng Việt (Segoe UI/Noto Sans), body 13–15 px logic, heading 18–26 px; scale theo DPI, ưu tiên Qt layout thay pixel tuyệt đối.
- Spacing: 4/8/12/16/24 px; góc bo 8–12 px; icon thống nhất. Không chỉ dùng màu để báo trạng thái, có chữ hoặc icon.
- Cửa sổ gợi ý 1280×800 hoặc 1440×900, hỗ trợ resize, sidebar co lại ở màn hình nhỏ; kiểm thử ở 1024×720 và scaling 125–150%. Các thông số là mục tiêu thiết kế, không phải cam kết đã đo.
- Tab order, keyboard focus, tooltip cho nút icon, trạng thái disabled, loading, empty và error. `Enter` gửi, `Shift+Enter` xuống dòng nếu protocol hỗ trợ nội dung nhiều dòng; kiểm tra IME tiếng Việt để không gửi khi người dùng đang xác nhận ký tự.
- Không hiện “LAN connected” chỉ vì ứng dụng đã mở; phân biệt listener hoạt động, discovery đang chạy và số peer thật sự được phát hiện.

### 4.2. Màn hình đăng nhập / đăng ký (GUI-01, AUTH-01)

![Mockup màn hình đăng nhập LANLink](assets/01-login.png)

**Bố cục:** khung nhận diện thương hiệu bên trái, form đăng nhập/đăng ký bên phải. Dòng mô tả rõ tài khoản chỉ tồn tại trên thiết bị này. Tab đăng ký thay form bằng username, display name, password, confirm password. Nút hiện/ẩn password; ghi nhớ username (không ghi mật khẩu plaintext). Nếu chưa có tài khoản, hiển thị đăng ký làm lựa chọn chính.

**Hành vi:** nhập dữ liệu → validate → gọi local auth service trên task không block GUI → kết quả thành công thì tạo session, đọc thiết lập, khởi động mạng và mở Main Window. Nếu sai mật khẩu, báo lỗi không tiết lộ dữ liệu bí mật; nếu DB lỗi, hiển thị lỗi lưu trữ và cho phép retry. Không yêu cầu Wi-Fi hoặc Internet để login/xem lịch sử.

**Đăng xuất:** ngắt chat/call/file theo quy trình shutdown; nếu đang truyền file thì hỏi xác nhận, không bỏ dở giao dịch âm thầm. Xóa session khỏi RAM, không xóa history đã lưu, quay về màn hình login. Không cho tài khoản mới nhìn thấy sự kiện muộn của tài khoản cũ.

### 4.3. Main Window — Chat Workspace

![Mockup màn hình nhắn tin chính](assets/02-chat.png)

Bố cục ba cột:

| Khu vực | Widget dự kiến | Chức năng |
|---|---|---|
| Navigation rail | Logo, nav buttons, profile/status | Chat, File Center, Monitor, Inspector, Settings |
| Conversation sidebar | Search field, list model/delegate | Avatar, display name, preview, unread, online/away/offline |
| Chat panel | Header, scrollable messages, composer | Peer endpoint, chat bubble, timestamp, attachment, voice button |
| Status bar | Status icon + text | Số peer hiện diện, trạng thái dịch vụ, TCP/UDP port, lỗi mạng |

**Sidebar:** kết hợp peer online hiện tại (discovery) với người từng trò chuyện (SQLite), deduplicate theo `user_id`. Khi timeout, peer rời danh sách online nhưng vẫn còn cuộc trò chuyện cũ. Sắp xếp theo hoạt động gần nhất; tìm kiếm tên và nội dung trong phạm vi tài khoản hiện tại. Khi chưa chọn peer, khung chat có empty state và hướng dẫn chọn người. Khi đang kết nối, header hiển thị Connecting…, nếu thất bại hiển thị Retry.

**Chat panel:** tin đến ở trái, tin gửi ở phải; tin hệ thống/lỗi tách rõ, không trộn với nội dung người gửi. Timestamp lưu UTC, hiển thị giờ địa phương. File card hiển thị tên, dung lượng, trạng thái và nút mở thư mục; ảnh preview chỉ tạo với định dạng hỗ trợ và giới hạn dung lượng/pixel. Không tự chạy file nhận được. Có thể scroll lịch sử cũ mà không bị kéo xuống cuối khi tin mới đến; nút nhảy đến tin mới.

**Composer:** input, gửi, đính kèm file, kéo thả; bảo toàn draft khi có tin mới hoặc chuyển peer (draft theo peer, có thể lưu trong RAM). Nếu peer offline, vẫn xem history nhưng không gửi trực tiếp, báo rõ; outbox offline là P2. Không hiển thị “Đã nhận” dựa trên `sendall()`; cần `ACK` của ứng dụng nhận sau khi lưu thành công.

**Unread:** cập nhật khi nhận tin ở peer không được mở, hoặc cửa sổ không thực sự được người dùng xem (quy tắc GUI đề xuất). Đọc khi người dùng mở/focus cuộc trò chuyện; persist trạng thái. Đây là unread cục bộ, không đồng nghĩa với read receipt cho bên gửi.

### 4.4. File Transfer Center

![Mockup trung tâm quản lý truyền file](assets/03-transfer.png)

Khu vực tổng quan: số transfer đang chạy, số hoàn thành, tổng tốc độ đo được. Danh sách mỗi transfer: filename, direction, peer, size, transferred bytes, progress, speed, ETA, trạng thái, nút cancel hoặc mở thư mục. Filter All / Sending / Receiving / Completed / Failed / Cancelled. Không dùng progress giả lập trong sản phẩm thật.

- Chọn file bằng dialog hoặc drag/drop vào chat. Chụp `recipient_id` và endpoint tại thời điểm submit; chuyển cuộc trò chuyện không làm đổi đích truyền.
- Transfer có trạng thái `queued → connecting → transferring → verifying/completing → completed`, hoặc `failed/cancelled`. Khi chưa có tốc độ đo được, ETA hiển thị “—”; không chia cho 0.
- Nút Cancel yêu cầu dừng task, đóng/shutdown socket để giải phóng blocking I/O, xóa partial tại phía nhận. Phân biệt cancel cục bộ với cancel đã được peer xác nhận. Retry bắt đầu từ đầu, không resume offset.
- Tốc độ cập nhật định kỳ (ví dụ 4–5 lần/s), không emit signal mỗi byte/chunk. File lớn đọc/ghi streaming, không tải toàn bộ vào RAM. File rỗng có tiến độ hoàn tất sau khi tạo và commit file.
- File hoàn tất chỉ được ghi nhận khi phía nhận xác nhận đã nhận đúng kích thước, lưu hoàn chỉnh; nếu chưa có ACK thì phía gửi báo “Đã gửi dữ liệu, chưa xác nhận”.

### 4.5. Settings & Personalization

![Mockup màn hình cài đặt và hồ sơ](assets/04-settings.png)

Hồ sơ: display name, avatar (ảnh hoặc initials), username chỉ đọc theo mặc định, status online/away. Đổi display name không đổi `user_id`. Avatar lưu cục bộ; nếu muốn peer thấy avatar, truyền theo request/cache có giới hạn, không nhét ảnh vào UDP HELLO.

Giao diện: dark/light mode, bật/tắt notification desktop, âm thanh khi có tin đến, hành vi thu nhỏ vào system tray. Close window và Quit phải khác nhau nếu tray đang bật: đóng cửa sổ có thể ẩn app nhưng peer vẫn online; Quit thực sự dừng network services. Phải thông báo rõ cho người dùng.

Storage: thư mục nhận file mặc định `downloads/` theo đề; có thể tùy chỉnh ở 2.0 nhưng giữ mặc định cho demo. Không tự chuyển file cũ khi đổi thư mục; file history giữ đường dẫn và xử lý file đã bị xóa. Backup/restore là P2 (hình minh họa vị trí dự kiến), không coi là chức năng đồng bộ tự động.

Network/audio: hiển thị TCP/UDP port, local endpoint khả dụng, lựa chọn microphone/loa, test âm thanh cục bộ nếu triển khai; thay đổi port phải kiểm tra bind và restart service có kiểm soát. Không tự động gửi bản ghi micro ra mạng khi chưa chấp nhận cuộc gọi.

### 4.6. Network Monitor

![Mockup dashboard Network Monitor](assets/05-monitor.png)

Chọn một peer có kết nối, hiển thị RTT application-level, RTT variation, probe timeout, thông lượng payload TX/RX và đồ thị theo thời gian. Có thể bổ sung bộ đếm frame, số chat/file connection, last heartbeat. Các số liệu trong hình là giả lập.

- Mỗi chỉ số có tên, đơn vị, thời điểm mẫu cuối và nguồn đo. Không có mẫu thì hiển thị N/A; dữ liệu cũ được đánh dấu stale.
- Đồ thị rolling window (đề xuất 60 giây), có thể pause hiển thị mà không làm ngừng network thread; dữ liệu đệm có giới hạn. Không gọi đo RTT trên GUI thread.
- Cột RTT là độ trễ PING/PONG ở tầng ứng dụng; không ghi nhãn “TCP RTT” của hệ điều hành. Probe timeout không phải packet loss TCP. Thông lượng payload không bao gồm overhead IP/TCP/UDP.
- Khi truyền file lớn, monitor vẫn cập nhật và chat vẫn hoạt động. Nếu không có transfer, throughput về 0 hoặc N/A theo cách tính đã chọn, không giữ số cũ như số đo mới.

### 4.7. Protocol Inspector

![Mockup màn hình Protocol Inspector](assets/06-inspector.png)

Toolbar: filter transport TCP/UDP, direction TX/RX, peer, frame type, search, pause, clear. Danh sách log gồm timestamp có millisecond, transport, direction, peer/endpoint, loại frame, số byte, preview. Click một dòng để xem chi tiết header/payload, hex UTF-8 của byte thực tế, kết quả parse, lỗi nếu có. Ví dụ `MSG|5|Hello` có 6 byte header, 5 byte payload và 11 byte tổng.

**Phạm vi quan sát:** Inspector được gắn tại các điểm encode/decode/gửi/nhận frame của ứng dụng, không sniff traffic ứng dụng khác. Không tự thấy SYN/ACK, retransmission, TCP segment boundaries, IP header; Wireshark là công cụ độc lập để kiểm tra tầng giao vận. File/audio chỉ log metadata hoặc preview nhỏ có giới hạn, tránh lưu toàn bộ nội dung. Mặc định không log password, token, private key, không ghi chat plaintext ra file log debug; raw preview cần bật có chủ ý.

Pause chỉ đóng băng view (hoặc dừng thu log nếu người dùng chọn rõ), không pause network. Ring buffer tối đa đề xuất 2.000 sự kiện, drop event cũ và báo số đã bỏ qua. Export log đã redact nếu nhóm có thời gian; không xuất database/tài khoản tự động.

### 4.8. Voice Call Window

![Mockup cửa sổ gọi thoại](assets/07-voice.png)

Call UI gồm các trạng thái: idle, outgoing ringing, incoming ringing, connecting, active, ending, ended, failed. Incoming call hiển thị người gọi và nút Accept/Reject; outgoing có Cancel. Active hiển thị thời lượng, avatar, mức âm lượng thực đo, mute/unmute, thiết bị âm thanh, kết thúc. Nếu mất kết nối, cảnh báo và dọn media socket/thread. Chỉ một cuộc gọi 1-1 hoạt động trên mỗi instance trong 2.0.

Chỉ bật microphone sau khi hai bên chấp nhận và media session được khởi tạo; mute dừng gửi âm thanh (hoặc gửi silence frame theo thiết kế, có indicator rõ). Không tự thu âm hoặc lưu bản ghi. Người dùng từ chối quyền microphone thì voice thất bại có thông báo nhưng chat/file vẫn hoạt động.

### 4.9. Bảng hành vi thay thế CLI

| CLI 1.0 | GUI 2.0 |
|---|---|
| `--name` | Local account session, display name |
| `/list` | Sidebar auto-update và danh sách peer online |
| `/chat <name/number>` | Chọn peer theo stable ID |
| Tin nhắn thường | Composer + Send |
| `/send <file>` | Attach dialog / drag-drop |
| `/leave` | Disconnect action; history vẫn còn |
| `/status online/away` | Dropdown trạng thái |
| `/help` | Help/About hoặc tooltip |
| `/quit` | Quit / tray Quit / shutdown |
| `ui.out(text)` | Event có cấu trúc, Qt signal, log; CLI adapter vẫn có thể render text |

## 5. Functional Requirements — yêu cầu chi tiết

Mỗi yêu cầu sau có ID, quy tắc và kết quả kiểm chứng được. Khi triển khai, ghi trạng thái `TODO / IN PROGRESS / PASS / FAIL` vào checklist riêng; không đánh dấu đạt nếu chỉ có mockup.

### 5.1. AUTH — tài khoản cục bộ

| ID | Yêu cầu | Tiêu chí nghiệm thu |
|---|---|---|
| AUTH-01 | Đăng ký username duy nhất **trên thiết bị**; tạo UUID v4; lưu tên hiển thị và salted password hash | Tạo hai tài khoản; username trùng cùng máy bị từ chối; DB không có password thô |
| AUTH-02 | Đăng nhập kiểm tra hash bằng hàm kiểm tra chuyên dụng/constant-time phù hợp; chặn submit lặp | Mật khẩu sai không vào main window; đúng thì load dữ liệu riêng |
| AUTH-03 | Offline login và history | Tắt Wi-Fi; vẫn đăng nhập và mở lịch sử được |
| AUTH-04 | Cách ly hồ sơ theo owner ID | Logout A → login B; không thấy history, file metadata, draft, unread của A |
| AUTH-05 | Định danh ổn định | Đổi display name và IP, cuộc trò chuyện cũ vẫn nhận diện theo ID |
| AUTH-06 | Logout / Quit an toàn | Không còn socket/worker hoạt động thuộc phiên cũ; DB đóng sau khi flush |

Đề xuất validation: username 3–32 ký tự ASCII `[A-Za-z0-9_.-]`, chuẩn hóa lowercase trước khi kiểm tra unique, display name 1–32 Unicode code point, không có dấu `|`, CR/LF hoặc ký tự điều khiển, password tối thiểu 8 ký tự (khuyến khích passphrase dài, cho phép tối đa ít nhất 64 ký tự, không cắt thầm). Giới hạn hợp lý kích thước byte để chống input quá lớn. Không dùng password làm `user_id`, không dùng IP làm primary key.

Phân biệt username (tên đăng nhập local), display name (tên xuất hiện trên LAN), `user_id` (UUID cố định), endpoint (IP + port hiện tại). Hai máy có thể cùng username/display name; không coi tên trùng là cùng người. UUID khác nhau vẫn được hiển thị riêng (có thể thêm IP/ID ngắn), không trộn lịch sử. Nếu phát hiện cùng UUID ở hai endpoint bất thường, hiển thị cảnh báo xung đột, không tự gộp hoặc thay thế identity.

**Giới hạn:** không có tài khoản toàn mạng hoặc reset mật khẩu bằng email. Tài khoản máy A không tự tồn tại trên máy B. Backup/import là phương án chuyển thiết bị P2, không phải sync. Password hash bảo vệ password trước việc đọc trực tiếp, nhưng không mã hóa tin nhắn hay ngăn người có quyền đọc filesystem xem database. Peer trên LAN chưa được xác thực mật mã chỉ bằng UUID.

### 5.2. DISCOVERY — phát hiện và duy trì peer

| ID | Yêu cầu | Tiêu chí nghiệm thu |
|---|---|---|
| DISC-01 | Gửi UDP HELLO mỗi 3 giây, port discovery 9999; gửi ngay khi đổi status | Hai máy cùng LAN tìm thấy nhau mà không nhập IP thủ công |
| DISC-02 | Listener bind và parse datagram, lấy IP từ `recvfrom()`; validate version, ID, port, status, độ dài | Gói rác không làm chết listener; không lấy IP do payload tự khai báo |
| DISC-03 | `last_seen` dùng monotonic clock; timeout quá 10 giây | Peer ngừng broadcast biến khỏi online list trong 10 giây + chu kỳ scan |
| DISC-04 | Phân biệt presence và connection state | Peer `away` vẫn nhận chat; peer online không đồng nghĩa TCP đã kết nối |
| DISC-05 | Cập nhật GUI và known peers | Người mới xuất hiện, người offline chuyển trạng thái; lịch sử không mất |
| DISC-06 | Phát hiện tên/ID trùng và gói của chính mình | Không tự kết nối; hai tên giống nhau vẫn phân biệt được bằng ID |

Dùng `SO_BROADCAST`, `SO_REUSEADDR` theo nền tảng và cấu hình test; bind vào địa chỉ phù hợp. Gói UDP discovery tối đa đề xuất 1.200 byte (không đưa avatar hoặc history vào broadcast). Không tự nhận trạng thái online từ SQLite khi vừa khởi động; trạng thái presence phải đến từ phiên discovery hiện tại. `last_seen` persisted để hiển thị lịch sử là timestamp UTC riêng, không tái sử dụng giá trị monotonic của phiên trước.

### 5.3. CHAT — TCP messaging

| ID | Yêu cầu | Tiêu chí nghiệm thu |
|---|---|---|
| CHAT-01 | Chọn peer theo ID, lấy endpoint từ snapshot, kết nối TCP timeout 3 s | Kết nối đúng cả khi tên hiển thị trùng; peer offline báo lỗi |
| CHAT-02 | Mỗi cặp peer duy trì một kết nối chat hai chiều, receiver độc lập | Hai bên gửi nhiều tin bất kỳ lúc nào; không phải chờ người kia gửi trước |
| CHAT-03 | Framing đúng độ dài byte, hỗ trợ UTF-8, dấu `|`, emoji | Dữ liệu bị split/coalesce vẫn parse đúng; invalid UTF-8/length bị từ chối |
| CHAT-04 | Hỗ trợ nhiều peer và unread | Ba instance chat chéo; chuyển tab không làm mất tin hoặc sai người nhận |
| CHAT-05 | Tránh kết nối trùng khi hai bên cùng connect | Hai bên chọn cùng một connection theo thứ tự ID cố định; socket loser đóng an toàn |
| CHAT-06 | Persist cả tin gửi lẫn tin nhận, ID tin nhắn duy nhất | Thoát và mở lại hai máy, history vẫn còn; cùng message_id không lưu hai lần |
| CHAT-07 | Trạng thái gửi hợp lệ | Chỉ mark `delivered` khi ACK đã lưu đến từ peer; mất ACK thì `unconfirmed`, không đoán thành công |
| CHAT-08 | Disconnect / BYE / EOF | Dọn socket đúng instance, báo GUI; các chat khác vẫn chạy |

Đề xuất giữ `MAX_MSG = 65536` byte nội dung UTF-8, `MAX_FIELD = 255` byte; không truncate tin nhắn hoặc Unicode giữa byte. Message ID tạo trước khi gửi; sender persist `pending` trước I/O, khi `sendall` thành công cập nhật `sent` nếu chưa có ACK (transition không được ghi đè trạng thái delivered đến sớm); receiver commit rồi trả ACK. Nếu DB không lưu được, không trả ACK thành công. ACK bị mất có thể khiến tin đã lưu ở receiver nhưng sender vẫn chưa xác nhận; retry dùng cùng ID và receiver dedupe. Retry thủ công khi peer online; outbox tự động offline là P2. Không đưa dấu Seen vào GUI nếu chưa làm read receipt.

Khi có connection trùng: định danh người mở kết nối; chọn socket có initiator ID nhỏ hơn theo thứ tự byte/UUID canonical. Nếu cùng initiator mở nhiều lần, bổ sung `connection_id` để tie-break nhất quán; cập nhật registry atomically và cleanup theo identity của socket, tránh worker cũ xóa socket mới. Hạn chế mở song song nhiều kết nối từ cùng một phía bằng controller.

> **Bản CLI đã có phần này:** `chat._register()` giữ kết nối do người có **tên** nhỏ hơn mở (cùng người mở lại thì kết nối mới thay kết nối cũ), `chat._drop()` chỉ xóa khỏi `state.chats` nếu socket vẫn là socket hiện hành (`is sock`), có test trong `test_chat.py` mục 4–5. V2 chỉ cần đổi khóa từ tên sang `user_id`, không phải viết lại cơ chế.

### 5.4. FILE — advanced transfer

| ID | Yêu cầu | Tiêu chí nghiệm thu |
|---|---|---|
| FILE-01 | Chọn file, drag/drop, kiểm tra tồn tại/readable ngay | Path sai hoặc thư mục báo lỗi; không crash |
| FILE-02 | Mỗi file kết nối TCP riêng; streaming chunk 65536 byte | Truyền file lớn trong khi chat hai chiều tiếp tục |
| FILE-03 | Header đủ sender/transfer ID, filename, size; kiểm tra giới hạn | Filename nguy hiểm, size sai, header dài bị từ chối; không ghi ngoài download root |
| FILE-04 | File `.part` → đổi tên sau khi nhận đủ; trùng tên không ghi đè | File rỗng hợp lệ; 2 file cùng tên đồng thời vẫn có tên khác nhau |
| FILE-05 | Progress, speed, ETA chính xác và có trạng thái chưa xác nhận | Progress không vượt 100%; không chia 0; completed chỉ sau receiver result |
| FILE-06 | Cancel và xử lý mất kết nối | Hủy từ hai phía, kill peer, disk full; dọn `.part`, GUI vẫn responsive |
| FILE-07 | File history và preview | Mở lại app có metadata; file bị xóa được đánh dấu missing; không tự mở file thực thi |
| FILE-08 | Kiểm thử tính toàn vẹn | SHA-256 file test ở hai máy khớp; không tuyên bố xác thực nội dung bằng hash nếu chưa truyền và kiểm chứng hash |

Kiểm tra filename là basename hợp lệ, loại hoặc từ chối path separator `/`, `\\`, absolute/drive/UNC path, `.`, `..`, tên thiết bị Windows như `CON`/`NUL`, trailing dot/space và ký tự không hợp lệ; kiểm tra path cuối nằm trong thư mục tải xuống, không theo symlink không đáng tin. Tạo partial độc quyền theo transfer ID, lựa chọn tên cuối an toàn không race/overwrite (đặc biệt khi nhận nhiều file cùng lúc). Kiểm tra giới hạn nhận và dung lượng còn lại; đề xuất `MAX_FILE_SIZE = 2 GiB` có cấu hình, không mặc định chấp nhận file không giới hạn; file quá lớn có thông báo rõ. Không mở hoặc giải nén file tự động.

Trong phiên bản 2.0 đề xuất hộp xác nhận Accept/Reject file trước khi gửi payload để tránh nhận file không mong muốn. Đây là phần bổ sung protocol so với CLI. Nếu người nhận từ chối/timeout thì không tạo file hoàn chỉnh. UI không được chặn worker vô hạn; sử dụng request ID và timeout. File sender/receiver có I/O timeout hoặc cơ chế shutdown để cancel ngay cả khi đang block. Dọn partial chỉ thuộc transfer đó. File thành công được xác nhận bằng `FILE_RESULT` trên cùng file socket (chiều ngược); SHA-256 online có thể thêm P2, kiểm thử hash luôn thực hiện cho demo.

### 5.5. PERSONALIZATION — UX

| ID | Yêu cầu | Tiêu chí nghiệm thu |
|---|---|---|
| UX-01 | Avatar/display name, trạng thái | Đổi tên không tạo conversation mới; trạng thái truyền ngay qua HELLO |
| UX-02 | Dark/Light mode | Đổi theme không cần khởi động lại; mở app vẫn giữ lựa chọn |
| UX-03 | Notification desktop và âm thanh | Có tin đến ngoài chat đang xem; tắt tùy chọn thì không báo |
| UX-04 | System tray, show/hide/quit | Thu nhỏ vẫn nhận tin, Quit thật sự ngừng heartbeat |
| UX-05 | Thư mục downloads và file history | Lưu đường dẫn theo tài khoản; báo quyền ghi không hợp lệ |
| UX-06 | Thiết bị âm thanh | Chọn thiết bị khả dụng; thiết bị bị rút có lỗi rõ |

Hỗ trợ thông báo tùy hệ điều hành, fallback in-app nếu tray/notification không khả dụng. Notification mặc định chỉ hiện người gửi/loại sự kiện; preview nội dung có thể bật riêng để tránh lộ thông tin trên màn hình khóa. Avatar remote nếu triển khai được cache theo `avatar_revision` và chỉ fetch theo yêu cầu, giới hạn ảnh nhỏ (ví dụ 256 KiB, tối đa 512×512), decode an toàn, không thực thi file. Nếu chưa đồng bộ avatar, hiển thị initials của peer.

## 6. Persistent Storage — SQLite và quản lý phiên

### 6.1. Thiết kế dữ liệu logic

SQLite nằm trên từng thiết bị; khuyến nghị sử dụng thư mục dữ liệu ứng dụng của hệ điều hành (`QStandardPaths.AppLocalDataLocation`) thay vì commit database vào repo. Khi demo, có thể dùng thư mục data cục bộ theo instance để test hai tài khoản/máy giả lập. `downloads/` vẫn là mặc định theo đề. Tất cả history/metadata có `owner_id` để cách ly tài khoản. Không lưu socket, thread, file handle, monotonic timestamp vào DB.

```mermaid
erDiagram
    USERS ||--o{ KNOWN_PEERS : knows
    USERS ||--o{ MESSAGES : owns
    USERS ||--o{ FILE_TRANSFERS : owns
    USERS ||--o{ CALL_HISTORY : owns
    USERS ||--|| SETTINGS : configures
    KNOWN_PEERS ||--o{ MESSAGES : converses
    KNOWN_PEERS ||--o{ FILE_TRANSFERS : exchanges
    KNOWN_PEERS ||--o{ CALL_HISTORY : calls
```

| Bảng | Trường cốt lõi | Ràng buộc |
|---|---|---|
| `users` | `user_id`, `username`, `password_hash`, `display_name`, `avatar_path`, `created_at` | PK `user_id`, username canonical unique; password hash bao gồm thuật toán, tham số, salt |
| `known_peers` | `owner_id`, `peer_id`, `display_name`, `last_ip`, `last_port`, `last_seen_utc`, `avatar_revision` | PK `(owner_id, peer_id)`; FK owner đến users; tên và endpoint chỉ là metadata |
| `messages` | `owner_id`, `message_id`, `peer_id`, `direction`, `content`, `created_at_utc`, `received_at_utc`, `status`, `is_read` | PK `(owner_id, message_id)`; FK `(owner_id, peer_id)`; index conversation timeline và unread; kiểm tra status/direction |
| `file_transfers` | `owner_id`, `transfer_id`, `peer_id`, `direction`, `filename`, `size_bytes`, `bytes_transferred`, `local_path`, `status`, `created_at`, `finished_at`, `error_code` | PK `(owner_id, transfer_id)`; FK peer; metadata không chứa file bytes |
| `call_history` | `owner_id`, `call_id`, `peer_id`, `direction`, `started_at`, `connected_at`, `ended_at`, `result` | PK `(owner_id, call_id)`; FK peer; không lưu audio |
| `settings` | `owner_id`, `theme`, `download_dir`, `notifications`, `sound`, `tray_enabled`, `audio_input`, `audio_output` | PK/FK owner; default settings rõ ràng |

Các cột trên là thiết kế logic, cần migration SQL cụ thể và constraints trước khi lập trình. Có thể bổ sung `schema_version` bằng `PRAGMA user_version`, bảng conversation nếu cần metadata/draft, cột `error_code` cho message. Timestamp UTC là ISO 8601 hoặc epoch thống nhất toàn dự án. Không phụ thuộc giờ peer để xác nhận thứ tự byte nhận; GUI ưu tiên thời điểm local và tie-break ổn định, hiển thị giờ gửi từ peer nếu cần.

### 6.2. Transaction và threading của DB

- Bật `PRAGMA foreign_keys=ON` trên mỗi connection. Đề xuất WAL + busy timeout và một DB worker queue chuyên ghi; dùng connection thuộc thread sở hữu, không chia sẻ `sqlite3.Connection` tùy tiện giữa threads.
- Repository cung cấp các API như `create_user`, `verify_credentials`, `upsert_peer`, `save_outgoing`, `save_incoming`, `mark_delivered`, `mark_read`, `list_conversations`, `load_messages`, `update_transfer`, `save_settings`. Query dùng parameter binding `?`, không ghép trực tiếp SQL từ input.
- Upsert known peer trước khi insert message/file/call trong transaction tương ứng. Lưu tin nhận trước ACK; dedupe đúng owner, sender và message ID; nếu trùng ID với nội dung khác thì báo protocol error, không ghi đè.
- Không dùng `state.lock` để bao quanh DB I/O; không gửi socket trong transaction. Controller nhận completion event sau commit. Giới hạn queue và có backpressure; nếu DB lỗi/full, không ACK sai.
- Khi GUI load history, truy vấn theo trang (ví dụ 50 tin mỗi lần) và index `(owner_id, peer_id, created_at_utc)`; không load toàn bộ DB vào RAM. Xử lý empty state, DB corruption/migration fail và quyền truy cập bằng thông báo rõ, không tự xóa dữ liệu.
- Trước khi Quit, ngừng nhận job mới, dừng network workers, flush DB queue, đóng connection. Nếu không flush được trong giới hạn, báo lỗi; không hứa đã lưu khi chưa commit.

### 6.3. Password và local session

Chọn một phương án password hashing (scrypt của Python hoặc Argon2id đã kiểm tra dependency), salt random ít nhất 16 byte, lưu thông số thuật toán cùng hash để migrate; benchmark tham số trên thiết bị mục tiêu và không block GUI. Dùng `secrets` để tạo salt; không dùng MD5/SHA-256 đơn lẻ hoặc mã hóa password có thể giải ngược. Khi login thành công, session RAM chứa `owner_id`, display name và session generation ID; không lưu password trong session. Không gửi password/hash qua UDP/TCP. Giới hạn login thử liên tục ở mức UI/local service; không xem đây là security boundary chống người có quyền toàn bộ máy.

### 6.4. Vòng đời một tin nhắn

```mermaid
sequenceDiagram
    participant A as GUI A
    participant DA as SQLite A
    participant NA as Network A
    participant NB as Network B
    participant DB as SQLite B
    participant B as GUI B
    A->>DA: Tạo message_id, lưu pending
    DA-->>A: Commit OK
    A->>NA: Gửi MSG2
    NA->>NB: TCP frame
    NB->>DB: Validate, dedupe, commit
    DB-->>NB: Commit OK
    NB-->>B: message_received event
    NB->>NA: ACK2 message_id
    NA->>DA: Mark delivered
    DA-->>A: Cập nhật bubble
```

`pending` là chưa gửi/đang chờ, `sent` là dữ liệu được chuyển cho socket, `delivered` là ứng dụng peer đã xác nhận lưu; `unconfirmed` là chưa biết peer đã lưu hay chưa; `failed` là gửi thất bại đã biết. Không có trạng thái `seen` trong baseline. Khi restart, các tin đang pending/sent không còn worker tương ứng được đổi sang trạng thái phục hồi thích hợp (unconfirmed hoặc failed tùy giai đoạn), không tự động mark delivered.

## 7. Network Monitor, Inspector và Voice — đặc tả kỹ thuật

### 7.1. Network Monitor (MON-01)

**RTT application-level:** gửi `PING2|probe_id|` trên chat TCP connection, lưu monotonic send time; receiver trả `PONG2|probe_id|` ngay qua đường gửi frame đã serialize. Khi nhận PONG khớp ID, tính `RTT_ms = (t_receive - t_send) * 1000`. Mặc định probe 1 lần/giây cho peer đang được monitor, timeout 3 giây, rolling 20 probe hoàn tất; tham số đề xuất, có thể điều chỉnh. Không chạy một thread cho mỗi probe. Bỏ probe cũ/không khớp hoặc từ connection cũ, không dùng đồng hồ peer để trừ thời gian.

**RTT variation:** trung bình `abs(rtt[i] - rtt[i-1])` của các mẫu RTT hợp lệ liên tiếp trong cửa sổ; hiển thị N/A nếu ít hơn hai mẫu. Đây là chỉ số biến động RTT của ứng dụng, không phải jitter RTP chuẩn.

**Probe timeout (%):** `100 * timed_out / (completed_success + timed_out)`; không tính probe đang chờ; N/A nếu chưa có probe hoàn tất. Không gọi đó là TCP packet loss.

**Throughput:** `8 * delta_payload_bytes / delta_seconds / 1_000_000` Mb/s; tốc độ file `delta_bytes / delta_seconds / 1_000_000` MB/s (decimal). Nếu dùng MiB/s phải chia 1.048.576 và ghi rõ đơn vị. Đo riêng TX/RX, file/chat/audio; tổng hợp theo peer hoặc toàn app. Lượng file đã gửi tại sender có thể mới vào TCP buffer; chỉ số RX tại receiver phản ánh byte nhận thực tế ở ứng dụng. Không đếm header hoặc retransmission thành payload throughput; Wireshark có thể cho kết quả khác vì đo ở tầng khác.

**ETA:** `remaining_bytes / smoothed_speed_Bps` nếu speed > 0; dùng moving average/EMA để giảm dao động; không áp dụng cho queued hoặc failed. Khi size = 0, tiến độ 100% sau completion. UI cập nhật mẫu theo timer 250 ms đến 1 giây, lưu ring buffer giới hạn (ví dụ 60–120 mẫu) và dùng lock ngắn riêng cho counters.

| ID | Kiểm chứng |
|---|---|
| MON-01 | PING/PONG trả đúng ID, RTT dương, timeout khi peer dừng |
| MON-02 | Đo throughput bằng file kích thước biết trước, so với byte/time và Wireshark ở mức phù hợp |
| MON-03 | Không có mẫu hiển thị N/A; ngắt peer làm kết thúc probe và không rò timer |
| MON-04 | Truyền file + chat + monitor cùng lúc không làm GUI freeze |

### 7.2. Protocol Inspector (INS-01)

Event schema gợi ý: `event_id`, `session_id`, `timestamp_utc`, `transport`, `direction`, `peer_id`, `local_endpoint`, `remote_endpoint`, `connection_id`, `frame_type`, `header_bytes`, `payload_bytes`, `preview_hex`, `parse_status`, `error_code`. Với UDP discovery, địa chỉ đích có thể broadcast; endpoint local/remote chỉ ghi khi biết. Event không chứa password, hash password, key, audio raw hoặc file raw. Payload tin nhắn mặc định redacted; raw preview debug giới hạn ví dụ 256 byte và không mặc định xuất ra disk.

Hook tại protocol encoder/decoder hoặc wrapper send/receive theo frame hoàn chỉnh, không log một lần `recv()` như một frame hoàn chỉnh. Log lỗi parse có byte count/loại lỗi và preview an toàn. Với file, ghi header, progress theo interval và result; với audio, chỉ aggregate packet stats và một số metadata lấy mẫu, không log mọi datagram liên tục. Dùng bounded queue/ring buffer; nếu đầy drop log cũ hoặc sample, tăng dropped count; tuyệt đối không block network path vì Inspector.

| ID | Kiểm chứng |
|---|---|
| INS-01 | Quan sát HELLO, HI, MSG, BYE, FILE và PING/PONG đúng hướng, đúng transport |
| INS-02 | Lọc theo peer/transport/type; pause không ảnh hưởng chat |
| INS-03 | Header/payload length và hex của UTF-8 đúng; giới hạn preview hoạt động |
| INS-04 | Log flood không tăng bộ nhớ không giới hạn, không lộ dữ liệu nhạy cảm mặc định |

### 7.3. Voice Chat (VOICE-01)

**Phạm vi:** voice 1-1 trong cùng LAN, không relay, không video, không conference, không ghi âm. Dùng TCP signaling đáng tin cậy để thương lượng cuộc gọi và UDP unicast để truyền audio real-time. Để giảm rủi ro dependency, MVP sử dụng PCM mono 16-bit, 16 kHz, frame 20 ms (320 sample, 640 byte); bitrate payload một chiều `16_000 × 16 = 256_000 bit/s` (256 kb/s), không tính header. Khi hai bên hỗ trợ codec Opus và cài đặt đã được kiểm chứng, có thể thêm capability negotiation (P2), không bắt buộc cho voice baseline. Không gửi audio packet quá MTU thông thường; giới hạn datagram 1.200 byte và kiểm tra kích thước thật.

**Luồng signaling:** người gọi tạo `call_id`, bind UDP media socket port khả dụng trước khi mời; `CALL_OFFER` gửi ID + port + audio format. Người nhận hiển thị incoming, bind media socket nếu Accept rồi `CALL_ACCEPT` có port/format. `CALL_REJECT`, `CALL_CANCEL`, `CALL_END`, `CALL_BUSY` kết thúc phiên tương ứng. Ring timeout đề xuất 30 giây. Nếu hai bên cùng gọi, áp dụng quy tắc ID cố định hoặc trả BUSY nhất quán; không mở hai session. Media IP lấy từ peer TCP endpoint đã liên hệ, không tin IP tùy ý từ payload. Không bắt đầu gửi mic trước khi accept.

```mermaid
sequenceDiagram
    participant A as Caller A
    participant B as Callee B
    A->>B: TCP CALL_OFFER (call_id, UDP port A, format)
    B-->>B: Hiện Incoming call, người dùng Accept
    B->>A: TCP CALL_ACCEPT (call_id, UDP port B, format)
    par Audio A to B
        A-->>B: UDP audio (seq, timestamp, payload)
    and Audio B to A
        B-->>A: UDP audio (seq, timestamp, payload)
    end
    A->>B: TCP CALL_END
    A-->>A: Stop mic, close UDP socket
    B-->>B: Stop mic, close UDP socket
```

**Pipeline audio:** microphone callback → bounded capture queue → packetizer/encoder → UDP `sendto` → LAN → UDP `recvfrom` → validate + jitter buffer → decoder → playback queue → loa. Audio callback không làm network I/O hoặc lock dài. Audio worker drop frame quá cũ khi queue đầy thay vì tích lũy độ trễ vô hạn. Dùng headphone khi demo để hạn chế echo; acoustic echo cancellation không thuộc phạm vi baseline.

**Datagram format đề xuất:** binary network byte order, magic 2 byte, version 1 byte, type 1 byte, call UUID 16 byte, sequence uint32 4 byte, sample timestamp uint32 4 byte, payload length uint16 2 byte, PCM payload 640 byte. Tổng 30 byte header + 640 byte payload = 670 byte UDP payload. Quy định PCM little-endian signed int16, mono, 16 kHz, 20 ms. Header network byte order khác với sample endian đã quy định. Sequence tăng mỗi frame (wrap modulo 2^32); timestamp tăng theo số sample (320). Validate magic/version/length/call_id/source endpoint, không chấp nhận datagram từ cuộc gọi cũ; endpoint validation không thay thế xác thực mật mã.

**Jitter buffer:** đề xuất prebuffer 3 frame (60 ms), giới hạn ví dụ 10 frame (200 ms), phát theo lịch sample. Giữ packet đến lệch thứ tự trong cửa sổ; bỏ duplicate/late packet; khi frame đến hạn nhưng thiếu thì phát silence (hoặc PLC nếu codec hỗ trợ), không yêu cầu TCP retransmit audio. Tỷ lệ loss ước tính tính trên frame dự kiến đã đến hạn phát nhưng thiếu, không đếm ngay khoảng trống seq khi packet còn có thể đến; ghi riêng late/drop/duplicate nếu đủ dữ liệu. Không coi ước tính này là loss ở link layer. Mute có thể gửi silence có sequence liên tục để không bị hiểu nhầm là mất kết nối; hiển thị trạng thái mute rõ.

**Dừng cuộc gọi:** khi end/reject/timeout/peer crash hoặc TCP signaling disconnect, set stop event, ngừng capture/playback, đóng media socket, join workers có giới hạn, lưu call metadata, trả GUI về trạng thái ended. Có watchdog media timeout (ví dụ 5 giây không có media khi active; nếu mute thì vẫn gửi silence/keepalive); không dựa chỉ vào heartbeat discovery để quyết định cuộc gọi. Một worker audio lỗi không được làm chết chat service.

| ID | Kiểm chứng |
|---|---|
| VOICE-01 | Hai máy gọi, accept/reject/cancel/end đúng; không truyền mic trước accept |
| VOICE-02 | Nghe được hai chiều bằng UDP, mute có hiệu lực, không lưu audio |
| VOICE-03 | Mất gói, đảo thứ tự mô phỏng; jitter buffer không treo, mất gói không retry TCP |
| VOICE-04 | Peer kill app, rút microphone, mất mạng: call kết thúc có thông báo |
| VOICE-05 | Chat và truyền file vẫn hoạt động trong lúc gọi; UI không bị block |

## 8. Application Protocol 2.0 — thiết kế dự kiến

> Đây là đề xuất để nhóm thống nhất, không thay đổi âm thầm `CONTRACT.md`. Protocol 1.0 (HELLO, HI, MSG, BYE, FILE) đang được giữ trong bản CLI đối chứng. V2 khác format, cần nâng cấp cả hai peer; không giả định tương thích ngược. Nếu cần hỗ trợ V1/V2 đồng thời, phải có parser/version negotiation riêng và test, ngoài baseline 2.0.

### 8.1. Quy tắc chung

Giữ framing kiểu delimiter + byte length như CLI. Header UTF-8/ASCII tùy trường, kết thúc bằng `|`; field tối đa 255 byte, không có `|`, CR/LF, control char; numeric field chỉ ASCII decimal, range hợp lệ; payload đọc theo length, không tìm dấu `|`. TCP `recv_exact(n)` loop đến đủ; `b''` khi chưa đủ là connection closed. UTF-8 strict decode với text; bytes thô của file/audio không decode text. `MAX_MSG` là số byte content, không phải số ký tự; `MAX_FRAME_PAYLOAD` có thể riêng cho metadata nếu thêm JSON. Dùng UUID canonical lowercase cho ID, phiên bản/capability rõ ràng. Không gọi parser trên acceptor thread.

### 8.2. Frame catalog (đề xuất tối thiểu)

Ký hiệu `<...>` là placeholder; không gửi dấu ngoặc nhọn. Dấu `|` cuối header được gửi thực. Kích thước field và numeric limits phải kiểm tra hai đầu. Đây là wire spec khởi điểm, không phải toàn bộ contract (còn cần quy định state machine, reason code và timeout chi tiết).

```text
UDP discovery (một datagram, UTF-8):
HELLO2|<user_id>|<display_name>|<tcp_port>|<status>|<capabilities>

TCP chat connection — frame đầu:
HI2|<user_id>|<display_name>|<connection_id>|

TCP chat — hai chiều:
MSG2|<message_id>|<length>|<length byte UTF-8>
ACK2|<message_id>|
BYE2|
PING2|<probe_id>|
PONG2|<probe_id>|

TCP file connection — frame đầu:
FILE2|<sender_id>|<transfer_id>|<filename>|<size>|
Receiver -> Sender: FILE_ACCEPT2|<transfer_id>|  hoặc FILE_REJECT2|<transfer_id>|<reason>|
Sender -> Receiver: đúng <size> byte file thô (không có delimiter)
Receiver -> Sender: FILE_RESULT2|<transfer_id>|<status>|<reason>|

TCP chat — call signaling:
CALL_OFFER2|<call_id>|<udp_port>|<format>|
CALL_ACCEPT2|<call_id>|<udp_port>|<format>|
CALL_REJECT2|<call_id>|<reason>|
CALL_BUSY2|<call_id>|
CALL_CANCEL2|<call_id>|
CALL_END2|<call_id>|<reason>|

UDP media:
<binary header: magic/version/type/call_id/seq/timestamp/length><audio bytes>
```

`capabilities` là danh sách token ASCII ngắn phân cách dấu phẩy, ví dụ `chat,file,monitor,voice`; status `online/away`; format baseline `pcm16le-16000-mono-20ms`; reason code ngắn enum (`ok`, `rejected`, `busy`, `timeout`, `cancelled`, `io_error`, `invalid`, `unsupported`). `FILE_RESULT2` status `ok/error`; nếu kết nối đã đứt thì có thể không gửi result được, sender phải xử lý unconfirmed. Giai đoạn file payload không xen thêm frame điều khiển vào stream dữ liệu; cancel bằng shutdown/close ở baseline. Nếu muốn metadata avatar remote, cần thêm `PROFILE_REQ2`/`PROFILE_DATA2` với length giới hạn và định dạng ảnh rõ; chưa nằm trong catalog tối thiểu.

### 8.3. Handshake, identity và routing

Với connection chat được mở chủ động, sender gửi `HI2`, receiver đọc ID và connection ID, sau đó xác nhận thông tin bản thân bằng `HI2` phản hồi dùng cùng connection ID trước khi hai bên nhận `MSG2`. Initiator so khớp ID kỳ vọng từ discovery; receiver kiểm tra ID không phải self, không xung đột bất thường, và có thể yêu cầu người dùng xác nhận peer mới. Việc kiểm tra ID chỉ ngăn nhầm lẫn thông thường, không chứng minh identity chống giả mạo. File worker xác định sender theo ID/endpoint và UI confirmation; không tự tin chỉ vì sender tự khai ID. Cả hai loại cần deadline cho header đầu tiên để kết nối im lặng không giữ worker mãi. Bản CLI **đã có**: worker đặt `HEADER_TIMEOUT = 10` giây trước khi đọc trường đầu (`chat._worker`), acceptor không đọc header mà giao ngay cho worker (test "kết nối im lặng không làm treo server" trong `test_chat.py` mục 9). V2 có thể giữ 10 giây hoặc giảm còn 5 giây. Sau handshake, timeout/heartbeat và shutdown policy tùy loại kết nối.

Worker đọc trường đầu: `HI2` → ChatService; `FILE2` → FileTransferService; loại khác hoặc version unsupported → đóng connection và log lỗi. Chat connection chỉ nhận frame chat/control đã đăng ký; file connection không nhận MSG2. Mỗi connected socket có một reader duy nhất và một writer queue/lock riêng serialize **toàn bộ frame** (MSG, ACK, PING/PONG, call signaling) để không bị xen byte. `state.lock` không thay thế send serialization. (Bản CLI chưa cần writer lock vì chỉ thread chính gửi trên socket chat: `send_text`, `leave`, `close_all`; receiver chỉ đọc. Từ khi receiver phải tự trả `ACK2`/`PONG2` thì mới bắt buộc có lock gửi riêng cho mỗi socket.) Không gửi frame dài hơn giới hạn; không tin length âm, dấu cộng, Unicode digit hoặc vượt cap (bản CLI đã kiểm tra: `protocol.read_size` dùng `isascii()` + `isdecimal()`). Lỗi parse không làm crash main thread; dọn đúng socket và không để frame sau bị đọc sai ranh giới.

### 8.4. Ports và thông số

| Tên | Giá trị | Nguồn / ghi chú |
|---|---:|---|
| `UDP_PORT` | 9999 | CONTRACT 1.0 / đề bài |
| `BROADCAST_INTERVAL` | 3 s | Đề bài |
| `PEER_TIMEOUT` | 10 s | Đề bài; scan interval riêng |
| `DEFAULT_TCP_PORT` | 5000 | CONTRACT 1.0 |
| `MAX_FIELD` | 255 B | CONTRACT 1.0 |
| `MAX_MSG` | 65536 B | CONTRACT 1.0 |
| `CHUNK` | 65536 B | CONTRACT 1.0 |
| `CONNECT_TIMEOUT` | 3 s | CONTRACT 1.0 |
| `DOWNLOAD_DIR` | `downloads/` | Đề bài |
| `HANDSHAKE_TIMEOUT` | 5 s | Đề xuất 2.0 (CLI đang dùng `chat.HEADER_TIMEOUT = 10` s) |
| `MAX_FILE_SIZE` | 2 GiB | Đề xuất, cấu hình |
| `PROBE_INTERVAL` / `PROBE_TIMEOUT` | 1 s / 3 s | Đề xuất monitor |
| `CALL_RING_TIMEOUT` | 30 s | Đề xuất voice |
| `MEDIA_IDLE_TIMEOUT` | 5 s | Đề xuất voice |
| `AUDIO_FRAME_MS` | 20 ms | Đề xuất voice |
| `MAX_UDP_DATAGRAM` | 1200 B | Đề xuất discovery/audio |
| `MAX_INSPECTOR_EVENTS` | 2000 | Đề xuất giới hạn RAM |

Cổng voice là UDP socket bind port động (`bind((ip, 0))` hoặc cổng media cấu hình nếu cần), truyền port thực qua signaling, **không** dùng chung UDP discovery port 9999. Các peer trên máy khác nhau có thể cùng TCP 5000; nhiều instance cùng máy phải chọn TCP port khác nhau. Khi test loopback, broadcast `127.255.255.255` theo đề/contract. Trên Windows 11 điều này **đã chạy được** với bản CLI: `discovery.py` bật `SO_REUSEADDR` trên socket UDP 9999 nên nhiều instance cùng nhận broadcast (đã thử 2 instance `--port 5001/5002`). Không sửa giao thức chỉ để che hạn chế môi trường.

## 9. Thread Model, State Management và Event Bridge

### 9.1. Thread model đề xuất

| Thread / task | Trách nhiệm | Chờ gì | Lifecycle |
|---|---|---|---|
| GUI Main | Qt event loop, widget updates, input | Qt events | Toàn bộ app |
| DB Worker | Migration/query/write qua queue | Database jobs | App/session có quản lý |
| UDP Broadcaster | HELLO và status | Timer/stop event | Sau login đến logout |
| UDP Listener | Parse discovery, cập nhật state | `recvfrom()` | Sau login đến logout |
| Timeout Checker | Quét peer expiry | Timer/stop event | Sau login đến logout |
| TCP Acceptor | Nhận socket và giao worker | `accept()` | Sau login đến logout |
| Connection Worker | Parse HI2/FILE2, đọc frame/stream | Socket I/O | Mỗi incoming connection |
| Chat Receiver | Đọc frame chat/control | Connected socket | Mỗi chat đang hoạt động |
| Chat Writer | Serialize frame gửi (có thể dùng queue hoặc send lock + network task) | Send queue / I/O | Theo connection/task |
| File Sender | Streaming file + wait result | File/socket I/O | Mỗi transfer |
| File Receiver | Ghi partial, progress, result | Socket/file I/O | Mỗi transfer; có thể chính là worker acceptor đã phân loại |
| Monitor Scheduler | Probe và sample counters | Timer/stop event | Khi monitor chạy |
| Audio Capture / Send | Queue PCM, packetize và send UDP | Audio queue | Mỗi active call |
| Audio Receive / Playback | Nhận, jitter buffer, phát | UDP/audio timer | Mỗi active call |

Đây là **thread model logic**: không buộc mỗi hàng luôn là một OS thread riêng. Incoming chat worker có thể tiếp tục làm receiver sau handshake, file worker có thể trực tiếp làm receiver; thư viện audio có callback/thread nội bộ. Dùng số lượng connection/transfer/queue giới hạn cấu hình, ví dụ 32 chat/handshake workers và 4 transfer đồng thời mỗi instance, từ chối có thông báo khi quá tải; không tạo thread không giới hạn từ dữ liệu mạng. Acceptor không đọc header hoặc chờ UI. GUI không gọi `join()` dài, `recv()`, `sendall()`, password hash hay connect trên event loop.

### 9.2. Runtime state và dữ liệu persisted

| State runtime | Ý nghĩa | Dữ liệu lưu lâu dài tương ứng |
|---|---|---|
| `session` | owner ID, generation, display name, endpoint, status | `users`, `settings` |
| `peers` | UUID → snapshot IP/port/status/last_seen monotonic | `known_peers` metadata |
| `chats` | UUID → connection entry/socket + initiator/connection ID | Không lưu socket |
| `current_peer_id` | Conversation đang xem | Có thể lưu last selected nếu cần |
| `unread` | Cache unread đang hiển thị | `messages.is_read` là nguồn durable |
| `active_transfers` | Transfer ID → state, counters, stop event | `file_transfers` |
| `active_call` | Call ID, state, media endpoint, counters | `call_history` |
| `monitor_samples` | Rolling buffer | RAM, không bắt buộc persist |
| `inspector_events` | Bounded ring buffer | RAM; export log redacted tùy chọn |

Quy ước gốc dùng một `state.lock` bảo vệ dữ liệu chung. Giữ nguyên nguyên tắc: truy cập snapshot/update ngắn trong lock; không I/O hoặc emit signal/UI khi giữ lock. V2 có thể có lock chuyên biệt cho writer, metrics, queue vì các đối tượng mới có trách nhiệm riêng; mọi thay đổi contract lock phải được nhóm thống nhất. Không acquire lồng các lock nếu không có thứ tự rõ; ưu tiên lấy snapshot immutable rồi thả lock. Shallow copy chỉ bảo vệ map ngoài, cần copy nested entry nếu còn mutate ở thread khác. Không serialize socket object vào DB.

### 9.3. Event Bridge

```mermaid
sequenceDiagram
    participant W as Network Worker
    participant S as Runtime State
    participant D as DB Worker
    participant E as Qt Event Bridge
    participant G as GUI Main Thread
    W->>S: Update snapshot trong lock ngắn
    W->>D: Submit persistence job
    D-->>W: Commit result
    W->>E: Emit event có session_id và payload
    E-->>G: Queued signal
    G->>G: Kiểm tra session và update widget
```

Các worker phát event với kiểu dữ liệu rõ, không phụ thuộc widget. GUI có thể dùng QObject bridge với queued connection để nhận event trên main thread; CLI adapter có thể tiếp tục render text để debug. Không parse chuỗi `ui.out()` làm API lâu dài vì mất ngữ nghĩa và khó quản lý state.

| Event | Payload tối thiểu | GUI phản hồi |
|---|---|---|
| `peer_upserted` / `peer_offline` | peer_id, snapshot | Cập nhật sidebar |
| `connection_changed` | peer_id, connection_id, status, error | Header/Retry |
| `message_received` | owner_id, peer_id, message_id, content, timestamp | Bubble, unread, notification |
| `message_status_changed` | message_id, status | Trạng thái bubble |
| `transfer_updated` | transfer_id, bytes, total, state, speed | File Center / card |
| `call_state_changed` | call_id, peer_id, state, reason | Call dialog/window |
| `monitor_sample` | peer_id, measured_at, counters | Charts |
| `protocol_event` | event metadata | Inspector |
| `service_error` | service, code, safe message | Toast/dialog/status bar |

Mỗi event gắn `session_generation` để bỏ qua event trễ sau logout. Controller serialize command liên quan đến một peer, nhận task result asynchronous và có thể hủy. Không để GUI tự suy ra trạng thái từ một log text. Các thao tác đóng socket phải idempotent và dọn đúng connection hiện tại.

### 9.4. Shutdown / logout

1. GUI chuyển sang trạng thái stopping, disable thao tác gửi mới, hỏi xác nhận nếu còn transfer/call.
2. Ngừng discovery broadcaster (không còn HELLO), stop nhận kết nối mới; gửi BYE/CALL_END best-effort trong deadline, không chờ vô hạn.
3. Set stop event cho workers, shutdown/close socket để đánh thức blocking I/O, stop microphone/playback, hủy file và xử lý partial.
4. Join workers có giới hạn ở shutdown coordinator ngoài GUI thread; worker tự dọn tài nguyên trong `finally`. Nếu quá hạn, log và xử lý fail-safe; không để session cũ tiếp tục ghi dữ liệu của session mới.
5. Flush pending DB jobs, close DB connection theo ownership, invalidate session generation và xóa runtime state.
6. Logout quay lại login; Quit đóng Qt event loop. Đóng cửa sổ xuống tray không phải shutdown.

## 10. Cấu trúc repository đề xuất

Cấu trúc mới tách UI/network/storage để dễ mở rộng; khác với quy ước phẳng của CONTRACT cũ. Giữ tag CLI 1.0 trước khi refactor. Tên package có thể điều chỉnh khi nhóm thống nhất, không tự ý đổi toàn bộ import trong một PR.

```text
LANLink/
├── README.md
├── requirements.txt
├── .gitignore
├── pyproject.toml                   # tùy chọn: package/config/test
├── src/
│   └── lanlink/
│       ├── __init__.py
│       ├── __main__.py               # python -m lanlink (sau cài package)
│       ├── app.py                    # bootstrap Qt, lifecycle
│       ├── config.py                 # constants/defaults, port, limits
│       ├── core/
│       │   ├── __init__.py
│       │   ├── state.py
│       │   ├── protocol.py           # encode/decode, framing, errors
│       │   ├── discovery.py
│       │   ├── chat.py
│       │   ├── filetransfer.py
│       │   ├── voice.py
│       │   └── transport.py          # optional socket/writer helpers
│       ├── services/
│       │   ├── __init__.py
│       │   ├── auth_service.py
│       │   ├── session_controller.py
│       │   ├── monitor_service.py
│       │   ├── inspector_service.py
│       │   └── event_bus.py
│       ├── storage/
│       │   ├── __init__.py
│       │   ├── database.py
│       │   ├── migrations/
│       │   ├── repositories.py
│       │   └── db_worker.py
│       ├── gui/
│       │   ├── __init__.py
│       │   ├── login_window.py
│       │   ├── main_window.py
│       │   ├── chat_view.py
│       │   ├── transfer_view.py
│       │   ├── monitor_view.py
│       │   ├── inspector_view.py
│       │   ├── call_window.py
│       │   ├── settings_view.py
│       │   ├── bridge.py
│       │   ├── widgets/
│       │   └── themes/
│       └── cli.py                    # optional adapter/debug
├── tests/
│   ├── unit/
│   ├── integration/
│   └── manual_checklist.md
├── docs/
│   ├── CONTRACT_V2.md
│   ├── LANLink_2.0_SCOPE.md
│   ├── assets/                      # mockup trong tài liệu
│   ├── report/
│   └── wireshark/
└── downloads/                       # runtime, gitignore
```

Không có `server/` triển khai tập trung. Database, user assets, file downloads, partial, log raw và secret không commit. Nếu package hóa theo `src/` layout, phải có hướng dẫn cài editable hoặc lệnh khởi chạy đúng (ví dụ `pip install -e .` rồi `python -m lanlink --port 5000`); nếu chưa package hóa thì giữ entry point rõ, không đưa lệnh README chưa chạy thử.

### 10.1. Mapping từ code cũ sang code mới

| CLI hiện tại (đã đọc source `109f8fa`) | Đang có gì | Hướng migration |
|---|---|---|
| `lanchat.py` (Hoàng) | `parse_args`, `handle(line)` ánh xạ lệnh → hàm, `main()` gộp khởi động + vòng lặp; bắt mọi exception trong vòng lặp | Tách phần khởi động ra hàm riêng để GUI dùng lại; CLI giữ nguyên |
| `ui.py` (Hoàng) | `out()` có `_print_lock`, `read_line()`, `console()` = `patch_stdout()` | Mọi module gọi `ui.out(...)` lúc chạy (CONTRACT §0 quy tắc 1) nên GUI gán lại `ui.out` được ngay, không cần sửa module khác. Structured events là bước sau |
| `state.py` (cả nhóm) | Hằng số §1 + `lock`, `me`, `peers` (khóa = **tên**), `last_list`, `chats`, `history` (list chuỗi `"[tên] nội dung"`), `unread`, `current` | Đổi khóa sang `user_id` chỉ khi làm UUID; `history` chuỗi không đủ cho bubble trái/phải và timestamp → cần dạng có cấu trúc |
| `discovery.py` (Hoàng) | HELLO 3 s, listener `SO_REUSEADDR`, quét timeout 10 s, `last_seen` dùng `time.time()` (chưa phải monotonic), chọn IP đúng subnet khi máy có nhiều card mạng, `get_peer` theo tên hoặc số | Giữ; đổi sang `time.monotonic()` (DISC-03); thêm báo online/offline cho GUI |
| `protocol.py` (Huy) | `recv_exact`, `read_until_bar` (giới hạn `MAX_FIELD`), `read_size` (chỉ chữ số ASCII), `send_hi/msg/bye`, `read_chat_frame` (frame lạ → `ProtocolError`) | Giữ helper; thêm frame mới. Lưu ý frame lạ đang làm **đóng kết nối**, nên peer cũ không nói chuyện được với peer có frame mới |
| `chat.py` (Huy) | acceptor → worker (header timeout 10 s) → receiver mỗi peer; quy tắc kết nối trùng (`_register`), dọn theo identity socket (`_drop`), unread, `open_chat/send_text/leave/close_all/get_current` | Giữ; thêm lock gửi khi receiver cần tự gửi (ACK/PONG); thêm hook cho Inspector |
| `filetransfer.py` (Nam) | Mỗi file 1 kết nối TCP + thread gửi; header `FILE\|người gửi\|tên\|size\|`; ghi `recv-*.part` rồi `os.replace`; tên trùng → `a (1).txt` dưới lock; lỗi → xóa `.part`; chỉ lấy basename; tiến độ in mỗi 10 % qua `ui.out` | Chưa có: giới hạn size thật (đang `1 << 40`), lọc tên thiết bị Windows (`CON`, `NUL`), hủy, tốc độ/ETA, xác nhận nhận xong (`FILE_RESULT`), hỏi Accept/Reject |
| `test_*.py` | 4 file test chạy bằng `python src/test_x.py`, không dùng pytest | Giữ làm regression; chạy lại sau mỗi PR |

Bảng trên đã đối chiếu với source thực tế; trước khi chốt API nội bộ cho V2 vẫn cần chủ của từng file xác nhận.

## 11. Non-functional Requirements và bảo mật

| ID | Yêu cầu | Mục tiêu / cách xác minh |
|---|---|---|
| NFR-01 | Responsiveness | UI vẫn nhập/chuyển tab/scroll trong khi transfer/voice; đo/test trên máy mục tiêu, không gọi I/O dài trên GUI thread |
| NFR-02 | Memory bounded | File streaming; queue/log/chart/jitter buffer có giới hạn; test file lớn và nhiều sự kiện |
| NFR-03 | Stability | Peer crash, lỗi parser, DB lỗi, disk full, port conflict không làm app crash; tài nguyên được dọn |
| NFR-04 | Persistence | Dữ liệu commit còn sau restart; phân biệt trạng thái pending/failed/unconfirmed; DB migration không tự xóa history |
| NFR-05 | Compatibility | Demo trên hai máy cùng LAN; Windows firewall/audio/IME; test nhiều instance nếu nền tảng hỗ trợ |
| NFR-06 | Maintainability | Module boundaries, API contract, type hints, test regression, code review; không circular imports khó kiểm soát |
| NFR-07 | Usability | Nhãn trạng thái, tooltips, keyboard focus, theme, màn hình resize; lỗi cụ thể và hướng dẫn khắc phục |
| NFR-08 | Privacy | Không thu âm trước accept; không log password, không ghi raw chat/file/audio mặc định; local account isolation |
| NFR-09 | Offline-first | Login, history, settings hoạt động không cần Wi-Fi/Internet; network feature báo trạng thái rõ |
| NFR-10 | Observability | Metrics và inspector có giới hạn/timestamp/units; phân biệt application-layer vs packet capture |

Các mục tiêu định lượng (gợi ý, cần đo để chốt): cập nhật GUI khoảng 4–5 lần/s cho progress/chart; peer offline trong 10 giây + scan interval; 3 peer hoạt động đồng thời và truyền file ≥100 MB trong demo test nếu máy/disk cho phép; voice không tích lũy buffer vượt cap. Không cam kết mức RTT, bitrate thực hay chất lượng âm thanh trước khi đo trên Wi-Fi thực tế.

### 11.1. Threat model

Baseline 2.0 phục vụ demo trong LAN được tin cậy có sự đồng ý của người tham gia. UDP HELLO, HI2 và sender ID có thể bị giả mạo; password local không xác thực peer từ xa; raw TCP/UDP có thể bị quan sát hoặc sửa bởi bên có khả năng can thiệp mạng. SQLite mặc định không mã hóa. Không dùng ứng dụng baseline cho thông tin nhạy cảm hoặc LAN không tin cậy. Không quảng bá “private”, “secure” hay “encrypted” như một cam kết kỹ thuật khi chưa có cơ chế tương ứng.

Biện pháp bắt buộc: validate input/length/version/ID, hạn chế connection và file size, handshake timeout, reject file/call không mong muốn, path traversal protection, SQL parameter binding, password hashing, không tự mở file, không lưu secret/log nhạy cảm, cleanup khi lỗi. Chỉ lắng nghe cổng cần thiết trên mạng phù hợp; hướng dẫn firewall cho profile private, không yêu cầu tắt firewall toàn hệ thống.

Nâng cấp P2 nếu tiếp tục dùng ngoài demo: key pair cục bộ cho mỗi user, fingerprint/TOFU hoặc xác minh out-of-band, challenge-response với nonce chống replay, transport authenticated encryption/TLS có trust policy rõ, audio media bảo mật phù hợp. Khi đó `user_id` phải liên kết với key/trust record; key private phải được bảo vệ bằng cơ chế lưu trữ phù hợp. Không tự phát minh thuật toán crypto. Backup/restore chứa dữ liệu cá nhân và có thể cả identity key; cần mã hóa/bảo vệ, xác minh checksum/version, tránh import trùng ID trên nhiều máy đang online. Không coi SHA-256 file đơn lẻ là chứng minh người gửi.

## 12. Kế hoạch triển khai và phân công đề xuất

Mục tiêu là giữ bản CLI chạy được và xây dựng từng lát cắt end-to-end có thể test. Các giai đoạn dưới đây là dependency order, không phải lịch ngày cố định hoặc cam kết thời gian.

| Milestone | Deliverable | Điều kiện chuyển tiếp |
|---|---|---|
| M0 — Baseline | Tag/branch CLI 1.0, chạy regression, kiểm tra source, chốt CONTRACT_V2 | Hai máy chat/file theo đề; xác nhận giới hạn/format mới |
| M1 — Refactor foundation | Controller, typed events, lifecycle, writer serialization, GUI bridge | Backend test vẫn pass, CLI adapter hoạt động hoặc có regression tương đương |
| M2 — Data & auth | SQLite migration, register/login, session, stable user ID, history, unread | Restart/offline login, account isolation, DB failure test |
| M3 — GUI MVP | Login/Main Window/Chat, sidebar discovery, GUI send/receive, file baseline | Hai máy chat và gửi file qua GUI, không mất draft |
| M4 — File & UX | Transfer Center, accept/reject, cancel, drag/drop, preview, theme, tray, notification | File stress/cancel/trùng tên, cài đặt persisted |
| M5 — Monitor & Inspector | PING/PONG, throughput, charts, structured logs | Metric đúng định nghĩa, filter/pause, không block networking |
| M6 — Voice | TCP signaling, PCM UDP, jitter buffer, device UI, call lifecycle | Gọi hai máy, reject/mute/end, loss/disconnect, chat/file đồng thời |
| M7 — Release | Full regression, Wireshark, README, report, live demo, package nếu kịp | Tất cả P0/P1 đã chọn đạt hoặc ghi rõ phần chưa hoàn thành |

### 12.1. Phân công theo nền tảng cũ

| Thành viên / nhóm | Đề xuất phần 2.0 | Giao diện cần bàn giao |
|---|---|---|
| Hoàng (discovery/UI trước đây) | PySide6 shell, login/chat/settings view, discovery UUID, GUI bridge | Widget, event consumer, peer list, navigation, lifecycle phối hợp |
| Huy (TCP/protocol trước đây) | Protocol V2, ChatService, writer/worker lifecycle, monitor, inspector hooks | Parser/encoder, chat/ACK, signaling interface, metrics/log event |
| Nam (file/test trước đây) | Transfer Center backend, file confirm/cancel/history, test tích hợp, Wireshark | File API/transfer events, test checklist, evidence |
| Cả nhóm | DB/auth/repository, voice signaling/media, security boundaries, CONTRACT_V2 và report | Chốt schema và event contracts; giao người phụ trách cụ thể trước khi code |

Phân công trên **chỉ là đề xuất** dựa trên nhiệm vụ CLI, không phải quyết định đã được các thành viên đồng ý. Voice và DB cần owner rõ ràng; không mặc định tất cả việc mới do một người làm. Nếu phát triển 2.0 cá nhân, vẫn dùng milestone làm thứ tự thực hiện.

### 12.2. Git workflow và quản lý thay đổi

- Giữ `main` ổn định; tag `v1.0-cli` sau khi xác minh bản CLI thực tế; phát triển `v2` hoặc feature branches, PR nhỏ theo milestone, review contract trước khi sửa wire format.
- Viết `CONTRACT_V2.md` từ mục 8/9: version, constants, frame grammar, handshake, state ownership, timeout, event/API, error code. Chỉ thay đổi sau thống nhất.
- Test protocol và regression trước merge; thay đổi wire format phải có test cả encoder lẫn decoder và migration note. Không merge GUI mockup nếu không có cách kiểm tra backend integration tương ứng.
- Cập nhật README/run instructions và progress trong mỗi milestone; Codex không tự ý thêm server trung tâm hoặc chuyển sang HTTP/WebSocket để thay thế native TCP/UDP.

## 13. Test plan và tiêu chí nghiệm thu cuối

### 13.1. Unit test

| Nhóm test | Trường hợp chính |
|---|---|
| Protocol | `recv_exact` partial/EOF/zero; header dài quá cap; ASCII digits; invalid UTF-8; MSG có `|`/emoji; split/coalesce; unknown frame/version |
| Identity/Auth | Username canonical/trùng, password hash/verify, UUID stable, isolation, invalid names, session invalidation |
| Storage | Migration, FK, parameterized query, dedupe, transition status, transaction rollback, pagination |
| Discovery | Valid HELLO2, own ID, invalid port/status/version, duplicate display name, timeout clock |
| Chat | Simultaneous connect, connection replacement cleanup, ACK lost/duplicate, multiple writers serialized |
| File | Filename traversal/Windows reserved, zero size, max size, duplicate name race, cancel, partial cleanup, result timeout |
| Monitor | RTT từ fake monotonic clock, rolling window, probe timeout, zero elapsed, units, stale samples |
| Inspector | Raw/hex UTF-8 bytes, redaction, ring buffer overflow, filtering |
| Voice | Binary header parse, seq wrap, invalid length/call ID, reorder/late/duplicate/missing frames, silence, call state transitions |

Dùng fake clock thay `sleep()` dài cho unit test; `socket.socketpair()` hoặc loopback cho framing; dependency injection cho DB/audio để test không cần microphone thật. Không đưa dữ liệu thật vào fixture.

### 13.2. Integration / manual test matrix

| Test ID | Kịch bản | Kết quả cần đạt |
|---|---|---|
| T01 | A/B chạy cùng LAN, register/login | Tự discover trong chu kỳ, đúng IP/port/status |
| T02 | A/B dùng cùng display name nhưng UUID khác | Không nhập nhằng identity, chọn đúng peer |
| T03 | A/B/C chat chéo và chuyển conversation | Tin đúng peer, unread đúng, không mất draft |
| T04 | Hai bên đồng thời chọn nhau | Chỉ một chat connection được giữ, tiếp tục send/receive |
| T05 | Unicode tiếng Việt, emoji, dấu `|`, tin dài/invalid header | Nội dung đúng; lỗi protocol không crash |
| T06 | Restart cả hai và đổi IP/tên | Account/history vẫn có, match theo ID |
| T07 | Logout A, login B cùng máy; mất Wi-Fi | History cách ly, login local vẫn hoạt động |
| T08 | Gửi file rỗng, file nhỏ, file ≥100 MB nếu phù hợp | Progress đúng, SHA-256 file nhận khớp, chat vẫn chạy |
| T09 | Hai file trùng tên; filename `../x`; file không tồn tại | Không overwrite/escape download root, báo lỗi rõ |
| T10 | Reject/cancel file hai phía, kill peer giữa chừng | Partial được dọn, không báo completed giả |
| T11 | Receiver disk full / thiếu quyền ghi | Lỗi rõ, không xác nhận thành công, chat không crash |
| T12 | Peer dừng broadcast / tắt app / port bận | Timeout đúng, connection errors có thông báo |
| T13 | Socket im lặng hoặc gửi header rất chậm | Acceptor vẫn tiếp nhận người khác, handshake có deadline |
| T14 | Monitor RTT và throughput trong lúc file chạy | Có số đo thật, đúng đơn vị, không treo GUI |
| T15 | Inspector filter/pause, flood nhiều log, Unicode | Không ảnh hưởng chat, preview/redaction đúng |
| T16 | Gọi/nhận/reject/busy/cancel, mute/unmute | State machine đúng, audio không trước accept |
| T17 | Mất UDP/đảo thứ tự, peer crash trong call | Buffer giới hạn, cuộc gọi kết thúc khi mất liên lạc |
| T18 | Voice + chat + file đồng thời | Ba luồng chức năng còn hoạt động, GUI responsive |
| T19 | Theme, notifications, tray close và Quit | Persist đúng, tray không logout, Quit dừng heartbeat |
| T20 | Nhiều lần login/logout và mở/đóng socket | Không rò thread/socket đáng kể; không event lẫn account |
| T21 | Không có LAN/guest isolation/firewall block | App vẫn mở history, báo không discover/kết nối, không crash |
| T22 | Backup/restore (chỉ nếu làm P2) | Dữ liệu phục hồi có kiểm soát, không import nhầm/trùng identity |

Kết quả kiểm thử ghi rõ OS, phiên bản Python, commit SHA, IP/port, môi trường Wi-Fi, bước tái hiện, expected/actual, PASS/FAIL, ảnh/log bằng chứng. Tất cả bảng trên là **test dự kiến, chưa chạy**. Không dùng số liệu mockup làm kết quả thực nghiệm.

### 13.3. Wireshark evidence

Capture traffic của các máy test được phép, tránh lộ nội dung riêng tư. Bắt buộc theo đề: UDP broadcast HELLO đến 9999, TCP three-way handshake khi mở chat. Đề xuất thêm capture file connection riêng (cùng destination port nhưng source port khác), PING/PONG application-level, UDP audio unicast trong cuộc gọi test. Có thể dùng display filter `udp.port == 9999`, `tcp.port == 5000`, `tcp.flags.syn == 1` và `udp.port == <media_port>` (thay bằng port thực).

Trong report, giải thích: UDP datagram chứa HELLO; TCP SYN/SYN-ACK/ACK do OS đảm nhiệm; TCP segment không đồng nghĩa frame ứng dụng; file data chạy connection độc lập; signaling qua TCP, audio qua UDP; RTT/throughput trong Monitor đo ở tầng ứng dụng khác số đo capture. Không yêu cầu sửa protocol chỉ để Wireshark thấy frame nguyên vẹn trong một packet.

## 14. Demo, deliverables và Definition of Done

### 14.1. Kịch bản demo 10 phút (đề xuất)

| Thời lượng gợi ý | Nội dung | Minh họa kiến thức |
|---|---|---|
| 0:00–1:00 | Kiến trúc Pure P2P, hai máy login local | Mỗi peer có TCP client/server, DB riêng |
| 1:00–2:00 | Auto discovery, online/away, xem peer | UDP broadcast, heartbeat |
| 2:00–3:30 | Chat hai chiều, unread, history sau restart (chuẩn bị dữ liệu trước) | TCP full-duplex, persistence |
| 3:30–5:00 | Gửi file kéo thả, progress, chat đồng thời | TCP connection riêng, threads |
| 5:00–6:30 | Network Monitor + Inspector + Wireshark | RTT/throughput, framing, handshake |
| 6:30–8:00 | Voice call, mute, end | TCP signaling, UDP real-time |
| 8:00–9:00 | Tắt peer, timeout, thử lỗi | Error handling |
| 9:00–10:00 | Tổng kết, limitations, hỏi đáp | Không server trung tâm, offline/local storage |

Chuẩn bị file test đủ lớn để thấy progress nhưng phù hợp Wi-Fi và thời lượng demo; headphone, microphone permission, firewall, hai máy thật; có bản CLI ổn định làm phương án dự phòng. Không giả lập số liệu mà không ghi rõ. Nếu demo 2.0 chỉ đạt một phần, ưu tiên đủ chức năng đề bài trước các feature mới.

### 14.2. Deliverables

- Source code + README cài đặt, chạy, cấu hình cổng/broadcast, local login, firewall, audio, test; dependency version được thử thật. Tag release và hướng dẫn migrate từ CLI nếu áp dụng.
- `CONTRACT_V2.md`, tài liệu phạm vi này và thư mục `assets/` mockup; mô tả protocol, state ownership, thread model, API/event contracts. Tài liệu này không thay thế report 5–10 trang theo đề.
- Test suite + checklist manual có kết quả; Wireshark screenshots và giải thích; report 5–10 trang gồm kiến trúc, giao thức, thread model, vấn đề và giải pháp. Demo trực tiếp ít nhất hai máy trong 10 phút theo đề.
- Package desktop/installer (P2 hoặc nếu đủ thời gian), không bắt buộc nếu README chạy từ source được. Không phát hành database chứa dữ liệu người dùng.

### 14.3. Definition of Done

- [ ] P0: đáp ứng đủ chức năng UDP discovery/status, TCP chat/file, concurrency, framing và error handling của đề.
- [ ] P0: GUI hiển thị đúng state, không mất nội dung đang gõ, không block main thread do network I/O.
- [ ] P0: Register/Login/Logout local, UUID, SQLite migration và history, tài khoản cách ly sau restart.
- [ ] P1: File Center, drag/drop, progress/speed/ETA, cancel, history, xử lý partial/trùng tên.
- [ ] P1: Theme, profile/avatar cục bộ, settings, notification/sound, tray; ghi rõ phần avatar remote nếu chưa thực hiện.
- [ ] P1: Network Monitor đo thật, đơn vị đúng, hiển thị N/A/stale khi thiếu mẫu.
- [ ] P1: Protocol Inspector lọc được, giới hạn log, redaction, không thay thế packet capture.
- [ ] P1: Voice 1-1 qua UDP, signaling TCP, accept/reject/mute/end, xử lý lỗi, không thu âm trước accept.
- [ ] Regression, unit/integration/manual tests có kết quả rõ; chạy trên ít nhất hai máy cùng LAN.
- [ ] README, report, Wireshark evidence, demo hoàn chỉnh; không còn secret/database/downloads trong git.
- [ ] Không có central server bắt buộc; không tuyên bố bảo mật/đồng bộ/nhận tin offline vượt khả năng thực tế.

## 15. Hướng dẫn sử dụng tài liệu với Codex / Agent

Khi giao tài liệu cho agent trong VS Code, hãy yêu cầu agent đọc thêm `docs/CONTRACT.md`, `docs/work.md`, đề bài và source code hiện tại trước khi lập kế hoạch. Dùng scope này làm **định hướng V2**, chưa coi frame catalog là contract đã chốt. Không tự ý refactor lớn hoặc thêm dependency/server mà không giải thích. Mỗi milestone cần plan, danh sách file dự kiến thay đổi, test và báo cáo kết quả thực tế. Dữ liệu mẫu và mockup chỉ tham chiếu UI, không hard-code peer, IP, message hoặc metric vào ứng dụng.

Prompt khởi đầu gợi ý (dán vào Codex):

```text
Đọc docs/LANLink_2.0_SCOPE.md, docs/CONTRACT.md, docs/work.md và toàn bộ
source/tests hiện tại. Dự án là LANLink 2.0 Pure P2P, không có central server.
Giữ native TCP/UDP socket API, lưu dữ liệu local bằng SQLite, GUI PySide6.

Trước khi sửa code, hãy:
1. Đối chiếu scope và yêu cầu đề bài với implementation hiện có.
2. Liệt kê module tái sử dụng được, gaps, rủi ro, dependencies và test hiện tại.
3. Đề xuất CONTRACT_V2.md cụ thể (protocol, event, schema, lifecycle, lock).
4. Lập kế hoạch PR nhỏ theo M0–M7, ưu tiên P0 và giữ bản CLI chạy được.
5. Chỉ triển khai milestone được giao; không hard-code mock data, không thêm
   server trung tâm, không thay đổi wire format ngoài contract đã thống nhất.
6. Chạy test phù hợp và ghi rõ PASS/FAIL, phần chưa xác minh, bước tiếp theo.

Các PNG trong docs/assets/ là mockup GUI tĩnh; dùng làm tham chiếu layout,
màu sắc, trạng thái, không phải screenshot của ứng dụng đang hoạt động.
```

## 16. Quyết định đã chọn và điểm cần xác nhận trước khi code

| Chủ đề | Trạng thái |
|---|---|
| Pure P2P, không central server | Định hướng đã chọn trong trao đổi |
| GUI phong cách LANLink và tính năng file/UX/monitor/inspector/voice | Người dùng đã chọn |
| Local login và SQLite history | Định hướng đã chọn trong trao đổi |
| PySide6, UUID, module/layer structure | Đề xuất kỹ thuật phù hợp, cần xác minh source/dependency |
| MSG2/ACK2, file accept/result, call signaling | Đề xuất mới cần nhóm chốt CONTRACT_V2 |
| PCM baseline thay vì bắt buộc Opus | Quyết định đề xuất để giảm rủi ro cài đặt; có thể nâng cấp codec |
| File size cap, probe interval, queue limits, GUI defaults | Thông số đề xuất, cần benchmark/test |
| Backup/restore, crypto, avatar remote, offline outbox | Các lựa chọn nâng cấp, không mặc nhiên có trong baseline |
| Phân công V2 | Đề xuất, chưa có xác nhận của nhóm |
| Tiến độ và kết quả test V2 | Chưa triển khai/chưa xác minh ở thời điểm soạn scope |

---

**Kết luận:** LANLink 2.0 giữ đúng bản chất ứng dụng ngang hàng trong LAN, chuyển trải nghiệm CLI sang desktop GUI, thêm tài khoản và lưu trữ cục bộ, quản lý truyền file nâng cao, cá nhân hóa, công cụ giám sát mạng và quan sát protocol, cùng gọi thoại UDP. Không cần máy chủ trung tâm để lưu lịch sử. Ưu tiên hoàn thành yêu cầu đề bài, giữ khả năng kiểm thử độc lập, và chỉ mở rộng khi các hợp đồng giao tiếp giữa module đã được thống nhất.
