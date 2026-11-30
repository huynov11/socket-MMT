"""gui_inspector.py - Protocol Inspector (mockup 06-inspector): bảng frame ứng dụng TX/RX + chi tiết hex."""
import time

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QHBoxLayout, QHeaderView,
                               QLineEdit, QSplitter, QTableView, QVBoxLayout, QWidget)

import gui_theme
import inspector
import state
from gui_widgets import button, card, label, page_header

COLUMNS = ("TIME", "TRANSPORT", "DIR", "PEER / ENDPOINT", "FRAME", "BYTES", "PREVIEW")


def preview(ev):
    text = ev["text"].replace("\r", "␍").replace("\n", "␊")
    return text + (f" … (+{ev['hidden']} B ẩn)" if ev["hidden"] else "")


class EventModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.all, self.rows = [], []
        self.transport, self.direction, self.query = None, None, ""

    def match(self, ev):
        if self.transport and ev["transport"] != self.transport:
            return False
        if self.direction and ev["dir"] != self.direction:
            return False
        q = self.query
        return not q or q in ev["peer"].lower() or q in ev["type"].lower() or q in ev["text"].lower()

    def set_filter(self, **kw):
        self.__dict__.update(kw)
        self.beginResetModel()
        self.rows = [e for e in self.all if self.match(e)]
        self.endResetModel()

    def reset(self, events):
        self.beginResetModel()
        self.all = list(events)
        self.rows = [e for e in self.all if self.match(e)]
        self.endResetModel()

    def append(self, events):
        self.all.extend(events)
        over = len(self.all) - state.MAX_INSPECTOR_EVENTS
        if over > 0:                                     # giữ cùng giới hạn với bộ đệm của inspector
            del self.all[:over]
            self.reset(self.all)
            return
        new = [e for e in events if self.match(e)]
        if new:
            n = len(self.rows)
            self.beginInsertRows(QModelIndex(), n, n + len(new) - 1)
            self.rows.extend(new)
            self.endInsertRows()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return COLUMNS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        ev = self.rows[index.row()]
        col = index.column()
        if role == Qt.DisplayRole:
            if col == 0:
                return time.strftime("%H:%M:%S", time.localtime(ev["t"])) + f".{int(ev['t'] * 1000) % 1000:03d}"
            return (None, ev["transport"], ev["dir"], ev["peer"], ev["type"], str(ev["total"]), preview(ev))[col]
        if role == Qt.ForegroundRole:
            c = gui_theme.C
            if col == 1:
                return QColor(c["tcp"] if ev["transport"] == "TCP" else c["udp"])
            if col == 2 and ev["dir"] == "TX":
                return QColor(c["tx"])
        return None


class InspectorPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main, self.paused, self.pending = main, False, []
        self.setObjectName("page")
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 24, 28, 20)
        self.b_pause = button("Tạm dừng")
        self.b_pause.setCheckable(True)
        b_clear = button("Xóa")
        v.addLayout(page_header("Protocol Inspector",
                                "Quan sát frame tầng ứng dụng (trước mã hóa TLS), không phải packet capture.",
                                self.b_pause, b_clear))
        v.addSpacing(6)

        bar = card()
        bh = QHBoxLayout(bar)
        bh.setContentsMargins(12, 8, 12, 8)
        group = QButtonGroup(self)
        for i, (text, value) in enumerate((("All", None), ("TCP", "TCP"), ("UDP", "UDP"))):
            b = button(text, "chip")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _=False, t=value: self.model.set_filter(transport=t))
            group.addButton(b)
            bh.addWidget(b)
        self.dir = QComboBox()
        self.dir.addItem("TX + RX", None)
        self.dir.addItem("Chỉ TX", "TX")
        self.dir.addItem("Chỉ RX", "RX")
        bh.addWidget(self.dir)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm theo peer, loại frame, nội dung…")
        self.search.setClearButtonEnabled(True)
        bh.addWidget(self.search, 1)
        self.show_payload = QCheckBox("Hiện nội dung tin (debug)")
        self.show_payload.setChecked(inspector.show_payload)
        bh.addWidget(self.show_payload)
        v.addWidget(bar)

        self.model = EventModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        hdr = self.table.horizontalHeader()
        for i, w in enumerate((110, 90, 50, 170, 120, 60)):
            hdr.resizeSection(i, w)
        hdr.setSectionResizeMode(len(COLUMNS) - 1, QHeaderView.Stretch)
        split = QSplitter(Qt.Vertical)
        top_box = QWidget()
        tv = QVBoxLayout(top_box)
        tv.setContentsMargins(0, 0, 0, 4)
        tv.setSpacing(4)
        tv.addWidget(self.table, 1)
        self.count = label("", "small")
        tv.addWidget(self.count)
        split.addWidget(top_box)

        detail = card()
        dv = QVBoxLayout(detail)
        dv.setContentsMargins(18, 12, 18, 12)
        dv.addWidget(label("Chi tiết frame đã chọn", "h2"))
        self.d_title = label("Chọn 1 dòng để xem header / payload / hex.", "muted")
        self.d_title.setTextFormat(Qt.PlainText)
        dv.addWidget(self.d_title)
        cols = QHBoxLayout()
        left, right = QVBoxLayout(), QVBoxLayout()
        left.addWidget(label("Raw bytes (UTF-8)", "muted"))
        self.d_raw = label("", wrap=True)
        self.d_raw.setTextFormat(Qt.PlainText)
        self.d_raw.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.d_raw.setStyleSheet("font-size: 11.5pt; font-weight: 700;")
        left.addWidget(self.d_raw)
        self.d_len = label("", "muted")
        left.addWidget(self.d_len)
        left.addStretch()
        right.addWidget(label("HEX preview", "muted"))
        self.d_hex = label("", wrap=True)
        self.d_hex.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.d_hex.setFont(QFont("Consolas", 10))
        right.addWidget(self.d_hex)
        self.d_note = label("", "warn", wrap=True)
        right.addWidget(self.d_note)
        right.addStretch()
        cols.addLayout(left, 1)
        cols.addLayout(right, 1)
        dv.addLayout(cols)
        split.addWidget(detail)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        v.addWidget(split, 1)

        self.flush_timer = QTimer(self, interval=200)          # gom sự kiện, không vẽ lại mỗi frame
        self.flush_timer.timeout.connect(self.flush)
        self.flush_timer.start()
        self.b_pause.toggled.connect(self._on_pause)
        b_clear.clicked.connect(self.clear)
        self.dir.currentIndexChanged.connect(lambda: self.model.set_filter(direction=self.dir.currentData()))
        self.search.textChanged.connect(lambda t: self.model.set_filter(query=t.strip().lower()))
        self.show_payload.toggled.connect(self._on_payload)
        self.table.selectionModel().currentRowChanged.connect(self._on_row)
        self.model.reset(inspector.snapshot())
        self._count()

    def _on_pause(self, on):
        """Tạm dừng chỉ dừng cập nhật bảng; chat và bộ ghi của inspector vẫn chạy bình thường."""
        self.paused = on
        self.b_pause.setText("Tiếp tục" if on else "Tạm dừng")
        if not on:
            self.pending.clear()
            self.model.reset(inspector.snapshot())
            self._count()

    def _on_payload(self, on):
        inspector.show_payload = on
        self.main.app.save_setting("show_payload", "1" if on else "0")

    def clear(self):
        inspector.clear()
        self.pending.clear()
        self.model.reset([])
        self._show(None)
        self._count()

    def on_event(self, kind, data):
        if kind == "protocol_event" and not self.paused:
            self.pending.append(data["event"])

    def flush(self):
        if not self.pending or self.paused:
            return
        events, self.pending = self.pending, []
        sb = self.table.verticalScrollBar()
        at_bottom = sb.value() >= sb.maximum() - 4
        self.model.append(events)
        if at_bottom:
            self.table.scrollToBottom()
        self._count()

    def _count(self):
        self.count.setText(f"{len(self.model.rows)} / {len(self.model.all)} frame (tối đa "
                           f"{state.MAX_INSPECTOR_EVENTS}) • đã bỏ {inspector.dropped} frame cũ • "
                           "byte file và gói âm thanh không được ghi")

    def _on_row(self, cur, _prev):
        self._show(self.model.rows[cur.row()] if cur.isValid() and cur.row() < len(self.model.rows) else None)

    def _show(self, ev):
        if ev is None:
            self.d_title.setText("Chọn 1 dòng để xem header / payload / hex.")
            for w in (self.d_raw, self.d_hex, self.d_len, self.d_note):
                w.setText("")
            return
        self.d_title.setText(f"{ev['type']} • {ev['transport']} • {ev['dir']} • {ev['peer']}")
        self.d_raw.setText(ev["text"])
        self.d_hex.setText(ev["hex"].upper())
        self.d_len.setText(f"Header: {ev['header_len']} B  •  Payload: {ev['payload_len']} B  •  "
                           f"Total: {ev['total']} B")
        self.d_note.setText(f"Ẩn {ev['hidden']} byte nội dung. Bật “Hiện nội dung tin” để xem "
                            f"(tối đa {inspector.PREVIEW} byte, chỉ nên bật khi debug)." if ev["hidden"] else "")

    def shutdown(self):
        self.flush_timer.stop()
