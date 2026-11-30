"""Test storage.py + auth.py. Chạy từ gốc repo: python src/test_storage.py"""
import os
import sqlite3
import tempfile
import threading
import time
import uuid

import auth
import storage


def new_id():
    return str(uuid.uuid4())


def expect(exc, func, *args, **kw):
    try:
        func(*args, **kw)
    except exc:
        return
    raise AssertionError(f"{func.__name__} phải ném {exc.__name__}")


tmp = tempfile.mkdtemp(prefix="lanlink-test-")
db = os.path.join(tmp, "sub", "lanlink.db")
storage.open_db(db)

# ---------- auth ----------
u = auth.register("  Huy.Truong ", "Huy", "matkhau123", "matkhau123")
assert u["username"] == "huy.truong"                         # chuẩn hóa chữ thường, bỏ khoảng trắng
assert u["password_hash"].startswith("scrypt$") and "matkhau123" not in u["password_hash"]
assert auth.login("HUY.TRUONG", "matkhau123")["user_id"] == u["user_id"]
expect(auth.AuthError, auth.login, "huy.truong", "sai-mat-khau")
expect(auth.AuthError, auth.login, "khong-co", "matkhau123")
expect(auth.AuthError, auth.register, "huy.truong", "Khác", "matkhau123")    # trùng username
for args in (("ab", "X", "matkhau123"),                     # username quá ngắn
             ("có dấu", "X", "matkhau123"),                 # username có dấu / khoảng trắng
             ("nam", "", "matkhau123"),                     # tên hiển thị rỗng
             ("nam", "a|b", "matkhau123"),                  # tên có |
             ("nam", "Nam", "ngan"),                        # mật khẩu ngắn
             ("nam", "Nam", "x" * 129)):                    # mật khẩu quá dài (không cắt thầm)
    expect(auth.AuthError, auth.register, *args)
expect(auth.AuthError, auth.register, "nam", "Nam", "matkhau123", "khac-nhau")
assert not auth.verify_password("x", "md5$abc")             # hash lạ -> từ chối, không crash
assert not auth.verify_password("x", "rác")
h1, h2 = auth.hash_password("giong-nhau"), auth.hash_password("giong-nhau")
assert h1 != h2                                             # salt ngẫu nhiên
auth.change_password(u["user_id"], "matkhau123", "matkhaumoi1")
auth.login("huy.truong", "matkhaumoi1")
expect(auth.AuthError, auth.change_password, u["user_id"], "matkhau123", "abcdefghi")
v = auth.register("nam", "Nam", "matkhau456")
OWNER, OTHER = u["user_id"], v["user_id"]
assert storage.list_usernames() == ["huy.truong", "nam"]

# ---------- settings ----------
assert storage.get_settings(OWNER)["theme"] == "dark"
storage.save_setting(OWNER, "theme", "light")
storage.save_setting(OWNER, "theme", "light")               # ghi lại không lỗi
assert storage.get_settings(OWNER)["theme"] == "light"
assert storage.get_settings(OTHER)["theme"] == "dark"       # tài khoản khác không bị ảnh hưởng
expect(ValueError, storage.save_setting, OWNER, "khong_co", "1")

# ---------- peers + tin nhắn ----------
P1, P2 = new_id(), new_id()
storage.upsert_peer(OWNER, P1, "Hoàng", "192.168.1.2", 5000)
storage.upsert_peer(OWNER, P1, "Hoàng mới")                 # đổi tên, giữ ip/port cũ
storage.upsert_peer(OWNER, P2, "Nam'; DROP TABLE users;--")  # chuỗi lạ không phá được SQL
kp = {p["peer_id"]: p for p in storage.known_peers(OWNER)}
assert kp[P1]["display_name"] == "Hoàng mới" and kp[P1]["last_ip"] == "192.168.1.2" and kp[P1]["last_port"] == 5000
assert storage.get_user(OWNER) is not None


def msg(peer, direction="in", text="hi", status="delivered", ts=None):
    return {"id": new_id(), "peer_id": peer, "dir": direction, "text": text,
            "ts": time.time() if ts is None else ts, "status": status}


m_in = msg(P1, text="chào | có dấu 🙂")
assert storage.add_message(OWNER, m_in, is_read=False) is True
assert storage.add_message(OWNER, m_in, is_read=False) is False          # cùng ID -> không lưu 2 lần
expect(storage.StorageError, storage.add_message, OWNER, msg(new_id()))  # peer chưa biết -> khóa ngoại
assert storage.unread_counts(OWNER) == {P1: 1}

m_out = msg(P1, "out", "gửi đi", "pending")
storage.add_message(OWNER, m_out)
assert storage.set_message_status(OWNER, m_out["id"], "delivered")       # ACK tới trước
assert not storage.set_message_status(OWNER, m_out["id"], "sent")        # không đi lùi
assert not storage.set_message_status(OWNER, m_out["id"], "failed")
assert storage.get_message(OWNER, m_out["id"])["status"] == "delivered"
assert not storage.set_message_status(OWNER, m_in["id"], "delivered")    # tin nhận không đổi

base = time.time() + 10
for i in range(250):
    storage.add_message(OWNER, msg(P2, text=f"tin {i}", ts=base + i))
page = storage.load_messages(OWNER, P2, limit=200)
assert len(page) == 200 and page[0]["text"] == "tin 50" and page[-1]["text"] == "tin 249"
older = storage.load_messages(OWNER, P2, limit=200, before_ts=page[0]["ts"])
assert [m["text"] for m in older] == [f"tin {i}" for i in range(50)]

assert storage.search_peers(OWNER, "có dấu") == {P1}
assert storage.search_peers(OWNER, "%") == set()             # ký tự đặc biệt của LIKE được thoát
assert storage.search_peers(OWNER, "DROP") == {P2}
assert storage.search_peers(OTHER, "tin") == set()           # tách dữ liệu theo tài khoản
storage.mark_read(OWNER, P1)
assert storage.unread_counts(OWNER) == {}                    # tin của P2 lưu với is_read mặc định = True
assert storage.load_messages(OTHER, P1) == []
assert storage.known_peers(OTHER) == []
assert storage.known_peers(OWNER)[0]["peer_id"] == P2        # hoạt động gần nhất lên đầu

# ---------- transfers + calls ----------
T = {"id": new_id(), "peer_id": P1, "dir": "in", "name": "a.txt", "size": 10, "status": "offered", "ts": time.time()}
storage.add_transfer(OWNER, T)
storage.update_transfer(OWNER, T["id"], status="transferring", done_bytes=5)
expect(ValueError, storage.update_transfer, OWNER, T["id"], owner_id="x")
C = new_id()
storage.add_call(OWNER, C, P1, "out", time.time())
storage.update_call(OWNER, C, result="hangup", ended_at=time.time())
assert storage.load_calls(OWNER)[0]["result"] == "hangup"

# ---------- nhiều thread ghi cùng lúc ----------
errors = []


def writer(k):
    try:
        for i in range(50):
            storage.add_message(OWNER, msg(P1, text=f"t{k}-{i}"))
    except Exception as exc:
        errors.append(exc)


threads = [threading.Thread(target=writer, args=(k,)) for k in range(8)]
for t in threads:
    t.start()
for t in threads:
    t.join()
assert not errors, errors
assert len(storage.load_messages(OWNER, P1, limit=1000)) == 2 + 400

# ---------- mở lại: dữ liệu còn, việc dở dang được đánh dấu ----------
storage.add_message(OWNER, msg(P1, "out", "đang chờ", "pending"))
storage.close()
storage.open_db(db)
assert any(m["text"] == "chào | có dấu 🙂" for m in storage.load_messages(OWNER, P1, limit=1000))
assert all(m["status"] != "pending" for m in storage.load_messages(OWNER, P1, limit=1000))
assert storage.load_transfers(OWNER)[0]["status"] == "failed"          # transferring dở -> failed
auth.login("huy.truong", "matkhaumoi1")

# ---------- DB của phiên bản mới hơn -> từ chối, không xóa dữ liệu ----------
storage.close()
c = sqlite3.connect(db)
c.execute("PRAGMA user_version = 99")
c.commit()
c.close()
expect(storage.StorageError, storage.open_db, db)
expect(storage.StorageError, storage.get_user, OWNER)       # DB không mở -> lỗi rõ ràng

print("test_storage: OK")
