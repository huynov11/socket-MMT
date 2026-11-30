"""Test hồi quy bảo mật (docs/bao-mat-thiet-ke-v2.md mục 3). Chạy từ gốc repo: python src/test_security.py

Trước khi có lớp bảo mật, 6 ca dưới đây đều thành công với kẻ gian (đã chạy thật). Khi bật bảo mật, cả 6 phải BỊ CHẶN.
Kẻ gian = socket thô tự viết frame V2, KHÔNG có khóa nhóm (hoặc có khóa khác). Chạy trên loopback.
"""
import os
import socket
import ssl
import tempfile
import threading
import time
import uuid

import auth
import chat
import discovery
import events
import filetransfer
import protocol
import secure
import state
import storage

KEY, WRONG = os.urandom(32), os.urandom(32)
crashes = []                                      # thread chết vì lỗi không được bắt (vd. khi hủy file qua TLS)
threading.excepthook = lambda a: crashes.append(f"{a.thread.name}: {a.exc_type.__name__}: {a.exc_value}")
log = []
events.subscribe(lambda kind, data: log.append((kind, data)))


def wait(cond, what, timeout=3):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError(what)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def closed_by_peer(s, timeout=3):
    s.settimeout(timeout)
    try:
        while True:
            if s.recv(4096) == b"":
                return True
    except (ConnectionResetError, ConnectionAbortedError):
        return True
    except socket.timeout:
        return False


def tls(sock, key=KEY):
    """Bắt tay TLS-PSK phía client bằng khóa tùy ý (khóa nhóm, hoặc khóa sai của kẻ gian)."""
    ctx = secure._context(ssl.PROTOCOL_TLS_CLIENT)
    ctx.set_psk_client_callback(lambda hint: ("lanlink", key))
    return ctx.wrap_socket(sock)


def signed(uid, name, port, key=KEY):
    """HELLO2 ký bằng khóa tùy ý (key=None: không ký)."""
    data = protocol.encode_hello(uid, name, port, "online", ["chat", "file"])
    if key is None:
        return data
    import hashlib
    import hmac
    body = data + f"{int(time.time())}|".encode()
    return body + hmac.new(key, body, hashlib.sha256).hexdigest().encode() + b"|"


def connect(source="127.0.0.1"):
    return socket.create_connection(("127.0.0.1", PORT), timeout=3, source_address=(source, 0))


def offers(tid=None):
    return [d for k, d in log if k == "file_offer" and (tid is None or d["transfer_id"] == tid)]


# ---------- chuẩn bị: DB tạm, tài khoản Nam, bật bảo mật, server ----------
tmp = tempfile.mkdtemp(prefix="lanlink-sec-")
storage.open_db(os.path.join(tmp, "db.sqlite"))
ME = auth.register("namsec", "Nam", "matkhau123")["user_id"]
PORT = free_port()
state.reset()
with state.lock:
    state.me.update(user_id=ME, name="Nam", port=PORT, status="online", caps=["chat", "file"])
    state.download_dir = os.path.join(tmp, "downloads")
secure.enable(KEY)
chat.start_server(PORT)
QUAN = str(uuid.uuid4())

# ---------- 1. HELLO2 giả không ghi đè được peer đang online ----------
discovery.handle_packet(signed(QUAN, "Quan", 6000), "192.168.1.50")
assert state.peers[QUAN]["name"] == "Quan", "HELLO2 ký đúng khóa phải được nhận"
for fake in (signed(QUAN, "Giám đốc", 9999, key=None),            # không ký
             signed(QUAN, "Giám đốc", 9999, key=WRONG),           # ký bằng khóa khác
             signed(QUAN, "Quan", 6000).replace(b"|6000|", b"|9999|")):   # sửa gói thật
    discovery.handle_packet(fake, "192.168.1.77")
p = state.peers[QUAN]
assert (p["name"], p["port"], p["ip"]) == ("Quan", 6000, "192.168.1.50"), f"1. peer bị ghi đè: {p}"

# ---------- 2. Gói HELLO2 rác không làm ngập danh sách peer ----------
n = len(state.peers)
for i in range(2000):
    discovery.handle_packet(signed(str(uuid.uuid4()), f"Bot{i}", 5000, key=None if i % 2 else WRONG), "10.1.0.9")
assert len(state.peers) == n, f"2. thêm {len(state.peers) - n} peer giả"

# ---------- 3. Giả danh người offline để hiện hộp thoại nhận file ----------
GHOST = str(uuid.uuid4())
discovery.handle_packet(signed(GHOST, "Cô Lan (phòng Kế toán)", 7000, key=None), "127.0.0.1")
assert GHOST not in state.peers, "3. HELLO2 không ký không được tạo peer"
s = connect()                                                      # FILE2 dạng chữ thường
s.sendall(protocol.encode_file(GHOST, str(uuid.uuid4()), "luong_thang_11.exe", 1000))
assert closed_by_peer(s), "3. FILE2 không TLS phải bị đóng"
s.close()
try:                                                               # FILE2 qua TLS sai khóa
    tls(connect(), WRONG).close()
    raise AssertionError("3. TLS sai khóa phải bắt tay thất bại")
except ssl.SSLError:
    pass
time.sleep(0.3)
assert offers() == [], "3. không được hiện hộp thoại nhận file cho kẻ gian"

# ---------- 4. HI2 giả danh không đè được kết nối chat thật ----------
real = tls(connect())
protocol.send(real, protocol.encode_hi(QUAN, "Quan"))
assert protocol.read_hi(real) == (ME, "Nam")
wait(lambda: chat.get_conn(QUAN) is not None, "kết nối thật qua TLS phải được nhận")
conn = chat.get_conn(QUAN)
assert isinstance(conn.sock, ssl.SSLSocket), "kết nối chat phải chạy trong TLS"
fake = connect()                                                   # kẻ gian, không TLS
fake.sendall(protocol.encode_hi(QUAN, "Quan") + protocol.encode_msg(str(uuid.uuid4()), "chuyển tiền đi"))
assert closed_by_peer(fake), "4. HI2 không TLS phải bị đóng"
fake.close()
try:
    tls(connect(), WRONG).close()
    raise AssertionError("4. TLS sai khóa phải bắt tay thất bại")
except ssl.SSLError:
    pass
time.sleep(0.3)
assert chat.get_conn(QUAN) is conn, "4. kết nối thật bị thay"

# ---------- 5. Tin giả không vào lịch sử; tin thật vẫn đi ----------
assert not any(m["text"] == "chuyển tiền đi" for m in chat.history(QUAN)), "5. tin giả bị lưu"
mid = str(uuid.uuid4())
protocol.send(real, protocol.encode_msg(mid, "tin thật của Quan"))
assert protocol.read_chat_frame(real) == ("ACK2", mid), "kết nối thật phải còn chạy"
assert [m["text"] for m in chat.history(QUAN)] == ["tin thật của Quan"]

# ---------- 6. Kết nối im lặng từ 1 IP không chiếm hết suất worker ----------
silent = [connect() for _ in range(10)]                           # 10 kết nối không gửi gì từ 127.0.0.1
time.sleep(0.5)
shut = sum(closed_by_peer(x, timeout=0.3) for x in silent)
assert shut == 10 - state.MAX_PREAUTH_PER_IP, f"6. phải đóng ngay {10 - state.MAX_PREAUTH_PER_IP}, đã đóng {shut}"
try:                                                               # người khác (IP khác) vẫn vào được
    other = tls(connect("127.0.0.2"))
except OSError as exc:                                             # máy không cho bind 127.0.0.2
    other = None
    print(f"  (bỏ qua ý 'IP khác vẫn vào được': {exc})")
if other is not None:
    OTHER = str(uuid.uuid4())
    protocol.send(other, protocol.encode_hi(OTHER, "Huy"))
    assert protocol.read_hi(other) == (ME, "Nam"), "6. IP khác phải vào được khi 1 IP đang bị giới hạn"
    other.close()
wait(lambda: all(closed_by_peer(x, timeout=0.1) for x in silent), "6. kết nối im lặng phải bị đóng sau PREAUTH_TIMEOUT",
     timeout=state.PREAUTH_TIMEOUT + 2)
for x in silent:
    x.close()
again = tls(connect())                                             # hết bị giới hạn sau khi các kết nối kia đóng
protocol.send(again, protocol.encode_hi(str(uuid.uuid4()), "Hoang"))
assert protocol.read_hi(again) == (ME, "Nam")
again.close()

# ---------- 7. Hủy file đang nhận qua TLS: không thread nào chết, không sót .part ----------
SENDER = str(uuid.uuid4())
discovery.handle_packet(signed(SENDER, "Hoàng", 5003), "127.0.0.1")
tid = str(uuid.uuid4())
f = tls(connect())
protocol.send(f, protocol.encode_file(SENDER, tid, "video.bin", 50_000_000))
wait(lambda: offers(tid), "FILE2 qua TLS từ peer hợp lệ phải hiện hộp thoại")
filetransfer.answer_offer(tid, True)
assert protocol.read_file_reply(f)[0] == "FILE_ACCEPT2"
f.sendall(os.urandom(1_000_000))
wait(lambda: state.transfers[tid]["done"] > 0, "phải bắt đầu nhận byte")
filetransfer.cancel(tid)                                           # shutdown socket TLS từ thread khác
wait(lambda: state.transfers[tid]["status"] == "cancelled", "hủy phải về trạng thái cancelled", timeout=5)
f.close()
time.sleep(0.3)
leftover = [x for x in os.listdir(state.download_dir) if x.endswith(".part")]
assert leftover == [], f"7. còn sót file tạm: {leftover}"

chat.stop()
secure.disable()
assert crashes == [], f"có thread chết vì lỗi không được bắt: {crashes}"
print("test_security: OK")
