"""Test filetransfer.py V2. Chạy từ gốc repo: python src/test_filetransfer.py"""
import hashlib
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
answer = {"mode": True}                      # cách "người dùng" trả lời lời mời nhận file


def on_event(kind, data):
    log.append((kind, data))
    if kind == "file_offer" and answer["mode"] is not None:
        filetransfer.answer_offer(data["transfer_id"], answer["mode"])


events.subscribe(on_event)


def new_id():
    return str(uuid.uuid4())


def wait(cond, what, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError(what)


def status(tid):
    with state.lock:
        return state.transfers[tid]["status"]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def add_peer(uid, port=1):
    with state.lock:
        state.peers[uid] = {"name": "P" + uid[:4], "ip": "127.0.0.1", "port": port, "status": "online",
                            "caps": ["chat", "file"], "last_seen": time.monotonic()}
    storage.upsert_peer(ME, uid, "P" + uid[:4])


def offer(sender, name, size, tid=None):
    """Giả làm người gửi: mở kết nối file tới mình và gửi FILE2."""
    s = socket.create_connection(("127.0.0.1", MY_PORT), timeout=5)
    tid = tid or new_id()
    protocol.send(s, protocol.encode_file(sender, tid, name, size))
    return s, tid


def downloads():
    return sorted(os.listdir(DL))


tmp = tempfile.mkdtemp(prefix="lanlink-ft-")
DL = os.path.join(tmp, "downloads")
storage.open_db(os.path.join(tmp, "db.sqlite"))
ME = new_id()
storage.create_user(ME, "me", auth.hash_password("matkhau123"), "Me")
MY_PORT = free_port()
with state.lock:
    state.me.update(user_id=ME, name="Me", port=MY_PORT)
    state.download_dir = DL
chat.start_server(MY_PORT)
S = new_id()
add_peer(S)

# ================= NHẬN =================
# --- 1. đồng ý -> nhận đủ, đổi tên từ .part, trả FILE_RESULT2 ok ---
data = os.urandom(300_000)
s, tid = offer(S, "báo cáo.pdf", len(data))
assert protocol.read_file_reply(s) == ("FILE_ACCEPT2", tid)
s.sendall(data)
assert protocol.read_file_result(s) == (tid, "ok", "ok")
s.close()
wait(lambda: status(tid) == "completed", "phải completed")
with open(os.path.join(DL, "báo cáo.pdf"), "rb") as f:
    assert f.read() == data
assert downloads() == ["báo cáo.pdf"]                       # không còn .part
assert storage.load_transfers(ME)[-1]["status"] == "completed"

# --- 2. trùng tên -> "tên (1).ext"; file rỗng vẫn nhận được ---
s, tid = offer(S, "báo cáo.pdf", 0)
assert protocol.read_file_reply(s)[0] == "FILE_ACCEPT2"
assert protocol.read_file_result(s)[1] == "ok"
s.close()
wait(lambda: status(tid) == "completed", "file rỗng phải completed")
assert downloads() == ["báo cáo (1).pdf", "báo cáo.pdf"]
assert os.path.getsize(os.path.join(DL, "báo cáo (1).pdf")) == 0

# --- 3. từ chối / hết giờ / quá lớn / tên nguy hiểm / người lạ ---
answer["mode"] = False
s, tid = offer(S, "x.txt", 5)
assert protocol.read_file_reply(s) == ("FILE_REJECT2", tid, "rejected")
s.close()
answer["mode"] = None
state.ACCEPT_TIMEOUT = 1
s, tid = offer(S, "x.txt", 5)
assert protocol.read_file_reply(s) == ("FILE_REJECT2", tid, "timeout")
s.close()
state.ACCEPT_TIMEOUT = 30
answer["mode"] = True
n_offers = sum(1 for k, _ in log if k == "file_offer")
for sender, name, size, reason in ((S, "x.bin", state.MAX_FILE_SIZE + 1, "too_large"),
                                   (S, "../../x.txt", 1, "invalid"),
                                   (S, "CON.txt", 1, "invalid"),
                                   (S, "a:b", 1, "invalid"),
                                   (S, "dot.", 1, "invalid"),
                                   (new_id(), "ok.txt", 1, "invalid")):      # người gửi không có trong LAN
    s, tid = offer(sender, name, size)
    assert protocol.read_file_reply(s) == ("FILE_REJECT2", tid, reason), name
    s.close()
assert sum(1 for k, _ in log if k == "file_offer") == n_offers, "từ chối ngay, không hỏi người dùng"
assert downloads() == ["báo cáo (1).pdf", "báo cáo.pdf"]

# --- 4. người gửi đứt giữa chừng -> failed, xóa .part ---
s, tid = offer(S, "dut.bin", 100_000)
protocol.read_file_reply(s)
s.sendall(b"x" * 1000)
s.close()
wait(lambda: status(tid) == "failed", "đứt giữa chừng phải failed")
assert "dut.bin" not in downloads() and not [f for f in downloads() if f.endswith(".part")]

# --- 5. mình hủy khi đang nhận -> cancelled, xóa .part ---
s, tid = offer(S, "huy.bin", 10_000_000)
protocol.read_file_reply(s)
s.sendall(b"x" * 100_000)
wait(lambda: status(tid) == "transferring", "phải đang nhận")
assert filetransfer.cancel(tid)
wait(lambda: status(tid) == "cancelled", "hủy phải cancelled")
s.close()
assert not [f for f in downloads() if f.endswith(".part") or f == "huy.bin"]

# --- 6. 2 file cùng tên nhận cùng lúc -> 2 tên khác nhau ---
socks = [offer(S, "cung.txt", 3) for _ in range(2)]
for s, tid in socks:
    protocol.read_file_reply(s)
for s, tid in socks:
    s.sendall(b"abc")
for s, tid in socks:
    assert protocol.read_file_result(s)[1] == "ok"
    s.close()
assert "cung.txt" in downloads() and "cung (1).txt" in downloads()

# ================= GỬI =================
src = os.path.join(tmp, "nguon.bin")
blob = os.urandom(5_000_000)
with open(src, "wb") as f:
    f.write(blob)


class FakeReceiver(threading.Thread):
    """Người nhận giả: nghe TCP, đọc FILE2, làm theo `plan`."""

    def __init__(self, plan):
        super().__init__(daemon=True)
        self.plan, self.srv = plan, socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen()
        self.uid = new_id()
        add_peer(self.uid, self.srv.getsockname()[1])
        self.got, self.header = b"", None
        self.start()

    def run(self):
        c, _ = self.srv.accept()
        c.settimeout(10)
        assert protocol.read_until_bar(c) == "FILE2"
        self.header = protocol.read_file_header(c)
        tid, size = self.header[1], self.header[3]
        if self.plan == "reject":
            protocol.send(c, protocol.encode_file_reject(tid, "rejected"))
        elif self.plan == "wait":
            time.sleep(3)
        else:
            protocol.send(c, protocol.encode_file_accept(tid))
            if self.plan == "die_mid":
                self.got = protocol.recv_exact(c, 1000)
            else:
                while len(self.got) < size:
                    part = c.recv(65536)
                    if not part:
                        break
                    self.got += part
                if self.plan == "ok":
                    protocol.send(c, protocol.encode_file_result(tid, "ok", "ok"))
        c.close()


r = FakeReceiver("ok")
before = sum(1 for k, _ in log if k == "transfer_updated")
tid = filetransfer.send_file(r.uid, src)
wait(lambda: status(tid) == "completed", "gửi phải completed", 15)
r.join(5)
assert hashlib.sha256(r.got).digest() == hashlib.sha256(blob).digest()
assert r.header[0] == ME and r.header[2] == "nguon.bin" and r.header[3] == len(blob)
updates = [d["transfer"] for k, d in log[before:] if k == "transfer_updated" and d["transfer"]["id"] == tid]
assert len(updates) < 100, "tiến độ phải được giới hạn, không báo mỗi chunk"
assert updates[-1]["done"] == len(blob) and updates[-1]["status"] == "completed"

r = FakeReceiver("reject")
tid = filetransfer.send_file(r.uid, src)
wait(lambda: status(tid) == "rejected", "bị từ chối phải rejected")

r = FakeReceiver("no_result")
tid = filetransfer.send_file(r.uid, src)
wait(lambda: status(tid) == "unconfirmed", "gửi xong mà không có kết quả -> unconfirmed", 15)

r = FakeReceiver("die_mid")
tid = filetransfer.send_file(r.uid, src)
wait(lambda: status(tid) == "failed", "người nhận đứt giữa chừng -> failed", 15)

r = FakeReceiver("wait")
tid = filetransfer.send_file(r.uid, src)
wait(lambda: status(tid) == "waiting", "phải đang chờ người nhận")
assert filetransfer.cancel(tid)
wait(lambda: status(tid) == "cancelled", "hủy khi đang chờ -> cancelled")

for bad, why in ((os.path.join(tmp, "khong-co.txt"), "không có file"), (tmp, "là thư mục")):
    try:
        filetransfer.send_file(r.uid, bad)
        raise AssertionError(why)
    except ValueError:
        pass
try:
    filetransfer.send_file(new_id(), src)
    raise AssertionError("người nhận offline phải bị từ chối")
except ValueError:
    pass

for good in ("a.txt", "Báo cáo cuối kỳ (v2).docx", ".gitignore", "x" * 200):
    assert filetransfer.safe_filename(good), good
for bad in ("", ".", "..", "a/b", "a\\b", "C:x", "nul", "COM1.txt", "lpt9", "a ", "a.", "a\nb", "x" * 300, "a*b"):
    assert not filetransfer.safe_filename(bad), bad

chat.stop()
print("test_filetransfer: OK")
