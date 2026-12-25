from __future__ import annotations

from typing import Callable, List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk

from .. import APP_AUTHOR, APP_NAME, APP_URL, BUILD_DATE, __version__
from ..engine_bridge import PhoneController, VIDEO_PREVIEW
from .call_view import VideoFrameWidget
from ..i18n import tr, translate_gtk_tree
from ..updater import (
    ReleaseInfo,
    apply_downloaded_update,
    download_release_asset,
    fetch_latest_release,
)
from ..models import (
    AudioDevice,
    CodecInfo,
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


class SettingsDialog(Adw.PreferencesWindow):
    """Multi-page Libadwaita PreferencesWindow for SIP Accounts, Audio/Video devices, and ZRTP/General settings."""

    def __init__(
        self,
        parent: Gtk.Window,
        controller: PhoneController,
        on_settings_updated: Callable[[], None],
        initial_page: Optional[str] = None,
    ) -> None:
        super().__init__(
            title="Настройки ZPhone",
            transient_for=parent,
            modal=True,
        )
        self.set_default_size(680, 620)
        self.controller = controller
        self.on_settings_updated = on_settings_updated
        self._preview_timer_id: Optional[int] = None
        self._preview_active = False
        self._closed = False

        self._build_accounts_page()
        self._build_media_page()
        self._build_codecs_page()
        self._build_security_general_page()
        self._build_about_page()

        if initial_page:
            self.set_visible_page_name(initial_page)

        translate_gtk_tree(self)
        self.connect("close-request", self._on_close)

    def _on_close(self, _win) -> bool:
        self._closed = True
        self._stop_camera_preview()
        if hasattr(self, "rec_row"):
            self._save_rec_dir(self.rec_row)
        if hasattr(self, "ring_file_row"):
            self._save_ringtone(self.ring_file_row)
        self.on_settings_updated()
        return False

    # =========================================================================
    # Page 1: Multi-Account SIP Manager
    # =========================================================================
    def _build_accounts_page(self) -> None:
        page = Adw.PreferencesPage(
            title="SIP-аккаунты",
            icon_name="network-server-symbolic",
        )

        self.acc_group = Adw.PreferencesGroup(
            title="Учётные записи SIP",
            description="Поддерживается несколько SIP-серверов одновременно (UDP / TCP / TLS + ZRTP).",
        )

        hdr_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        refresh_btn = Gtk.Button(label="Переподключить")
        refresh_btn.connect("clicked", lambda _b: self.controller.engine.refresh_registers())
        hdr_box.append(refresh_btn)

        add_btn = Gtk.Button(label="Добавить аккаунт")
        add_btn.add_css_class("suggested-action")
        add_btn.connect("clicked", lambda _b: self._open_account_editor(None))
        hdr_box.append(add_btn)
        self.acc_group.set_header_suffix(hdr_box)

        page.add(self.acc_group)
        self.add(page)
        self._acc_rows: List[Gtk.Widget] = []
        self._refresh_accounts_list()

    def _refresh_accounts_list(self) -> None:
        for r in self._acc_rows:
            self.acc_group.remove(r)
        self._acc_rows.clear()

        accounts = self.controller.get_accounts_with_status()
        if not accounts:
            row = Adw.ActionRow(
                title="Нет настроенных SIP-аккаунтов",
                subtitle="Нажмите «Добавить аккаунт», чтобы подключиться к вашему SIP-серверу",
            )
            self.acc_group.add(row)
            self._acc_rows.append(row)
            return

        for acc in accounts:
            st_txt = REG_STATE_RU.get(acc.reg_state, acc.reg_state)
            if acc.reg_message:
                st_txt = f"{st_txt} ({acc.reg_message})"
            tr_lbl = TRANSPORT_LABELS.get(acc.transport, "UDP")
            tr_display = f"{tr_lbl}:{acc.port}" if acc.port and acc.port > 0 else f"{tr_lbl} (SRV)"
            enc_lbl = next((lbl.split(" ")[0] for code, lbl in ENC_OPTIONS if code == acc.encryption), "ZRTP")
            subtitle = f"{acc.aor}  •  {tr_display}  •  {enc_lbl}  •  {st_txt}"
            title = acc.display_name or acc.username
            if acc.is_default:
                title += "  ★"

            row = Adw.ActionRow(title=title, subtitle=subtitle)

            dot = Gtk.Box()
            dot.add_css_class("status-dot")
            dot.add_css_class(f"status-{acc.reg_state if acc.reg_state in ('ok', 'progress', 'failed') else 'none'}")
            dot.set_valign(Gtk.Align.CENTER)
            row.add_prefix(dot)

            if not acc.is_default:
                def_btn = Gtk.Button(label="По умолчанию")
                def_btn.add_css_class("flat")
                def_btn.set_valign(Gtk.Align.CENTER)
                def_btn.connect("clicked", self._on_set_default_account, acc.id)
                row.add_suffix(def_btn)

            edit_btn = Gtk.Button.new_from_icon_name("document-edit-symbolic")
            edit_btn.add_css_class("flat")
            edit_btn.set_valign(Gtk.Align.CENTER)
            edit_btn.connect("clicked", lambda _b, a=acc: self._open_account_editor(a))
            row.add_suffix(edit_btn)

            del_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
            del_btn.add_css_class("flat")
            del_btn.set_valign(Gtk.Align.CENTER)
            del_btn.connect("clicked", self._on_delete_account, acc.id)
            row.add_suffix(del_btn)

            self.acc_group.add(row)
            self._acc_rows.append(row)

    def _on_set_default_account(self, _btn: Gtk.Button, account_id: int) -> None:
        self.controller.set_default_account(account_id)
        self._refresh_accounts_list()

    def _on_delete_account(self, _btn: Gtk.Button, account_id: int) -> None:
        self.controller.delete_account(account_id)
        self._refresh_accounts_list()

    def _open_account_editor(self, account: Optional[SipAccount]) -> None:
        acc = account or SipAccount(port=0, transport=TRANSPORT_TLS, encryption=ENC_ZRTP)
        win = Adw.Window(
            title="Редактировать SIP-аккаунт" if acc.id else "Новый SIP-аккаунт",
            modal=True,
            transient_for=self,
        )
        win.set_default_size(480, 620)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.append(Adw.HeaderBar())

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.set_margin_top(14)
        body.set_margin_bottom(14)
        body.set_margin_start(16)
        body.set_margin_end(16)

        grp1 = Adw.PreferencesGroup(title="Основные данные")
        disp_row = Adw.EntryRow(title="Отображаемое имя", text=acc.display_name)
        user_row = Adw.EntryRow(title="Имя пользователя (SIP User)", text=acc.username)
        auth_row = Adw.EntryRow(title="Auth ID (опционально)", text=acc.auth_user)
        pass_row = Adw.PasswordEntryRow(title="Пароль", text=acc.password)
        dom_row = Adw.EntryRow(title="SIP-домен / сервер (напр. sip.example.com)", text=acc.domain)
        proxy_row = Adw.EntryRow(
            title="SIP-прокси / Outbound Proxy (опц., напр. proxy.example.com:5060)",
            text=acc.outbound_proxy,
        )
        port_row = Adw.SpinRow.new_with_range(0, 65535, 1)
        port_row.set_title("Порт сервера")
        port_row.set_subtitle("0 — DNS SRV (если SRV нет, то 5060/5061)")
        port_row.set_value(acc.port or 0)

        tr_model = Gtk.StringList.new([lbl for _c, lbl in TRANSPORT_OPTIONS])
        tr_row = Adw.ComboRow(title="Транспорт SIP", model=tr_model)
        tr_idx = next((i for i, (c, _) in enumerate(TRANSPORT_OPTIONS) if c == acc.transport), 0)
        tr_row.set_selected(tr_idx)

        for r in [disp_row, user_row, auth_row, pass_row, dom_row, proxy_row, tr_row, port_row]:
            grp1.add(r)
        body.append(grp1)

        grp2 = Adw.PreferencesGroup(title="Шифрование, NAT и сеть")
        enc_model = Gtk.StringList.new([tr(lbl) for _c, lbl in ENC_OPTIONS])
        enc_row = Adw.ComboRow(title="Шифрование медиа", model=enc_model)
        enc_idx = next((i for i, (c, _) in enumerate(ENC_OPTIONS) if c == acc.encryption), 0)
        enc_row.set_selected(enc_idx)

        mand_row = Adw.SwitchRow(
            title="Требовать шифрование обязательно",
            subtitle="Запрещать незашифрованные звонки",
            active=acc.mandatory_encryption,
        )
        stun_row = Adw.EntryRow(
            title="STUN-сервер (напр. stun.l.google.com:19302)",
            text=acc.stun_server,
        )
        ice_row = Adw.SwitchRow(title="Включить ICE (обход NAT)", active=acc.ice_enabled)
        exp_row = Adw.SpinRow.new_with_range(60, 86400, 60)
        exp_row.set_title("Время регистрации (сек)")
        exp_row.set_value(acc.expires or 3600)
        en_row = Adw.SwitchRow(title="Аккаунт включён", active=acc.enabled)
        def_row = Adw.SwitchRow(title="Использовать по умолчанию", active=acc.is_default)

        for r in [enc_row, mand_row, stun_row, ice_row, exp_row, en_row, def_row]:
            grp2.add(r)
        body.append(grp2)

        scroll.set_child(body)
        root.append(scroll)

        btn_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_bar.set_halign(Gtk.Align.END)
        btn_bar.set_margin_top(8)
        btn_bar.set_margin_bottom(14)
        btn_bar.set_margin_end(16)

        cancel_btn = Gtk.Button(label="Отмена")
        cancel_btn.connect("clicked", lambda _b: win.close())
        btn_bar.append(cancel_btn)

        save_btn = Gtk.Button(label="Сохранить и подключить")
        save_btn.add_css_class("suggested-action")

        def _save(_b):
            username = user_row.get_text().strip()
            domain = dom_row.get_text().strip()
            if not username or not domain:
                return
            acc.display_name = disp_row.get_text().strip()
            acc.username = username
            acc.auth_user = auth_row.get_text().strip()
            acc.password = pass_row.get_text()
            acc.domain = domain
            acc.port = int(port_row.get_value())
            acc.transport = TRANSPORT_OPTIONS[tr_row.get_selected()][0]
            acc.encryption = ENC_OPTIONS[enc_row.get_selected()][0]
            acc.mandatory_encryption = mand_row.get_active()
            acc.outbound_proxy = proxy_row.get_text().strip()
            acc.stun_server = stun_row.get_text().strip()
            acc.ice_enabled = ice_row.get_active()
            acc.expires = int(exp_row.get_value())
            acc.enabled = en_row.get_active()
            acc.is_default = def_row.get_active()

            self.controller.save_account(acc)
            self._refresh_accounts_list()
            win.close()

        save_btn.connect("clicked", _save)
        btn_bar.append(save_btn)
        root.append(btn_bar)

        win.set_content(root)
        translate_gtk_tree(win)
        win.present()

    # =========================================================================
    # Page 2: Audio & Video Devices + Camera Test Preview
    # =========================================================================
    def _build_media_page(self) -> None:
        page = Adw.PreferencesPage(
            title="Аудио и Видео",
            icon_name="audio-card-symbolic",
        )

        audio_devs: List[AudioDevice] = self.controller.engine.get_audio_devices()
        cap_devs = [d for d in audio_devs if d.can_capture]
        play_devs = [d for d in audio_devs if d.can_play]

        audio_grp = Adw.PreferencesGroup(title="Аудиоустройства (PipeWire / PulseAudio / ALSA)")

        self._cap_devs = cap_devs
        self._play_devs = play_devs

        in_labels = [f"{d.name} ({d.driver})" if d.driver else d.name for d in cap_devs] or [tr("По умолчанию")]
        self.in_row = Adw.ComboRow(title="Микрофон", model=Gtk.StringList.new(in_labels))
        saved_in = self.controller.storage.get_setting("audio_input_id", "")
        if not saved_in or not any(d.id == saved_in for d in cap_devs):
            def_in = self.controller.pick_default_audio_device(audio_devs, is_capture=True)
            saved_in = def_in.id if def_in else ""
        for idx, d in enumerate(cap_devs):
            if d.id == saved_in:
                self.in_row.set_selected(idx)
                break
        self.in_row.connect("notify::selected", self._on_audio_in_changed)
        audio_grp.add(self.in_row)

        out_labels = [f"{d.name} ({d.driver})" if d.driver else d.name for d in play_devs] or [tr("По умолчанию")]
        self.out_row = Adw.ComboRow(title="Динамики / Наушники", model=Gtk.StringList.new(out_labels))
        saved_out = self.controller.storage.get_setting("audio_output_id", "")
        if not saved_out or not any(d.id == saved_out for d in play_devs):
            def_out = self.controller.pick_default_audio_device(audio_devs, is_capture=False)
            saved_out = def_out.id if def_out else ""
        for idx, d in enumerate(play_devs):
            if d.id == saved_out:
                self.out_row.set_selected(idx)
                break
        self.out_row.connect("notify::selected", self._on_audio_out_changed)
        audio_grp.add(self.out_row)

        self.ring_row = Adw.ComboRow(title="Устройство звонка (рингтон)", model=Gtk.StringList.new(out_labels))
        saved_ring = self.controller.storage.get_setting("audio_ringer_id", "")
        if not saved_ring or not any(d.id == saved_ring for d in play_devs):
            def_ring = self.controller.pick_default_audio_device(audio_devs, is_capture=False)
            saved_ring = def_ring.id if def_ring else ""
        for idx, d in enumerate(play_devs):
            if d.id == saved_ring:
                self.ring_row.set_selected(idx)
                break
        self.ring_row.connect("notify::selected", self._on_ringer_changed)
        audio_grp.add(self.ring_row)

        page.add(audio_grp)

        # Video group
        vid_grp = Adw.PreferencesGroup(title="Камера и видео")
        self._vid_devs = self.controller.engine.get_video_devices()
        v_labels = self._vid_devs if self._vid_devs else [tr("Камера не обнаружена")]
        self.cam_row = Adw.ComboRow(title="Веб-камера (V4L2)", model=Gtk.StringList.new(v_labels))
        saved_cam = self.controller.storage.get_setting("video_device", "")
        for idx, name in enumerate(self._vid_devs):
            if name == saved_cam:
                self.cam_row.set_selected(idx)
                break
        self.cam_row.connect("notify::selected", self._on_camera_changed)
        vid_grp.add(self.cam_row)

        preview_row = Adw.ActionRow(
            title="Проверка веб-камеры",
            subtitle="Запустить предпросмотр видеопотока",
        )
        self.preview_btn = Gtk.ToggleButton(label="Включить предпросмотр")
        self.preview_btn.set_valign(Gtk.Align.CENTER)
        self.preview_btn.connect("toggled", self._on_toggle_preview)
        preview_row.add_suffix(self.preview_btn)
        vid_grp.add(preview_row)

        self.test_picture = VideoFrameWidget(fixed_w=320, fixed_h=180, cover=False)
        self.test_picture.set_halign(Gtk.Align.CENTER)
        self.test_picture.set_visible(False)
        vid_grp.add(self.test_picture)

        page.add(vid_grp)
        self.add(page)

    def _on_audio_in_changed(self, row: Adw.ComboRow, _pspec) -> None:
        idx = row.get_selected()
        if 0 <= idx < len(self._cap_devs):
            dev_id = self._cap_devs[idx].id
            self.controller.storage.set_setting("audio_input_id", dev_id)
            self.controller.engine.set_audio_input(dev_id)

    def _on_audio_out_changed(self, row: Adw.ComboRow, _pspec) -> None:
        idx = row.get_selected()
        if 0 <= idx < len(self._play_devs):
            dev_id = self._play_devs[idx].id
            self.controller.storage.set_setting("audio_output_id", dev_id)
            self.controller.engine.set_audio_output(dev_id)

    def _on_ringer_changed(self, row: Adw.ComboRow, _pspec) -> None:
        idx = row.get_selected()
        if 0 <= idx < len(self._play_devs):
            dev_id = self._play_devs[idx].id
            self.controller.storage.set_setting("audio_ringer_id", dev_id)
            self.controller.engine.set_ringer_device(dev_id)

    def _on_camera_changed(self, row: Adw.ComboRow, _pspec) -> None:
        idx = row.get_selected()
        if 0 <= idx < len(self._vid_devs):
            name = self._vid_devs[idx]
            self.controller.storage.set_setting("video_device", name)
            self.controller.engine.set_video_device(name)

    def _on_toggle_preview(self, btn: Gtk.ToggleButton) -> None:
        if btn.get_active():
            self._preview_active = True
            self.controller.engine.set_video_preview(True)
            self.test_picture.set_visible(True)
            btn.set_label("Остановить предпросмотр")
            if self._preview_timer_id is None:
                self._preview_timer_id = GLib.timeout_add(40, self._poll_test_frame)
        else:
            self._stop_camera_preview()

    def _poll_test_frame(self) -> bool:
        if not self._preview_active:
            return False
        frame = self.controller.engine.poll_video_frame(VIDEO_PREVIEW)
        if frame is not None:
            data, w, h, stride = frame
            tex = Gdk.MemoryTexture.new(
                w, h, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(data), stride
            )
            self.test_picture.set_texture(tex)
        return True

    def _stop_camera_preview(self) -> None:
        self._preview_active = False
        if self._preview_timer_id is not None:
            GLib.source_remove(self._preview_timer_id)
            self._preview_timer_id = None
        self.controller.engine.set_video_preview(False)
        if hasattr(self, "test_picture"):
            self.test_picture.set_texture(None)
            self.test_picture.set_visible(False)
        if hasattr(self, "preview_btn") and self.preview_btn.get_active():
            self.preview_btn.set_active(False)
            self.preview_btn.set_label("Включить предпросмотр")

    # =========================================================================
    # Page 3: Audio & Video Codecs
    # =========================================================================
    def _build_codecs_page(self) -> None:
        page = Adw.PreferencesPage(
            title="Кодеки",
            icon_name="applications-multimedia-symbolic",
        )

        ptime_grp = Adw.PreferencesGroup(
            title="Пакетизация аудио (ptime)",
            description="Произвольная длительность RTP-пакета в мс (0 — автоматически).",
        )
        cur_up, cur_down = self.controller.get_audio_ptime()

        self.up_ptime_row = Adw.SpinRow.new_with_range(0, 200, 10)
        self.up_ptime_row.set_title("Исходящий ptime (Upload, мс)")
        self.up_ptime_row.set_subtitle("0 — по умолчанию кодека")
        self.up_ptime_row.set_value(cur_up)
        self.up_ptime_row.connect("notify::value", self._on_ptime_changed)
        ptime_grp.add(self.up_ptime_row)

        self.down_ptime_row = Adw.SpinRow.new_with_range(0, 200, 10)
        self.down_ptime_row.set_title("Входящий ptime (Download / SDP, мс)")
        self.down_ptime_row.set_subtitle("0 — не задавать")
        self.down_ptime_row.set_value(cur_down)
        self.down_ptime_row.connect("notify::value", self._on_ptime_changed)
        ptime_grp.add(self.down_ptime_row)
        page.add(ptime_grp)

        # Opus tuning group
        opus_grp = Adw.PreferencesGroup(
            title="Настройки Opus",
            description="Полоса пропускания, битрейт, потери, сложность, FEC, DTX и DRED.",
        )
        opus_s = self.controller.get_opus_settings()
        has_dred = self.controller.has_opus_dred()

        self.opus_bw_row = Adw.ComboRow(
            title="Полоса пропускания Opus",
            model=Gtk.StringList.new([tr(lbl) for _v, lbl in OPUS_BW_OPTIONS]),
        )
        bw_idx = next((i for i, (v, _) in enumerate(OPUS_BW_OPTIONS) if v == opus_s["bandwidth"]), 0)
        self.opus_bw_row.set_selected(bw_idx)
        self.opus_bw_row.connect("notify::selected", self._on_opus_changed)
        opus_grp.add(self.opus_bw_row)

        self.opus_br_row = Adw.SpinRow.new_with_range(0, 510, 1)
        self.opus_br_row.set_title("Битрейт (OPUS_SET_BITRATE, кбит/с)")
        self.opus_br_row.set_subtitle("0 — авто, либо произвольно 6–510 кбит/с")
        self.opus_br_row.set_value(opus_s["bitrate_kbps"])
        self.opus_br_row.connect("notify::value", self._on_opus_changed)
        opus_grp.add(self.opus_br_row)

        self.opus_loss_row = Adw.SpinRow.new_with_range(0, 100, 1)
        self.opus_loss_row.set_title("Ожидаемые потери (OPUS_SET_PACKET_LOSS_PERC, %)")
        self.opus_loss_row.set_subtitle("Произвольно 0–100%")
        self.opus_loss_row.set_value(opus_s["packet_loss_perc"])
        self.opus_loss_row.connect("notify::value", self._on_opus_changed)
        opus_grp.add(self.opus_loss_row)

        self.opus_auto_loss_row = Adw.SwitchRow(
            title="Автоподстройка потерь по RTCP",
            subtitle="Меняет OPUS_SET_PACKET_LOSS_PERC на лету по RTCP RR/XR",
            active=opus_s["auto_loss"],
        )
        self.opus_auto_loss_row.connect("notify::active", self._on_opus_changed)
        opus_grp.add(self.opus_auto_loss_row)

        self.opus_cplx_row = Adw.SpinRow.new_with_range(0, 10, 1)
        self.opus_cplx_row.set_title("Сложность энкодера (OPUS_SET_COMPLEXITY)")
        self.opus_cplx_row.set_subtitle("0 — авто (9), либо произвольно 1–10")
        self.opus_cplx_row.set_value(opus_s["complexity"] if opus_s["complexity"] > 0 else 0)
        self.opus_cplx_row.connect("notify::value", self._on_opus_changed)
        opus_grp.add(self.opus_cplx_row)

        self.opus_voip_row = Adw.SwitchRow(
            title="Режим VoIP / SILK (OPUS_APPLICATION_VOIP)",
            subtitle="Приоритет голоса (SILK), подавление лишних частот",
            active=opus_s["voip_mode"],
        )
        self.opus_voip_row.connect("notify::active", self._on_opus_changed)
        opus_grp.add(self.opus_voip_row)

        self.opus_fec_row = Adw.SwitchRow(
            title="FEC (useinbandfec=1)",
            subtitle="Встроенная коррекция потерянных пакетов",
            active=opus_s["fec"],
        )
        self.opus_fec_row.connect("notify::active", self._on_opus_changed)
        opus_grp.add(self.opus_fec_row)

        self.opus_dtx_row = Adw.SwitchRow(
            title="DTX (usedtx=1)",
            subtitle="Прерывистая передача (экономия трафика в паузах)",
            active=opus_s["dtx"],
        )
        self.opus_dtx_row.connect("notify::active", self._on_opus_changed)
        opus_grp.add(self.opus_dtx_row)

        unlocked_lic = self.controller.is_license_unlocked()
        if not has_dred:
            dred_sub = "Доступно в сборке с кастомным SDK libopus 1.6.1"
        elif unlocked_lic:
            dred_sub = "Глубокое восстановление потерь (libopus 1.6.1) — активировано"
        else:
            from .. import license as _lic
            dred_sub = (
                f"Премиум-функция (libopus 1.6.1). Без ключа активации на Opus ограничение {_lic.get_call_limit_seconds()} сек."
            )
        self.opus_dred_row = Adw.SwitchRow(
            title="DRED (usedred=1) • Премиум",
            subtitle=dred_sub,
            active=opus_s["dred"],
        )
        self.opus_dred_row.set_sensitive(has_dred)
        self.opus_dred_row.connect("notify::active", self._on_opus_dred_toggled)
        opus_grp.add(self.opus_dred_row)

        self.opus_dred_dur_row = Adw.SpinRow.new_with_range(10, 1040, 10)
        self.opus_dred_dur_row.set_title("Глубина DRED (OPUS_SET_DRED_DURATION, мс)")
        self.opus_dred_dur_row.set_subtitle("Произвольно 10–1040 мс")
        self.opus_dred_dur_row.set_value(opus_s["dred_duration_ms"])
        self.opus_dred_dur_row.set_sensitive(has_dred and opus_s["dred"])
        self.opus_dred_dur_row.connect("notify::value", self._on_opus_changed)
        opus_grp.add(self.opus_dred_dur_row)

        self.opus_dyn_dred_row = Adw.SwitchRow(
            title="Динамический DRED по RTCP",
            subtitle="Меняет OPUS_SET_DRED_DURATION на лету по потерям RTCP RR/XR",
            active=opus_s["dynamic_dred"],
        )
        self.opus_dyn_dred_row.set_sensitive(has_dred and opus_s["dred"])
        self.opus_dyn_dred_row.connect("notify::active", self._on_opus_changed)
        opus_grp.add(self.opus_dyn_dred_row)

        page.add(opus_grp)

        audio_grp = Adw.PreferencesGroup(
            title="Аудиокодеки",
            description="Включите или отключите аудиокодеки, используемые при согласовании SIP/SDP.",
        )
        audio_codecs = self.controller.get_codecs(is_video=False)
        if not audio_codecs:
            audio_grp.add(Adw.ActionRow(title="Аудиокодеки не найдены"))
        else:
            for codec in audio_codecs:
                audio_grp.add(self._make_codec_row(codec))
        page.add(audio_grp)

        video_grp = Adw.PreferencesGroup(
            title="Видеокодеки",
            description="Включите или отключите видеокодеки для видеозвонков.",
        )
        video_codecs = self.controller.get_codecs(is_video=True)
        if not video_codecs:
            video_grp.add(Adw.ActionRow(title="Видеокодеки не найдены"))
        else:
            for codec in video_codecs:
                video_grp.add(self._make_codec_row(codec))
        page.add(video_grp)

        self.add(page)

    def _make_codec_row(self, codec: CodecInfo) -> Adw.SwitchRow:
        parts = []
        if codec.clock_rate > 0:
            parts.append(f"{codec.clock_rate} Гц")
        if not codec.is_video and codec.channels > 0:
            parts.append(f"{codec.channels} кан.")
        if codec.description:
            parts.append(codec.description)

        row = Adw.SwitchRow(
            title=codec.mime.upper(),
            subtitle="  •  ".join(parts),
            active=codec.enabled,
        )
        row.connect(
            "notify::active",
            lambda r, _p, c=codec: self.controller.set_codec_enabled(c, r.get_active()),
        )
        return row

    def _on_ptime_changed(self, *_args) -> None:
        up = int(self.up_ptime_row.get_value())
        down = int(self.down_ptime_row.get_value())
        self.controller.set_audio_ptime(up, down)

    def _on_opus_dred_toggled(self, row: Adw.SwitchRow, _pspec) -> None:
        self._on_opus_changed()
        if row.get_active() and self.controller.has_opus_dred() and not self.controller.is_license_unlocked():
            from .. import license as lic
            dlg = Adw.MessageDialog(
                transient_for=self,
                heading="Премиум-функция Opus DRED",
                body=(
                    f"DRED (libopus 1.6.1) — премиум-функция.\n\n"
                    f"Без ключа активации звонки через Opus с включённым DRED ограничены {lic.get_call_limit_seconds()} секундами.\n\n"
                    f"Обычный Opus (без DRED) и остальные кодеки работают без ограничений. "
                    f"Ввести ключ можно во вкладке «О программе» → «Активация ZPhone»."
                ),
            )
            dlg.add_response("ok", "Понятно")
            dlg.set_default_response("ok")
            dlg.present()

    def _on_opus_changed(self, *_args) -> None:
        bw = OPUS_BW_OPTIONS[self.opus_bw_row.get_selected()][0]
        br = int(self.opus_br_row.get_value())
        loss = int(self.opus_loss_row.get_value())
        cplx = int(self.opus_cplx_row.get_value())
        fec = self.opus_fec_row.get_active()
        dtx = self.opus_dtx_row.get_active()
        dred = self.opus_dred_row.get_active()
        dred_ms = int(self.opus_dred_dur_row.get_value())
        voip = self.opus_voip_row.get_active()
        dyn_dred = self.opus_dyn_dred_row.get_active()
        auto_loss = self.opus_auto_loss_row.get_active()
        self.opus_dred_dur_row.set_sensitive(self.controller.has_opus_dred() and dred)
        self.opus_dyn_dred_row.set_sensitive(self.controller.has_opus_dred() and dred)
        self.controller.set_opus_params(
            bw, fec, dtx,
            use_dred=dred,
            dred_duration_ms=dred_ms,
            bitrate_kbps=br,
            packet_loss_perc=loss,
            complexity=cplx if cplx > 0 else -1,
            voip_mode=voip,
            dynamic_dred=dyn_dred,
            auto_loss=auto_loss,
        )

    # =========================================================================
    # Page 4: Security (ZRTP) & General Preferences
    # =========================================================================
    def _build_security_general_page(self) -> None:
        page = Adw.PreferencesPage(
            title="Безопасность и Общие",
            icon_name="security-high-symbolic",
        )

        sec_grp = Adw.PreferencesGroup(
            title="Шифрование ZRTP и NAT",
            description="Глобальные настройки шифрования по умолчанию для всех звонков.",
        )

        enc_model = Gtk.StringList.new([tr(lbl) for _c, lbl in ENC_OPTIONS])
        self.def_enc_row = Adw.ComboRow(title="Шифрование по умолчанию", model=enc_model)
        cur_enc = int(self.controller.storage.get_setting("default_encryption", str(ENC_ZRTP)))
        enc_idx = next((i for i, (c, _) in enumerate(ENC_OPTIONS) if c == cur_enc), 0)
        self.def_enc_row.set_selected(enc_idx)
        self.def_enc_row.connect("notify::selected", self._save_security)
        sec_grp.add(self.def_enc_row)

        self.mand_enc_row = Adw.SwitchRow(
            title="Обязательное шифрование",
            subtitle="Отклонять звонки, если не удалось согласовать ZRTP/SRTP",
            active=self.controller.storage.get_setting("mandatory_encryption", "0") == "1",
        )
        self.mand_enc_row.connect("notify::active", self._save_security)
        sec_grp.add(self.mand_enc_row)

        self.stun_row = Adw.EntryRow(
            title="Глобальный STUN-сервер",
            text=self.controller.storage.get_setting("global_stun", ""),
        )
        self.stun_row.connect("changed", self._save_nat)
        sec_grp.add(self.stun_row)

        self.ice_row = Adw.SwitchRow(
            title="Глобальный ICE (RFC 5245)",
            active=self.controller.storage.get_setting("global_ice", "1") == "1",
        )
        self.ice_row.connect("notify::active", self._save_nat)
        sec_grp.add(self.ice_row)

        page.add(sec_grp)

        gen_grp = Adw.PreferencesGroup(title="Интерфейс, трей и записи")

        lang_model = Gtk.StringList.new(["Русский", "English"])
        self.lang_row = Adw.ComboRow(
            title="Язык интерфейса",
            subtitle="Выберите язык интерфейса (перезапустите ZPhone для полного применения)",
            model=lang_model,
        )
        cur_lang = self.controller.get_language()
        self.lang_row.set_selected(1 if cur_lang == "en" else 0)
        self.lang_row.connect("notify::selected", self._on_lang_changed)
        gen_grp.add(self.lang_row)

        self.tray_row = Adw.SwitchRow(
            title="Сворачивать в системный трей при закрытии окна",
            subtitle="Приложение продолжит принимать звонки и SIP MESSAGE в фоне",
            active=self.controller.storage.get_setting("minimize_to_tray", "1") == "1",
        )
        self.tray_row.connect(
            "notify::active",
            lambda r, _: self.controller.storage.set_setting(
                "minimize_to_tray", "1" if r.get_active() else "0"
            ),
        )
        gen_grp.add(self.tray_row)

        self.notif_row = Adw.SwitchRow(
            title="Системные уведомления и звуки",
            subtitle="Показывать уведомления о входящих звонках и сообщениях",
            active=self.controller.storage.get_setting("notifications_enabled", "1") == "1",
        )
        self.notif_row.connect(
            "notify::active",
            lambda r, _: self.controller.storage.set_setting(
                "notifications_enabled", "1" if r.get_active() else "0"
            ),
        )
        gen_grp.add(self.notif_row)

        rec_dir = self.controller.storage.get_setting(
            "recordings_dir", str(self.controller.recordings_dir)
        )
        self.rec_row = Adw.EntryRow(title="Папка для записей звонков", text=rec_dir, show_apply_button=True)
        self.rec_row.connect("apply", self._save_rec_dir)
        gen_grp.add(self.rec_row)

        ring_path = self.controller.storage.get_setting("ringtone_path", "")
        self.ring_file_row = Adw.EntryRow(
            title="Файл рингтона (опц., WAV/OGG/MP3)",
            text=ring_path,
            show_apply_button=True,
        )
        self.ring_file_row.connect("apply", self._save_ringtone)
        gen_grp.add(self.ring_file_row)

        page.add(gen_grp)
        self.add(page)

    # =========================================================================
    # Page 5: About & Updates
    # =========================================================================
    def _build_about_page(self) -> None:
        import webbrowser

        page = Adw.PreferencesPage(
            name="about",
            title="О программе",
            icon_name="help-about-symbolic",
        )

        about_grp = Adw.PreferencesGroup(
            title=APP_NAME,
            description="Современный SIP/ZRTP софтфон для аудио, видеозвонков и SIP MESSAGE",
        )

        ver_row = Adw.ActionRow(title="Версия", subtitle=f"v{__version__}")
        about_grp.add(ver_row)

        date_row = Adw.ActionRow(title="Дата сборки", subtitle=BUILD_DATE)
        about_grp.add(date_row)

        author_row = Adw.ActionRow(title="Создатель", subtitle=APP_AUTHOR)
        about_grp.add(author_row)

        opus_info = "libopus 1.6.1 (DRED)" if self.controller.has_opus_dred() else "Стандартный (системный liblinphone)"
        opus_info_row = Adw.ActionRow(title="Кодек Opus", subtitle=opus_info)
        about_grp.add(opus_info_row)

        repo_row = Adw.ActionRow(title="Репозиторий GitHub", subtitle=APP_URL)
        repo_btn = Gtk.Button(label="Открыть")
        repo_btn.set_valign(Gtk.Align.CENTER)
        repo_btn.connect("clicked", lambda _b: webbrowser.open(APP_URL))
        repo_row.add_suffix(repo_btn)
        about_grp.add(repo_row)

        page.add(about_grp)

        # Activation / License group (only in builds with libopus 1.6.1 + DRED)
        from .. import license as lic
        if lic.has_call_time_limit() and self.controller.has_opus_dred():
            lic_grp = Adw.PreferencesGroup(title="Активация ZPhone")
            unlocked = self.controller.is_license_unlocked()
            dev_id = self.controller.get_device_id_formatted()
            exp_lbl = lic.get_expiry_label(self.controller.storage)
            exp_suffix = f" (до {exp_lbl})" if exp_lbl else ""
            lim = lic.get_call_limit_seconds()
            if unlocked:
                lic_sub = f"Активировано{exp_suffix} (Opus DRED без ограничений)"
            elif lic.is_revoked(self.controller.storage):
                lic_sub = f"Ключ деактивирован — ограничение {lim} сек при включённом Opus DRED (обычный Opus и другие кодеки без ограничений)"
            elif lic.is_expired(self.controller.storage) and exp_lbl:
                lic_sub = f"Срок действия ключа истёк {exp_lbl} — ограничение {lim} сек при включённом Opus DRED (обычный Opus и другие кодеки без ограничений)"
            else:
                lic_sub = f"Ограничение {lim} сек при включённом Opus DRED (обычный Opus и другие кодеки без ограничений)"

            self.lic_status_row = Adw.ActionRow(
                title="Статус",
                subtitle=lic_sub,
            )
            lic_grp.add(self.lic_status_row)

            dev_row = Adw.ActionRow(title="ID устройства", subtitle=dev_id)
            copy_btn = Gtk.Button(label="Копировать")
            copy_btn.set_valign(Gtk.Align.CENTER)
            copy_btn.connect("clicked", lambda _b, d=dev_id: self._copy_to_clipboard(d))
            dev_row.add_suffix(copy_btn)
            lic_grp.add(dev_row)

            if not unlocked:
                self.lic_entry_row = Adw.EntryRow(title="Ключ активации (ZPH1-... / ZPH2-...)")
                act_btn = Gtk.Button(label="Активировать")
                act_btn.add_css_class("suggested-action")
                act_btn.set_valign(Gtk.Align.CENTER)
                act_btn.connect("clicked", self._on_activate_license)
                self.lic_entry_row.add_suffix(act_btn)
                lic_grp.add(self.lic_entry_row)

            page.add(lic_grp)

        # Updates group
        upd_grp = Adw.PreferencesGroup(
            title="Обновления программы",
            description=f"Текущая версия: v{__version__}",
        )
        self.upd_en_row = Adw.SwitchRow(
            title="Разрешить проверку обновлений",
            subtitle="Запрашивать последнюю версию с GitHub",
            active=self.controller.storage.get_setting("update_check_enabled", "1") == "1",
        )
        self.upd_en_row.connect("notify::active", self._on_upd_toggle)
        upd_grp.add(self.upd_en_row)

        self._pending_release: Optional[ReleaseInfo] = None
        self.upd_action_row = Adw.ActionRow(
            title="Проверка версии",
            subtitle="Нажмите кнопку, чтобы проверить наличие новой версии",
        )
        upd_btns_box = Gtk.Box(spacing=6)
        upd_btns_box.set_valign(Gtk.Align.CENTER)
        self.upd_btn = Gtk.Button(label="Проверить обновления")
        self.upd_btn.set_sensitive(self.upd_en_row.get_active())
        self.upd_btn.connect("clicked", self._on_check_updates)
        self.upd_install_btn = Gtk.Button(label="Обновить")
        self.upd_install_btn.add_css_class("suggested-action")
        self.upd_install_btn.set_visible(False)
        self.upd_install_btn.connect("clicked", self._on_install_update)
        upd_btns_box.append(self.upd_btn)
        upd_btns_box.append(self.upd_install_btn)
        self.upd_action_row.add_suffix(upd_btns_box)
        upd_grp.add(self.upd_action_row)

        self.upd_progress = Gtk.ProgressBar()
        self.upd_progress.set_margin_top(6)
        self.upd_progress.set_visible(False)
        upd_grp.add(self.upd_progress)
        page.add(upd_grp)

        self.add(page)

    def _copy_to_clipboard(self, text: str) -> None:
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set(text)

    def _on_activate_license(self, _btn: Gtk.Button) -> None:
        from .. import license as lic
        key = self.lic_entry_row.get_text().strip()
        if self.controller.activate_license(key):
            exp_lbl = lic.get_expiry_label(self.controller.storage)
            exp_suffix = f" (до {exp_lbl})" if exp_lbl else ""
            self.lic_status_row.set_subtitle(tr(f"Активировано{exp_suffix} (Opus DRED без ограничений)"))
            if hasattr(self, "opus_dred_row"):
                self.opus_dred_row.set_subtitle(
                    tr("Глубокое восстановление потерянных пакетов речи (libopus 1.6.1) — активировано")
                )
            self.lic_entry_row.set_text("")
            self.lic_entry_row.set_visible(False)
        elif lic.is_revoked(self.controller.storage):
            self.lic_status_row.set_subtitle(tr("Это устройство заблокировано в списке отзыва"))
        elif lic.is_key_expired_for_device(lic.get_raw_device_id(), key):
            exp_txt = lic.format_key_expiry(key)
            self.lic_status_row.set_subtitle(tr(f"Срок действия этого ключа истёк ({exp_txt})"))
        else:
            self.lic_status_row.set_subtitle(tr("Неверный ключ активации для этого устройства"))

    def _on_lang_changed(self, row: Adw.ComboRow, _pspec) -> None:
        lang = "en" if row.get_selected() == 1 else "ru"
        self.controller.set_language(lang)
        self.lang_row.set_subtitle(tr("Язык изменён — перезапустите ZPhone для полного применения"))

    def _on_upd_toggle(self, row: Adw.SwitchRow, _pspec) -> None:
        enabled = row.get_active()
        self.controller.storage.set_setting("update_check_enabled", "1" if enabled else "0")
        self.upd_btn.set_sensitive(enabled)
        if not enabled:
            self._pending_release = None
            self.upd_install_btn.set_visible(False)
            self.upd_progress.set_visible(False)
            self.upd_action_row.set_subtitle(tr("Проверка обновлений отключена"))

    def _on_check_updates(self, _btn: Gtk.Button) -> None:
        import threading
        import webbrowser

        self.upd_btn.set_sensitive(False)
        self.upd_install_btn.set_visible(False)
        self.upd_progress.set_visible(False)
        self._pending_release = None
        self.upd_action_row.set_subtitle(tr("Проверка..."))

        def _worker():
            from .. import license as lic

            lic.refresh_revocation_list(self.controller.storage)
            info = fetch_latest_release(__version__)

            def _apply():
                if self._closed:
                    return False
                self.upd_action_row.set_subtitle(info.message)
                self.upd_btn.set_sensitive(self.upd_en_row.get_active())
                if info.is_newer:
                    if info.asset_url:
                        self._pending_release = info
                        self.upd_install_btn.set_label(tr(f"Обновить до {info.tag}"))
                        self.upd_install_btn.set_sensitive(True)
                        self.upd_install_btn.set_visible(True)
                    elif info.html_url:
                        webbrowser.open(info.html_url)
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_install_update(self, _btn: Gtk.Button) -> None:
        import os
        import threading

        info = self._pending_release
        if info is None:
            return

        self.upd_btn.set_sensitive(False)
        self.upd_install_btn.set_sensitive(False)
        self.upd_progress.set_fraction(0.0)
        self.upd_progress.set_visible(True)
        self.upd_action_row.set_subtitle(tr(f"Скачивание {info.asset_name}..."))

        def _on_progress(done: int, total: int) -> None:
            def _ui():
                if self._closed:
                    return False
                if total > 0:
                    frac = min(1.0, done / total)
                    self.upd_progress.set_fraction(frac)
                    mb_done = done / (1024 * 1024)
                    mb_tot = total / (1024 * 1024)
                    self.upd_action_row.set_subtitle(
                        tr(f"Скачивание: {int(frac * 100)}% ({mb_done:.1f} / {mb_tot:.1f} МБ)")
                    )
                else:
                    self.upd_progress.pulse()
                return False

            GLib.idle_add(_ui)

        def _worker():
            try:
                path = download_release_asset(info, on_progress=_on_progress)
            except Exception as exc:
                err_msg = tr(f"Ошибка скачивания: {exc}")

                def _fail():
                    if self._closed:
                        return False
                    self.upd_action_row.set_subtitle(err_msg)
                    self.upd_progress.set_visible(False)
                    self.upd_btn.set_sensitive(self.upd_en_row.get_active())
                    self.upd_install_btn.set_sensitive(True)
                    return False

                GLib.idle_add(_fail)
                return

            if self._closed:
                return

            def _install_ui():
                if self._closed:
                    return False
                self.upd_action_row.set_subtitle(tr("Установка обновления (введите пароль в окне системы)..."))
                self.upd_progress.set_fraction(1.0)
                return False

            GLib.idle_add(_install_ui)
            ok, msg, should_exit = apply_downloaded_update(path)

            def _done():
                if not self._closed:
                    self.upd_action_row.set_subtitle(msg)
                    self.upd_progress.set_visible(False)
                if ok and should_exit:
                    app = Gtk.Application.get_default()
                    GLib.timeout_add(
                        200,
                        lambda: (app.quit() if app is not None else os._exit(0), False)[1],
                    )
                elif not self._closed:
                    self.upd_btn.set_sensitive(self.upd_en_row.get_active())
                    self.upd_install_btn.set_sensitive(True)
                return False

            GLib.idle_add(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _save_security(self, *_args) -> None:
        enc = ENC_OPTIONS[self.def_enc_row.get_selected()][0]
        mand = self.mand_enc_row.get_active()
        self.controller.storage.set_setting("default_encryption", str(enc))
        self.controller.storage.set_setting("mandatory_encryption", "1" if mand else "0")
        self.controller.apply_default_encryption()

    def _save_nat(self, *_args) -> None:
        stun = self.stun_row.get_text().strip()
        ice = self.ice_row.get_active()
        self.controller.storage.set_setting("global_stun", stun)
        self.controller.storage.set_setting("global_ice", "1" if ice else "0")
        self.controller.engine.set_nat_policy(stun, ice)

    def _save_rec_dir(self, row: Adw.EntryRow) -> None:
        from pathlib import Path
        p = row.get_text().strip()
        if not p:
            return
        try:
            Path(p).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        self.controller.recordings_dir = Path(p)
        self.controller.storage.set_setting("recordings_dir", p)
        self.controller.engine.set_recordings_dir(p)

    def _save_ringtone(self, row: Adw.EntryRow) -> None:
        p = row.get_text().strip()
        self.controller.storage.set_setting("ringtone_path", p)
