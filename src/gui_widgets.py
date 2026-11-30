"""gui_widgets.py - Widget dùng chung cho giao diện Hybrid Zalo + Telegram."""
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import gui_theme

_AVATAR_COLORS = ("#0068ff", "#7c3aed", "#0891b2", "#d97706", "#059669", "#db2777", "#4f46e5")


def label(text="", role=None, wrap=False):
    w = QLabel(text)
    if role:
        w.setProperty("role", role)
    w.setWordWrap(wrap)
    return w


def plain_label(text="", role=None, wrap=False):
    """Nhãn văn bản thuần (Qt.PlainText) — bắt buộc dùng cho mọi nội dung từ mạng."""
    w = label(text, role, wrap)
    w.setTextFormat(Qt.PlainText)
    return w


def button(text, kind=None, tip=None):
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def card():
    f = QFrame()
    f.setProperty("card", True)
    return f


def repolish(w):
    """Áp lại stylesheet sau khi đổi property."""
    w.style().unpolish(w)
    w.style().polish(w)


def vector_icon(name, color=None, size=20):
    """Vẽ icon vector đơn sắc sắc nét (không dùng emoji)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color or gui_theme.C["text"]), max(1.7, size / 11.5), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    s = float(size)
    if name == "chat":
        path = QPainterPath()
        path.addRoundedRect(QRectF(s * 0.14, s * 0.16, s * 0.72, s * 0.54), s * 0.16, s * 0.16)
        p.drawPath(path)
        p.drawLine(QPointF(s * 0.28, s * 0.70), QPointF(s * 0.20, s * 0.86))
        p.drawLine(QPointF(s * 0.20, s * 0.86), QPointF(s * 0.44, s * 0.70))
    elif name == "transfer":
        p.drawLine(QPointF(s * 0.30, s * 0.78), QPointF(s * 0.30, s * 0.22))
        p.drawLine(QPointF(s * 0.18, s * 0.34), QPointF(s * 0.30, s * 0.22))
        p.drawLine(QPointF(s * 0.42, s * 0.34), QPointF(s * 0.30, s * 0.22))
        p.drawLine(QPointF(s * 0.70, s * 0.22), QPointF(s * 0.70, s * 0.78))
        p.drawLine(QPointF(s * 0.58, s * 0.66), QPointF(s * 0.70, s * 0.78))
        p.drawLine(QPointF(s * 0.82, s * 0.66), QPointF(s * 0.70, s * 0.78))
    elif name == "monitor":
        path = QPainterPath()
        path.moveTo(s * 0.12, s * 0.54)
        path.lineTo(s * 0.30, s * 0.54)
        path.lineTo(s * 0.42, s * 0.22)
        path.lineTo(s * 0.58, s * 0.78)
        path.lineTo(s * 0.70, s * 0.54)
        path.lineTo(s * 0.88, s * 0.54)
        p.drawPath(path)
    elif name == "inspector":
        p.drawEllipse(QRectF(s * 0.16, s * 0.16, s * 0.48, s * 0.48))
        p.drawLine(QPointF(s * 0.58, s * 0.58), QPointF(s * 0.84, s * 0.84))
    elif name == "settings":
        p.drawEllipse(QRectF(s * 0.33, s * 0.33, s * 0.34, s * 0.34))
        for dx, dy in ((0, -0.34), (0, 0.34), (-0.34, 0), (0.34, 0), (-0.24, -0.24), (0.24, 0.24), (-0.24, 0.24), (0.24, -0.24)):
            p.drawLine(QPointF(s * (0.5 + dx * 0.70), s * (0.5 + dy * 0.70)), QPointF(s * (0.5 + dx), s * (0.5 + dy)))
    elif name in ("shield", "shield_off"):
        path = QPainterPath()
        path.moveTo(s * 0.50, s * 0.14)
        path.lineTo(s * 0.82, s * 0.26)
        path.lineTo(s * 0.82, s * 0.52)
        path.quadTo(s * 0.82, s * 0.76, s * 0.50, s * 0.88)
        path.quadTo(s * 0.18, s * 0.76, s * 0.18, s * 0.52)
        path.lineTo(s * 0.18, s * 0.26)
        path.closeSubpath()
        p.drawPath(path)
        if name == "shield":
            p.drawLine(QPointF(s * 0.36, s * 0.52), QPointF(s * 0.46, s * 0.62))
            p.drawLine(QPointF(s * 0.46, s * 0.62), QPointF(s * 0.66, s * 0.40))
        else:
            p.drawLine(QPointF(s * 0.50, s * 0.36), QPointF(s * 0.50, s * 0.56))
            p.drawPoint(QPointF(s * 0.50, s * 0.67))
    elif name == "phone":
        path = QPainterPath()
        path.moveTo(s * 0.28, s * 0.18)
        path.lineTo(s * 0.40, s * 0.18)
        path.lineTo(s * 0.44, s * 0.36)
        path.lineTo(s * 0.34, s * 0.44)
        path.quadTo(s * 0.42, s * 0.60, s * 0.56, s * 0.66)
        path.lineTo(s * 0.64, s * 0.56)
        path.lineTo(s * 0.82, s * 0.60)
        path.lineTo(s * 0.82, s * 0.72)
        path.quadTo(s * 0.80, s * 0.84, s * 0.66, s * 0.82)
        path.quadTo(s * 0.24, s * 0.74, s * 0.18, s * 0.34)
        path.quadTo(s * 0.16, s * 0.20, s * 0.28, s * 0.18)
        p.drawPath(path)
    elif name == "paperclip":
        path = QPainterPath()
        path.moveTo(s * 0.68, s * 0.32)
        path.lineTo(s * 0.36, s * 0.64)
        path.quadTo(s * 0.24, s * 0.76, s * 0.36, s * 0.84)
        path.quadTo(s * 0.48, s * 0.90, s * 0.58, s * 0.78)
        path.lineTo(s * 0.80, s * 0.56)
        path.quadTo(s * 0.92, s * 0.42, s * 0.78, s * 0.26)
        path.quadTo(s * 0.64, s * 0.12, s * 0.48, s * 0.26)
        path.lineTo(s * 0.26, s * 0.48)
        p.drawPath(path)
    elif name == "send":
        path = QPainterPath()
        path.moveTo(s * 0.18, s * 0.22)
        path.lineTo(s * 0.86, s * 0.50)
        path.lineTo(s * 0.18, s * 0.78)
        path.lineTo(s * 0.32, s * 0.50)
        path.closeSubpath()
        p.setBrush(QColor(color or "#ffffff"))
        p.drawPath(path)
    elif name == "info":
        p.drawRect(QRectF(s * 0.16, s * 0.20, s * 0.68, s * 0.60))
        p.drawLine(QPointF(s * 0.60, s * 0.20), QPointF(s * 0.60, s * 0.80))
    elif name == "sun":
        p.drawEllipse(QRectF(s * 0.32, s * 0.32, s * 0.36, s * 0.36))
        for dx, dy in ((0, -0.34), (0, 0.34), (-0.34, 0), (0.34, 0), (-0.24, -0.24), (0.24, 0.24), (-0.24, 0.24), (0.24, -0.24)):
            p.drawLine(QPointF(s * (0.5 + dx * 0.76), s * (0.5 + dy * 0.76)), QPointF(s * (0.5 + dx), s * (0.5 + dy)))
    elif name == "moon":
        path = QPainterPath()
        path.moveTo(s * 0.64, s * 0.18)
        path.quadTo(s * 0.22, s * 0.22, s * 0.24, s * 0.56)
        path.quadTo(s * 0.26, s * 0.84, s * 0.66, s * 0.82)
        path.quadTo(s * 0.44, s * 0.72, s * 0.46, s * 0.48)
        path.quadTo(s * 0.48, s * 0.28, s * 0.64, s * 0.18)
        p.drawPath(path)
    elif name == "file":
        path = QPainterPath()
        path.moveTo(s * 0.24, s * 0.16)
        path.lineTo(s * 0.58, s * 0.16)
        path.lineTo(s * 0.76, s * 0.34)
        path.lineTo(s * 0.76, s * 0.84)
        path.lineTo(s * 0.24, s * 0.84)
        path.closeSubpath()
        p.drawPath(path)
    p.end()
    return QIcon(pm)


class ChatCanvas(QWidget):
    """Nền vùng chat có họa tiết chấm hình học chìm nhẹ kiểu Telegram Desktop."""

    def paintEvent(self, _):
        c = gui_theme.C
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(c["canvas"]))
        p.setRenderHint(QPainter.Antialiasing)
        dot_c = QColor(c["canvas_dot"])
        p.setPen(Qt.NoPen)
        p.setBrush(dot_c)
        step = 28
        w, h = self.width(), self.height()
        for row, y in enumerate(range(12, h, step)):
            offset = (step // 2) if (row % 2) else 0
            for x in range(12 + offset, w, step):
                p.drawEllipse(QPointF(x, y), 1.4, 1.4)


def initials(name):
    parts = [p for p in name.split() if p]
    if not parts:
        return "?"
    return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper()


def color_for(key):
    return _AVATAR_COLORS[sum(map(ord, key or "?")) % len(_AVATAR_COLORS)]


def fmt_time(ts):
    return time.strftime("%H:%M", time.localtime(ts))


def fmt_day(ts):
    d = time.localtime(ts)
    if time.strftime("%Y%m%d", d) == time.strftime("%Y%m%d"):
        return "Hôm nay"
    return time.strftime("%d/%m/%Y", d)


def fmt_bps(bps):
    if bps is None:
        return "N/A"
    for unit, k in (("Gb/s", 1e9), ("Mb/s", 1e6), ("kb/s", 1e3)):
        if bps >= k:
            return f"{bps / k:.1f} {unit}"
    return f"{bps:.0f} b/s"


def fmt_duration(sec):
    sec = int(max(0, sec))
    return f"{sec // 3600:02d}:{sec // 60 % 60:02d}:{sec % 60:02d}"


class Avatar(QWidget):
    """Ảnh đại diện tròn: ảnh cục bộ nếu có, không thì chữ cái đầu trên nền màu theo user_id."""

    def __init__(self, name="?", key="", size=40, dot=None, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.name, self.key, self.size_, self.dot, self.pixmap = name, key, size, dot, None

    def set(self, name=None, key=None, dot=None, image=None):
        if name is not None:
            self.name = name
        if key is not None:
            self.key = key
        self.dot = dot
        self.pixmap = None
        if image:
            pm = QPixmap(image)
            if not pm.isNull():
                self.pixmap = pm.scaled(self.size_, self.size_, Qt.KeepAspectRatioByExpanding,
                                        Qt.SmoothTransformation)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.size_
        path = QPainterPath()
        path.addEllipse(QRectF(0, 0, s, s))
        if self.pixmap:
            p.setClipPath(path)
            p.drawPixmap(0, 0, self.pixmap)
            p.setClipping(False)
        else:
            p.fillPath(path, QColor(color_for(self.key or self.name)))
            f = QFont(self.font())
            f.setBold(True)
            f.setPixelSize(int(s * 0.38))
            p.setFont(f)
            p.setPen(QColor("white"))
            p.drawText(QRectF(0, 0, s, s), Qt.AlignCenter, initials(self.name))
        if self.dot:
            r = max(10, s // 4)
            p.setPen(QPen(QColor(gui_theme.C["panel"]), 2.2))
            p.setBrush(QColor(gui_theme.C[self.dot]))
            p.drawEllipse(QRectF(s - r - 1, s - r - 1, r, r))


class LineChart(QWidget):
    """Biểu đồ streaming area chart vẽ tay."""

    def __init__(self, unit="", parent=None):
        super().__init__(parent)
        self.unit, self.series, self.interval = unit, [], 1.0
        self.setMinimumHeight(150)

    def set_series(self, series, interval=1.0):
        self.series, self.interval = series, interval
        self.update()

    def paintEvent(self, _):
        c = gui_theme.C
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left, right, top, bottom = 48, 12, 20, 22
        w, h = self.width() - left - right, self.height() - top - bottom
        if w < 20 or h < 20:
            return
        values = [v for _, _, vs in self.series for v in vs if v is not None]
        vmax = max(values) if values else 0
        nice = 1.0
        while nice < vmax * 1.15:
            nice *= 2 if str(nice)[0] in "15" else 2.5
        if vmax == 0:
            nice = 1.0
        p.setFont(QFont(self.font().family(), 8))
        grid_pen = QPen(QColor(c["border"]), 1, Qt.DashLine)
        for i in range(5):
            y = top + h - h * i / 4
            p.setPen(grid_pen)
            p.drawLine(QPointF(left, y), QPointF(left + w, y))
            p.setPen(QColor(c["muted"]))
            p.drawText(QRectF(0, y - 8, left - 6, 16), Qt.AlignRight | Qt.AlignVCenter, f"{nice * i / 4:g}")
        n = max((len(vs) for _, _, vs in self.series), default=0)
        if n:
            span = (n - 1) * self.interval
            p.drawText(QRectF(left - 20, top + h + 4, 60, 16), Qt.AlignLeft, f"-{span:.0f}s")
            p.drawText(QRectF(left + w - 60, top + h + 4, 60, 16), Qt.AlignRight, "bây giờ")
        legend_x = left + 4
        for idx, (label_, token, vs) in enumerate(self.series):
            color = QColor(c[token])
            pts = [(i, v) for i, v in enumerate(vs) if v is not None]
            if len(pts) >= 1:
                step = w / max(1, n - 1)
                line = QPainterPath()
                for j, (i, v) in enumerate(pts):
                    pt = QPointF(left + i * step, top + h - h * min(v, nice) / nice)
                    line.moveTo(pt) if j == 0 else line.lineTo(pt)
                area = QPainterPath(line)
                area.lineTo(QPointF(left + pts[-1][0] * step, top + h))
                area.lineTo(QPointF(left + pts[0][0] * step, top + h))
                fill = QColor(color)
                fill.setAlpha(38)
                p.fillPath(area, QBrush(fill))
                p.setPen(QPen(color, 2.2, Qt.DashLine if idx == 1 else Qt.SolidLine))
                p.drawPath(line)
                last_pt = QPointF(left + pts[-1][0] * step, top + h - h * min(pts[-1][1], nice) / nice)
                p.setBrush(color)
                p.setPen(Qt.NoPen)
                p.drawEllipse(last_pt, 3.2, 3.2)
            p.setPen(color)
            marker = "━━ " if idx == 0 else "┄┄ "
            p.drawText(QRectF(legend_x, 0, 200, 16), Qt.AlignLeft, f"{marker}{label_}")
            legend_x += p.fontMetrics().horizontalAdvance(f"{marker}{label_}") + 18
        if not values:
            p.setPen(QColor(c["muted"]))
            p.drawText(QRectF(left, top, w, h), Qt.AlignCenter, "Chưa có dữ liệu")


class Metric(QFrame):
    """Thẻ số liệu hiện đại có dải màu nhấn bên trái."""

    def __init__(self, title, unit="", hint="", accent="primary"):
        super().__init__()
        self.setProperty("card", True)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 14, 0)
        outer.setSpacing(12)
        stripe = QFrame()
        stripe.setFixedWidth(4)
        stripe.setStyleSheet(f"background: {gui_theme.C.get(accent, '#0068ff')}; border: none; border-radius: 2px;")
        outer.addWidget(stripe)
        v = QVBoxLayout()
        v.setContentsMargins(0, 12, 0, 12)
        v.setSpacing(2)
        v.addWidget(label(title, "muted"))
        row = QHBoxLayout()
        self.value = label("N/A", "big")
        self.unit = label(unit, "muted")
        row.addWidget(self.value)
        row.addStretch()
        row.addWidget(self.unit)
        v.addLayout(row)
        self.hint = label(hint, "small")
        v.addWidget(self.hint)
        outer.addLayout(v, 1)

    def set(self, value, unit=None, hint=None):
        self.value.setText(value)
        if unit is not None:
            self.unit.setText(unit)
        if hint is not None:
            self.hint.setText(hint)


def page_header(title, subtitle, *right):
    row = QHBoxLayout()
    col = QVBoxLayout()
    col.setSpacing(2)
    col.addWidget(label(title, "title"))
    col.addWidget(label(subtitle, "muted"))
    row.addLayout(col)
    row.addStretch()
    for w in right:
        row.addWidget(w, 0, Qt.AlignVCenter)
    return row


def logo_pixmap(size=40):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#0068ff"))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.25, size * 0.25)
    pts = [QPointF(size * 0.28, size * 0.3), QPointF(size * 0.72, size * 0.3), QPointF(size * 0.5, size * 0.72)]
    p.setPen(QPen(QColor("white"), max(1.5, size / 16)))
    for a, b in ((0, 1), (1, 2), (2, 0)):
        p.drawLine(pts[a], pts[b])
    p.setBrush(QColor("white"))
    for pt in pts:
        p.drawEllipse(pt, size * 0.09, size * 0.09)
    p.end()
    return pm
