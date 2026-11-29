"""
secure.py - Lớp bảo mật (thiết kế: docs/bao-mat-thiet-ke.md).

Cả nhóm dùng chung một khóa ngẫu nhiên 32 byte, lưu trong file lanchat.key (hoặc biến môi trường LANCHAT_KEY):
    TCP (chat + file): TLS 1.3 với khóa chia sẻ trước (TLS-PSK) -> chứng minh danh tính + mã hóa + chống sửa.
    UDP (HELLO)      : thêm |<timestamp>|<HMAC-SHA256> -> chống giả mạo; lệch giờ quá HELLO_MAX_SKEW thì bỏ.

Chưa gọi enable() thì mọi hàm ở đây để dữ liệu đi nguyên (chế độ không mã hóa). lanchat.py luôn gọi enable(),
trừ khi người dùng tự bật --insecure. Không bao giờ tự lùi về không mã hóa khi bắt tay lỗi.
"""
import hashlib
import hmac
import os
import secrets
import ssl
import time

import state

KEY_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lanchat.key")
_IDENTITY = "lanchat"   # tên của khóa trong bắt tay PSK; cả nhóm cùng một khóa nên cùng một tên

_key = None
_server_ctx = None
_client_ctx = None


# =====================================================================
#  Khóa nhóm
# =====================================================================
def gen_key(path=KEY_FILE):
    """Tạo file khóa mới. Đã có file thì ném FileExistsError (tránh lỡ tay đổi khóa của cả nhóm)."""
    with open(path, "x", encoding="ascii") as f:
        f.write(secrets.token_hex(32) + "\n")
    return path


def load_key(path=KEY_FILE):
    """Đọc khóa từ biến môi trường LANCHAT_KEY, không có thì từ file. Không có cả hai thì trả None.
    Khóa sai định dạng thì ném ValueError."""
    text = os.environ.get("LANCHAT_KEY")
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
    """Bật bảo mật với khóa này. Python không hỗ trợ TLS-PSK thì ném RuntimeError."""
    global _key, _server_ctx, _client_ctx
    if not hasattr(ssl.SSLContext, "set_psk_server_callback"):
        raise RuntimeError("bản Python này không hỗ trợ TLS-PSK (ssl.SSLContext.set_psk_server_callback)")
    server = _context(ssl.PROTOCOL_TLS_SERVER)
    server.set_psk_server_callback(lambda identity: key)   # khóa sai -> binder sai -> bắt tay thất bại
    # Không gửi session ticket: bên gửi file gửi xong là đóng, không đọc ticket; trên Windows đóng socket
    # khi còn dữ liệu chưa đọc sinh ra RST, bên nhận có thể mất phần cuối dữ liệu.
    server.num_tickets = 0
    client = _context(ssl.PROTOCOL_TLS_CLIENT)
    client.set_psk_client_callback(lambda hint: (_IDENTITY, key))
    _key, _server_ctx, _client_ctx = key, server, client


def enabled():
    return _key is not None


def _context(protocol):
    ctx = ssl.SSLContext(protocol)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE            # không dùng chứng chỉ: danh tính được chứng minh bằng khóa PSK
    return ctx


# =====================================================================
#  TCP: TLS-PSK
# =====================================================================
def wrap_server(sock):
    """Bắt tay TLS phía nhận kết nối. Dùng timeout đang đặt trên sock. Lỗi -> ssl.SSLError (là OSError)."""
    return _server_ctx.wrap_socket(sock, server_side=True) if _key else sock


def wrap_client(sock):
    """Bắt tay TLS phía mở kết nối."""
    return _client_ctx.wrap_socket(sock) if _key else sock


def tag(sock):
    """Hậu tố cho dòng 'Connected to ...', ví dụ ' [TLSv1.3]'. Không mã hóa thì rỗng."""
    return f" [{sock.version()}]" if isinstance(sock, ssl.SSLSocket) else ""


# =====================================================================
#  UDP: ký gói HELLO
# =====================================================================
def _mac(body):
    return hmac.new(_key, body.encode("utf-8"), hashlib.sha256).hexdigest()


def sign_hello(hello):
    """'HELLO|name|port|status' -> 'HELLO|name|port|status|<timestamp>|<mac>'."""
    if not _key:
        return hello
    body = f"{hello}|{int(time.time())}"
    return f"{body}|{_mac(body)}"


def verify_hello(text):
    """Trả lại phần 'HELLO|name|port|status' nếu chữ ký đúng và giờ không lệch quá HELLO_MAX_SKEW; sai thì None."""
    if not _key:
        return text
    body, _, mac = text.rpartition("|")
    hello, _, ts = body.rpartition("|")
    if not hmac.compare_digest(mac.encode("utf-8"), _mac(body).encode("utf-8")):
        return None
    if not (ts.isascii() and ts.isdigit()) or abs(time.time() - int(ts)) > state.HELLO_MAX_SKEW:
        return None
    return hello
