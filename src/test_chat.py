"""Test chat.py V2. Chạy từ gốc repo: python src/test_chat.py

chat.py thật chạy trong process này; "người khác" là socket thô tự viết frame V2.
"""
import os
import socket
import tempfile
import threading
import time
import uuid

import auth
import chat
import events
import filetransfer
import protocol
import state
import storage

log = []
events.subscribe(lambda kind, data: log.append((kind, data)))


def make_id(first):
    """UUID4 hợp lệ bắt đầu bằng ký tự hex cho trước (để điều khiển thứ tự so sánh ID)."""
    return first + str(uuid.uuid4())[1:]


def wait(cond, what, timeout=3):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError(f"{what}\n  log cuối = {log[-8:]}")


def got(kind, **match):
    return any(k == kind and all(d.get(x) == v for x, v in match.items()) for k, d in log)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def closed_by_peer(s):
    s.settimeout(3)
    try:
        while True:
            if s.recv(4096) == b"":
                return True
    except ConnectionResetError:
        return True
    except socket.timeout:
        return False


def add_peer(uid, name, port=1):
    with state.lock:
        state.peers[uid] = {"name": name, "ip": "127.0.0.1", "port": port, "status": "online",
                            "caps": ["chat"], "last_seen": time.monotonic()}


def connect_as(uid, name):
    """Giả làm peer `uid` mở kết nối chat tới mình; đọc HI2 trả lời."""
    s = socket.create_connection(("127.0.0.1", MY_PORT), timeout=3)
    protocol.send(s, protocol.encode_hi(uid, name))
    assert protocol.read_hi(s) == (ME, "Bo")
    return s


class FakePeer:
    """Giả làm peer đang nghe TCP để mình open_chat tới."""

    def __init__(self, uid, name):
        self.uid, self.name, self.srv = uid, name, socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen()
        self.srv.settimeout(3)
        add_peer(uid, name, self.srv.getsockname()[1])

    def accept(self, reply_uid=None):
        conn, _ = self.srv.accept()
        conn.settimeout(3)
        assert protocol.read_hi(conn) == (ME, "Bo")
        protocol.send(conn, protocol.encode_hi(reply_uid or self.uid, self.name))
        return conn


def bg(fn, *args):
    t = threading.Thread(target=fn, args=args, daemon=True)
    t.start()
    return t


# ---------- chuẩn bị: DB tạm, 1 tài khoản, server ----------
storage.open_db(os.path.join(tempfile.mkdtemp(prefix="lanlink-chat-"), "db.sqlite"))
ME = make_id("8")
storage.create_user(ME, "bo", auth.hash_password("matkhau123"), "Bo")
MY_PORT = free_port()
with state.lock:
    state.me.update(user_id=ME, name="Bo", port=MY_PORT)
chat.start_server(MY_PORT)

# ---------- 1. peer mở chat tới mình; tin đến khi chưa xem -> unread, ACK sau khi lưu ----------
AN = make_id("a")
an = connect_as(AN, "An")
wait(lambda: got("connection_changed", peer_id=AN, state="connected"), "phải báo connected")
M1, M2 = str(uuid.uuid4()), str(uuid.uuid4())
protocol.send(an, protocol.encode_msg(M1, "xin chào"))
protocol.send(an, protocol.encode_msg(M2, "có | không 🙂"))
assert protocol.read_chat_frame(an) == ("ACK2", M1)
assert protocol.read_chat_frame(an) == ("ACK2", M2)
assert state.unread[AN] == 2
assert [m["text"] for m in chat.history(AN)] == ["xin chào", "có | không 🙂"]
assert storage.unread_counts(ME) == {AN: 2}

# ---------- 2. gửi lại cùng message_id (mất ACK) -> vẫn ACK, không lưu/báo 2 lần ----------
n_events = sum(1 for k, _ in log if k == "message_added")
protocol.send(an, protocol.encode_msg(M1, "xin chào"))
assert protocol.read_chat_frame(an) == ("ACK2", M1)
assert len(chat.history(AN)) == 2 and state.unread[AN] == 2
assert sum(1 for k, _ in log if k == "message_added") == n_events

# ---------- 3. đang xem An -> đọc hết, tin mới không tính unread ----------
chat.set_current(AN)
assert AN not in state.unread and storage.unread_counts(ME) == {}
assert got("unread_changed", peer_id=AN, count=0)
protocol.send(an, protocol.encode_msg(str(uuid.uuid4()), "đang xem"))
protocol.read_chat_frame(an)
assert AN not in state.unread and storage.unread_counts(ME) == {}

# ---------- 4. mình gửi: pending -> sent -> delivered khi có ACK2 ----------
add_peer(AN, "An")
m = chat.send_text(AN, "chào An")
assert m["status"] == "sent"
kind, mid, text = protocol.read_chat_frame(an)
assert (kind, text) == ("MSG2", "chào An") and mid == m["id"]
protocol.send(an, protocol.encode_ack(mid))
wait(lambda: storage.get_message(ME, mid)["status"] == "delivered", "ACK2 phải đổi sang delivered")
assert got("message_status", msg_id=mid, status="delivered")
protocol.send(an, protocol.encode_ack(mid))                     # ACK lặp: không lỗi
protocol.send(an, protocol.encode_ack(str(uuid.uuid4())))       # ACK cho tin không có: bỏ qua

# ---------- 5. PING2 -> trả PONG2; PONG2 và CALL_* -> chuyển cho monitor/voice ----------
pongs, calls = [], []
chat.on_pong = lambda p, pid: pongs.append((p, pid))
chat.on_call = lambda p, f: calls.append((p, f))
PID, CID = str(uuid.uuid4()), str(uuid.uuid4())
protocol.send(an, protocol.encode_ping(PID))
assert protocol.read_chat_frame(an) == ("PONG2", PID)
protocol.send(an, protocol.encode_pong(PID))
protocol.send(an, protocol.encode_call_busy(CID))
wait(lambda: pongs == [(AN, PID)] and calls == [(AN, ("CALL_BUSY2", CID))], "PONG2/CALL_* phải tới hook")
chat.on_pong = chat.on_call = None

# ---------- 6. mình open_chat tới peer đang nghe ----------
CU = make_id("c")                                     # CU > ME
cu = FakePeer(CU, "Cu")
t = bg(chat.open_chat, CU)
cu_conn = cu.accept()
t.join(3)
assert chat.get_conn(CU) is not None and got("connection_changed", peer_id=CU, state="connected")
chat.send_text(CU, "tiếng Việt có dấu")
assert protocol.read_chat_frame(cu_conn)[2] == "tiếng Việt có dấu"

# ---------- 7. kết nối trùng: CU (ID lớn hơn) mở thêm -> giữ kết nối do mình mở ----------
cu_dup = socket.create_connection(("127.0.0.1", MY_PORT), timeout=3)
protocol.send(cu_dup, protocol.encode_hi(CU, "Cu"))
assert protocol.read_hi(cu_dup) == (ME, "Bo")
assert closed_by_peer(cu_dup), "kết nối do Cu mở phải bị đóng"
chat.send_text(CU, "vẫn kết nối cũ")
assert protocol.read_chat_frame(cu_conn)[2] == "vẫn kết nối cũ"

# ---------- 8. kết nối trùng: AI (ID nhỏ hơn) -> kết nối của AI thắng, không báo mất kết nối ----------
AI = make_id("1")
ai = FakePeer(AI, "Ai")
t = bg(chat.open_chat, AI)
ai_mine = ai.accept()
t.join(3)
ai_theirs = connect_as(AI, "Ai")
assert closed_by_peer(ai_mine), "kết nối do mình mở phải bị đóng"
before = len(log)
chat.send_text(AI, "qua kết nối của Ai")
assert protocol.read_chat_frame(ai_theirs)[2] == "qua kết nối của Ai"
time.sleep(0.2)
assert not any(k == "connection_changed" and d["peer_id"] == AI and d["state"] == "closed"
               for k, d in log[before:]), "thay kết nối không được báo đóng"

# ---------- 9. peer trả HI2 sai ID -> từ chối ----------
XX = make_id("d")
xx = FakePeer(XX, "Xx")
t = bg(chat.open_chat, XX)
fake = xx.accept(reply_uid=make_id("e"))
t.join(3)
assert chat.get_conn(XX) is None and got("connection_changed", peer_id=XX, state="failed")

# ---------- 10. BYE2 / crash / dữ liệu sai ----------
protocol.send(ai_theirs, protocol.encode_bye())
wait(lambda: got("connection_changed", peer_id=AI, state="closed", reason="bye"), "BYE2 phải được báo")
cu_conn.close()
wait(lambda: got("connection_changed", peer_id=CU, state="closed", reason="lost"), "mất kết nối phải được báo")
GA = make_id("2")
ga = connect_as(GA, "Garbage")
ga.sendall(b"MSG2|khong-phai-id|1|x")
wait(lambda: got("connection_changed", peer_id=GA, state="closed", reason="invalid"), "frame sai -> đóng")
assert got("service_error", where="chat")

# ---------- 11. gửi khi peer offline -> failed; gửi lại cùng ID khi online -> bên nhận bỏ trùng ----------
with state.lock:
    state.peers.pop(CU, None)
m = chat.send_text(CU, "lúc offline")
assert m["status"] == "failed" and got("connection_changed", peer_id=CU, state="failed", reason="offline")
cu2 = FakePeer(CU, "Cu")
t = bg(chat.send_text, CU, "lúc offline", m["id"])
c2 = cu2.accept()
while True:                                         # kết nối mở lại ngay sau khi kết nối cũ mất: tin chưa ACK cũ được gửi lại trước
    f = protocol.read_chat_frame(c2)
    if f[0] == "MSG2" and f[1] == m["id"]:
        break
assert f == ("MSG2", m["id"], "lúc offline")
t.join(3)
assert storage.get_message(ME, m["id"])["status"] == "sent"
try:
    chat.send_text(CU, "x" * (state.MAX_MSG + 1))
    raise AssertionError("tin quá dài phải bị từ chối")
except ValueError:
    pass

# ---------- 12. 2 chiều cùng lúc nhiều tin: frame không bị chen (gửi tin + trả ACK trên cùng socket) ----------
N = 200
peer_got = []


def peer_reader():
    while len(peer_got) < N:
        f = protocol.read_chat_frame(c2)
        if f[0] == "MSG2" and f[2].startswith("từ Bo"):          # bỏ qua tin cũ được gửi lại
            peer_got.append(f[2])


def peer_flood():
    for i in range(N):
        protocol.send(c2, protocol.encode_msg(str(uuid.uuid4()), f"từ Cu {i}"))


r, w = bg(peer_reader), bg(peer_flood)
for i in range(N):
    chat.send_text(CU, f"từ Bo {i} " + "x" * 3000)
r.join(10)
w.join(10)
assert peer_got == [f"từ Bo {i} " + "x" * 3000 for i in range(N)]
wait(lambda: sum(1 for x in chat.history(CU, limit=1000) if x["text"].startswith("từ Cu")) == N,
     "mình phải nhận đủ tin của Cu")

# ---------- 13. worker: rác bị đóng, kết nối im lặng không chặn người khác, FILE2 chuyển đi ----------
files = []
real = filetransfer.handle_incoming_file
filetransfer.handle_incoming_file = lambda sock, addr: files.append(protocol.read_until_bar(sock))
s = socket.create_connection(("127.0.0.1", MY_PORT))
s.sendall(f"FILE2|{AN}|".encode())
wait(lambda: files == [AN], "kết nối FILE2 phải giao cho filetransfer")
s.close()
filetransfer.handle_incoming_file = real
for junk in (b"XYZ|", b"HI|An|", b"HI2|abc|An|", f"HI2|{ME}|Bo|".encode(),  # rác, V1, ID sai, ID của mình
             f"HI2|{AN}|a\nb|".encode(), b"A" * 300):
    s = socket.create_connection(("127.0.0.1", MY_PORT))
    s.sendall(junk)
    assert closed_by_peer(s), f"rác {junk[:12]!r} phải bị đóng"
    s.close()
state.HEADER_TIMEOUT = 1
silent = socket.create_connection(("127.0.0.1", MY_PORT))     # mở rồi im lặng
DA = make_id("3")
da = connect_as(DA, "Dao")                                     # người khác vẫn vào được
protocol.send(da, protocol.encode_msg(str(uuid.uuid4()), "hello"))
wait(lambda: state.unread.get(DA) == 1, "kết nối im lặng không được làm treo server")
assert closed_by_peer(silent), "kết nối im lặng quá HEADER_TIMEOUT phải bị đóng"

# ---------- 14. leave / close_all gửi BYE2 ----------
assert protocol.read_chat_frame(da)[0] == "ACK2"                # ACK cho "hello" ở trên
chat.leave(DA)
assert protocol.read_chat_frame(da) == ("BYE2",)
assert chat.get_conn(DA) is None and got("connection_changed", peer_id=DA, reason="leave")
assert chat.get_conn(AN) is not None
chat.stop()
assert protocol.read_chat_frame(an) == ("BYE2",)
assert protocol.read_chat_frame(c2) == ("BYE2",)
with state.lock:
    assert state.chats == {}
try:                                                           # server đã đóng
    socket.create_connection(("127.0.0.1", MY_PORT), timeout=1).close()
    raise AssertionError("stop() phải đóng cổng nghe")
except OSError:
    pass
chat.start_server(MY_PORT)                                     # mở lại được ngay (đăng nhập lại)
chat.stop()

print("test_chat: OK")
