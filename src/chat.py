"""
chat.py (Huy) - Chat TCP V2 (CONTRACT_V2 §4.1).

Mỗi cặp peer dùng chung 1 kết nối, hai chiều:
    A -> B  HI2|A_id|A_name|        B -> A  HI2|B_id|B_name|
    MSG2|mid|len|bytes   ACK2|mid|   PING2/PONG2   CALL_*2   BYE2|

Thread:
    acceptor : chỉ accept(), giao ngay cho worker (tối đa MAX_WORKERS cùng lúc)
    worker   : đọc frame đầu (hạn HEADER_TIMEOUT): HI2 -> chat, FILE2 -> filetransfer, khác -> đóng
    receiver : mỗi kết nối chat 1 thread: lưu tin + trả ACK2, trả PONG2, chuyển CALL_* cho voice

Mọi lần ghi socket chat đi qua protocol.send(sock, frame, conn.send_lock).
Hàm open_chat/send_text có thể chặn tới vài giây -> GUI gọi qua run_bg, không gọi trên thread GUI.
"""
import os
import socket
import threading
import time
import uuid

import events
import filetransfer
import protocol
import secure
import state
import storage

on_pong = None       # monitor gán: on_pong(peer_id, probe_id)
on_call = None       # voice gán:   on_call(peer_id, frame_tuple)

_srv = None
_workers = threading.BoundedSemaphore(state.MAX_WORKERS)
_preauth = {}                    # ip -> số kết nối chưa qua bắt tay TLS + frame đầu
_preauth_lock = threading.Lock()


RESEND_WINDOW = 2       # giây: kết nối mới mở trong chừng này sau khi kết nối cũ mất -> gửi lại tin chưa ACK
_last_closed = {}       # peer_id -> (born, lúc mất) của kết nối chat vừa mất; guarded bởi state.lock


class Conn:
    """1 kết nối chat đang mở. opener = user_id của bên đã mở kết nối (quy tắc kết nối trùng)."""
    __slots__ = ("sock", "send_lock", "opener", "ip", "born")

    def __init__(self, sock, opener, ip):
        self.sock, self.opener, self.ip = sock, opener, ip
        self.born = time.time()
        self.send_lock = threading.Lock()


# =====================================================================
#  Tiện ích
# =====================================================================
def _close(sock):
    """shutdown trước để thread đang recv() trên socket này thoát ra ngay (Windows cần)."""
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    sock.close()


def _me():
    with state.lock:
        return dict(state.me)


def _preauth_enter(ip) -> bool:
    """Giữ 1 suất "chưa xác thực" cho ip. False = ip này đã có quá MAX_PREAUTH_PER_IP kết nối đang chờ."""
    with _preauth_lock:
        n = _preauth.get(ip, 0)
        if n >= state.MAX_PREAUTH_PER_IP:
            return False
        _preauth[ip] = n + 1
        return True


def _preauth_leave(ip):
    with _preauth_lock:
        n = _preauth.get(ip, 0) - 1
        if n > 0:
            _preauth[ip] = n
        else:
            _preauth.pop(ip, None)


def _register(peer_id, conn):
    """Đưa kết nối vào state.chats. True = giữ, False = phải đóng kết nối này.
    Kết nối trùng: giữ kết nối do bên có user_id nhỏ hơn mở; cùng bên mở lại -> kết nối mới thay cũ."""
    with state.lock:
        old = state.chats.get(peer_id)
        if old is not None and old.opener != conn.opener:
            if conn.opener != min(peer_id, state.me["user_id"]):
                return False
        state.chats[peer_id] = conn
        born = old.born if old is not None else None
        lost = _last_closed.pop(peer_id, None)
        if born is None and lost is not None and time.time() - lost[1] < RESEND_WINDOW:
            born = lost[0]
    if old is not None:
        _close(old.sock)        # receiver cũ thấy mình không còn trong chats -> thoát im lặng
    if born is not None:
        threading.Thread(target=_resend_unacked, args=(peer_id, conn, born), daemon=True, name="resend").start()
    return True


def _resend_unacked(peer_id, conn, since):
    """Kết nối chat vừa bị thay/mất (vd. 2 bên mở cùng lúc, 1 kết nối bị đóng): tin chưa ACK tạo từ lúc kết nối cũ mở (since, trừ RESEND_WINDOW vì tin được lưu trước khi kết nối xong) có thể rơi mất -> gửi lại.
    Bên nhận lưu theo message_id nên tin đến 2 lần chỉ được lưu 1 lần (xem _on_message)."""
    try:
        for m in storage.load_messages(_me()["user_id"], peer_id):
            if m["dir"] == "out" and m["status"] in ("pending", "sent") and m["ts"] >= since - RESEND_WINDOW:
                protocol.send(conn.sock, protocol.encode_msg(m["id"], m["text"]), conn.send_lock)
    except (OSError, storage.StorageError):
        pass


def _drop(peer_id, conn, reason):
    """Bỏ kết nối nếu nó vẫn là kết nối hiện hành của peer. True nếu đã bỏ (và đã báo GUI)."""
    with state.lock:
        mine = state.chats.get(peer_id) is conn
        if mine:
            del state.chats[peer_id]
            _last_closed[peer_id] = (conn.born, time.time())
    _close(conn.sock)
    if mine:
        events.emit("connection_changed", peer_id=peer_id, state="closed", reason=reason)
    return mine


def _remember(peer_id, name, ip=None, port=None):
    """Ghi peer vào DB (cần trước khi lưu tin vì khóa ngoại). Lỗi DB chỉ báo, không làm rớt kết nối."""
    owner = _me()["user_id"]
    try:
        storage.upsert_peer(owner, peer_id, name, ip, port)
    except storage.StorageError as exc:
        events.error("storage", exc)


def get_conn(peer_id):
    with state.lock:
        return state.chats.get(peer_id)


def send_frame(peer_id, frame) -> bool:
    """Gửi 1 frame điều khiển (PING2, CALL_*) trên kết nối đang có. False nếu không có/lỗi."""
    conn = get_conn(peer_id)
    if conn is None:
        return False
    try:
        protocol.send(conn.sock, frame, conn.send_lock)
        return True
    except ConnectionError:
        _drop(peer_id, conn, "lost")
        return False


# =====================================================================
#  Phía nhận
# =====================================================================
def start_server(port):
    """Mở cổng TCP và chạy acceptor. Cổng bận -> ném OSError ngay (GUI báo)."""
    global _srv
    stop_server()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name != "nt":
        # Windows: SO_REUSEADDR cho 2 chương trình cùng chiếm 1 cổng -> không bật
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        srv.bind(("", port))
        srv.listen()
    except OSError:
        srv.close()
        raise
    _srv = srv
    threading.Thread(target=_accept_loop, args=(srv,), daemon=True, name="acceptor").start()


def stop_server():
    global _srv
    if _srv is not None:
        _srv.close()
        _srv = None


def _accept_loop(srv):
    while True:
        try:
            sock, addr = srv.accept()
        except OSError:
            if srv is not _srv:      # đã stop_server()
                return
            time.sleep(0.05)
            continue
        if not _preauth_enter(addr[0]):
            _close(sock)             # 1 IP mở quá nhiều kết nối chưa xác thực: không cho chiếm hết suất worker
            continue
        if not _workers.acquire(blocking=False):
            _preauth_leave(addr[0])
            _close(sock)             # quá tải: từ chối, không tạo thread không giới hạn
            continue
        threading.Thread(target=_worker, args=(sock, addr), daemon=True, name="worker").start()


def _worker(sock, addr):
    """Giữ 1 suất của _workers suốt đời kết nối (chat hoặc file), trả đúng 1 lần ở finally.
    Bắt tay TLS ở đây (không ở acceptor): kết nối im lặng chỉ giữ thread này, tối đa PREAUTH_TIMEOUT."""
    pre = True
    try:
        sock.settimeout(min(state.PREAUTH_TIMEOUT, state.HEADER_TIMEOUT))
        sock = secure.wrap_server(sock)
        kind = protocol.read_until_bar(sock)
        _preauth_leave(addr[0])
        pre = False
        sock.settimeout(state.HEADER_TIMEOUT)
        if kind == "HI2":
            uid, name = protocol.read_hi(sock, kind)
            me = _me()
            if uid == me["user_id"] or not me["user_id"]:
                raise protocol.ProtocolError("HI2 mang ID của chính mình")
            protocol.send(sock, protocol.encode_hi(me["user_id"], me["name"]))
            sock.settimeout(None)
            _remember(uid, name, addr[0])
            conn = Conn(sock, uid, addr[0])
            if _register(uid, conn):
                events.emit("connection_changed", peer_id=uid, state="connected", reason="incoming")
                _receive_loop(uid, conn)
                return
        elif kind == "FILE2":
            filetransfer.handle_incoming_file(sock, addr)
    except (OSError, protocol.ProtocolError):     # ssl.SSLError (bắt tay sai khóa) là lớp con của OSError
        pass
    finally:
        if pre:
            _preauth_leave(addr[0])
        _workers.release()
    _close(sock)


def _receive_loop(peer_id, conn):
    reason = "lost"
    try:
        while True:
            frame = protocol.read_chat_frame(conn.sock)
            kind = frame[0]
            if kind == "MSG2":
                _on_message(peer_id, conn, frame[1], frame[2])
            elif kind == "ACK2":
                _on_ack(peer_id, frame[1])
            elif kind == "PING2":
                protocol.send(conn.sock, protocol.encode_pong(frame[1]), conn.send_lock)
            elif kind == "PONG2":
                if on_pong:
                    on_pong(peer_id, frame[1])
            elif kind == "BYE2":
                reason = "bye"
                break
            elif on_call:                       # CALL_*2
                on_call(peer_id, frame)
    except protocol.ProtocolError as exc:
        reason = "invalid"
        events.error("chat", f"Kết nối tới peer bị đóng vì dữ liệu sai: {exc}")
    except OSError:
        pass
    _drop(peer_id, conn, reason)


def _on_message(peer_id, conn, mid, text):
    me = _me()
    msg = {"id": mid, "peer_id": peer_id, "dir": "in", "text": text, "ts": time.time(), "status": "delivered"}
    with state.lock:
        viewing = state.current == peer_id
    try:
        new = storage.add_message(me["user_id"], msg, is_read=viewing)
    except storage.StorageError as exc:
        events.error("storage", f"Không lưu được tin: {exc}")   # không ACK: bên gửi sẽ thấy chưa nhận
        return
    state.add_traffic(peer_id, rx=len(text.encode("utf-8")))
    if new:                                         # không new = tin gửi lại vì mất ACK: đã lưu và báo GUI rồi
        count = 0
        with state.lock:
            if state.current != peer_id:
                count = state.unread[peer_id] = state.unread.get(peer_id, 0) + 1
        events.emit("message_added", msg=msg)
        if count:
            events.emit("unread_changed", peer_id=peer_id, count=count)
    # ACK SAU KHI đã lưu và báo GUI: nếu kết nối vừa bị thay mà gửi ACK lỗi, tin gửi lại sẽ bị coi là trùng và GUI không bao giờ thấy
    protocol.send(conn.sock, protocol.encode_ack(mid), conn.send_lock)


def _on_ack(peer_id, mid):
    owner = _me()["user_id"]
    try:
        if storage.set_message_status(owner, mid, "delivered"):
            events.emit("message_status", msg_id=mid, peer_id=peer_id, status="delivered")
    except storage.StorageError as exc:
        events.error("storage", exc)


# =====================================================================
#  Thao tác của người dùng (GUI gọi qua run_bg)
# =====================================================================
def open_chat(peer_id) -> bool:
    """Kết nối tới peer nếu chưa có. True nếu sau đó đã có kết nối."""
    if get_conn(peer_id) is not None:
        return True
    with state.lock:
        peer = state.peers.get(peer_id)
        peer = dict(peer) if peer else None
    if peer is None:
        events.emit("connection_changed", peer_id=peer_id, state="failed", reason="offline")
        return False
    me = _me()
    events.emit("connection_changed", peer_id=peer_id, state="connecting", reason="")
    sock = None
    try:
        sock = socket.create_connection((peer["ip"], peer["port"]), timeout=state.CONNECT_TIMEOUT)
        sock = secure.wrap_client(sock)          # bắt tay TLS trong thời hạn CONNECT_TIMEOUT
        sock.settimeout(state.HEADER_TIMEOUT)
        protocol.send(sock, protocol.encode_hi(me["user_id"], me["name"]))
        uid, name = protocol.read_hi(sock)
        if uid != peer_id:
            raise protocol.ProtocolError("Máy ở địa chỉ này không phải người cần kết nối")
        sock.settimeout(None)
    except (OSError, protocol.ProtocolError) as exc:
        if sock is not None:
            _close(sock)
        events.emit("connection_changed", peer_id=peer_id, state="failed", reason=str(exc))
        return False
    _remember(peer_id, name, peer["ip"], peer["port"])
    conn = Conn(sock, me["user_id"], peer["ip"])
    if _register(peer_id, conn):
        threading.Thread(target=_receive_loop, args=(peer_id, conn), daemon=True,
                         name=f"recv-{peer_id[:8]}").start()
    else:
        _close(sock)             # bên kia cũng vừa mở tới mình và kết nối của họ thắng
    events.emit("connection_changed", peer_id=peer_id, state="connected", reason="outgoing")
    return get_conn(peer_id) is not None


def send_text(peer_id, text, mid=None) -> dict:
    """Lưu tin (pending) -> gửi (sent) -> ACK2 tới thì receiver đánh delivered.
    mid khác None = gửi lại tin cũ cùng ID (bên nhận tự bỏ trùng). Trả về dict tin."""
    if len(text.encode("utf-8")) > state.MAX_MSG:
        raise ValueError(f"Tin nhắn dài quá {state.MAX_MSG} byte")
    if not text:
        raise ValueError("Tin nhắn rỗng")
    owner = _me()["user_id"]
    if mid is None:
        msg = {"id": str(uuid.uuid4()), "peer_id": peer_id, "dir": "out", "text": text,
               "ts": time.time(), "status": "pending"}
        with state.lock:
            peer = state.peers.get(peer_id)
            name = peer["name"] if peer else None
        if name:
            _remember(peer_id, name, peer["ip"], peer["port"])
        storage.add_message(owner, msg)
        events.emit("message_added", msg=msg)
    else:
        msg = storage.get_message(owner, mid)
        if msg is None or msg["dir"] != "out":
            raise ValueError("Không tìm thấy tin để gửi lại")

    status = "failed"
    for _ in range(2):          # lần 2: kết nối vừa bị bên kia đóng (2 bên mở cùng lúc) -> dùng kết nối thắng hoặc mở lại
        if not open_chat(peer_id):
            break
        conn = get_conn(peer_id)
        try:
            protocol.send(conn.sock, protocol.encode_msg(msg["id"], msg["text"]), conn.send_lock)
            state.add_traffic(peer_id, tx=len(msg["text"].encode("utf-8")))
            status = "sent"
            break
        except (OSError, AttributeError):
            if conn is not None:
                _drop(peer_id, conn, "lost")
    if storage.set_message_status(owner, msg["id"], status) or status == "failed":
        msg = storage.get_message(owner, msg["id"])
        events.emit("message_status", msg_id=msg["id"], peer_id=peer_id, status=msg["status"])
    return msg


def leave(peer_id):
    """Đóng kết nối chat (lịch sử vẫn giữ)."""
    with state.lock:
        conn = state.chats.pop(peer_id, None)
    if conn is None:
        return
    try:
        protocol.send(conn.sock, protocol.encode_bye(), conn.send_lock)
    except ConnectionError:
        pass
    _close(conn.sock)
    events.emit("connection_changed", peer_id=peer_id, state="closed", reason="leave")


def close_all():
    """Gửi BYE2 tới mọi kết nối rồi đóng (thoát / đăng xuất)."""
    with state.lock:
        conns = list(state.chats.items())
        state.chats.clear()
    for peer_id, conn in conns:
        try:
            conn.sock.settimeout(1)          # không chờ mãi peer đã treo
            protocol.send(conn.sock, protocol.encode_bye(), conn.send_lock)
        except (ConnectionError, OSError):
            pass
        _close(conn.sock)


def stop():
    stop_server()
    close_all()


def set_current(peer_id):
    """GUI báo cuộc trò chuyện đang được xem (None = không xem ai, ví dụ cửa sổ bị thu nhỏ)."""
    with state.lock:
        state.current = peer_id
        had = state.unread.pop(peer_id, 0) if peer_id else 0
    if peer_id:
        try:
            storage.mark_read(_me()["user_id"], peer_id)
        except storage.StorageError as exc:
            events.error("storage", exc)
        if had:
            events.emit("unread_changed", peer_id=peer_id, count=0)


def load_unread(owner):
    """Nạp số chưa đọc từ DB khi đăng nhập."""
    counts = storage.unread_counts(owner)
    with state.lock:
        state.unread.clear()
        state.unread.update(counts)
    return counts


def history(peer_id, limit=200, before_ts=None):
    return storage.load_messages(_me()["user_id"], peer_id, limit, before_ts)
