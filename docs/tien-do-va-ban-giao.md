# Tiến độ và bàn giao

Người dùng là **Nam (C)** trong nhóm 3 người (Hoàng: discovery + UI, Huy: chat TCP, Nam: truyền file + kiểm thử), đồ án LAN Chat & File Sharing.
Phụ trách: `filetransfer.py`, test, checklist kiểm thử, Wireshark, README, phần báo cáo về protocol và file.
Quy tắc làm việc: Claude **hướng dẫn, không làm thay**, chỉ sửa file khi user cho phép rõ ràng (xem `CLAUDE.md`).

Cập nhật lần cuối: 2026-11-29. Trạng thái dưới đây đã kiểm tra bằng lệnh trong session, trừ chỗ ghi "chưa kiểm chứng".

## Đã làm

### Repo và nhánh
- Repo chính thức: `huynov11/socket-MMT`, clone tại `d:\mạng máy tính\socket-MMT\`. Repo cũ `---n-socket` không dùng nữa.
- `origin/main` = `56cce8a` (đã gộp PR #6 chat của Huy, PR #7 `c-dev`, PR #8 `huy-cleanup-v2-scope`). `main` và `huy-cleanup-v2-scope` giống hệt nhau về nội dung.
- Local đang ở `c-dev` = `3b4d270` (đã kéo `huy-cleanup-v2-scope`), hơn `origin/c-dev` (`a1a0bad`) 4 commit, thua `origin/main` 1 commit merge không đổi file. **Chưa push.**
- Đề bài: `LAN_Chat_Socket_Project.docx.pdf` ở gốc repo (bị `*.pdf` trong `.gitignore` chặn). Đề **không nhắc** mã hóa/bảo mật; rubric không chấm bảo mật; cho phép GUI.
- `docs/LANLink_2.0_SCOPE.md` (đề xuất GUI 2.0, chưa chốt) chỉ là tài liệu; không nhánh nào có code GUI/SQLite/voice.

### Session 2026-11-29 (user cho phép Claude làm), **chưa commit**
- `src/filetransfer.py`:
  - nhận file: timeout `RECV_TIMEOUT = 30` s (trước đây bên gửi im lặng làm thread treo mãi);
  - `safe_filename()`: bỏ đường dẫn, thay `<>:"/\|?*` và ký tự điều khiển bằng `_`, thêm `_` trước tên thiết bị Windows (`CON`, `NUL`, `COM1`...), cắt dấu chấm/khoảng trắng cuối; rỗng thì từ chối;
  - tên người gửi: ký tự điều khiển thay bằng `?` trước khi in;
  - từ chối file lớn hơn dung lượng đĩa còn trống (`shutil.disk_usage`);
  - báo `[!]` khi từ chối tên file hoặc thiếu dung lượng;
  - `timeout=3` → `state.CONNECT_TIMEOUT` (quy tắc 2 CONTRACT).
- `src/test_filetransfer.py`: thêm test 14–18 → **18/18 OK**.
- `src/test_integration.py` (mới): chạy 3 instance `lanchat.py` thật trên loopback, 22 ca → **22/22 PASS** (chạy 2 lần).
- `README.md`: viết đầy đủ (cài đặt, chạy, nhiều instance, lệnh, kiểm thử, cấu trúc, hạn chế).
- `docs/checklist-kiem-thu.md`: unit test, 22 ca tích hợp có kết quả thật, kiểm thử bảo mật, việc cần làm tay trên 2 máy.
- `docs/wireshark/HUONG-DAN.md`: cách chụp 3 ảnh, bộ lọc, mẫu giải thích. Máy chưa cài Wireshark nên **chưa có ảnh**.
- `docs/bao-mat-thiet-ke.md`: thiết kế bảo mật đề xuất (HMAC cho UDP `HELLO` + TLS-PSK cho TCP, khóa trong file `lanchat.key`, không gõ mật khẩu), có lỗ hổng, ví dụ, cách khắc phục, giới hạn. **Chưa cài đặt, chưa commit.** Dự kiến làm trên nhánh `c-security`.
- `docs/nhat-ky-sua-code-C.md`: nhật ký học tập, ghi TRƯỚC/SAU/VÌ SAO của mọi chỗ sửa trong các session (kể cả sai lầm khi kiểm thử). Chưa commit; quyết định có đẩy lên nhóm hay không.
- `docs/report/phan-C-protocol-va-file.md`: phần báo cáo của Nam (protocol, truyền file, vấn đề và cách giải quyết, kiểm thử, hạn chế).
- Các bộ test khác vẫn đạt: `test_protocol`, `test_chat`, `test_discovery` (35/35).

### Kiểm thử bảo mật cục bộ (script tạm, không nằm trong repo)
- `HELLO` giả tên người đang online: ghi đè được port (và IP nếu cùng subnet, suy ra từ `_choose_ip`).
- `HI|<tên người khác>|`: được chấp nhận, không cần bằng chứng.
- Tin chat chứa `\n`: giả được dòng `[*] ...` (thuộc `chat.py` của Huy).
- Header rác: không crash. Tên file `\n`: Windows từ chối đổi tên (đã làm sạch chủ động).

### Session 2026-11-29 (tiếp): lớp bảo mật, nhánh `c-security` (user giao task, cho sửa mọi file)
- Nhánh `c-security` tạo từ `c-dev` sau khi user tự commit `a31d017`, `79bc29a`, `d42099a`.
- Code: `src/secure.py` (mới: khóa nhóm, TLS-PSK, ký HELLO), `chat.py` (bắt tay trong `_worker` và `open_chat`, `[TLSv1.3]`, `ui.clean` cho tin chat), `filetransfer.py` (bắt tay khi gửi; dùng `ui.clean`), `discovery.py` (ký/kiểm tra HELLO), `lanchat.py` (`--gen-key`, `--insecure`, nạp khóa, nhắc sau 15 s), `ui.py` (`clean`), `state.py` (`HELLO_MAX_SKEW = 30`), `.gitignore` (`lanchat.key`).
- Test: `test_secure.py` mới 14/14 (lặp 15 lần); `test_integration.py` 27/27 (2 lần, thêm ca 23–27); test cũ đều đạt ở chế độ không mã hóa. `--gen-key` CLI đã thử (tạo, không ghi đè, bị ignore; thiếu khóa thì dừng mã 1); file khóa thử đã xóa, **repo chưa có `lanchat.key`**.
- Lỗi tìm ra và đã sửa: session ticket TLS 1.3 làm mất dữ liệu cuối trên Windows (25/30 hỏng → `num_tickets = 0`, 30/30 đạt); `[None]` khi kết nối trùng; test chờ discovery thiếu.
- Docs đã cập nhật: `CONTRACT.md` (§0, §1, §2, §3, §6, §9, §10 mới), `README.md`, `docs/bao-mat-thiet-ke.md` (mục 12 kết quả), `docs/checklist-kiem-thu.md`, `docs/wireshark/HUONG-DAN.md` (ảnh 3 cần `--insecure`, ảnh 4 TLS, ghi chú Decode As chưa thử), `docs/report/phan-C-protocol-va-file.md` (mục 5 bảo mật), `docs/nhat-ky-sua-code-C.md` (mục 12).

### Session 2026-11-30: bảo mật cho V2, nhánh `c-opnened-security` (tạo từ `c-opnened` = `c8e4265`)
- Bối cảnh: user xác nhận `c-opnened` (V2: GUI PySide6, HELLO2/HI2/FILE2, SQLite, gọi thoại) là nhánh hoàn chỉnh nhất; bảo mật của `c-security` (bản CLI) coi như không dùng được, làm lại trên V2. Không gộp `c-opnened` vào `main`.
- `main` = `b323f64` (đã gộp PR #9 `c-security` + file bàn giao CLI). `c-opnened` và `main` xung đột 8 file (hai kiến trúc khác nhau).
- Kiểm thử cục bộ V2 trước khi sửa: 7/7 ca lộ lỗ hổng (HELLO2 ghi đè peer, ngập peer, giả người offline gửi file, HI2 đè kết nối thật, tin giả được lưu, kết nối im lặng chiếm suất worker, âm thanh chữ thường).
- `docs/bao-mat-thiet-ke-v2.md`: thiết kế chi tiết có ví dụ; mục 16 là kết quả cài đặt.
- **Quyết định của user: bỏ qua bảo vệ âm thanh UDP.**
- Đã cài: `src/secure.py` (mới), `state.py` (3 hằng số), `chat.py` (TLS trong `_worker`/`open_chat`, giới hạn kết nối chưa xác thực theo IP), `filetransfer.py`, `discovery.py`, `gui_app.py` (`--gen-key`, `--insecure`, nạp khóa, nhắc 15 s), test (`test_secure.py` 16, `test_security.py` mới, `test_e2e.py` có khóa, `test_gui.py` ca 18 truyền khóa), `CONTRACT_V2.md` (§0,1,3,4,4.4,7,9,10, §11 mới), `README.md`.
- Test [đã chạy]: cả 9 bộ cũ + 2 bộ mới đều OK; `test_secure`, `test_security` lặp 5 lần OK; `--gen-key` CLI đúng (file thử đã xóa).
- Đính chính: lần trước nói PySide6 chưa cài là sai (đã cài 6.12.0); `test_gui` chạy được.
- **Đập đi xây lại toàn bộ UI/UX (Hybrid Zalo + Telegram, Light mặc định + Dark Carbon, chỉ sửa `src/gui_*.py`):**
  - `gui_theme.py`, `gui_widgets.py`: Light mode Zalo `#0068FF` + nền chat `ChatCanvas` họa tiết chấm chìm kiểu Telegram; Dark mode chuyển hẳn sang tông đen-xám carbon `#111216`/`#18191E` (bỏ tông xanh navy cũ); `plain_label()` ép `Qt.PlainText`, `vector_icon()` (thêm icon info/sun/moon), `Metric` có dải nhấn trái.
  - `gui_app.py`: mặc định Light mode cho lần chạy đầu; hộp thoại modal tùy chỉnh cho thiếu khóa nhóm (có nút copy `--gen-key`, dừng app) và cảnh báo `--insecure` (2 nút Thoát / Tiếp tục).
  - `gui_login.py`: thẻ trắng nổi căn giữa trên nền wallpaper chấm, tab gạch chân, badge bảo mật, nút hiện mật khẩu.
  - `gui_main.py`: bố cục 4 cột Hybrid Zalo + Telegram — Rail `68px` (có nút đổi Sáng/Tối tức thì) + Sidebar `300px` (search bo tròn, tab gạch chân, banner bảo mật 15s cố định) + Khung chat Telegram (nền họa tiết chìm, bong bóng mượt, thanh soạn tin nổi bo tròn) + **Panel Thông tin hội thoại bên phải `276px`** (bật/tắt: Avatar, IP/Port, TLS 1.3, file đã chia sẻ gần đây); `OfferDialog` có thanh đếm ngược 30s và ép `Qt.PlainText`.
  - `gui_transfer.py`, `gui_monitor.py`, `gui_inspector.py`, `gui_settings.py`, `gui_call.py`: xây lại Cài đặt thành cột đơn căn giữa kiểu Telegram; Truyền file dùng tab gạch chân + badge màu theo đuôi file; Inspector dùng `QSplitter` kéo giãn được; giữ nguyên mọi ràng buộc bảo mật.
  - Test [đã chạy]: `python src/test_gui.py` (18/18 OK + kiểm tra ảnh chụp) và `python src/test_security.py` (OK).

## Đang làm dở
- Toàn bộ thay đổi bảo mật V2 nằm trong working tree của `c-opnened-security`, **chưa commit, chưa push**.
- Trên nhánh V2, `.gitignore` KHÔNG chặn `docs/nhat-ky-sua-code-C.md`, `docs/tien-do-va-ban-giao.md`: đừng `git add .` / `git add docs/`.

## Quyết định và lý do
- TLS-PSK cho TCP + HMAC/timestamp cho HELLO2, khóa chung `data/lanlink.key` (đã nằm trong `.gitignore` nhờ `data/`) hoặc `LANLINK_KEY`; không gõ mật khẩu.
- Thiếu khóa thì app dừng; chỉ `--insecure` bật tay mới chạy không mã hóa; không tự lùi.
- Bắt tay TLS phía nhận trong `chat._worker`; timeout trước xác thực = `min(PREAUTH_TIMEOUT, HEADER_TIMEOUT)` (để test cũ đặt `HEADER_TIMEOUT=1` vẫn đúng).
- Tối đa 4 kết nối chưa xác thực mỗi IP (`MAX_PREAUTH_PER_IP`), quá thì đóng ngay.
- `secure` mặc định tắt khi chưa `enable()` → test cũ không sửa; `test_e2e` bật khóa.
- Bỏ qua: âm thanh, ổ khóa GUI, `MAX_PEERS`, "chỉ nhận IP đã biết".

## Lỗi hoặc vấn đề còn tồn tại
- [Chưa chắc] Python 3.11 (CONTRACT_V2) có TLS-PSK không; máy thiếu thì app dừng với thông báo.
- Âm thanh gọi thoại vẫn chữ thường (nghe lén được).
- Người có khóa vẫn giả được người khác trong nhóm; metadata vẫn lộ; `lanlink.db` chữ thường.
- Chưa chạy 2 máy thật; hộp thoại thiếu khóa chưa test tự động; chưa đo tốc độ file qua TLS; forward secrecy chưa kiểm tra.
- `main` vẫn là bản CLI; chưa quyết định cách đưa V2 lên `main`.

## Việc tiếp theo, theo thứ tự ưu tiên
1. Xem diff, commit trên `c-opnened-security` theo nhóm (gợi ý: `secure.py` + test; tích hợp chat/filetransfer/discovery/gui_app/state + sửa test cũ; CONTRACT_V2 + README + `bao-mat-thiet-ke-v2.md`), push, mở PR vào `c-opnened`. Báo Huy (CONTRACT_V2 của Huy, đã sửa chat/discovery/gui_app).
2. Mọi người chạy lệnh kiểm tra TLS-PSK trên Python của mình.
3. Một máy `python src/gui_app.py --gen-key`, chép `data/lanlink.key` cho cả nhóm; thử 2 máy thật (đồng bộ giờ, thử sai khóa).
4. Wireshark: chụp với khóa (thấy TLS) và `--insecure` (thấy frame).
