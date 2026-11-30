"""
voice.py - Gọi thoại 1-1 (scope §7.3, CONTRACT_V2 §4.4).

Báo hiệu (tin cậy) đi trên kết nối chat TCP:
    CALL_OFFER2|cid|udp_port|format|   CALL_ACCEPT2|cid|udp_port|format|
    CALL_REJECT2|cid|reason|   CALL_BUSY2|cid|   CALL_CANCEL2|cid|   CALL_END2|cid|reason|
Âm thanh (thời gian thực, chấp nhận mất gói) đi UDP unicast giữa 2 cổng động, không dùng cổng 9999:
    PCM 16-bit mono 16 kHz, khung 20 ms = 320 mẫu = 640 byte; gói = 30 byte header + 640 byte.

Micro chỉ bật SAU KHI 2 bên đã chấp nhận. Không ghi âm, không lưu âm thanh.
Mất gói -> phát im lặng, không yêu cầu gửi lại. Bộ đệm jitter có giới hạn để độ trễ không tăng mãi.
"""
import array
import math
import queue
import socket
import threading
import time
import uuid

import chat
import events
import protocol
import state
import storage

FRAME_BYTES = state.AUDIO_FRAME * 2
SILENCE = bytes(FRAME_BYTES)
SEQ_MOD = 2 ** 32

_lock = threading.Lock()
_call = None                      # cuộc gọi hiện tại (chỉ 1)
input_device = None               # None = thiết bị mặc định
output_device = None


def _seq_before(a, b):
    """a đứng trước b theo thứ tự vòng (seq quay về 0 sau 2^32)."""
    d = (b - a) % SEQ_MOD
    return 0 < d < SEQ_MOD // 2


class JitterBuffer:
    """Xếp lại gói theo seq, chờ trước JITTER_PREBUFFER khung, tối đa JITTER_MAX khung."""

    def __init__(self, prebuffer=state.JITTER_PREBUFFER, maxlen=state.JITTER_MAX):
        self.prebuffer, self.maxlen = prebuffer, maxlen
        self.buf, self.next, self.playing = {}, None, False
        self.lost = self.late = self.dup = self.played = self.overflow = 0

    def push(self, seq, payload):
        if self.next is not None and _seq_before(seq, self.next):
            self.late += 1                       # tới sau khi đã qua lượt phát
            return
        if seq in self.buf:
            self.dup += 1
            return
        self.buf[seq] = payload
        if self.next is None:
            self.next = seq
        while len(self.buf) > self.maxlen:       # đầy: bỏ khung cũ nhất để không tích độ trễ
            if self.buf.pop(self.next, None) is not None:
                self.overflow += 1
            self.next = (self.next + 1) % SEQ_MOD

    def pop(self):
        """Khung đến lượt phát, hoặc None (= phát im lặng)."""
        if not self.playing:
            if len(self.buf) < self.prebuffer:
                return None
            self.playing = True
        if not self.buf:
            self.playing = False                 # cạn: chờ đệm lại, không đếm mất gói khi peer chỉ đang im
            return None
        if self.next not in self.buf:
            first = min(self.buf, key=lambda s: (s - self.next) % SEQ_MOD)
            if (first - self.next) % SEQ_MOD > self.maxlen:   # nhảy seq lớn (peer gọi lại...): bắt kịp luôn
                self.next = first
        p = self.buf.pop(self.next, None)
        if p is None:
            self.lost += 1
        else:
            self.played += 1
        self.next = (self.next + 1) % SEQ_MOD
        return p

    def __len__(self):
        return len(self.buf)


def level(pcm: bytes) -> float:
    """Mức âm 0..1 (RMS) của 1 khung PCM16."""
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) // 2 * 2])
    if not a:
        return 0.0
    rms = math.sqrt(sum(x * x for x in a) / len(a))
    return min(1.0, rms / 8000)


# =====================================================================
#  Thiết bị âm thanh
# =====================================================================
def available() -> bool:
    try:
        import sounddevice as sd
        sd.check_input_settings(device=input_device, channels=1, dtype="int16", samplerate=state.AUDIO_RATE)
        sd.check_output_settings(device=output_device, channels=1, dtype="int16", samplerate=state.AUDIO_RATE)
        return True
    except Exception:
        return False


def list_devices():
    """([(index, tên) micro], [(index, tên) loa])."""
    try:
        import sounddevice as sd
        devs = sd.query_devices()
    except Exception:
        return [], []
    ins = [(i, d["name"]) for i, d in enumerate(devs) if d["max_input_channels"] > 0]
    outs = [(i, d["name"]) for i, d in enumerate(devs) if d["max_output_channels"] > 0]
    return ins, outs


class SoundDeviceIO:
    """Micro + loa thật qua sounddevice. Callback chỉ đẩy/lấy dữ liệu, không làm I/O mạng."""

    def __init__(self):
        self.streams = []

    def start(self, on_capture, pull):
        import sounddevice as sd

        def cb_in(indata, frames, t, status):
            on_capture(bytes(indata))

        def cb_out(outdata, frames, t, status):
            data = pull()
            outdata[:] = data if len(data) == len(outdata) else bytes(len(outdata))

        common = dict(samplerate=state.AUDIO_RATE, channels=1, dtype="int16", blocksize=state.AUDIO_FRAME)
        self.streams = [sd.RawInputStream(device=input_device, callback=cb_in, **common),
                        sd.RawOutputStream(device=output_device, callback=cb_out, **common)]
        for s in self.streams:
            s.start()

    def stop(self):
        for s in self.streams:
            try:
                s.stop()
                s.close()
            except Exception:
                pass
        self.streams = []


audio_factory = SoundDeviceIO     # test thay bằng IO giả


# =====================================================================
#  Cuộc gọi
# =====================================================================
def _owner():
    with state.lock:
        return state.me["user_id"]


def _info(c):
    return {k: c[k] for k in ("id", "peer_id", "dir", "state", "reason", "mute", "started", "connected")}


def _emit(c):
    events.emit("call_state", call=_info(c))


def current():
    with _lock:
        return _info(_call) if _call else None


def _new(cid, peer_id, direction, st):
    return {"id": cid, "peer_id": peer_id, "dir": direction, "state": st, "reason": None, "mute": False,
            "started": time.time(), "connected": None, "udp": None, "remote": None, "io": None,
            "stop": threading.Event(), "timer": None, "q": queue.Queue(maxsize=10),
            "jb": JitterBuffer(), "jlock": threading.Lock(), "seq": 0, "ts": 0,
            "last_media": time.monotonic(), "lvl_in": 0.0, "lvl_out": 0.0, "sent": 0, "recv": 0, "bad": 0}


def _bind_udp():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("", 0))
    s.settimeout(0.2)
    return s


def _ring_timer(c, action):
    t = threading.Timer(state.CALL_RING_TIMEOUT, action)
    t.daemon = True
    c["timer"] = t
    t.start()


def _save(c, **fields):
    try:
        storage.update_call(_owner(), c["id"], **fields)
    except storage.StorageError as exc:
        events.error("storage", exc)


def call(peer_id) -> str:
    """Gọi peer (chặn tới vài giây nếu phải mở kết nối chat -> GUI dùng run_bg)."""
    global _call
    with _lock:
        if _call is not None:
            raise ValueError("Đang có cuộc gọi khác")
    if not available():
        raise ValueError("Không mở được micro/loa trên máy này")
    if not chat.open_chat(peer_id):
        raise ValueError("Không kết nối được tới người này")
    udp = _bind_udp()
    c = _new(str(uuid.uuid4()), peer_id, "out", "ringing_out")
    c["udp"] = udp
    with _lock:
        if _call is not None:
            udp.close()
            raise ValueError("Đang có cuộc gọi khác")
        _call = c
    try:
        storage.add_call(_owner(), c["id"], peer_id, "out", c["started"])
    except storage.StorageError as exc:
        events.error("storage", exc)
    _emit(c)
    if not chat.send_frame(peer_id, protocol.encode_call_offer(c["id"], udp.getsockname()[1], state.AUDIO_FORMAT)):
        _end(c, "lost")
        raise ValueError("Mất kết nối khi gọi")
    _ring_timer(c, lambda: _timeout_out(c))
    return c["id"]


def _timeout_out(c):
    if c["state"] == "ringing_out":
        chat.send_frame(c["peer_id"], protocol.encode_call_cancel(c["id"]))
        _end(c, "timeout")


def _timeout_in(c):
    if c["state"] == "ringing_in":
        chat.send_frame(c["peer_id"], protocol.encode_call_reject(c["id"], "timeout"))
        _end(c, "timeout")


def on_frame(peer_id, frame):
    """chat.py gọi trên thread receiver khi nhận CALL_*2."""
    global _call
    kind, cid = frame[0], frame[1]
    with _lock:
        c = _call
    if kind == "CALL_OFFER2":
        port, fmt = frame[2], frame[3]
        conn = chat.get_conn(peer_id)
        if c is not None:
            chat.send_frame(peer_id, protocol.encode_call_busy(cid))
            return
        if fmt != state.AUDIO_FORMAT or not available() or conn is None:
            chat.send_frame(peer_id, protocol.encode_call_reject(cid, "unsupported"))
            return
        c = _new(cid, peer_id, "in", "ringing_in")
        c["remote"] = (conn.ip, port)
        with _lock:
            if _call is not None:
                busy = True
            else:
                busy, _call = False, c
        if busy:
            chat.send_frame(peer_id, protocol.encode_call_busy(cid))
            return
        try:
            storage.add_call(_owner(), cid, peer_id, "in", c["started"])
        except storage.StorageError as exc:
            events.error("storage", exc)
        _emit(c)
        _ring_timer(c, lambda: _timeout_in(c))
        return

    if c is None or c["id"] != cid or c["peer_id"] != peer_id:
        return                                    # frame của cuộc gọi cũ: bỏ
    if kind == "CALL_ACCEPT2" and c["state"] == "ringing_out":
        if frame[3] != state.AUDIO_FORMAT:
            chat.send_frame(peer_id, protocol.encode_call_end(cid, "unsupported"))
            _end(c, "unsupported")
            return
        conn = chat.get_conn(peer_id)
        c["remote"] = (conn.ip if conn else None, frame[2])
        _start_media(c)
    elif kind == "CALL_REJECT2":
        _end(c, frame[2])
    elif kind == "CALL_BUSY2":
        _end(c, "busy")
    elif kind == "CALL_CANCEL2":
        _end(c, "cancelled")
    elif kind == "CALL_END2":
        _end(c, frame[2])


def accept():
    with _lock:
        c = _call
    if c is None or c["state"] != "ringing_in":
        return False
    try:
        c["udp"] = _bind_udp()
    except OSError as exc:
        chat.send_frame(c["peer_id"], protocol.encode_call_reject(c["id"], "io_error"))
        _end(c, "io_error")
        events.error("voice", exc)
        return False
    if not chat.send_frame(c["peer_id"], protocol.encode_call_accept(c["id"], c["udp"].getsockname()[1],
                                                                      state.AUDIO_FORMAT)):
        _end(c, "lost")
        return False
    _start_media(c)
    return True


def reject():
    with _lock:
        c = _call
    if c is None or c["state"] != "ringing_in":
        return False
    chat.send_frame(c["peer_id"], protocol.encode_call_reject(c["id"], "rejected"))
    _end(c, "rejected")
    return True


def hangup():
    with _lock:
        c = _call
    if c is None:
        return False
    if c["state"] == "ringing_out":
        chat.send_frame(c["peer_id"], protocol.encode_call_cancel(c["id"]))
        _end(c, "cancelled")
    elif c["state"] == "ringing_in":
        return reject()
    else:
        chat.send_frame(c["peer_id"], protocol.encode_call_end(c["id"], "hangup"))
        _end(c, "hangup")
    return True


def set_mute(mute: bool):
    with _lock:
        c = _call
    if c is not None:
        c["mute"] = bool(mute)
        _emit(c)


# =====================================================================
#  Âm thanh qua UDP
# =====================================================================
def _start_media(c):
    if c["timer"]:
        c["timer"].cancel()
    c["state"], c["connected"] = "active", time.time()
    c["last_media"] = time.monotonic()
    _save(c, connected_at=c["connected"])
    for target in (_sender, _receiver, _watchdog):
        threading.Thread(target=target, args=(c,), daemon=True, name="voice-" + target.__name__.strip("_")).start()
    try:
        io = audio_factory()
        io.start(lambda data: _capture(c, data), lambda: _pull(c))
        c["io"] = io
    except Exception as exc:
        chat.send_frame(c["peer_id"], protocol.encode_call_end(c["id"], "io_error"))
        _end(c, "io_error")
        events.error("voice", f"Không mở được micro/loa: {exc}")
        return
    _emit(c)


def _capture(c, data):
    try:
        c["q"].put_nowait(data)
    except queue.Full:
        pass                                     # mạng/thread chậm: bỏ khung thay vì tích độ trễ


def _pull(c):
    with c["jlock"]:
        p = c["jb"].pop()
    if p is None or len(p) != FRAME_BYTES:
        return SILENCE
    c["lvl_out"] = level(p)
    return p


def _sender(c):
    udp, stop = c["udp"], c["stop"]
    while not stop.is_set():
        try:
            data = c["q"].get(timeout=0.2)
        except queue.Empty:
            continue
        if len(data) != FRAME_BYTES:
            continue
        if c["mute"]:
            data, c["lvl_in"] = SILENCE, 0.0      # tắt mic: vẫn gửi im lặng để seq liên tục
        else:
            c["lvl_in"] = level(data)
        try:
            udp.sendto(protocol.encode_media(c["id"], c["seq"], c["ts"], data), c["remote"])
            c["sent"] += 1
        except OSError:
            pass
        c["seq"] = (c["seq"] + 1) % SEQ_MOD
        c["ts"] = (c["ts"] + state.AUDIO_FRAME) % SEQ_MOD


def _receiver(c):
    udp, stop = c["udp"], c["stop"]
    while not stop.is_set():
        try:
            data, addr = udp.recvfrom(2048)
        except socket.timeout:
            continue
        except OSError:
            if stop.is_set():
                return
            continue
        try:
            cid, seq, ts, payload = protocol.parse_media(data)
        except protocol.ProtocolError:
            c["bad"] += 1
            continue
        if cid != c["id"] or addr[1] != c["remote"][1] or (c["remote"][0] and addr[0] != c["remote"][0]):
            c["bad"] += 1                        # gói không thuộc cuộc gọi này / sai nguồn
            continue
        with c["jlock"]:
            c["jb"].push(seq, payload)
        c["recv"] += 1
        c["last_media"] = time.monotonic()


def _watchdog(c):
    stop = c["stop"]
    while not stop.wait(0.5):
        jb = c["jb"]
        events.emit("call_stats", stats={
            "id": c["id"], "level_in": c["lvl_in"], "level_out": c["lvl_out"], "sent": c["sent"],
            "recv": c["recv"], "lost": jb.lost, "late": jb.late, "dup": jb.dup, "buffer": len(jb),
            "duration": time.time() - (c["connected"] or time.time())})
        if time.monotonic() - c["last_media"] > state.MEDIA_IDLE_TIMEOUT:
            chat.send_frame(c["peer_id"], protocol.encode_call_end(c["id"], "lost"))
            _end(c, "lost")
            return


def _end(c, reason):
    global _call
    with _lock:
        if _call is not c:
            return
        _call = None
    c["stop"].set()
    if c["timer"]:
        c["timer"].cancel()
    if c["io"]:
        c["io"].stop()
    if c["udp"]:
        c["udp"].close()
    c["state"], c["reason"] = "ended", reason
    _save(c, ended_at=time.time(), result=reason)
    _emit(c)


def _on_event(kind, data):
    if kind == "connection_changed" and data.get("state") == "closed":
        with _lock:
            c = _call
        if c is not None and c["peer_id"] == data.get("peer_id"):
            _end(c, "lost")


def start():
    chat.on_call = on_frame
    events.subscribe(_on_event)


def stop():
    hangup()
    chat.on_call = None
    events.unsubscribe(_on_event)
