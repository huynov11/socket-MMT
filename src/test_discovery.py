"""Test discovery.py V2. Chạy từ gốc repo: python src/test_discovery.py"""
import socket
import time
import uuid

import discovery
import events
import protocol
import state

log = []
events.subscribe(lambda kind, data: log.append((kind, data)))


def new_id():
    return str(uuid.uuid4())


def wait(cond, what, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return
        time.sleep(0.05)
    raise AssertionError(what)


def kinds(kind, peer):
    return [d for k, d in log if k == kind and d.get("peer_id") == peer]


ME, A, B = new_id(), new_id(), new_id()
with state.lock:
    state.me.update(user_id=ME, name="Huy", port=5001, status="online", caps=["chat", "file"])

hello = lambda uid, name="An", port=5002, status="online", caps=("chat",): \
    protocol.encode_hello(uid, name, port, status, list(caps))

# ---------- 1. gói hợp lệ -> peer_online; gửi lại y hệt -> không báo lại ----------
discovery.handle_packet(hello(A), "10.0.0.5")
assert discovery.get_peer(A)["ip"] == "10.0.0.5" and len(kinds("peer_online", A)) == 1
discovery.handle_packet(hello(A), "10.0.0.5")
assert len(kinds("peer_updated", A)) == 0

# ---------- 2. đổi status/tên/port -> peer_updated ----------
discovery.handle_packet(hello(A, status="away"), "10.0.0.5")
discovery.handle_packet(hello(A, name="An mới", status="away"), "10.0.0.5")
assert discovery.get_peer(A)["status"] == "away" and discovery.get_peer(A)["name"] == "An mới"
assert len(kinds("peer_updated", A)) == 2

# ---------- 3. cùng tên khác ID -> 2 người khác nhau ----------
discovery.handle_packet(hello(B, name="An mới"), "10.0.0.6")
assert {p["user_id"] for p in discovery.list_peers()} == {A, B}

# ---------- 4. gói của chính mình bỏ qua; trùng ID khác port -> cảnh báo 1 lần ----------
discovery.handle_packet(hello(ME, name="Huy", port=5001), "10.0.0.1")
assert discovery.get_peer(ME) is None and not [d for k, d in log if k == "service_error"]
discovery.handle_packet(hello(ME, name="Huy", port=6000), "10.0.0.9")
discovery.handle_packet(hello(ME, name="Huy", port=6000), "10.0.0.9")
assert len([d for k, d in log if k == "service_error"]) == 1

# ---------- 5. gói sai: bỏ qua im lặng ----------
n = len(log)
for junk in (b"", b"HELLO|An|5000|online", b"\xff\xfe", b"x" * 5000,
             f"HELLO2|{new_id()}|a|b|online|chat|".encode(),
             f"HELLO2|{new_id()}|An|5000|online|chat".encode()):
    discovery.handle_packet(junk, "10.0.0.7")
assert len(log) == n and len(discovery.list_peers()) == 2

# ---------- 6. 1 peer nghe thấy từ 2 IP: giữ IP ổn định, ưu tiên cùng LAN ----------
discovery._local_cache.update(time=time.monotonic(), ips=["192.168.1.10"])
discovery.handle_packet(hello(B, name="An mới"), "192.168.1.20")     # cùng LAN với mình
assert discovery.get_peer(B)["ip"] == "192.168.1.20"
discovery.handle_packet(hello(B, name="An mới"), "10.0.0.6")         # IP khác LAN vẫn sống
assert discovery.get_peer(B)["ip"] == "192.168.1.20"

# ---------- 7. timeout 10 s -> peer_offline ----------
now = time.monotonic()
discovery.remove_expired(now + state.PEER_TIMEOUT - 1)
assert len(discovery.list_peers()) == 2
discovery.remove_expired(now + state.PEER_TIMEOUT + 1)
assert discovery.list_peers() == [] and len(kinds("peer_offline", A)) == 1

# ---------- 8. set_status/set_name kiểm tra đầu vào ----------
for bad in ("busy", ""):
    try:
        discovery.set_status(bad)
        raise AssertionError("status sai phải bị từ chối")
    except ValueError:
        pass
try:
    discovery.set_name("a|b")
    raise AssertionError("tên sai phải bị từ chối")
except ValueError:
    pass

# ---------- 9. loopback thật: chạy discovery, nhận HELLO2 qua UDP, tự bỏ gói của mình ----------
log.clear()
discovery.start_discovery("127.255.255.255")
C = new_id()
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
for _ in range(3):
    s.sendto(hello(C, name="Cường", port=5003), ("127.255.255.255", state.UDP_PORT))
    time.sleep(0.2)
wait(lambda: discovery.get_peer(C) is not None, "phải nhận HELLO2 qua UDP thật")
assert discovery.get_peer(ME) is None                                # broadcast của mình quay về: bỏ qua
discovery.set_status("away")                                         # gửi ngay, không đợi 3 s
assert state.me["status"] == "away"

# ---------- 10. stop rồi start lại (đăng xuất / đăng nhập) ----------
discovery.stop_discovery()
time.sleep(1.2)
discovery.start_discovery("127.255.255.255")
s.sendto(hello(new_id(), name="Sau", port=5004), ("127.255.255.255", state.UDP_PORT))
wait(lambda: any(p["name"] == "Sau" for p in discovery.list_peers()), "chạy lại discovery phải nghe tiếp")
discovery.stop_discovery()
s.close()

print("test_discovery: OK")
