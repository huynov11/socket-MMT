"""
discovery.py - Tìm peer trong LAN bằng UDP broadcast (CONTRACT_V2 §3).

    HELLO2|<user_id>|<display_name>|<tcp_port>|<status>|<caps>|      (1 datagram, cổng 9999)

3 thread daemon mỗi phiên: broadcaster (3 s), listener, reaper (quét timeout 10 s).
Giữ cách làm của V1 (Hoàng): gửi riêng qua từng card mạng, chọn IP cùng mạng LAN khi 1 peer có nhiều IP.
Khác V1: khóa theo user_id, last_seen dùng time.monotonic(), có stop() để đăng xuất.
"""
import socket
import threading
import time

import events
import protocol
import secure
import state

DEFAULT_BROADCAST = "255.255.255.255"

_broadcast = DEFAULT_BROADCAST
_stop = None                 # threading.Event của phiên hiện tại
_sock = None                 # socket nghe của phiên hiện tại

# --- dữ liệu nội bộ, bảo vệ bằng state.lock ---
_seen_ips = {}               # user_id -> {ip: monotonic lần cuối nghe thấy}
_warned = set()              # (user_id, port) trùng ID với mình đã cảnh báo
_last_send_error = None
_local_cache = {"time": -1e9, "ips": []}


def _udp_socket():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)   # nhiều instance cùng 1 máy
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    return s


def _local_ipv4s():
    """IP của máy trên từng card mạng (bỏ 127.x). Cache 30 giây."""
    now = time.monotonic()
    if now - _local_cache["time"] < 30:
        return _local_cache["ips"]
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:   # "kết nối" UDP ra ngoài (không gửi gói nào) để biết IP card đang ra Internet
        t = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        t.connect(("8.8.8.8", 80))
        ips.add(t.getsockname()[0])
        t.close()
    except OSError:
        pass
    _local_cache.update(time=now, ips=sorted(ip for ip in ips if not ip.startswith("127.")))
    return _local_cache["ips"]


def _same_subnet(ip, local_ips):
    prefix = ip.rsplit(".", 1)[0]
    return any(mine.rsplit(".", 1)[0] == prefix for mine in local_ips)


# =====================================================================
#  Gửi HELLO2
# =====================================================================
def send_hello():
    global _last_send_error
    with state.lock:
        me = dict(state.me)
    if not me["user_id"]:
        return
    try:
        msg = secure.sign_hello(protocol.encode_hello(me["user_id"], me["name"], me["port"], me["status"], me["caps"]))
    except protocol.ProtocolError as exc:
        events.error("discovery", exc)
        return

    socks = []
    if _broadcast == DEFAULT_BROADCAST:
        for ip in _local_ipv4s():
            s = _udp_socket()
            try:
                s.bind((ip, 0))                       # gói đi ra đúng card có IP này
                socks.append(s)
            except OSError:
                s.close()
    if not socks:
        socks.append(_udp_socket())

    error, sent = None, 0
    for s in socks:
        try:
            s.sendto(msg, (_broadcast, state.UDP_PORT))
            sent += 1
        except OSError as e:
            error = e
        finally:
            s.close()
    if sent:
        _last_send_error = None
        protocol.note("UDP", "TX", (_broadcast, state.UDP_PORT), msg)
    elif str(error) != _last_send_error:              # mỗi loại lỗi chỉ báo 1 lần
        _last_send_error = str(error)
        events.error("discovery", f"Không gửi được broadcast: {error}")
    if not _broadcast.startswith("127."):             # 127.x: chế độ thử trên 1 máy, không gửi ra ngoài
        _send_direct(msg)


def _send_direct(msg):
    """Gửi thêm HELLO2 thẳng tới từng peer đã thấy, vì mạng có thể làm mất broadcast ở một chiều.
    Chỉ gửi theo nhịp 3 s, không trả lời ngay khi nhận HELLO2 (2 máy sẽ trả lời nhau mãi)."""
    with state.lock:
        ips = {p["ip"] for p in state.peers.values()} - {_broadcast}
    s = _udp_socket()
    for ip in ips:
        try:
            s.sendto(msg, (ip, state.UDP_PORT))
            protocol.note("UDP", "TX", (ip, state.UDP_PORT), msg)
        except OSError:
            pass                                      # máy này vừa rời mạng: vẫn gửi cho các máy còn lại
    s.close()


def _broadcaster(stop):
    while not stop.is_set():
        send_hello()
        stop.wait(state.BROADCAST_INTERVAL)


# =====================================================================
#  Nhận HELLO2
# =====================================================================
def _choose_ip(uid, current, now, local_ips):
    """1 peer có thể phát từ nhiều card mạng. Giữ IP ổn định, ưu tiên IP còn sống và cùng LAN."""
    seen = _seen_ips[uid]
    fresh = sorted(ip for ip, t in seen.items() if now - t <= state.PEER_TIMEOUT)
    same_lan = [ip for ip in fresh if _same_subnet(ip, local_ips)]
    if current in same_lan:
        return current
    if same_lan:
        return same_lan[0]
    if current in fresh:
        return current
    return max(seen, key=seen.get)


def handle_packet(data: bytes, ip: str):
    data = secure.verify_hello(data)                   # sai chữ ký / lệch giờ -> bỏ im lặng, TRƯỚC khi xử lý
    if data is None:
        return
    try:
        h = protocol.parse_hello(data)
    except protocol.ProtocolError:
        return                                         # gói sai: bỏ qua im lặng
    uid = h["user_id"]
    now = time.monotonic()
    local_ips = _local_ipv4s()                         # lấy TRƯỚC khi giữ lock
    out = []
    with state.lock:
        if uid == state.me["user_id"]:
            if h["port"] != state.me["port"] and (uid, h["port"]) not in _warned:
                _warned.add((uid, h["port"]))
                out.append(("service_error", {"where": "discovery",
                                              "message": f"Có máy khác dùng trùng ID của bạn (port {h['port']})"}))
        else:
            _seen_ips.setdefault(uid, {})[ip] = now
            p = state.peers.get(uid)
            info = {"name": h["name"], "port": h["port"], "status": h["status"], "caps": h["caps"]}
            if p is None:
                state.peers[uid] = dict(info, ip=ip, last_seen=now)
                out.append(("peer_online", {"peer_id": uid, "peer": dict(state.peers[uid])}))
            else:
                new_ip = _choose_ip(uid, p["ip"], now, local_ips)
                changed = any(p[k] != v for k, v in info.items()) or p["ip"] != new_ip
                p.update(info, ip=new_ip, last_seen=now)
                if changed:
                    out.append(("peer_updated", {"peer_id": uid, "peer": dict(p)}))
    if out:
        protocol.note("UDP", "RX", (ip, state.UDP_PORT), data)
    for kind, payload in out:
        events.emit(kind, **payload)


def _listener(stop, s):
    while not stop.is_set():
        try:
            data, addr = s.recvfrom(4096)
        except socket.timeout:
            continue
        except OSError:
            if stop.is_set():
                return
            time.sleep(0.1)          # Windows đôi khi ném lỗi lẻ tẻ với UDP -> nghe tiếp
            continue
        handle_packet(data, addr[0])


# =====================================================================
#  Quét peer offline
# =====================================================================
def remove_expired(now=None):
    now = time.monotonic() if now is None else now
    with state.lock:
        gone = [u for u, p in state.peers.items() if now - p["last_seen"] > state.PEER_TIMEOUT]
        for u in gone:
            del state.peers[u]
            _seen_ips.pop(u, None)
    for u in gone:
        events.emit("peer_offline", peer_id=u)


def _reaper(stop):
    while not stop.wait(0.2):            # quét dày để báo offline sát mốc PEER_TIMEOUT
        remove_expired()


# =====================================================================
#  Hàm cho module khác
# =====================================================================
def start_discovery(broadcast: str = DEFAULT_BROADCAST):
    """Bind UDP 9999 rồi chạy 3 thread. Bind lỗi -> ném OSError (GUI báo)."""
    global _broadcast, _stop, _sock
    stop_discovery()
    s = _udp_socket()
    try:
        s.bind(("", state.UDP_PORT))
    except OSError:
        s.close()
        raise
    s.settimeout(1)
    _broadcast, _stop, _sock = broadcast, threading.Event(), s
    for target, args in ((_listener, (_stop, s)), (_broadcaster, (_stop,)), (_reaper, (_stop,))):
        threading.Thread(target=target, args=args, daemon=True, name="disc-" + target.__name__.strip("_")).start()


def stop_discovery():
    global _stop, _sock
    if _stop is not None:
        _stop.set()
    if _sock is not None:
        _sock.close()
    _stop = _sock = None
    with state.lock:
        _seen_ips.clear()
        _warned.clear()


def list_peers() -> list:
    """Bản copy các peer online, sắp theo tên."""
    with state.lock:
        items = [dict(p, user_id=u) for u, p in state.peers.items()]
    return sorted(items, key=lambda p: (p["name"].lower(), p["user_id"]))


def get_peer(peer_id):
    with state.lock:
        p = state.peers.get(peer_id)
        return dict(p, user_id=peer_id) if p else None


def set_status(status: str):
    if status not in state.STATUSES:
        raise ValueError("status phải là online hoặc away")
    with state.lock:
        state.me["status"] = status
    send_hello()


def set_name(name: str):
    if not protocol.valid_name(name):
        raise ValueError("Tên hiển thị không hợp lệ")
    with state.lock:
        state.me["name"] = name
    send_hello()
