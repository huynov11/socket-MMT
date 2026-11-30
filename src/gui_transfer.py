"""gui_transfer.py - Trung tâm truyền file (mockup 03-transfer) + thẻ file dùng chung với trang chat."""
import os
import subprocess
import sys

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QImageReader, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QMessageBox,
                               QProgressBar, QScrollArea, QVBoxLayout, QWidget)

import discovery
import filetransfer
import state
import storage
from gui_widgets import Metric, button, card, label, page_header, plain_label, repolish

ACTIVE = ("queued", "connecting", "waiting", "offered", "transferring", "verifying")
STATUS_TEXT = {"queued": "Đang chờ", "connecting": "Đang kết nối", "waiting": "Chờ người nhận đồng ý",
               "offered": "Chờ bạn đồng ý", "transferring": "Đang truyền", "verifying": "Đang chờ xác nhận",
               "rejected": "Bị từ chối", "cancelled": "Đã hủy", "unconfirmed": "Đã gửi, bên kia chưa xác nhận"}
REASON_TEXT = {"timeout": "hết thời gian chờ", "too_large": "file quá lớn", "invalid": "không hợp lệ",
               "io_error": "lỗi đọc/ghi hoặc mất kết nối", "rejected": "bị từ chối", "cancelled": "đã hủy",
               "busy": "bên kia đang bận", "unsupported": "không hỗ trợ"}
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")
PREVIEW_MAX_BYTES = 10 * 1024 * 1024
PREVIEW_MAX_PIXELS = 4096 * 4096


def status_text(t):
    s = t["status"]
    if s == "completed":
        return "Đã nhận" if t["dir"] == "in" else "Đã gửi"
    if s == "failed":
        return "Lỗi: " + REASON_TEXT.get(t.get("reason") or "", t.get("reason") or "không rõ")
    if s == "rejected" and t.get("reason") not in (None, "rejected"):
        return "Bị từ chối: " + REASON_TEXT.get(t["reason"], t["reason"])
    return STATUS_TEXT.get(s, s)


def open_folder(path):
    """Mở thư mục chứa file và chọn sẵn file đó. KHÔNG chạy file (scope: không tự mở file nhận được)."""
    if not path:
        return
    if sys.platform == "win32" and os.path.exists(path):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path) if os.path.isfile(path) else path))


def safe_preview(path, max_side=240):
    """Ảnh thu nhỏ cho file ảnh đã nhận; bỏ qua file quá lớn / kích thước pixel quá lớn / không đọc được."""
    try:
        if not path.lower().endswith(IMAGE_EXT) or os.path.getsize(path) > PREVIEW_MAX_BYTES:
            return None
    except OSError:
        return None
    reader = QImageReader(path)
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > PREVIEW_MAX_PIXELS:
        return None
    reader.setScaledSize(size.scaled(QSize(max_side, max_side), Qt.KeepAspectRatio))
    img = reader.read()
    return None if img.isNull() else QPixmap.fromImage(img)


def peer_name(peer_id, owner=None):
    with state.lock:
        p = state.peers.get(peer_id)
        if p:
            return p["name"]
        owner = owner or state.me["user_id"]
    try:
        for row in storage.known_peers(owner):
            if row["peer_id"] == peer_id:
                return row["display_name"]
    except storage.StorageError:
        pass
    return peer_id[:8]


def eta_text(t):
    speed = t.get("speed") or 0
    if t["status"] != "transferring" or speed <= 0:
        return ""
    left = (t["size"] - t["done"]) / speed
    return f"ETA {int(left)} s" if left < 3600 else f"ETA {left / 3600:.1f} h"


class TransferRow(QFrame):
    """1 phiên truyền: tên, người gửi/nhận, %, thanh tiến độ, tốc độ/ETA, nút Hủy / Mở thư mục."""

    def __init__(self, t, who="", preview=False):
        super().__init__()
        self.setProperty("card", True)
        self.t, self.who, self.preview, self._preview_done = dict(t), who, preview, False
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 12, 14, 12)
        h.setSpacing(14)
        ext = os.path.splitext(t["name"])[1][1:].upper()[:4] or "FILE"
        ext_bg = {"PDF": "rgba(220,38,38,0.14)", "PNG": "rgba(124,58,237,0.14)", "JPG": "rgba(124,58,237,0.14)",
                  "JPEG": "rgba(124,58,237,0.14)", "ZIP": "rgba(217,119,6,0.16)", "RAR": "rgba(217,119,6,0.16)"}.get(
            ext, "rgba(0,104,255,0.13)")
        ext_fg = {"PDF": "#dc2626", "PNG": "#7c3aed", "JPG": "#7c3aed", "JPEG": "#7c3aed",
                  "ZIP": "#b45309", "RAR": "#b45309"}.get(ext, "#0068ff")
        self.icon = label(ext)
        self.icon.setFixedSize(48, 48)
        self.icon.setAlignment(Qt.AlignCenter)
        self.icon.setStyleSheet(f"background: {ext_bg}; color: {ext_fg}; border-radius: 10px; font-weight: 700; font-size: 9pt;")
        h.addWidget(self.icon, 0, Qt.AlignTop)
        mid = QVBoxLayout()
        mid.setSpacing(4)
        top = QHBoxLayout()
        self.name = plain_label(t["name"])
        self.name.setStyleSheet("font-weight: 700; font-size: 10.5pt;")
        self.pct = label("", "pct")
        top.addWidget(self.name, 1)
        top.addWidget(self.pct)
        mid.addLayout(top)
        self.sub = plain_label("", "muted")
        mid.addWidget(self.sub)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 1000)
        mid.addWidget(self.bar)
        self.speed = label("", "small")
        self.speed.setAlignment(Qt.AlignRight)
        mid.addWidget(self.speed)
        self.thumb = label()
        self.thumb.hide()
        mid.addWidget(self.thumb)
        h.addLayout(mid, 1)
        self.btns = QVBoxLayout()
        self.accept_btn = button("Nhận", "primary")
        self.cancel_btn = button("Hủy")
        self.folder_btn = button("Mở thư mục")
        for b in (self.accept_btn, self.cancel_btn, self.folder_btn):
            self.btns.addWidget(b)
        h.addLayout(self.btns)
        self.accept_btn.clicked.connect(lambda: filetransfer.answer_offer(self.t["id"], True))
        self.cancel_btn.clicked.connect(self._cancel)
        self.folder_btn.clicked.connect(lambda: open_folder(self.t.get("path")))
        self.update_t(t)

    def _cancel(self):
        if self.t["status"] == "offered":
            filetransfer.answer_offer(self.t["id"], False)
        else:
            filetransfer.cancel(self.t["id"])

    def update_t(self, t):
        self.t.update(t)
        t = self.t
        size, done, st = t["size"], t["done"] or 0, t["status"]
        frac = 1.0 if size == 0 and st == "completed" else (done / size if size else 0.0)
        verb = "Nhận từ" if t["dir"] == "in" else "Gửi đến"
        sub = f"{verb} {self.who} • {filetransfer.human_size(size)}" if self.who else filetransfer.human_size(size)
        missing = st == "completed" and t.get("path") and not os.path.exists(t["path"])
        self.sub.setText(f"{sub} • {status_text(t)}" + (" • file đã bị xóa/di chuyển" if missing else ""))
        self.pct.setText(f"{int(frac * 100)}%")
        self.bar.setValue(int(frac * 1000))
        self.bar.setProperty("done", st == "completed")
        self.bar.setProperty("failed", st in ("failed", "rejected", "cancelled"))
        repolish(self.bar)
        self.pct.setProperty("role", {"completed": "pct_ok", "failed": "pct_bad", "rejected": "pct_bad",
                                      "cancelled": "pct_bad"}.get(st, "pct"))
        repolish(self.pct)
        if st == "transferring" and t.get("speed"):
            self.speed.setText(f"{filetransfer.human_size(int(t['speed']))}/s • {eta_text(t)}")
        else:
            self.speed.setText(status_text(t) if st not in ACTIVE else "")
        self.accept_btn.setVisible(st == "offered")
        self.cancel_btn.setVisible(st in ACTIVE)
        self.cancel_btn.setText("Từ chối" if st == "offered" else "Hủy")
        self.folder_btn.setVisible(st == "completed" and not missing)
        if self.preview and st == "completed" and t["dir"] == "in" and not self._preview_done and not missing:
            self._preview_done = True
            pm = safe_preview(t["path"])
            if pm is not None:
                self.thumb.setPixmap(pm)
                self.thumb.show()


class TransferPage(QWidget):
    FILTERS = (("Tất cả", None), ("Đang truyền", ACTIVE), ("Hoàn thành", ("completed",)),
               ("Lỗi", ("failed", "rejected", "cancelled", "unconfirmed")))

    def __init__(self, main):
        super().__init__()
        self.main, self.rows, self.filter = main, {}, None
        self.setObjectName("page")
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 24, 28, 20)
        pick = button("+ Chọn file", "primary")
        pick.clicked.connect(self.pick_and_send)
        v.addLayout(page_header("Trung tâm truyền file", "Quản lý các phiên gửi và nhận độc lập với chat.", pick))
        v.addSpacing(10)
        m = QHBoxLayout()
        self.m_active = Metric("Đang truyền", "file")
        self.m_done = Metric("Hoàn thành", "file", "Trong lịch sử gần đây")
        self.m_speed = Metric("Tổng tốc độ", "MB/s", "Mẫu đo tức thời")
        for w in (self.m_active, self.m_done, self.m_speed):
            m.addWidget(w)
        v.addLayout(m)
        v.addSpacing(10)

        box = card()
        bv = QVBoxLayout(box)
        bv.setContentsMargins(18, 14, 18, 14)
        bv.addWidget(label("Hoạt động truyền file", "h2"))
        chips = QHBoxLayout()
        group = QButtonGroup(self)
        for i, (text, statuses) in enumerate(self.FILTERS):
            b = button(text, "utab")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _=False, s=statuses: self.set_filter(s))
            group.addButton(b)
            chips.addWidget(b)
        chips.addStretch()
        self.folder = button("Mở thư mục nhận")
        self.folder.clicked.connect(lambda: open_folder(self._download_dir()))
        chips.addWidget(self.folder)
        bv.addLayout(chips)
        self.empty = label("Chưa có phiên truyền file nào. Bấm “+ Chọn file” hoặc kéo thả file vào cuộc trò chuyện.",
                           "muted", wrap=True)
        bv.addWidget(self.empty)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        inner.setObjectName("page")
        self.list = QVBoxLayout(inner)
        self.list.setContentsMargins(0, 0, 6, 0)
        self.list.addStretch()
        scroll.setWidget(inner)
        bv.addWidget(scroll, 1)
        v.addWidget(box, 1)
        self.load()

    def _download_dir(self):
        with state.lock:
            folder = state.download_dir
        os.makedirs(folder, exist_ok=True)
        return folder

    def load(self):
        owner = self.main.owner
        try:
            history = storage.load_transfers(owner, limit=200)
        except storage.StorageError:
            history = []
        for t in history:
            self.upsert(t)
        self.refresh_metrics()

    def upsert(self, t):
        with state.lock:                           # trạng thái trực tiếp mới hơn DB
            live = state.transfers.get(t["id"])
            if live is not None:
                t = dict(t, done=live["done"], status=live["status"], speed=live["speed"], path=live["path"])
        row = self.rows.get(t["id"])
        if row is None:
            row = self.rows[t["id"]] = TransferRow(t, peer_name(t["peer_id"], self.main.owner))
            self.list.insertWidget(0, row)          # mới nhất lên đầu
        else:
            row.update_t(t)
        row.setVisible(self.filter is None or row.t["status"] in self.filter)
        self.empty.setVisible(not self.rows)

    def set_filter(self, statuses):
        self.filter = statuses
        for row in self.rows.values():
            row.setVisible(statuses is None or row.t["status"] in statuses)

    def refresh_metrics(self):
        ts = [r.t for r in self.rows.values()]
        active = [t for t in ts if t["status"] in ACTIVE]
        sending = sum(1 for t in active if t["dir"] == "out")
        self.m_active.set(str(len(active)), hint=f"{sending} gửi • {len(active) - sending} nhận")
        self.m_done.set(str(sum(1 for t in ts if t["status"] == "completed")))
        speed = sum(t.get("speed") or 0 for t in active if t["status"] == "transferring")
        self.m_speed.set(f"{speed / 1024 / 1024:.1f}")

    def on_event(self, kind, data):
        if kind == "transfer_updated":
            self.upsert(data["transfer"])
            self.refresh_metrics()

    def pick_and_send(self, peer_id=None):
        peers = discovery.list_peers()
        if not peer_id:
            if not peers:
                QMessageBox.information(self, "Gửi file", "Chưa có ai online trong LAN.")
                return
            names = [f"{p['name']} ({p['ip']}:{p['port']})" for p in peers]
            choice, ok = QInputDialog.getItem(self, "Gửi file", "Gửi cho:", names, 0, False)
            if not ok:
                return
            peer_id = peers[names.index(choice)]["user_id"]
        paths, _ = QFileDialog.getOpenFileNames(self, "Chọn file để gửi")
        send_files(self, peer_id, paths)


def send_files(parent, peer_id, paths):
    """Gửi nhiều file; lỗi kiểm tra ngay (file không tồn tại, offline...) báo bằng hộp thoại."""
    errors = []
    for p in paths:
        try:
            filetransfer.send_file(peer_id, p)
        except ValueError as exc:
            errors.append(str(exc))
    if errors:
        QMessageBox.warning(parent, "Không gửi được", "\n".join(errors))
