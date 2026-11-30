"""Test GUI (không cần màn hình): chạy cửa sổ thật ở chế độ offscreen, 1 peer giả nói chuyện qua socket thật.
Chạy từ gốc repo: python src/test_gui.py [--shots THƯ_MỤC]   (--shots: lưu ảnh chụp từng trang để xem lại)"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import hashlib
import socket
import tempfile
import threading
import time
import uuid

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QMessageBox, QScrollArea

import chat
import gui_app
import gui_theme
import protocol
import state
import storage
import voice

SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None

# cổng discovery riêng: LANLink thật đang mở trên máy (cổng 9999) không lọt vào danh sách peer của test
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as _s:
    _s.bind(("", 0))
    state.UDP_PORT = _s.getsockname()[1]


class FakeIO:
    def __init__(self):
        self.running = False

    def start(self, on_capture, pull):
        self.running = True

        def run():
            while self.running:
                on_capture(b"\x10\x20" * voice.state.AUDIO_FRAME)
                pull()
                time.sleep(0.02)
        threading.Thread(target=run, daemon=True).start()

    def stop(self):
        self.running = False


voice.audio_factory = FakeIO
voice.available = lambda: True


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


qapp = QApplication(sys.argv)
if sys.platform == "win32":                     # offscreen không tự nạp font hệ thống -> chữ thành ô vuông
    from PySide6.QtGui import QFontDatabase
    for f in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf", "consola.ttf"):
        QFontDatabase.addApplicationFont(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", f))
gui_app.init_runtime()


def pump(cond, what, timeout=8):
    end = time.time() + timeout
    while time.time() < end:
        qapp.processEvents()
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError(what)


def settle(sec=0.3):
    end = time.time() + sec
    while time.time() < end:
        qapp.processEvents()
        time.sleep(0.01)


def shot(name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        settle(0.2)
        app.main_win.grab().save(os.path.join(SHOTS, f"{name}.png"))


# ================= peer giả: phát HELLO2, nghe TCP, trả ACK2/PONG2, nhận file, ghi lại CALL_* =================
class FakePeer:
    def __init__(self, name):
        self.uid, self.name = str(uuid.uuid4()), name
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen()
        self.port = self.srv.getsockname()[1]
        self.msgs, self.calls, self.files = [], [], {}
        self.chat_sock, self.lock, self.alive = None, threading.Lock(), True
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        threading.Thread(target=self._hello, daemon=True).start()
        threading.Thread(target=self._accept, daemon=True).start()

    def _hello(self):
        while self.alive:
            self.udp.sendto(protocol.encode_hello(self.uid, self.name, self.port, "online",
                                                  ["chat", "file", "monitor", "voice"]),
                            ("127.255.255.255", state.UDP_PORT))
            time.sleep(0.5)

    def _accept(self):
        while True:
            c, _ = self.srv.accept()
            threading.Thread(target=self._handle, args=(c,), daemon=True).start()

    def _handle(self, c):
        kind = protocol.read_until_bar(c)
        if kind == "HI2":
            protocol.read_hi(c, kind)
            protocol.send(c, protocol.encode_hi(self.uid, self.name))
            self.chat_sock = c
            try:
                while True:
                    f = protocol.read_chat_frame(c)
                    if f[0] == "MSG2":
                        self.msgs.append(f[2])
                        protocol.send(c, protocol.encode_ack(f[1]), self.lock)
                    elif f[0] == "PING2":
                        protocol.send(c, protocol.encode_pong(f[1]), self.lock)
                    elif f[0] == "BYE2":
                        break
                    elif f[0].startswith("CALL_"):
                        self.calls.append(f)
            except (OSError, protocol.ProtocolError):
                pass
        elif kind == "FILE2":
            sender, tid, name, size = protocol.read_file_header(c)
            protocol.send(c, protocol.encode_file_accept(tid))
            self.files[name] = protocol.recv_exact(c, size) if size else b""
            protocol.send(c, protocol.encode_file_result(tid, "ok", "ok"))
            c.close()

    def say(self, text):
        protocol.send(self.chat_sock, protocol.encode_msg(str(uuid.uuid4()), text), self.lock)

    def frame(self, data):
        protocol.send(self.chat_sock, data, self.lock)


tmp = tempfile.mkdtemp(prefix="lanlink-gui-")
storage.open_db(os.path.join(tmp, "lanlink.db"))
app = gui_app.App(qapp, tmp, port=free_port(), broadcast="127.255.255.255")
app.show_login()

# --- 1. đăng ký (DB rỗng -> mở sẵn tab Đăng ký); lỗi hiện tại chỗ, không crash ---
lw = app.login_win
assert lw.stack.currentIndex() == 1
lw.r_user.setText("ab")
lw.r_btn.click()
assert "Username" in lw.error.text() and app.main_win is None
lw.r_user.setText("huy123")
lw.r_name.setText("Huy")
lw.r_pass.setText("matkhau123")
lw.r_pass2.setText("matkhau123")
if SHOTS:
    os.makedirs(SHOTS, exist_ok=True)
    lw.grab().save(os.path.join(SHOTS, "01-login.png"))
lw.r_btn.click()
assert app.main_win is not None and app.login_win is None
mw = app.main_win
mw.show()
mw.activateWindow()
with state.lock:
    assert state.me["name"] == "Huy" and state.me["port"] == app.fixed_port

# --- 2. peer giả xuất hiện trong danh sách ---
peer = FakePeer("Hoàng")
cp = mw.chat_page
pump(lambda: cp.list.count() == 1, "peer phải hiện trong danh sách")
pump(lambda: "1 peer online" in mw.sb_left.text(), "thanh trạng thái phải đếm peer")

# --- 3. chọn peer -> tự kết nối TCP; gửi tin bằng Enter -> ACK2 -> "Đã nhận" ---
cp.list.setCurrentRow(0)
assert cp.pid == peer.uid
pump(lambda: chat.get_conn(peer.uid) is not None and peer.chat_sock is not None, "phải kết nối chat")
cp.input.insertPlainText("Xin chào Hoàng")   # QTest.keyClicks crash với chữ có dấu
QTest.keyClick(cp.input, Qt.Key_Return, Qt.ShiftModifier)               # Shift+Enter: xuống dòng, chưa gửi
cp.input.insertPlainText("dòng 2")   # QTest.keyClicks crash với chữ có dấu
assert cp.input.toPlainText() == "Xin chào Hoàng\ndòng 2" and not peer.msgs
QTest.keyClick(cp.input, Qt.Key_Return)
pump(lambda: peer.msgs == ["Xin chào Hoàng\ndòng 2"], "peer phải nhận tin")
pump(lambda: any("Đã nhận" in r.meta.text() for r in cp.rows.values()), "tin phải chuyển sang Đã nhận")
assert cp.input.toPlainText() == ""

# --- 4. tin đến hiện bên trái; đang xem thì không tăng chưa đọc ---
peer.say("Chào Huy, test <b>không</b> render HTML")
pump(lambda: len(cp.rows) == 2, "tin đến phải hiện")
with state.lock:
    assert not state.unread.get(peer.uid)

# --- 5. sang trang khác -> tin đến thành chưa đọc; quay lại -> đã đọc ---
mw.go(1)
peer.say("tin lúc không xem")
pump(lambda: state.unread.get(peer.uid) == 1, "phải đếm chưa đọc khi không xem")
mw.go(0)
pump(lambda: not state.unread.get(peer.uid), "quay lại xem phải hết chưa đọc")
assert storage.unread_counts(mw.owner) == {}

# --- 6. draft theo peer giữ khi có tin mới ---
cp.input.insertPlainText("đang gõ dở")   # QTest.keyClicks crash với chữ có dấu
peer.say("tin chen ngang")
pump(lambda: len(cp.rows) == 4, "tin chen ngang")
assert cp.input.toPlainText() == "đang gõ dở"
cp.input.clear()
shot("02-chat")

# --- 7. peer gửi ảnh -> hộp thoại -> Nhận -> file nằm trong data/downloads, có ảnh xem trước ---
from PySide6.QtCore import QBuffer, QByteArray  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402

img = QImage(800, 500, QImage.Format_RGB32)
img.fill(QColor("#3b7bf6"))
buf = QBuffer(ba := QByteArray())
buf.open(QBuffer.WriteOnly)
img.save(buf, "PNG")
blob = bytes(ba)
fs = socket.create_connection(("127.0.0.1", app.fixed_port), timeout=5)
tid = str(uuid.uuid4())
protocol.send(fs, protocol.encode_file(peer.uid, tid, "anh.png", len(blob)))
pump(lambda: tid in mw.offers, "phải hiện hộp thoại nhận file")
mw.offers[tid].answer(True)
assert protocol.read_file_reply(fs) == ("FILE_ACCEPT2", tid)
fs.sendall(blob)
assert protocol.read_file_result(fs) == (tid, "ok", "ok")
fs.close()
saved = os.path.join(tmp, "downloads", "anh.png")
pump(lambda: os.path.exists(saved) and tid in cp.cards and cp.cards[tid].t["status"] == "completed",
     "file phải được lưu và thẻ file cập nhật")
assert open(saved, "rb").read() == blob
assert tid not in mw.offers                                     # hộp thoại tự đóng
assert cp.cards[tid].thumb.pixmap().width() == 240              # ảnh xem trước thu nhỏ, giữ tỉ lệ
pump(lambda: tid in mw.transfer_page.rows, "trang truyền file phải có dòng")

# --- 8. từ chối bằng nút X của hộp thoại ---
fs = socket.create_connection(("127.0.0.1", app.fixed_port), timeout=5)
tid2 = str(uuid.uuid4())
protocol.send(fs, protocol.encode_file(peer.uid, tid2, "khong.txt", 3))
pump(lambda: tid2 in mw.offers, "hộp thoại 2")
mw.offers[tid2].close()
assert protocol.read_file_reply(fs) == ("FILE_REJECT2", tid2, "rejected")
fs.close()

# --- 9. gửi file cho peer (như kéo thả) -> completed, đúng nội dung ---
src = os.path.join(tmp, "baocao.pdf")
data = os.urandom(1_500_000)
with open(src, "wb") as f:
    f.write(data)
import gui_transfer  # noqa: E402

gui_transfer.send_files(cp, peer.uid, [src])
pump(lambda: hashlib.sha256(peer.files.get("baocao.pdf", b"")).digest() == hashlib.sha256(data).digest(),
     "peer phải nhận đủ file")
tp = mw.transfer_page
pump(lambda: any(r.t["name"] == "baocao.pdf" and r.t["status"] == "completed" for r in tp.rows.values()),
     "dòng gửi phải completed")
assert tp.m_done.value.text() == "2"
mw.go(1)
shot("03-transfer")
for _ in range(2):                                                         # vẽ lại / đổi cuộc chat: thẻ file cũ phải bị xóa
    cp.render()
QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
n_cards = len(cp.findChildren(gui_transfer.TransferRow))
assert cp.cards and n_cards == len(cp.cards), f"còn sót thẻ file cũ: {n_cards} thẻ, cần {len(cp.cards)}"

# --- 10. lỗi kiểm tra ngay: file không tồn tại -> hộp thoại cảnh báo, không crash ---
shown = []
orig_warning = QMessageBox.warning
QMessageBox.warning = lambda *a, **k: shown.append(a[2])
gui_transfer.send_files(cp, peer.uid, [os.path.join(tmp, "khong-co.bin")])
QMessageBox.warning = orig_warning
assert shown and "Không tìm thấy" in shown[0]

# --- 11. Network Monitor: có RTT thật qua PING2/PONG2 ---
mw.go(2)
mp = mw.monitor_page
pump(lambda: mp.m_rtt.value.text() not in ("N/A", ""), "monitor phải có RTT", 10)
float(mp.m_rtt.value.text())
shot("05-monitor")

# --- 12. Protocol Inspector: thấy HELLO2/HI2/MSG2/PING2; nội dung tin ẩn mặc định ---
mw.go(3)
ip = mw.inspector_page
pump(lambda: {"HELLO2", "HI2", "MSG2", "PING2", "ACK2"} <= {e["type"] for e in ip.model.all}, "inspector")
row = next(i for i, e in enumerate(ip.model.rows) if e["type"] == "MSG2")
ip.table.selectRow(row)
assert ip.d_title.text().startswith("MSG2") and "Ẩn" in ip.d_note.text()
assert "Xin chào" not in ip.d_raw.text()
ip.search.setText("hello2")
assert ip.model.rows and all(e["type"] == "HELLO2" for e in ip.model.rows)
ip.search.setText("")
ip.b_pause.setChecked(True)
n = len(ip.model.all)
peer.say("lúc tạm dừng")
settle(0.5)
assert len(ip.model.all) == n                                     # tạm dừng: bảng đứng yên...
pump(lambda: len(cp.rows) == 5, "...nhưng chat vẫn chạy")
ip.b_pause.setChecked(False)
assert len(ip.model.all) > n
shot("06-inspector")

# --- 13. cuộc gọi đến: hộp thoại -> Nhận -> active -> Kết thúc ---
mw.go(0)
cid = str(uuid.uuid4())
pudp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
pudp.bind(("127.0.0.1", 0))
peer.frame(protocol.encode_call_offer(cid, pudp.getsockname()[1], state.AUDIO_FORMAT))
pump(lambda: mw.call_dlg is not None and mw.call_dlg.isVisible() and mw.call_dlg.b_accept.isVisible(), "chuông")
assert mw.call_dlg.ring_bar.isVisible() and mw.call_dlg.ring_bar.maximum() == state.CALL_RING_TIMEOUT
assert mw.call_dlg.ring_lbl.text() in ("Tự từ chối sau 30 giây", "Tự từ chối sau 29 giây"), mw.call_dlg.ring_lbl.text()
if SHOTS:
    mw.call_dlg.grab().save(os.path.join(SHOTS, "07-call-ringing.png"))
mw.call_dlg.b_accept.click()
pump(lambda: any(f[0] == "CALL_ACCEPT2" for f in peer.calls), "peer phải nhận CALL_ACCEPT2")
my_port = next(f for f in peer.calls if f[0] == "CALL_ACCEPT2")[2]
for seq in range(40):
    pudp.sendto(protocol.encode_media(cid, seq, seq * 320, b"\x00\x30" * 320), ("127.0.0.1", my_port))
    time.sleep(0.02)
    qapp.processEvents()
pump(lambda: "nhận" in mw.call_dlg.stats.text() and mw.call_dlg.timer_lbl.text().startswith("00:"), "thống kê gọi")
if SHOTS:
    mw.call_dlg.grab().save(os.path.join(SHOTS, "07-call.png"))
assert not mw.call_dlg.ring_bar.isVisible() and not mw.call_dlg.ring_lbl.isVisible()     # đã nghe máy: hết đếm ngược
mw.call_dlg.b_end.click()
pump(lambda: any(f[0] == "CALL_END2" for f in peer.calls), "peer phải nhận CALL_END2")
pump(lambda: voice.current() is None and "kết thúc" in mw.call_dlg.state.text(), "hộp thoại báo kết thúc")
pudp.close()

# --- 13b. không ai bắt máy: đếm ngược rồi tự ngắt, cả khi nhận lẫn khi gọi ---
state.CALL_RING_TIMEOUT = 2
cid = str(uuid.uuid4())
peer.frame(protocol.encode_call_offer(cid, 40000, state.AUDIO_FORMAT))
pump(lambda: mw.call_dlg.ring_lbl.text() == "Tự từ chối sau 2 giây", "đếm ngược bắt đầu từ 2")
pump(lambda: mw.call_dlg.ring_lbl.text() == "Tự từ chối sau 1 giây", "đếm ngược phải giảm")
pump(lambda: ("CALL_REJECT2", cid, "timeout") in peer.calls, "hết giờ phải báo bên gọi", 4)
pump(lambda: voice.current() is None and mw.call_dlg.state.text() == "Cuộc gọi nhỡ", "bên nhận phải thấy cuộc gọi nhỡ")
assert not mw.call_dlg.ring_bar.isVisible()
cid = voice.call(peer.uid)
pump(lambda: mw.call_dlg.ring_lbl.isVisible() and mw.call_dlg.ring_lbl.text().startswith("Tự hủy sau"), "bên gọi đếm ngược")
pump(lambda: ("CALL_CANCEL2", cid) in peer.calls, "hết giờ phải hủy cuộc gọi", 4)
pump(lambda: voice.current() is None and mw.call_dlg.state.text() == "Không ai bắt máy", "bên gọi phải thấy không ai bắt máy")
state.CALL_RING_TIMEOUT = 30
n = len(cp.rows)
peer.say("sau cuộc gọi")                       # vẫn đang xem chat (hộp thoại gọi còn trên màn hình) -> không tính chưa đọc
pump(lambda: len(cp.rows) == n + 1, "tin sau cuộc gọi")
with state.lock:
    assert not state.unread.get(peer.uid), state.unread

# --- 14. Cài đặt: đổi tên (HELLO2 mang tên mới), theme, mật khẩu ---
mw.go(4)
sp = mw.settings_page
sp.name.setText("Huy Trương")
sp.save_name()
with state.lock:
    assert state.me["name"] == "Huy Trương"
assert storage.get_user(mw.owner)["display_name"] == "Huy Trương" and mw.me_name.text() == "Huy Trương"
sp.name.setText("a|b")
QMessageBox.warning = lambda *a, **k: shown.append(a[2])
sp.save_name()
QMessageBox.warning = orig_warning
with state.lock:
    assert state.me["name"] == "Huy Trương"
shot("04-settings")
settle()
bar = sp.findChild(QScrollArea).verticalScrollBar()
assert bar.maximum() > 0
combos = mw.findChildren(QComboBox)                                        # Cài đặt, Monitor, Inspector
assert sum(cb.count() > 1 for cb in combos) >= 3
for cb in combos:                                                          # lăn chuột không được đổi lựa chọn
    for delta in (-120, 120):
        before_i = cb.currentIndex()
        pos = QPointF(cb.rect().center())
        QApplication.sendEvent(cb, QWheelEvent(pos, QPointF(cb.mapToGlobal(pos.toPoint())), QPoint(), QPoint(0, delta),
                                               Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False))
        assert cb.currentIndex() == before_i, f"lăn chuột đổi dropdown: {cb.itemText(before_i)} -> {cb.currentText()}"
bar.setValue(0)
before_i = sp.theme.currentIndex()
QTest.wheelEvent(mw.windowHandle(), QPointF(sp.theme.mapTo(mw, sp.theme.rect().center())), QPoint(0, -120))   # qua cửa sổ như chuột thật
pump(lambda: bar.value() > 0, "lăn chuột trên dropdown phải cuộn trang Cài đặt")
assert sp.theme.currentIndex() == before_i
bar.setValue(bar.maximum())
shot("04-settings-cuoi")
bar.setValue(0)
assert len(sp.findChildren(QComboBox)) == 2                                # chỉ còn trạng thái + chủ đề (không chọn micro/loa)
sp.theme.setCurrentIndex(1)
assert gui_theme.name == "light" and storage.get_settings(mw.owner)["theme"] == "light"
for i, page in enumerate(("02-chat", "03-transfer", "05-monitor", "06-inspector", "04-settings")):
    mw.go((0, 1, 2, 3, 4)[i])
    shot(page + "-light")
sp.theme.setCurrentIndex(0)
sp.old_pw.setText("sai-mat-khau")
sp.new_pw.setText("matkhaumoi1")
sp.new_pw2.setText("matkhaumoi1")
sp.change_password()
assert "không đúng" in sp.pw_msg.text()
sp.old_pw.setText("matkhau123")
sp.change_password()
assert sp.pw_msg.text() == "Đã đổi mật khẩu"
sp.status.setCurrentIndex(1)
with state.lock:
    assert state.me["status"] == "away"

# --- 15. ngắt kết nối -> tin gửi khi peer chưa nhận vẫn được kết nối lại ---
mw.go(0)
chat.leave(peer.uid)
pump(lambda: chat.get_conn(peer.uid) is None, "ngắt")
cp.input.insertPlainText("sau khi ngắt")
QTest.keyClick(cp.input, Qt.Key_Return)
pump(lambda: "sau khi ngắt" in peer.msgs, "gửi tin phải tự kết nối lại")

# --- 16. đăng xuất -> màn hình đăng nhập, dịch vụ mạng dừng; đăng nhập lại thấy lịch sử ---
QMessageBox.question = lambda *a, **k: QMessageBox.Yes
sp.logout()
assert app.login_win is not None and app.main_win is None and app.user is None
with state.lock:
    assert state.me["user_id"] == "" and not state.chats
assert protocol.tap is None and chat._srv is None
lw = app.login_win
assert lw.stack.currentIndex() == 0 and lw.l_user.text() == "huy123"       # nhớ username
lw.l_pass.setText("matkhau123")
lw.l_btn.click()
assert app.main_win is None and "Sai" in lw.error.text()                   # mật khẩu cũ không còn đúng
lw.l_pass.setText("matkhaumoi1")
lw.l_btn.click()
mw = app.main_win
assert mw is not None
mw.show()
cp = mw.chat_page
pump(lambda: cp.list.count() == 1, "peer phải hiện lại sau đăng nhập")
cp.list.setCurrentRow(0)
assert len(cp.rows) >= 6 and len(cp.cards) >= 2, (len(cp.rows), len(cp.cards))
assert mw.settings_page.status.currentIndex() == 0                         # phiên mới: online lại
before = len(cp.rows)
for i in range(250):                                                       # lịch sử dài: tải theo trang 200 tin
    storage.add_message(mw.owner, {"id": str(uuid.uuid4()), "peer_id": peer.uid, "dir": "in", "text": f"cũ {i}",
                                   "ts": 1_000_000 + i, "status": "delivered"})
cp.render()
assert len(cp.rows) == 200
cp.load_older()
assert len(cp.rows) == 250 + before and list(cp.rows.values())[0].msg["text"] == "cũ 0"

# --- 17. peer offline -> composer bị khóa, có thông báo ---
peer.alive = False
state.PEER_TIMEOUT = 1
pump(lambda: not cp.input.isEnabled() and "offline" in cp.banner.text(), "peer offline phải khóa composer", 6)
state.PEER_TIMEOUT = 10

mw.close()                                                                 # nút X thoát hẳn, không ẩn xuống khay
assert app.quitting and chat._srv is None and not storage.is_open()

# --- 18. chạy đúng kiểu người dùng: `python gui_app.py` (file là __main__), đăng ký -> vào cửa sổ chính ---
import subprocess  # noqa: E402
LAUNCH = r"""
import os, sys, runpy
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
qapp = QApplication([])
def drive():
    try:
        w = next(x for x in QApplication.topLevelWidgets() if type(x).__name__ == "LoginWindow")
        w.show_tab(1)
        w.r_user.setText("chaythat"); w.r_name.setText("Chay That")
        w.r_pass.setText("matkhau123"); w.r_pass2.setText("matkhau123")
        w.do_register()
        ok = any(type(x).__name__ == "MainWindow" for x in QApplication.topLevelWidgets())
        print("LAUNCH_OK" if ok else "LAUNCH_FAIL " + w.error.text(), flush=True)
        w.app.quit()
    except BaseException:
        import traceback; traceback.print_exc()
        os._exit(1)
QTimer.singleShot(300, drive)
sys.argv = ["gui_app.py", "--data", sys.argv[1], "--broadcast", "127.255.255.255"]
runpy.run_path("gui_app.py", run_name="__main__")
"""
r = subprocess.run([sys.executable, "-c", LAUNCH, tempfile.mkdtemp(prefix="lanlink-launch-")],
                   cwd=os.path.dirname(os.path.abspath(__file__)), capture_output=True, text=True,
                   encoding="utf-8", errors="replace", timeout=60,
                   env=dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8",
                            LANLINK_KEY=os.urandom(32).hex()))     # gui_app bắt buộc có khóa nhóm
assert "LAUNCH_OK" in r.stdout, r.stdout + r.stderr

print("test_gui: OK" + (f" (ảnh: {SHOTS})" if SHOTS else ""))
