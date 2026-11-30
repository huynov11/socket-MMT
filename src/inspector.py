"""
inspector.py - Protocol Inspector (scope §7.2): ghi lại các frame ỨNG DỤNG mà chương trình gửi/nhận.

Không phải công cụ bắt gói như Wireshark: không thấy SYN/ACK, IP header hay ranh giới segment TCP.
Byte file và gói âm thanh không được ghi (chỉ frame điều khiển). Bộ đệm vòng tối đa MAX_INSPECTOR_EVENTS.
Mặc định ẩn nội dung tin nhắn (chỉ hiện header + số byte); bật show_payload để xem (giới hạn 256 byte).
"""
import collections
import itertools
import socket
import threading
import time

import events
import protocol
import state

PREVIEW = 256
_HEADER_FIELDS = {b"MSG2": 3}         # số trường header trước phần nội dung; frame khác: toàn bộ là header

_lock = threading.Lock()
_buf = collections.deque(maxlen=state.MAX_INSPECTOR_EVENTS)
_ids = itertools.count(1)
dropped = 0
show_payload = False


def _where(w):
    if isinstance(w, tuple):
        return f"{w[0]}:{w[1]}"
    if isinstance(w, socket.socket):
        try:
            ip, port = w.getpeername()[:2]
            return f"{ip}:{port}"
        except OSError:
            return "?"
    return str(w)


def header_len(frame: bytes) -> int:
    kind = frame.split(b"|", 1)[0]
    n = _HEADER_FIELDS.get(kind)
    if n is None:
        return len(frame)
    pos = -1
    for _ in range(n):
        pos = frame.find(b"|", pos + 1)
        if pos < 0:
            return len(frame)
    return pos + 1


def make_event(transport, direction, where, frame, reveal=None):
    reveal = show_payload if reveal is None else reveal
    hlen = header_len(frame)
    shown = frame[:hlen] + (frame[hlen:hlen + PREVIEW] if reveal else b"")
    return {"t": time.time(), "transport": transport, "dir": direction, "peer": _where(where),
            "type": frame.split(b"|", 1)[0].decode("ascii", "replace")[:20],
            "header_len": hlen, "payload_len": len(frame) - hlen, "total": len(frame),
            "hex": shown.hex(" "), "text": shown.decode("utf-8", "replace"),
            "hidden": len(frame) - len(shown)}


def _tap(transport, direction, where, frame):
    global dropped
    ev = make_event(transport, direction, where, frame)
    with _lock:
        ev["id"] = next(_ids)
        if len(_buf) == _buf.maxlen:
            dropped += 1
        _buf.append(ev)
    events.emit("protocol_event", event=ev)


def snapshot():
    with _lock:
        return list(_buf)


def clear():
    global dropped
    with _lock:
        _buf.clear()
        dropped = 0


def start():
    protocol.tap = _tap


def stop():
    protocol.tap = None
