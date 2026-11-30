"""gui_login.py - Màn hình đăng nhập / đăng ký dạng thẻ nổi căn giữa kiểu Zalo PC / Telegram."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFrame, QHBoxLayout, QLineEdit, QStackedWidget,
                               QVBoxLayout, QWidget)

import auth
import secure
import storage
from gui_widgets import ChatCanvas, button, card, label, logo_pixmap, repolish


class LoginWindow(ChatCanvas):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setWindowTitle("LANLink — Đăng nhập")
        self.resize(820, 660)
        self.setMinimumSize(520, 560)

        box = card()
        box.setFixedWidth(440)
        fv = QVBoxLayout(box)
        fv.setContentsMargins(34, 30, 34, 26)
        fv.setSpacing(8)

        # ---- Thương hiệu + trạng thái bảo mật ----
        logo = label()
        logo.setPixmap(logo_pixmap(52))
        logo.setAlignment(Qt.AlignCenter)
        fv.addWidget(logo)

        self.title = label("LANLink", "title")
        self.title.setAlignment(Qt.AlignCenter)
        fv.addWidget(self.title)

        self.subtitle = label("Đăng nhập tài khoản cục bộ trên máy này.", "muted", wrap=True)
        self.subtitle.setAlignment(Qt.AlignCenter)
        fv.addWidget(self.subtitle)

        sec_on = secure.enabled()
        sec_pill = label("Mã hóa nhóm: TLS 1.3 + HMAC-SHA256" if sec_on else "Cảnh báo: KHÔNG mã hóa (--insecure)")
        sec_pill.setObjectName("secPill")
        sec_pill.setProperty("insecure", not sec_on)
        sec_pill.setAlignment(Qt.AlignCenter)
        repolish(sec_pill)
        fv.addWidget(sec_pill, 0, Qt.AlignHCenter)
        fv.addSpacing(8)

        # ---- Tab gạch chân kiểu Zalo/Telegram ----
        trow = QHBoxLayout()
        trow.setSpacing(0)
        self.tab_login = button("Đăng nhập", "utab")
        self.tab_reg = button("Đăng ký", "utab")
        group = QButtonGroup(self)
        for b in (self.tab_login, self.tab_reg):
            b.setCheckable(True)
            group.addButton(b)
            trow.addWidget(b, 1)
        fv.addLayout(trow)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background: rgba(148,163,184,0.28); border: none;")
        fv.addWidget(sep)
        fv.addSpacing(8)

        self.stack = QStackedWidget()
        # --- Tab 0: Đăng nhập ---
        lw = QWidget()
        lv = QVBoxLayout(lw)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)
        self.l_user = QLineEdit()
        self.l_user.setPlaceholderText("Nhập tên đăng nhập")
        self.l_pass = QLineEdit()
        self.l_pass.setPlaceholderText("Nhập mật khẩu")
        self.l_pass.setEchoMode(QLineEdit.Password)
        self.l_show = QCheckBox("Hiện mật khẩu")
        self.l_show.toggled.connect(lambda on: self.l_pass.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        self.remember = QCheckBox("Ghi nhớ tên đăng nhập")
        for cap, w in (("Tên đăng nhập", self.l_user), ("Mật khẩu", self.l_pass)):
            lv.addWidget(label(cap, "small"))
            lv.addWidget(w)
        opt_row = QHBoxLayout()
        opt_row.addWidget(self.remember)
        opt_row.addStretch()
        opt_row.addWidget(self.l_show)
        lv.addLayout(opt_row)
        self.l_btn = button("Đăng nhập", "primary")
        self.l_btn.setMinimumHeight(42)
        lv.addSpacing(10)
        lv.addWidget(self.l_btn)
        lv.addStretch()

        # --- Tab 1: Đăng ký ---
        rw = QWidget()
        rv = QVBoxLayout(rw)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(5)
        self.r_user, self.r_name, self.r_pass, self.r_pass2 = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self.r_user.setPlaceholderText("3-32 ký tự: a-z 0-9 _ . -")
        self.r_name.setPlaceholderText("Tên người khác thấy trong LAN (tối đa 32 ký tự)")
        self.r_name.setMaxLength(32)
        for w in (self.r_pass, self.r_pass2):
            w.setEchoMode(QLineEdit.Password)
        self.r_pass.setPlaceholderText("Ít nhất 8 ký tự")
        self.r_pass2.setPlaceholderText("Nhập lại mật khẩu")
        for cap, w in (("Tên đăng nhập (cục bộ)", self.r_user), ("Tên hiển thị", self.r_name),
                       ("Mật khẩu", self.r_pass), ("Nhập lại mật khẩu", self.r_pass2)):
            rv.addWidget(label(cap, "small"))
            rv.addWidget(w)
        self.r_btn = button("Tạo tài khoản", "primary")
        self.r_btn.setMinimumHeight(42)
        rv.addSpacing(8)
        rv.addWidget(self.r_btn)
        rv.addStretch()

        self.stack.addWidget(lw)
        self.stack.addWidget(rw)
        fv.addWidget(self.stack, 1)

        self.error = label("", "error", wrap=True)
        self.error.setAlignment(Qt.AlignCenter)
        fv.addWidget(self.error)
        foot = label(f"Dữ liệu cục bộ: {app.data_dir}", "small", wrap=True)
        foot.setAlignment(Qt.AlignCenter)
        fv.addWidget(foot)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.addStretch()
        center = QHBoxLayout()
        center.addStretch()
        center.addWidget(box)
        center.addStretch()
        root.addLayout(center)
        root.addStretch()

        self.tab_login.clicked.connect(lambda: self.show_tab(0))
        self.tab_reg.clicked.connect(lambda: self.show_tab(1))
        self.l_btn.clicked.connect(self.do_login)
        self.r_btn.clicked.connect(self.do_register)
        for w in (self.l_user, self.l_pass):
            w.returnPressed.connect(self.do_login)
        for w in (self.r_user, self.r_name, self.r_pass, self.r_pass2):
            w.returnPressed.connect(self.do_register)

        last = app.ini.value("last_username", "")
        self.remember.setChecked(bool(last))
        self.l_user.setText(last)
        try:
            has_users = bool(storage.list_usernames())
        except storage.StorageError:
            has_users = True
        self.show_tab(0 if has_users else 1)
        (self.l_pass if last else self.l_user).setFocus()

    def show_tab(self, i):
        self.stack.setCurrentIndex(i)
        (self.tab_login if i == 0 else self.tab_reg).setChecked(True)
        self.title.setText("Đăng nhập LANLink" if i == 0 else "Tạo tài khoản mới")
        self.subtitle.setText("Chat, truyền file và gọi thoại trực tiếp trong LAN." if i == 0
                              else "Tài khoản chỉ lưu trên máy này, mật khẩu không gửi qua mạng.")
        self.error.setText("")

    def do_login(self):
        try:
            user = auth.login(self.l_user.text(), self.l_pass.text())
        except (auth.AuthError, storage.StorageError) as exc:
            self.error.setText(str(exc))
            self.l_pass.selectAll()
            self.l_pass.setFocus()
            return
        self._enter(user)

    def do_register(self):
        try:
            user = auth.register(self.r_user.text(), self.r_name.text(), self.r_pass.text(), self.r_pass2.text())
        except (auth.AuthError, storage.StorageError) as exc:
            self.error.setText(str(exc))
            return
        self.remember.setChecked(True)
        self._enter(user)

    def _enter(self, user):
        self.app.ini.setValue("last_username", user["username"] if self.remember.isChecked() else "")
        self.l_pass.clear()
        self.r_pass.clear()
        self.r_pass2.clear()
        self.app.on_login(user)

    def closeEvent(self, e):
        if self.app.login_win is self and not self.app.quitting:
            self.app.quit()
        super().closeEvent(e)
