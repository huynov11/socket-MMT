"""gui_settings.py - Cài đặt & hồ sơ (mockup 04-settings): hồ sơ, giao diện, thông báo, thư mục nhận,
mạng & âm thanh, đổi mật khẩu, đăng xuất."""
import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QGridLayout, QHBoxLayout, QLineEdit,
                               QMessageBox, QScrollArea, QVBoxLayout, QWidget)

import auth
import discovery
import events
import filetransfer
import gui_app
import gui_theme
import gui_transfer
import protocol
import secure
import state
import storage
import voice
from gui_widgets import Avatar, button, card, label, page_header

AVATAR_MAX_BYTES = 5 * 1024 * 1024


def _box(title, sub=None):
    c = card()
    v = QVBoxLayout(c)
    v.setContentsMargins(20, 16, 20, 16)
    v.setSpacing(8)
    v.addWidget(label(title, "h2"))
    if sub:
        v.addWidget(label(sub, "muted", wrap=True))
    return c, v


class SettingsPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main, self.app = main, main.app
        self.setObjectName("page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        inner.setObjectName("page")
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        v = QVBoxLayout(inner)
        v.setContentsMargins(28, 22, 28, 28)
        wrap = QWidget()
        wrap.setMaximumWidth(780)
        wv = QVBoxLayout(wrap)
        wv.setContentsMargins(0, 0, 0, 0)
        wv.setSpacing(14)
        wv.addLayout(page_header("Cài đặt & hồ sơ", "Cá nhân hóa trải nghiệm theo tài khoản cục bộ trên thiết bị này."))
        center = QHBoxLayout()
        center.addStretch()
        center.addWidget(wrap, 1)
        center.addStretch()
        v.addLayout(center)
        v.addStretch()
        user = self.app.user
        s = self.app.settings

        # ---- hồ sơ ----
        c, cv = _box("Hồ sơ cá nhân", "Tài khoản được quản lý cục bộ trên thiết bị này.")
        row = QHBoxLayout()
        self.avatar = Avatar(size=68)
        row.addWidget(self.avatar)
        b_av = button("Đổi avatar")
        b_av_rm = button("Bỏ avatar", "ghost")
        row.addWidget(b_av)
        row.addWidget(b_av_rm)
        row.addStretch()
        cv.addLayout(row)
        cv.addWidget(label(f"Tên đăng nhập: {user['username']}  •  ID: {user['user_id'][:8]}…", "small"))
        cv.addWidget(label("Tên hiển thị (người khác thấy trong LAN)", "muted"))
        nrow = QHBoxLayout()
        self.name = QLineEdit(user["display_name"])
        self.name.setMaxLength(state.MAX_NAME)
        b_name = button("Lưu tên", "primary")
        nrow.addWidget(self.name, 1)
        nrow.addWidget(b_name)
        cv.addLayout(nrow)
        cv.addWidget(label("Trạng thái hoạt động", "muted"))
        self.status = QComboBox()
        self.status.addItem("Online", "online")
        self.status.addItem("Vắng mặt (away)", "away")
        cv.addWidget(self.status)
        wv.addWidget(c)

        # ---- giao diện & thông báo ----
        c, cv = _box("Giao diện & thông báo")
        form = QFormLayout()
        self.theme = QComboBox()
        self.theme.addItem("Tối (Dark Carbon)", "dark")
        self.theme.addItem("Sáng (Light Zalo/Telegram)", "light")
        self.theme.setCurrentIndex(0 if s["theme"] != "light" else 1)
        form.addRow("Chủ đề", self.theme)
        cv.addLayout(form)
        self.notif = QCheckBox("Thông báo desktop (chỉ hiện tên người gửi, không hiện nội dung)")
        self.sound = QCheckBox("Âm thanh khi có tin đến")
        self.tray = QCheckBox("Đóng cửa sổ thì thu nhỏ vào system tray (vẫn online)")
        for w, key in ((self.notif, "notifications"), (self.sound, "sound"), (self.tray, "tray")):
            w.setChecked(s[key] == "1")
            w.toggled.connect(lambda on, k=key: self.app.save_setting(k, "1" if on else "0"))
            cv.addWidget(w)
        cv.addWidget(label("Khi bật tray: nút X chỉ ẩn cửa sổ. Muốn tắt hẳn dùng chuột phải biểu tượng tray → Thoát.",
                           "small", wrap=True))
        wv.addWidget(c)

        # ---- lưu trữ ----
        c, cv = _box("Lưu trữ cục bộ")
        cv.addWidget(label("Thư mục nhận file", "muted"))
        drow = QHBoxLayout()
        self.dl = QLineEdit()
        self.dl.setReadOnly(True)
        b_dl = button("Chọn…")
        b_dl_open = button("Mở")
        drow.addWidget(self.dl, 1)
        drow.addWidget(b_dl)
        drow.addWidget(b_dl_open)
        cv.addLayout(drow)
        cv.addWidget(label("Đổi thư mục không chuyển file cũ. Dữ liệu chỉ nằm trên máy này "
                           f"(thư mục dữ liệu: {self.app.data_dir}).", "small", wrap=True))
        wv.addWidget(c)

        # ---- mạng & âm thanh ----
        c, cv = _box("Mạng, bảo mật & âm thanh")
        self.net = QFormLayout()
        self.net_labels = {}
        for key in ("Mã hóa nhóm", "Trạng thái", "TCP listening", "UDP discovery", "Broadcast", "IP của máy", "Gọi thoại"):
            lab = label("")
            lab.setTextFormat(Qt.PlainText)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.net_labels[key] = lab
            self.net.addRow(label(key, "muted"), lab)
        cv.addLayout(self.net)
        self.mic, self.spk = QComboBox(), QComboBox()
        af = QFormLayout()
        af.addRow(label("Microphone", "muted"), self.mic)
        af.addRow(label("Loa", "muted"), self.spk)
        cv.addLayout(af)
        wv.addWidget(c)

        # ---- bảo mật tài khoản ----
        c, cv = _box("Tài khoản & mật khẩu", "Mật khẩu chỉ dùng để mở tài khoản trên máy này, không gửi qua mạng.")
        self.old_pw, self.new_pw, self.new_pw2 = QLineEdit(), QLineEdit(), QLineEdit()
        pf = QFormLayout()
        for w, text in ((self.old_pw, "Mật khẩu hiện tại"), (self.new_pw, "Mật khẩu mới"),
                        (self.new_pw2, "Nhập lại")):
            w.setEchoMode(QLineEdit.Password)
            pf.addRow(label(text, "muted"), w)
        cv.addLayout(pf)
        self.pw_msg = label("", wrap=True)
        cv.addWidget(self.pw_msg)
        prow = QHBoxLayout()
        b_pw = button("Đổi mật khẩu", "primary")
        b_logout = button("Đăng xuất", "danger")
        prow.addWidget(b_pw)
        prow.addStretch()
        prow.addWidget(b_logout)
        cv.addLayout(prow)
        wv.addWidget(c)

        b_av.clicked.connect(self.change_avatar)
        b_av_rm.clicked.connect(lambda: self._set_avatar(None))
        b_name.clicked.connect(self.save_name)
        self.name.returnPressed.connect(self.save_name)
        self.status.currentIndexChanged.connect(self.save_status)
        self.theme.currentIndexChanged.connect(self.save_theme)
        b_dl.clicked.connect(self.pick_dir)
        b_dl_open.clicked.connect(self.open_dir)
        b_pw.clicked.connect(self.change_password)
        b_logout.clicked.connect(self.logout)
        self.mic.currentIndexChanged.connect(lambda: self.save_device(self.mic, "audio_input", True))
        self.spk.currentIndexChanged.connect(lambda: self.save_device(self.spk, "audio_output", False))
        self.refresh()
        self.load_devices()

    # ---------- hiển thị ----------
    def refresh(self):
        with state.lock:
            me, folder = dict(state.me), state.download_dir
        user = storage.get_user(me["user_id"]) or {}
        self.avatar.set(me["name"], me["user_id"], image=user.get("avatar_path"))
        self.status.blockSignals(True)
        self.status.setCurrentIndex(0 if me["status"] == "online" else 1)
        self.status.blockSignals(False)
        self.dl.setText(folder)
        n = self.net_labels
        n["Mã hóa nhóm"].setText(
            "TLS 1.3 (TCP) + HMAC-SHA256 (UDP) • âm thanh UDP không mã hóa" if secure.enabled()
            else "KHÔNG mã hóa (--insecure)"
        )
        n["Trạng thái"].setText("Online" if me["status"] == "online" else "Vắng mặt")
        n["TCP listening"].setText(str(me["port"]))
        n["UDP discovery"].setText(str(state.UDP_PORT))
        n["Broadcast"].setText(self.app.broadcast)
        n["IP của máy"].setText(", ".join(discovery._local_ipv4s()) or "không tìm thấy")
        n["Gọi thoại"].setText("Có (micro + loa)" if "voice" in me["caps"] else "Không (thiếu micro/loa)")

    def load_devices(self):
        ins, outs = voice.list_devices()
        for combo, devs, key in ((self.mic, ins, "audio_input"), (self.spk, outs, "audio_output")):
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("Mặc định của hệ thống", "")
            seen = set()
            for _, name in devs:
                if name not in seen:                       # Windows liệt kê 1 thiết bị qua nhiều host API
                    seen.add(name)
                    combo.addItem(name, name)
            i = combo.findData(self.app.settings[key])
            combo.setCurrentIndex(max(0, i))
            combo.blockSignals(False)

    def on_event(self, kind, data):
        pass

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()

    # ---------- thao tác ----------
    def change_avatar(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn ảnh đại diện", "", "Ảnh (*.png *.jpg *.jpeg *.bmp *.gif)")
        if not path:
            return
        reader = QImageReader(path)
        size = reader.size()
        if os.path.getsize(path) > AVATAR_MAX_BYTES or not size.isValid() or size.width() * size.height() > 4096 ** 2:
            QMessageBox.warning(self, "Avatar", "Ảnh không hợp lệ hoặc quá lớn (tối đa 5 MB, 4096×4096).")
            return
        reader.setScaledSize(size.scaled(QSize(256, 256), Qt.KeepAspectRatioByExpanding))
        img = reader.read()
        if img.isNull():
            QMessageBox.warning(self, "Avatar", "Không đọc được ảnh.")
            return
        folder = os.path.join(self.app.data_dir, "avatars")
        os.makedirs(folder, exist_ok=True)
        dest = os.path.join(folder, f"{self.app.user['user_id']}.png")
        if not img.save(dest, "PNG"):
            QMessageBox.warning(self, "Avatar", "Không lưu được ảnh.")
            return
        self._set_avatar(dest)

    def _set_avatar(self, path):
        try:
            storage.update_user(self.app.user["user_id"], avatar_path=path)
        except storage.StorageError as exc:
            events.error("storage", exc)
            return
        self.avatar.pixmap = None
        self.refresh()
        self.main.refresh_me()

    def save_name(self):
        name = self.name.text().strip()
        if not protocol.valid_name(name):
            QMessageBox.warning(self, "Tên hiển thị", "Tên 1-32 ký tự, không chứa | hoặc ký tự điều khiển.")
            return
        try:
            storage.update_user(self.app.user["user_id"], display_name=name)
        except storage.StorageError as exc:
            QMessageBox.warning(self, "Tên hiển thị", str(exc))
            return
        self.app.user["display_name"] = name
        discovery.set_name(name)                 # phát HELLO2 ngay, peer thấy tên mới (ID không đổi)
        self.main.refresh_me()
        self.main.status_message("Đã đổi tên hiển thị", error=False)

    def save_status(self):
        discovery.set_status(self.status.currentData())
        self.main.refresh_me()
        self.refresh()

    def save_theme(self):
        theme = self.theme.currentData()
        self.app.save_setting("theme", theme)
        self.app.ini.setValue("theme", theme)
        gui_theme.apply(self.app.qapp, theme)
        self.main.refresh_theme()

    def pick_dir(self):
        with state.lock:
            cur = state.download_dir
        folder = QFileDialog.getExistingDirectory(self, "Thư mục nhận file", cur)
        if not folder:
            return
        if not os.access(folder, os.W_OK):
            QMessageBox.warning(self, "Thư mục nhận file", "Không ghi được vào thư mục này.")
            return
        with state.lock:
            state.download_dir = folder
        self.app.save_setting("download_dir", folder)
        self.refresh()

    def open_dir(self):
        with state.lock:
            folder = state.download_dir
        os.makedirs(folder, exist_ok=True)
        gui_transfer.open_folder(folder)

    def save_device(self, combo, key, inputs):
        name = combo.currentData() or ""
        self.app.save_setting(key, name)
        idx = gui_app.audio_index(name, inputs)
        if inputs:
            voice.input_device = idx
        else:
            voice.output_device = idx
        ok = voice.available()
        with state.lock:                          # báo lại khả năng gọi thoại qua HELLO2
            caps = [c for c in state.me["caps"] if c != "voice"] + (["voice"] if ok else [])
            state.me["caps"] = caps
        discovery.send_hello()
        self.refresh()
        if not ok:
            QMessageBox.warning(self, "Âm thanh", "Thiết bị này không mở được ở 16 kHz mono. Gọi thoại bị tắt.")

    def change_password(self):
        if self.new_pw.text() != self.new_pw2.text():
            self._pw("Mật khẩu nhập lại không khớp", False)
            return
        try:
            auth.change_password(self.app.user["user_id"], self.old_pw.text(), self.new_pw.text())
        except (auth.AuthError, storage.StorageError) as exc:
            self._pw(str(exc), False)
            return
        for w in (self.old_pw, self.new_pw, self.new_pw2):
            w.clear()
        self._pw("Đã đổi mật khẩu", True)

    def _pw(self, text, ok):
        self.pw_msg.setProperty("role", "ok" if ok else "error")
        self.pw_msg.style().unpolish(self.pw_msg)
        self.pw_msg.style().polish(self.pw_msg)
        self.pw_msg.setText(text)

    def logout(self):
        busy = []
        if voice.current():
            busy.append("cuộc gọi đang diễn ra")
        if filetransfer.active_count():
            busy.append(f"{filetransfer.active_count()} phiên truyền file")
        text = "Đăng xuất sẽ ngắt kết nối LAN" + (f" và hủy {', '.join(busy)}" if busy else "") + ". Tiếp tục?"
        if QMessageBox.question(self, "Đăng xuất", text) == QMessageBox.Yes:
            self.app.logout()
