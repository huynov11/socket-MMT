# test_secure.py: test cho secure.py (khóa nhóm, ký HELLO, TLS-PSK).
# Chạy: python src/test_secure.py
import os
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch

import secure

KEY_A = bytes(range(32))
KEY_B = bytes(range(1, 33))


class TestKeyFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "lanchat.key")
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LANCHAT_KEY", None)

    def tearDown(self):
        self.tmp.cleanup()

    def test_gen_then_load(self):
        secure.gen_key(self.path)
        key = secure.load_key(self.path)
        self.assertEqual(len(key), 32)

    def test_gen_does_not_overwrite(self):
        secure.gen_key(self.path)
        before = secure.load_key(self.path)
        with self.assertRaises(FileExistsError):
            secure.gen_key(self.path)
        self.assertEqual(secure.load_key(self.path), before)

    def test_missing_key_returns_none(self):
        self.assertIsNone(secure.load_key(self.path))

    def test_env_overrides_file(self):
        secure.gen_key(self.path)
        os.environ["LANCHAT_KEY"] = KEY_A.hex()
        self.assertEqual(secure.load_key(self.path), KEY_A)

    def test_bad_key_rejected(self):
        for bad in ("xyz", "ab" * 16):          # không phải hex; hex nhưng chỉ 16 byte
            os.environ["LANCHAT_KEY"] = bad
            with self.assertRaises(ValueError):
                secure.load_key(self.path)


class TestHello(unittest.TestCase):
    def setUp(self):
        secure.enable(KEY_A)

    def test_roundtrip(self):
        signed = secure.sign_hello("HELLO|Nam|5000|online")
        self.assertEqual(len(signed.split("|")), 6)
        self.assertEqual(secure.verify_hello(signed), "HELLO|Nam|5000|online")

    def test_tampered_rejected(self):
        signed = secure.sign_hello("HELLO|Nam|5000|online")
        self.assertIsNone(secure.verify_hello(signed.replace("|5000|", "|9999|")))

    def test_unsigned_or_garbage_rejected(self):
        for text in ("HELLO|Nam|5000|online", "", "|||", "rác"):
            self.assertIsNone(secure.verify_hello(text), text)

    def test_other_key_rejected(self):
        signed = secure.sign_hello("HELLO|Nam|5000|online")
        secure.enable(KEY_B)
        self.assertIsNone(secure.verify_hello(signed))

    def test_replay_after_skew_rejected(self):
        with patch.object(secure.time, "time", return_value=1_000_000):
            signed = secure.sign_hello("HELLO|Nam|5000|online")
        with patch.object(secure.time, "time", return_value=1_000_000 + secure.state.HELLO_MAX_SKEW + 1):
            self.assertIsNone(secure.verify_hello(signed))
        with patch.object(secure.time, "time", return_value=1_000_000 + secure.state.HELLO_MAX_SKEW - 1):
            self.assertIsNotNone(secure.verify_hello(signed))

    def test_insecure_mode_passes_through(self):
        with patch.object(secure, "_key", None):
            self.assertEqual(secure.sign_hello("HELLO|a|1|online"), "HELLO|a|1|online")
            self.assertEqual(secure.verify_hello("HELLO|a|1|online"), "HELLO|a|1|online")


class TestTls(unittest.TestCase):
    def handshake(self, server_key, client_key):
        """Bắt tay qua socketpair; trả về (dữ liệu server nhận, tag phía client) hoặc ném lỗi phía client."""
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
            except OSError as e:
                got["error"] = e

        t = threading.Thread(target=server, daemon=True)
        t.start()
        try:
            with secure.wrap_client(a) as tls:
                tag = secure.tag(tls)
                tls.sendall(b"HI|Nam|")
        finally:
            t.join(timeout=5)
        return got, tag

    def test_same_key_connects_and_encrypts(self):
        got, tag = self.handshake(KEY_A, KEY_A)
        self.assertEqual(got.get("data"), b"HI|Nam|")
        self.assertEqual(tag, " [TLSv1.3]")

    def test_wrong_key_fails_handshake(self):
        with self.assertRaises(OSError):           # ssl.SSLError là lớp con của OSError
            self.handshake(KEY_A, KEY_B)

    def test_plain_socket_has_no_tag(self):
        a, b = socket.socketpair()
        with a, b:
            self.assertEqual(secure.tag(a), "")


if __name__ == "__main__":
    unittest.main()
