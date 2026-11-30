"""
filetransfer.py - Truyền file V2 (CONTRACT_V2 §4.2). Giữ ý tưởng V1 của Nam: mỗi file 1 kết nối TCP riêng,
ghi file .part rồi mới đổi tên, trùng tên thì "tên (1).ext", lỗi thì xóa .part.

    S -> R  FILE2|sender_id|transfer_id|filename|size|
    R -> S  FILE_ACCEPT2|tid|   hoặc   FILE_REJECT2|tid|reason|
    S -> R  <size byte thô>
    R -> S  FILE_RESULT2|tid|ok/error|reason|

Trạng thái 1 transfer: queued -> connecting -> waiting (chờ người nhận) -> transferring -> verifying
                       -> completed | failed | rejected | cancelled | unconfirmed (gửi xong mà không có kết quả)
"""
import os
import shutil
import socket
import threading
import time
import uuid

import events
import protocol
import secure
import state
import storage

_reserve_lock = threading.Lock()
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
FINAL = ("completed", "failed", "rejected", "cancelled", "unconfirmed")
PROGRESS_EVERY = 0.2          # giây giữa 2 lần báo tiến độ (không báo mỗi chunk)


def human_size(n):
    if n < 1024:
        return f"{n} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}"


def safe_filename(name) -> bool:
    """Tên file nhận được có an toàn để ghi vào thư mục downloads không."""
    if not isinstance(name, str) or not name or len(name.encode("utf-8")) > state.MAX_FIELD:
        return False
    if any(c in name for c in '/\\:*?"<>|') or not name.isprintable():
        return False
    if name in (".", "..") or name.endswith((".", " ")):
        return False
    return name.split(".")[0].strip().upper() not in _RESERVED


def reserve_path(folder, name):
    """Chọn tên chưa dùng ("a (1).txt" ...) và tạo file rỗng ngay để 2 lần nhận cùng lúc không chọn trùng."""
    base, ext = os.path.splitext(name)
    i = 0
    with _reserve_lock:
        while True:
            path = os.path.join(folder, name if i == 0 else f"{base} ({i}){ext}")
            try:
                with open(path, "x"):
                    return path
            except FileExistsError:
                i += 1


# =====================================================================
#  Trạng thái transfer (state.transfers) + báo GUI + lưu DB
# =====================================================================
def _owner():
    with state.lock:
        return state.me["user_id"]


def _new(tid, peer_id, direction, name, size, path=None):
    t = {"id": tid, "peer_id": peer_id, "dir": direction, "name": name, "size": size, "done": 0,
         "status": "queued", "reason": None, "speed": 0.0, "path": path, "ts": time.time(),
         "sock": None, "cancel": False, "answer": None, "answered": threading.Event()}
    with state.lock:
        state.transfers[tid] = t
    try:
        storage.add_transfer(_owner(), t)
    except storage.StorageError as exc:
        events.error("storage", exc)
    _emit(t)
    return t


def _emit(t):
    events.emit("transfer_updated", transfer={k: t[k] for k in
                                               ("id", "peer_id", "dir", "name", "size", "done", "status",
                                                "reason", "speed", "path", "ts")})


def _set(t, status, reason=None, **extra):
    with state.lock:
        t["status"] = status
        t["reason"] = reason
        t.update(extra)
    fields = {"status": status, "reason": reason, "done_bytes": t["done"], "local_path": t["path"]}
    if status in FINAL:
        fields["finished_at"] = time.time()
    try:
        storage.update_transfer(_owner(), t["id"], **fields)
    except storage.StorageError as exc:
        events.error("storage", exc)
    _emit(t)


class _Progress:
    """Đếm byte, tính tốc độ (trung bình trượt), báo GUI tối đa 5 lần/giây."""

    def __init__(self, t):
        self.t, self.last_emit, self.last_t, self.last_done = t, 0.0, time.monotonic(), 0

    def add(self, n):
        t = self.t
        with state.lock:
            t["done"] += n
        state.add_traffic(t["peer_id"], **({"tx": n} if t["dir"] == "out" else {"rx": n}))
        now = time.monotonic()
        if now - self.last_emit >= PROGRESS_EVERY:
            dt = now - self.last_t
            if dt > 0:
                inst = (t["done"] - self.last_done) / dt
                t["speed"] = inst if t["speed"] == 0 else 0.7 * t["speed"] + 0.3 * inst
            self.last_t, self.last_done, self.last_emit = now, t["done"], now
            _emit(t)


def _check_cancel(t):
    if t["cancel"]:
        raise _Cancelled()


class _Cancelled(Exception):
    pass


# =====================================================================
#  Gửi
# =====================================================================
def send_file(peer_id, path) -> str:
    """Kiểm tra ngay (lỗi -> ValueError), rồi gửi trên thread riêng. Trả về transfer_id."""
    if not os.path.isfile(path):
        raise ValueError(f"Không tìm thấy file: {path}")
    if not os.access(path, os.R_OK):
        raise ValueError(f"Không đọc được file: {path}")
    name = os.path.basename(path)
    if not safe_filename(name):
        raise ValueError(f"Tên file không gửi được (ký tự đặc biệt hoặc quá dài): {name}")
    size = os.path.getsize(path)
    if size > state.MAX_FILE_SIZE:
        raise ValueError(f"File lớn hơn giới hạn {human_size(state.MAX_FILE_SIZE)}")
    with state.lock:
        peer = state.peers.get(peer_id)
        peer = dict(peer) if peer else None
    if peer is None:
        raise ValueError("Người nhận đang offline")
    t = _new(str(uuid.uuid4()), peer_id, "out", name, size, os.path.abspath(path))
    threading.Thread(target=_send_worker, args=(t, peer, path), daemon=True, name="file-send").start()
    return t["id"]


def _send_worker(t, peer, path):
    sock = None
    try:
        _set(t, "connecting")
        sock = secure.wrap_client(socket.create_connection((peer["ip"], peer["port"]),   # bắt tay TLS trong
                                                           timeout=state.CONNECT_TIMEOUT))  # hạn CONNECT_TIMEOUT
        with state.lock:
            t["sock"] = sock
        _check_cancel(t)
        protocol.send(sock, protocol.encode_file(_owner(), t["id"], t["name"], t["size"]))
        _set(t, "waiting")
        sock.settimeout(state.ACCEPT_TIMEOUT + 5)
        reply = protocol.read_file_reply(sock)
        if reply[1] != t["id"]:
            raise protocol.ProtocolError("transfer_id trả về không khớp")
        if reply[0] == "FILE_REJECT2":
            _set(t, "rejected", reply[2])
            return
        _check_cancel(t)
        _set(t, "transferring")
        sock.settimeout(30)                 # peer treo giữa chừng -> báo lỗi thay vì chờ mãi
        prog = _Progress(t)
        with open(path, "rb") as f:
            left = t["size"]
            while left > 0:                 # gửi đúng size byte dù file bị sửa trong lúc gửi
                chunk = f.read(min(state.CHUNK, left))
                if not chunk:
                    raise OSError("File bị thay đổi trong lúc gửi")
                sock.sendall(chunk)
                left -= len(chunk)
                prog.add(len(chunk))
                _check_cancel(t)
        _set(t, "verifying")
        sock.settimeout(state.RESULT_TIMEOUT)
        tid, status, reason = protocol.read_file_result(sock)
        if tid != t["id"]:
            raise protocol.ProtocolError("transfer_id trả về không khớp")
        _set(t, "completed" if status == "ok" else "failed", reason)
    except _Cancelled:
        _set(t, "cancelled", "cancelled")
    except (OSError, protocol.ProtocolError) as exc:
        if t["cancel"]:
            _set(t, "cancelled", "cancelled")
        elif t["status"] == "verifying":
            _set(t, "unconfirmed", "io_error")     # đã gửi hết byte nhưng không biết bên kia lưu được chưa
        else:
            _set(t, "failed", "io_error")
            events.error("file", f"Gửi {t['name']} thất bại: {exc}")
    finally:
        if sock is not None:
            sock.close()
        with state.lock:
            t["sock"] = None


# =====================================================================
#  Nhận (chat.py gọi sau khi đọc trường FILE2)
# =====================================================================
def _peer_ip_ok(sender, ip):
    with state.lock:
        p = state.peers.get(sender)
        c = state.chats.get(sender)
        return (p is not None and p["ip"] == ip) or (c is not None and c.ip == ip)


def handle_incoming_file(sock, addr):
    sender, tid, name, size = protocol.read_file_header(sock)
    reject = None
    if not _peer_ip_ok(sender, addr[0]):
        reject = "invalid"                            # không biết người gửi / sai IP
    elif not safe_filename(name):
        reject = "invalid"
    elif size > state.MAX_FILE_SIZE:
        reject = "too_large"
    else:
        with state.lock:
            folder = state.download_dir
        try:
            os.makedirs(folder, exist_ok=True)
            if shutil.disk_usage(folder).free < size + 1024 * 1024:
                reject = "io_error"
        except OSError:
            reject = "io_error"
    if reject:
        protocol.send(sock, protocol.encode_file_reject(tid, reject))
        return

    with state.lock:
        if tid in state.transfers:
            reject = "invalid"
    if reject:
        protocol.send(sock, protocol.encode_file_reject(tid, reject))
        return
    t = _new(tid, sender, "in", name, size)
    with state.lock:
        t["sock"] = sock
    _set(t, "offered")
    events.emit("file_offer", transfer_id=tid, peer_id=sender, name=name, size=size, ip=addr[0])

    t["answered"].wait(state.ACCEPT_TIMEOUT)
    if t["answer"] is not True:
        reason = "timeout" if t["answer"] is None else ("cancelled" if t["cancel"] else "rejected")
        try:
            protocol.send(sock, protocol.encode_file_reject(tid, reason))
        except ConnectionError:
            pass
        _set(t, "cancelled" if t["cancel"] else ("rejected" if reason == "rejected" else "failed"), reason)
        return

    part = os.path.join(folder, f"recv-{tid}.part")
    try:
        protocol.send(sock, protocol.encode_file_accept(tid))
        _set(t, "transferring")
        sock.settimeout(30)
        prog = _Progress(t)
        with open(part, "xb") as f:
            left = size
            while left > 0:
                data = sock.recv(min(state.CHUNK, left))
                if not data:
                    raise ConnectionError("Kết nối đóng khi chưa nhận đủ file")
                f.write(data)
                left -= len(data)
                prog.add(len(data))
                _check_cancel(t)
        target = reserve_path(folder, name)
        os.replace(part, target)
        with state.lock:
            t["path"] = os.path.abspath(target)
        _set(t, "completed", "ok")
        try:
            protocol.send(sock, protocol.encode_file_result(tid, "ok", "ok"))
        except ConnectionError:
            pass
    except (_Cancelled, OSError, protocol.ProtocolError) as exc:
        if os.path.exists(part):
            try:
                os.remove(part)
            except OSError:
                pass
        cancelled = t["cancel"] or isinstance(exc, _Cancelled)
        try:
            protocol.send(sock, protocol.encode_file_result(tid, "error", "cancelled" if cancelled else "io_error"))
        except (ConnectionError, OSError):
            pass
        _set(t, "cancelled" if cancelled else "failed", "cancelled" if cancelled else "io_error")
    finally:
        with state.lock:
            t["sock"] = None
        sock.close()


# =====================================================================
#  Điều khiển từ GUI
# =====================================================================
def answer_offer(tid, accept: bool):
    with state.lock:
        t = state.transfers.get(tid)
    if t is None or t["status"] != "offered":
        return False
    t["answer"] = bool(accept)
    t["answered"].set()
    return True


def cancel(tid):
    """Hủy: đánh dấu + shutdown socket để thread đang chặn ở recv/sendall thoát ngay."""
    with state.lock:
        t = state.transfers.get(tid)
        if t is None or t["status"] in FINAL:
            return False
        t["cancel"] = True
        sock = t["sock"]
    if t["status"] == "offered":
        t["answer"] = False
        t["answered"].set()
    elif sock is not None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    return True


def cancel_all():
    with state.lock:
        ids = list(state.transfers)
    for tid in ids:
        cancel(tid)


def active_count():
    with state.lock:
        return sum(1 for t in state.transfers.values() if t["status"] not in FINAL)
