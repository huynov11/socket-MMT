"""
storage.py - Lưu dữ liệu cục bộ bằng SQLite (CONTRACT_V2 §5, scope §6).

Một file DB mỗi thư mục --data. Mọi bảng có owner_id để tách dữ liệu giữa các tài khoản.
Một kết nối dùng chung, bảo vệ bằng _lock riêng (KHÔNG dùng state.lock cho DB).
Mọi câu SQL dùng tham số '?', không ghép chuỗi từ dữ liệu người dùng.
"""
import os
import sqlite3
import threading
import time

_conn = None
_lock = threading.RLock()

SCHEMA_VERSION = 1
_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id       TEXT PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name  TEXT NOT NULL,
    avatar_path   TEXT,
    created_at    REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS known_peers (
    owner_id     TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    peer_id      TEXT NOT NULL,
    display_name TEXT NOT NULL,
    last_ip      TEXT,
    last_port    INTEGER,
    last_seen    REAL,
    PRIMARY KEY (owner_id, peer_id)
);
CREATE TABLE IF NOT EXISTS messages (
    owner_id   TEXT NOT NULL,
    message_id TEXT NOT NULL,
    peer_id    TEXT NOT NULL,
    direction  TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    content    TEXT NOT NULL,
    ts         REAL NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('pending', 'sent', 'delivered', 'failed')),
    is_read    INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (owner_id, message_id),
    FOREIGN KEY (owner_id, peer_id) REFERENCES known_peers(owner_id, peer_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(owner_id, peer_id, ts);
CREATE TABLE IF NOT EXISTS file_transfers (
    owner_id    TEXT NOT NULL,
    transfer_id TEXT NOT NULL,
    peer_id     TEXT NOT NULL,
    direction   TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    filename    TEXT NOT NULL,
    size_bytes  INTEGER NOT NULL,
    done_bytes  INTEGER NOT NULL DEFAULT 0,
    local_path  TEXT,
    status      TEXT NOT NULL,
    reason      TEXT,
    ts          REAL NOT NULL,
    finished_at REAL,
    PRIMARY KEY (owner_id, transfer_id),
    FOREIGN KEY (owner_id, peer_id) REFERENCES known_peers(owner_id, peer_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS call_history (
    owner_id     TEXT NOT NULL,
    call_id      TEXT NOT NULL,
    peer_id      TEXT NOT NULL,
    direction    TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    started_at   REAL NOT NULL,
    connected_at REAL,
    ended_at     REAL,
    result       TEXT,
    PRIMARY KEY (owner_id, call_id),
    FOREIGN KEY (owner_id, peer_id) REFERENCES known_peers(owner_id, peer_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS settings (
    owner_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    key      TEXT NOT NULL,
    value    TEXT NOT NULL,
    PRIMARY KEY (owner_id, key)
);
"""

DEFAULT_SETTINGS = {
    "theme": "dark",
    "download_dir": "downloads",
    "notifications": "1",
    "sound": "1",
    "tray": "0",
    "show_payload": "0",
    "audio_input": "",
    "audio_output": "",
}

# Không ghi đè trạng thái "tốt hơn" bằng trạng thái "kém hơn" (ACK2 có thể tới trước khi kịp đánh "sent").
_STATUS_RANK = {"pending": 0, "failed": 1, "sent": 2, "delivered": 3}


class StorageError(Exception):
    pass


def open_db(path):
    """Mở (tạo nếu chưa có) DB và chạy migration. Gọi 1 lần khi khởi động."""
    global _conn
    close()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        conn.close()
        raise StorageError(f"DB được tạo bởi phiên bản mới hơn (schema {version})")
    conn.executescript(_SCHEMA)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    # tin đang chờ gửi từ lần chạy trước không còn thread nào lo -> coi là thất bại
    conn.execute("UPDATE messages SET status = 'failed' WHERE status = 'pending'")
    conn.execute("UPDATE file_transfers SET status = 'failed', reason = 'io_error' "
                 "WHERE status NOT IN ('completed', 'failed', 'rejected', 'cancelled', 'unconfirmed')")
    conn.commit()
    _conn = conn


def close():
    global _conn
    with _lock:
        if _conn is not None:
            _conn.close()
            _conn = None


def is_open():
    return _conn is not None


def _run(sql, args=(), fetch=None):
    with _lock:
        if _conn is None:
            raise StorageError("DB chưa mở")
        try:
            cur = _conn.execute(sql, args)
            rows = cur.fetchall() if fetch == "all" else cur.fetchone() if fetch == "one" else cur.rowcount
            _conn.commit()
            return rows
        except sqlite3.Error as exc:
            _conn.rollback()
            raise StorageError(str(exc)) from exc


# =====================================================================
#  Tài khoản
# =====================================================================
def create_user(user_id, username, password_hash, display_name):
    try:
        _run("INSERT INTO users(user_id, username, password_hash, display_name, created_at) "
             "VALUES (?, ?, ?, ?, ?)", (user_id, username, password_hash, display_name, time.time()))
    except StorageError as exc:
        if "UNIQUE" in str(exc):
            raise StorageError("username đã tồn tại") from exc
        raise


def get_user_by_username(username):
    row = _run("SELECT * FROM users WHERE username = ?", (username,), "one")
    return dict(row) if row else None


def get_user(user_id):
    row = _run("SELECT * FROM users WHERE user_id = ?", (user_id,), "one")
    return dict(row) if row else None


def update_user(user_id, **fields):
    allowed = {"display_name", "avatar_path", "password_hash"}
    for k, v in fields.items():
        if k not in allowed:
            raise ValueError(k)
        _run(f"UPDATE users SET {k} = ? WHERE user_id = ?", (v, user_id))   # k thuộc danh sách cố định


def list_usernames():
    return [r[0] for r in _run("SELECT username FROM users ORDER BY username", fetch="all")]


# =====================================================================
#  Cài đặt
# =====================================================================
def get_settings(owner):
    s = dict(DEFAULT_SETTINGS)
    for r in _run("SELECT key, value FROM settings WHERE owner_id = ?", (owner,), "all"):
        s[r["key"]] = r["value"]
    return s


def save_setting(owner, key, value):
    if key not in DEFAULT_SETTINGS:
        raise ValueError(key)
    _run("INSERT INTO settings(owner_id, key, value) VALUES (?, ?, ?) "
         "ON CONFLICT(owner_id, key) DO UPDATE SET value = excluded.value", (owner, key, str(value)))


# =====================================================================
#  Peer đã biết
# =====================================================================
def upsert_peer(owner, peer_id, name, ip=None, port=None):
    _run("INSERT INTO known_peers(owner_id, peer_id, display_name, last_ip, last_port, last_seen) "
         "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(owner_id, peer_id) DO UPDATE SET "
         "display_name = excluded.display_name, "
         "last_ip = COALESCE(excluded.last_ip, last_ip), "
         "last_port = COALESCE(excluded.last_port, last_port), last_seen = excluded.last_seen",
         (owner, peer_id, name, ip, port, time.time()))


def known_peers(owner):
    """Peer đã từng nói chuyện, mới hoạt động nhất trước. Có tin cuối và số chưa đọc."""
    rows = _run(
        "SELECT p.peer_id, p.display_name, p.last_ip, p.last_port, p.last_seen, "
        "  (SELECT content FROM messages m WHERE m.owner_id = p.owner_id AND m.peer_id = p.peer_id "
        "   ORDER BY ts DESC LIMIT 1) AS last_text, "
        "  (SELECT MAX(ts) FROM messages m WHERE m.owner_id = p.owner_id AND m.peer_id = p.peer_id) AS last_ts, "
        "  (SELECT COUNT(*) FROM messages m WHERE m.owner_id = p.owner_id AND m.peer_id = p.peer_id "
        "   AND m.is_read = 0) AS unread "
        "FROM known_peers p WHERE p.owner_id = ? ORDER BY COALESCE(last_ts, p.last_seen) DESC",
        (owner,), "all")
    return [dict(r) for r in rows]


# =====================================================================
#  Tin nhắn
# =====================================================================
def add_message(owner, msg, is_read=True):
    """Lưu tin. Trả về False nếu message_id đã có (tin gửi lại vì mất ACK) - không lưu lần 2."""
    try:
        _run("INSERT INTO messages(owner_id, message_id, peer_id, direction, content, ts, status, is_read) "
             "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
             (owner, msg["id"], msg["peer_id"], msg["dir"], msg["text"], msg["ts"], msg["status"],
              1 if is_read else 0))
        return True
    except StorageError as exc:
        if "UNIQUE" in str(exc) or "PRIMARY KEY" in str(exc):
            return False
        raise


def set_message_status(owner, mid, status):
    """Đổi trạng thái tin gửi đi, không cho đi lùi (delivered không quay về sent). Trả về True nếu đổi."""
    rank = _STATUS_RANK[status]
    cases = " ".join(f"WHEN '{s}' THEN {r}" for s, r in _STATUS_RANK.items())
    n = _run(f"UPDATE messages SET status = ? WHERE owner_id = ? AND message_id = ? AND direction = 'out' "
             f"AND (CASE status {cases} END) < ?", (status, owner, mid, rank))
    return n > 0


def get_message(owner, mid):
    row = _run("SELECT * FROM messages WHERE owner_id = ? AND message_id = ?", (owner, mid), "one")
    return _msg(row) if row else None


def _msg(r):
    return {"id": r["message_id"], "peer_id": r["peer_id"], "dir": r["direction"],
            "text": r["content"], "ts": r["ts"], "status": r["status"]}


def load_messages(owner, peer_id, limit=200, before_ts=None):
    """Tin gần nhất (cũ -> mới). before_ts để tải trang cũ hơn."""
    if before_ts is None:
        before_ts = float("inf")
    rows = _run("SELECT * FROM messages WHERE owner_id = ? AND peer_id = ? AND ts < ? "
                "ORDER BY ts DESC, rowid DESC LIMIT ?", (owner, peer_id, before_ts, limit), "all")
    return [_msg(r) for r in reversed(rows)]


def mark_read(owner, peer_id):
    _run("UPDATE messages SET is_read = 1 WHERE owner_id = ? AND peer_id = ? AND is_read = 0",
         (owner, peer_id))


def unread_counts(owner):
    rows = _run("SELECT peer_id, COUNT(*) FROM messages WHERE owner_id = ? AND is_read = 0 "
                "GROUP BY peer_id", (owner,), "all")
    return {r[0]: r[1] for r in rows}


def search_peers(owner, text):
    """peer_id có tên hoặc nội dung tin chứa text (không phân biệt hoa thường với ASCII)."""
    like = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = _run("SELECT peer_id FROM known_peers WHERE owner_id = ? AND display_name LIKE ? ESCAPE '\\' "
                "UNION SELECT peer_id FROM messages WHERE owner_id = ? AND content LIKE ? ESCAPE '\\'",
                (owner, like, owner, like), "all")
    return {r[0] for r in rows}


# =====================================================================
#  Truyền file
# =====================================================================
def add_transfer(owner, t):
    _run("INSERT OR REPLACE INTO file_transfers(owner_id, transfer_id, peer_id, direction, filename, "
         "size_bytes, done_bytes, local_path, status, reason, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
         (owner, t["id"], t["peer_id"], t["dir"], t["name"], t["size"], t.get("done", 0),
          t.get("path"), t["status"], t.get("reason"), t["ts"]))


def update_transfer(owner, tid, **fields):
    allowed = {"done_bytes", "local_path", "status", "reason", "finished_at"}
    sets = []
    for k in fields:
        if k not in allowed:
            raise ValueError(k)
        sets.append(f"{k} = ?")
    if sets:
        _run(f"UPDATE file_transfers SET {', '.join(sets)} WHERE owner_id = ? AND transfer_id = ?",
             (*fields.values(), owner, tid))


def load_transfers(owner, limit=500, peer_id=None):
    sql = "SELECT * FROM file_transfers WHERE owner_id = ?"
    args = [owner]
    if peer_id:
        sql += " AND peer_id = ?"
        args.append(peer_id)
    rows = _run(sql + " ORDER BY ts DESC LIMIT ?", (*args, limit), "all")
    return [{"id": r["transfer_id"], "peer_id": r["peer_id"], "dir": r["direction"], "name": r["filename"],
             "size": r["size_bytes"], "done": r["done_bytes"], "path": r["local_path"],
             "status": r["status"], "reason": r["reason"], "ts": r["ts"]} for r in reversed(rows)]


# =====================================================================
#  Cuộc gọi
# =====================================================================
def add_call(owner, call_id, peer_id, direction, started_at):
    _run("INSERT OR IGNORE INTO call_history(owner_id, call_id, peer_id, direction, started_at) "
         "VALUES (?, ?, ?, ?, ?)", (owner, call_id, peer_id, direction, started_at))


def update_call(owner, call_id, **fields):
    allowed = {"connected_at", "ended_at", "result"}
    for k, v in fields.items():
        if k not in allowed:
            raise ValueError(k)
        _run(f"UPDATE call_history SET {k} = ? WHERE owner_id = ? AND call_id = ?", (v, owner, call_id))


def load_calls(owner, limit=100):
    rows = _run("SELECT * FROM call_history WHERE owner_id = ? ORDER BY started_at DESC LIMIT ?",
                (owner, limit), "all")
    return [dict(r) for r in rows]
