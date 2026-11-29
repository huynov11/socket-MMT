"""
lanchat.py (A) - File chạy chính: đọc tham số, bật server + discovery, chạy vòng lặp lệnh.

Chạy từ GỐC repo (CONTRACT §0):
    python src/lanchat.py --name Quan [--port 5000] [--broadcast <địa chỉ>]
Test nhiều instance trên 1 máy không có mạng: mỗi instance 1 --port khác, thêm --broadcast 127.255.255.255
Phải chạy trong PowerShell / cmd / terminal của VS Code (prompt_toolkit không chạy trong Git Bash).

Bảng lệnh -> hàm (CONTRACT §5):
    /list              discovery.list_peers()
    /chat <tên|số>     chat.open_chat(key)
    <chữ thường>       chat.send_text(text)
    /send <file>       filetransfer.send_file(path)
    /leave             chat.leave()
    /status <...>      discovery.set_status(status)
    /help              in danh sách lệnh
    /quit              chat.close_all() rồi thoát
"""
import argparse
import sys
import threading

import discovery
import secure
import state
import ui

# Phần của B và C. Khi chưa có file / chưa có hàm thì phần A (discovery + giao diện)
# vẫn chạy được, gọi tới chức năng chưa có thì báo thay vì crash.
try:
    import filetransfer
except ModuleNotFoundError as e:
    if e.name != "filetransfer":   # filetransfer.py CÓ nhưng bên trong import lỗi -> phải báo ra
        raise
    filetransfer = None
try:
    import chat
except ModuleNotFoundError as e:
    if e.name not in ("chat", "filetransfer"):   # chat.py import filetransfer mà C chưa có
        raise
    chat = None


HELP = """Lệnh:
  /list                    xem ai đang online
  /chat <tên|số>           mở chat với 1 người (số theo lần /list gần nhất)
  <chữ bất kỳ>             gửi tin cho người đang chat
  /send <file>             gửi file cho người đang chat
  /leave                   đóng chat hiện tại
  /status <online|away>    đổi trạng thái của mình
  /help                    xem lệnh
  /quit                    thoát"""
SHORT_HELP = "Lệnh: /list  /chat <tên|số>  /send <file>  /leave  /status <online|away>  /help  /quit"


def has(module, func):
    return module is not None and callable(getattr(module, func, None))


def call(module, func, *args):
    """Gọi hàm của B/C. Phần đó chưa có thì báo, không crash."""
    if not has(module, func):
        owner = "C (filetransfer.py)" if func == "send_file" else "B (chat.py)"
        ui.out(f"[!] Chưa có {func}() của {owner}, lệnh này chưa dùng được.")
        return
    getattr(module, func)(*args)


def cmd_list():
    peers = discovery.list_peers()
    if not peers:
        ui.out("  (chưa thấy ai online)")
        return
    ui.out("\n".join(f"  {i}. {p['name']:<12} ({p['ip']})  {p['status']}"
                     for i, p in enumerate(peers, 1)))


def handle(line: str) -> bool:
    """Xử lý 1 dòng người dùng nhập. Trả về False khi cần thoát."""
    if not line.startswith("/"):
        call(chat, "send_text", line)
        return True

    cmd, _, arg = line.partition(" ")
    arg = arg.strip()
    if cmd == "/list":
        cmd_list()
    elif cmd == "/chat":
        if not arg:
            ui.out("  Cú pháp: /chat <tên|số>")
        else:
            call(chat, "open_chat", arg)
    elif cmd == "/send":
        path = arg.strip('"').strip("'")         # kéo thả file vào terminal thường có dấu nháy
        if not path:
            ui.out("  Cú pháp: /send <file>")
        else:
            call(filetransfer, "send_file", path)
    elif cmd == "/leave":
        call(chat, "leave")
    elif cmd == "/status":
        if arg not in discovery.VALID_STATUS:
            ui.out("  Cú pháp: /status <online|away>")
        else:
            discovery.set_status(arg)
            ui.out(f"[*] Status: {arg}")
    elif cmd == "/help":
        ui.out(HELP)
    elif cmd == "/quit":
        return False
    else:
        ui.out(f"[!] Lệnh không hợp lệ: {cmd}")
        ui.out(SHORT_HELP)
    return True


def parse_args():
    ap = argparse.ArgumentParser(description="LAN Chat & File Sharing")
    ap.add_argument("--name", help="tên hiển thị (1-32 ký tự, không chứa |)")
    ap.add_argument("--port", type=int, default=state.DEFAULT_TCP_PORT, help="TCP port để nghe chat/file")
    ap.add_argument("--broadcast", default=discovery.DEFAULT_BROADCAST,
                    help="địa chỉ broadcast (offline/test 1 máy: 127.255.255.255)")
    ap.add_argument("--gen-key", action="store_true", help="tạo file khóa nhóm lanchat.key rồi thoát")
    ap.add_argument("--insecure", action="store_true", help="chạy KHÔNG mã hóa (chỉ để chụp Wireshark)")
    a = ap.parse_args()
    if not a.gen_key and not a.name:
        ap.error("cần --name")
    return a


NO_KEY = """[!] Không tìm thấy khóa nhóm (file lanchat.key ở thư mục gốc repo, hoặc biến môi trường LANCHAT_KEY).
    Một máy chạy:  python src/lanchat.py --gen-key
    rồi chép file lanchat.key sang thư mục gốc repo trên mọi máy trong nhóm."""


def setup_security(insecure):
    """Nạp khóa nhóm và bật TLS-PSK + ký HELLO. Thiếu khóa thì dừng, không tự chạy không mã hóa."""
    if insecure:
        ui.out("[!] Chạy KHÔNG mã hóa (--insecure): ai cùng mạng cũng đọc được tin nhắn và file.")
        return
    try:
        key = secure.load_key()
        if key is None:
            fail(NO_KEY)
        secure.enable(key)
    except (ValueError, RuntimeError) as e:
        fail(f"[!] Không bật được bảo mật: {e}")


def warn_if_alone():
    # Sai khóa hoặc lệch giờ thì gói HELLO bị bỏ im lặng -> chỉ thấy "không có ai", nên nhắc nguyên nhân.
    with state.lock:
        alone = not state.peers
    if alone:
        ui.out("[*] Chưa thấy ai online sau 15 giây: kiểm tra các máy dùng cùng file lanchat.key, "
               "giờ hệ thống và tường lửa.")


def fail(msg):
    ui.out(msg)
    sys.exit(1)


def main():
    a = parse_args()
    if a.gen_key:
        try:
            path = secure.gen_key()
        except FileExistsError:
            fail(f"[!] Đã có {secure.KEY_FILE}. Muốn tạo khóa mới thì xóa file đó trước "
                 "(cả nhóm sẽ phải chép lại khóa mới).")
        ui.out(f"[*] Đã tạo {path}. Chép file này sang thư mục gốc repo trên mọi máy trong nhóm "
               "(không đưa lên Git).")
        return
    setup_security(a.insecure)
    name = a.name.strip()
    if not discovery.valid_name(name):
        fail("[!] Tên phải dài 1-32 ký tự và không chứa | hoặc xuống dòng.")
    if not 1 <= a.port <= 65535:
        fail("[!] Port phải từ 1 đến 65535.")
    with state.lock:
        state.me.update(name=name, port=a.port, status="online")

    if has(chat, "start_server"):
        try:
            chat.start_server(a.port)
        except OSError as e:
            fail(f"[!] Không mở được TCP port {a.port} ({e}). Thử --port khác.")
        ui.out(f"[*] Listening on TCP port {a.port}")
    else:
        ui.out("[!] Chưa có chat.start_server() của B: tạm chỉ chạy discovery + giao diện.")
    discovery.start_discovery(a.broadcast)
    ui.out(f"[*] Broadcasting presence on UDP port {state.UDP_PORT}")
    hint = threading.Timer(15, warn_if_alone)
    hint.daemon = True                                    # không giữ chương trình lại khi /quit
    hint.start()
    ui.out("[*] Gõ /help để xem lệnh.")

    with ui.console():                                   # CONTRACT §5: bọc vòng lặp trong patch_stdout()
        while True:
            line = ui.read_line().strip()
            if not line:
                continue
            try:
                if not handle(line):
                    break
            except Exception as e:                       # CONTRACT §6: không exception nào được làm chết thread chính
                ui.out(f"[!] Lỗi khi chạy '{line}': {type(e).__name__}: {e}")

        if has(chat, "close_all"):
            try:
                chat.close_all()
            except Exception as e:
                ui.out(f"[!] Lỗi khi đóng kết nối: {e}")
        ui.out("[*] Tạm biệt!")


if __name__ == "__main__":
    main()
