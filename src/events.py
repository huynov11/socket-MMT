"""
events.py - Kênh sự kiện từ các module mạng lên GUI (CONTRACT_V2 §6). Thay ui.out của V1.

    events.emit("message_added", msg=...)      # gọi từ thread bất kỳ
    events.subscribe(fn)                       # fn(kind, data) - được gọi NGAY trên thread phát

Subscriber phải chạy nhanh (GUI chỉ chuyển tiếp sang thread GUI bằng Qt signal).
Lỗi trong subscriber bị nuốt để không làm chết thread mạng.
"""
import threading

_subs = []
_lock = threading.Lock()


def subscribe(fn):
    with _lock:
        if fn not in _subs:
            _subs.append(fn)


def unsubscribe(fn):
    with _lock:
        if fn in _subs:
            _subs.remove(fn)


def emit(kind, **data):
    with _lock:
        subs = list(_subs)
    for fn in subs:
        try:
            fn(kind, data)
        except Exception:
            pass


def error(where, message):
    emit("service_error", where=where, message=str(message))
