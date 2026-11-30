"""Test voice.py: bộ đệm jitter, báo hiệu CALL_*, âm thanh qua UDP thật với micro/loa giả.
Chạy từ gốc repo: python src/test_voice.py"""
import os
import socket
import tempfile
import threading
import time
import uuid

import auth
import chat
import events
import protocol
import state
import storage
import voice

log = []
events.subscribe(lambda k, d: log.append((k, d)))


def new_id():
    return str(uuid.uuid4())


def wait(cond, what, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError(f"{what}; call={voice.current()}")


def frame(n):
    return bytes([n % 256]) * voice.FRAME_BYTES


# ================= bộ đệm jitter =================
jb = voice.JitterBuffer(prebuffer=3, maxlen=10)
assert jb.pop() is None                               # chưa có gì
jb.push(10, frame(10))
jb.push(11, frame(11))
assert jb.pop() is None                               # chưa đủ 3 khung đệm trước
jb.push(13, frame(13))                                # 12 tới muộn hơn
jb.push(12, frame(12))                                # đảo thứ tự: vẫn xếp đúng
jb.push(12, frame(12))                                # trùng
assert [jb.pop() for _ in range(4)] == [frame(10), frame(11), frame(12), frame(13)]
assert jb.dup == 1
jb.push(11, frame(11))                                # tới sau khi đã phát -> bỏ
assert jb.late == 1
for s in (14, 16, 17):                                # 15 mất
    jb.push(s, frame(s))
assert jb.pop() == frame(14)
assert jb.pop() is None and jb.lost == 1              # lượt 15: phát im lặng, đếm mất
assert jb.pop() == frame(16) and jb.pop() == frame(17)
assert jb.pop() is None and jb.lost == 1              # cạn: chờ đệm lại, KHÔNG đếm mất
for s in range(18, 40):                               # tràn: giữ tối đa 10 khung
    jb.push(s, frame(s))
assert len(jb) == 10 and jb.overflow > 0
jb = voice.JitterBuffer(prebuffer=1, maxlen=10)
for s in (2 ** 32 - 2, 2 ** 32 - 1, 0, 1):            # seq quay vòng
    jb.push(s, frame(s))
assert [jb.pop() for _ in range(4)] == [frame(2 ** 32 - 2), frame(2 ** 32 - 1), frame(0), frame(1)]
jb.push(2, frame(2))
jb.pop()
jb.push(5000, frame(5000))                            # nhảy seq lớn: bắt kịp, không phát 5000 khung im lặng
assert jb.pop() == frame(5000) and jb.lost == 0
assert voice.level(voice.SILENCE) == 0 and voice.level(b"\xff\x7f" * 320) == 1.0


# ================= cuộc gọi qua mạng thật với micro/loa giả =================
class FakeIO:
    instances = []

    def __init__(self):
        self.played, self.running, self.started_at = [], False, None
        FakeIO.instances.append(self)

    def start(self, on_capture, pull):
        self.running, self.started_at = True, time.time()

        def run():
            n = 0
            while self.running:
                on_capture(bytes([200]) * voice.FRAME_BYTES)     # "giọng nói" giả
                p = pull()
                if p != voice.SILENCE:
                    self.played.append(p)
                n += 1
                time.sleep(0.02)
        threading.Thread(target=run, daemon=True).start()

    def stop(self):
        self.running = False


voice.audio_factory = FakeIO
voice.available = lambda: True

storage.open_db(os.path.join(tempfile.mkdtemp(prefix="lanlink-voice-"), "db.sqlite"))
ME = new_id()
storage.create_user(ME, "me", auth.hash_password("matkhau123"), "Me")
with socket.socket() as t:
    t.bind(("127.0.0.1", 0))
    PORT = t.getsockname()[1]
with state.lock:
    state.me.update(user_id=ME, name="Me", port=PORT)
chat.start_server(PORT)
voice.start()


def connect_peer(name):
    uid = new_id()
    s = socket.create_connection(("127.0.0.1", PORT), timeout=5)
    protocol.send(s, protocol.encode_hi(uid, name))
    protocol.read_hi(s)
    with state.lock:
        state.peers[uid] = {"name": name, "ip": "127.0.0.1", "port": 1, "status": "online",
                            "caps": ["chat", "voice"], "last_seen": time.monotonic()}
    wait(lambda: chat.get_conn(uid) is not None, "kết nối chat")
    return uid, s


def next_call_frame(s):
    while True:
        f = protocol.read_chat_frame(s)
        if f[0].startswith("CALL_"):
            return f


def state_is(st):
    c = voice.current()
    return c is not None and c["state"] == st


def ended(reason):
    return any(k == "call_state" and d["call"]["state"] == "ended" and d["call"]["reason"] == reason
               for k, d in log)


PEER, ps = connect_peer("Peer")
pudp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
pudp.bind(("127.0.0.1", 0))
pudp.settimeout(3)

# --- 1. gọi đi: micro CHƯA bật khi đang đổ chuông ---
cid = voice.call(PEER)
kind, ocid, my_port, fmt = next_call_frame(ps)
assert (kind, ocid, fmt) == ("CALL_OFFER2", cid, state.AUDIO_FORMAT) and state_is("ringing_out")
time.sleep(0.2)
assert FakeIO.instances == [], "không được mở micro trước khi bên kia chấp nhận"

# --- 2. bên kia chấp nhận -> âm thanh 2 chiều qua UDP ---
protocol.send(ps, protocol.encode_call_accept(cid, pudp.getsockname()[1], state.AUDIO_FORMAT))
wait(lambda: state_is("active"), "phải active")
io = FakeIO.instances[-1]
data, addr = pudp.recvfrom(2048)
rcid, seq0, ts0, payload = protocol.parse_media(data)
assert rcid == cid and payload == bytes([200]) * voice.FRAME_BYTES and addr[1] == my_port
data, _ = pudp.recvfrom(2048)
assert protocol.parse_media(data)[1] == (seq0 + 1) % 2 ** 32
for seq in range(30):                                  # peer gửi "giọng" của mình, đúng nhịp 20 ms
    pudp.sendto(protocol.encode_media(cid, seq, seq * 320, bytes([seq + 1]) * voice.FRAME_BYTES),
                ("127.0.0.1", my_port))
    time.sleep(0.02)
wait(lambda: len(io.played) >= 20, "phải phát được âm thanh nhận được")
assert io.played[0] == bytes([1]) * voice.FRAME_BYTES          # đúng thứ tự, bắt đầu từ seq 0

# --- 3. gói giả từ cổng khác / cuộc gọi khác bị bỏ ---
other = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
other.sendto(protocol.encode_media(cid, 100, 0, voice.SILENCE), ("127.0.0.1", my_port))
pudp.sendto(protocol.encode_media(new_id(), 101, 0, voice.SILENCE), ("127.0.0.1", my_port))
pudp.sendto(b"rac", ("127.0.0.1", my_port))
other.close()

# --- 4. tắt mic: vẫn gửi gói (im lặng) để seq liên tục ---
voice.set_mute(True)
seqs = []
for _ in range(100):                                   # gói cũ (chưa tắt mic) còn trong hàng đợi: đọc tới khi gặp im lặng
    data, _ = pudp.recvfrom(2048)
    _, seq, _, payload = protocol.parse_media(data)
    seqs.append(seq)
    if payload == voice.SILENCE:
        break
else:
    raise AssertionError("tắt mic phải gửi khung im lặng")
assert all((b - a) % 2 ** 32 == 1 for a, b in zip(seqs, seqs[1:])), "seq phải liên tục khi tắt mic"
voice.set_mute(False)

# --- 5. cúp máy -> CALL_END2, tắt micro/loa, lưu lịch sử ---
for _ in range(10):
    pudp.sendto(protocol.encode_media(cid, 200, 0, voice.SILENCE), ("127.0.0.1", my_port))
voice.hangup()
assert next_call_frame(ps) == ("CALL_END2", cid, "hangup")
assert voice.current() is None and not io.running and ended("hangup")
call_row = storage.load_calls(ME)[0]
assert call_row["result"] == "hangup" and call_row["connected_at"] and call_row["ended_at"]
c_stats = [d["stats"] for k, d in log if k == "call_stats" and d["stats"]["id"] == cid]
assert c_stats and c_stats[-1]["recv"] > 0 and c_stats[-1]["sent"] > 0   # watchdog báo mỗi 0,5 s

# --- 6. cuộc gọi đến: từ chối ---
cid2 = new_id()
protocol.send(ps, protocol.encode_call_offer(cid2, pudp.getsockname()[1], state.AUDIO_FORMAT))
wait(lambda: state_is("ringing_in"), "phải ringing_in")
assert voice.reject()
assert next_call_frame(ps) == ("CALL_REJECT2", cid2, "rejected") and voice.current() is None

# --- 7. định dạng lạ -> unsupported; đang bận -> busy ---
protocol.send(ps, protocol.encode_call_offer(new_id(), 4000, "opus-48000"))
assert next_call_frame(ps)[2] == "unsupported"
cid3 = voice.call(PEER)
next_call_frame(ps)
PEER2, ps2 = connect_peer("Peer2")
cid4 = new_id()
protocol.send(ps2, protocol.encode_call_offer(cid4, 4000, state.AUDIO_FORMAT))
assert next_call_frame(ps2) == ("CALL_BUSY2", cid4)

# --- 8. bên kia từ chối / hết giờ đổ chuông ---
protocol.send(ps, protocol.encode_call_reject(cid3, "rejected"))
wait(lambda: voice.current() is None and ended("rejected"), "bị từ chối phải kết thúc")
state.CALL_RING_TIMEOUT = 1
cid5 = voice.call(PEER)
next_call_frame(ps)
assert next_call_frame(ps) == ("CALL_CANCEL2", cid5)
wait(lambda: ended("timeout"), "đổ chuông quá lâu -> timeout")
state.CALL_RING_TIMEOUT = 30

# --- 9. đang gọi mà không còn gói âm thanh -> tự kết thúc (lost) ---
state.MEDIA_IDLE_TIMEOUT = 1
cid6 = new_id()
protocol.send(ps, protocol.encode_call_offer(cid6, pudp.getsockname()[1], state.AUDIO_FORMAT))
wait(lambda: state_is("ringing_in"), "ringing_in")
assert voice.accept()
f = next_call_frame(ps)
assert f[0] == "CALL_ACCEPT2" and f[1] == cid6
assert next_call_frame(ps) == ("CALL_END2", cid6, "lost")
state.MEDIA_IDLE_TIMEOUT = 5

# --- 9b. cuộc gọi bị ngắt đúng lúc đang mở micro -> micro phải được tắt ---
class EndWhileOpeningIO(FakeIO):
    def start(self, on_capture, pull):
        voice.hangup()
        super().start(on_capture, pull)


voice.audio_factory = EndWhileOpeningIO
cid6b = new_id()
protocol.send(ps, protocol.encode_call_offer(cid6b, pudp.getsockname()[1], state.AUDIO_FORMAT))
wait(lambda: state_is("ringing_in"), "ringing_in")
voice.accept()
voice.audio_factory = FakeIO
assert next_call_frame(ps)[0] == "CALL_ACCEPT2" and next_call_frame(ps) == ("CALL_END2", cid6b, "hangup")
assert voice.current() is None and not FakeIO.instances[-1].running, "cuộc gọi đã kết thúc mà micro vẫn mở"
n_io = len(FakeIO.instances)
voice._start_media(voice._new(new_id(), PEER, "in", "ended"))          # hết giờ trước khi kịp mở -> không mở micro
assert len(FakeIO.instances) == n_io and voice.current() is None

# --- 10. mất kết nối chat giữa cuộc gọi -> kết thúc ---
cid7 = new_id()
protocol.send(ps, protocol.encode_call_offer(cid7, pudp.getsockname()[1], state.AUDIO_FORMAT))
wait(lambda: state_is("ringing_in"), "ringing_in")
voice.accept()
next_call_frame(ps)
ps.close()
wait(lambda: voice.current() is None and ended("lost"), "mất kết nối chat phải kết thúc cuộc gọi")

# --- 11. bên kia cúp máy ---
cid8 = voice.call(PEER2)
assert next_call_frame(ps2)[1] == cid8
protocol.send(ps2, protocol.encode_call_end(cid8, "hangup"))
wait(lambda: voice.current() is None, "bên kia cúp máy")

voice.stop()
chat.stop()
print("test_voice: OK")
