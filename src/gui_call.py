"""gui_call.py - Hộp thoại cuộc gọi thoại (mockup 07-voice): đổ chuông, đang gọi, kết thúc."""
import math
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QProgressBar, QVBoxLayout

import gui_app
import gui_transfer
import secure
import state
import voice
from gui_widgets import Avatar, button, fmt_duration, label, plain_label, repolish

END_TEXT = {"hangup": "Cuộc gọi đã kết thúc", "rejected": "Bên kia từ chối", "busy": "Bên kia đang bận",
            "timeout": "Không ai bắt máy", "cancelled": "Đã hủy cuộc gọi", "lost": "Mất kết nối",
            "unsupported": "Máy bên kia không hỗ trợ gọi thoại", "io_error": "Lỗi micro/loa"}
RING_TEXT = {"ringing_in": "Tự từ chối", "ringing_out": "Tự hủy"}


class CallDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Cuộc gọi thoại")
        self.setModal(False)
        self.setMinimumWidth(380)
        self.call = None
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 22, 28, 22)
        v.setSpacing(10)
        tag = label("CUỘC GỌI THOẠI", "ok")
        tag.setAlignment(Qt.AlignCenter)
        tag.setStyleSheet("font-weight: 700; letter-spacing: 1px; font-size: 9pt;")
        v.addWidget(tag)
        self.sec_note = label(
            "Báo hiệu TLS 1.3 • Âm thanh UDP không mã hóa" if secure.enabled()
            else "Chế độ --insecure • Không mã hóa",
            "small",
        )
        self.sec_note.setObjectName("secPill")
        self.sec_note.setProperty("insecure", not secure.enabled())
        self.sec_note.setAlignment(Qt.AlignCenter)
        repolish(self.sec_note)
        v.addWidget(self.sec_note, 0, Qt.AlignHCenter)
        self.name = plain_label("", "title")
        self.name.setAlignment(Qt.AlignCenter)
        v.addWidget(self.name)
        self.state = label("", "muted")
        self.state.setAlignment(Qt.AlignCenter)
        v.addWidget(self.state)
        self.avatar = Avatar(size=110)
        v.addWidget(self.avatar, 0, Qt.AlignHCenter)
        self.timer_lbl = label("", "big")
        self.timer_lbl.setAlignment(Qt.AlignCenter)
        v.addWidget(self.timer_lbl)
        self.ring_bar = QProgressBar()
        self.ring_bar.setTextVisible(False)
        v.addWidget(self.ring_bar)
        self.ring_lbl = label("", "small")
        self.ring_lbl.setAlignment(Qt.AlignCenter)
        v.addWidget(self.ring_lbl)
        self.bars = {}
        for key, text in (("level_in", "Micro"), ("level_out", "Loa")):
            row = QHBoxLayout()
            row.addWidget(label(text, "small"))
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            bar.setProperty("done", True)
            row.addWidget(bar, 1)
            self.bars[key] = bar
            v.addLayout(row)
        self.stats = label("", "small")
        self.stats.setAlignment(Qt.AlignCenter)
        v.addWidget(self.stats)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.b_accept = button("Nhận cuộc gọi", "success")
        self.b_mute = button("Tắt micro")
        self.b_mute.setCheckable(True)
        self.b_end = button("Kết thúc", "danger")
        for b in (self.b_accept, self.b_mute, self.b_end):
            b.setMinimumHeight(40)
            row.addWidget(b)
        v.addLayout(row)
        self.b_accept.clicked.connect(lambda: gui_app.run_bg(voice.accept))
        self.b_end.clicked.connect(self._end)
        self.b_mute.toggled.connect(self._mute)
        self.tick = QTimer(self, interval=500)
        self.tick.timeout.connect(self._tick)
        self.close_timer = QTimer(self, singleShot=True, interval=2500)
        self.close_timer.timeout.connect(self.hide)

    def _end(self):
        c = self.call
        if c and c["state"] == "ringing_in":
            gui_app.run_bg(voice.reject)
        elif c and c["state"] != "ended":
            gui_app.run_bg(voice.hangup)
        else:
            self.hide()

    def _mute(self, on):
        self.b_mute.setText("Bật micro" if on else "Tắt micro")
        voice.set_mute(on)

    def on_call(self, c):
        self.call = c
        name = gui_transfer.peer_name(c["peer_id"])
        self.name.setText(name)
        self.avatar.set(name, c["peer_id"])
        st = c["state"]
        self.close_timer.stop()
        missed = c["dir"] == "in" and c["reason"] in ("timeout", "cancelled")   # 2 máy hết giờ gần như cùng lúc
        self.state.setText({"ringing_out": "Đang gọi…", "ringing_in": "Cuộc gọi đến",
                            "active": "Đang trong cuộc gọi • UDP audio / TCP signaling",
                            "ended": "Cuộc gọi nhỡ" if missed
                            else END_TEXT.get(c["reason"], f"Kết thúc ({c['reason']})")}[st])
        self.ring_bar.setRange(0, state.CALL_RING_TIMEOUT)
        self.ring_bar.setVisible(st in RING_TEXT)
        self.ring_lbl.setVisible(st in RING_TEXT)
        self.b_accept.setVisible(st == "ringing_in")
        self.b_mute.setVisible(st == "active")
        self.b_end.setText({"ringing_in": "Từ chối", "ringing_out": "Hủy", "ended": "Đóng"}.get(st, "Kết thúc"))
        for bar in self.bars.values():
            bar.setVisible(st == "active")
            bar.setValue(0)
        if st == "active":
            self.b_mute.blockSignals(True)
            self.b_mute.setChecked(c["mute"])
            self.b_mute.setText("Bật micro" if c["mute"] else "Tắt micro")
            self.b_mute.blockSignals(False)
        elif st != "ended":
            self.timer_lbl.setText("")
            self.stats.setText("")
        if st == "ended":
            self.tick.stop()
        else:
            self.tick.start()
        self._tick()
        if st == "ended":
            self.close_timer.start()
        self.show()
        self.raise_()

    def _tick(self):
        c = self.call
        if c and c["state"] == "active" and c["connected"]:
            self.timer_lbl.setText(fmt_duration(time.time() - c["connected"]))
        elif c and c["state"] in RING_TEXT:          # chỉ hiển thị; voice.py mới là nơi tự ngắt khi hết giờ
            left = max(0, math.ceil(state.CALL_RING_TIMEOUT - (time.time() - c["started"])))
            self.ring_bar.setValue(left)
            self.ring_bar.setProperty("warn", left <= 10)
            repolish(self.ring_bar)
            self.ring_lbl.setText(f"{RING_TEXT[c['state']]} sau {left} giây")

    def on_stats(self, s):
        if not self.call or s["id"] != self.call["id"]:
            return
        self.bars["level_in"].setValue(int(s["level_in"] * 100))
        self.bars["level_out"].setValue(int(s["level_out"] * 100))
        total = s["recv"] + s["lost"]
        loss = 100 * s["lost"] / total if total else 0
        self.stats.setText(f"Gửi {s['sent']} • nhận {s['recv']} gói • mất ước tính {loss:.1f}% • "
                           f"trễ {s['late']} • đệm {s['buffer']} khung")

    def closeEvent(self, e):
        c = voice.current()
        if c is not None:                 # đóng cửa sổ khi đang gọi = kết thúc / từ chối
            self._end()
        super().closeEvent(e)
