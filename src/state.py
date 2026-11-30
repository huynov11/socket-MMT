"""
state.py - Hằng số và dữ liệu runtime dùng chung (CONTRACT_V2 §1, §5).

Mọi biến dữ liệu bên dưới chỉ được đọc/ghi bên trong `with lock:`.
Không gửi/nhận socket, không truy vấn DB, không events.emit khi đang giữ lock.
"""
import threading

# --- giữ từ V1 / đề bài ---
UDP_PORT = 9999
BROADCAST_INTERVAL = 3
PEER_TIMEOUT = 10
DEFAULT_TCP_PORT = 5000
MAX_FIELD = 255
MAX_MSG = 65536
CHUNK = 65536
CONNECT_TIMEOUT = 3
DOWNLOAD_DIR = "downloads"

# --- V2 ---
HEADER_TIMEOUT = 10
MAX_NAME = 32                 # ký tự của tên hiển thị
MAX_DATAGRAM = 1200
MAX_FILE_SIZE = 2 * 1024 ** 3
ACCEPT_TIMEOUT = 30
RESULT_TIMEOUT = 30           # chờ FILE_RESULT2 sau khi gửi xong byte cuối
PROBE_INTERVAL = 1
PROBE_TIMEOUT = 3
MAX_WORKERS = 64              # số kết nối đang xử lý cùng lúc tối đa
MAX_INSPECTOR_EVENTS = 2000
STATUSES = ("online", "away")

# --- bảo mật (docs/bao-mat-thiet-ke-v2.md) ---
HELLO_MAX_SKEW = 30           # giây: HELLO2 lệch giờ hơn mức này thì bỏ (chống phát lại)
PREAUTH_TIMEOUT = 3           # giây: bắt tay TLS + frame đầu phải xong trong thời gian này
MAX_PREAUTH_PER_IP = 4        # kết nối chưa xác thực cùng lúc từ 1 IP; quá thì đóng ngay
CAPS = ("chat", "file", "monitor", "voice")

# --- voice (M7) ---
CALL_RING_TIMEOUT = 30
MEDIA_IDLE_TIMEOUT = 5
AUDIO_RATE = 16000
AUDIO_FRAME = 320             # mẫu / khung 20 ms
AUDIO_FORMAT = "pcm16le-16000-mono-20ms"
JITTER_PREBUFFER = 3
JITTER_MAX = 10

# --- dữ liệu runtime ---
lock = threading.Lock()

me = {"user_id": "", "name": "", "port": DEFAULT_TCP_PORT, "status": "online", "caps": ["chat", "file"]}
peers = {}          # user_id -> {"name","ip","port","status","caps","last_seen"(monotonic)}
chats = {}          # user_id -> chat.Conn
current = None      # user_id của cuộc trò chuyện đang mở và đang được xem
unread = {}         # user_id -> int
transfers = {}      # transfer_id -> dict (xem filetransfer.py)
traffic = {}        # user_id -> [tx_bytes, rx_bytes] payload ứng dụng, monitor lấy hiệu số
download_dir = DOWNLOAD_DIR


def reset():
    """Xóa dữ liệu của phiên đăng nhập (đăng xuất / chạy test)."""
    global current, download_dir
    with lock:
        me.update(user_id="", name="", port=DEFAULT_TCP_PORT, status="online", caps=["chat", "file"])
        peers.clear()
        chats.clear()
        unread.clear()
        transfers.clear()
        traffic.clear()
        current = None
        download_dir = DOWNLOAD_DIR


def add_traffic(peer_id, tx=0, rx=0):
    with lock:
        t = traffic.setdefault(peer_id, [0, 0])
        t[0] += tx
        t[1] += rx
