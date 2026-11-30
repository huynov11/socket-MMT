"""
auth.py - Tài khoản cục bộ: đăng ký / đăng nhập (scope §5.1, §6.3).

Tài khoản chỉ tồn tại trên máy này (trong DB của thư mục --data). Mật khẩu lưu bằng scrypt + salt ngẫu nhiên.
Mật khẩu/hash KHÔNG bao giờ đi qua mạng. Mật khẩu cục bộ không xác thực được peer từ xa.
"""
import hashlib
import hmac
import re
import secrets
import uuid

import protocol
import storage

_USERNAME = re.compile(r"[a-z0-9_.-]{3,32}")
MIN_PASSWORD, MAX_PASSWORD = 8, 128
_N, _R, _P = 2 ** 14, 8, 1           # tham số scrypt (~50 ms, ~16 MB RAM)


class AuthError(Exception):
    pass


def normalize_username(username: str) -> str:
    return username.strip().lower()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, dk = stored.split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt),
                             n=int(n), r=int(r), p=int(p), dklen=len(dk) // 2)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got.hex(), dk)


def check_new_password(password: str):
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise AuthError(f"Mật khẩu phải dài {MIN_PASSWORD}-{MAX_PASSWORD} ký tự")


def register(username: str, display_name: str, password: str, confirm: str = None) -> dict:
    username = normalize_username(username)
    display_name = display_name.strip()
    if not _USERNAME.fullmatch(username):
        raise AuthError("Username 3-32 ký tự, chỉ gồm a-z 0-9 _ . -")
    if not protocol.valid_name(display_name):
        raise AuthError("Tên hiển thị 1-32 ký tự, không chứa | hoặc ký tự điều khiển")
    check_new_password(password)
    if confirm is not None and confirm != password:
        raise AuthError("Mật khẩu nhập lại không khớp")
    if storage.get_user_by_username(username):
        raise AuthError("Username đã tồn tại trên máy này")
    uid = str(uuid.uuid4())
    try:
        storage.create_user(uid, username, hash_password(password), display_name)
    except storage.StorageError as exc:
        raise AuthError(str(exc)) from exc
    return storage.get_user(uid)


def login(username: str, password: str) -> dict:
    user = storage.get_user_by_username(normalize_username(username))
    # cùng 1 thông báo cho "không có user" và "sai mật khẩu"; vẫn băm để thời gian trả lời giống nhau
    stored = user["password_hash"] if user else hash_password("dummy-password")
    if not verify_password(password, stored) or user is None:
        raise AuthError("Sai username hoặc mật khẩu")
    return user


def change_password(user_id: str, old: str, new: str):
    user = storage.get_user(user_id)
    if user is None or not verify_password(old, user["password_hash"]):
        raise AuthError("Mật khẩu hiện tại không đúng")
    check_new_password(new)
    storage.update_user(user_id, password_hash=hash_password(new))
