# test_integration.py (C): kiểm thử tích hợp end-to-end, CÓ bảo mật (TLS-PSK + ký HELLO).
# Chạy 3 instance lanchat.py THẬT trên loopback (Nam:5101, Hoang:5102, Huy:5103, UDP 9999,
# broadcast 127.255.255.255) dùng chung một khóa ngẫu nhiên, và 1 instance Evil:5104 dùng khóa KHÁC.
# Gõ lệnh qua stdin như người dùng rồi đọc stdout để kiểm tra.
# Chạy từ gốc repo:  python src/test_integration.py      (khoảng 1-2 phút, tạm dùng ~400 MB đĩa)
# Không chạy được khi đang mở lanchat.py khác dùng các cổng trên.
import hashlib
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import secure  # noqa: E402  (để tự mở kết nối TLS bằng đúng khóa của nhóm)

SCR = tempfile.mkdtemp(prefix="lanchat_e2e_")   # mỗi instance một thư mục làm việc -> downloads/ riêng
KEY = secrets.token_hex(32)                      # khóa của nhóm trong lần test này
WRONG_KEY = secrets.token_hex(32)
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
secure.enable(bytes.fromhex(KEY))
results = []


class Peer:
    def __init__(self, name, port, key=KEY):
        self.name, self.port = name, port
        self.dir = os.path.join(SCR, name)
        os.makedirs(self.dir, exist_ok=True)
        self.lines = []
        self.p = subprocess.Popen(
            [sys.executable, "-u", "-B", os.path.join(REPO, "src", "lanchat.py"),
             "--name", name, "--port", str(port), "--broadcast", "127.255.255.255"],
            cwd=self.dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", bufsize=1, env=dict(ENV, LANCHAT_KEY=key))
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.p.stdout:
            self.lines.append(line.rstrip("\n"))

    def cmd(self, text):
        self.p.stdin.write(text + "\n")
        self.p.stdin.flush()

    def mark(self):
        return len(self.lines)

    def wait(self, text, since=0, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            for line in self.lines[since:]:
                if text in line:
                    return line
            time.sleep(0.05)
        return None

    def alive(self):
        return self.p.poll() is None

    def downloads(self):
        d = os.path.join(self.dir, "downloads")
        return sorted(os.listdir(d)) if os.path.isdir(d) else []


def check(case, ok, evidence):
    results.append((case, "PASS" if ok else "FAIL", evidence))
    print(f"[{'PASS' if ok else 'FAIL'}] {case} :: {evidence}", flush=True)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def raw(port, data, close_after=0.0, tls=True):
    """Tự mở kết nối và gửi byte tùy ý. tls=True: qua TLS bằng khóa đang bật trong module secure."""
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    if tls:
        s = secure.wrap_client(s)
    s.sendall(data)
    time.sleep(close_after)
    s.close()


nam, hoang, huy = Peer("Nam", 5101), Peer("Hoang", 5102), Peer("Huy", 5103)
evil = Peer("Evil", 5104, key=WRONG_KEY)    # cùng mạng, khác khóa: không được thấy ai, không ai thấy nó

# 1. Khởi động + discovery
ok = all(p.wait("Listening on TCP port", timeout=10) for p in (nam, hoang, huy))
check("1. Khởi động 3 instance", ok, "cả 3 in '[*] Listening on TCP port ...'")
ok = all(p.wait(f"{other} is online", timeout=15)   # mỗi người phải thấy đủ 2 người kia trước khi /chat
         for p in (nam, hoang, huy) for other in ("Nam", "Hoang", "Huy") if other != p.name)
check("2. Phát hiện nhau qua UDP broadcast", bool(ok), nam.wait("Hoang is online") or "không thấy")

# 3. /list
m = nam.mark(); nam.cmd("/list")
line = nam.wait("Hoang", since=m, timeout=5)
check("3. /list hiện người online", bool(line and nam.wait("Huy", since=m, timeout=2)), line or "không thấy")

# 4. /chat + gửi tin tiếng Việt có dấu '|'
m = nam.mark(); nam.cmd("/chat Hoang")
line = nam.wait("Connected to Hoang", since=m)
check("4. /chat Hoang qua TLS (dòng kết nối có [TLSv1.3])", bool(line and "[TLSv1.3]" in line), line or "không thấy")
mh = hoang.mark(); nam.cmd("xin chào | có dấu")
line = hoang.wait("New message from Nam (1 unread)", since=mh)
check("5. Tin đến người chưa mở chat -> đếm unread", bool(line), line or "không thấy")
mh = hoang.mark(); hoang.cmd("/chat Nam")
ok = hoang.wait("Switched to Nam", since=mh) and hoang.wait("[Nam] xin chào | có dấu", since=mh)
check("6. /chat chuyển sang -> in lại tin chưa đọc (UTF-8 + '|')", bool(ok), hoang.wait("[Nam] xin chào", since=mh) or "không thấy")
m = nam.mark(); hoang.cmd("ok nhận rồi")
check("7. Chat hai chiều", bool(nam.wait("[Hoang] ok nhận rồi", since=m)), nam.wait("[Hoang]", since=m) or "không thấy")

# 8. Nhiều người: Huy nhắn Nam khi Nam đang chat với Hoang
m = nam.mark(); huy.cmd("/chat Nam"); huy.wait("Connected to Nam"); huy.cmd("Nam ơi")
line = nam.wait("New message from Huy (1 unread)", since=m)
check("8. Tin từ người thứ ba -> unread, không chen vào chat hiện tại", bool(line), line or "không thấy")

# 9. /send file 5 MB, so SHA-256
src = os.path.join(nam.dir, "slides.bin")
with open(src, "wb") as f:
    f.write(os.urandom(5 * 1024 * 1024))
m, mh = nam.mark(), hoang.mark()
nam.cmd(f"/send {src}")
done = nam.wait("Sending slides.bin (5.0 MB) ... 100% Done.", since=m, timeout=30)
recv = hoang.wait("Received slides.bin from Nam", since=mh, timeout=30)
time.sleep(0.3)
dst = os.path.join(hoang.dir, "downloads", "slides.bin")
same = os.path.exists(dst) and sha(dst) == sha(src)
progress = [l for l in nam.lines[m:] if "Sending slides.bin" in l]
check("9. /send 5 MB: tiến độ + SHA-256 khớp", bool(done and recv and same),
      f"{len(progress)} dòng tiến độ bên gửi; sha256 khớp = {same}")

# 10. Chat vẫn chạy khi đang gửi file lớn
big = os.path.join(nam.dir, "big.bin")
with open(big, "wb") as f:
    f.write(os.urandom(200 * 1024 * 1024))
m, mh = nam.mark(), hoang.mark()
nam.cmd(f"/send {big}"); time.sleep(0.05); nam.cmd("tin gửi trong lúc truyền file")
got = hoang.wait("[Nam] tin gửi trong lúc truyền file", since=mh, timeout=30)
fin = hoang.wait("Received big.bin from Nam", since=mh, timeout=90)
i_msg = next((i for i, l in enumerate(hoang.lines[mh:]) if "tin gửi trong lúc" in l), None)
i_fin = next((i for i, l in enumerate(hoang.lines[mh:]) if "Received big.bin" in l), None)
check("10. Chat trong lúc gửi file 200 MB", bool(got and fin),
      f"tin chat ở dòng {i_msg}, 'Received big.bin' ở dòng {i_fin} (tin đến trước khi xong file = {i_msg is not None and i_fin is not None and i_msg < i_fin})")

# 11. /send file không tồn tại
m = nam.mark(); nam.cmd("/send khong_co_file.txt")
line = nam.wait("Không tìm thấy file", since=m, timeout=5)
check("11. /send file không tồn tại -> báo lỗi", bool(line), line or "không thấy")

# 12. /status away
mh = hoang.mark(); nam.cmd("/status away")
line = hoang.wait("Nam is now away", since=mh, timeout=8)
check("12. /status away -> bên kia thấy ngay", bool(line), line or "không thấy")

# 13. Lệnh sai
m = nam.mark(); nam.cmd("/abc")
check("13. Lệnh sai -> hướng dẫn ngắn", bool(nam.wait("Lệnh không hợp lệ", since=m, timeout=5)), nam.wait("Lệnh", since=m) or "không thấy")

# 14. Dữ liệu rác qua TCP và UDP: không crash
raw(hoang.port, b"GARBAGE\x00\xff" + b"A" * 400 + b"|")             # rác bên trong TLS
raw(hoang.port, b"MSG|abc|hello")
try:
    raw(hoang.port, b"GARBAGE\x00\xff" * 50, close_after=0.3, tls=False)  # rác không TLS: bắt tay hỏng
except OSError:
    pass
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
for pkt in (b"HELLO|x", b"HELLO|Evil|99999|online", b"HELLO|Evil|5000|busy", b"\xff\xfe\x00junk"):
    u.sendto(pkt, ("127.255.255.255", 9999))
u.close(); time.sleep(1)
mh = hoang.mark(); nam.cmd("/chat Hoang"); nam.cmd("vẫn sống chứ?")
ok = hoang.alive() and hoang.wait("vẫn sống chứ?", since=mh, timeout=5) and not hoang.wait("Evil", timeout=0.5)
check("14. Gói rác TCP/UDP -> bỏ qua, không crash", bool(ok), f"Hoang còn chạy = {hoang.alive()}, không thêm peer 'Evil'")

# 15. Tên file ../ qua frame FILE tự tạo
before = set(os.listdir(SCR))
raw(hoang.port, b"FILE|Evil|../../x_traversal.txt|3|abc", close_after=0.5)
time.sleep(0.5)
ok = "x_traversal.txt" in hoang.downloads() and set(os.listdir(SCR)) == before \
     and not os.path.exists(os.path.join(hoang.dir, "x_traversal.txt"))
check("15. Tên file '../../x' -> chỉ lưu trong downloads/", ok, f"downloads/ = {hoang.downloads()}")

# 16. Đứt giữa chừng: khai 1 MB, gửi 100 KB rồi đóng
mh = hoang.mark()
raw(hoang.port, b"FILE|Evil|dut.bin|1048576|" + b"z" * 102400, close_after=0.2)
line = hoang.wait("Nhận dut.bin thất bại", since=mh, timeout=5)
time.sleep(0.3)
parts = [f for f in hoang.downloads() if f.endswith(".part") or f.startswith("dut")]
check("16. Đứt kết nối khi nhận -> báo [!], xóa .part", bool(line) and not parts, f"{line}; file sót = {parts}")

# 17. Kết nối im lặng không làm treo server
s = socket.create_connection(("127.0.0.1", hoang.port))
mh = hoang.mark(); nam.cmd("tin khi có kết nối im lặng")
ok = hoang.wait("tin khi có kết nối im lặng", since=mh, timeout=5)
check("17. Kết nối im lặng (kiểu nc) -> server vẫn phục vụ người khác", bool(ok), "tin chat vẫn đến")
s.close()

# 18. Hai bên /chat cùng lúc -> chỉ còn 1 kết nối, vẫn chat được
hoang.cmd("/chat Huy"); huy.cmd("/chat Hoang")
time.sleep(1.5)
m1, m2 = huy.mark(), hoang.mark()
hoang.cmd("chào Huy"); huy.cmd("chào Hoang")
ok = huy.wait("[Hoang] chào Huy", since=m1, timeout=5) and hoang.wait("[Huy] chào Hoang", since=m2, timeout=5)
check("18. Hai bên /chat cùng lúc -> vẫn chat hai chiều", bool(ok), "cả hai nhận được tin của nhau")

# 19. /leave
m = huy.mark(); hoang.cmd("/leave")
check("19. /leave -> bên kia báo rời chat", bool(huy.wait("Hoang left the chat", since=m, timeout=5)),
      huy.wait("left the chat", since=m) or "không thấy")

# 20. Tắt đột ngột bên gửi khi đang gửi file
mh = hoang.mark(); nam.cmd("/chat Hoang"); time.sleep(0.3)
nam.cmd(f"/send {big}")
started = hoang.wait("Receiving big.bin", since=mh, timeout=15)
nam.p.kill()
line = hoang.wait("thất bại", since=mh, timeout=10)
time.sleep(0.5)
leftover = [f for f in hoang.downloads() if f.endswith(".part")]
check("20. Tắt đột ngột bên gửi khi đang gửi file -> bên nhận xóa .part",
      bool(started and line) and not leftover and hoang.alive(), f"{line}; .part sót = {leftover}")

# 21. Peer biến mất -> offline sau ~10 s
off = hoang.wait("Nam went offline", since=mh, timeout=20)
lost = hoang.wait("Lost connection to Nam", since=mh, timeout=1)
check("21. Peer tắt đột ngột -> 'Lost connection' + 'went offline'", bool(off), f"{lost}; {off}")

# 22. /quit
m = hoang.mark(); huy.cmd("/quit")
try:
    huy.p.wait(timeout=10)
    quit_ok = huy.p.returncode == 0
except subprocess.TimeoutExpired:
    quit_ok = False
check("22. /quit thoát sạch", quit_ok, f"mã thoát = {huy.p.returncode}")

# ---------------- Bảo mật (docs/bao-mat-thiet-ke.md) ----------------
# 23. Khác khóa: không thấy nhau qua HELLO (Evil đã chạy suốt từ đầu, hơn 1 phút)
seen = hoang.wait("Evil is online", timeout=0.1) or evil.wait("is online", timeout=0.1)
check("23. Instance khác khóa: không thấy ai, không ai thấy nó", not seen and evil.alive(), seen or "không thấy nhau")

# 24. Dòng nhắc cho người sai khóa
line = evil.wait("Chưa thấy ai online", timeout=1)
check("24. Sai khóa -> sau 15 s có dòng nhắc kiểm tra khóa", bool(line), line or "không thấy")

# 25. Giả danh bằng TCP chữ thường (không TLS): bị bắt tay TLS chặn
mh = hoang.mark()
try:
    raw(hoang.port, b"HI|Quan|MSG|5|hello", close_after=0.5, tls=False)
except OSError:
    pass
leaked = hoang.wait("Quan", since=mh, timeout=1)
check("25. 'HI|Quan|' không TLS -> bị từ chối", not leaked and hoang.alive(), leaked or "không hiện gì")

# 26. Giả danh qua TLS nhưng sai khóa: bắt tay thất bại
mh = hoang.mark()
secure.enable(bytes.fromhex(WRONG_KEY))
try:
    raw(hoang.port, b"HI|Quan|MSG|5|hello", close_after=0.5)
    rejected = False
except OSError as e:
    rejected = True
    why = f"{type(e).__name__}: {e}"
finally:
    secure.enable(bytes.fromhex(KEY))
leaked = hoang.wait("Quan", since=mh, timeout=1)
check("26. TLS sai khóa -> bắt tay thất bại", rejected and not leaked, why if rejected else "bắt tay lại thành công")

# 27. Khóa hỏng -> chương trình dừng, không tự chạy không mã hóa
r = subprocess.run([sys.executable, "-B", os.path.join(REPO, "src", "lanchat.py"), "--name", "X", "--port", "5105",
                    "--broadcast", "127.255.255.255"], cwd=SCR, input="", capture_output=True, text=True,
                   encoding="utf-8", env=dict(ENV, LANCHAT_KEY="zz"), timeout=20)
check("27. Khóa sai định dạng -> dừng, mã 1", r.returncode == 1 and "Không bật được bảo mật" in r.stdout,
      r.stdout.strip().splitlines()[-1] if r.stdout.strip() else f"mã {r.returncode}")

for p in (nam, hoang, huy, evil):
    if p.alive():
        p.p.kill()

passed = sum(r[1] == "PASS" for r in results)
print("\n==== TỔNG KẾT ====")
print(f"{passed}/{len(results)} PASS")
for r in results:
    print(f"{r[1]} | {r[0]}")
time.sleep(0.5)   # chờ tiến trình con nhả file trước khi xóa
if passed == len(results):
    shutil.rmtree(SCR, ignore_errors=True)
else:   # giữ lại log để xem vì sao fail
    for p in (nam, hoang, huy, evil):
        with open(os.path.join(SCR, f"log_{p.name}.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(p.lines))
    print(f"Log giữ lại ở: {SCR}")
    sys.exit(1)
