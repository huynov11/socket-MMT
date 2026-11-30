"""
secure.py (Nam) - Lớp bảo mật của LANLink 2.0 (thiết kế: docs/bao-mat-thiet-ke-v2.md).

Cả nhóm dùng chung một khóa ngẫu nhiên 32 byte: file data/lanlink.key (hoặc biến môi trường LANLINK_KEY).
    TCP (chat + file): TLS 1.3 với khóa chia sẻ trước (TLS-PSK) -> chứng minh thuộc nhóm + mã hóa + chống sửa.
    UDP (HELLO2)     : thêm <timestamp>|<HMAC-SHA256>| -> người ngoài không giả được; lệch giờ quá HELLO_MAX_SKEW thì bỏ.
Âm thanh gọi thoại (UDP) KHÔNG được bảo vệ (nhóm quyết định bỏ qua).

Chưa gọi enable() thì mọi hàm để dữ liệu đi nguyên (chế độ không mã hóa, dùng cho test cũ và --insecure).
gui_app luôn gọi enable(), trừ khi người dùng tự bật --insecure. Không bao giờ tự lùi về không mã hóa khi lỗi.
"""
import hashlib
import hmac
import os
import secrets
import ssl
import time

import state

KEY_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "lanlink.key")
KEY_ENV = "LANLINK_KEY"
_IDENTITY = "lanlink"   # tên của khóa trong bắt tay PSK; cả nhóm chung một khóa nên chung một tên

_key = None
_server_ctx = None
_client_ctx = None


# =====================================================================
#  Khóa nhóm
# =====================================================================
def gen_key(path=KEY_FILE):
    """Tạo file khóa mới. Đã có file thì ném FileExistsError (tránh lỡ tay đổi khóa của cả nhóm)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x", encoding="ascii") as f:
        f.write(secrets.token_hex(32) + "\n")
    return path


def load_key(path=KEY_FILE):
    """Đọc khóa từ LANLINK_KEY, không có thì từ file. Không có cả hai -> None. Sai định dạng -> ValueError."""
    text = os.environ.get(KEY_ENV)
    if text is None:
        try:
            with open(path, encoding="ascii") as f:
                text = f.read()
        except FileNotFoundError:
            return None
    key = bytes.fromhex(text.strip())          # ký tự không phải hex -> ValueError
    if len(key) != 32:
        raise ValueError("khóa phải dài 32 byte (64 ký tự hex)")
    return key


def enable(key):
    """Bật bảo mật với khóa này. Python không hỗ trợ TLS-PSK -> RuntimeError."""
    global _key, _server_ctx, _client_ctx
    if not hasattr(ssl.SSLContext, "set_psk_server_callback"):
        raise RuntimeError("bản Python này không hỗ trợ TLS-PSK (ssl.SSLContext.set_psk_server_callback)")
    server = _context(ssl.PROTOCOL_TLS_SERVER)
    server.set_psk_server_callback(lambda identity: key)   # khóa sai -> binder sai -> bắt tay thất bại
    # Không gửi session ticket: bên đóng trước mà chưa đọc ticket thì Windows gửi RST,
    # bên kia có thể mất phần cuối dữ liệu (đo ở bản CLI: 25/30 lần hỏng khi có ticket).
    server.num_tickets = 0
    client = _context(ssl.PROTOCOL_TLS_CLIENT)
    client.set_psk_client_callback(lambda hint: (_IDENTITY, key))
    _key, _server_ctx, _client_ctx = key, server, client


def disable():
    """Về chế độ không mã hóa (chỉ dùng trong test)."""
    global _key, _server_ctx, _client_ctx
    _key = _server_ctx = _client_ctx = None


def enabled():
    return _key is not None


def _context(protocol):
    ctx = ssl.SSLContext(protocol)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE            # không dùng chứng chỉ: thuộc nhóm hay không do khóa PSK quyết định
    return ctx


# =====================================================================
#  TCP: TLS-PSK
# =====================================================================
def wrap_server(sock):
    """Bắt tay TLS phía nhận kết nối, dùng timeout đang đặt trên sock. Lỗi -> ssl.SSLError (là OSError)."""
    return _server_ctx.wrap_socket(sock, server_side=True) if _key else sock


def wrap_client(sock):
    """Bắt tay TLS phía mở kết nối."""
    return _client_ctx.wrap_socket(sock) if _key else sock


# =====================================================================
#  UDP: ký gói HELLO2
# =====================================================================
def _mac(body: bytes) -> bytes:
    return hmac.new(_key, body, hashlib.sha256).hexdigest().encode("ascii")


def sign_hello(data: bytes) -> bytes:
    """b'HELLO2|...|caps|' -> b'HELLO2|...|caps|<timestamp>|<mac>|' (mac tính trên mọi byte đứng trước nó)."""
    if not _key:
        return data
    body = data + f"{int(time.time())}|".encode("ascii")
    return body + _mac(body) + b"|"


def verify_hello(data: bytes):
    """Trả lại phần b'HELLO2|...|caps|' nếu chữ ký đúng và giờ không lệch quá HELLO_MAX_SKEW; sai -> None."""
    if not _key:
        return data
    if not data.endswith(b"|"):
        return None
    parts = data[:-1].rsplit(b"|", 2)          # [HELLO2|...|caps, timestamp, mac]
    if len(parts) != 3:
        return None
    hello, ts, mac = parts
    body = hello + b"|" + ts + b"|"
    if not hmac.compare_digest(mac, _mac(body)):
        return None
    if not (ts.isascii() and ts.isdigit()) or abs(time.time() - int(ts)) > state.HELLO_MAX_SKEW:
        return None
    return hello + b"|"
