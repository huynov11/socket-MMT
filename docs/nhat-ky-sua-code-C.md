# Nhật ký sửa code phần C (filetransfer + kiểm thử)

Mục đích: để Nam đọc lại sau này và hiểu **lúc đầu code như thế nào, sau đó sửa ra sao, và vì sao phải sửa**.
Ngày ghi: 29/11/2026. Mọi đoạn "TRƯỚC" và "SAU" dưới đây lấy từ file thật, không viết lại theo trí nhớ.
Ngoại lệ: giai đoạn A (mục 2) là các việc làm từ session cũ ở repo cũ, tôi chỉ còn mô tả trong file bàn giao nên **không có đoạn code trước/sau**, chi tiết nằm trong lịch sử git của repo cũ.

---

## 0. Từ điển ngắn (các từ dùng nhiều trong file này)

| Từ | Nghĩa |
|---|---|
| **Socket** | "Ổ cắm" mạng: đối tượng trong code để gửi/nhận dữ liệu qua mạng |
| **Blocking** | `sock.recv()` đứng chờ tới khi có dữ liệu mới chạy tiếp; không có dữ liệu thì chờ mãi |
| **Timeout** | Giới hạn thời gian chờ; quá hạn thì ném lỗi thay vì chờ mãi |
| **Thread** | Luồng chạy song song trong cùng một chương trình |
| **Unit test** | Test một hàm riêng lẻ, thường dùng dữ liệu giả |
| **Integration test** (kiểm thử tích hợp) | Chạy chương trình thật, ghép nhiều phần để xem cả hệ thống có chạy đúng không |
| **Mock / patch** | Tạm thay một hàm thật bằng hàm giả trong lúc test (`unittest.mock`) |
| **`socketpair()`** | Tạo sẵn hai socket nối với nhau trong bộ nhớ: gửi vào đầu này thì đầu kia nhận được, không cần mạng |
| **Regex** | Biểu thức chính quy: mẫu để tìm chữ trong văn bản |
| **CONTRACT** | `docs/CONTRACT.md`: các điều nhóm đã chốt (protocol, chữ ký hàm, quy tắc import) |

---

## 1. Bức tranh tổng: các giai đoạn theo thứ tự thời gian

| Giai đoạn | Việc | File bị đổi | Mục |
|---|---|---|---|
| A | Sửa 7 lỗi + lỗi hai file cùng tên (session cũ) | `filetransfer.py` | 2 |
| B | Sửa cho khớp CONTRACT: cách import, hằng số, và test theo | `filetransfer.py`, `test_filetransfer.py` | 3 |
| C | Kiểm thử bảo mật cục bộ, phát hiện lỗ hổng | script tạm (không trong repo) | 4 |
| D | Sửa lỗ hổng trong code của C | `filetransfer.py` | 5 |
| E | Thêm test cho các sửa ở D | `test_filetransfer.py` | 6 |
| F | Kiểm thử tích hợp 3 chương trình thật | `test_integration.py` (mới) | 7 |
| G | Viết tài liệu | `README.md`, `docs/...` | 8 |
| H | Lớp bảo mật: TLS-PSK cho TCP, ký `HELLO` (nhánh `c-security`) | `secure.py` (mới), `chat.py`, `filetransfer.py`, `discovery.py`, `lanchat.py`, `ui.py`, `state.py`, test, docs | 12 |

---

## 2. Giai đoạn A: các sửa ở session cũ (tóm tắt, không có code)

Theo file bàn giao, các lỗi đã sửa lúc đó:

1. Bỏ import hằng số từ `state` (lúc ấy `state.py` của user khác bản nhóm).
2. Dòng `100%` bị in hai lần: hàm tiến độ in mốc 100% và dòng `Done.` cũng in 100%. Sửa: hàm tiến độ chỉ in các mốc dưới 100%.
3. Thêm kích thước vào dòng tiến độ (`Sending slides.pdf (2.4 MB) ... 40%`) cho đúng mẫu của CONTRACT §6.
4. Kiểm tra tên file ở `send_file` (không chứa `|`, không dài quá 255 byte), vì tên chứa `|` sẽ làm hỏng header.
5. Đưa `os.path.getsize` vào trong `try`, để file bị xóa giữa chừng không làm chết thread.
6. Vòng gửi đổi thành `while sent < size`: gửi đúng số byte đã khai trong header, dù file bị sửa trong lúc gửi.
7. Bỏ `ConnectionError` thừa trong `except`, vì nó là lớp con của `OSError` nên đã được bắt rồi.
8. **Hai file cùng tên nhận đồng thời dùng chung một file `.part`** (nên ghi đè lẫn nhau). Sửa: mỗi lần nhận ghi vào file tạm tên ngẫu nhiên bằng `tempfile.NamedTemporaryFile`, và bước đổi tên cuối nằm trong `_finalize_lock`.

Ý tưởng chính của mục 8: một tài nguyên dùng chung (tên file) thì hoặc mỗi bên dùng bản riêng (file tạm ngẫu nhiên), hoặc phải có khóa khi chọn tên.

---

## 3. Giai đoạn B: sửa cho khớp CONTRACT (theo `gui_C_sua_filetransfer.md`)

Nhóm góp ý hai chỗ lệch CONTRACT §0. Cả hai đều **không làm chương trình sai ngay**, nhưng gây lỗi khó thấy về sau.

### 3.1. Cách import

**TRƯỚC**
```python
from protocol import ProtocolError, recv_exact, read_until_bar, read_size
import chat, state
from ui import out
```
và trong code gọi `out("...")`, `recv_exact(...)`, `raise ProtocolError(...)`.

**SAU**
```python
import chat, state
import protocol
import ui
```
và gọi `ui.out("...")`, `protocol.recv_exact(...)`, `raise protocol.ProtocolError(...)`.

**Vì sao.** Câu `from ui import out` **chép** một tham chiếu tới hàm `out` thật vào không gian tên của `filetransfer` ngay lúc import. Từ đó `filetransfer.out` trỏ tới hàm cũ. Nếu sau này `ui.out` bị thay (A đổi cách in, hoặc test thay bằng hàm giả), `filetransfer` vẫn gọi hàm cũ. Còn `ui.out(...)` thì mỗi lần gọi mới tìm hàm trong module `ui`, nên luôn dùng bản mới nhất.
CONTRACT còn một lý do nữa: `chat` và `filetransfer` import lẫn nhau, và viết `from chat import ...` làm hỏng import vòng tròn.

**Cách tôi đổi 21 dòng cho nhanh.** Tôi xóa các dòng import cũ bằng tay, rồi dùng lệnh `perl` với regex:
```
s/(?<![.\w])out\(/ui.out(/g
s/(?<![.\w])(CHUNK|MAX_FIELD|DOWNLOAD_DIR)\b/state.$1/g
s/(?<![.\w])(ProtocolError|recv_exact|read_until_bar|read_size)\b/protocol.$1/g
```
`(?<![.\w])` nghĩa là "chỉ khớp khi ngay trước không phải dấu chấm hay chữ/số". Nhờ đó:
- `ui.out(` không bị đổi thành `ui.ui.out(` nếu lỡ chạy lại;
- `settimeout(` không bị nhầm thành `out(`.

Sau đó tôi grep lại để chắc không sót: kết quả chỉ còn đúng `sock.settimeout(None)`, là chỗ cố ý giữ nguyên.

### 3.2. Hằng số khai báo lại

**TRƯỚC** (đầu `filetransfer.py`)
```python
# shortcut: hằng số (CONTRACT §1) đặt tạm ở đây vì nhóm chưa chốt chỗ chung, chuyển đi khi đã chốt
CHUNK = 65536
DOWNLOAD_DIR = "downloads"
MAX_FIELD = 255
```
**SAU:** xóa 4 dòng này, dùng `state.CHUNK`, `state.DOWNLOAD_DIR`, `state.MAX_FIELD`.

**Vì sao.** `state.py` đã có đủ ba hằng số. Khai báo hai nơi thì sửa một nơi, nơi kia vẫn giữ giá trị cũ, hai bên lệch nhau mà không ai biết. CONTRACT quy tắc 2: hằng số chỉ khai báo trong `state.py`. Dòng comment `# shortcut` ghi rõ "chuyển đi khi đã chốt", nay đã chốt nên chuyển.

### 3.3. Sửa test theo (bắt buộc, nếu không test hỏng âm thầm)

**TRƯỚC**
```python
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "_stubs"))
import filetransfer
from protocol import ProtocolError
...
def setUp(self):
    self.tmp = tempfile.TemporaryDirectory()
    filetransfer.DOWNLOAD_DIR = self.tmp.name
```
**SAU**
```python
import filetransfer
import protocol
import state
...
def setUp(self):
    self.tmp = tempfile.TemporaryDirectory()
    self._old_dir = state.DOWNLOAD_DIR
    state.DOWNLOAD_DIR = self.tmp.name

def tearDown(self):
    state.DOWNLOAD_DIR = self._old_dir
    self.tmp.cleanup()
```

**Vì sao.** Đây là chỗ **nguy hiểm nhất** của việc đổi hằng số: sau khi `filetransfer` dùng `state.DOWNLOAD_DIR`, dòng cũ `filetransfer.DOWNLOAD_DIR = ...` vẫn chạy được, nhưng chỉ tạo một thuộc tính vô tích sự mà code không đọc. Test vẫn "xanh" nhưng file nhận được ghi vào thư mục `downloads/` **thật** của repo. Không báo lỗi gì cả. Sửa: đặt giá trị vào `state`, và trả lại giá trị cũ trong `tearDown` để test này không làm ảnh hưởng test khác.
Dòng `sys.path.append(... "_stubs")` bỏ đi vì thư mục `_stubs` không có trong repo, và các module thật (`chat`, `ui`, `state`, `protocol`) đã có sẵn.

Các sửa nhỏ theo: `ProtocolError` thành `protocol.ProtocolError`, `conn.recv(65536)` thành `conn.recv(state.CHUNK)`, `patch.object(filetransfer, "out")` thành `patch.object(filetransfer.ui, "out")`.

### 3.4. Test 13 phải viết lại (vì sao)

Test 13 kiểm tra hai file **cùng tên nhận đồng thời**. Nó dùng một `Barrier` (rào chắn: hai thread phải cùng tới đó mới được đi tiếp) để ép hai thread mở file tạm cùng lúc.

**TRƯỚC**
```python
original_recv_exact = filetransfer.recv_exact
def read_together(sock, n):
    barrier.wait(timeout=5)
    return original_recv_exact(sock, n)
...
self.receive(f"{sender_name}|a.txt|1|", body)      # body = b"A" hoặc b"B"
...
with patch.object(filetransfer, "recv_exact", side_effect=read_together):
```
Hàm `recv_exact` từng nằm trong `filetransfer` (nhờ `from protocol import recv_exact`), nên patch ở đó chỉ ảnh hưởng đúng chỗ đọc nội dung file.

**Vấn đề sau khi đổi import.** Giờ `filetransfer` gọi `protocol.recv_exact`, nên phải patch `protocol.recv_exact`. Nhưng `read_until_bar` **bên trong** `protocol.py` cũng gọi `recv_exact(sock, 1)` (đọc header từng byte). Patch này làm mọi lần đọc header cũng phải qua rào chắn. Hai header ở test này (`Minh|a.txt|1|` và `Quan|a.txt|1|`) tình cờ dài bằng nhau nên hai thread vẫn khớp từng byte. Chỉ cần đổi một tên thành tên dài hơn, test sẽ treo 5 giây rồi hỏng. Test đúng nhờ trùng hợp là test dễ vỡ.

**SAU**
```python
original_recv_exact = protocol.recv_exact
def read_together(sock, n):
    # Patch này cũng trúng read_until_bar (đọc header từng byte, n == 1),
    # nên chỉ chờ ở lần đọc nội dung (n == 2).
    if n > 1:
        barrier.wait(timeout=5)
    return original_recv_exact(sock, n)
...
self.receive(f"{sender_name}|a.txt|2|", body)      # body = b"AA" hoặc b"BB"
...
with patch.object(protocol, "recv_exact", side_effect=read_together):
```
Đổi nội dung thành 2 byte để lần đọc nội dung có `n == 2`, phân biệt được với đọc header (`n == 1`). Từ đó chỉ chờ rào chắn đúng chỗ cần.

### 3.5. Chạy test ở đâu để biết chắc?

Lúc đó nhánh local của bạn chưa có `chat.py` thật. Tôi dùng `git archive origin/main src` xuất `src/` của `main` ra thư mục tạm, chép hai file đã sửa đè vào rồi chạy test ở đó. Nhờ vậy test chạy với **code thật** của Hoàng và Huy mà không đụng working tree của bạn. Kết quả 13/13, lặp 5 lần đều đạt (lặp để loại trừ lỗi chỉ thỉnh thoảng xảy ra do thread).

### 3.6. Một lần đổi ý trong lúc làm

Ban đầu tôi đề nghị **giữ** `from protocol import ...` để test 13 khỏi phải sửa, vì quy tắc import vòng tròn không áp dụng cho `protocol`. Sau đó file góp ý của nhóm yêu cầu rõ `import protocol`. Tôi làm theo nhóm và sửa test 13 như mục 3.4. Bài học: khi nhóm đã chốt quy ước, làm theo quy ước và sửa test cho đúng, đừng sửa code cho vừa test.

---

## 4. Giai đoạn C: kiểm thử bảo mật cục bộ (tìm lỗ hổng)

**Cách làm.** Tôi viết một script Python ngoài repo, import thẳng các module thật (`discovery`, `chat`, `protocol`, `filetransfer`) rồi đưa dữ liệu giả mạo hoặc dị dạng vào các hàm đó, xem phản ứng ra sao. Chạy hoàn toàn trên máy bạn bằng `socketpair`, không gửi gói nào ra mạng thật.

**Kết quả thật:**

| Ca | Kết quả | Kết luận |
|---|---|---|
| Gói `HELLO` giả tên "Quan" từ IP lạ | Port của peer thật bị ghi đè (6000 → 9999) | Lỗ hổng, **chưa sửa** (cần xác thực, ngoài phạm vi) |
| Kết nối TCP gửi `HI\|Quan\|` | Được nhận là Quan, không cần bằng chứng | Lỗ hổng, **chưa sửa** |
| Header rác, trường dài | `ProtocolError`, không crash | Tốt |
| Khai `FILE` 1 TB rồi im lặng | **Thread treo mãi** | Lỗi thật, **đã sửa** (mục 5.1) |
| Tên file có `\n` | Bị chặn nhưng do Windows từ chối chứ không do code | Sửa chủ động (mục 5.2) |
| Tin chat có `\n` | Lưu nguyên, có thể giả dòng thông báo | Lỗi trong `chat.py` của Huy, **chưa sửa** (báo Huy) |

### Những sai lầm của tôi trong lúc kiểm thử (ghi lại để học)

1. **Script bị lỗi cú pháp ngay lần chạy đầu.** Công cụ ghi file chèn nhầm một dòng thừa `-- content --` ở đầu. Bài học: file vừa tạo phải chạy thử ngay; sau này tôi kiểm tra `head -1` mỗi khi tạo script.
2. **Dự đoán sai ca giả mạo `HELLO`.** Tôi đọc code rồi dự đoán IP của peer sẽ bị ghi đè. Chạy thật thì IP giữ nguyên, chỉ port bị ghi đè. Nguyên nhân: hàm `_choose_ip` của Hoàng ưu tiên IP đã thấy gần đây nếu IP mới không cùng mạng với máy mình. IP giả tôi đặt không cùng dải mạng thật nên không thắng. Tôi phải sửa báo cáo cho đúng: trên LAN thật (cùng dải mạng) thì cả IP cũng có thể bị chiếm. Phần này là **suy ra từ code**, chưa tái hiện thật.
3. **Ca giả danh `HI` ban đầu báo "không bị hijack"**: thật ra lỗi nằm ở **script của tôi**. Socket "kẻ gian" đóng sau 0,3 giây, chương trình thấy kết nối chết nên tự dọn khỏi danh sách, trước lúc tôi kiểm tra ở giây 0,4. Sửa: giữ kết nối mở bằng `threading.Event` tới khi kiểm tra xong. Bài học: khi kết quả test trái dự đoán, trước hết nghi **test sai**, rồi mới kết luận code đúng hay sai.

---

## 5. Giai đoạn D: sửa `filetransfer.py` (từng chỗ)

### 5.1. Timeout khi nhận file

**TRƯỚC**
```python
def handle_incoming_file(sock, addr):
    sender = protocol.read_until_bar(sock)
```
Trong `chat.py`, ngay trước khi gọi hàm này có dòng `conn.settimeout(None)`: socket được đặt chế độ chờ vô hạn. Nên nếu bên gửi gửi header rồi im lặng, `recv()` chờ mãi, thread bị giữ, file `.part` nằm lại.

**SAU**
```python
RECV_TIMEOUT = 30

def handle_incoming_file(sock, addr):
    sock.settimeout(RECV_TIMEOUT)      # bên gửi im lặng quá lâu -> recv ném timeout (ConnectionError)
    sender = _printable(protocol.read_until_bar(sock))
```

**Vì sao chỉ thêm một dòng mà đủ.** Quá 30 giây không có byte nào thì `recv()` ném lỗi timeout, là một loại `OSError`. Hàm `recv_exact` của Huy bắt `OSError` và đổi thành `ConnectionError`. Khối `except (OSError, protocol.ProtocolError)` đã có sẵn trong hàm của bạn bắt lỗi đó, xóa file `.part`, in `[!]` rồi ném tiếp cho `chat._worker` đóng kết nối. Phần dọn dẹp đã viết từ trước, giờ chỉ cần thêm "điều kiện kích hoạt".

Tại sao đặt `settimeout` **trong** hàm của C thay vì sửa `chat.py`: `chat.py` là file của Huy (CONTRACT: mỗi người chỉ sửa file của mình), và hàm của C là nơi biết file nhận cần bao lâu.

Giá trị 30 giây là con số tôi chọn: đủ lâu cho mạng chậm (số giây tính giữa hai lần nhận byte, không phải tổng thời gian nhận file), đủ ngắn để không giữ tài nguyên quá lâu. Có thể chỉnh.

### 5.2. Làm sạch tên file (`safe_filename`)

**TRƯỚC**
```python
base = os.path.basename(name)
if base in ("", ".", ".."):
    raise protocol.ProtocolError("tên file không hợp lệ")
```

**SAU**
```python
_BAD_CHARS = set('<>:"/\\|?*')
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}

def safe_filename(name):
    name = os.path.basename(name.replace("\\", "/"))
    name = "".join("_" if c in _BAD_CHARS or not c.isprintable() else c for c in name)
    name = name.rstrip(" .").lstrip(" ")
    if name.split(".")[0].upper() in _RESERVED:
        name = "_" + name
    return name
...
base = safe_filename(name)
if not base:
    ui.out(f"[!] Từ chối file từ {sender}: tên file không hợp lệ")
    raise protocol.ProtocolError("tên file không hợp lệ")
```

**Vì sao từng bước:**

| Bước | Chống gì | Ví dụ |
|---|---|---|
| `name.replace("\\", "/")` rồi `basename` | Trên Linux `\` không phải dấu phân cách thư mục, nên `..\..\x` không bị cắt. Đổi `\` thành `/` để mọi hệ điều hành xử lý như nhau | `..\..\x.txt` → `x.txt` |
| Thay `<>:"/\|?*` bằng `_` | Ký tự Windows cấm trong tên file. Riêng `:` nguy hiểm: trên NTFS, `evil.txt:stream` tạo "luồng dữ liệu ẩn" gắn vào `evil.txt` | `evil.txt:stream` → `evil.txt_stream` |
| Thay ký tự không in được (`not c.isprintable()`) bằng `_` | Xuống dòng, tab, ESC có thể giả dòng thông báo. Chữ tiếng Việt có dấu vẫn in được nên giữ nguyên | `a\nb.txt` → `a_b.txt` |
| `rstrip(" .")` | Windows tự cắt dấu chấm và khoảng trắng cuối tên, gây tên thật khác tên đã kiểm tra. Cũng biến `..` thành rỗng | `bad. ` → `bad` |
| Thêm `_` trước tên thiết bị (`CON`, `NUL`, `COM1`...) | Đây là tên thiết bị đặc biệt của Windows, không tạo được file thường | `CON.txt` → `_CON.txt` |

Tên rỗng sau khi làm sạch thì từ chối, như logic cũ với `""`, `.`, `..`.

Dòng `ui.out(...)` mới thêm vì khối `raise` này nằm **ngoài** `try`, nên không đi qua dòng in `[!]` ở cuối hàm. Còn `chat._worker` của Huy bắt lỗi rồi bỏ qua (`except ...: pass`). Trước đây người dùng không thấy gì khi tên file bị từ chối.

### 5.3. Làm sạch tên người gửi

**TRƯỚC:** `sender = protocol.read_until_bar(sock)`
**SAU:** `sender = _printable(protocol.read_until_bar(sock))`
```python
def _printable(text):
    return "".join(c if c.isprintable() else "?" for c in text)
```
**Vì sao.** Tên người gửi được in ra trong `[*] Received ... from <sender>`. Header dài tới 255 byte và chỉ bị chặn dấu `|`, nên có thể chứa xuống dòng. Kẻ gian đặt tên người gửi là `x\n[*] Quan went offline` để in dòng giả. Thay ký tự điều khiển bằng `?` thì chỉ còn một dòng.

### 5.4. Kiểm tra dung lượng đĩa

**TRƯỚC:** chỉ có giới hạn `limit=1 << 40` (1 TB) khi đọc `size`.
**SAU:** thêm sau `os.makedirs`:
```python
if size > shutil.disk_usage(state.DOWNLOAD_DIR).free:
    ui.out(f"[!] Từ chối {base} từ {sender}: không đủ dung lượng đĩa ({human_size(size)})")
    raise protocol.ProtocolError("không đủ dung lượng đĩa")
```
**Vì sao.** Giới hạn 1 TB gần như vô nghĩa với ổ đĩa thông thường: người lạ gửi file khổng lồ làm đầy ổ đĩa (tấn công làm cạn tài nguyên, gọi là DoS). `shutil.disk_usage` có trong thư viện chuẩn, trả `.free` là phần còn trống. Từ chối ngay trước khi ghi byte nào. Tôi chọn so với chỗ trống thật thay vì tự đặt một con số tuyệt đối như 500 MB, vì con số đó cần nhóm quyết định (CONTRACT chưa có).
Giới hạn này chưa hoàn hảo: không chặn nhiều file nhỏ cộng lại, vì mỗi file chỉ so với chỗ trống lúc đó.

### 5.5. `timeout=3` thành `state.CONNECT_TIMEOUT`

**TRƯỚC:** `socket.create_connection((peer["ip"], peer["port"]), timeout=3)`
**SAU:** `... timeout=state.CONNECT_TIMEOUT)`
**Vì sao.** Cùng lý do mục 3.2: giá trị 3 đã có tên trong `state.py`, nên không gõ số trực tiếp. Giá trị không đổi.

---

## 6. Giai đoạn E: 5 test mới cho các sửa ở D

| Test | Kiểm tra | Cách làm |
|---|---|---|
| 14 `stalled_sender_times_out` | Bên gửi im lặng thì hàm hủy và không để file | `socketpair`; gửi header và 4 byte rồi **không đóng**; `patch.object(filetransfer, "RECV_TIMEOUT", 0.5)` hạ timeout để test nhanh; mong `ConnectionError` |
| 15 `unsafe_filenames_are_cleaned` | 5 tên độc ra đúng tên đã làm sạch | Dict `{tên gửi: tên lưu}`, mỗi tên nhận một lần rồi `assertIn` vào danh sách file |
| 16 `dots_only_name_rejected` | Tên `..` bị từ chối | `assertRaises(ProtocolError)` |
| 17 `not_enough_disk_space` | Đĩa còn 10 byte, file 100 byte bị từ chối | `patch.object(filetransfer.shutil, "disk_usage", return_value=Mock(free=10))`: thay hàm thật bằng hàm giả luôn trả "còn 10 byte" |
| 18 `sender_name_cannot_inject_lines` | Tên người gửi có `\n` không làm thông báo tách dòng | Patch `ui.out` để ghi lại các lần gọi, kiểm tra từng chuỗi không chứa `\n` |

Kết quả: 18/18 đạt (13 cũ + 5 mới).

Lưu ý khi viết test về thời gian (test 14): không để test thật sự chờ 30 giây. Hạ hằng số xuống 0,5 giây trong test bằng `patch.object` rồi tự trả lại sau khối `with`.

---

## 7. Giai đoạn F: `src/test_integration.py` (kiểm thử tích hợp)

**Tại sao cần.** Unit test chứng minh từng hàm đúng với dữ liệu giả. Nó **không** chứng minh Hoàng, Huy, Nam ghép lại chạy được. Đề `work.md` yêu cầu "checklist test chéo" và demo trên máy thật. Test này chạy chương trình thật để lấy bằng chứng.

**Cách hoạt động:**
1. `subprocess.Popen` chạy 3 tiến trình `lanchat.py`: Nam (cổng 5101), Hoang (5102), Huy (5103), cùng `--broadcast 127.255.255.255`.
2. Bàn phím mỗi chương trình nối vào một **pipe**. Script "gõ lệnh" bằng cách ghi vào pipe. Cách này chạy được vì `ui.py` của Hoàng tự chuyển sang `input()` khi không phải terminal thật.
3. Mỗi tiến trình có một thread đọc màn hình và lưu từng dòng. Hàm `wait("chuỗi", since=...)` chờ tới khi chuỗi xuất hiện, tối đa vài giây. Dùng `since` (vị trí đánh dấu) để chỉ tìm trong những dòng **mới**, không nhầm với dòng cũ.
4. Mỗi chương trình chạy trong thư mục tạm riêng (`cwd=`), nên `downloads/` tách biệt và không làm bẩn repo.
5. Một số ca dùng socket tự tạo (hàm `raw()`) để gửi thứ mà chương trình bình thường không gửi: gói rác, `FILE|Evil|../../x|...`, gửi dở rồi đóng.

**Các chi tiết dễ sai (đã xử lý):**

| Chi tiết | Vì sao |
|---|---|
| `python -u` | Tắt bộ đệm: nếu không, chương trình con in ra nhưng script chưa đọc được ngay |
| `PYTHONIOENCODING=utf-8` | Windows mặc định không dùng UTF-8 cho pipe, tiếng Việt có dấu sẽ thành ký tự hỏng |
| Mỗi instance một `cwd` riêng | Để `downloads/` không dùng chung, kiểm tra file nhận đúng chỗ |
| Hàm `wait` có tham số `since` | Chỉ tìm trong các dòng mới, không khớp nhầm dòng của ca trước |
| Ca "tắt đột ngột" dùng `kill()` | `kill` giống mất điện: không kịp gửi `BYE`, đúng kịch bản "peer crash" |
| File 200 MB cho ca chat khi gửi file | Đủ lớn để thời gian truyền kéo dài, tin chat gửi giữa chừng thấy được trước khi file xong |

**Bản đầu viết trong thư mục tạm có đường dẫn gõ cứng** (`D:\mạng máy tính\socket-MMT`). Khi đưa vào repo tôi đổi thành tính từ vị trí file (`REPO = dirname(dirname(__file__))`) và thư mục tạm bằng `tempfile.mkdtemp`, để cả nhóm chạy được trên máy khác. Khi kết thúc: đạt hết thì tự xóa thư mục tạm; có ca hỏng thì giữ log để xem và thoát với mã 1.

**Kết quả:** 22/22, chạy 2 lần (bản tạm và bản trong repo).

Tôi dùng mỗi ca một tiêu chí quan sát được ("dòng này phải xuất hiện", "file này phải có/không có") thay vì "không thấy lỗi", vì không thấy lỗi có thể chỉ là chương trình im lặng.

---

## 8. Giai đoạn G: tài liệu

| File | Nội dung chính | Ghi chú |
|---|---|---|
| `README.md` | Cài, chạy, tham số, chạy nhiều instance, lệnh, test, cấu trúc, hạn chế | Đề mục 7.1 yêu cầu README. Ví dụ in ra đối chiếu với định dạng thật của code |
| `docs/checklist-kiem-thu.md` | Unit test, 22 ca tích hợp có kết quả thật, kiểm thử bảo mật, việc làm tay | Ghi rõ cái gì **chưa** kiểm được |
| `docs/wireshark/HUONG-DAN.md` | Cách chụp 3 ảnh, bộ lọc, mẫu giải thích | Máy chưa cài Wireshark nên **không có ảnh** |
| `docs/report/phan-C-protocol-va-file.md` | Phần báo cáo của C để Hoàng ghép | Số liệu lấy từ lần chạy thật |
| `docs/tien-do-va-ban-giao.md` | Cập nhật tiến độ | File này bị `.gitignore` chặn |

---

## 9. Bài học rút ra

1. **Tin dữ liệu từ ngoài là lỗi gốc.** Tên file, tên người gửi, độ dài, kích thước đều do người khác gửi. Mỗi giá trị đó cần được kiểm tra hoặc làm sạch trước khi dùng. Chỉ đúng với "người dùng bình thường" là chưa đủ.
2. **Mọi thao tác chờ mạng cần timeout**, nếu không một kết nối im lặng giữ tài nguyên mãi.
3. **Dùng lại phần dọn dẹp đã có.** Lỗi timeout tự đi vào khối `except` cũ, nên không cần viết thêm code xóa file.
4. **Quy ước chung (CONTRACT) có lý do thực tế.** Khai báo hằng số hai nơi, hay `from x import y`, đều gây lỗi âm thầm khi một nơi đổi.
5. **Test "xanh" chưa chắc là test đúng.** Đổi `DOWNLOAD_DIR` làm test ghi vào thư mục thật mà không báo lỗi. Test 13 đúng nhờ trùng hợp độ dài tên. Khi sửa code, tự hỏi "test này có còn kiểm tra đúng điều nó định kiểm tra không?".
6. **Khi kết quả test trái dự đoán, nghi test trước.** Hai lần trong giai đoạn C lỗi nằm ở script của tôi, không phải ở code.
7. **Chỉ sửa file của mình.** Lỗi trong `chat.py` hay `discovery.py` thì ghi lại và báo người phụ trách.
8. **Phân biệt "đã kiểm chứng" và "suy ra từ code".** Báo cáo ghi rõ chỗ nào là kết quả chạy thật, chỗ nào là suy luận.

---

## 10. Chưa làm / lưu ý

- Chưa chạy trên **2 máy thật**; chưa kiểm tra tay hiển thị khi đang gõ dở (đề mục 4.3).
- Chưa có ảnh Wireshark.
- Chưa sửa: giả mạo `HELLO`/`HI` (cần xác thực), tin chat chứa `\n` (`chat.py` của Huy), không giới hạn số kết nối.
- CONTRACT chưa cập nhật: tên file tạm hiện là `recv-xxxx.part`, CONTRACT ghi `<tên>.part`.
- Các hằng số `RECV_TIMEOUT`, `_BAD_CHARS`, `_RESERVED` nằm trong `filetransfer.py`, chưa hỏi nhóm.
- Tất cả thay đổi chưa commit.

## 11. Lệnh để tự chạy lại

Từ gốc repo:
```
python src/test_filetransfer.py     # 18 test của C
python src/test_integration.py      # 22 ca, 3 chương trình thật, 1-2 phút
python src/test_protocol.py
python src/test_chat.py
python src/test_discovery.py
git diff src/filetransfer.py        # xem lại đúng những dòng đã đổi
```

---

## 12. Giai đoạn H: lớp bảo mật (nhánh `c-security`, 29/11/2026)

Thiết kế và lý do chọn: `docs/bao-mat-thiet-ke.md`. Mục này ghi **code đã đổi thế nào và vì sao**.

### 12.1. `src/secure.py` (file mới): gom mọi thứ về bảo mật vào một chỗ

Ý tưởng: các file khác chỉ thêm **một dòng gọi hàm**, không tự xử lý TLS hay HMAC. Nhờ vậy dễ đọc, dễ test riêng, và nếu sau này đổi cách bảo mật thì chỉ sửa một file.

| Hàm | Làm gì | Vì sao viết như vậy |
|---|---|---|
| `gen_key()` | Ghi 32 byte ngẫu nhiên (`secrets.token_hex`) vào `lanchat.key` bằng `open(path, "x")` | Chế độ `"x"` báo lỗi nếu file đã có: không lỡ tay tạo khóa mới làm cả nhóm lệch khóa |
| `load_key()` | Đọc biến môi trường `LANCHAT_KEY`, không có thì đọc file; kiểm tra đúng 32 byte | Thiếu khóa trả `None`, khóa hỏng ném `ValueError`, để `lanchat.py` dừng với thông báo rõ ràng |
| `enable(key)` | Tạo hai "ngữ cảnh" TLS (server, client) dùng khóa PSK | Tạo một lần lúc khởi động, mọi kết nối dùng lại |
| `wrap_server` / `wrap_client` | Bắt tay TLS trên socket có sẵn | Chưa `enable()` thì trả lại socket nguyên: các unit test cũ chạy được, không phải sửa |
| `sign_hello` / `verify_hello` | Thêm / kiểm tra `\|timestamp\|mac` | So sánh mã bằng `hmac.compare_digest` (so sánh thời gian hằng, không lộ thông tin qua tốc độ so sánh) |

Hai dòng cấu hình TLS quan trọng:
```python
ctx.minimum_version = ssl.TLSVersion.TLSv1_3   # chỉ dùng TLS 1.3
server.num_tickets = 0                          # xem 12.6: lỗi mất dữ liệu
```

### 12.2. `chat.py`: bắt tay ở đâu là đúng?

**TRƯỚC**
```python
def _worker(conn, addr):
    try:
        conn.settimeout(HEADER_TIMEOUT)
        kind = protocol.read_until_bar(conn)
```
**SAU**
```python
def _worker(conn, addr):
    try:
        conn.settimeout(HEADER_TIMEOUT)
        conn = secure.wrap_server(conn)     # bắt tay TLS ở đây (không ở acceptor)
        kind = protocol.read_until_bar(conn)
```
**Vì sao đặt trong `_worker` mà không đặt trong vòng `accept`:** bắt tay phải chờ dữ liệu từ bên kia. Nếu làm trong thread acceptor, một kết nối mở ra rồi im lặng sẽ giữ acceptor, không ai khác kết nối được. Trong `_worker` mỗi kết nối có thread riêng, lại có sẵn timeout 10 giây.

**Vì sao lỗi bắt tay không làm chết thread:** `ssl.SSLError` là lớp con của `OSError`, nên khối `except (OSError, protocol.ProtocolError)` có sẵn bắt được, rồi đóng socket như mọi lỗi mạng khác. Không phải viết thêm xử lý lỗi.

Phía mở kết nối (`open_chat`) bắt tay ngay sau `create_connection`, khi socket còn timeout 3 giây:
```python
sock = socket.create_connection((peer["ip"], peer["port"]), timeout=state.CONNECT_TIMEOUT)
sock = secure.wrap_client(sock)
tls = secure.tag(sock)               # lấy ngay: nếu thua kết nối trùng, sock bị đóng ở dưới
sock.settimeout(None)
```

Làm sạch nội dung tin:
```python
# TRƯỚC
line = f"[{name}] {text}"
# SAU
line = ui.clean(f"[{name}] {text}")    # tin có xuống dòng không giả được dòng '[*] ...'
```
Hàm `clean` chuyển từ `filetransfer.py` (tên cũ `_printable`) sang `ui.py` để hai file dùng chung, thay vì chép hai bản.

### 12.3. `filetransfer.py`

```python
# TRƯỚC
with socket.create_connection((peer["ip"], peer["port"]), timeout=state.CONNECT_TIMEOUT) as sock:
# SAU
raw = socket.create_connection((peer["ip"], peer["port"]), timeout=state.CONNECT_TIMEOUT)
with secure.wrap_client(raw) as sock:          # bắt tay TLS trong thời hạn CONNECT_TIMEOUT
```
Phía nhận file **không phải sửa**: kết nối file đi qua `chat._worker`, đã được bọc TLS ở 12.2, nên `handle_incoming_file` nhận một socket TLS và dùng y như socket thường.

### 12.4. `discovery.py`

```python
# Gửi, TRƯỚC
msg = f"HELLO|{me['name']}|{me['port']}|{me['status']}".encode("utf-8")
# Gửi, SAU
msg = secure.sign_hello(f"HELLO|{me['name']}|{me['port']}|{me['status']}").encode("utf-8")

# Nhận, TRƯỚC
parts = data.decode("utf-8").split("|")
# Nhận, SAU
text = secure.verify_hello(data.decode("utf-8"))   # sai chữ ký / lệch giờ -> None
if text is None:
    return None
parts = text.split("|")
```
Kiểm tra chữ ký **trước** khi tách trường. Phần kiểm tra cũ (đủ 4 trường, port, status) giữ nguyên, chỉ chạy trên phần đã được xác thực.

### 12.5. `lanchat.py`

- `--name` không còn bắt buộc khi chạy `--gen-key` (tạo khóa không cần tên).
- `setup_security()`: không có khóa thì **dừng** kèm hướng dẫn; chỉ chạy không mã hóa khi người dùng tự gõ `--insecure`. Lý do: nếu chương trình tự chuyển sang không mã hóa khi thiếu khóa hay bắt tay lỗi, kẻ gian chỉ cần làm hỏng bắt tay là ép được hai bên nói chuyện dạng chữ thường.
- Hẹn giờ 15 giây (`threading.Timer`, đặt `daemon = True` để không giữ chương trình lại khi `/quit`): chưa thấy ai thì in dòng nhắc kiểm tra khóa và giờ. Lý do: sai khóa hoặc lệch giờ thì gói `HELLO` bị bỏ **im lặng** (quy ước CONTRACT §2), người dùng chỉ thấy "không có ai" mà không biết vì sao.

### 12.6. Lỗi thật tìm ra trong lúc làm: session ticket làm mất dữ liệu

**Hiện tượng.** Test bắt tay cùng khóa chạy riêng thì đạt, chạy trong cả bộ test thì thỉnh thoảng hỏng: server không nhận được dữ liệu.

**Điều tra.** Test lúc được lúc không là dấu hiệu của lỗi phụ thuộc thời điểm. Ở TLS 1.3, sau khi bắt tay xong server gửi thêm "session ticket" (vé để lần sau kết nối lại nhanh). Client trong test (giống bên gửi file trong app) gửi xong đóng ngay, **chưa đọc** vé. Trên Windows, đóng socket khi bộ đệm nhận còn dữ liệu chưa đọc thì hệ điều hành gửi **RST** (hủy ngang) thay vì **FIN** (đóng bình thường); bên kia có thể mất phần dữ liệu chưa kịp đọc.

**Kiểm chứng giả thuyết** (không đoán): chạy 30 lần mỗi trường hợp.

| Cấu hình | Kết quả |
|---|---|
| Có session ticket (mặc định) | 5 đạt / **25 hỏng** |
| `num_tickets = 0` | **30 đạt** / 0 hỏng |

**Sửa:** `server.num_tickets = 0`. App không dùng tính năng kết nối lại nhanh nên không mất gì.
**Vì sao quan trọng:** nếu không phát hiện ở test, lỗi này sẽ làm **file gửi qua mạng thỉnh thoảng bị cụt** trên Windows, rất khó gỡ lúc demo.

### 12.7. Hai lỗi nhỏ khác

1. **`Connected to Hoang (...) [None]`** (thấy trong log ca 18): hai bên `/chat` nhau cùng lúc, kết nối thua bị đóng, sau đó mới hỏi phiên bản TLS trên socket đã đóng nên được `None`. Sửa: lấy phiên bản (`tls = secure.tag(sock)`) ngay sau bắt tay.
2. **Lỗi trong test, không phải app:** ca 8 gõ `/chat Nam` khi Huy chưa nhận được `HELLO` của Nam (log cho thấy dòng `Không tìm thấy 'Nam'` hiện **trước** `Nam is online`). Sửa: ca 2 chờ mọi người thấy đủ nhau. Có thêm instance Evil nên khởi động chậm hơn, lỗi chờ thiếu mới lộ ra.

### 12.8. Test

| Test | Kiểm tra | Kết quả |
|---|---|---|
| `test_secure.py` (mới, 14 test) | Tạo/đọc khóa, không ghi đè, khóa hỏng; ký và kiểm tra `HELLO`, sửa nội dung, sai khóa, phát lại sau 30 giây (giả lập giờ bằng `patch.object(secure.time, "time", ...)`); bắt tay đúng/sai khóa qua `socketpair` | 14/14, lặp 15 lần |
| `test_integration.py` (sửa) | Ba instance dùng chung khóa ngẫu nhiên qua `LANCHAT_KEY`; frame tự tạo đi qua TLS bằng đúng khóa; thêm ca 23–27 | 27/27, 2 lần |
| Test cũ | Chạy ở chế độ không mã hóa (chưa `enable()`) | Đều đạt, không sửa |

### 12.9. Bài học thêm

9. **Test chập chờn là thông tin, không phải xui.** Lỗi session ticket chỉ lộ ra vì một test thỉnh thoảng hỏng. Thay vì chạy lại cho tới khi xanh, tìm nguyên nhân rồi **đo** (30 lần có/không) để chắc giả thuyết đúng.
10. **Thiết kế để code cũ không phải biết về bảo mật.** Nhờ `ssl.SSLError` là `OSError` và socket TLS dùng như socket thường, phần lớn code của Hoàng, Huy, Nam giữ nguyên; chỉ thêm vài dòng gọi `secure`.
11. **Không tự lùi về chế độ yếu.** Mọi "tiện lợi" kiểu tự tắt mã hóa khi lỗi đều là lỗ hổng.
