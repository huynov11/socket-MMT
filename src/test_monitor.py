"""Test monitor.py + inspector.py. Chạy từ gốc repo: python src/test_monitor.py"""
import os
import socket
import tempfile
import time
import uuid

import auth
import chat
import events
import inspector
import monitor
import protocol
import state
import storage

log = []
events.subscribe(lambda k, d: log.append((k, d)))


def new_id():
    return str(uuid.uuid4())


def wait(cond, what, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError(what)


P = new_id()

# ================= MONITOR: tính toán với đồng hồ giả =================
s0 = monitor.sample(P, now=100.0)
assert s0["rtt_ms"] is None and s0["rtt_var"] is None and s0["timeout_pct"] is None and s0["tx_bps"] is None
for i, rtt in enumerate((10, 14, 12)):                   # 3 probe thành công
    pid = new_id()
    monitor._probes[pid] = (P, 100.0 + i)
    monitor.on_pong(P, pid, now=100.0 + i + rtt / 1000)
monitor.on_pong(P, new_id(), now=105)                     # PONG lạ: bỏ qua
pid = new_id()
monitor._probes[pid] = (new_id(), 100.0)
monitor.on_pong(P, pid, now=100.1)                        # PONG đúng ID nhưng từ peer khác: bỏ qua
monitor._probes[new_id()] = (P, 101.0)                    # probe này sẽ quá hạn
monitor.expire(now=101.0 + state.PROBE_TIMEOUT + 0.1)
state.add_traffic(P, tx=1000, rx=500)
s1 = monitor.sample(P, now=103.0)
assert abs(s1["rtt_ms"] - 12) < 1e-6 and abs(s1["rtt_avg"] - 12) < 1e-6
assert abs(s1["rtt_var"] - 3) < 1e-6                      # (|14-10| + |12-14|) / 2
assert s1["timeout_pct"] == 25.0                          # 1 timeout / (3 ok + 1 timeout)
assert s1["tx_bps"] == 8 * 1000 / 3 and s1["rx_bps"] == 8 * 500 / 3
s2 = monitor.sample(P, now=104.0)
assert s2["tx_bps"] == 0 and s2["rx_bps"] == 0             # không có traffic mới -> 0, không giữ số cũ
assert monitor.sample(P, now=104.0 + 0.0)["tx_bps"] is None  # dt = 0: không chia cho 0
monitor.stop()

# ================= INSPECTOR =================
inspector.show_payload = False
mid = new_id()
frame = protocol.encode_msg(mid, "chào")                   # MSG2|<36>|5|chào
ev = inspector.make_event("TCP", "TX", ("10.0.0.2", 5000), frame)
assert ev["type"] == "MSG2" and ev["header_len"] == len(f"MSG2|{mid}|5|") and ev["payload_len"] == 5
assert ev["total"] == len(frame) and ev["peer"] == "10.0.0.2:5000"
assert "chào".encode().hex() not in ev["hex"].replace(" ", "") and ev["hidden"] == 5   # mặc định ẩn nội dung
ev = inspector.make_event("TCP", "TX", ("10.0.0.2", 5000), frame, reveal=True)
assert ev["hex"].replace(" ", "").endswith("chào".encode().hex()) and ev["hidden"] == 0
big = inspector.make_event("TCP", "TX", "x", protocol.encode_msg(mid, "a" * 10000), reveal=True)
assert big["hidden"] == 10000 - inspector.PREVIEW                  # xem trước tối đa 256 byte
hello = protocol.encode_hello(new_id(), "Huy", 5000, "online", ["chat"])
ev = inspector.make_event("UDP", "RX", ("10.0.0.3", 9999), hello)
assert ev["type"] == "HELLO2" and ev["payload_len"] == 0
assert inspector.header_len(b"MSG2|abc") == len(b"MSG2|abc")       # frame cụt: không lỗi

inspector.start()
for i in range(state.MAX_INSPECTOR_EVENTS + 50):                    # tràn bộ đệm vòng
    protocol.note("TCP", "TX", ("1.1.1.1", 1), protocol.encode_bye())
snap = inspector.snapshot()
assert len(snap) == state.MAX_INSPECTOR_EVENTS and inspector.dropped == 50
assert snap[0]["id"] < snap[-1]["id"]
inspector.clear()
assert inspector.snapshot() == [] and inspector.dropped == 0

# ================= tích hợp: ping thật qua chat + inspector thấy frame =================
storage.open_db(os.path.join(tempfile.mkdtemp(prefix="lanlink-mon-"), "db.sqlite"))
ME = new_id()
storage.create_user(ME, "me", auth.hash_password("matkhau123"), "Me")
with socket.socket() as t:
    t.bind(("127.0.0.1", 0))
    port = t.getsockname()[1]
with state.lock:
    state.me.update(user_id=ME, name="Me", port=port)
chat.start_server(port)
PEER = new_id()
s = socket.create_connection(("127.0.0.1", port), timeout=3)
protocol.send(s, protocol.encode_hi(PEER, "Peer"))
protocol.read_hi(s)
monitor.start()
pings = 0
while pings < 3:                                     # peer giả trả PONG2 cho PING2
    f = protocol.read_chat_frame(s)
    if f[0] == "PING2":
        time.sleep(0.01)
        protocol.send(s, protocol.encode_pong(f[1]))
        pings += 1
wait(lambda: any(k == "monitor_sample" and d["sample"]["rtt_ms"] for k, d in log), "phải có mẫu RTT")
smp = [d["sample"] for k, d in log if k == "monitor_sample" and d["sample"]["rtt_ms"]][-1]
assert smp["peer_id"] == PEER and 5 < smp["rtt_ms"] < 1000
types = {(e["dir"], e["type"]) for e in inspector.snapshot()}
assert {("RX", "HI2"), ("TX", "HI2"), ("TX", "PING2"), ("RX", "PONG2")} <= types, types
monitor.stop()
inspector.stop()
assert protocol.tap is None and chat.on_pong is None
s.close()
chat.stop()

print("test_monitor: OK")
