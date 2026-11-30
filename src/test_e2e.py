"""Test đầu-cuối: 2 instance LANLink thật ở 2 tiến trình riêng (DB riêng), nói chuyện qua UDP/TCP thật.
Tiến trình này là A; tiến trình con (cùng file, tham số `peer`) là B, nhận lệnh JSON qua stdin, báo sự kiện qua stdout.
Chạy từ gốc repo: python src/test_e2e.py"""
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

import auth
import chat
import discovery
import events
import filetransfer
import monitor
import secure
import state
import storage
import voice

BCAST = "127.255.255.255"
# Hai tiến trình dùng chung 1 khóa nhóm (tiến trình con thừa hưởng biến môi trường): mọi TCP chạy trong TLS-PSK,
# mọi HELLO2 có chữ ký, giống gui_app khi chạy thật.
os.environ.setdefault(secure.KEY_ENV, os.urandom(32).hex())
KINDS = ("peer_online", "peer_offline", "message_added", "message_status", "transfer_updated", "file_offer",
         "call_state", "call_stats", "connection_changed", "monitor_sample")


class FakeIO:
    def __init__(self):
        self.running = False

    def start(self, on_capture, pull):
        self.running = True

        def run():
            while self.running:
                on_capture(b"\x00\x20" * state.AUDIO_FRAME)
                pull()
                time.sleep(0.02)
        threading.Thread(target=run, daemon=True).start()

    def stop(self):
        self.running = False


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def boot(name, data_dir, port):
    """Khởi động 1 instance như gui_app.start_session (không có GUI)."""
    voice.audio_factory = FakeIO
    voice.available = lambda: True
    secure.enable(secure.load_key())
    storage.open_db(os.path.join(data_dir, "lanlink.db"))
    user = auth.register(f"user{port}", name, "matkhau123")
    with state.lock:
        state.me.update(user_id=user["user_id"], name=name, port=port, status="online",
                        caps=["chat", "file", "monitor", "voice"])
        state.download_dir = os.path.join(data_dir, "downloads")
    chat.start_server(port)
    discovery.start_discovery(BCAST)
    voice.start()
    return user["user_id"]


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# =====================================================================
#  Tiến trình B
# =====================================================================
def peer_main():
    data_dir, port = sys.argv[2], int(sys.argv[3])
    flags = {"accept_files": True, "accept_calls": True}
    out_lock = threading.Lock()

    def out(kind, **data):
        with out_lock:
            sys.stdout.write(json.dumps({"kind": kind, **data}, default=str) + "\n")
            sys.stdout.flush()

    def on_event(kind, data):
        if kind not in KINDS:
            return
        if kind == "file_offer":
            threading.Thread(target=filetransfer.answer_offer,
                             args=(data["transfer_id"], flags["accept_files"])).start()
        if kind == "call_state" and data["call"]["state"] == "ringing_in" and flags["accept_calls"]:
            threading.Thread(target=voice.accept).start()
        if kind == "transfer_updated" and data["transfer"]["status"] == "completed" and data["transfer"]["dir"] == "in":
            data = dict(data, sha=sha(data["transfer"]["path"]))
        out(kind, **data)

    events.subscribe(on_event)
    uid = boot("Bình", data_dir, port)
    out("ready", uid=uid)
    for line in sys.stdin:
        cmd = json.loads(line)
        c = cmd.pop("cmd")
        try:
            if c == "flag":
                flags.update(cmd)
            elif c == "send_text":
                chat.send_text(cmd["peer"], cmd["text"])
            elif c == "send_file":
                filetransfer.send_file(cmd["peer"], cmd["path"])
            elif c == "leave":
                chat.leave(cmd["peer"])
            elif c == "call":
                voice.call(cmd["peer"])
            elif c == "quit":
                break
            out("done", cmd=c)
        except Exception as exc:
            out("error", cmd=c, message=str(exc))
    voice.stop()
    discovery.stop_discovery()
    chat.stop()
    out("bye")


if len(sys.argv) > 1 and sys.argv[1] == "peer":
    peer_main()
    sys.exit(0)


# =====================================================================
#  Tiến trình A (test chính)
# =====================================================================
log = []
events.subscribe(lambda k, d: log.append((k, d)) if k in KINDS else None)
tmp = tempfile.mkdtemp(prefix="lanlink-e2e-")
os.makedirs(os.path.join(tmp, "a"))
os.makedirs(os.path.join(tmp, "b"))
PA, PB = free_port(), free_port()

proc = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), "peer", os.path.join(tmp, "b"), str(PB)],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        text=True, encoding="utf-8", cwd=os.path.dirname(os.path.abspath(__file__)))
blog = []


def _reader():
    for line in proc.stdout:
        try:
            blog.append(json.loads(line))
        except ValueError:
            blog.append({"kind": "raw", "line": line})


threading.Thread(target=_reader, daemon=True).start()


def to_b(cmd, **kw):
    proc.stdin.write(json.dumps({"cmd": cmd, **kw}) + "\n")
    proc.stdin.flush()


def wait(cond, what, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return
        time.sleep(0.02)
    err = proc.stderr.read() if proc.poll() is not None else ""
    raise AssertionError(f"{what}\nB events: {[e['kind'] for e in blog[-15:]]}\n{err}")


def b_has(kind, pred=lambda e: True):
    return any(e["kind"] == kind and pred(e) for e in blog)


def a_has(kind, pred=lambda d: True):
    return any(k == kind and pred(d) for k, d in log)


try:
    A = boot("An", os.path.join(tmp, "a"), PA)
    wait(lambda: b_has("ready"), "B phải khởi động")
    B = next(e["uid"] for e in blog if e["kind"] == "ready")

    # --- 1. discovery 2 chiều qua UDP broadcast thật ---
    wait(lambda: discovery.get_peer(B) is not None, "A phải thấy B")
    wait(lambda: b_has("peer_online", lambda e: e["peer_id"] == A), "B phải thấy A")
    assert discovery.get_peer(B)["name"] == "Bình" and discovery.get_peer(B)["port"] == PB

    # --- 2. A -> B: tin tới, B lưu rồi ACK, A thấy delivered ---
    m = chat.send_text(B, "Xin chào Bình 👋")
    wait(lambda: b_has("message_added", lambda e: e["msg"]["text"] == "Xin chào Bình 👋"), "B phải nhận tin")
    wait(lambda: storage.get_message(A, m["id"])["status"] == "delivered", "A phải thấy Đã nhận")

    # --- 3. B -> A trên cùng kết nối ---
    to_b("send_text", peer=A, text="Chào An")
    wait(lambda: a_has("message_added", lambda d: d["msg"]["text"] == "Chào An"), "A phải nhận tin của B")
    assert len(storage.load_messages(A, B)) == 2

    # --- 4. cả 2 cùng mở kết nối 1 lúc -> giữ đúng 1 kết nối, không mất tin ---
    chat.leave(B)
    wait(lambda: b_has("connection_changed", lambda e: e["peer_id"] == A and e["state"] == "closed"), "B thấy đóng")
    for i in range(5):
        to_b("send_text", peer=A, text=f"B đồng thời {i}")
        chat.send_text(B, f"A đồng thời {i}")
    wait(lambda: sum(1 for k, d in log if k == "message_added" and d["msg"]["text"].startswith("B đồng thời")) == 5,
         "A phải nhận đủ 5 tin của B")
    wait(lambda: sum(1 for e in blog if e["kind"] == "message_added"
                     and e["msg"]["text"].startswith("A đồng thời")) == 5, "B phải nhận đủ 5 tin của A")
    wait(lambda: all(s["status"] == "delivered" for s in storage.load_messages(A, B) if s["dir"] == "out"),
         "mọi tin A gửi phải delivered")
    time.sleep(0.5)
    assert chat.get_conn(B) is not None

    # --- 5. file A -> B, B đồng ý: đúng SHA-256 ---
    src = os.path.join(tmp, "a", "du-lieu.bin")
    with open(src, "wb") as f:
        f.write(os.urandom(3_000_000))
    tid = filetransfer.send_file(B, src)
    wait(lambda: b_has("transfer_updated", lambda e: e["transfer"]["id"] == tid and e.get("sha")), "B nhận đủ file", 20)
    got = next(e for e in blog if e["kind"] == "transfer_updated" and e.get("sha") and e["transfer"]["id"] == tid)
    assert got["sha"] == sha(src)
    wait(lambda: state.transfers[tid]["status"] == "completed", "A phải thấy completed")

    # --- 6. file B -> A, A từ chối ---
    events.subscribe(lambda k, d: filetransfer.answer_offer(d["transfer_id"], False) if k == "file_offer" else None)
    with open(os.path.join(tmp, "b", "x.txt"), "w") as f:
        f.write("abc")
    to_b("send_file", peer=A, path=os.path.join(tmp, "b", "x.txt"))
    wait(lambda: b_has("transfer_updated", lambda e: e["transfer"]["status"] == "rejected"), "B phải thấy bị từ chối")
    assert not os.path.exists(os.path.join(tmp, "a", "downloads", "x.txt"))

    # --- 7. monitor: RTT thật giữa 2 tiến trình ---
    monitor.start()
    wait(lambda: a_has("monitor_sample", lambda d: d["sample"]["peer_id"] == B and d["sample"]["rtt_ms"] is not None),
         "phải đo được RTT")
    monitor.stop()

    # --- 8. A gọi B, B tự nhận: âm thanh 2 chiều qua UDP, A cúp máy ---
    cid = voice.call(B)
    wait(lambda: (voice.current() or {}).get("state") == "active", "cuộc gọi phải active")
    wait(lambda: b_has("call_stats", lambda e: e["stats"]["id"] == cid and e["stats"]["recv"] > 20), "B nhận âm thanh")
    wait(lambda: a_has("call_stats", lambda d: d["stats"]["id"] == cid and d["stats"]["recv"] > 20), "A nhận âm thanh")
    voice.hangup()
    wait(lambda: b_has("call_state", lambda e: e["call"]["state"] == "ended" and e["call"]["reason"] == "hangup"),
         "B phải thấy cúp máy")

    # --- 9. B gọi A, A từ chối ---
    to_b("flag", accept_calls=False)
    to_b("call", peer=A)
    wait(lambda: (voice.current() or {}).get("state") == "ringing_in", "A phải đổ chuông")
    voice.reject()
    wait(lambda: b_has("call_state", lambda e: e["call"]["state"] == "ended" and e["call"]["reason"] == "rejected"),
         "B phải thấy bị từ chối")

    # --- 10. B thoát: A thấy kết nối đóng (BYE2) rồi B offline ---
    state.PEER_TIMEOUT = 2
    to_b("quit")
    wait(lambda: a_has("connection_changed", lambda d: d["peer_id"] == B and d["state"] == "closed"), "A thấy B đóng")
    wait(lambda: a_has("peer_offline", lambda d: d["peer_id"] == B), "A thấy B offline", 6)
    proc.wait(10)
    assert proc.returncode == 0, proc.stderr.read()
    print("test_e2e: OK")
finally:
    if proc.poll() is None:
        proc.kill()
    voice.stop()
    monitor.stop()
    discovery.stop_discovery()
    chat.stop()
