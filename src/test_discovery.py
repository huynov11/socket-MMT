"""Test discovery.py V2. Chạy từ gốc repo: python src/test_discovery.py"""
import socket
import threading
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

# thread quét phải báo offline sát mốc PEER_TIMEOUT (đề: 10 s), không trễ thêm cả giây
discovery.handle_packet(hello(A), "10.0.0.5")
with state.lock:
    state.peers[A]["last_seen"] = time.monotonic() - state.PEER_TIMEOUT + 0.1      # còn 0,1 s là hết hạn
reaper_stop, t0 = threading.Event(), time.monotonic()
threading.Thread(target=discovery._reaper, args=(reaper_stop,), daemon=True).start()
wait(lambda: len(kinds("peer_offline", A)) == 2, "thread quét phải báo offline")
late = time.monotonic() - t0 - 0.1
reaper_stop.set()
assert 0 <= late < 0.6, f"báo offline trễ {late:.2f} s so với PEER_TIMEOUT"

# ---------- 7b. mạng làm mất broadcast của mình: peer đã thấy vẫn nhận HELLO2 gửi thẳng (3 máy) ----------
class LostBroadcast:
    """Socket UDP thật, nhưng mọi gói broadcast đều mất trên đường đi."""

    def __init__(self):
        self.s = real_udp_socket()

    def sendto(self, data, addr):
        if addr[0].endswith(".255"):
            return len(data)
        if addr[0] == "192.0.2.1":                                   # 1 peer lỗi không được chặn các peer khác
            raise OSError("không có đường tới máy này")
        return self.s.sendto(data, addr)

    def bind(self, addr):
        pass

    def close(self):
        self.s.close()


def received(sock):
    n = 0
    while True:
        try:
            data = sock.recv(2048)
        except socket.timeout:
            return n
        assert protocol.parse_hello(data)["user_id"] == ME
        n += 1


real_port, real_udp_socket = state.UDP_PORT, discovery._udp_socket
nam = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
nam.bind(("127.0.0.2", 0))
state.UDP_PORT = nam.getsockname()[1]
hoang = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
hoang.bind(("127.0.0.3", state.UDP_PORT))
for sock in (nam, hoang):
    sock.settimeout(0.3)
discovery._udp_socket = LostBroadcast
discovery.send_hello()
assert (received(nam), received(hoang)) == (0, 0)                    # chưa thấy ai: chỉ có broadcast (đã mất)
NAM, HOANG, LOI = new_id(), new_id(), new_id()
discovery.handle_packet(hello(LOI, name="Lỗi"), "192.0.2.1")
discovery.handle_packet(hello(NAM, name="Nam"), "127.0.0.2")
discovery.handle_packet(hello(HOANG, name="Hoàng"), "127.0.0.3")
assert (received(nam), received(hoang)) == (0, 0)                    # nhận HELLO2 không trả lời ngay (tránh vòng lặp vô tận)
discovery.send_hello()
assert (received(nam), received(hoang)) == (1, 1), "broadcast mất thì peer đã thấy phải nhận HELLO2 gửi thẳng"
discovery._broadcast = "127.255.255.255"                             # chế độ thử trên 1 máy: không gửi ra ngoài
discovery.send_hello()
assert (received(nam), received(hoang)) == (0, 0)
discovery._broadcast = discovery.DEFAULT_BROADCAST
discovery._udp_socket, state.UDP_PORT = real_udp_socket, real_port
nam.close()
hoang.close()
discovery.remove_expired(time.monotonic() + state.PEER_TIMEOUT + 1)
assert discovery.list_peers() == []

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
