from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_AUTHOR, APP_NAME, APP_URL, BUILD_DATE, __version__
from ..engine_bridge import PhoneController, VIDEO_PREVIEW
from ..i18n import tr, translate_qt_tree
from ..updater import (
    ReleaseInfo,
    apply_downloaded_update,
    download_release_asset,
    fetch_latest_release,
)
from ..models import (
    AudioDevice,
    CodecInfo,
    Contact,
    ENC_DTLS,
    ENC_NONE,
    ENC_SRTP,
    ENC_ZRTP,
    SipAccount,
    TRANSPORT_LABELS,
    TRANSPORT_TCP,
    TRANSPORT_TLS,
    TRANSPORT_UDP,
)

ENC_OPTIONS = [
    (ENC_ZRTP, "ZRTP (рекомендуется — E2E с SAS-кодом)"),
    (ENC_SRTP, "SRTP (SDES)"),
    (ENC_DTLS, "DTLS-SRTP"),
    (ENC_NONE, "Без шифрования"),
]

TRANSPORT_OPTIONS = [
    (TRANSPORT_TLS, "TLS"),
    (TRANSPORT_TCP, "TCP"),
    (TRANSPORT_UDP, "UDP"),
]

OPUS_BW_OPTIONS = [
    (0, "Авто"),
    (8000, "Opus NB (Narrowband — 8 кГц)"),
    (16000, "Opus WB (Wideband — 16 кГц)"),
    (24000, "Opus SWB (Super-Wideband — 24 кГц)"),
    (48000, "Opus FB (Fullband — 48 кГц)"),
]

OPUS_BITRATE_OPTIONS = [
    (0, "Авто"),
    (16, "16 кбит/с"),
    (24, "24 кбит/с"),
    (32, "32 кбит/с"),
    (48, "48 кбит/с"),
    (64, "64 кбит/с"),
    (96, "96 кбит/с"),
]

OPUS_LOSS_OPTIONS = [0, 5, 10, 20, 30, 50]

OPUS_COMPLEXITY_OPTIONS = [
    (-1, "Авто (9)"),
    (2, "2 (мин. нагрузка)"),
    (5, "5 (баланс)"),
    (8, "8 (высокая)"),
    (10, "10 (максимум)"),
]

OPUS_DRED_DUR_OPTIONS = [100, 200, 400, 600, 1000]

REG_STATE_RU = {
    "ok": "Подключён",
    "progress": "Подключение...",
    "failed": "Ошибка",
    "cleared": "Отключён",
    "none": "Не зарегистрирован",
}


class AccountEditorDialog(QDialog):
    def __init__(self, parent: QWidget, account: Optional[SipAccount] = None) -> None:
        super().__init__(parent)
        self.acc = account or SipAccount(port=0, transport=TRANSPORT_TLS, encryption=ENC_ZRTP)
        self.setWindowTitle("Редактировать SIP-аккаунт" if self.acc.id else "Новый SIP-аккаунт")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        form = QFormLayout(inner)

        self.disp_edit = QLineEdit(self.acc.display_name)
        self.user_edit = QLineEdit(self.acc.username)
        self.auth_edit = QLineEdit(self.acc.auth_user)
        self.pass_edit = QLineEdit(self.acc.password)
        self.pass_edit.setEchoMode(QLineEdit.Password)
        self.dom_edit = QLineEdit(self.acc.domain)
        self.dom_edit.setPlaceholderText("sip.example.com")

        self.tr_combo = QComboBox()
        for code, lbl in TRANSPORT_OPTIONS:
            self.tr_combo.addItem(lbl, code)
        tr_idx = next((i for i, (c, _) in enumerate(TRANSPORT_OPTIONS) if c == self.acc.transport), 0)
        self.tr_combo.setCurrentIndex(tr_idx)

        self.port_spin = QSpinBox()
        self.port_spin.setRange(0, 65535)
        self.port_spin.setValue(self.acc.port or 0)
        self.port_spin.setSpecialValueText("0 (DNS SRV)")

        self.enc_combo = QComboBox()
        for code, lbl in ENC_OPTIONS:
            self.enc_combo.addItem(lbl, code)
        enc_idx = next((i for i, (c, _) in enumerate(ENC_OPTIONS) if c == self.acc.encryption), 0)
        self.enc_combo.setCurrentIndex(enc_idx)

        self.mand_cb = QCheckBox("Требовать шифрование обязательно")
        self.mand_cb.setChecked(self.acc.mandatory_encryption)

        self.proxy_edit = QLineEdit(self.acc.outbound_proxy)
        self.proxy_edit.setPlaceholderText("proxy.example.com:5060 (опционально)")
        self.stun_edit = QLineEdit(self.acc.stun_server)
        self.stun_edit.setPlaceholderText("stun.l.google.com:19302")

        self.ice_cb = QCheckBox("Включить ICE (обход NAT)")
        self.ice_cb.setChecked(self.acc.ice_enabled)

        self.exp_spin = QSpinBox()
        self.exp_spin.setRange(60, 86400)
        self.exp_spin.setSingleStep(60)
        self.exp_spin.setValue(self.acc.expires or 3600)

        self.en_cb = QCheckBox("Аккаунт включён")
        self.en_cb.setChecked(self.acc.enabled)
        self.def_cb = QCheckBox("Использовать по умолчанию")
        self.def_cb.setChecked(self.acc.is_default)

        form.addRow("Отображаемое имя:", self.disp_edit)
        form.addRow("SIP пользователь:", self.user_edit)
        form.addRow("Auth ID (опц.):", self.auth_edit)
        form.addRow("Пароль:", self.pass_edit)
        form.addRow("SIP-домен / сервер:", self.dom_edit)
        form.addRow("SIP-прокси (Outbound Proxy):", self.proxy_edit)
        form.addRow("Транспорт:", self.tr_combo)
        form.addRow("Порт (0 = DNS SRV):", self.port_spin)
        form.addRow("Шифрование медиа:", self.enc_combo)
        form.addRow("", self.mand_cb)
        form.addRow("STUN-сервер:", self.stun_edit)
        form.addRow("", self.ice_cb)
        form.addRow("Регистрация (сек):", self.exp_spin)
        form.addRow("", self.en_cb)
        form.addRow("", self.def_cb)

        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(470, 560)
        translate_qt_tree(self)

    def _on_accept(self) -> None:
        if not self.user_edit.text().strip() or not self.dom_edit.text().strip():
            return
        self.acc.display_name = self.disp_edit.text().strip()
        self.acc.username = self.user_edit.text().strip()
        self.acc.auth_user = self.auth_edit.text().strip()
        self.acc.password = self.pass_edit.text()
        self.acc.domain = self.dom_edit.text().strip()
        self.acc.transport = int(self.tr_combo.currentData())
        self.acc.port = int(self.port_spin.value())
        self.acc.encryption = int(self.enc_combo.currentData())
        self.acc.mandatory_encryption = self.mand_cb.isChecked()
        self.acc.outbound_proxy = self.proxy_edit.text().strip()
        self.acc.stun_server = self.stun_edit.text().strip()
        self.acc.ice_enabled = self.ice_cb.isChecked()
        self.acc.expires = int(self.exp_spin.value())
        self.acc.enabled = self.en_cb.isChecked()
        self.acc.is_default = self.def_cb.isChecked()
        self.accept()


class ContactEditorDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        contact: Optional[Contact] = None,
        prefill_name: str = "",
        prefill_uri: str = "",
    ) -> None:
        super().__init__(parent)
        self.contact = contact or Contact(name=prefill_name, sip_uri=prefill_uri)
        self.setWindowTitle("Редактировать контакт" if self.contact.id else "Новый контакт")
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        form = QFormLayout(inner)

        self.name_edit = QLineEdit(self.contact.name)
        self.uri_edit = QLineEdit(self.contact.sip_uri)
        self.uri_edit.setPlaceholderText("sip:user@domain")
        self.phone_edit = QLineEdit(self.contact.phone)
        self.org_edit = QLineEdit(self.contact.organization)
        self.notes_edit = QLineEdit(self.contact.notes)
        self.fav_cb = QCheckBox("Избранный контакт")
        self.fav_cb.setChecked(self.contact.favorite)

        form.addRow("Имя:", self.name_edit)
        form.addRow("SIP URI:", self.uri_edit)
        form.addRow("Телефон:", self.phone_edit)
        form.addRow("Организация:", self.org_edit)
        form.addRow("Заметки:", self.notes_edit)
        form.addRow("", self.fav_cb)
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(400, 320)
        translate_qt_tree(self)

    def _on_accept(self) -> None:
        if not self.name_edit.text().strip() or not self.uri_edit.text().strip():
            return
        self.contact.name = self.name_edit.text().strip()
        self.contact.sip_uri = self.uri_edit.text().strip()
        self.contact.phone = self.phone_edit.text().strip()
        self.contact.organization = self.org_edit.text().strip()
        self.contact.notes = self.notes_edit.text().strip()
        self.contact.favorite = self.fav_cb.isChecked()
        self.accept()


class SettingsDialogQt(QDialog):
    """Qt 6 Settings dialog: SIP Accounts, Audio/Video Devices + Camera Test, Codecs, Security & General."""

    _sig_update_checked = Signal(object)
    _sig_dl_progress = Signal(int, int)
    _sig_dl_error = Signal(str)
    _sig_install_stage = Signal()
    _sig_install_done = Signal(bool, str, bool)

    def __init__(
        self,
        parent: QWidget,
        controller: PhoneController,
        on_updated: Callable[[], None],
        initial_tab: int = 0,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self.on_updated = on_updated
        self.setWindowTitle("Настройки ZPhone")
        self.resize(620, 560)

        self._sig_update_checked.connect(self._on_update_checked_ui)
        self._sig_dl_progress.connect(self._on_dl_progress_ui)
        self._sig_dl_error.connect(self._on_dl_error_ui)
        self._sig_install_stage.connect(self._on_install_stage_ui)
        self._sig_install_done.connect(self._on_install_done_ui)

        self._preview_timer = QTimer(self)
        self._preview_timer.setInterval(40)
        self._preview_timer.timeout.connect(self._poll_preview)
        self._preview_active = False
        self._closed = False

        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.addTab(self._build_accounts_tab(), "SIP-аккаунты")
        tabs.addTab(self._build_media_tab(), "Аудио и Видео")
        tabs.addTab(self._build_codecs_tab(), "Кодеки")
        tabs.addTab(self._build_security_tab(), "Безопасность и Общие")
        tabs.addTab(self._build_about_tab(), "О программе")
        if 0 <= initial_tab < tabs.count():
            tabs.setCurrentIndex(initial_tab)
        layout.addWidget(tabs)

        close_btn = QPushButton("Закрыть")
        close_btn.clicked.connect(self.accept)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)
        translate_qt_tree(self)

    def done(self, r: int) -> None:
        self._closed = True
        self._stop_preview()
        self.on_updated()
        super().done(r)

    def _safe_emit(self, sig, *args) -> None:
        if self._closed:
            return
        try:
            sig.emit(*args)
        except RuntimeError:
            pass

    # Tab 1: Accounts
    def _build_accounts_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        top = QHBoxLayout()
        add_btn = QPushButton("Добавить аккаунт")
        add_btn.clicked.connect(self._add_account)
        edit_btn = QPushButton("Редактировать")
        edit_btn.clicked.connect(self._edit_selected_account)
        def_btn = QPushButton("По умолчанию")
        def_btn.clicked.connect(self._set_default_selected)
        del_btn = QPushButton("Удалить")
        del_btn.clicked.connect(self._delete_selected_account)
        ref_btn = QPushButton("Переподключить")
        ref_btn.clicked.connect(lambda: self.controller.engine.refresh_registers())
        for b in (add_btn, edit_btn, def_btn, del_btn, ref_btn):
            top.addWidget(b)
        lay.addLayout(top)

        self.acc_list = QListWidget()
        self.acc_list.itemDoubleClicked.connect(lambda _i: self._edit_selected_account())
        lay.addWidget(self.acc_list)
        self._refresh_accounts()
        return w

    def _refresh_accounts(self) -> None:
        self.acc_list.clear()
        self._accounts = self.controller.get_accounts_with_status()
        for a in self._accounts:
            tr_lbl = TRANSPORT_LABELS.get(a.transport, "UDP")
            tr_disp = f"{tr_lbl}:{a.port}" if a.port and a.port > 0 else f"{tr_lbl} (SRV)"
            st = tr(REG_STATE_RU.get(a.reg_state, a.reg_state))
            star = " ★" if a.is_default else ""
            item = QListWidgetItem(f"{a.display_name or a.username}{star} — {a.aor}  [{tr_disp}]  •  {st}")
            item.setData(Qt.UserRole, a.id)
            self.acc_list.addItem(item)

    def _selected_account(self) -> Optional[SipAccount]:
        item = self.acc_list.currentItem()
        if not item:
            return None
        aid = item.data(Qt.UserRole)
        return next((a for a in self._accounts if a.id == aid), None)

    def _add_account(self) -> None:
        dlg = AccountEditorDialog(self, None)
        if dlg.exec() == QDialog.Accepted:
            self.controller.save_account(dlg.acc)
            self._refresh_accounts()

    def _edit_selected_account(self) -> None:
        acc = self._selected_account()
        if not acc:
            return
        dlg = AccountEditorDialog(self, acc)
        if dlg.exec() == QDialog.Accepted:
            self.controller.save_account(dlg.acc)
            self._refresh_accounts()

    def _set_default_selected(self) -> None:
        acc = self._selected_account()
        if acc:
            self.controller.set_default_account(acc.id)
            self._refresh_accounts()

    def _delete_selected_account(self) -> None:
        acc = self._selected_account()
        if acc:
            self.controller.delete_account(acc.id)
            self._refresh_accounts()

    # Tab 2: Media devices + Camera preview
    def _build_media_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        form = QFormLayout()

        devs: List[AudioDevice] = self.controller.engine.get_audio_devices()
        self._cap = [d for d in devs if d.can_capture]
        self._play = [d for d in devs if d.can_play]
        self._cams = self.controller.engine.get_video_devices()

        self.in_combo = QComboBox()
        saved_in = self.controller.storage.get_setting("audio_input_id", "")
        if not saved_in or not any(d.id == saved_in for d in self._cap):
            best_in = self.controller.pick_default_audio_device(devs, is_capture=True)
            saved_in = best_in.id if best_in else ""
        for i, d in enumerate(self._cap):
            self.in_combo.addItem(f"{d.name} ({d.driver})" if d.driver else d.name, d.id)
            if d.id == saved_in:
                self.in_combo.setCurrentIndex(i)
        self.in_combo.currentIndexChanged.connect(self._on_in_changed)

        self.out_combo = QComboBox()
        saved_out = self.controller.storage.get_setting("audio_output_id", "")
        if not saved_out or not any(d.id == saved_out for d in self._play):
            best_out = self.controller.pick_default_audio_device(devs, is_capture=False)
            saved_out = best_out.id if best_out else ""
        for i, d in enumerate(self._play):
            self.out_combo.addItem(f"{d.name} ({d.driver})" if d.driver else d.name, d.id)
            if d.id == saved_out:
                self.out_combo.setCurrentIndex(i)
        self.out_combo.currentIndexChanged.connect(self._on_out_changed)

        self.ring_combo = QComboBox()
        saved_ring = self.controller.storage.get_setting("audio_ringer_id", "")
        if not saved_ring or not any(d.id == saved_ring for d in self._play):
            best_ring = self.controller.pick_default_audio_device(devs, is_capture=False)
            saved_ring = best_ring.id if best_ring else ""
        for i, d in enumerate(self._play):
            self.ring_combo.addItem(f"{d.name} ({d.driver})" if d.driver else d.name, d.id)
            if d.id == saved_ring:
                self.ring_combo.setCurrentIndex(i)
        self.ring_combo.currentIndexChanged.connect(self._on_ring_changed)

        self.cam_combo = QComboBox()
        saved_cam = self.controller.storage.get_setting("video_device", "")
        for i, name in enumerate(self._cams):
            self.cam_combo.addItem(name, name)
            if name == saved_cam:
                self.cam_combo.setCurrentIndex(i)
        self.cam_combo.currentIndexChanged.connect(self._on_cam_changed)

        self.ring_file_edit = QLineEdit(self.controller.storage.get_setting("ringtone_path", ""))
        self.ring_file_edit.setPlaceholderText("По умолчанию (встроенная мелодия .wav)")
        self.ring_file_edit.editingFinished.connect(self._save_ringtone_path)
        ring_browse_btn = QPushButton("Обзор...")
        ring_browse_btn.clicked.connect(self._browse_ringtone)
        ring_file_row = QHBoxLayout()
        ring_file_row.addWidget(self.ring_file_edit, 1)
        ring_file_row.addWidget(ring_browse_btn)

        form.addRow("Микрофон:", self.in_combo)
        form.addRow("Динамики / наушники:", self.out_combo)
        form.addRow("Устройство звонка:", self.ring_combo)
        form.addRow("Мелодия звонка (.wav):", ring_file_row)
        form.addRow("Веб-камера:", self.cam_combo)
        lay.addLayout(form)

        self.prev_btn = QPushButton("Включить предпросмотр камеры")
        self.prev_btn.setCheckable(True)
        self.prev_btn.toggled.connect(self._on_toggle_preview)
        lay.addWidget(self.prev_btn)

        self.prev_label = QLabel()
        self.prev_label.setAlignment(Qt.AlignCenter)
        self.prev_label.setMinimumHeight(200)
        self.prev_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.prev_label.setStyleSheet("background:#111318; border-radius:10px;")
        self.prev_label.setVisible(False)
        lay.addWidget(self.prev_label)
        lay.addStretch()
        return w

    def _on_in_changed(self, idx: int) -> None:
        if 0 <= idx < len(self._cap):
            did = self._cap[idx].id
            self.controller.storage.set_setting("audio_input_id", did)
            self.controller.engine.set_audio_input(did)

    def _on_out_changed(self, idx: int) -> None:
        if 0 <= idx < len(self._play):
            did = self._play[idx].id
            self.controller.storage.set_setting("audio_output_id", did)
            self.controller.engine.set_audio_output(did)

    def _on_ring_changed(self, idx: int) -> None:
        if 0 <= idx < len(self._play):
            did = self._play[idx].id
            self.controller.storage.set_setting("audio_ringer_id", did)
            self.controller.engine.set_ringer_device(did)

    def _save_ringtone_path(self) -> None:
        self.controller.storage.set_setting("ringtone_path", self.ring_file_edit.text().strip())

    def _browse_ringtone(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("Выберите мелодию звонка"),
            self.ring_file_edit.text().strip(),
            "WAV Audio (*.wav);;All Files (*)",
        )
        if path:
            self.ring_file_edit.setText(path)
            self._save_ringtone_path()

    def _on_cam_changed(self, idx: int) -> None:
        if 0 <= idx < len(self._cams):
            name = self._cams[idx]
            self.controller.storage.set_setting("video_device", name)
            self.controller.engine.set_video_device(name)

    def _on_toggle_preview(self, active: bool) -> None:
        if active:
            self._preview_active = True
            self.controller.engine.set_video_preview(True)
            self.prev_label.setVisible(True)
            self.prev_btn.setText(tr("Остановить предпросмотр камеры"))
            self._preview_timer.start()
        else:
            self._stop_preview()

    def _stop_preview(self) -> None:
        if not self._preview_active:
            return
        self._preview_active = False
        self._preview_timer.stop()
        self.controller.engine.set_video_preview(False)
        self.prev_label.setVisible(False)
        self.prev_btn.setChecked(False)
        self.prev_btn.setText(tr("Включить предпросмотр камеры"))

    def _poll_preview(self) -> None:
        frame = self.controller.engine.poll_video_frame(VIDEO_PREVIEW)
        if frame is not None:
            data, w, h, stride = frame
            img = QImage(data, w, h, stride, QImage.Format_RGB888).copy()
            pix = QPixmap.fromImage(img).scaled(
                self.prev_label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            self.prev_label.setPixmap(pix)

    # Tab 3: Codecs
    def _build_codecs_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { background-color: #1e2128; border: none; }")
        inner = QWidget()
        inner.setObjectName("codecsScrollInner")
        inner.setStyleSheet("#codecsScrollInner { background-color: #1e2128; }")
        lay = QVBoxLayout(inner)

        ptime_form = QFormLayout()
        ptime_form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        cur_up, cur_down = self.controller.get_audio_ptime()
        self.up_ptime_spin = QSpinBox()
        self.up_ptime_spin.setRange(0, 200)
        self.up_ptime_spin.setSingleStep(10)
        self.up_ptime_spin.setSpecialValueText("0 (авто)")
        self.up_ptime_spin.setValue(cur_up)
        self.up_ptime_spin.valueChanged.connect(self._on_ptime_changed)

        self.down_ptime_spin = QSpinBox()
        self.down_ptime_spin.setRange(0, 200)
        self.down_ptime_spin.setSingleStep(10)
        self.down_ptime_spin.setSpecialValueText("0 (авто)")
        self.down_ptime_spin.setValue(cur_down)
        self.down_ptime_spin.valueChanged.connect(self._on_ptime_changed)

        ptime_form.addRow("Исходящий ptime (Upload, мс):", self.up_ptime_spin)
        ptime_form.addRow("Входящий ptime (Download, мс):", self.down_ptime_spin)
        lay.addWidget(QLabel("<b>Пакетизация аудио (ptime)</b>"))
        lay.addLayout(ptime_form)
        lay.addSpacing(8)

        # Opus tuning
        lay.addWidget(QLabel("<b>Настройки Opus</b>"))
        opus_form = QFormLayout()
        opus_form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        opus_s = self.controller.get_opus_settings()
        has_dred = self.controller.has_opus_dred()

        self.opus_bw_combo = QComboBox()
        for i, (val, lbl) in enumerate(OPUS_BW_OPTIONS):
            self.opus_bw_combo.addItem(lbl, val)
            if val == opus_s["bandwidth"]:
                self.opus_bw_combo.setCurrentIndex(i)
        self.opus_bw_combo.currentIndexChanged.connect(self._on_opus_changed)
        opus_form.addRow("Полоса Opus:", self.opus_bw_combo)

        self.opus_br_spin = QSpinBox()
        self.opus_br_spin.setRange(0, 510)
        self.opus_br_spin.setSpecialValueText("0 (авто)")
        self.opus_br_spin.setValue(opus_s["bitrate_kbps"])
        self.opus_br_spin.valueChanged.connect(self._on_opus_changed)
        opus_form.addRow("Битрейт (6–510 кбит/с, 0=авто):", self.opus_br_spin)

        self.opus_loss_spin = QSpinBox()
        self.opus_loss_spin.setRange(0, 100)
        self.opus_loss_spin.setSuffix("%")
        self.opus_loss_spin.setValue(opus_s["packet_loss_perc"])
        self.opus_loss_spin.valueChanged.connect(self._on_opus_changed)
        opus_form.addRow("Ожидаемые потери (0–100%):", self.opus_loss_spin)

        self.opus_cplx_spin = QSpinBox()
        self.opus_cplx_spin.setRange(0, 10)
        self.opus_cplx_spin.setSpecialValueText("0 (авто)")
        self.opus_cplx_spin.setValue(opus_s["complexity"] if opus_s["complexity"] > 0 else 0)
        self.opus_cplx_spin.valueChanged.connect(self._on_opus_changed)
        opus_form.addRow("Сложность (1–10, 0=авто):", self.opus_cplx_spin)

        self.opus_dred_dur_spin = QSpinBox()
        self.opus_dred_dur_spin.setRange(10, 1040)
        self.opus_dred_dur_spin.setSingleStep(10)
        self.opus_dred_dur_spin.setSuffix(" мс")
        self.opus_dred_dur_spin.setValue(opus_s["dred_duration_ms"])
        self.opus_dred_dur_spin.setEnabled(has_dred and opus_s["dred"])
        self.opus_dred_dur_spin.valueChanged.connect(self._on_opus_changed)
        opus_form.addRow("Глубина DRED (10–1040 мс):", self.opus_dred_dur_spin)
        lay.addLayout(opus_form)

        self.opus_voip_cb = QCheckBox("Режим VoIP / SILK (OPUS_APPLICATION_VOIP) — приоритет голоса")
        self.opus_voip_cb.setChecked(opus_s["voip_mode"])
        self.opus_voip_cb.toggled.connect(self._on_opus_changed)
        lay.addWidget(self.opus_voip_cb)

        self.opus_auto_loss_cb = QCheckBox("Автоподстройка потерь (OPUS_SET_PACKET_LOSS_PERC) по RTCP")
        self.opus_auto_loss_cb.setChecked(opus_s["auto_loss"])
        self.opus_auto_loss_cb.toggled.connect(self._on_opus_changed)
        lay.addWidget(self.opus_auto_loss_cb)

        self.opus_dyn_dred_cb = QCheckBox("Динамическая подстройка DRED (OPUS_SET_DRED_DURATION) по RTCP")
        self.opus_dyn_dred_cb.setChecked(opus_s["dynamic_dred"])
        self.opus_dyn_dred_cb.setEnabled(has_dred and opus_s["dred"])
        self.opus_dyn_dred_cb.toggled.connect(self._on_opus_changed)
        lay.addWidget(self.opus_dyn_dred_cb)

        self.opus_fec_cb = QCheckBox("FEC (useinbandfec=1) — коррекция потерь пакетов")
        self.opus_fec_cb.setChecked(opus_s["fec"])
        self.opus_fec_cb.toggled.connect(self._on_opus_changed)
        lay.addWidget(self.opus_fec_cb)

        self.opus_dtx_cb = QCheckBox("DTX (usedtx=1) — экономия трафика в паузах")
        self.opus_dtx_cb.setChecked(opus_s["dtx"])
        self.opus_dtx_cb.toggled.connect(self._on_opus_changed)
        lay.addWidget(self.opus_dtx_cb)

        unlocked_lic = self.controller.is_license_unlocked()
        if not has_dred:
            dred_lbl = "DRED (usedred=1) — доступно в сборке с libopus 1.6.1"
        elif unlocked_lic:
            dred_lbl = "DRED (usedred=1) • Премиум — глубокое восстановление потерь (активировано)"
        else:
            from .. import license as _lic
            dred_lbl = (
                f"DRED (usedred=1) • Премиум (без ключа активации на Opus ограничение {_lic.get_call_limit_seconds()} сек)"
            )
        self.opus_dred_cb = QCheckBox(dred_lbl)
        self.opus_dred_cb.setChecked(opus_s["dred"])
        self.opus_dred_cb.setEnabled(has_dred)
        self.opus_dred_cb.toggled.connect(self._on_opus_dred_toggled)
        lay.addWidget(self.opus_dred_cb)
        lay.addSpacing(10)

        lay.addWidget(QLabel("<b>Аудиокодеки</b>"))
        for codec in self.controller.get_codecs(is_video=False):
            lay.addWidget(self._make_codec_cb(codec))

        lay.addSpacing(12)
        lay.addWidget(QLabel("<b>Видеокодеки</b>"))
        for codec in self.controller.get_codecs(is_video=True):
            lay.addWidget(self._make_codec_cb(codec))

        lay.addStretch()
        scroll.setWidget(inner)
        return scroll

    def _make_codec_cb(self, codec: CodecInfo) -> QCheckBox:
        parts = [codec.mime.upper()]
        if codec.clock_rate > 0:
            parts.append(f"{codec.clock_rate} Гц")
        if not codec.is_video and codec.channels > 0:
            parts.append(f"{codec.channels} кан.")
        if codec.description:
            parts.append(codec.description)
        cb = QCheckBox("  •  ".join(parts))
        cb.setChecked(codec.enabled)
        cb.toggled.connect(lambda val, c=codec: self.controller.set_codec_enabled(c, val))
        return cb

    def _on_ptime_changed(self) -> None:
        self.controller.set_audio_ptime(
            int(self.up_ptime_spin.value()),
            int(self.down_ptime_spin.value()),
        )

    def _on_opus_dred_toggled(self, checked: bool) -> None:
        self._on_opus_changed()
        if checked and self.controller.has_opus_dred() and not self.controller.is_license_unlocked():
            from PySide6.QtWidgets import QMessageBox
            from .. import license as lic
            QMessageBox.information(
                self,
                tr("Премиум-функция Opus DRED"),
                tr(
                    f"DRED (libopus 1.6.1) — премиум-функция.\n\n"
                    f"Без ключа активации звонки через Opus с включённым DRED ограничены {lic.get_call_limit_seconds()} секундами.\n\n"
                    f"Обычный Opus (без DRED) и остальные кодеки работают без ограничений. "
                    f"Ввести ключ можно во вкладке «О программе» → «Активация ZPhone»."
                ),
            )

    def _on_opus_changed(self) -> None:
        bw = int(self.opus_bw_combo.currentData() or 0)
        br = int(self.opus_br_spin.value())
        loss = int(self.opus_loss_spin.value())
        cplx = int(self.opus_cplx_spin.value())
        dred = self.opus_dred_cb.isChecked()
        dred_ms = int(self.opus_dred_dur_spin.value())
        self.opus_dred_dur_spin.setEnabled(self.controller.has_opus_dred() and dred)
        self.opus_dyn_dred_cb.setEnabled(self.controller.has_opus_dred() and dred)
        self.controller.set_opus_params(
            bw,
            self.opus_fec_cb.isChecked(),
            self.opus_dtx_cb.isChecked(),
            use_dred=dred,
            dred_duration_ms=dred_ms,
            bitrate_kbps=br,
            packet_loss_perc=loss,
            complexity=cplx if cplx > 0 else -1,
            voip_mode=self.opus_voip_cb.isChecked(),
            dynamic_dred=self.opus_dyn_dred_cb.isChecked(),
            auto_loss=self.opus_auto_loss_cb.isChecked(),
        )

    # Tab 4: Security & General
    def _build_security_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        form = QFormLayout()

        self.lang_cb = QComboBox()
        self.lang_cb.addItem("Русский", "ru")
        self.lang_cb.addItem("English", "en")
        self.lang_cb.setCurrentIndex(1 if self.controller.get_language() == "en" else 0)
        self.lang_note_lbl = QLabel("")
        self.lang_note_lbl.setStyleSheet("color: #9aa4b2; font-size: 12px;")
        self.lang_cb.currentIndexChanged.connect(self._on_lang_changed)

        self.def_enc = QComboBox()
        cur_enc = int(self.controller.storage.get_setting("default_encryption", str(ENC_ZRTP)))
        for i, (code, lbl) in enumerate(ENC_OPTIONS):
            self.def_enc.addItem(lbl, code)
            if code == cur_enc:
                self.def_enc.setCurrentIndex(i)
        self.def_enc.currentIndexChanged.connect(self._save_sec)

        self.mand_enc = QCheckBox("Обязательное шифрование (отклонять незашифрованные звонки)")
        self.mand_enc.setChecked(self.controller.storage.get_setting("mandatory_encryption", "0") == "1")
        self.mand_enc.toggled.connect(self._save_sec)

        self.stun_global = QLineEdit(self.controller.storage.get_setting("global_stun", ""))
        self.stun_global.editingFinished.connect(self._save_nat)
        self.ice_global = QCheckBox("Глобальный ICE (RFC 5245)")
        self.ice_global.setChecked(self.controller.storage.get_setting("global_ice", "1") == "1")
        self.ice_global.toggled.connect(self._save_nat)

        self.tray_cb = QCheckBox("Сворачивать в системный трей при закрытии окна")
        self.tray_cb.setChecked(self.controller.storage.get_setting("minimize_to_tray", "1") == "1")
        self.tray_cb.toggled.connect(
            lambda v: self.controller.storage.set_setting("minimize_to_tray", "1" if v else "0")
        )

        self.notif_cb = QCheckBox("Системные уведомления и звуки")
        self.notif_cb.setChecked(self.controller.storage.get_setting("notifications_enabled", "1") == "1")
        self.notif_cb.toggled.connect(
            lambda v: self.controller.storage.set_setting("notifications_enabled", "1" if v else "0")
        )

        self.rec_edit = QLineEdit(
            self.controller.storage.get_setting("recordings_dir", str(self.controller.recordings_dir))
        )
        self.rec_edit.editingFinished.connect(self._save_rec_dir)

        form.addRow("Язык интерфейса:", self.lang_cb)
        form.addRow("", self.lang_note_lbl)
        form.addRow("Шифрование по умолчанию:", self.def_enc)
        form.addRow("", self.mand_enc)
        form.addRow("Глобальный STUN:", self.stun_global)
        form.addRow("", self.ice_global)
        form.addRow("Папка записей:", self.rec_edit)
        form.addRow("", self.tray_cb)
        form.addRow("", self.notif_cb)
        lay.addLayout(form)
        lay.addStretch()
        return w

    # Tab 5: About & Updates
    def _build_about_tab(self) -> QWidget:
        import webbrowser

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        w = QWidget()
        lay = QVBoxLayout(w)

        title_lbl = QLabel(f"<h2>{APP_NAME}</h2>")
        lay.addWidget(title_lbl)
        desc_lbl = QLabel("Современный SIP/ZRTP софтфон для аудио, видеозвонков и SIP MESSAGE.")
        desc_lbl.setWordWrap(True)
        lay.addWidget(desc_lbl)

        info_form = QFormLayout()
        info_form.addRow("Версия:", QLabel(f"<b>v{__version__}</b>"))
        info_form.addRow("Дата сборки:", QLabel(f"<b>{BUILD_DATE}</b>"))
        info_form.addRow("Создатель:", QLabel(f"<b>{APP_AUTHOR}</b>"))
        opus_info = "libopus 1.6.1 (DRED)" if self.controller.has_opus_dred() else "Стандартный (linphone-sdk)"
        info_form.addRow("Кодек Opus:", QLabel(f"<b>{opus_info}</b>"))

        repo_row = QHBoxLayout()
        repo_lbl = QLabel(f'<a style="color:#62a0ea;" href="{APP_URL}">{APP_URL}</a>')
        repo_lbl.setOpenExternalLinks(True)
        repo_btn = QPushButton("Открыть GitHub")
        repo_btn.clicked.connect(lambda: webbrowser.open(APP_URL))
        repo_row.addWidget(repo_lbl, 1)
        repo_row.addWidget(repo_btn)
        info_form.addRow("Репозиторий:", repo_row)
        lay.addLayout(info_form)

        # Activation / License section (only in builds with libopus 1.6.1 + DRED)
        from .. import license as lic
        if lic.has_call_time_limit() and self.controller.has_opus_dred():
            from PySide6.QtWidgets import QApplication

            lay.addSpacing(12)
            lay.addWidget(QLabel("<b>Активация ZPhone</b>"))
            unlocked = self.controller.is_license_unlocked()
            dev_id = self.controller.get_device_id_formatted()
            exp_lbl = lic.get_expiry_label(self.controller.storage)
            exp_suffix = f" (до {exp_lbl})" if exp_lbl else ""
            lim = lic.get_call_limit_seconds()
            revoked = (not unlocked) and lic.is_revoked(self.controller.storage)
            expired = (not unlocked) and (not revoked) and lic.is_expired(self.controller.storage) and bool(exp_lbl)

            if unlocked:
                lic_text = f"Статус: Активировано{exp_suffix} (Opus DRED без ограничений)"
                lic_color = "#33d17a"
            elif revoked:
                lic_text = f"Статус: Ключ деактивирован — ограничение {lim} сек при включённом Opus DRED (обычный Opus и другие кодеки без ограничений)"
                lic_color = "#e05252"
            elif expired:
                lic_text = f"Статус: Срок действия ключа истёк {exp_lbl} — ограничение {lim} сек при включённом Opus DRED (обычный Opus и другие кодеки без ограничений)"
                lic_color = "#e05252"
            else:
                lic_text = f"Статус: Ограничение {lim} сек при включённом Opus DRED (обычный Opus и другие кодеки без ограничений)"
                lic_color = "#ffd166"

            self.lic_status_lbl = QLabel(lic_text)
            self.lic_status_lbl.setWordWrap(True)
            self.lic_status_lbl.setStyleSheet(f"color: {lic_color}; font-weight: 600;")
            lay.addWidget(self.lic_status_lbl)

            dev_row = QHBoxLayout()
            dev_lbl = QLabel(f"ID устройства: <code>{dev_id}</code>")
            copy_btn = QPushButton("Копировать ID")
            copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(dev_id))
            dev_row.addWidget(dev_lbl, 1)
            dev_row.addWidget(copy_btn)
            lay.addLayout(dev_row)

            if not unlocked:
                act_row = QHBoxLayout()
                self.lic_key_edit = QLineEdit()
                self.lic_key_edit.setPlaceholderText("Ключ активации (ZPH1-... / ZPH2-...)")
                self.lic_act_btn = QPushButton("Активировать")
                self.lic_act_btn.clicked.connect(self._on_activate_license)
                act_row.addWidget(self.lic_key_edit, 1)
                act_row.addWidget(self.lic_act_btn)
                lay.addLayout(act_row)

        lay.addSpacing(14)
        lay.addWidget(QLabel(f"<b>Обновления программы</b> (текущая: v{__version__})"))
        self.upd_en_cb = QCheckBox("Разрешить проверку обновлений с GitHub")
        self.upd_en_cb.setChecked(self.controller.storage.get_setting("update_check_enabled", "1") == "1")
        self.upd_en_cb.toggled.connect(self._on_upd_toggle)
        lay.addWidget(self.upd_en_cb)

        self._pending_release: Optional[ReleaseInfo] = None
        upd_row = QHBoxLayout()
        self.upd_btn = QPushButton("Проверить обновления")
        self.upd_btn.setEnabled(self.upd_en_cb.isChecked())
        self.upd_btn.clicked.connect(self._on_check_updates)
        self.upd_install_btn = QPushButton("Обновить")
        self.upd_install_btn.setVisible(False)
        self.upd_install_btn.clicked.connect(self._on_install_update)
        self.upd_status_lbl = QLabel("")
        self.upd_status_lbl.setWordWrap(True)
        upd_row.addWidget(self.upd_btn)
        upd_row.addWidget(self.upd_install_btn)
        upd_row.addWidget(self.upd_status_lbl, 1)
        lay.addLayout(upd_row)

        self.upd_progress = QProgressBar()
        self.upd_progress.setRange(0, 100)
        self.upd_progress.setVisible(False)
        lay.addWidget(self.upd_progress)

        lay.addStretch()
        scroll.setWidget(w)
        return scroll

    def _save_rec_dir(self) -> None:
        p = self.rec_edit.text().strip()
        if not p:
            self.rec_edit.setText(str(self.controller.recordings_dir))
            return
        try:
            Path(p).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        self.controller.recordings_dir = Path(p)
        self.controller.storage.set_setting("recordings_dir", p)
        self.controller.engine.set_recordings_dir(p)

    def _on_activate_license(self) -> None:
        from .. import license as lic
        key = self.lic_key_edit.text().strip()
        if self.controller.activate_license(key):
            exp_lbl = lic.get_expiry_label(self.controller.storage)
            exp_suffix = f" (до {exp_lbl})" if exp_lbl else ""
            self.lic_status_lbl.setText(tr(f"Статус: Активировано{exp_suffix} (Opus DRED без ограничений)"))
            self.lic_status_lbl.setStyleSheet("color: #33d17a; font-weight: 600;")
            if hasattr(self, "opus_dred_cb"):
                self.opus_dred_cb.setText(
                    tr("DRED (usedred=1) • Премиум — глубокое восстановление потерь (активировано)")
                )
            self.lic_key_edit.clear()
            self.lic_key_edit.setVisible(False)
            self.lic_act_btn.setVisible(False)
        elif lic.is_revoked(self.controller.storage):
            self.lic_status_lbl.setText(tr("Это устройство заблокировано в списке отзыва"))
            self.lic_status_lbl.setStyleSheet("color: #e05252; font-weight: 600;")
        elif lic.is_key_expired_for_device(lic.get_raw_device_id(), key):
            exp_txt = lic.format_key_expiry(key)
            self.lic_status_lbl.setText(tr(f"Срок действия этого ключа истёк ({exp_txt})"))
            self.lic_status_lbl.setStyleSheet("color: #e05252; font-weight: 600;")
        else:
            self.lic_status_lbl.setText(tr("Неверный ключ активации для этого устройства"))
            self.lic_status_lbl.setStyleSheet("color: #e05252; font-weight: 600;")

    def _on_lang_changed(self) -> None:
        lang = str(self.lang_cb.currentData() or "ru")
        self.controller.set_language(lang)
        self.lang_note_lbl.setText(tr("Язык изменён — перезапустите ZPhone для полного применения"))

    def _on_upd_toggle(self, enabled: bool) -> None:
        self.controller.storage.set_setting("update_check_enabled", "1" if enabled else "0")
        self.upd_btn.setEnabled(enabled)
        if not enabled:
            self._pending_release = None
            self.upd_install_btn.setVisible(False)
            self.upd_progress.setVisible(False)
            self.upd_status_lbl.setText(tr("Проверка отключена"))

    def _on_check_updates(self) -> None:
        import threading

        self.upd_btn.setEnabled(False)
        self.upd_install_btn.setVisible(False)
        self.upd_progress.setVisible(False)
        self._pending_release = None
        self.upd_status_lbl.setText(tr("Проверка..."))

        def _worker():
            from .. import license as lic

            lic.refresh_revocation_list(self.controller.storage)
            info = fetch_latest_release(__version__)
            self._safe_emit(self._sig_update_checked, info)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_update_checked_ui(self, info: ReleaseInfo) -> None:
        import webbrowser

        self.upd_status_lbl.setText(info.message)
        self.upd_btn.setEnabled(self.upd_en_cb.isChecked())
        if info.is_newer:
            if info.asset_url:
                self._pending_release = info
                self.upd_install_btn.setText(tr(f"Обновить до {info.tag}"))
                self.upd_install_btn.setEnabled(True)
                self.upd_install_btn.setVisible(True)
            elif info.html_url:
                webbrowser.open(info.html_url)

    def _on_install_update(self) -> None:
        import threading

        info = self._pending_release
        if info is None:
            return

        self.upd_btn.setEnabled(False)
        self.upd_install_btn.setEnabled(False)
        self.upd_progress.setValue(0)
        self.upd_progress.setVisible(True)
        self.upd_status_lbl.setText(tr(f"Скачивание {info.asset_name}..."))

        def _on_progress(done: int, total: int) -> None:
            self._safe_emit(self._sig_dl_progress, done, total)

        def _worker():
            try:
                path = download_release_asset(info, on_progress=_on_progress)
            except Exception as exc:
                self._safe_emit(self._sig_dl_error, tr(f"Ошибка скачивания: {exc}"))
                return

            if self._closed:
                return
            self._safe_emit(self._sig_install_stage)
            ok, msg, should_exit = apply_downloaded_update(path)
            self._safe_emit(self._sig_install_done, ok, msg, should_exit)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_dl_progress_ui(self, done: int, total: int) -> None:
        if total > 0:
            pct = min(100, int(done * 100 / total))
            self.upd_progress.setValue(pct)
            mb_done = done / (1024 * 1024)
            mb_tot = total / (1024 * 1024)
            self.upd_status_lbl.setText(
                tr(f"Скачивание: {pct}% ({mb_done:.1f} / {mb_tot:.1f} МБ)")
            )

    def _on_dl_error_ui(self, err_msg: str) -> None:
        self.upd_status_lbl.setText(err_msg)
        self.upd_progress.setVisible(False)
        self.upd_btn.setEnabled(self.upd_en_cb.isChecked())
        self.upd_install_btn.setEnabled(True)

    def _on_install_stage_ui(self) -> None:
        self.upd_progress.setValue(100)
        self.upd_status_lbl.setText(tr("Запуск установки обновления..."))

    def _on_install_done_ui(self, ok: bool, msg: str, should_exit: bool) -> None:
        self.upd_status_lbl.setText(msg)
        self.upd_progress.setVisible(False)
        if ok and should_exit:
            parent_win = self.parent()
            def _do_exit():
                self.close()
                if hasattr(parent_win, "quit_completely"):
                    parent_win.quit_completely()
                else:
                    QApplication.quit()
            QTimer.singleShot(500, _do_exit)
        else:
            self.upd_btn.setEnabled(self.upd_en_cb.isChecked())
            self.upd_install_btn.setEnabled(True)

    def _save_sec(self) -> None:
        enc = int(self.def_enc.currentData())
        mand = self.mand_enc.isChecked()
        self.controller.storage.set_setting("default_encryption", str(enc))
        self.controller.storage.set_setting("mandatory_encryption", "1" if mand else "0")
        self.controller.apply_default_encryption()

    def _save_nat(self) -> None:
        stun = self.stun_global.text().strip()
        ice = self.ice_global.isChecked()
        self.controller.storage.set_setting("global_stun", stun)
        self.controller.storage.set_setting("global_ice", "1" if ice else "0")
        self.controller.engine.set_nat_policy(stun, ice)
