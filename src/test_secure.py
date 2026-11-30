"""Test secure.py (khóa nhóm, ký HELLO2, bắt tay TLS-PSK). Chạy từ gốc repo: python src/test_secure.py"""
import os
import socket
import ssl
import tempfile
import threading
import unittest
from unittest.mock import patch

import protocol
import secure
import state

KEY_A = bytes(range(32))
KEY_B = bytes(range(1, 33))
UID = "3f2b8c1e-5a4d-4f0e-9b7a-1c2d3e4f5a6b"


def hello(name="Quan", port=6000):
    return protocol.encode_hello(UID, name, port, "online", ["chat", "file"])


class TestKeyFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "data", "lanlink.key")     # thư mục data/ chưa có
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(secure.KEY_ENV, None)

    def tearDown(self):
        self.tmp.cleanup()

    def test_gen_then_load(self):
        secure.gen_key(self.path)
        self.assertEqual(len(secure.load_key(self.path)), 32)

    def test_gen_does_not_overwrite(self):
        secure.gen_key(self.path)
        before = secure.load_key(self.path)
        with self.assertRaises(FileExistsError):
            secure.gen_key(self.path)
        self.assertEqual(secure.load_key(self.path), before)

    def test_two_keys_differ(self):
        other = os.path.join(self.tmp.name, "khac.key")
        secure.gen_key(self.path)
        secure.gen_key(other)
        self.assertNotEqual(secure.load_key(self.path), secure.load_key(other))

    def test_missing_key_returns_none(self):
        self.assertIsNone(secure.load_key(self.path))

    def test_env_overrides_file(self):
        secure.gen_key(self.path)
        os.environ[secure.KEY_ENV] = KEY_A.hex()
        self.assertEqual(secure.load_key(self.path), KEY_A)

    def test_bad_key_rejected(self):
        for bad in ("xyz", "ab" * 16, ""):          # không phải hex; hex nhưng 16 byte; rỗng
            os.environ[secure.KEY_ENV] = bad
            with self.assertRaises(ValueError):
                secure.load_key(self.path)


class TestHello(unittest.TestCase):
    def setUp(self):
        secure.enable(KEY_A)
        self.addCleanup(secure.disable)

    def test_roundtrip(self):
        signed = secure.sign_hello(hello())
        self.assertTrue(signed.startswith(hello()) and signed.endswith(b"|"))
        self.assertEqual(signed[:-1].count(b"|"), hello()[:-1].count(b"|") + 2)   # thêm timestamp, mac
        self.assertEqual(secure.verify_hello(signed), hello())
        self.assertEqual(protocol.parse_hello(secure.verify_hello(signed))["port"], 6000)

    def test_tampered_rejected(self):
        signed = secure.sign_hello(hello())
        self.assertIsNone(secure.verify_hello(signed.replace(b"|6000|", b"|9999|")))
        self.assertIsNone(secure.verify_hello(signed.replace(b"Quan", b"Quam")))

    def test_unsigned_or_garbage_rejected(self):
        for data in (hello(), b"", b"|||", b"HELLO2|", "rác".encode(), b"\xff\xfe|"):
            self.assertIsNone(secure.verify_hello(data), data)

    def test_other_key_rejected(self):
        signed = secure.sign_hello(hello())
        secure.enable(KEY_B)
        self.assertIsNone(secure.verify_hello(signed))

    def test_replay_after_skew_rejected(self):
        with patch.object(secure.time, "time", return_value=1_000_000):
            signed = secure.sign_hello(hello())
        with patch.object(secure.time, "time", return_value=1_000_000 + state.HELLO_MAX_SKEW + 1):
            self.assertIsNone(secure.verify_hello(signed))
        with patch.object(secure.time, "time", return_value=1_000_000 - state.HELLO_MAX_SKEW - 1):
            self.assertIsNone(secure.verify_hello(signed))          # máy gửi chạy nhanh quá cũng bỏ
        with patch.object(secure.time, "time", return_value=1_000_000 + state.HELLO_MAX_SKEW - 1):
            self.assertIsNotNone(secure.verify_hello(signed))

    def test_longest_hello_still_fits_datagram(self):
        signed = secure.sign_hello(protocol.encode_hello(UID, "😀" * state.MAX_NAME, 65535, "online",
                                                         ["chat", "file", "monitor", "voice"]))
        self.assertLessEqual(len(signed), state.MAX_DATAGRAM)

    def test_insecure_mode_passes_through(self):
        secure.disable()
        self.assertEqual(secure.sign_hello(hello()), hello())
        self.assertEqual(secure.verify_hello(hello()), hello())


class TestTls(unittest.TestCase):
    def tearDown(self):
        secure.disable()

    def handshake(self, server_key, client_key):
        """Bắt tay qua socketpair. Trả về dữ liệu server nhận được; lỗi phía client thì ném ra."""
        secure.enable(server_key)
        server_ctx = secure._server_ctx
        secure.enable(client_key)
        a, b = socket.socketpair()
        a.settimeout(5)
        b.settimeout(5)
        got = {}

        def server():
            try:
                with server_ctx.wrap_socket(b, server_side=True) as tls:
                    got["data"] = tls.recv(100)
                    got["version"] = tls.version()
            except OSError as e:
                got["error"] = e

        t = threading.Thread(target=server, daemon=True)
        t.start()
        try:
            with secure.wrap_client(a) as tls:
                tls.sendall(b"HI2|")
        finally:
            t.join(timeout=5)
        return got

    def test_same_key_connects(self):
        got = self.handshake(KEY_A, KEY_A)
        self.assertEqual(got.get("data"), b"HI2|")
        self.assertEqual(got.get("version"), "TLSv1.3")

    def test_wrong_key_fails_handshake(self):
        with self.assertRaises(ssl.SSLError):          # là lớp con của OSError: chat/filetransfer bắt sẵn
            self.handshake(KEY_A, KEY_B)

    def test_disabled_returns_same_socket(self):
        a, b = socket.socketpair()
        with a, b:
            self.assertIs(secure.wrap_client(a), a)
            self.assertIs(secure.wrap_server(b), b)


if __name__ == "__main__":
    unittest.main()
