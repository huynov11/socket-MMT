"""
gui_main.py - Cửa sổ chính Hybrid Zalo + Telegram (4 cột):
1. Navigation Rail (68px kiểu Zalo PC, có nút đổi Sáng/Tối tức thì)
2. Sidebar danh sách bạn bè (300px, tab gạch chân, banner bảo mật 15s)
3. Khung chat kiểu Telegram (nền họa tiết chìm ChatCanvas, bong bóng mượt, thanh soạn tin nổi)
4. Panel thông tin hội thoại bên phải (276px, bật/tắt): Avatar, IP/Port, TLS 1.3, file đã chia sẻ.
"""
import os

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QFontMetrics, QIcon
from PySide6.QtWidgets import (QApplication, QButtonGroup, QDialog, QFrame, QHBoxLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
                               QScrollArea, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

import chat
import discovery
import filetransfer
import gui_app
import gui_call
import gui_inspector
import gui_monitor
import gui_settings
import gui_theme
import gui_transfer
import secure
import state
import storage
import voice
from gui_widgets import (Avatar, ChatCanvas, button, card, fmt_day, fmt_time, label, logo_pixmap, plain_label,
                         repolish, vector_icon)

PRESENCE = {"online": ("success", "Online"), "away": ("warning", "Vắng mặt"), None: ("offline", "Offline")}
MSG_STATUS = {"pending": "Đang gửi…", "sent": "Đã gửi", "delivered": "Đã nhận", "failed": "Chưa gửi được"}


def presence(peer_id):
    """(token màu, chữ, peer dict|None) theo discovery của phiên hiện tại (không lấy từ DB)."""
    p = discovery.get_peer(peer_id)
    token, text = PRESENCE[p["status"] if p and p["status"] in ("online", "away") else None]
    return token, text, p


# =====================================================================
#  Trang chat (Sidebar + Khung chat Telegram + Info Drawer bên phải)
# =====================================================================
class Composer(QPlainTextEdit):
    """Enter = gửi, Shift+Enter = xuống dòng."""

    def __init__(self, on_send):
        super().__init__()
        self.on_send = on_send
        self.setPlaceholderText("Nhập tin nhắn…")
        self.setMaximumHeight(104)
        self.setFixedHeight(36)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.textChanged.connect(self._grow)

    def _grow(self):
        lines = max(1, min(4, int(self.document().size().height())))
        self.setFixedHeight(18 + 18 * lines)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not (e.modifiers() & Qt.ShiftModifier):
            self.on_send()
            return
        super().keyPressEvent(e)


class MessageRow(QWidget):
    def __init__(self, msg, on_resend):
        super().__init__()
        self.msg, self.on_resend = msg, on_resend
        out = msg["dir"] == "out"
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 0, 2)
        v.setSpacing(2)
        bubble = QFrame()
        bubble.setObjectName("bubbleOut" if out else "bubbleIn")
        bl = QVBoxLayout(bubble)
        bl.setContentsMargins(14, 9, 14, 9)
        text = plain_label(msg["text"], wrap=True)       # bảo mật: văn bản thuần, không HTML/Markdown
        text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        text.setStyleSheet("font-size: 10.5pt;")
        bl.addWidget(text)
        f = text.font()
        f.setPointSizeF(10.5)
        longest = max(QFontMetrics(f).horizontalAdvance(line) for line in msg["text"].split("\n"))
        text.setMinimumWidth(min(longest + 10, 480))
        bubble.setMaximumWidth(520)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        if out:
            row.addStretch()
        row.addWidget(bubble)
        if not out:
            row.addStretch()
        v.addLayout(row)
        meta = QHBoxLayout()
        meta.setContentsMargins(8, 0, 8, 0)
        self.meta = label("", "small")
        self.resend = button("Gửi lại", "link")
        self.resend.clicked.connect(lambda: self.on_resend(self.msg))
        if out:
            meta.addStretch()
        meta.addWidget(self.meta)
        meta.addWidget(self.resend)
        if not out:
            meta.addStretch()
        v.addLayout(meta)
        self.set_status(msg["status"])

    def set_status(self, status):
        self.msg["status"] = status
        t = fmt_time(self.msg["ts"])
        if self.msg["dir"] == "out":
            self.meta.setText(f"{t} • {MSG_STATUS.get(status, status)}")
            self.meta.setProperty("role", "error" if status == "failed" else "small")
            repolish(self.meta)
        else:
            self.meta.setText(t)
        self.resend.setVisible(self.msg["dir"] == "out" and status == "failed")


class PeerItem(QWidget):
    def __init__(self, info):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 9, 10, 9)
        h.setSpacing(11)
        self.avatar = Avatar(info["name"], info["peer_id"], 44, dot=info["dot"])
        h.addWidget(self.avatar)
        col = QVBoxLayout()
        col.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(4)
        name = plain_label(info["name"])                 # bảo mật: văn bản thuần
        name.setStyleSheet("font-weight: 700; font-size: 10.5pt;")
        top.addWidget(name, 1)
        if info.get("last_ts"):
            top.addWidget(label(fmt_time(info["last_ts"]), "small"))
        col.addLayout(top)
        bot = QHBoxLayout()
        bot.setSpacing(6)
        prev = plain_label("", "muted")                  # bảo mật: văn bản thuần
        preview = (info.get("last_text") or info.get("sub") or "").replace("\n", " ")
        prev.setText(prev.fontMetrics().elidedText(preview, Qt.ElideRight, 170))
        bot.addWidget(prev, 1)
        if info["unread"]:
            badge = label(str(min(info["unread"], 99)))
            badge.setAlignment(Qt.AlignCenter)
            badge.setFixedSize(22, 22)
            badge.setStyleSheet(
                f"background: {gui_theme.C['primary']}; color: white; border-radius: 11px; "
                "font-weight: 700; font-size: 8.5pt;"
            )
            bot.addWidget(badge)
        col.addLayout(bot)
        h.addLayout(col, 1)


class PeerInfoDrawer(QWidget):
    """Panel thông tin hội thoại bên phải khung chat kiểu Zalo / Telegram."""

    def __init__(self, chat_page):
        super().__init__()
        self.chat_page = chat_page
        self.setObjectName("infoDrawer")
        self.setFixedWidth(276)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 16, 16, 14)
        v.setSpacing(12)

        top = QHBoxLayout()
        top.addWidget(label("Thông tin hội thoại", "h3"))
        top.addStretch()
        b_close = button("×", "ghost", tip="Đóng bảng thông tin")
        b_close.setFixedSize(26, 26)
        b_close.clicked.connect(lambda: chat_page.toggle_info(False))
        top.addWidget(b_close)
        v.addLayout(top)

        self.avatar = Avatar(size=72)
        v.addWidget(self.avatar, 0, Qt.AlignHCenter)
        self.name = plain_label("", "h2")
        self.name.setAlignment(Qt.AlignCenter)
        v.addWidget(self.name)
        self.status = label("", "small")
        self.status.setAlignment(Qt.AlignCenter)
        v.addWidget(self.status)

        act = QHBoxLayout()
        act.setSpacing(8)
        self.b_call = button("Gọi thoại")
        self.b_file = button("Gửi file")
        self.b_call.clicked.connect(chat_page.call)
        self.b_file.clicked.connect(chat_page.pick_files)
        act.addWidget(self.b_call, 1)
        act.addWidget(self.b_file, 1)
        v.addLayout(act)

        # Thẻ kết nối & bảo mật
        c = card()
        cv = QVBoxLayout(c)
        cv.setContentsMargins(12, 10, 12, 10)
        cv.setSpacing(6)
        cv.addWidget(label("Kết nối & Bảo mật", "h3"))
        self.addr = plain_label("—", "small")
        self.conn_lbl = label("—", "small")
        self.sec_lbl = label("")
        self.sec_lbl.setObjectName("secPill")
        cv.addWidget(self.addr)
        cv.addWidget(self.conn_lbl)
        cv.addWidget(self.sec_lbl, 0, Qt.AlignLeft)
        v.addWidget(c)

        # Danh sách file đã chia sẻ gần đây
        v.addWidget(label("File đã chia sẻ gần đây", "h3"))
        self.files_box = QVBoxLayout()
        self.files_box.setSpacing(6)
        v.addLayout(self.files_box)
        self.no_files = label("Chưa có file nào trong cuộc trò chuyện này.", "small", wrap=True)
        v.addWidget(self.no_files)
        v.addStretch()

    def update_peer(self, pid, owner):
        if not pid:
            return
        token, text, p = presence(pid)
        name = p["name"] if p else gui_transfer.peer_name(pid, owner)
        self.avatar.set(name, pid, dot=token)
        self.name.setText(name)
        self.status.setText(f"● {text}")
        self.addr.setText(f"Địa chỉ: {p['ip']}:{p['port']}" if p else "Địa chỉ: Offline")
        connected = chat.get_conn(pid) is not None
        self.conn_lbl.setText("TCP: Đã kết nối trực tiếp" if connected else "TCP: Chưa mở kết nối")
        sec_on = secure.enabled()
        self.sec_lbl.setText("Mã hóa TLS 1.3" if sec_on else "Không mã hóa (--insecure)")
        self.sec_lbl.setProperty("insecure", not sec_on)
        repolish(self.sec_lbl)
        online = p is not None
        self.b_file.setEnabled(online)
        self.b_call.setEnabled(online and "voice" in p.get("caps", []) and voice.current() is None)

        # Cập nhật danh sách file gần đây
        while self.files_box.count():
            it = self.files_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        try:
            items = storage.load_transfers(owner, peer_id=pid)[:6]
        except storage.StorageError:
            items = []
        self.no_files.setVisible(not items)
        for t in items:
            row = QFrame()
            row.setProperty("card", True)
            rh = QHBoxLayout(row)
            rh.setContentsMargins(10, 7, 10, 7)
            rh.setSpacing(8)
            col = QVBoxLayout()
            col.setSpacing(1)
            fn = plain_label(t["name"])
            fn.setStyleSheet("font-weight: 600; font-size: 9pt;")
            fn.setText(fn.fontMetrics().elidedText(t["name"], Qt.ElideRight, 160))
            sub = label(f"{'Nhận' if t['dir'] == 'in' else 'Gửi'} • {filetransfer.human_size(t['size'])}", "small")
            col.addWidget(fn)
            col.addWidget(sub)
            rh.addLayout(col, 1)
            if t["status"] == "completed" and t.get("path") and os.path.exists(t["path"]):
                b_open = button("Mở", "link")
                b_open.clicked.connect(lambda _=False, path=t["path"]: gui_transfer.open_folder(path))
                rh.addWidget(b_open)
            self.files_box.addWidget(row)


class ChatPage(QWidget):
    PAGE = 200

    def __init__(self, main):
        super().__init__()
        self.main = main
        self.pid = None
        self.only_online = False
        self.info_open = True
        self.rows, self.cards, self.drafts = {}, {}, {}
        self.limit, self.last_day = self.PAGE, None
        self.setObjectName("page")
        self.setAcceptDrops(True)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Cột 2: Sidebar danh sách bạn bè ----
        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(300)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 14, 0, 10)
        sv.setSpacing(8)

        head_wrap = QVBoxLayout()
        head_wrap.setContentsMargins(14, 0, 14, 0)
        head_wrap.setSpacing(10)
        sh = QHBoxLayout()
        sh.addWidget(label("Tin nhắn", "h2"))
        sh.addStretch()
        self.pill = label("")
        self.pill.setObjectName("pill")
        sh.addWidget(self.pill)
        head_wrap.addLayout(sh)

        self.search = QLineEdit()
        self.search.setObjectName("searchBox")
        self.search.setPlaceholderText("Tìm tên, IP hoặc tin nhắn…")
        self.search.setClearButtonEnabled(True)
        head_wrap.addWidget(self.search)
        sv.addLayout(head_wrap)

        # Tab gạch chân kiểu Zalo / Telegram
        trow = QHBoxLayout()
        trow.setContentsMargins(14, 0, 14, 0)
        trow.setSpacing(8)
        fg = QButtonGroup(self)
        self.f_all = button("Tất cả", "utab")
        self.f_online = button("Online (0)", "utab")
        for i, b in enumerate((self.f_all, self.f_online)):
            b.setCheckable(True)
            b.setChecked(i == 0)
            fg.addButton(b, i)
            trow.addWidget(b)
        trow.addStretch()
        sv.addLayout(trow)
        fg.idClicked.connect(self._on_filter)

        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background: rgba(148,163,184,0.22); border: none;")
        sv.addWidget(line)

        # Banner cảnh báo cố định sau 15s (bảo mật)
        self.alone_banner = QFrame()
        self.alone_banner.setObjectName("aloneBanner")
        ab = QVBoxLayout(self.alone_banner)
        ab.setContentsMargins(12, 9, 10, 9)
        ab.setSpacing(4)
        ab_top = QHBoxLayout()
        ab_t = label("Chưa thấy ai online", "warn")
        ab_t.setStyleSheet("font-weight: 700; font-size: 9.5pt;")
        ab_close = button("×", "ghost", tip="Ẩn thông báo")
        ab_close.setFixedSize(22, 22)
        ab_close.clicked.connect(self.alone_banner.hide)
        ab_top.addWidget(ab_t, 1)
        ab_top.addWidget(ab_close)
        ab.addLayout(ab_top)
        self.alone_text = plain_label("", "small", wrap=True)
        ab.addWidget(self.alone_text)
        self.alone_banner.hide()
        ab_wrap = QVBoxLayout()
        ab_wrap.setContentsMargins(12, 4, 12, 0)
        ab_wrap.addWidget(self.alone_banner)
        sv.addLayout(ab_wrap)

        self.list = QListWidget()
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        sv.addWidget(self.list, 1)

        self.list_empty = label("Chưa thấy ai trong LAN.\nMở LANLink trên máy khác cùng mạng\n"
                                "(hoặc cửa sổ thứ 2 với --data khác).", "muted", wrap=True)
        self.list_empty.setAlignment(Qt.AlignCenter)
        self.list_empty.setContentsMargins(18, 24, 18, 24)
        sv.addWidget(self.list_empty)
        root.addWidget(side)

        # ---- Cột 3: Khung chat nền Telegram Wallpaper ----
        self.right = QStackedWidget()

        empty = ChatCanvas()
        ev = QVBoxLayout(empty)
        ev.addStretch()
        ep = QFrame()
        ep.setObjectName("emptyPill")
        ep.setFixedWidth(340)
        epv = QVBoxLayout(ep)
        epv.setContentsMargins(24, 22, 24, 22)
        epv.setSpacing(6)
        e_logo = label()
        e_logo.setPixmap(logo_pixmap(52))
        e_logo.setAlignment(Qt.AlignCenter)
        epv.addWidget(e_logo)
        e1 = label("Chọn một cuộc trò chuyện", "h2")
        e1.setAlignment(Qt.AlignCenter)
        epv.addWidget(e1)
        e2 = label("Tin nhắn, file và cuộc gọi thoại truyền trực tiếp P2P trong mạng LAN.", "muted", wrap=True)
        e2.setAlignment(Qt.AlignCenter)
        epv.addWidget(e2)
        ev.addWidget(ep, 0, Qt.AlignHCenter)
        ev.addStretch()
        self.right.addWidget(empty)

        conv = ChatCanvas()
        cv = QVBoxLayout(conv)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)

        head = QWidget()
        head.setObjectName("chatHeader")
        hh = QHBoxLayout(head)
        hh.setContentsMargins(16, 10, 14, 10)
        hh.setSpacing(10)
        self.h_avatar = Avatar(size=42)
        hh.addWidget(self.h_avatar)
        hc = QVBoxLayout()
        hc.setSpacing(1)
        self.h_name = plain_label("", "h2")
        self.h_sub = plain_label("", "small")
        hc.addWidget(self.h_name)
        hc.addWidget(self.h_sub)
        hh.addLayout(hc, 1)
        self.h_sec = label("")
        self.h_sec.setObjectName("secPill")
        hh.addWidget(self.h_sec)
        self.b_call = button("", "iconRound", tip="Gọi thoại")
        self.b_call.setFixedSize(36, 36)
        self.b_info = button("", "iconRound", tip="Bật/tắt thông tin hội thoại")
        self.b_info.setCheckable(True)
        self.b_info.setChecked(True)
        self.b_info.setFixedSize(36, 36)
        self.b_leave = button("Ngắt", "ghost", tip="Đóng kết nối chat TCP (lịch sử vẫn giữ)")
        hh.addWidget(self.b_call)
        hh.addWidget(self.b_info)
        hh.addWidget(self.b_leave)
        cv.addWidget(head)

        self.banner = plain_label("", wrap=True)
        self.banner.setObjectName("banner")
        self.banner.hide()
        cv.addWidget(self.banner)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.inner = QWidget()
        self.inner.setStyleSheet("background: transparent;")
        self.msgs = QVBoxLayout(self.inner)
        self.msgs.setContentsMargins(22, 14, 22, 10)
        self.msgs.setSpacing(6)
        self.scroll.setWidget(self.inner)
        cv.addWidget(self.scroll, 1)

        self.jump = button("↓ Có tin mới", "primary")
        self.jump.hide()
        self.jump.clicked.connect(self.scroll_bottom)
        cv.addWidget(self.jump, 0, Qt.AlignHCenter)

        # Floating Composer Pill kiểu Telegram
        comp_wrap = QHBoxLayout()
        comp_wrap.setContentsMargins(16, 6, 16, 14)
        pill = QFrame()
        pill.setObjectName("composerPill")
        ch = QHBoxLayout(pill)
        ch.setContentsMargins(8, 5, 8, 5)
        ch.setSpacing(6)
        self.b_file = button("", "iconRound", tip="Gửi file (hoặc kéo thả file vào khung chat)")
        self.b_file.setFixedSize(36, 36)
        self.input = Composer(self.send)
        self.b_send = button("", "sendRound", tip="Gửi tin nhắn (Enter)")
        self.b_send.setFixedSize(36, 36)
        ch.addWidget(self.b_file, 0, Qt.AlignBottom)
        ch.addWidget(self.input, 1)
        ch.addWidget(self.b_send, 0, Qt.AlignBottom)
        comp_wrap.addWidget(pill)
        cv.addLayout(comp_wrap)

        # Cột 4: Panel thông tin hội thoại bên phải
        self.info_drawer = PeerInfoDrawer(self)
        conv_wrap = QWidget()
        cw = QHBoxLayout(conv_wrap)
        cw.setContentsMargins(0, 0, 0, 0)
        cw.setSpacing(0)
        cw.addWidget(conv, 1)
        cw.addWidget(self.info_drawer)
        self.right.addWidget(conv_wrap)
        root.addWidget(self.right, 1)

        self.refresh_timer = QTimer(self, singleShot=True, interval=150)
        self.refresh_timer.timeout.connect(self.refresh_list)
        self.search.textChanged.connect(lambda: self.refresh_timer.start())
        self.list.currentItemChanged.connect(self._on_select)
        self.b_send.clicked.connect(self.send)
        self.b_file.clicked.connect(self.pick_files)
        self.b_call.clicked.connect(self.call)
        self.b_info.toggled.connect(self.toggle_info)
        self.b_leave.clicked.connect(lambda: self.pid and gui_app.run_bg(chat.leave, self.pid))
        self.scroll.verticalScrollBar().valueChanged.connect(self._on_scroll)
        self.scroll.verticalScrollBar().rangeChanged.connect(self._on_range)
        self._stick, self._restore = True, None
        self.refresh_icons()
        self.refresh_list()

    def toggle_info(self, on):
        self.info_open = on
        self.b_info.blockSignals(True)
        self.b_info.setChecked(on)
        self.b_info.blockSignals(False)
        self.info_drawer.setVisible(on)
        if on and self.pid:
            self.info_drawer.update_peer(self.pid, self.main.owner)

    def refresh_icons(self):
        c = gui_theme.C
        self.b_call.setIcon(vector_icon("phone", c["text"], 17))
        self.b_info.setIcon(vector_icon("info", c["text"], 17))
        self.b_file.setIcon(vector_icon("paperclip", c["muted"], 18))
        self.b_send.setIcon(vector_icon("send", "#ffffff", 16))

    def _on_filter(self, idx):
        self.only_online = idx == 1
        self.refresh_list()

    def show_alone_warning(self, text):
        self.alone_text.setText(text)
        self.alone_banner.show()

    # ---------- danh sách ----------
    def conversations(self):
        owner = self.main.owner
        convs = {}
        try:
            for r in storage.known_peers(owner):
                convs[r["peer_id"]] = {"peer_id": r["peer_id"], "name": r["display_name"], "last_text": r["last_text"],
                                       "last_ts": r["last_ts"] or 0, "sub": r["last_ip"] or ""}
        except storage.StorageError:
            pass
        for p in discovery.list_peers():
            c = convs.setdefault(p["user_id"], {"peer_id": p["user_id"], "last_text": None, "last_ts": 0})
            c["name"], c["sub"] = p["name"], f"{p['ip']}:{p['port']}"
        with state.lock:
            unread = dict(state.unread)
        for pid, c in convs.items():
            c["dot"], c["presence"], _ = presence(pid)
            c["unread"] = unread.get(pid, 0)
        return convs

    def refresh_list(self):
        convs = self.conversations()
        online_n = sum(1 for c in convs.values() if c["dot"] != "offline")
        self.f_online.setText(f"Online ({online_n})")
        if online_n > 0:
            self.alone_banner.hide()
        if self.only_online:
            convs = {k: c for k, c in convs.items() if c["dot"] != "offline"}
        q = self.search.text().strip()
        if q:
            try:
                hits = storage.search_peers(self.main.owner, q)
            except storage.StorageError:
                hits = set()
            convs = {k: c for k, c in convs.items()
                     if k in hits or q.casefold() in c["name"].casefold() or q.casefold() in c["sub"].casefold()}
        order = sorted(convs.values(), key=lambda c: (c["dot"] == "offline", -c["last_ts"], c["name"].casefold()))
        self.list.blockSignals(True)
        self.list.clear()
        for c in order:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, c["peer_id"])
            w = PeerItem(c)
            it.setSizeHint(w.sizeHint())
            self.list.addItem(it)
            self.list.setItemWidget(it, w)
            if c["peer_id"] == self.pid:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)
        self.list_empty.setVisible(not order and not q)
        if self.pid:
            self.update_header()

    def _on_select(self, item, _prev=None):
        if item is not None:
            self.open_peer(item.data(Qt.UserRole))

    # ---------- mở 1 cuộc trò chuyện ----------
    def open_peer(self, pid):
        if self.pid == pid:
            return
        if self.pid:
            self.drafts[self.pid] = self.input.toPlainText()
        self.pid, self.limit = pid, self.PAGE
        self.right.setCurrentIndex(1)
        self.input.setPlainText(self.drafts.get(pid, ""))
        self.banner.hide()
        self.render()
        self.update_header()
        self.main.update_current()
        self.input.setFocus()
        if discovery.get_peer(pid) and not chat.get_conn(pid):
            gui_app.run_bg(chat.open_chat, pid)

    def update_header(self):
        pid = self.pid
        token, text, p = presence(pid)
        name = p["name"] if p else self._known_name(pid)
        self.h_name.setText(name)
        self.h_avatar.set(name, pid, dot=token)
        connected = chat.get_conn(pid) is not None
        where = f"{p['ip']}:{p['port']}" if p else "không có trong LAN"
        self.h_sub.setText(f"{where} • {text}" + (" • đã kết nối TCP" if connected else ""))

        sec_on = secure.enabled()
        self.h_sec.setText("TLS 1.3" if sec_on else "Không mã hóa")
        self.h_sec.setProperty("insecure", not sec_on)
        repolish(self.h_sec)

        online = p is not None
        for w in (self.input, self.b_send, self.b_file):
            w.setEnabled(online)
        self.b_call.setEnabled(online and "voice" in p.get("caps", []) and voice.current() is None)
        self.b_call.setToolTip("Gọi thoại qua UDP (báo hiệu trên kết nối chat)"
                               if online and "voice" in p.get("caps", [])
                               else "Người này không bật gọi thoại (không có micro/loa)")
        self.b_leave.setEnabled(connected)
        if not online:
            self.show_banner(f"{name} đang offline. Bạn vẫn xem được lịch sử nhưng chưa gửi được tin/file.")
        elif self.banner.text().endswith("chưa gửi được tin/file."):
            self.banner.hide()
        if self.info_open:
            self.info_drawer.update_peer(pid, self.main.owner)

    def _known_name(self, pid):
        return gui_transfer.peer_name(pid, self.main.owner)

    def show_banner(self, text):
        self.banner.setText(text)
        self.banner.show()

    def render(self):
        while self.msgs.count():
            it = self.msgs.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.rows, self.cards, self.last_day = {}, {}, None
        msgs = chat.history(self.pid, self.limit)
        more = len(msgs) == self.limit
        try:
            transfers = storage.load_transfers(self.main.owner, peer_id=self.pid)
        except storage.StorageError:
            transfers = []
        if more and msgs:
            transfers = [t for t in transfers if t["ts"] >= msgs[0]["ts"]]
        self.msgs.addStretch()
        if more:
            older = button("Tải tin cũ hơn", "link")
            older.clicked.connect(self.load_older)
            self.msgs.addWidget(older, 0, Qt.AlignHCenter)
        items = [("m", m["ts"], m) for m in msgs] + [("f", t["ts"], t) for t in transfers]
        for kind, _, obj in sorted(items, key=lambda x: x[1]):
            (self._add_msg if kind == "m" else self._add_card)(obj)
        self.jump.hide()
        if self._restore is None:
            self._stick = True
            QTimer.singleShot(0, self.scroll_bottom)

    def load_older(self):
        bar = self.scroll.verticalScrollBar()
        self._restore = bar.maximum() - bar.value()
        self._stick = False
        self.limit += self.PAGE
        self.render()

    def _day(self, ts):
        day = fmt_day(ts)
        if day != self.last_day:
            self.last_day = day
            sep = label(f"{day} • {fmt_time(ts)}")
            sep.setObjectName("dayPill")
            sep.setAlignment(Qt.AlignCenter)
            self.msgs.addWidget(sep, 0, Qt.AlignHCenter)

    def _add_msg(self, msg):
        self._day(msg["ts"])
        row = MessageRow(dict(msg), self.resend)
        self.rows[msg["id"]] = row
        self.msgs.addWidget(row)

    def _add_card(self, t):
        self._day(t["ts"])
        with state.lock:
            live = state.transfers.get(t["id"])
            if live is not None:
                t = dict(t, done=live["done"], status=live["status"], speed=live["speed"], path=live["path"])
        c = gui_transfer.TransferRow(t, preview=True)
        c.setMaximumWidth(500)
        self.cards[t["id"]] = c
        wrap = QHBoxLayout()
        if t["dir"] == "out":
            wrap.addStretch()
        wrap.addWidget(c, 1)
        if t["dir"] == "in":
            wrap.addStretch()
        self.msgs.addLayout(wrap)

    # ---------- cuộn ----------
    def _on_scroll(self, value):
        bar = self.scroll.verticalScrollBar()
        self._stick = bar.maximum() - value < 40
        if self._stick:
            self.jump.hide()

    def _on_range(self, _min, _max):
        if self._restore is not None:
            self.scroll.verticalScrollBar().setValue(_max - self._restore)
            self._restore = None
        elif self._stick:
            self.scroll.verticalScrollBar().setValue(_max)

    def scroll_bottom(self):
        self._stick = True
        self.jump.hide()
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _appended(self, mine):
        if mine:
            self._stick = True
        elif not self._stick:
            self.jump.show()

    # ---------- thao tác ----------
    def send(self):
        text = self.input.toPlainText().strip("\n")
        if not self.pid or not text.strip():
            return
        if len(text.encode("utf-8")) > state.MAX_MSG:
            QMessageBox.warning(self, "Tin quá dài", f"Tin nhắn tối đa {state.MAX_MSG} byte.")
            return
        self.input.clear()
        self.drafts.pop(self.pid, None)
        gui_app.run_bg(chat.send_text, self.pid, text)

    def resend(self, msg):
        if not discovery.get_peer(msg["peer_id"]):
            self.show_banner("Người này đang offline, chưa gửi lại được.")
            return
        self.rows[msg["id"]].set_status("pending")
        gui_app.run_bg(chat.send_text, msg["peer_id"], msg["text"], msg["id"])

    def pick_files(self):
        if self.pid:
            self.main.transfer_page.pick_and_send(self.pid)

    def call(self):
        if self.pid:
            self.b_call.setEnabled(False)
            gui_app.run_bg(voice.call, self.pid)

    def dragEnterEvent(self, e):
        if self.pid and discovery.get_peer(self.pid) and e.mimeData().hasUrls() \
                and all(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls()]
        gui_transfer.send_files(self, self.pid, paths)

    # ---------- sự kiện ----------
    def on_event(self, kind, data):
        if kind in ("peer_online", "peer_offline", "peer_updated", "unread_changed", "message_added"):
            self.refresh_timer.start()
        if kind == "message_added":
            m = data["msg"]
            if m["peer_id"] == self.pid and m["id"] not in self.rows:
                self._add_msg(m)
                self._appended(m["dir"] == "out")
        elif kind == "message_status":
            row = self.rows.get(data["msg_id"])
            if row:
                row.set_status(data["status"])
        elif kind == "transfer_updated":
            t = data["transfer"]
            c = self.cards.get(t["id"])
            if c:
                c.update_t(t)
            elif t["peer_id"] == self.pid:
                self._add_card(t)
                self._appended(t["dir"] == "out")
            if t["peer_id"] == self.pid and self.info_open and t["status"] in ("completed", "failed", "rejected"):
                self.info_drawer.update_peer(self.pid, self.main.owner)
        elif kind == "connection_changed" and data["peer_id"] == self.pid:
            if data["state"] == "failed":
                self.show_banner(f"Không kết nối được: {data['reason']}")
            elif data["state"] == "connected" and not self.banner.text().endswith("chưa gửi được tin/file."):
                self.banner.hide()
            self.update_header()
        elif kind in ("peer_online", "peer_offline", "peer_updated", "call_state") and self.pid:
            if kind == "call_state" or data.get("peer_id") == self.pid:
                self.update_header()


# =====================================================================
#  Hộp thoại lời mời nhận file (BẢO MẬT BẮT BUỘC)
# =====================================================================
class OfferDialog(QDialog):
    def __init__(self, parent, data):
        super().__init__(parent)
        self.tid, self.answered = data["transfer_id"], False
        self.setWindowTitle("Lời mời nhận file")
        self.setModal(False)
        self.setMinimumWidth(450)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 18)
        v.setSpacing(10)

        who = gui_transfer.peer_name(data["peer_id"])
        sender_row = QHBoxLayout()
        sender_row.setSpacing(10)
        sender_row.addWidget(Avatar(who, data["peer_id"], 42))
        sc = QVBoxLayout()
        sc.setSpacing(1)
        sc.addWidget(plain_label(who, "h2"))
        sc.addWidget(plain_label(f"Địa chỉ IP: {data['ip']}", "muted"))
        sender_row.addLayout(sc, 1)
        v.addLayout(sender_row)

        fbox = card()
        fv = QVBoxLayout(fbox)
        fv.setContentsMargins(14, 12, 14, 12)
        fv.setSpacing(4)
        fv.addWidget(plain_label(data["name"], "h2", wrap=True))
        fv.addWidget(label(f"Dung lượng: {filetransfer.human_size(data['size'])}", "muted"))
        v.addWidget(fbox)

        with state.lock:
            folder = state.download_dir
        v.addWidget(plain_label(f"Lưu vào: {folder}", "small", wrap=True))

        self.left = state.ACCEPT_TIMEOUT
        self.bar = QProgressBar()
        self.bar.setRange(0, state.ACCEPT_TIMEOUT)
        self.bar.setValue(state.ACCEPT_TIMEOUT)
        self.bar.setTextVisible(False)
        v.addWidget(self.bar)
        self.countdown = label("", "small")
        v.addWidget(self.countdown)

        row = QHBoxLayout()
        row.addStretch()
        no = button("Từ chối")
        yes = button("Nhận file", "primary")
        row.addWidget(no)
        row.addWidget(yes)
        v.addLayout(row)
        no.clicked.connect(lambda: self.answer(False))
        yes.clicked.connect(lambda: self.answer(True))
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.tick()

    def tick(self):
        rem = max(0, self.left)
        self.bar.setValue(rem)
        self.bar.setProperty("warn", rem <= 10)
        repolish(self.bar)
        self.countdown.setText(f"Tự từ chối sau {rem} giây")
        if self.left <= 0:
            self.timer.stop()
            if not self.answered:
                self.answer(False)
            return
        self.left -= 1

    def answer(self, ok):
        if self.answered:
            return
        self.answered = True
        self.timer.stop()
        filetransfer.answer_offer(self.tid, ok)
        self.close()

    def closeEvent(self, e):
        self.timer.stop()
        if not self.answered:
            self.answered = True
            filetransfer.answer_offer(self.tid, False)
        super().closeEvent(e)


# =====================================================================
#  Cửa sổ chính
# =====================================================================
class MainWindow(QMainWindow):
    NAV = (
        ("Tin nhắn", "chat"),
        ("Trung tâm truyền file", "transfer"),
        ("Network Monitor", "monitor"),
        ("Protocol Inspector", "inspector"),
        ("Cài đặt", "settings"),
    )

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.owner = app.user["user_id"]
        self.offers, self.call_dlg, self._tray_hint_shown = {}, None, False
        self.setWindowTitle(f"LANLink — {app.user['display_name']}")
        self.resize(1320, 820)
        self.setMinimumSize(1020, 640)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        rv = QVBoxLayout(root)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # ---- Cột 1: Navigation Rail kiểu Zalo PC ----
        rail = QWidget()
        rail.setObjectName("rail")
        rail.setFixedWidth(68)
        nv = QVBoxLayout(rail)
        nv.setContentsMargins(6, 14, 6, 12)
        nv.setSpacing(8)

        self.me_avatar = Avatar(size=42)
        self.me_avatar.setCursor(Qt.PointingHandCursor)
        self.me_avatar.setToolTip("Hồ sơ & đổi trạng thái nhanh")
        self.me_avatar.mousePressEvent = self._on_avatar_click
        nv.addWidget(self.me_avatar, 0, Qt.AlignHCenter)
        nv.addSpacing(12)

        self.nav_group = QButtonGroup(self)
        self.nav_btns = []
        for i, (name, _ico) in enumerate(self.NAV):
            b = button("", "rail", tip=name)
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setFixedSize(50, 46)
            b.setIconSize(QSize(22, 22))
            self.nav_group.addButton(b, i)
            self.nav_btns.append(b)
            if i == 4:
                nv.addStretch()
                # Nút đổi nhanh Sáng / Tối ngay trên thanh trái
                self.theme_btn = button("", "rail", tip="Chuyển chế độ Sáng / Tối")
                self.theme_btn.setFocusPolicy(Qt.NoFocus)
                self.theme_btn.setFixedSize(46, 42)
                self.theme_btn.setIconSize(QSize(20, 20))
                self.theme_btn.clicked.connect(self._toggle_theme)
                nv.addWidget(self.theme_btn, 0, Qt.AlignHCenter)
            nv.addWidget(b, 0, Qt.AlignHCenter)

        self.sec_btn = button("", "rail")
        self.sec_btn.setFocusPolicy(Qt.NoFocus)
        self.sec_btn.setFixedSize(46, 40)
        self.sec_btn.setIconSize(QSize(20, 20))
        self.sec_btn.clicked.connect(lambda: self.go(4))
        nv.addWidget(self.sec_btn, 0, Qt.AlignHCenter)
        body.addWidget(rail)

        # ---- Các trang ----
        self.stack = QStackedWidget()
        self.chat_page = ChatPage(self)
        self.transfer_page = gui_transfer.TransferPage(self)
        self.monitor_page = gui_monitor.MonitorPage(self)
        self.inspector_page = gui_inspector.InspectorPage(self)
        self.settings_page = gui_settings.SettingsPage(self)
        self.pages = (self.chat_page, self.transfer_page, self.monitor_page, self.inspector_page,
                      self.settings_page)
        for p in self.pages:
            self.stack.addWidget(p)
        body.addWidget(self.stack, 1)
        rv.addLayout(body, 1)

        # ---- Thanh trạng thái đáy (đã bỏ lặp dấu chấm) ----
        sb = QWidget()
        sb.setObjectName("statusbar")
        sh = QHBoxLayout(sb)
        sh.setContentsMargins(14, 5, 14, 5)
        sh.setSpacing(10)
        self.me_name = plain_label("", "small")
        self.me_name.setStyleSheet("font-weight: 700;")
        self.me_status = label("", "small")
        self.sb_left = label("", "small")
        self.sb_msg = plain_label("", "error")
        self.sb_right = label("", "small")
        sh.addWidget(self.me_name)
        sh.addWidget(self.me_status)
        sh.addWidget(label("|", "small"))
        sh.addWidget(self.sb_left)
        sh.addWidget(self.sb_msg, 1)
        sh.addWidget(self.sb_right)
        rv.addWidget(sb)
        self.sb_timer = QTimer(self, singleShot=True, interval=8000)
        self.sb_timer.timeout.connect(lambda: self.sb_msg.setText(""))

        self.pill = self.chat_page.pill

        self.nav_group.idClicked.connect(self.go)
        self.nav_btns[0].setChecked(True)
        self._tray_setup()
        gui_app.bridge.event.connect(self.on_event)
        QApplication.instance().applicationStateChanged.connect(lambda _s: self.update_current())
        self.refresh_theme()
        self.refresh_me()
        self.refresh_status()

    def _toggle_theme(self):
        nxt = "dark" if gui_theme.name == "light" else "light"
        idx = 0 if nxt == "dark" else 1
        self.settings_page.theme.setCurrentIndex(idx)

    def _on_avatar_click(self, _e):
        menu = QMenu(self)
        a_on = QAction("● Đặt trạng thái: Online", self)
        a_away = QAction("● Đặt trạng thái: Vắng mặt", self)
        a_set = QAction("Cài đặt & hồ sơ", self)
        a_out = QAction("Đăng xuất", self)
        a_on.triggered.connect(lambda: (discovery.set_status("online"), self.refresh_me(), self.settings_page.refresh()))
        a_away.triggered.connect(lambda: (discovery.set_status("away"), self.refresh_me(), self.settings_page.refresh()))
        a_set.triggered.connect(lambda: self.go(4))
        a_out.triggered.connect(self.settings_page.logout)
        for a in (a_on, a_away, a_set, a_out):
            menu.addAction(a)
        menu.exec(self.me_avatar.mapToGlobal(self.me_avatar.rect().bottomLeft()))

    def refresh_theme(self):
        c = gui_theme.C
        for b, (_name, ico) in zip(self.nav_btns, self.NAV):
            b.setIcon(vector_icon(ico, "#ffffff", 22))
        self.theme_btn.setIcon(vector_icon("moon" if gui_theme.name == "light" else "sun", "#ffffff", 20))
        sec_on = secure.enabled()
        self.sec_btn.setIcon(vector_icon("shield" if sec_on else "shield_off",
                                         "#a7f3d0" if (sec_on and gui_theme.name == "light")
                                         else (c["success"] if sec_on else "#fde68a"), 20))
        self.sec_btn.setToolTip(
            "Bảo mật đang bật: TLS 1.3 (TCP) + HMAC-SHA256 (UDP)" if sec_on
            else "Cảnh báo: Đang chạy KHÔNG mã hóa (--insecure)"
        )
        self.chat_page.refresh_icons()

    def go(self, i):
        self.nav_btns[i].setChecked(True)
        self.stack.setCurrentIndex(i)
        self.update_current()

    def update_current(self):
        viewing = (self.isVisible() and not self.isMinimized()
                   and QApplication.applicationState() == Qt.ApplicationActive
                   and self.stack.currentIndex() == 0 and self.chat_page.pid)
        target = self.chat_page.pid if viewing else None
        with state.lock:
            same = state.current == target
        if not same:
            chat.set_current(target)

    def changeEvent(self, e):
        if e.type() in (QEvent.ActivationChange, QEvent.WindowStateChange):
            QTimer.singleShot(0, self.update_current)
        super().changeEvent(e)

    def refresh_me(self):
        with state.lock:
            me = dict(state.me)
        user = storage.get_user(self.owner) or {}
        self.me_name.setText(me["name"])
        token, text = PRESENCE[me["status"]]
        self.me_status.setText(f"● {text}")
        self.me_avatar.set(me["name"], me["user_id"], dot=token, image=user.get("avatar_path"))
        self.setWindowTitle(f"LANLink — {me['name']}")

    def refresh_status(self):
        n = len(discovery.list_peers())
        with state.lock:
            port = state.me["port"]
        sec_txt = "TLS 1.3" if secure.enabled() else "KHÔNG mã hóa"
        self.sb_left.setText(f"{n} peer online  •  P2P LAN  •  {sec_txt}")
        self.sb_right.setText(f"TCP :{port}  /  UDP :{state.UDP_PORT}")
        self.pill.setText("LAN connected" if n else "Đang tìm…")
        self.pill.setProperty("bad", n == 0)
        repolish(self.pill)

    def status_message(self, text, error=True):
        self.sb_msg.setProperty("role", "error" if error else "ok")
        repolish(self.sb_msg)
        self.sb_msg.setText(text)
        self.sb_timer.start()

    def on_event(self, kind, data):
        for p in self.pages:
            try:
                p.on_event(kind, data)
            except RuntimeError:
                pass
        if kind in ("peer_online", "peer_offline", "peer_updated"):
            self.refresh_status()
            if kind == "peer_online":
                self._notify("Có người online", f"{data['peer']['name']} vừa online")
            elif kind == "peer_offline":
                self._notify("Có người offline", f"{gui_transfer.peer_name(data['peer_id'])} vừa offline")
        elif kind == "message_added":
            self._notify_message(data["msg"])
        elif kind == "file_offer":
            dlg = OfferDialog(self, data)
            self.offers[data["transfer_id"]] = dlg
            dlg.show()
            dlg.raise_()
            self._notify("Lời mời nhận file", f"{gui_transfer.peer_name(data['peer_id'])} muốn gửi 1 file")
        elif kind == "transfer_updated":
            t = data["transfer"]
            dlg = self.offers.get(t["id"])
            if dlg is not None and t["status"] != "offered":
                del self.offers[t["id"]]
                dlg.timer.stop()
                dlg.hide()
                dlg.deleteLater()
        elif kind == "call_state":
            if self.call_dlg is None:
                self.call_dlg = gui_call.CallDialog(self)
            self.call_dlg.on_call(data["call"])
            if data["call"]["state"] == "ringing_in":
                self._notify("Cuộc gọi đến", f"{gui_transfer.peer_name(data['call']['peer_id'])} đang gọi")
        elif kind == "call_stats" and self.call_dlg is not None:
            self.call_dlg.on_stats(data["stats"])
        elif kind == "service_error":
            msg = f"[{data['where']}] {data['message']}"
            self.status_message(msg)
            if data["where"] == "security":
                self.chat_page.show_alone_warning(str(data["message"]))
            elif data["where"] == "call":
                QMessageBox.warning(self, "Không gọi được", str(data["message"]))
                self.chat_page.update_header() if self.chat_page.pid else None

    def _notify_message(self, m):
        with state.lock:
            viewing = state.current == m["peer_id"]
        if m["dir"] != "in" or viewing:
            return
        name = gui_transfer.peer_name(m["peer_id"])
        self._notify("Tin nhắn mới", f"Tin nhắn mới từ {name}")

    def _notify(self, title, text):
        s = self.app.settings
        if s.get("sound") == "1":
            QApplication.beep()
        if s.get("notifications") != "1":
            return
        if self.tray is not None and QSystemTrayIcon.supportsMessages() and not self.isActiveWindow():
            self.tray.showMessage(title, text, QIcon(logo_pixmap(64)), 4000)
        else:
            self.status_message(text, error=False)

    def _tray_setup(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(QIcon(logo_pixmap(64)), self)
        self.tray.setToolTip("LANLink")
        menu = QMenu(self)
        a_show = QAction("Mở LANLink", self)
        a_quit = QAction("Thoát (ngắt mạng)", self)
        a_show.triggered.connect(self.show_normal)
        a_quit.triggered.connect(self.app.quit)
        menu.addAction(a_show)
        menu.addAction(a_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: self.show_normal() if r == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def show_normal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e):
        if self.app.quitting or self.app.main_win is not self:
            e.accept()
            return
        if self.app.settings.get("tray") == "1" and self.tray is not None:
            e.ignore()
            self.hide()
            self.update_current()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self.tray.showMessage("LANLink vẫn đang chạy", "Bạn vẫn online và nhận tin. "
                                      "Chuột phải biểu tượng → Thoát để tắt hẳn.", QIcon(logo_pixmap(64)), 4000)
            return
        e.accept()
        self.app.quit()

    def shutdown(self):
        try:
            gui_app.bridge.event.disconnect(self.on_event)
        except (RuntimeError, TypeError):
            pass
        for p in self.pages:
            if hasattr(p, "shutdown"):
                p.shutdown()
        for dlg in list(self.offers.values()):
            dlg.timer.stop()
            dlg.hide()
        if self.call_dlg is not None:
            self.call_dlg.hide()
        if self.tray is not None:
            self.tray.hide()
        self.hide()
