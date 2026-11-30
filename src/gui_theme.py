"""gui_theme.py - Giao diện Hybrid Zalo + Telegram (Light mặc định & Dark Carbon hiện đại)."""

LIGHT = {
    "rail": "#0068ff", "rail_hover": "rgba(255, 255, 255, 0.18)", "rail_active": "rgba(255, 255, 255, 0.26)",
    "rail_fg": "#ffffff", "rail_muted": "rgba(255, 255, 255, 0.78)",
    "bg": "#f5f7fb", "canvas": "#e7eff8", "canvas_dot": "#cfdeef",
    "panel": "#ffffff", "card": "#ffffff", "card2": "#f1f5f9", "input": "#f1f5f9",
    "border": "#e2e8f0", "text": "#0f172a", "muted": "#526075",
    "primary": "#0068ff", "primary_hi": "#0054d1", "nav_active": "#e8f2ff",
    "bubble_in": "#ffffff", "bubble_in_border": "#dce5f0",
    "bubble_out": "#d9eeff", "bubble_out_border": "#b8dcfa", "bubble_out_text": "#0f172a",
    "success": "#059669", "success_bg": "#e6f7f1",
    "warning": "#b45309", "warning_bg": "#fef3c7",
    "danger": "#dc2626", "danger_bg": "#fee2e2",
    "tcp": "#059669", "udp": "#0068ff", "tx": "#b45309", "offline": "#94a3b8",
}

DARK = {
    "rail": "#111216", "rail_hover": "#23252d", "rail_active": "#2a2d38",
    "rail_fg": "#f8fafc", "rail_muted": "#8c92a4",
    "bg": "#141519", "canvas": "#0f1014", "canvas_dot": "#1d2028",
    "panel": "#18191e", "card": "#1f2128", "card2": "#282b34", "input": "#242730",
    "border": "#2b2e39", "text": "#f1f5f9", "muted": "#949bb0",
    "primary": "#3b82f6", "primary_hi": "#60a5fa", "nav_active": "#252b3b",
    "bubble_in": "#20222a", "bubble_in_border": "#2d303c",
    "bubble_out": "#2563eb", "bubble_out_border": "#2563eb", "bubble_out_text": "#ffffff",
    "success": "#34d399", "success_bg": "rgba(52, 211, 153, 0.15)",
    "warning": "#f59e0b", "warning_bg": "rgba(245, 158, 11, 0.16)",
    "danger": "#ef4444", "danger_bg": "rgba(239, 68, 68, 0.16)",
    "tcp": "#34d399", "udp": "#60a5fa", "tx": "#f59e0b", "offline": "#64748b",
}

C = dict(LIGHT)
name = "light"


def stylesheet(c):
    return f"""
* {{ font-family: "Segoe UI Variable", "Segoe UI", "Noto Sans", sans-serif; font-size: 10pt; color: {c['text']}; }}
QMainWindow, QDialog, #root {{ background: {c['bg']}; }}
QWidget#page {{ background: {c['bg']}; border: none; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}

/* ---- Cột trái kiểu Zalo PC ---- */
#rail {{ background: {c['rail']}; border: none; }}
QPushButton[kind="rail"] {{
    background: transparent; border: none; border-radius: 12px;
    padding: 0; color: {c['rail_muted']}; outline: none;
}}
QPushButton[kind="rail"]:hover {{ background: {c['rail_hover']}; color: {c['rail_fg']}; }}
QPushButton[kind="rail"]:checked {{ background: {c['rail_active']}; color: {c['rail_fg']}; }}

/* ---- Sidebar, Header, Drawer phải, Statusbar ---- */
#sidebar {{ background: {c['panel']}; border-right: 1px solid {c['border']}; }}
#infoDrawer {{ background: {c['panel']}; border-left: 1px solid {c['border']}; }}
#chatHeader {{ background: {c['panel']}; border-bottom: 1px solid {c['border']}; }}
#statusbar {{ background: {c['panel']}; border-top: 1px solid {c['border']}; }}

/* ---- Floating Composer kiểu Telegram ---- */
QFrame#composerPill {{
    background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 22px;
}}
QFrame#composerPill QPlainTextEdit {{
    background: transparent; border: none; padding: 8px 6px;
}}

/* ---- Chữ & tiêu đề ---- */
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-size: 17pt; font-weight: 700; }}
QLabel[role="h2"] {{ font-size: 12pt; font-weight: 700; }}
QLabel[role="h3"] {{ font-size: 10.5pt; font-weight: 700; }}
QLabel[role="muted"] {{ color: {c['muted']}; }}
QLabel[role="small"] {{ color: {c['muted']}; font-size: 8.5pt; }}
QLabel[role="big"] {{ font-size: 20pt; font-weight: 700; }}
QLabel[role="warn"] {{ color: {c['warning']}; }}
QLabel[role="error"] {{ color: {c['danger']}; }}
QLabel[role="ok"] {{ color: {c['success']}; }}
QLabel[role="pct"] {{ color: {c['primary']}; font-weight: 700; font-size: 11.5pt; }}
QLabel[role="pct_ok"] {{ color: {c['success']}; font-weight: 700; font-size: 11.5pt; }}
QLabel[role="pct_bad"] {{ color: {c['danger']}; font-weight: 700; font-size: 11.5pt; }}

/* ---- Badges, Pills & Banners ---- */
QLabel#pill {{
    background: {c['success_bg']}; color: {c['success']};
    border-radius: 10px; padding: 3px 10px; font-weight: 600; font-size: 8.5pt;
}}
QLabel#pill[bad="true"] {{ background: {c['warning_bg']}; color: {c['warning']}; }}
QLabel#secPill {{
    background: {c['success_bg']}; color: {c['success']};
    border-radius: 10px; padding: 3px 10px; font-weight: 600; font-size: 8.5pt;
}}
QLabel#secPill[insecure="true"] {{ background: {c['warning_bg']}; color: {c['warning']}; }}
QLabel#banner {{
    background: {c['warning_bg']}; color: {c['warning']};
    padding: 8px 16px; border-bottom: 1px solid {c['border']}; font-weight: 600; font-size: 9.5pt;
}}
QFrame#aloneBanner {{
    background: {c['warning_bg']}; border: 1px solid {c['warning']}; border-radius: 12px;
}}
QFrame#aloneBanner QLabel {{ color: {c['text']}; }}
QLabel#dayPill {{
    background: {c['panel']}; color: {c['muted']}; border: 1px solid {c['border']};
    border-radius: 11px; padding: 3px 12px; font-size: 8.5pt; font-weight: 600;
}}
QFrame#emptyPill {{
    background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 18px;
}}
QFrame#codeBox {{ background: {c['input']}; border: 1px solid {c['border']}; border-radius: 10px; }}

/* ---- Cards & Bong bóng Telegram ---- */
QFrame[card="true"] {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 14px; }}
QFrame[card="true"] QLabel {{ border: none; }}
QFrame#bubbleIn {{
    background: {c['bubble_in']}; border: 1px solid {c['bubble_in_border']};
    border-radius: 16px; border-bottom-left-radius: 4px;
}}
QFrame#bubbleOut {{
    background: {c['bubble_out']}; border: 1px solid {c['bubble_out_border']};
    border-radius: 16px; border-bottom-right-radius: 4px;
}}
QFrame#bubbleOut QLabel {{ color: {c['bubble_out_text']}; }}

/* ---- Nút bấm ---- */
QPushButton {{
    background: {c['card2']}; border: 1px solid {c['border']};
    border-radius: 10px; padding: 7px 14px; font-weight: 600; outline: none;
}}
QPushButton:hover {{ border-color: {c['primary']}; background: {c['nav_active']}; }}
QPushButton:disabled {{ color: {c['muted']}; background: {c['card2']}; border-color: {c['border']}; }}
QPushButton[kind="primary"] {{ background: {c['primary']}; color: #ffffff; border: none; }}
QPushButton[kind="primary"]:hover {{ background: {c['primary_hi']}; }}
QPushButton[kind="primary"]:disabled {{ background: {c['card2']}; color: {c['muted']}; }}
QPushButton[kind="danger"] {{ background: {c['danger']}; color: #ffffff; border: none; }}
QPushButton[kind="danger"]:hover {{ background: #b91c1c; }}
QPushButton[kind="success"] {{ background: {c['success']}; color: #ffffff; border: none; }}
QPushButton[kind="ghost"] {{ background: transparent; border: none; border-radius: 10px; padding: 6px 10px; }}
QPushButton[kind="ghost"]:hover {{ background: {c['card2']}; }}
QPushButton[kind="iconRound"] {{
    background: {c['card2']}; border: none; border-radius: 18px; padding: 0;
}}
QPushButton[kind="iconRound"]:hover {{ background: {c['nav_active']}; }}
QPushButton[kind="iconRound"]:checked {{ background: {c['nav_active']}; }}
QPushButton[kind="sendRound"] {{
    background: {c['primary']}; color: #ffffff; border: none; border-radius: 18px; padding: 0;
}}
QPushButton[kind="sendRound"]:hover {{ background: {c['primary_hi']}; }}
QPushButton[kind="sendRound"]:disabled {{ background: {c['card2']}; }}
QPushButton[kind="link"] {{ background: transparent; border: none; color: {c['primary']}; padding: 0; font-weight: 600; }}
QPushButton[kind="link"]:hover {{ text-decoration: underline; }}

/* Tab gạch chân kiểu Zalo / Telegram */
QPushButton[kind="utab"] {{
    background: transparent; border: none; border-bottom: 2.5px solid transparent;
    border-radius: 0; padding: 6px 12px 8px 12px; color: {c['muted']}; font-weight: 600;
}}
QPushButton[kind="utab"]:hover {{ color: {c['text']}; }}
QPushButton[kind="utab"]:checked {{ color: {c['primary']}; border-bottom: 2.5px solid {c['primary']}; font-weight: 700; }}

QPushButton[kind="chip"] {{ border-radius: 15px; padding: 5px 14px; font-size: 9pt; }}
QPushButton[kind="chip"]:checked {{ background: {c['primary']}; color: #ffffff; border: none; }}
QPushButton[kind="tab"] {{ background: transparent; border: none; border-radius: 9px; padding: 8px; color: {c['muted']}; font-weight: 600; }}
QPushButton[kind="tab"]:checked {{ background: {c['primary']}; color: #ffffff; }}

/* ---- Ô nhập liệu ---- */
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox {{
    background: {c['input']}; border: 1px solid {c['border']}; border-radius: 10px;
    padding: 7px 12px; selection-background-color: {c['primary']}; selection-color: #ffffff;
}}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
    border: 1.5px solid {c['primary']}; background: {c['panel']};
}}
QLineEdit#searchBox {{
    background: {c['input']}; border: 1px solid transparent; border-radius: 18px;
    padding: 6px 14px; min-height: 22px;
}}
QLineEdit#searchBox:focus {{ border: 1.5px solid {c['primary']}; background: {c['panel']}; }}
QComboBox QAbstractItemView {{ background: {c['card']}; border: 1px solid {c['border']}; selection-background-color: {c['nav_active']}; }}
QCheckBox {{ spacing: 8px; }}

/* ---- Danh sách & Bảng ---- */
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ border-radius: 12px; margin: 2px 8px; padding: 0; }}
QListWidget::item:selected {{ background: {c['nav_active']}; }}
QListWidget::item:hover:!selected {{ background: {c['card2']}; }}
QTableView {{
    background: {c['card']}; border: 1px solid {c['border']}; border-radius: 14px;
    gridline-color: transparent; selection-background-color: {c['nav_active']};
    selection-color: {c['text']}; outline: none; alternate-background-color: {c['bg']};
}}
QHeaderView::section {{
    background: {c['card']}; color: {c['muted']}; border: none;
    border-bottom: 1px solid {c['border']}; padding: 9px 8px; font-weight: 700; font-size: 8.5pt;
}}

/* ---- Thanh tiến độ & Cuộn ---- */
QProgressBar {{ background: {c['card2']}; border: none; border-radius: 3px; max-height: 6px; }}
QProgressBar::chunk {{ background: {c['primary']}; border-radius: 3px; }}
QProgressBar[done="true"]::chunk {{ background: {c['success']}; }}
QProgressBar[failed="true"]::chunk {{ background: {c['danger']}; }}
QProgressBar[warn="true"]::chunk {{ background: {c['warning']}; }}

QScrollBar:vertical {{ background: transparent; width: 7px; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {c['muted']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 7px; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 3px; min-width: 30px; }}
QToolTip {{ background: {c['card']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 6px 10px; border-radius: 8px; }}
QMenu {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 5px; }}
QMenu::item {{ padding: 7px 14px; border-radius: 6px; }}
QMenu::item:selected {{ background: {c['nav_active']}; }}
QSplitter::handle {{ background: {c['border']}; height: 2px; }}
"""


def apply(app, theme):
    """Đổi bảng màu của cả ứng dụng. theme = 'light' | 'dark'."""
    global name
    name = "dark" if theme == "dark" else "light"
    C.clear()
    C.update(DARK if name == "dark" else LIGHT)
    app.setStyleSheet(stylesheet(C))
