"""gui_monitor.py - Network Monitor (mockup 05-monitor): RTT, biến động RTT, % probe timeout, thông lượng."""
import collections

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QVBoxLayout, QWidget

import chat
import discovery
import gui_app
import secure
from gui_widgets import LineChart, Metric, button, card, fmt_bps, label, page_header, repolish

HISTORY = 60          # số mẫu (giây) trên biểu đồ


class MonitorPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main, self.paused = main, False
        self.hist = {}                       # peer_id -> deque mẫu
        self.setObjectName("page")
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 24, 28, 20)
        self.sec_pill = label("TLS 1.3" if secure.enabled() else "Không mã hóa")
        self.sec_pill.setObjectName("secPill")
        self.sec_pill.setProperty("insecure", not secure.enabled())
        repolish(self.sec_pill)
        self.peer = QComboBox()
        self.peer.setMinimumWidth(240)
        self.pause = button("Tạm dừng")
        self.pause.setCheckable(True)
        v.addLayout(page_header("Network Monitor", "Theo dõi chất lượng kết nối giữa các peer.",
                                self.sec_pill, self.peer, self.pause))
        v.addSpacing(8)
        m = QHBoxLayout()
        self.m_rtt = Metric("RTT", "ms", "PING2/PONG2")
        self.m_thr = Metric("Throughput", "", "Payload nhận")
        self.m_var = Metric("RTT variation", "ms", "Cửa sổ 20 mẫu")
        self.m_to = Metric("Probe timeout", "%", "Probe quá 3 s")
        for w in (self.m_rtt, self.m_thr, self.m_var, self.m_to):
            m.addWidget(w)
        v.addLayout(m)
        self.charts = []
        for title, sub, unit in (("RTT theo thời gian", "1 mẫu / giây • ms", "ms"),
                                 ("Thông lượng", "Payload ứng dụng (tin nhắn + file) • Mb/s", "Mb/s")):
            box = card()
            bv = QVBoxLayout(box)
            bv.setContentsMargins(18, 12, 18, 12)
            bv.addWidget(label(title, "h2"))
            bv.addWidget(label(sub, "muted"))
            chart = LineChart(unit)
            bv.addWidget(chart, 1)
            self.charts.append(chart)
            v.addWidget(box, 1)
        self.note = label("Đo ở tầng ứng dụng: RTT = thời gian PING2 → PONG2 trên kết nối chat, thông lượng = byte "
                          "payload / thời gian (không gồm header TCP/IP). Không phải số đo của hệ điều hành.",
                          "small", wrap=True)
        v.addWidget(self.note)
        self.peer.currentIndexChanged.connect(self._on_peer)
        self.pause.toggled.connect(self._on_pause)
        self.refresh_peers()
        self.redraw()

    def selected(self):
        return self.peer.currentData()

    def refresh_peers(self):
        cur = self.selected()
        self.peer.blockSignals(True)
        self.peer.clear()
        for p in discovery.list_peers():
            self.peer.addItem(f"Peer: {p['name']} ({p['ip']}:{p['port']})", p["user_id"])
        if self.peer.count() == 0:
            self.peer.addItem("Chưa có peer online", None)
        i = self.peer.findData(cur) if cur else -1
        self.peer.setCurrentIndex(max(0, i))
        self.peer.blockSignals(False)
        if self.selected() != cur:
            self._on_peer()

    def _on_peer(self, *_):
        pid = self.selected()
        if self.isVisible() and pid and chat.get_conn(pid) is None:
            gui_app.run_bg(chat.open_chat, pid)     # monitor chỉ đo được khi đã có kết nối chat
        self.redraw()

    def _on_pause(self, on):
        self.paused = on
        self.pause.setText("Tiếp tục" if on else "Tạm dừng")
        if not on:
            self.redraw()

    def on_event(self, kind, data):
        if kind in ("peer_online", "peer_offline", "peer_updated"):
            self.refresh_peers()
        elif kind == "monitor_sample":
            s = data["sample"]
            self.hist.setdefault(s["peer_id"], collections.deque(maxlen=HISTORY)).append(s)
            if s["peer_id"] == self.selected() and not self.paused and self.isVisible():
                self.redraw()
        elif kind == "connection_changed" and data["state"] == "closed":
            self.hist.pop(data["peer_id"], None)
            if data["peer_id"] == self.selected():
                self.redraw()

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh_peers()
        self._on_peer()

    def redraw(self):
        pid = self.selected()
        samples = list(self.hist.get(pid, ()))
        last = samples[-1] if samples else None
        connected = pid is not None and chat.get_conn(pid) is not None

        def num(v, fmt="{:.1f}"):
            return "N/A" if v is None else fmt.format(v)

        if last is None:
            for w in (self.m_rtt, self.m_var, self.m_to, self.m_thr):
                w.set("N/A")
            self.m_rtt.set("N/A", hint="Đang kết nối…" if pid and not connected else "Chưa có mẫu")
        else:
            stale = last["stale"]
            rtt = None if stale else last["rtt_ms"]
            self.m_rtt.set(num(rtt, "{:.2f}" if rtt is not None and rtt < 10 else "{:.1f}"),
                           hint="Mất phản hồi PONG2" if stale else f"TB {num(last['rtt_avg'])} ms • PING2/PONG2")
            self.m_var.set(num(last["rtt_var"], "{:.2f}"))
            self.m_to.set(num(last["timeout_pct"], "{:.0f}"))
            rx = fmt_bps(last["rx_bps"]).split(" ")
            self.m_thr.set(rx[0], rx[1] if len(rx) > 1 else "",
                           hint=f"Nhận • gửi {fmt_bps(last['tx_bps'])}")
        rtt = [None if s["stale"] else s["rtt_ms"] for s in samples]
        self.charts[0].set_series([("RTT (ms)", "primary", rtt)])
        mb = lambda v: None if v is None else v / 1e6
        self.charts[1].set_series([("Nhận (Mb/s)", "success", [mb(s["rx_bps"]) for s in samples]),
                                   ("Gửi (Mb/s)", "tx", [mb(s["tx_bps"]) for s in samples])])
