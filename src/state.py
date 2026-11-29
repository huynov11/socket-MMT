import threading

UDP_PORT = 9999
BROADCAST_INTERVAL = 3
PEER_TIMEOUT = 10
DEFAULT_TCP_PORT = 5000
MAX_FIELD = 255
MAX_MSG = 65536 
CHUNK = 65536
CONNECT_TIMEOUT = 3
HELLO_MAX_SKEW = 30     # giây: gói HELLO có giờ lệch hơn mức này thì bỏ (chống phát lại, docs/bao-mat-thiet-ke.md)
DOWNLOAD_DIR = r"downloads/"

lock = threading.Lock()

me = {
    "name" : "",
    "port" : DEFAULT_TCP_PORT,
    "status" : "online",
}
peers = {}
last_list = []

chats = {}
history = {}
unread = {}
current = None