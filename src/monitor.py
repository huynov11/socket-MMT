"""
monitor.py - Network Monitor (scope §7.1): đo ở TẦNG ỨNG DỤNG, không phải số đo TCP của hệ điều hành.

- RTT: gửi PING2|probe_id| trên kết nối chat, đo bằng time.monotonic() tới khi PONG2 cùng ID về.
- Biến động RTT: trung bình |rtt[i] - rtt[i-1]| của các mẫu liên tiếp (không phải jitter RTP chuẩn).
- Probe timeout %: timeout / (thành công + timeout); probe đang chờ không tính.
- Thông lượng: hiệu số byte payload (state.traffic) / thời gian, đơn vị bit/s; không tính header IP/TCP.
1 thread lấy mẫu mỗi PROBE_INTERVAL cho mọi peer đang có kết nối chat.
"""
import collections
import threading
import time
import uuid

import chat
import events
import protocol
import state

WINDOW = 20                    # số mẫu RTT gần nhất để tính trung bình / biến động

_lock = threading.Lock()
_probes = {}                   # probe_id -> (peer_id, monotonic lúc gửi)
_stats = {}                    # peer_id -> dict
_stop = None


def _stat(peer_id):
    s = _stats.get(peer_id)
    if s is None:
        s = _stats[peer_id] = {"rtts": collections.deque(maxlen=WINDOW), "ok": 0, "timeout": 0,
                               "prev": None, "last_rtt": None, "last_rtt_t": None}
    return s


def on_pong(peer_id, pid, now=None):
    now = time.monotonic() if now is None else now
    with _lock:
        probe = _probes.pop(pid, None)
        if probe is None or probe[0] != peer_id:
            return                               # PONG lạ / quá hạn / từ kết nối khác: bỏ
        rtt = (now - probe[1]) * 1000
        s = _stat(peer_id)
        s["rtts"].append(rtt)
        s["ok"] += 1
        s["last_rtt"], s["last_rtt_t"] = rtt, now


def expire(now=None):
    now = time.monotonic() if now is None else now
    with _lock:
        for pid, (peer_id, t0) in list(_probes.items()):
            if now - t0 > state.PROBE_TIMEOUT:
                del _probes[pid]
                _stat(peer_id)["timeout"] += 1


def sample(peer_id, now=None):
    """Tính 1 mẫu cho peer. Chỉ số không có dữ liệu -> None (GUI hiện N/A)."""
    now = time.monotonic() if now is None else now
    with state.lock:
        tx, rx = state.traffic.get(peer_id, (0, 0))
    with _lock:
        s = _stat(peer_id)
        rtts = list(s["rtts"])
        var = (sum(abs(b - a) for a, b in zip(rtts, rtts[1:])) / (len(rtts) - 1)) if len(rtts) >= 2 else None
        done = s["ok"] + s["timeout"]
        tx_bps = rx_bps = None
        if s["prev"] is not None:
            ptx, prx, pt = s["prev"]
            dt = now - pt
            if dt > 0:
                tx_bps, rx_bps = 8 * (tx - ptx) / dt, 8 * (rx - prx) / dt
        s["prev"] = (tx, rx, now)
        stale = s["last_rtt_t"] is None or now - s["last_rtt_t"] > state.PROBE_TIMEOUT
        return {"peer_id": peer_id, "t": time.time(),
                "rtt_ms": s["last_rtt"], "rtt_avg": (sum(rtts) / len(rtts)) if rtts else None,
                "rtt_var": var, "timeout_pct": (100 * s["timeout"] / done) if done else None,
                "tx_bps": tx_bps, "rx_bps": rx_bps, "stale": stale,
                "tx_total": tx, "rx_total": rx}


def _probe(peer_id):
    pid = str(uuid.uuid4())
    with _lock:
        _probes[pid] = (peer_id, time.monotonic())
    if not chat.send_frame(peer_id, protocol.encode_ping(pid)):
        with _lock:
            _probes.pop(pid, None)


def _loop(stop):
    while not stop.wait(state.PROBE_INTERVAL):
        expire()
        with state.lock:
            peers = list(state.chats)
        with _lock:
            for gone in set(_stats) - set(peers):        # peer đã ngắt: bỏ số liệu cũ
                del _stats[gone]
        for peer_id in peers:
            _probe(peer_id)
            events.emit("monitor_sample", sample=sample(peer_id))


def start():
    global _stop
    stop()
    chat.on_pong = on_pong
    _stop = threading.Event()
    threading.Thread(target=_loop, args=(_stop,), daemon=True, name="monitor").start()


def stop():
    global _stop
    if _stop is not None:
        _stop.set()
        _stop = None
    chat.on_pong = None
    with _lock:
        _probes.clear()
        _stats.clear()
