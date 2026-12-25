from __future__ import annotations

import datetime
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__
from ..engine_bridge import (
    DemoEngine,
    PhoneController,
    VIDEO_PREVIEW,
    VIDEO_REMOTE,
    set_timer_backend,
)
from ..i18n import tr, translate_qt_tree
from ..models import ActiveCall, ChatMessage, Contact, SipAccount, format_duration, normalize_sip_uri
from ..storage import Storage
from .settings_qt import ContactEditorDialog, SettingsDialogQt

try:
    import winsound
except Exception:
    winsound = None

DIALPAD_ROWS = [
    [("1", ""), ("2", "ABC"), ("3", "DEF")],
    [("4", "GHI"), ("5", "JKL"), ("6", "MNO")],
    [("7", "PQRS"), ("8", "TUV"), ("9", "WXYZ")],
    [("*", ""), ("0", "+"), ("#", "")],
]

STATE_RU = {
    "idle": "Ожидание",
    "incoming": "Входящий звонок...",
    "outgoing_init": "Набор номера...",
    "outgoing_progress": "Соединение...",
    "ringing": "Гудки...",
    "early_media": "Раннее медиа...",
    "connected": "Подключено",
    "streams_running": "Разговор",
    "pausing": "Постановка на удержание...",
    "paused": "На удержании",
    "resuming": "Возобновление...",
    "paused_by_remote": "Удержано собеседником",
    "end": "Завершён",
    "error": "Ошибка звонка",
}

QT_STYLESHEET = """
QMainWindow, QDialog, QMessageBox {
    background-color: #181a1f;
    color: #f0f2f5;
    font-family: "Segoe UI", "Ubuntu", sans-serif;
    font-size: 13px;
}
QWidget { color: #f0f2f5; }
QLabel, QCheckBox { background: transparent; color: #f0f2f5; }
QCheckBox:disabled { color: #7b8494; }
QScrollArea { background-color: #1e2128; border: none; }
QScrollArea > QWidget > QWidget { background-color: #1e2128; color: #f0f2f5; }
QScrollBar:vertical {
    background: #181a1f; width: 10px; margin: 0; border-radius: 5px;
}
QScrollBar::handle:vertical {
    background: #3a404e; min-height: 24px; border-radius: 5px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QTabWidget::pane { border: 1px solid #2a2e37; border-radius: 10px; background: #1e2128; }
QTabBar::tab {
    background: #181a1f; color: #a7b0be; padding: 8px 14px;
    border-top-left-radius: 8px; border-top-right-radius: 8px; margin-right: 2px;
}
QTabBar::tab:selected { background: #262b35; color: #ffffff; font-weight: 600; }
QLineEdit, QComboBox, QSpinBox, QListWidget {
    background: #232730; color: #f0f2f5; border: 1px solid #343a46;
    border-radius: 8px; padding: 6px 10px;
}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {
    background: #1b1e25; color: #7b8494; border-color: #292e38;
}
QComboBox QAbstractItemView {
    background: #232730; color: #f0f2f5; border: 1px solid #343a46;
    selection-background-color: #1c71d8; selection-color: #ffffff;
}
QMenu {
    background: #232730; color: #f0f2f5; border: 1px solid #343a46;
}
QMenu::item:selected { background: #1c71d8; color: #ffffff; }
QToolTip {
    background-color: #232730; color: #f0f2f5; border: 1px solid #3a404e; padding: 4px 6px;
}
QProgressBar {
    background: #232730; color: #f0f2f5; border: 1px solid #343a46;
    border-radius: 6px; text-align: center; min-height: 18px;
}
QProgressBar::chunk { background: #1c71d8; border-radius: 5px; }
QPushButton {
    background: #2a2f3a; color: #f0f2f5; border: 1px solid #3a404e;
    border-radius: 8px; padding: 6px 12px;
}
QPushButton:hover { background: #353c4a; }
QPushButton:checked { background: #1c71d8; border-color: #3584e4; color: #ffffff; }
QPushButton:disabled { background: #20242c; color: #7b8494; border-color: #2c313d; }
QFrame#dialerCard {
    background: #22262f; border: 1px solid #313744; border-radius: 20px;
}
QLineEdit#dialEntry {
    background: #181b22; border: 1px solid #343b49; border-radius: 14px;
    font-size: 20px; font-weight: 600; padding: 10px 14px;
}
QPushButton#dialKey {
    min-width: 64px; max-width: 64px; min-height: 64px; max-height: 64px;
    border-radius: 32px; background: #2b303c; border: 1px solid #3a4150;
    font-size: 18px; font-weight: 700;
}
QPushButton#dialKey:hover { background: #2f4361; border-color: #3584e4; }
QPushButton#callHeroBtn {
    min-width: 62px; max-width: 62px; min-height: 62px; max-height: 62px;
    border-radius: 31px; background: #26a269; border: none;
    color: #ffffff; font-size: 16px; font-weight: 700;
}
QPushButton#callHeroBtn:hover { background: #2ec27e; }
QPushButton#callVideoBtn {
    min-width: 50px; max-width: 50px; min-height: 50px; max-height: 50px;
    border-radius: 25px; background: #1c71d8; border: none; color: #ffffff;
}
QPushButton#callVideoBtn:hover { background: #3584e4; }
QPushButton#callSecBtn {
    min-width: 50px; max-width: 50px; min-height: 50px; max-height: 50px;
    border-radius: 25px; background: #2c313d; border: 1px solid #3e4556;
}
QPushButton#hangupBtn {
    min-width: 56px; min-height: 44px; border-radius: 22px;
    background: #e01b24; border: none; color: #ffffff; font-weight: 700;
}
QPushButton#hangupBtn:hover { background: #f66151; }
QFrame#incomingBanner {
    background: #1b4332; border: 1px solid #2ec27e; border-radius: 10px; padding: 6px;
}
QFrame#zrtpVerified {
    background: #1b5e3c; border: 1px solid #2ec27e; border-radius: 10px; padding: 6px;
}
QFrame#zrtpUnverified {
    background: #6d4c00; border: 1px solid #f5c211; border-radius: 10px; padding: 6px;
}
QFrame#zrtpNone {
    background: #252a34; border: 1px solid #3a404d; border-radius: 10px; padding: 6px;
}
"""


class WindowsSoundAlerts:
    def __init__(self) -> None:
        self._ring_timer = QTimer()
        self._ring_timer.setInterval(2000)
        self._ring_timer.timeout.connect(self._beep_ring)
        self._custom_ring_path: str = ""
        self._playing_wav = False

    def set_custom_ringtone(self, path: str) -> None:
        self._custom_ring_path = path or ""

    @staticmethod
    def _find_default_ringtone() -> str:
        candidates = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(os.path.join(meipass, "assets", "ringtone.wav"))
        if getattr(sys, "frozen", False):
            exe_dir = os.path.dirname(os.path.abspath(sys.executable))
            candidates.append(os.path.join(exe_dir, "assets", "ringtone.wav"))
            candidates.append(os.path.join(exe_dir, "_internal", "assets", "ringtone.wav"))
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        candidates.append(os.path.join(base_dir, "assets", "ringtone.wav"))
        for p in candidates:
            if os.path.isfile(p):
                return p
        return ""

    def start_ringing(self) -> None:
        self.stop_ringing()
        if winsound is not None:
            ring_file = (
                self._custom_ring_path
                if (self._custom_ring_path and os.path.isfile(self._custom_ring_path)
                    and self._custom_ring_path.lower().endswith(".wav"))
                else self._find_default_ringtone()
            )
            if ring_file:
                try:
                    winsound.PlaySound(
                        ring_file,
                        winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP,
                    )
                    self._playing_wav = True
                    return
                except Exception:
                    self._playing_wav = False
        self._beep_ring()
        if not self._ring_timer.isActive():
            self._ring_timer.start()

    def stop_ringing(self) -> None:
        self._ring_timer.stop()
        if self._playing_wav and winsound is not None:
            self._playing_wav = False
            try:
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass

    def _beep_ring(self) -> None:
        if winsound is not None:
            try:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            except Exception:
                pass

    def play_message_chime(self) -> None:
        if winsound is not None:
            try:
                winsound.MessageBeep(winsound.MB_OK)
            except Exception:
                pass


class ZPhoneQtWindow(QMainWindow):
    def __init__(self, controller: PhoneController, app_icon: QIcon) -> None:
        super().__init__()
        self.controller = controller
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.setWindowIcon(app_icon)
        self.resize(470, 690)
        self.setMinimumSize(390, 560)

        self._accounts_cache: List[SipAccount] = []
        self._updating_acc = False
        self._incoming_call_id: Optional[int] = None
        self._current_peer_uri: Optional[str] = None
        self._current_account_id = 0
        self._current_target = ""
        self._sound = WindowsSoundAlerts()
        self._force_quit = False
        self._cleaned_up = False

        # Tray icon (keep strong reference to QMenu so Python GC does not destroy it)
        self.tray = QSystemTrayIcon(app_icon, self)
        self.tray_menu = QMenu(self)
        act_show = QAction(tr("Показать / скрыть ZPhone"), self)
        act_show.triggered.connect(self.toggle_visible)
        act_about = QAction(tr("О программе"), self)
        act_about.triggered.connect(lambda: (self.showNormal(), self.activateWindow(), self.open_settings(initial_tab=4)))
        act_quit = QAction(tr("Выход"), self)
        act_quit.triggered.connect(self.quit_completely)
        self.tray_menu.addAction(act_show)
        self.tray_menu.addAction(act_about)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction(act_quit)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

        # Root layout
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Header bar: status dot + account combo + settings
        hdr = QHBoxLayout()
        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color: #77767b; font-size: 16px;")
        hdr.addWidget(self.status_dot)

        self.acc_combo = QComboBox()
        self.acc_combo.currentIndexChanged.connect(self._on_account_changed)
        hdr.addWidget(self.acc_combo, 1)

        if self.controller.is_demo:
            demo_btn = QPushButton("Тест вх.")
            demo_btn.setToolTip("Тест входящего видеозвонка (демо)")
            demo_btn.clicked.connect(self._on_demo_incoming)
            hdr.addWidget(demo_btn)

        settings_btn = QPushButton("Настройки")
        settings_btn.clicked.connect(self.open_settings)
        hdr.addWidget(settings_btn)
        root.addLayout(hdr)

        # Demo banner if native DLL missing
        if self.controller.is_demo:
            demo_lbl = QLabel(
                "Демо-режим: нативный движок zphone_engine.dll не найден — звонки эмулируются."
            )
            demo_lbl.setWordWrap(True)
            demo_lbl.setStyleSheet("background:#3d2f00; color:#ffd166; padding:6px 10px; border-radius:8px;")
            root.addWidget(demo_lbl)

        # Incoming call banner
        self.incoming_frame = QFrame()
        self.incoming_frame.setObjectName("incomingBanner")
        in_lay = QHBoxLayout(self.incoming_frame)
        self.incoming_lbl = QLabel("Входящий звонок")
        in_lay.addWidget(self.incoming_lbl, 1)
        b_aud = QPushButton("Ответить")
        b_aud.clicked.connect(lambda: self._accept_incoming(False))
        b_vid = QPushButton("Видео")
        b_vid.clicked.connect(lambda: self._accept_incoming(True))
        b_dec = QPushButton("Отклонить")
        b_dec.clicked.connect(self._decline_incoming)
        for b in (b_aud, b_vid, b_dec):
            in_lay.addWidget(b)
        self.incoming_frame.setVisible(False)
        root.addWidget(self.incoming_frame)

        # Tabs
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_dialer_tab(), "Набор")
        self.tabs.addTab(self._build_call_tab(), "Звонок")
        self.tabs.addTab(self._build_chat_tab(), "Чаты")
        self.tabs.addTab(self._build_history_tab(), "История")
        self.tabs.addTab(self._build_contacts_tab(), "Контакты")
        root.addWidget(self.tabs, 1)

        self.setCentralWidget(central)

        # Timers for video frames & call duration
        self._video_timer = QTimer(self)
        self._video_timer.setInterval(33)
        self._video_timer.timeout.connect(self._poll_call_video)

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._refresh_call_qos)

        # Controller subscriptions
        self.controller.subscribe("accounts_changed", self._refresh_accounts_header)
        self.controller.subscribe("calls_changed", self._refresh_calls)
        self.controller.subscribe("call_encryption_changed", lambda _c: self._refresh_calls())
        self.controller.subscribe("call_stats_updated", lambda _c: self._refresh_call_qos())
        self.controller.subscribe("mic_muted_changed", lambda _m: self._refresh_calls())
        self.controller.subscribe("incoming_call", self._on_incoming_call)
        self.controller.subscribe("stop_ringing", self._sound.stop_ringing)
        self.controller.subscribe("message_received", self._on_message_received)
        self.controller.subscribe("messages_changed", self._on_messages_changed)
        self.controller.subscribe("history_changed", self._refresh_history)
        self.controller.subscribe("call_limit_reached", self._on_call_limit_reached)

        self._refresh_accounts_header()
        self._refresh_quick_dial()
        self._refresh_calls()
        self._refresh_conversations()
        self._refresh_history()
        translate_qt_tree(self)
        self._refresh_contacts()

    # =========================================================================
    # Tab 1: Dialer (compact sleek card + collapsible Quick Dial)
    # =========================================================================
    def _build_dialer_tab(self) -> QWidget:
        w = QWidget()
        outer = QHBoxLayout(w)
        outer.setContentsMargins(6, 6, 6, 6)

        left = QVBoxLayout()
        top_bar = QHBoxLayout()
        top_bar.addStretch()
        self.quick_btn = QPushButton("★ Быстрый набор ◂")
        self.quick_btn.setCheckable(True)
        self.quick_btn.toggled.connect(self._toggle_quick_dial)
        top_bar.addWidget(self.quick_btn)
        left.addLayout(top_bar)

        left.addStretch()
        card = QFrame()
        card.setObjectName("dialerCard")
        card.setMaximumWidth(340)
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(18, 18, 18, 20)
        card_lay.setSpacing(14)

        entry_row = QHBoxLayout()
        self.dial_entry = QLineEdit()
        self.dial_entry.setObjectName("dialEntry")
        self.dial_entry.setAlignment(Qt.AlignCenter)
        self.dial_entry.setPlaceholderText("Номер или sip:user@domain")
        self.dial_entry.returnPressed.connect(lambda: self._start_call(self.dial_entry.text(), False))
        entry_row.addWidget(self.dial_entry, 1)

        bksp = QPushButton("⌫")
        bksp.setFixedWidth(40)
        bksp.clicked.connect(lambda: self.dial_entry.setText(self.dial_entry.text()[:-1]))
        entry_row.addWidget(bksp)
        card_lay.addLayout(entry_row)

        grid = QGridLayout()
        grid.setSpacing(12)
        for r, row in enumerate(DIALPAD_ROWS):
            for c, (d, letters) in enumerate(row):
                txt = f"{d}\n{letters}" if letters else d
                b = QPushButton(txt)
                b.setObjectName("dialKey")
                b.clicked.connect(lambda _=False, digit=d: self.dial_entry.setText(self.dial_entry.text() + digit))
                grid.addWidget(b, r, c, Qt.AlignCenter)
        card_lay.addLayout(grid)

        dock = QHBoxLayout()
        dock.addStretch()
        b_msg = QPushButton("✉")
        b_msg.setObjectName("callSecBtn")
        b_msg.setToolTip("SIP-сообщение")
        b_msg.clicked.connect(lambda: self._open_chat(self.dial_entry.text()))

        b_call = QPushButton("📞")
        b_call.setObjectName("callHeroBtn")
        b_call.setToolTip("Аудиозвонок")
        b_call.clicked.connect(lambda: self._start_call(self.dial_entry.text(), False))

        b_vid = QPushButton("📹")
        b_vid.setObjectName("callVideoBtn")
        b_vid.setToolTip("Видеозвонок")
        b_vid.clicked.connect(lambda: self._start_call(self.dial_entry.text(), True))

        dock.addWidget(b_msg)
        dock.addSpacing(16)
        dock.addWidget(b_call)
        dock.addSpacing(16)
        dock.addWidget(b_vid)
        dock.addStretch()
        card_lay.addLayout(dock)

        card_wrap = QHBoxLayout()
        card_wrap.addStretch()
        card_wrap.addWidget(card)
        card_wrap.addStretch()
        left.addLayout(card_wrap)
        left.addStretch()
        outer.addLayout(left, 1)

        # Collapsible Quick Dial drawer
        self.quick_panel = QWidget()
        self.quick_panel.setFixedWidth(250)
        q_lay = QVBoxLayout(self.quick_panel)
        q_lay.addWidget(QLabel("<b>Быстрый набор</b>"))
        self.quick_list = QListWidget()
        self.quick_list.itemDoubleClicked.connect(self._on_quick_call)
        q_lay.addWidget(self.quick_list)
        self.quick_panel.setVisible(False)
        outer.addWidget(self.quick_panel)
        return w

    def _toggle_quick_dial(self, opened: bool) -> None:
        self.quick_panel.setVisible(opened)
        self.quick_btn.setText(tr("★ Быстрый набор ▸" if opened else "★ Быстрый набор ◂"))

    def _refresh_quick_dial(self) -> None:
        self.quick_list.clear()
        favs = self.controller.storage.list_contacts(favorites_only=True)
        items = favs if favs else self.controller.storage.list_contacts()[:8]
        for c in items:
            it = QListWidgetItem(f"{c.name}\n{c.sip_uri}")
            it.setData(Qt.UserRole, c.sip_uri)
            self.quick_list.addItem(it)

    def _on_quick_call(self, item: QListWidgetItem) -> None:
        uri = item.data(Qt.UserRole)
        if uri:
            self._start_call(uri, False)

    # =========================================================================
    # Tab 2: Active Call (Video + PiP + ZRTP SAS + Hold/Mute/DTMF/Record/Transfer)
    # =========================================================================
    def _build_call_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        self.call_empty_lbl = QLabel("Нет активных звонков.\nНаберите номер на вкладке «Набор».")
        self.call_empty_lbl.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.call_empty_lbl)

        self.call_active_box = QWidget()
        ac = QVBoxLayout(self.call_active_box)
        ac.setContentsMargins(0, 0, 0, 0)

        # ZRTP security card
        self.zrtp_frame = QFrame()
        self.zrtp_frame.setObjectName("zrtpNone")
        z_lay = QHBoxLayout(self.zrtp_frame)
        self.zrtp_lbl = QLabel("Шифрование: ожидание...")
        self.zrtp_lbl.setWordWrap(True)
        z_lay.addWidget(self.zrtp_lbl, 1)
        self.zrtp_sas_lbl = QLabel("")
        self.zrtp_sas_lbl.setStyleSheet("font-family: Consolas, monospace; font-size: 16px; font-weight: 800; padding: 2px 8px; background: rgba(0,0,0,0.35); border-radius: 6px;")
        self.zrtp_sas_lbl.setVisible(False)
        z_lay.addWidget(self.zrtp_sas_lbl)
        self.zrtp_btn = QPushButton("Подтвердить SAS")
        self.zrtp_btn.setVisible(False)
        self.zrtp_btn.clicked.connect(self._on_toggle_zrtp_verify)
        z_lay.addWidget(self.zrtp_btn)
        ac.addWidget(self.zrtp_frame)

        # Peer & QoS info
        self.call_peer_lbl = QLabel("")
        self.call_peer_lbl.setAlignment(Qt.AlignCenter)
        self.call_peer_lbl.setStyleSheet("font-size: 18px; font-weight: 700;")
        ac.addWidget(self.call_peer_lbl)

        self.call_qos_lbl = QLabel("00:00")
        self.call_qos_lbl.setAlignment(Qt.AlignCenter)
        self.call_qos_lbl.setStyleSheet("color: #9aa4b2; font-family: Consolas, monospace;")
        ac.addWidget(self.call_qos_lbl)

        self.call_limit_lbl = QLabel("")
        self.call_limit_lbl.setAlignment(Qt.AlignCenter)
        self.call_limit_lbl.setStyleSheet("color: #ffd166; font-weight: 700; font-size: 13px;")
        self.call_limit_lbl.setVisible(False)
        ac.addWidget(self.call_limit_lbl)

        # Video stage (Remote + Local PiP)
        vid_row = QHBoxLayout()
        self.remote_vid_lbl = QLabel("Аудиозвонок")
        self.remote_vid_lbl.setAlignment(Qt.AlignCenter)
        self.remote_vid_lbl.setMinimumHeight(240)
        self.remote_vid_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.remote_vid_lbl.setStyleSheet("background: #101216; border-radius: 12px;")
        vid_row.addWidget(self.remote_vid_lbl, 1)

        self.local_pip_lbl = QLabel()
        self.local_pip_lbl.setFixedSize(128, 72)
        self.local_pip_lbl.setAlignment(Qt.AlignCenter)
        self.local_pip_lbl.setStyleSheet("background: #0a0c0f; border: 1px solid #444; border-radius: 8px;")
        self.local_pip_lbl.setVisible(False)
        vid_row.addWidget(self.local_pip_lbl, 0, Qt.AlignBottom)
        ac.addLayout(vid_row, 1)

        # DTMF 4x4 keypad (0-9, A-D, *, #)
        self.dtmf_box = QWidget()
        d_grid = QGridLayout(self.dtmf_box)
        d_grid.setContentsMargins(0, 4, 0, 4)
        d_grid.setSpacing(6)
        dtmf_rows = [
            ["1", "2", "3", "A"],
            ["4", "5", "6", "B"],
            ["7", "8", "9", "C"],
            ["*", "0", "#", "D"],
        ]
        for r_idx, row in enumerate(dtmf_rows):
            for c_idx, ch in enumerate(row):
                b = QPushButton(ch)
                b.setMinimumHeight(34)
                b.clicked.connect(lambda _=False, c=ch: self._send_dtmf(c))
                d_grid.addWidget(b, r_idx, c_idx)
        self.dtmf_box.setVisible(False)
        ac.addWidget(self.dtmf_box)

        # Controls (2-row grid + Hangup so it fits cleanly inside 390-470px width)
        ctrl_grid = QGridLayout()
        ctrl_grid.setSpacing(6)
        self.btn_mute = QPushButton("Микр.")
        self.btn_mute.setCheckable(True)
        self.btn_mute.clicked.connect(lambda: self.controller.toggle_mute())
        self.btn_vid = QPushButton("Видео")
        self.btn_vid.setCheckable(True)
        self.btn_vid.clicked.connect(self._toggle_video)
        self.btn_cam = QPushButton("Камера")
        self.btn_cam.setCheckable(True)
        self.btn_cam.setToolTip("Выключить / включить камеру")
        self.btn_cam.clicked.connect(self._toggle_camera)
        self.btn_hold = QPushButton("Hold")
        self.btn_hold.setCheckable(True)
        self.btn_hold.clicked.connect(self._toggle_hold)
        self.btn_dtmf = QPushButton("DTMF")
        self.btn_dtmf.setCheckable(True)
        self.btn_dtmf.toggled.connect(self.dtmf_box.setVisible)
        self.btn_rec = QPushButton("Запись")
        self.btn_rec.setCheckable(True)
        self.btn_rec.clicked.connect(self._toggle_record)
        self.btn_xfer = QPushButton("Перевод")
        self.btn_xfer.clicked.connect(self._on_transfer)
        self.btn_stats = QPushButton("Инфо")
        self.btn_stats.setToolTip("Статистика текущего звонка")
        self.btn_stats.clicked.connect(self._on_show_stats)
        self.btn_hangup = QPushButton("Сброс")
        self.btn_hangup.setObjectName("hangupBtn")
        self.btn_hangup.clicked.connect(self._hangup_current)

        for col, b in enumerate((self.btn_mute, self.btn_vid, self.btn_cam, self.btn_hold)):
            ctrl_grid.addWidget(b, 0, col)
        for col, b in enumerate((self.btn_dtmf, self.btn_rec, self.btn_xfer, self.btn_stats)):
            ctrl_grid.addWidget(b, 1, col)
        ctrl_grid.addWidget(self.btn_hangup, 2, 0, 1, 4)
        ac.addLayout(ctrl_grid)

        self.call_active_box.setVisible(False)
        lay.addWidget(self.call_active_box)
        return w

    def _selected_call(self) -> Optional[ActiveCall]:
        cid = self.controller.selected_call_id
        if cid and cid in self.controller.active_calls:
            return self.controller.active_calls[cid]
        if self.controller.active_calls:
            first = next(iter(self.controller.active_calls.values()))
            self.controller.selected_call_id = first.call_id
            return first
        return None

    def _refresh_calls(self) -> None:
        # Incoming banner
        inc = next(
            (c for c in self.controller.active_calls.values() if c.state in ("incoming", "incoming_early_media")),
            None,
        )
        if inc:
            self._incoming_call_id = inc.call_id
            kind = tr("Входящий видеозвонок" if inc.remote_video else "Входящий звонок")
            self.incoming_lbl.setText(f"{kind}: {inc.remote_name} ({inc.remote_uri})")
            self.incoming_frame.setVisible(True)
        else:
            self._incoming_call_id = None
            self.incoming_frame.setVisible(False)
            self._sound.stop_ringing()

        call = self._selected_call()
        has_call = call is not None
        self.call_empty_lbl.setVisible(not has_call)
        self.call_active_box.setVisible(has_call)

        if has_call:
            if not self._video_timer.isActive():
                self._video_timer.start()
            if not self._clock_timer.isActive():
                self._clock_timer.start()
        else:
            self._video_timer.stop()
            self._clock_timer.stop()
            self.remote_vid_lbl.setPixmap(QPixmap())
            self.remote_vid_lbl.setText(tr("Аудиозвонок"))
            self.local_pip_lbl.clear()
            self.local_pip_lbl.setVisible(False)
            self._update_tab_badges()
            return

        st = tr(STATE_RU.get(call.state, call.state))
        if call.is_recording:
            st += tr(" • ● ЗАПИСЬ")
        self.call_peer_lbl.setText(f"{call.remote_name}\n{st}")
        rem = self.controller.get_call_remaining_limit(call.call_id)
        if rem is not None:
            self.call_limit_lbl.setText(tr(f"Лимит Opus DRED: осталось {rem} сек"))
            self.call_limit_lbl.setVisible(True)
        else:
            self.call_limit_lbl.setVisible(False)

        if call.encryption_mode == "ZRTP":
            algo = " / ".join(x for x in (call.cipher_algo, call.key_agreement) if x)
            self.zrtp_frame.setObjectName("zrtpVerified" if call.sas_verified else "zrtpUnverified")
            self.zrtp_lbl.setText(
                tr(f"ZRTP подтверждён ({algo})" if call.sas_verified else f"ZRTP — сверьте SAS ({algo})")
            )
            self.zrtp_sas_lbl.setText(call.sas_token or "----")
            self.zrtp_sas_lbl.setVisible(bool(call.sas_token))
            self.zrtp_btn.setText(tr("Сбросить" if call.sas_verified else "Подтвердить SAS"))
            self.zrtp_btn.setVisible(bool(call.sas_token))
        elif call.encrypted:
            self.zrtp_frame.setObjectName("zrtpVerified")
            self.zrtp_lbl.setText(tr(f"Шифрование: {call.encryption_mode}"))
            self.zrtp_sas_lbl.setVisible(False)
            self.zrtp_btn.setVisible(False)
        else:
            self.zrtp_frame.setObjectName("zrtpNone")
            self.zrtp_lbl.setText(tr("Без шифрования (ожидание ZRTP/SRTP...)"))
            self.zrtp_sas_lbl.setVisible(False)
            self.zrtp_btn.setVisible(False)
        self.zrtp_frame.style().unpolish(self.zrtp_frame)
        self.zrtp_frame.style().polish(self.zrtp_frame)

        self.btn_mute.setChecked(self.controller.is_mic_muted())
        self.btn_vid.setChecked(call.has_video)
        self.btn_vid.setEnabled(call.state == "streams_running")
        self.btn_cam.setEnabled(call.has_video)
        self.btn_cam.setChecked(not call.camera_enabled)
        self.btn_hold.setChecked(call.is_paused)
        self.btn_rec.setChecked(call.is_recording)
        if not call.has_video:
            self.local_pip_lbl.clear()
            self.local_pip_lbl.setVisible(False)
            if self.remote_vid_lbl.pixmap() is not None and not self.remote_vid_lbl.pixmap().isNull():
                self.remote_vid_lbl.setPixmap(QPixmap())
                self.remote_vid_lbl.setText(tr("Аудиозвонок"))
        elif not call.camera_enabled:
            self.local_pip_lbl.clear()
            self.local_pip_lbl.setVisible(False)
        self._refresh_call_qos()
        self._update_tab_badges()

    def _refresh_call_qos(self) -> None:
        call = self._selected_call()
        if not call:
            return
        dur = call.duration_sec
        if call.connected_at:
            dur = max(dur, int(time.time()) - call.connected_at)
        parts = [format_duration(dur)]
        if call.audio_codec:
            parts.append(tr(call.audio_codec))
        if call.rtt_ms > 0:
            parts.append(f"RTT {call.rtt_ms:.0f}ms")
        if call.jitter_ms > 0:
            parts.append(f"Jit {call.jitter_ms:.1f}ms")
        if call.loss_rate > 0:
            parts.append(f"Loss {call.loss_rate:.1f}%")
        self.call_qos_lbl.setText("  •  ".join(parts))

    def _poll_call_video(self) -> None:
        call = self._selected_call()
        if not call or not call.has_video:
            return
        rem = self.controller.engine.poll_video_frame(VIDEO_REMOTE)
        if rem is not None:
            data, w, h, stride = rem
            img = QImage(data, w, h, stride, QImage.Format_RGB888).copy()
            self.remote_vid_lbl.setPixmap(
                QPixmap.fromImage(img).scaled(
                    self.remote_vid_lbl.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
            )
        prev = self.controller.engine.poll_video_frame(VIDEO_PREVIEW)
        if prev is not None and call.camera_enabled:
            data, w, h, stride = prev
            img = QImage(data, w, h, stride, QImage.Format_RGB888).copy()
            self.local_pip_lbl.setPixmap(
                QPixmap.fromImage(img).scaled(
                    self.local_pip_lbl.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
            )
            self.local_pip_lbl.setVisible(True)

    def _on_toggle_zrtp_verify(self) -> None:
        call = self._selected_call()
        if call:
            self.controller.set_zrtp_verified(call.call_id, not call.sas_verified)

    def _toggle_video(self) -> None:
        call = self._selected_call()
        if call and not self.controller.toggle_video(call.call_id):
            self.btn_vid.setChecked(call.has_video)
            QMessageBox.warning(self, tr("Видео"), tr("Не удалось переключить видео"))

    def _toggle_camera(self) -> None:
        call = self._selected_call()
        if call:
            self.controller.toggle_camera(call.call_id)
            if not call.camera_enabled:
                self.local_pip_lbl.clear()
                self.local_pip_lbl.setVisible(False)

    def _toggle_hold(self) -> None:
        call = self._selected_call()
        if call:
            self.controller.toggle_hold(call.call_id)

    def _toggle_record(self) -> None:
        call = self._selected_call()
        if call:
            self.controller.toggle_recording(call.call_id)

    def _send_dtmf(self, ch: str) -> None:
        call = self._selected_call()
        if call:
            self.controller.send_dtmf(call.call_id, ch)

    def _hangup_current(self) -> None:
        call = self._selected_call()
        if call:
            self.controller.hangup_call(call.call_id)

    def _on_transfer(self) -> None:
        call = self._selected_call()
        if not call:
            return
        target, ok = QInputDialog.getText(
            self, tr("Перевод звонка"), tr("Введите SIP URI или номер для перевода:")
        )
        if ok and target.strip():
            self.controller.blind_transfer(call.call_id, target.strip())

    def _on_show_stats(self) -> None:
        call = self._selected_call()
        if not call:
            return
        dur = max(call.duration_sec, int(time.time()) - call.connected_at) if call.connected_at else call.duration_sec
        lines = [
            tr(f"Собеседник: {call.remote_name} ({call.remote_uri})"),
            tr(f"Состояние: {STATE_RU.get(call.state, call.state)}"),
            tr(f"Длительность: {format_duration(dur)}"),
            tr(f"Аудиокодек: {call.audio_codec or '—'}"),
        ]
        if call.audio_fmtp:
            lines.append(f"FMTP: {call.audio_fmtp}")
        if call.video_codec:
            lines.append(tr(f"Видеокодек: {call.video_codec}"))
        lines.extend([
            tr(f"RTT: {call.rtt_ms:.1f} мс"),
            tr(f"Jitter: {call.jitter_ms:.1f} мс"),
            tr(f"Потери пакетов: {call.loss_rate:.1f}%"),
            tr(f"Битрейт: ↓{call.down_kbps:.1f} / ↑{call.up_kbps:.1f} кбит/с"),
            tr(f"Шифрование: {call.encryption_mode}{' (SAS ✓)' if call.sas_verified else ''}"),
        ])
        if call.cipher_algo or call.key_agreement:
            lines.append(f"ZRTP: {call.cipher_algo} / {call.key_agreement}")
        QMessageBox.information(self, tr("Статистика звонка"), "\n".join(lines))

    # =========================================================================
    # Tab 3: SIP MESSAGE Chats
    # =========================================================================
    def _build_chat_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        splitter = QSplitter(Qt.Horizontal)

        left = QWidget()
        l_lay = QVBoxLayout(left)
        l_lay.setContentsMargins(0, 0, 0, 0)
        new_btn = QPushButton("+ Новый чат")
        new_btn.clicked.connect(self._new_chat)
        l_lay.addWidget(new_btn)
        self.conv_list = QListWidget()
        self.conv_list.currentItemChanged.connect(self._on_conv_selected)
        l_lay.addWidget(self.conv_list)
        splitter.addWidget(left)

        right = QWidget()
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(6, 0, 0, 0)
        self.chat_hdr = QLabel("Выберите диалог")
        self.chat_hdr.setStyleSheet("font-weight: 700;")
        r_lay.addWidget(self.chat_hdr)

        self.msg_list = QListWidget()
        self.msg_list.setWordWrap(True)
        r_lay.addWidget(self.msg_list, 1)

        comp = QHBoxLayout()
        self.msg_entry = QLineEdit()
        self.msg_entry.setPlaceholderText("Введите SIP MESSAGE...")
        self.msg_entry.returnPressed.connect(self._send_chat_msg)
        send_btn = QPushButton("Отправить")
        send_btn.clicked.connect(self._send_chat_msg)
        comp.addWidget(self.msg_entry, 1)
        comp.addWidget(send_btn)
        r_lay.addLayout(comp)
        splitter.addWidget(right)
        splitter.setSizes([150, 290])

        lay.addWidget(splitter)
        return w

    def _new_chat(self) -> None:
        uri, ok = QInputDialog.getText(self, tr("Новый SIP-чат"), tr("SIP-адрес или номер:"))
        if ok and uri.strip():
            self._open_chat(uri.strip())

    def _open_chat(self, peer_uri: str) -> None:
        target, account_id = self.controller.conversation_target(peer_uri)
        norm = normalize_sip_uri(target)
        if not norm:
            return
        self._current_peer_uri = norm
        self._current_account_id = account_id
        self._current_target = target
        self.controller.storage.mark_conversation_read(norm, account_id=account_id)
        self.tabs.setCurrentIndex(2)
        self._refresh_conversations()
        self._refresh_chat_thread()
        self._update_tab_badges()

    def _on_conv_selected(self, cur: Optional[QListWidgetItem], _prev) -> None:
        if not cur:
            return
        uri = cur.data(Qt.UserRole)
        if uri:
            account_id = cur.data(Qt.UserRole + 1)
            self._current_peer_uri = uri
            self._current_account_id = account_id
            self._current_target = uri
            self.controller.storage.mark_conversation_read(uri, account_id=account_id)
            self._refresh_chat_thread()
            self._update_tab_badges()

    def _on_messages_changed(self, peer_uri: str, account_id: int) -> None:
        if (
            self._current_peer_uri
            and account_id == self._current_account_id
            and peer_uri.lower() == self._current_peer_uri.lower()
            and self.isVisible()
            and self.isActiveWindow()
            and self.tabs.currentIndex() == 2
        ):
            self.controller.storage.mark_conversation_read(self._current_peer_uri, account_id=account_id)
        self._refresh_conversations()
        self._refresh_chat_thread()
        self._update_tab_badges()

    def _refresh_conversations(self) -> None:
        self.conv_list.blockSignals(True)
        self.conv_list.clear()
        for conv in self.controller.storage.list_conversations():
            badge = f" ({conv.unread_count})" if conv.unread_count else ""
            account = self.controller.storage.get_account(conv.account_id)
            name = f"{conv.peer_name} · {account.aor}" if account else conv.peer_name
            it = QListWidgetItem(f"{name}{badge}\n{conv.last_body[:36]}")
            it.setData(Qt.UserRole, conv.peer_uri)
            it.setData(Qt.UserRole + 1, conv.account_id)
            self.conv_list.addItem(it)
            if (self._current_peer_uri and conv.account_id == self._current_account_id
                    and conv.peer_uri.lower() == self._current_peer_uri.lower()):
                self.conv_list.setCurrentItem(it)
        self.conv_list.blockSignals(False)

    def _refresh_chat_thread(self) -> None:
        self.msg_list.clear()
        if not self._current_peer_uri:
            return
        name = self.controller.storage.resolve_name(self._current_peer_uri)
        self.chat_hdr.setText(f"{name} ({self._current_peer_uri})")
        for m in self.controller.storage.get_messages(self._current_peer_uri, account_id=self._current_account_id):
            ts = datetime.datetime.fromtimestamp(m.timestamp).strftime("%H:%M")
            prefix = tr("Вы") if m.direction == "out" else name
            it = QListWidgetItem(f"[{ts}] {prefix}: {m.body}")
            if m.direction == "out":
                it.setTextAlignment(Qt.AlignRight)
            self.msg_list.addItem(it)
        self.msg_list.scrollToBottom()

    def _send_chat_msg(self) -> None:
        if not self._current_peer_uri:
            return
        text = self.msg_entry.text().strip()
        if not text:
            return
        if self.controller.send_sip_message(self._current_target, text, account_id=self._current_account_id):
            self.msg_entry.clear()

    # =========================================================================
    # Tab 4: Call History
    # =========================================================================
    def _build_history_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        bar = QHBoxLayout()
        self.hist_filter = QComboBox()
        for fid, lbl in [("all", "Все"), ("missed", "Пропущенные"), ("incoming", "Входящие"), ("outgoing", "Исходящие"), ("video", "Видео")]:
            self.hist_filter.addItem(lbl, fid)
        self.hist_filter.currentIndexChanged.connect(lambda _i: self._refresh_history())
        bar.addWidget(self.hist_filter)
        save_c_btn = QPushButton("+ В контакты")
        save_c_btn.clicked.connect(self._save_history_to_contacts)
        bar.addWidget(save_c_btn)
        clr = QPushButton("Очистить")
        clr.clicked.connect(lambda: (self.controller.storage.clear_call_history(), self._refresh_history()))
        bar.addWidget(clr)
        lay.addLayout(bar)

        self.hist_list = QListWidget()
        self.hist_list.itemDoubleClicked.connect(
            lambda it: self._start_call(it.data(Qt.UserRole), False) if it.data(Qt.UserRole) else None
        )
        lay.addWidget(self.hist_list)
        return w

    def _refresh_history(self) -> None:
        self.hist_list.clear()
        fmode = self.hist_filter.currentData() or "all"
        for rec in self.controller.storage.list_call_history(filter_mode=fmode):
            ts = datetime.datetime.fromtimestamp(rec.started_at).strftime("%d.%m %H:%M")
            arrow = "↙" if rec.direction == "incoming" else "↗"
            enc = f" • {rec.encryption}{' ✓' if rec.zrtp_verified else ''}" if rec.encryption != "None" else ""
            it = QListWidgetItem(f"{arrow} {rec.remote_name} ({ts}) • {format_duration(rec.duration_sec)}{enc}")
            it.setData(Qt.UserRole, rec.remote_uri)
            it.setData(Qt.UserRole + 1, rec.remote_name)
            self.hist_list.addItem(it)

    def _save_history_to_contacts(self) -> None:
        it = self.hist_list.currentItem()
        if not it:
            return
        uri = it.data(Qt.UserRole) or ""
        name = it.data(Qt.UserRole + 1) or ""
        if not uri:
            return
        dlg = ContactEditorDialog(self, prefill_name=name, prefill_uri=uri)
        if dlg.exec() == QDialog.Accepted:
            self.controller.storage.save_contact(dlg.contact)
            self._refresh_contacts()
            self._refresh_history()

    # =========================================================================
    # Tab 5: Contacts
    # =========================================================================
    def _build_contacts_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        bar = QHBoxLayout()
        self.contact_search = QLineEdit()
        self.contact_search.setPlaceholderText("Поиск контактов...")
        self.contact_search.textChanged.connect(lambda _t: self._refresh_contacts())
        bar.addWidget(self.contact_search, 1)
        add_btn = QPushButton("+ Добавить")
        add_btn.clicked.connect(self._add_contact)
        del_btn = QPushButton("Удалить")
        del_btn.clicked.connect(self._delete_contact)
        bar.addWidget(add_btn)
        bar.addWidget(del_btn)
        lay.addLayout(bar)

        self.contacts_list = QListWidget()
        self.contacts_list.itemDoubleClicked.connect(
            lambda it: self._start_call(it.data(Qt.UserRole + 1), False) if it.data(Qt.UserRole + 1) else None
        )
        lay.addWidget(self.contacts_list)
        return w

    def _refresh_contacts(self) -> None:
        self.contacts_list.clear()
        for c in self.controller.storage.list_contacts(query=self.contact_search.text()):
            star = "★ " if c.favorite else ""
            it = QListWidgetItem(f"{star}{c.name} — {c.sip_uri}")
            it.setData(Qt.UserRole, c.id)
            it.setData(Qt.UserRole + 1, c.sip_uri)
            self.contacts_list.addItem(it)
        self._refresh_quick_dial()

    def _add_contact(self) -> None:
        dlg = ContactEditorDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self.controller.storage.save_contact(dlg.contact)
            self._refresh_contacts()

    def _delete_contact(self) -> None:
        it = self.contacts_list.currentItem()
        if it:
            self.controller.storage.delete_contact(it.data(Qt.UserRole))
            self._refresh_contacts()

    # =========================================================================
    # Common actions, notifications, tray
    # =========================================================================
    def _refresh_accounts_header(self) -> None:
        self._updating_acc = True
        try:
            self._accounts_cache = self.controller.get_accounts_with_status()
            self.acc_combo.clear()
            if not self._accounts_cache:
                self.acc_combo.addItem(tr("Нет SIP-аккаунта"))
                self.status_dot.setStyleSheet("color: #77767b; font-size: 16px;")
                return
            def_idx = 0
            for i, a in enumerate(self._accounts_cache):
                self.acc_combo.addItem(a.display_name or a.aor, a.id)
                if a.is_default:
                    def_idx = i
            self.acc_combo.setCurrentIndex(def_idx)
            st = self._accounts_cache[def_idx].reg_state
            col = {"ok": "#2ec27e", "progress": "#e5a50a", "failed": "#e01b24"}.get(st, "#77767b")
            self.status_dot.setStyleSheet(f"color: {col}; font-size: 16px;")
        finally:
            self._updating_acc = False

    def _on_account_changed(self, idx: int) -> None:
        if self._updating_acc or not (0 <= idx < len(self._accounts_cache)):
            return
        self.controller.set_default_account(self._accounts_cache[idx].id)

    def _start_call(self, target: str, with_video: bool) -> None:
        target = target.strip()
        if not target:
            return
        cid = self.controller.make_call(target, with_video=with_video)
        if cid > 0:
            self.tabs.setCurrentIndex(1)
        else:
            QMessageBox.warning(
                self, "ZPhone", tr("Не удалось совершить звонок — проверьте SIP-аккаунт и адрес.")
            )

    def _on_call_limit_reached(self, _call_id: int, limit_sec: int) -> None:
        QTimer.singleShot(
            0,
            lambda: QMessageBox.information(
                self,
                tr("Лимит Opus DRED"),
                tr(
                    f"Звонок завершён: без ключа активации Opus DRED ограничен {limit_sec} сек.\n\n"
                    f"Обычный Opus (без DRED) и другие кодеки работают без ограничений."
                ),
            ),
        )

    def _accept_incoming(self, with_video: bool) -> None:
        if self._incoming_call_id is not None:
            if self.controller.accept_call(self._incoming_call_id, with_video=with_video):
                self.tabs.setCurrentIndex(1)
            else:
                QMessageBox.warning(self, tr("Входящий звонок"), tr("Не удалось ответить на входящий звонок"))

    def _decline_incoming(self) -> None:
        if self._incoming_call_id is not None:
            self.controller.decline_call(self._incoming_call_id)

    def _on_incoming_call(self, call: ActiveCall) -> None:
        if self.controller.storage.get_setting("notifications_enabled", "1") == "1":
            self._sound.set_custom_ringtone(self.controller.storage.get_setting("ringtone_path", ""))
            self._sound.start_ringing()
            self.tray.showMessage(
                tr("Входящий видеозвонок" if call.remote_video else "Входящий звонок"),
                f"{call.remote_name}\n{call.remote_uri}",
                QSystemTrayIcon.Information,
                6000,
            )
        self.showNormal()
        self.activateWindow()

    def _on_message_received(self, msg: ChatMessage) -> None:
        if self.controller.storage.get_setting("notifications_enabled", "1") == "1":
            self._sound.play_message_chime()
            self.tray.showMessage(
                tr(f"SIP сообщение от {msg.peer_name}"),
                msg.body[:160],
                QSystemTrayIcon.Information,
                5000,
            )

    def _on_demo_incoming(self) -> None:
        if isinstance(self.controller.engine, DemoEngine):
            self.controller.engine.simulate_incoming_call(with_video=True)

    def _update_tab_badges(self) -> None:
        nc = len(self.controller.active_calls)
        call_lbl = tr("Звонок")
        self.tabs.setTabText(1, f"{call_lbl} ({nc})" if nc else call_lbl)
        un = self.controller.storage.total_unread_messages()
        chat_lbl = tr("Чаты")
        self.tabs.setTabText(2, f"{chat_lbl} ({un})" if un else chat_lbl)

    def open_settings(self, initial_tab: int = 0) -> None:
        dlg = SettingsDialogQt(
            self,
            self.controller,
            on_updated=self._refresh_accounts_header,
            initial_tab=initial_tab,
        )
        dlg.exec()

    def toggle_visible(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.showNormal()
            self.activateWindow()

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.toggle_visible()

    def cleanup_before_quit(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self._video_timer.stop()
        self._clock_timer.stop()
        self._sound.stop_ringing()
        self.tray.hide()
        self.controller.stop()

    def closeEvent(self, event) -> None:
        minimize = self.controller.storage.get_setting("minimize_to_tray", "1") == "1"
        if minimize and not self._force_quit:
            self.hide()
            event.ignore()
            return
        self.cleanup_before_quit()
        event.accept()
        QApplication.instance().quit()

    def quit_completely(self) -> None:
        self._force_quit = True
        self.cleanup_before_quit()
        self.close()
        QApplication.instance().quit()


def main_qt(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    force_demo = "--demo" in args
    minimized = "--minimized" in args

    app = QApplication([sys.argv[0]] + [a for a in args if a not in ("--demo", "--minimized", "--qt")])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    dark_pal = QPalette()
    dark_pal.setColor(QPalette.Window, QColor("#181a1f"))
    dark_pal.setColor(QPalette.WindowText, QColor("#f0f2f5"))
    dark_pal.setColor(QPalette.Base, QColor("#232730"))
    dark_pal.setColor(QPalette.AlternateBase, QColor("#1e2128"))
    dark_pal.setColor(QPalette.ToolTipBase, QColor("#232730"))
    dark_pal.setColor(QPalette.ToolTipText, QColor("#f0f2f5"))
    dark_pal.setColor(QPalette.Text, QColor("#f0f2f5"))
    dark_pal.setColor(QPalette.Button, QColor("#2a2f3a"))
    dark_pal.setColor(QPalette.ButtonText, QColor("#f0f2f5"))
    dark_pal.setColor(QPalette.BrightText, QColor("#ffffff"))
    dark_pal.setColor(QPalette.Link, QColor("#62a0ea"))
    dark_pal.setColor(QPalette.Highlight, QColor("#1c71d8"))
    dark_pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    dark_pal.setColor(QPalette.Disabled, QPalette.Text, QColor("#7b8494"))
    dark_pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#7b8494"))
    dark_pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor("#7b8494"))
    app.setPalette(dark_pal)
    app.setStyleSheet(QT_STYLESHEET)

    # Wire QTimer backend into PhoneController
    active_timers: List[QTimer] = []

    def qt_once(ms: int, fn):
        QTimer.singleShot(ms, fn)
        return None

    def qt_repeat(ms: int, fn):
        t = QTimer(app)
        t.setInterval(ms)
        t.timeout.connect(fn)
        t.start()
        active_timers.append(t)
        return t

    def qt_cancel(handle):
        if isinstance(handle, QTimer):
            handle.stop()
            if handle in active_timers:
                active_timers.remove(handle)
            handle.deleteLater()

    set_timer_backend(qt_once, qt_repeat, qt_cancel)

    icon_candidates = [
        Path(__file__).resolve().parent.parent.parent / "assets" / "zphone.svg",
        Path(getattr(sys, "_MEIPASS", ".")) / "assets" / "zphone.svg",
    ]
    app_icon = QIcon()
    for p in icon_candidates:
        if p.exists():
            app_icon = QIcon(str(p))
            break

    storage = Storage()
    controller = PhoneController(storage, force_demo=force_demo)
    controller.start()

    win = ZPhoneQtWindow(controller, app_icon)
    app.aboutToQuit.connect(win.cleanup_before_quit)
    if not minimized:
        win.show()

    rc = app.exec()
    win.cleanup_before_quit()
    storage.close()
    return rc
