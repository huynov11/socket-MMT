"""
discovery.py (A) - Tìm người trong LAN bằng UDP broadcast (CONTRACT §2, §5).

    HELLO|<name>|<tcp_port>|<status>      (UTF-8, 1 datagram, cổng 9999)

3 thread daemon:
    broadcaster : cứ 3 giây gửi HELLO (gõ /status thì gửi ngay)
    listener    : nhận HELLO, kiểm tra hợp lệ, cập nhật state.peers
    reaper      : mỗi giây quét, ai im quá 10 giây thì xóa và báo offline

Hàm cho người khác dùng: start_discovery, list_peers, get_peer, set_status.
"""
import socket
import threading
import time

import secure
import state
import ui

DEFAULT_BROADCAST = "255.255.255.255"
VALID_STATUS = ("online", "away")

_broadcast = DEFAULT_BROADCAST

# --- dữ liệu nội bộ của A (không thuộc CONTRACT), cũng được bảo vệ bằng state.lock ---
_seen_ips = {}          # name -> {ip: lần cuối nghe thấy từ ip đó}
_warned_dupes = set()   # các (name, port) trùng tên đã cảnh báo, để không in lặp mỗi 3 giây
_last_send_error = None

_local_cache = {"time": 0.0, "ips": []}


# =====================================================================
#  Tiện ích
# =====================================================================
def valid_name(name: str) -> bool:
    """CONTRACT §1: 1-32 ký tự, không chứa | và xuống dòng."""
    return 1 <= len(name) <= 32 and not any(c in name for c in "|\r\n")


def _udp_socket():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)   # nhiều instance cùng 1 máy
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)   # được phép broadcast
    return s


def _local_ipv4s():
    """IP của máy trên từng card mạng (bỏ 127.x). Cache 30 giây cho đỡ tốn thời gian."""
    now = time.time()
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


def _same_subnet(ip: str, local_ips) -> bool:
    """IP này có cùng 3 số đầu với 1 card mạng của mình không (cùng mạng LAN /24)."""
    prefix = ip.rsplit(".", 1)[0]
    return any(mine.rsplit(".", 1)[0] == prefix for mine in local_ips)


# =====================================================================
#  Gửi HELLO
# =====================================================================
def _send_hello():
    """Gửi 1 gói HELLO. Máy có nhiều card mạng (Wi-Fi, VPN, card ảo...) thì
    255.255.255.255 chỉ đi ra 1 card - có thể là card sai. Vì vậy gửi riêng qua TỪNG card."""
    global _last_send_error
    with state.lock:                                   # copy dữ liệu ra rồi thả lock ngay
        me = dict(state.me)
    msg = secure.sign_hello(f"HELLO|{me['name']}|{me['port']}|{me['status']}").encode("utf-8")

    socks = []
    if _broadcast == DEFAULT_BROADCAST:
        for ip in _local_ipv4s():
            s = _udp_socket()
            try:
                s.bind((ip, 0))                        # gói sẽ đi ra đúng card có IP này
                socks.append(s)
            except OSError:
                s.close()
    if not socks:                                      # không có card nào, hoặc dùng --broadcast riêng
        socks.append(_udp_socket())

    error = None
    sent = 0
    for s in socks:
        try:
            s.sendto(msg, (_broadcast, state.UDP_PORT))
            sent += 1
        except OSError as e:
            error = e
        finally:
            s.close()
    # chỉ báo lỗi khi KHÔNG gửi được qua card nào, và mỗi loại lỗi chỉ báo 1 lần (khỏi spam mỗi 3 giây)
    if sent == 0 and str(error) != _last_send_error:
        _last_send_error = str(error)
        ui.out(f"[!] Không gửi được broadcast: {error}")
    elif sent:
        _last_send_error = None


def _broadcaster():
    while True:
        _send_hello()
        time.sleep(state.BROADCAST_INTERVAL)


# =====================================================================
#  Nhận HELLO
# =====================================================================
def _parse_hello(data: bytes):
    """Trả về (name, port, status) nếu gói hợp lệ, ngược lại None. Gói sai thì bỏ qua, không báo gì."""
    try:
        text = secure.verify_hello(data.decode("utf-8"))   # sai chữ ký / lệch giờ -> None
    except UnicodeDecodeError:
        return None
    if text is None:
        return None
    parts = text.split("|")
    if len(parts) != 4 or parts[0] != "HELLO":
        return None
    _, name, port_s, status = parts
    if not valid_name(name):
        return None
    if not (port_s.isascii() and port_s.isdigit()) or not 1 <= int(port_s) <= 65535:
        return None
    if status not in VALID_STATUS:
        return None
    return name, int(port_s), status


def _choose_ip(name, current, now, local_ips):
    """1 người có thể phát từ nhiều card mạng -> mình nhận được nhiều IP của cùng 1 người.
    Chọn IP ổn định, ưu tiên IP còn "sống" và cùng mạng LAN với mình (để B kết nối được)."""
    fresh = sorted(ip for ip, t in _seen_ips[name].items() if now - t <= state.PEER_TIMEOUT)
    same_lan = [ip for ip in fresh if _same_subnet(ip, local_ips)]
    if current in same_lan:
        return current
    if same_lan:
        return same_lan[0]
    if current in fresh:
        return current
    return max(_seen_ips[name], key=_seen_ips[name].get)   # IP nghe thấy gần nhất


def _handle_packet(data: bytes, ip: str):
    parsed = _parse_hello(data)
    if parsed is None:
        return
    name, port, status = parsed
    now = time.time()
    local_ips = _local_ipv4s()                         # lấy TRƯỚC khi giữ lock (có thể chạm mạng)
    notices = []                                       # gom thông báo, in SAU khi thả lock
    with state.lock:
        if name == state.me["name"]:
            if port == state.me["port"]:
                return                                 # gói của chính mình
            if (name, port) in _warned_dupes:
                return
            _warned_dupes.add((name, port))
            notices.append(f"[!] Tên {name} bị trùng")
        else:
            _seen_ips.setdefault(name, {})[ip] = now
            p = state.peers.get(name)
            if p is None:
                state.peers[name] = {"ip": ip, "port": port, "status": status, "last_seen": now}
                notices.append(f"[*] {name} is online")
            else:
                if p["status"] != status:
                    notices.append(f"[*] {name} is now {status}")
                p.update(ip=_choose_ip(name, p["ip"], now, local_ips), port=port,
                         status=status, last_seen=now)
    for n in notices:
        ui.out(n)


def _listener():
    s = _udp_socket()
    try:
        s.bind(("", state.UDP_PORT))
    except OSError as e:
        ui.out(f"[!] Không nghe được UDP port {state.UDP_PORT}: {e}")
        return
    while True:
        try:
            data, addr = s.recvfrom(2048)
        except OSError:            # Windows đôi khi ném lỗi lẻ tẻ với UDP -> bỏ qua, nghe tiếp
            time.sleep(0.1)
            continue
        _handle_packet(data, addr[0])


# =====================================================================
#  Quét người offline
# =====================================================================
def _remove_expired(now: float) -> None:
    """Xóa người im quá PEER_TIMEOUT giây và báo offline."""
    with state.lock:
        gone = [n for n, p in state.peers.items() if now - p["last_seen"] > state.PEER_TIMEOUT]
        for n in gone:
            del state.peers[n]
            _seen_ips.pop(n, None)
    for n in gone:
        ui.out(f"[*] {n} went offline")


def _reaper():
    while True:
        time.sleep(1)
        _remove_expired(time.time())


# =====================================================================
#  Hàm cho người khác dùng (CONTRACT §5)
# =====================================================================
def start_discovery(broadcast: str = DEFAULT_BROADCAST) -> None:
    """Khởi động 3 thread daemon: broadcaster, listener, quét timeout."""
    global _broadcast
    _broadcast = broadcast
    for target in (_listener, _broadcaster, _reaper):
        threading.Thread(target=target, daemon=True, name=target.__name__.strip("_")).start()


def list_peers() -> list:
    """Danh sách người online (sắp theo tên) và cập nhật state.last_list.
    Mỗi phần tử là bản copy {"name", "ip", "port", "status"}."""
    with state.lock:
        items = sorted(state.peers.items(), key=lambda kv: kv[0].lower())
        result = [{"name": n, "ip": p["ip"], "port": p["port"], "status": p["status"]}
                  for n, p in items]
        state.last_list = [r["name"] for r in result]
    return result


def get_peer(key: str):
    """key là số thứ tự (theo lần /list gần nhất) hoặc tên (không phân biệt hoa thường).
    Trả về bản copy {"name", "ip", "port", "status"}, không tìm thấy (hoặc đã offline) thì None."""
    key = key.strip()
    with state.lock:
        name = None
        if key.isascii() and key.isdigit() and 1 <= int(key) <= len(state.last_list):
            name = state.last_list[int(key) - 1]
        elif key in state.peers:
            name = key
        else:
            matches = [n for n in state.peers if n.lower() == key.lower()]
            if len(matches) == 1:
                name = matches[0]
        p = state.peers.get(name) if name else None
        if p is None:
            return None
        return {"name": name, "ip": p["ip"], "port": p["port"], "status": p["status"]}


def set_status(status: str) -> None:
    """Đổi trạng thái của mình và broadcast NGAY, không chờ chu kỳ 3 giây."""
    if status not in VALID_STATUS:
        raise ValueError("status phải là online hoặc away")
    with state.lock:
        state.me["status"] = status
    _send_hello()
