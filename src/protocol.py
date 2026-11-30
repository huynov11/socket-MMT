"""
protocol.py (Huy) - Đóng gói và đọc frame V2 (CONTRACT_V2 §2-4).

Quy tắc chung: mọi trường header là UTF-8 và kết thúc bằng '|'.
Phần nội dung (MSG2) đọc theo độ dài, nên được phép chứa '|'.

Hàm encode_* chỉ tạo bytes, không gửi. Gửi bằng send() - chỗ duy nhất ghi socket chat,
để 2 thread (gửi tin và trả ACK) không ghi chen byte vào nhau.

Inspector (M5) quan sát frame qua biến `tap`: send() và các hàm read_* gọi note(...) cho mỗi frame.
"""
import re
import struct
import uuid

import state

# UUID4 dạng chuẩn: chữ thường, có gạch, ký tự đầu nhóm 3 là '4', đầu nhóm 4 là 8/9/a/b
_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_CAP = re.compile(r"[a-z]+")
_FORMAT = re.compile(r"[a-z0-9-]{1,64}")

REASONS = ("ok", "rejected", "timeout", "too_large", "invalid", "io_error",
           "cancelled", "busy", "unsupported", "hangup", "lost")

tap = None   # inspector gán hàm tap(transport, direction, where, frame_bytes); None = không quan sát


class ProtocolError(Exception):
    pass


def note(transport, direction, where, frame):
    """Báo 1 frame cho inspector (nếu đang bật). Không bao giờ ném lỗi."""
    t = tap
    if t is not None:
        try:
            t(transport, direction, where, frame)
        except Exception:
            pass


def _rx(sock, build):
    """Báo frame vừa đọc xong. build() dựng lại bytes của frame (chỉ gọi khi inspector đang bật)."""
    if tap is not None:
        note("TCP", "RX", sock, build())


# =====================================================================
#  Kiểm tra giá trị
# =====================================================================
def valid_id(s) -> bool:
    return isinstance(s, str) and _ID.fullmatch(s) is not None


def valid_name(s) -> bool:
    """1..MAX_NAME ký tự, không có '|', không có ký tự điều khiển (CR, LF, tab, ...)."""
    return (isinstance(s, str) and 1 <= len(s) <= state.MAX_NAME
            and "|" not in s and s.isprintable())


def _check_id(s):
    if not valid_id(s):
        raise ProtocolError(f"ID không hợp lệ: {s!r}")
    return s


def _check_name(s):
    if not valid_name(s):
        raise ProtocolError(f"Tên không hợp lệ: {s!r}")
    return s


def _check_field(s, what):
    """Trường văn bản tự do (tên file): không rỗng, không '|', không CR/LF, vừa MAX_FIELD byte."""
    if (not isinstance(s, str) or not s or "|" in s or "\r" in s or "\n" in s
            or len(s.encode("utf-8")) > state.MAX_FIELD):
        raise ProtocolError(f"{what} không hợp lệ: {s!r}")
    return s


def _check_reason(s):
    if s not in REASONS:
        raise ProtocolError(f"reason không hợp lệ: {s!r}")
    return s


def _check_format(s):
    if not isinstance(s, str) or _FORMAT.fullmatch(s) is None:
        raise ProtocolError(f"format không hợp lệ: {s!r}")
    return s


def _to_int(s, lo, hi, what):
    if not (s.isascii() and s.isdecimal()):
        raise ProtocolError(f"{what} không phải số: {s!r}")
    n = int(s)
    if not lo <= n <= hi:
        raise ProtocolError(f"{what} ngoài khoảng {lo}..{hi}: {n}")
    return n


def _check_port(p):
    if not isinstance(p, int) or not 1 <= p <= 65535:
        raise ProtocolError(f"Port không hợp lệ: {p!r}")
    return p


# =====================================================================
#  Đọc từ socket TCP (giữ từ V1)
# =====================================================================
def recv_exact(sock, n: int) -> bytes:
    if n < 0:
        raise ProtocolError("Số byte cần đọc không hợp lệ")

    data = bytearray()
    while len(data) < n:
        try:
            part = sock.recv(n - len(data))
        except OSError as exc:
            raise ConnectionError("Không đọc được dữ liệu") from exc

        if not part:
            raise ConnectionError("Kết nối đóng khi chưa nhận đủ dữ liệu")

        data.extend(part)

    return bytes(data)


def read_until_bar(sock) -> str:
    raw = bytearray()

    while True:
        byte = recv_exact(sock, 1)

        if byte == b"|":
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ProtocolError("Header không phải UTF-8 hợp lệ") from exc

        if len(raw) >= state.MAX_FIELD:
            raise ProtocolError("Trường header quá dài")

        raw.extend(byte)


def read_size(sock, limit: int) -> int:
    return _to_int(read_until_bar(sock), 0, limit, "Độ dài")


def read_id(sock) -> str:
    return _check_id(read_until_bar(sock))


def read_name(sock) -> str:
    return _check_name(read_until_bar(sock))


def send(sock, frame: bytes, lock=None) -> None:
    """Gửi trọn 1 frame. Có lock thì giữ lock trong lúc gửi để frame không bị chen."""
    try:
        if lock is None:
            sock.sendall(frame)
        else:
            with lock:
                sock.sendall(frame)
    except OSError as exc:
        raise ConnectionError("Không gửi được dữ liệu") from exc
    note("TCP", "TX", sock, frame)


# =====================================================================
#  Kết nối chat
# =====================================================================
def encode_hi(uid: str, name: str) -> bytes:
    return f"HI2|{_check_id(uid)}|{_check_name(name)}|".encode("utf-8")


def read_hi(sock, kind=None) -> tuple:
    """Đọc frame HI2, trả về (uid, name).
    kind=None: tự đọc trường đầu (bên mở đọc câu trả lời); worker đã đọc trường đầu thì truyền vào."""
    if kind is None:
        kind = read_until_bar(sock)
    if kind != "HI2":
        raise ProtocolError(f"Chờ HI2 nhưng nhận {kind!r}")
    uid, name = read_id(sock), read_name(sock)
    _rx(sock, lambda: encode_hi(uid, name))
    return uid, name


def encode_msg(mid: str, text: str) -> bytes:
    body = text.encode("utf-8")
    if len(body) > state.MAX_MSG:
        raise ProtocolError("Tin nhắn quá dài")
    return f"MSG2|{_check_id(mid)}|{len(body)}|".encode("ascii") + body


def encode_ack(mid: str) -> bytes:
    return f"ACK2|{_check_id(mid)}|".encode("ascii")


def encode_ping(pid: str) -> bytes:
    return f"PING2|{_check_id(pid)}|".encode("ascii")


def encode_pong(pid: str) -> bytes:
    return f"PONG2|{_check_id(pid)}|".encode("ascii")


def encode_bye() -> bytes:
    return b"BYE2|"


# --- gọi thoại (CONTRACT_V2 §4.4) ---
def encode_call_offer(cid, udp_port, fmt):
    return f"CALL_OFFER2|{_check_id(cid)}|{_check_port(udp_port)}|{_check_format(fmt)}|".encode("ascii")


def encode_call_accept(cid, udp_port, fmt):
    return f"CALL_ACCEPT2|{_check_id(cid)}|{_check_port(udp_port)}|{_check_format(fmt)}|".encode("ascii")


def encode_call_reject(cid, reason):
    return f"CALL_REJECT2|{_check_id(cid)}|{_check_reason(reason)}|".encode("ascii")


def encode_call_busy(cid):
    return f"CALL_BUSY2|{_check_id(cid)}|".encode("ascii")


def encode_call_cancel(cid):
    return f"CALL_CANCEL2|{_check_id(cid)}|".encode("ascii")


def encode_call_end(cid, reason):
    return f"CALL_END2|{_check_id(cid)}|{_check_reason(reason)}|".encode("ascii")


_REBUILD = {
    "ACK2": encode_ack, "PING2": encode_ping, "PONG2": encode_pong,
    "CALL_OFFER2": encode_call_offer, "CALL_ACCEPT2": encode_call_accept,
    "CALL_REJECT2": encode_call_reject, "CALL_BUSY2": encode_call_busy,
    "CALL_CANCEL2": encode_call_cancel, "CALL_END2": encode_call_end,
}


def read_chat_frame(sock) -> tuple:
    """Đọc 1 frame sau HI2. Trả về một trong:
    ("MSG2", mid, text) | ("ACK2", mid) | ("PING2", pid) | ("PONG2", pid) | ("BYE2",)
    ("CALL_OFFER2", cid, port, fmt) | ("CALL_ACCEPT2", cid, port, fmt) | ("CALL_REJECT2", cid, reason)
    ("CALL_BUSY2", cid) | ("CALL_CANCEL2", cid) | ("CALL_END2", cid, reason)"""
    kind = read_until_bar(sock)

    if kind == "MSG2":
        mid = read_id(sock)
        body = recv_exact(sock, read_size(sock, state.MAX_MSG))
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ProtocolError("Tin nhắn không phải UTF-8 hợp lệ") from exc
        _rx(sock, lambda: encode_msg(mid, text))
        return ("MSG2", mid, text)

    if kind == "BYE2":
        _rx(sock, encode_bye)
        return ("BYE2",)

    if kind in ("ACK2", "PING2", "PONG2", "CALL_BUSY2", "CALL_CANCEL2"):
        frame = (kind, read_id(sock))
    elif kind in ("CALL_OFFER2", "CALL_ACCEPT2"):
        frame = (kind, read_id(sock), _to_int(read_until_bar(sock), 1, 65535, "Port"),
                 _check_format(read_until_bar(sock)))
    elif kind in ("CALL_REJECT2", "CALL_END2"):
        frame = (kind, read_id(sock), _check_reason(read_until_bar(sock)))
    else:
        raise ProtocolError(f"Loại frame không hợp lệ: {kind!r}")
    _rx(sock, lambda: _REBUILD[kind](*frame[1:]))
    return frame


# =====================================================================
#  Kết nối file (CONTRACT_V2 §4.2)
# =====================================================================
def encode_file(sender, tid, name, size) -> bytes:
    if not isinstance(size, int) or size < 0:
        raise ProtocolError("size không hợp lệ")
    return f"FILE2|{_check_id(sender)}|{_check_id(tid)}|{_check_field(name, 'Tên file')}|{size}|".encode("utf-8")


def read_file_header(sock) -> tuple:
    """Đọc phần còn lại của FILE2 (worker đã đọc trường đầu). Trả về (sender, tid, name, size).
    size chưa so với MAX_FILE_SIZE: filetransfer tự kiểm tra để trả FILE_REJECT2 too_large."""
    sender, tid = read_id(sock), read_id(sock)
    name = _check_field(read_until_bar(sock), "Tên file")
    size = read_size(sock, 10 ** 15)
    _rx(sock, lambda: encode_file(sender, tid, name, size))
    return sender, tid, name, size


def encode_file_accept(tid) -> bytes:
    return f"FILE_ACCEPT2|{_check_id(tid)}|".encode("ascii")


def encode_file_reject(tid, reason) -> bytes:
    return f"FILE_REJECT2|{_check_id(tid)}|{_check_reason(reason)}|".encode("ascii")


def read_file_reply(sock) -> tuple:
    """("FILE_ACCEPT2", tid) hoặc ("FILE_REJECT2", tid, reason)."""
    kind = read_until_bar(sock)
    if kind == "FILE_ACCEPT2":
        frame = (kind, read_id(sock))
        _rx(sock, lambda: encode_file_accept(frame[1]))
    elif kind == "FILE_REJECT2":
        frame = (kind, read_id(sock), _check_reason(read_until_bar(sock)))
        _rx(sock, lambda: encode_file_reject(*frame[1:]))
    else:
        raise ProtocolError(f"Chờ FILE_ACCEPT2/FILE_REJECT2 nhưng nhận {kind!r}")
    return frame


def encode_file_result(tid, status, reason) -> bytes:
    if status not in ("ok", "error"):
        raise ProtocolError("status phải là ok/error")
    return f"FILE_RESULT2|{_check_id(tid)}|{status}|{_check_reason(reason)}|".encode("ascii")


def read_file_result(sock) -> tuple:
    """Trả về (tid, status, reason)."""
    kind = read_until_bar(sock)
    if kind != "FILE_RESULT2":
        raise ProtocolError(f"Chờ FILE_RESULT2 nhưng nhận {kind!r}")
    tid, status = read_id(sock), read_until_bar(sock)
    if status not in ("ok", "error"):
        raise ProtocolError(f"status không hợp lệ: {status!r}")
    reason = _check_reason(read_until_bar(sock))
    _rx(sock, lambda: encode_file_result(tid, status, reason))
    return tid, status, reason


# =====================================================================
#  UDP discovery
# =====================================================================
def encode_hello(uid: str, name: str, port: int, status: str, caps) -> bytes:
    if not 1 <= port <= 65535 or status not in state.STATUSES:
        raise ProtocolError("Port hoặc status không hợp lệ")
    if not caps or not all(_CAP.fullmatch(c) for c in caps):
        raise ProtocolError("caps không hợp lệ")
    data = f"HELLO2|{_check_id(uid)}|{_check_name(name)}|{port}|{status}|{','.join(caps)}|".encode("utf-8")
    if len(data) > state.MAX_DATAGRAM:
        raise ProtocolError("Gói HELLO2 quá dài")
    return data


def parse_hello(data: bytes) -> dict:
    """Tách 1 datagram HELLO2. Sai bất kỳ điểm nào -> ProtocolError (discovery bỏ qua im lặng)."""
    if len(data) > state.MAX_DATAGRAM:
        raise ProtocolError("Gói quá dài")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProtocolError("Gói không phải UTF-8") from exc
    if not text.endswith("|"):
        raise ProtocolError("Gói phải kết thúc bằng '|'")

    parts = text[:-1].split("|")
    if len(parts) != 6 or parts[0] != "HELLO2":
        raise ProtocolError("Không phải gói HELLO2")
    _, uid, name, port, status, caps = parts

    if status not in state.STATUSES:
        raise ProtocolError(f"Status không hợp lệ: {status!r}")
    cap_list = caps.split(",")
    if not all(_CAP.fullmatch(c) for c in cap_list):
        raise ProtocolError(f"caps không hợp lệ: {caps!r}")
    return {"user_id": _check_id(uid), "name": _check_name(name),
            "port": _to_int(port, 1, 65535, "Port"), "status": status, "caps": cap_list}


# =====================================================================
#  UDP media (voice) - nhị phân, network byte order
#  magic 2 | version 1 | type 1 | call_id 16 | seq 4 | timestamp 4 | length 2 | payload
# =====================================================================
MEDIA_MAGIC = b"LL"
MEDIA_VERSION = 1
MEDIA_AUDIO = 1
_MEDIA = struct.Struct("!2sBB16sIIH")
MEDIA_HEADER = _MEDIA.size            # 30 byte


def encode_media(cid: str, seq: int, ts: int, payload: bytes) -> bytes:
    data = _MEDIA.pack(MEDIA_MAGIC, MEDIA_VERSION, MEDIA_AUDIO, uuid.UUID(_check_id(cid)).bytes,
                       seq % 2 ** 32, ts % 2 ** 32, len(payload)) + payload
    if len(data) > state.MAX_DATAGRAM:
        raise ProtocolError("Gói media quá dài")
    return data


def parse_media(data: bytes) -> tuple:
    """Trả về (cid, seq, ts, payload)."""
    if len(data) < MEDIA_HEADER or len(data) > state.MAX_DATAGRAM:
        raise ProtocolError("Độ dài gói media sai")
    magic, ver, typ, cid, seq, ts, length = _MEDIA.unpack_from(data)
    if magic != MEDIA_MAGIC or ver != MEDIA_VERSION or typ != MEDIA_AUDIO:
        raise ProtocolError("Header media sai")
    if length != len(data) - MEDIA_HEADER:
        raise ProtocolError("length media không khớp")
    return str(uuid.UUID(bytes=cid)), seq, ts, data[MEDIA_HEADER:]
