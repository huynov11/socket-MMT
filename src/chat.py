"""
chat.py (B) - Chat TCP giữa 2 người (CONTRACT §3, §5).

Mỗi cặp người dùng chung 1 kết nối, gửi 2 chiều:
    HI|<tên người mở>|   rồi   MSG|<len>|<bytes> ...   và   BYE|

Thread:
    acceptor   : chỉ accept(), giao ngay mỗi kết nối cho 1 worker
    worker     : đọc trường đầu: HI -> chat, FILE -> filetransfer (C), khác -> đóng
    receiver   : mỗi kết nối chat 1 thread, đọc tin và hiện / đếm unread

Hàm cho người khác dùng: start_server, open_chat, send_text, leave, close_all, get_current.
"""
import os
import socket
import threading

import discovery
import filetransfer
import protocol
import secure
import state
import ui

HEADER_TIMEOUT = 10   # kết nối mở ra mà im lặng quá lâu thì đóng, worker không phải chờ mãi

# name -> tên người đã mở kết nối đang giữ trong state.chats (dùng cho quy tắc kết nối trùng).
# Dữ liệu nội bộ của B, cũng được bảo vệ bằng state.lock.
_openers = {}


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


def _register(name, sock, opener):
    """Đưa kết nối vào state.chats. Trả về True nếu giữ kết nối này, False nếu phải đóng nó.

    Kết nối trùng (CONTRACT §5): giữ kết nối do người có tên nhỏ hơn mở.
    Cùng người mở lại (kết nối cũ đã chết mà chưa dọn) thì kết nối mới thay kết nối cũ."""
    with state.lock:
        old = state.chats.get(name)
        if old is not None and _openers[name] != opener:
            winner = min(name, state.me["name"])
            if opener != winner:
                return False
        state.chats[name] = sock
        _openers[name] = opener
    if old is not None:
        _close(old)          # receiver của kết nối cũ thấy mình không còn trong chats -> thoát im lặng
    return True


def _drop(name, sock):
    """Bỏ kết nối khỏi state nếu nó vẫn là kết nối hiện hành của name. Trả về True nếu đã bỏ."""
    with state.lock:
        mine = state.chats.get(name) is sock
        if mine:
            del state.chats[name]
            _openers.pop(name, None)
            if state.current == name:
                state.current = None
    _close(sock)
    return mine


# =====================================================================
#  Phía nhận
# =====================================================================
def start_server(port):
    """Mở cổng TCP và chạy thread acceptor. Cổng bận thì ném OSError ngay (lanchat.py bắt)."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name != "nt":
        # Linux/macOS: cho chạy lại ngay sau khi tắt. Không bật trên Windows vì ở đó
        # SO_REUSEADDR cho phép 2 chương trình cùng chiếm 1 cổng.
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("", port))
    srv.listen()
    threading.Thread(target=_accept_loop, args=(srv,), daemon=True, name="acceptor").start()


def _accept_loop(srv):
    while True:
        try:
            conn, addr = srv.accept()
        except OSError:
            continue
        threading.Thread(target=_worker, args=(conn, addr), daemon=True, name="worker").start()


def _worker(conn, addr):
    try:
        conn.settimeout(HEADER_TIMEOUT)
        conn = secure.wrap_server(conn)     # bắt tay TLS ở đây (không ở acceptor): kết nối im lặng chỉ giữ thread này
        kind = protocol.read_until_bar(conn)
        if kind == "HI":
            name = protocol.read_until_bar(conn)
            if not discovery.valid_name(name) or name == state.me["name"]:
                raise protocol.ProtocolError("tên trong HI không hợp lệ")
            conn.settimeout(None)
            if _register(name, conn, opener=name):
                _receive_loop(name, conn)
                return
        elif kind == "FILE":
            conn.settimeout(None)
            filetransfer.handle_incoming_file(conn, addr)   # C tự báo lỗi qua ui.out
    except (OSError, protocol.ProtocolError):   # OSError gồm ConnectionError và timeout
        pass
    _close(conn)


def _receive_loop(name, sock):
    """Đọc tin từ 1 người cho tới khi họ gửi BYE hoặc mất kết nối."""
    try:
        while True:
            kind, text = protocol.read_chat_frame(sock)
            if kind == "BYE":
                notice = f"[*] {name} left the chat"
                break
            _deliver(name, text)
    except (OSError, protocol.ProtocolError):
        notice = f"[!] Lost connection to {name}"
    if _drop(name, sock):    # False = mình tự /leave hoặc kết nối bị thay -> không báo
        ui.out(notice)


def _deliver(name, text):
    line = ui.clean(f"[{name}] {text}")    # tin có xuống dòng không giả được dòng '[*] ...'
    with state.lock:
        state.history.setdefault(name, []).append(line)
        if state.current == name:
            n = 0
        else:
            n = state.unread[name] = state.unread.get(name, 0) + 1
    ui.out(line if n == 0 else f"[*] New message from {name} ({n} unread)")


# =====================================================================
#  Lệnh của người dùng (A gọi từ lanchat.py)
# =====================================================================
def open_chat(key):
    """/chat <tên|số>: kết nối nếu chưa có, rồi chuyển sang chat với người đó."""
    peer = discovery.get_peer(key)
    if peer is None:
        ui.out(f"[!] Không tìm thấy '{key}'. Gõ /list để xem ai đang online.")
        return
    name = peer["name"]
    with state.lock:
        connected = name in state.chats
        me = state.me["name"]

    if not connected:
        sock = None
        try:
            sock = socket.create_connection((peer["ip"], peer["port"]), timeout=state.CONNECT_TIMEOUT)
            sock = secure.wrap_client(sock)      # bắt tay TLS trong thời hạn CONNECT_TIMEOUT
            tls = secure.tag(sock)               # lấy ngay: nếu thua kết nối trùng, sock bị đóng ở dưới
            sock.settimeout(None)
            protocol.send_hi(sock, me)
        except (OSError, protocol.ProtocolError) as e:
            if sock is not None:
                sock.close()
            ui.out(f"[!] Không kết nối được tới {name} ({peer['ip']}:{peer['port']}): {e}")
            return
        if _register(name, sock, opener=me):
            threading.Thread(target=_receive_loop, args=(name, sock), daemon=True,
                             name=f"recv-{name}").start()
        else:
            _close(sock)     # bên kia cũng vừa mở tới mình và kết nối của họ thắng
        ui.out(f"[*] Connected to {name} ({peer['ip']}:{peer['port']}){tls}")

    with state.lock:
        state.current = name
        n = state.unread.pop(name, 0)
        lines = state.history.get(name, [])[-n:] if n else []
    if n:
        ui.out(f"[*] Switched to {name} — {n} unread:\n" + "\n".join(lines))
    elif connected:
        ui.out(f"[*] Switched to {name}")


def send_text(text):
    with state.lock:
        name = state.current
        sock = state.chats.get(name) if name else None
        me = state.me["name"]
    if sock is None:
        ui.out("[!] Chưa chat với ai. Gõ /list rồi /chat <tên|số>.")
        return
    try:
        protocol.send_msg(sock, text)
    except protocol.ProtocolError as e:
        ui.out(f"[!] {e}")
        return
    except OSError:
        if _drop(name, sock):
            ui.out(f"[!] Lost connection to {name}")
        return
    line = f"[{me}] {text}"
    with state.lock:
        state.history.setdefault(name, []).append(line)
    ui.out(line)


def leave():
    """/leave: gửi BYE và đóng chat hiện tại."""
    with state.lock:
        name = state.current
        sock = state.chats.pop(name, None) if name else None
        _openers.pop(name, None)
        state.current = None
    if name is None:
        ui.out("[!] Chưa chat với ai.")
        return
    if sock is not None:
        try:
            protocol.send_bye(sock)
        except OSError:
            pass
        _close(sock)
    ui.out(f"[*] Left chat with {name}")


def close_all():
    """/quit: gửi BYE tới mọi kết nối chat rồi đóng."""
    with state.lock:
        socks = list(state.chats.values())
        state.chats.clear()
        _openers.clear()
        state.current = None
    for sock in socks:
        try:
            protocol.send_bye(sock)
        except OSError:
            pass
        _close(sock)


def get_current():
    """Người đang chat {"name", "ip", "port"} (port là cổng TCP nghe của họ), hoặc None."""
    with state.lock:
        name = state.current
        if name is None or name not in state.chats:
            return None
        p = state.peers.get(name)     # đọc thẳng theo tên: tên toàn chữ số không bị hiểu là số thứ tự
        if p is None:
            return None
        return {"name": name, "ip": p["ip"], "port": p["port"]}
