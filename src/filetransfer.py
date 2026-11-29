# filetransfer.py (C)
import tempfile
import os
import shutil
import socket
import threading

import chat, state
import protocol
import ui

_finalize_lock = threading.Lock()

# Hằng số nội bộ của C (giống HEADER_TIMEOUT trong chat.py), không thuộc CONTRACT §1.
RECV_TIMEOUT = 30   # giây không nhận được byte nào thì hủy nhận file, không để thread treo mãi
_BAD_CHARS = set('<>:"/\\|?*')   # ký tự Windows cấm trong tên file (":" còn tạo được alternate data stream)
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}


def safe_filename(name):
    """Tên file an toàn để lưu: bỏ đường dẫn, thay ký tự cấm/điều khiển bằng _, tránh tên thiết bị Windows.
    Trả về "" nếu không còn gì dùng được (ví dụ "", ".", "..")."""
    name = os.path.basename(name.replace("\\", "/"))
    name = "".join("_" if c in _BAD_CHARS or not c.isprintable() else c for c in name)
    name = name.rstrip(" .").lstrip(" ")   # Windows tự cắt dấu chấm/khoảng trắng cuối tên
    if name.split(".")[0].upper() in _RESERVED:
        name = "_" + name
    return name


def _printable(text):
    """Bỏ ký tự điều khiển (xuống dòng, ESC, ...) để người gửi không in được dòng giả lên màn hình."""
    return "".join(c if c.isprintable() else "?" for c in text)


def human_size(n):
    if n < 1024:
        return f"{n} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}"

def unique_path(folder, name):
    base, ext = os.path.splitext(name)
    path, i = os.path.join(folder, name), 1
    while os.path.exists(path):
        path = os.path.join(folder, f"{base} ({i}){ext}")
        i += 1
    return path

def _progress(label, done, total, last_mark):
    # in mỗi 10%, trả về mốc đã in; mốc 100% để dòng "Done." in
    if total == 0:
        return last_mark
    pct = done * 100 // total
    mark = pct // 10 * 10
    if last_mark < mark < 100:
        ui.out(f"[*] {label} ... {mark}%")
        return mark
    return last_mark

def send_file(path):
    if not os.path.isfile(path):
        ui.out(f"[!] Không tìm thấy file: {path}")
        return
    name = os.path.basename(path)
    if "|" in name or len(name.encode("utf-8")) > state.MAX_FIELD:
        ui.out(f"[!] Tên file không hợp lệ (chứa '|' hoặc dài quá {state.MAX_FIELD} byte): {name}")
        return
    peer = chat.get_current()          # lấy người nhận lúc gõ lệnh
    if peer is None:
        ui.out("[!] Chưa chat với ai")
        return
    threading.Thread(target=_send_worker, args=(peer, path, name), daemon=True).start()

def _send_worker(peer, path, name):
    with state.lock:
        sender = state.me["name"]
    try:
        size = os.path.getsize(path)
        label = f"Sending {name} ({human_size(size)})"
        with socket.create_connection((peer["ip"], peer["port"]), timeout=state.CONNECT_TIMEOUT) as sock:
            sock.settimeout(None)
            sock.sendall(f"FILE|{sender}|{name}|{size}|".encode("utf-8"))
            with open(path, "rb") as f:
                sent, mark = 0, 0
                while sent < size:      # gửi đúng `size` byte dù file bị sửa trong lúc gửi
                    chunk = f.read(min(state.CHUNK, size - sent))
                    if not chunk:
                        raise OSError("file bị thay đổi trong lúc gửi")
                    sock.sendall(chunk)
                    sent += len(chunk)
                    mark = _progress(label, sent, size, mark)
        ui.out(f"[*] {label} ... 100% Done.")
    except OSError as e:               # gồm cả ConnectionError và timeout
        ui.out(f"[!] Gửi {name} thất bại: {e}")

def handle_incoming_file(sock, addr):
    sock.settimeout(RECV_TIMEOUT)      # bên gửi im lặng quá lâu -> recv ném timeout (ConnectionError)
    sender = _printable(protocol.read_until_bar(sock))
    name = protocol.read_until_bar(sock)
    size = protocol.read_size(sock, limit=1 << 40)

    base = safe_filename(name)
    if not base:
        ui.out(f"[!] Từ chối file từ {sender}: tên file không hợp lệ")
        raise protocol.ProtocolError("tên file không hợp lệ")

    os.makedirs(state.DOWNLOAD_DIR, exist_ok=True)
    if size > shutil.disk_usage(state.DOWNLOAD_DIR).free:
        ui.out(f"[!] Từ chối {base} từ {sender}: không đủ dung lượng đĩa ({human_size(size)})")
        raise protocol.ProtocolError("không đủ dung lượng đĩa")
    part = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=state.DOWNLOAD_DIR,
            prefix="recv-",
            suffix=".part",
            delete=False,
        ) as f:
            part = f.name
            left, done, mark = size, 0, 0

            while left > 0:
                data = protocol.recv_exact(sock, min(state.CHUNK, left))
                f.write(data)
                left -= len(data)
                done += len(data)
                mark = _progress(
                    f"Receiving {base}", done, size, mark
                )

        with _finalize_lock:
            target = unique_path(state.DOWNLOAD_DIR, base)
            os.replace(part, target)

        saved_name = os.path.basename(target)
        ui.out(f"[*] Received {saved_name} from {sender} ... 100% Done.")

    except (OSError, protocol.ProtocolError) as e:
        if part is not None and os.path.exists(part):
            os.remove(part)
        ui.out(f"[!] Nhận {base} thất bại: {e}")
        raise
