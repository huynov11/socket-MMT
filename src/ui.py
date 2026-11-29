"""
ui.py (A) - Giao diện console: in thông báo + đọc dòng lệnh (CONTRACT §5).

Ý tưởng: dòng cuối màn hình luôn là ô gõ "> ", phía trên là lịch sử.
prompt_toolkit lo phần khó: khi thread khác in ra trong lúc người dùng đang gõ,
patch_stdout() sẽ xóa ô gõ, in dòng mới lên trên, rồi vẽ lại ô gõ với đúng chữ đang gõ dở.

Mọi thông báo của cả nhóm đều phải đi qua out(), không ai tự gọi print().
"""
import contextlib
import sys
import threading

from prompt_toolkit import PromptSession
from prompt_toolkit.patch_stdout import patch_stdout

# Chạy trong terminal thật thì dùng prompt_toolkit.
# Khi stdin/stdout bị chuyển hướng (chạy test bằng pipe) thì dùng input()/print() thường.
INTERACTIVE = sys.stdin.isatty() and sys.stdout.isatty()

_print_lock = threading.Lock()     # để 2 thread in cùng lúc không bị chen chữ
_session = None                    # PromptSession, tạo 1 lần và dùng lại (giữ lịch sử phím ↑)


def out(text: str) -> None:
    """In 1 (hoặc nhiều) dòng phía trên dòng đang gõ. An toàn khi nhiều thread cùng gọi."""
    with _print_lock:
        print(text, flush=True)


def clean(text: str) -> str:
    """Thay ký tự điều khiển (xuống dòng, ESC...) bằng '?' trong chữ do người khác gửi tới,
    để họ không in được dòng giả như '[*] ...' lên màn hình mình."""
    return "".join(c if c.isprintable() else "?" for c in text)


def read_line() -> str:
    """Chờ người dùng nhập 1 dòng. Ctrl+C hoặc Ctrl+D/EOF được coi như gõ /quit."""
    global _session
    try:
        if not INTERACTIVE:
            return input()
        if _session is None:
            _session = PromptSession()
        return _session.prompt("> ")
    except (EOFError, KeyboardInterrupt):
        return "/quit"


def console():
    """Bọc vòng lặp lệnh trong main:  with ui.console(): ...
    Terminal thật -> patch_stdout() (đúng CONTRACT §5). Chạy test bằng pipe -> không làm gì."""
    return patch_stdout() if INTERACTIVE else contextlib.nullcontext()
