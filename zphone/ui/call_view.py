from __future__ import annotations

from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Graphene", "1.0")
from gi.repository import Adw, Gdk, GLib, Graphene, Gtk, Pango

from ..engine_bridge import PhoneController, VIDEO_PREVIEW, VIDEO_REMOTE
from ..i18n import tr, translate_gtk_tree
from ..models import ActiveCall, format_duration


class VideoFrameWidget(Gtk.Widget):
    """GPU-accelerated GTK4 video surface with strict sizing (never expands PiP to raw camera resolution)."""

    def __init__(self, fixed_w: int = 0, fixed_h: int = 0, cover: bool = False) -> None:
        super().__init__()
        self._texture: Optional[Gdk.Texture] = None
        self._fixed_w = int(fixed_w)
        self._fixed_h = int(fixed_h)
        self._cover = bool(cover)
        if self._fixed_w > 0 and self._fixed_h > 0:
            self.set_size_request(self._fixed_w, self._fixed_h)
        self.set_overflow(Gtk.Overflow.HIDDEN)

    def set_texture(self, texture: Optional[Gdk.Texture]) -> None:
        self._texture = texture
        self.queue_draw()

    def do_measure(self, orientation: Gtk.Orientation, for_size: int):
        if orientation == Gtk.Orientation.HORIZONTAL:
            return (self._fixed_w, self._fixed_w, -1, -1)
        return (self._fixed_h, self._fixed_h, -1, -1)

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        tex = self._texture
        if tex is None:
            return
        w = float(self.get_width())
        h = float(self.get_height())
        tw = float(tex.get_width())
        th = float(tex.get_height())
        if w <= 0.0 or h <= 0.0 or tw <= 0.0 or th <= 0.0:
            return

        scale = max(w / tw, h / th) if self._cover else min(w / tw, h / th)
        dw = tw * scale
        dh = th * scale
        ox = (w - dw) * 0.5
        oy = (h - dh) * 0.5

        snapshot.save()
        if self._cover:
            clip = Graphene.Rect().init(0.0, 0.0, w, h)
            snapshot.push_clip(clip)
        if ox != 0.0 or oy != 0.0:
            pt = Graphene.Point().init(ox, oy)
            snapshot.translate(pt)
        tex.snapshot(snapshot, dw, dh)
        if self._cover:
            snapshot.pop()
        snapshot.restore()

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
    "updating": "Обновление медиа...",
    "end": "Завершён",
    "error": "Ошибка звонка",
}


class CallView(Gtk.Box):
    """Active call interface with Wayland/X11-safe video rendering, ZRTP SAS verification, DTMF, transfer, and recording."""

    def __init__(
        self,
        controller: PhoneController,
        on_toast: Callable[[str], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.controller = controller
        self.on_toast = on_toast
        self.set_margin_top(12)
        self.set_margin_bottom(12)
        self.set_margin_start(16)
        self.set_margin_end(16)
        self.set_hexpand(True)
        self.set_vexpand(True)

        self._video_timer_id: Optional[int] = None
        self._clock_timer_id: Optional[int] = None

        # Multi-call switcher strip (visible when >= 2 calls)
        self.call_tabs_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.call_tabs_box.set_visible(False)
        self.append(self.call_tabs_box)

        # Empty state when no calls are active
        self.empty_page = Adw.StatusPage(
            icon_name="call-start-symbolic",
            title="Нет активных звонков",
            description="Наберите номер на вкладке «Набор» или выберите контакт для аудио/видеозвонка по SIP / ZRTP.",
        )
        self.empty_page.set_vexpand(True)
        self.append(self.empty_page)

        # Main active call container
        self.active_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.active_container.set_vexpand(True)
        self.active_container.set_visible(False)

        # Stage overlay (Remote Video + Audio Fallback + ZRTP Banner + QoS + PiP Local Video)
        stage_overlay = Gtk.Overlay()
        stage_overlay.add_css_class("call-stage")
        stage_overlay.set_hexpand(True)
        stage_overlay.set_vexpand(True)

        # Remote video picture (fills stage with aspect-ratio CONTAIN, never forces window growth)
        self.remote_picture = VideoFrameWidget(fixed_w=0, fixed_h=0, cover=False)
        self.remote_picture.set_hexpand(True)
        self.remote_picture.set_vexpand(True)
        self.remote_picture.set_visible(False)

        # Audio-only / connecting centerpiece
        self.audio_center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.audio_center.set_valign(Gtk.Align.CENTER)
        self.audio_center.set_halign(Gtk.Align.CENTER)

        self.avatar = Adw.Avatar(size=96, text="?", show_initials=True)
        self.audio_center.append(self.avatar)

        self.peer_name_label = Gtk.Label(label="")
        self.peer_name_label.add_css_class("call-stage-title")
        self.audio_center.append(self.peer_name_label)

        self.peer_uri_label = Gtk.Label(label="")
        self.peer_uri_label.add_css_class("call-stage-subtitle")
        self.audio_center.append(self.peer_uri_label)

        self.call_status_label = Gtk.Label(label="")
        self.call_status_label.add_css_class("call-stage-subtitle")
        self.audio_center.append(self.call_status_label)

        stage_base = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        stage_base.set_hexpand(True)
        stage_base.set_vexpand(True)
        stage_base.append(self.remote_picture)
        stage_base.append(self.audio_center)
        stage_overlay.set_child(stage_base)

        # Top overlay bar: ZRTP / encryption bar + QoS pill
        top_overlay = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        top_overlay.set_valign(Gtk.Align.START)
        top_overlay.set_halign(Gtk.Align.FILL)
        top_overlay.set_margin_top(12)
        top_overlay.set_margin_start(12)
        top_overlay.set_margin_end(12)

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        # ZRTP security pill/card
        self.zrtp_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.zrtp_box.add_css_class("zrtp-bar")
        self.zrtp_box.set_valign(Gtk.Align.CENTER)

        self.zrtp_icon = Gtk.Image.new_from_icon_name("security-medium-symbolic")
        self.zrtp_box.append(self.zrtp_icon)

        zrtp_text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.zrtp_title = Gtk.Label(label="Шифрование: ожидание...", xalign=0)
        self.zrtp_title.set_markup("<b>Шифрование</b>")
        self.zrtp_detail = Gtk.Label(label="", xalign=0)
        self.zrtp_detail.add_css_class("caption")
        zrtp_text_box.append(self.zrtp_title)
        zrtp_text_box.append(self.zrtp_detail)
        self.zrtp_box.append(zrtp_text_box)

        self.zrtp_sas_label = Gtk.Label(label="")
        self.zrtp_sas_label.add_css_class("zrtp-sas-code")
        self.zrtp_sas_label.set_visible(False)
        self.zrtp_box.append(self.zrtp_sas_label)

        self.zrtp_verify_btn = Gtk.Button(label="Подтвердить SAS")
        self.zrtp_verify_btn.add_css_class("suggested-action")
        self.zrtp_verify_btn.set_valign(Gtk.Align.CENTER)
        self.zrtp_verify_btn.set_visible(False)
        self.zrtp_verify_btn.connect("clicked", self._on_toggle_zrtp_verify)
        self.zrtp_box.append(self.zrtp_verify_btn)

        top_row.append(self.zrtp_box)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        top_row.append(spacer)

        # Live timer + QoS telemetry pill
        self.qos_label = Gtk.Label(label="00:00")
        self.qos_label.add_css_class("qos-pill")
        self.qos_label.set_valign(Gtk.Align.CENTER)
        self.qos_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.qos_label.set_max_width_chars(28)
        top_row.append(self.qos_label)

        top_overlay.append(top_row)

        self.limit_label = Gtk.Label(label="")
        self.limit_label.set_halign(Gtk.Align.CENTER)
        self.limit_label.set_visible(False)
        top_overlay.append(self.limit_label)

        stage_overlay.add_overlay(top_overlay)

        # Bottom-right overlay: compact fixed-size Local camera Picture-in-Picture (136x76)
        self.pip_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.pip_frame.add_css_class("pip-frame")
        self.pip_frame.set_halign(Gtk.Align.END)
        self.pip_frame.set_valign(Gtk.Align.END)
        self.pip_frame.set_margin_end(12)
        self.pip_frame.set_margin_bottom(12)
        self.pip_frame.set_overflow(Gtk.Overflow.HIDDEN)
        self.pip_frame.set_visible(False)

        self.preview_picture = VideoFrameWidget(fixed_w=136, fixed_h=76, cover=True)
        self.pip_frame.append(self.preview_picture)
        stage_overlay.add_overlay(self.pip_frame)

        self.active_container.append(stage_overlay)

        # Collapsible DTMF 4x4 keypad (0-9, A-D, *, #)
        self.dtmf_revealer = Gtk.Revealer()
        self.dtmf_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        dtmf_grid = Gtk.Grid(row_spacing=6, column_spacing=6)
        dtmf_grid.set_halign(Gtk.Align.CENTER)
        dtmf_rows = [
            ["1", "2", "3", "A"],
            ["4", "5", "6", "B"],
            ["7", "8", "9", "C"],
            ["*", "0", "#", "D"],
        ]
        for r_idx, row in enumerate(dtmf_rows):
            for c_idx, ch in enumerate(row):
                b = Gtk.Button(label=ch)
                b.set_size_request(52, 36)
                b.connect("clicked", self._on_dtmf_clicked, ch)
                dtmf_grid.attach(b, c_idx, r_idx, 1, 1)
        self.dtmf_revealer.set_child(dtmf_grid)
        self.active_container.append(self.dtmf_revealer)

        # Call control dock (2 centered rows so it fits cleanly inside 380-460px width)
        controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        controls.set_halign(Gtk.Align.CENTER)
        controls.set_margin_top(4)
        controls.set_margin_bottom(4)

        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row1.set_halign(Gtk.Align.CENTER)
        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row2.set_halign(Gtk.Align.CENTER)

        self.mute_btn = self._make_ctrl_btn("microphone-sensitivity-high-symbolic", "Выключить микрофон", self._on_mute)
        self.video_btn = self._make_ctrl_btn("camera-video-symbolic", "Включить / выключить видео", self._on_video)
        self.cam_btn = self._make_ctrl_btn("camera-photo-symbolic", "Отключить отправку камеры", self._on_camera)
        self.hold_btn = self._make_ctrl_btn("media-playback-pause-symbolic", "Удержание (Hold)", self._on_hold)
        self.dtmf_btn = self._make_ctrl_btn("input-dialpad-symbolic", "Клавиатура DTMF", self._on_dtmf_toggle)
        self.rec_btn = self._make_ctrl_btn("media-record-symbolic", "Запись звонка", self._on_record)
        self.transfer_btn = self._make_ctrl_btn("mail-forward-symbolic", "Перевод звонка (Transfer)", self._on_transfer)
        self.stats_btn = self._make_ctrl_btn("dialog-information-symbolic", "Статистика текущего звонка", self._on_show_stats)

        self.hangup_btn = Gtk.Button.new_from_icon_name("call-stop-symbolic")
        self.hangup_btn.add_css_class("call-hangup-btn")
        self.hangup_btn.set_tooltip_text("Завершить звонок")
        self.hangup_btn.connect("clicked", self._on_hangup)

        for b in [self.mute_btn, self.video_btn, self.cam_btn, self.hold_btn, self.dtmf_btn]:
            row1.append(b)
        for b in [self.rec_btn, self.transfer_btn, self.stats_btn, self.hangup_btn]:
            row2.append(b)

        controls.append(row1)
        controls.append(row2)
        self.active_container.append(controls)
        self.append(self.active_container)

        # Subscribe to controller updates
        self.controller.subscribe("calls_changed", self.refresh)
        self.controller.subscribe("call_encryption_changed", lambda _c: self.refresh())
        self.controller.subscribe("call_stats_updated", self._on_stats_updated)
        self.controller.subscribe("mic_muted_changed", lambda _m: self.refresh())

        self.refresh()

    def _make_ctrl_btn(self, icon: str, tooltip: str, handler: Callable) -> Gtk.Button:
        btn = Gtk.Button.new_from_icon_name(icon)
        btn.add_css_class("call-ctrl-btn")
        btn.set_tooltip_text(tooltip)
        btn.connect("clicked", handler)
        return btn

    def _selected_call(self) -> Optional[ActiveCall]:
        cid = self.controller.selected_call_id
        if cid and cid in self.controller.active_calls:
            return self.controller.active_calls[cid]
        if self.controller.active_calls:
            first = next(iter(self.controller.active_calls.values()))
            self.controller.selected_call_id = first.call_id
            return first
        return None

    def _ensure_timers(self, running: bool) -> None:
        if running:
            if self._video_timer_id is None:
                self._video_timer_id = GLib.timeout_add(33, self._poll_video_frames)
            if self._clock_timer_id is None:
                self._clock_timer_id = GLib.timeout_add(1000, self._tick_clock)
        else:
            if self._video_timer_id is not None:
                GLib.source_remove(self._video_timer_id)
                self._video_timer_id = None
            if self._clock_timer_id is not None:
                GLib.source_remove(self._clock_timer_id)
                self._clock_timer_id = None

    def _poll_video_frames(self) -> bool:
        call = self._selected_call()
        if not call:
            return True

        if call.has_video:
            rem = self.controller.engine.poll_video_frame(VIDEO_REMOTE)
            if rem is not None:
                data, w, h, stride = rem
                tex = Gdk.MemoryTexture.new(
                    w, h, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(data), stride
                )
                self.remote_picture.set_texture(tex)
                self.remote_picture.set_visible(True)
                self.audio_center.set_visible(False)

            prev = self.controller.engine.poll_video_frame(VIDEO_PREVIEW)
            if prev is not None and call.camera_enabled:
                data, w, h, stride = prev
                tex = Gdk.MemoryTexture.new(
                    w, h, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(data), stride
                )
                self.preview_picture.set_texture(tex)
                self.pip_frame.set_visible(True)
        return True

    def _tick_clock(self) -> bool:
        call = self._selected_call()
        if call and call.connected_at:
            self._update_qos_label(call)
        return True

    def _on_stats_updated(self, call: ActiveCall) -> None:
        sel = self._selected_call()
        if sel and sel.call_id == call.call_id:
            self._update_qos_label(call)

    def _update_qos_label(self, call: ActiveCall) -> None:
        import time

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
        if call.down_kbps > 0 or call.up_kbps > 0:
            parts.append(f"↓{call.down_kbps:.0f} ↑{call.up_kbps:.0f} kb/s")
        self.qos_label.set_label("  •  ".join(parts))

    def refresh(self) -> None:
        calls = list(self.controller.active_calls.values())
        call = self._selected_call()

        has_calls = call is not None
        self.empty_page.set_visible(not has_calls)
        self.active_container.set_visible(has_calls)
        self._ensure_timers(has_calls)

        # Rebuild multi-call switcher
        while True:
            ch = self.call_tabs_box.get_first_child()
            if ch is None:
                break
            self.call_tabs_box.remove(ch)

        if len(calls) > 1:
            self.call_tabs_box.set_visible(True)
            for c in calls:
                lbl = f"{c.remote_name} ({tr(STATE_RU.get(c.state, c.state))})"
                btn = Gtk.ToggleButton(label=lbl)
                btn.set_active(call is not None and c.call_id == call.call_id)
                btn.connect("clicked", self._on_switch_call, c.call_id)
                self.call_tabs_box.append(btn)
        else:
            self.call_tabs_box.set_visible(False)

        if not call:
            self.remote_picture.set_texture(None)
            self.remote_picture.set_visible(False)
            self.preview_picture.set_texture(None)
            self.pip_frame.set_visible(False)
            return

        # Peer info
        self.avatar.set_text(call.remote_name or "?")
        self.peer_name_label.set_label(call.remote_name or call.remote_uri)
        self.peer_uri_label.set_label(call.remote_uri)
        st_ru = tr(STATE_RU.get(call.state, call.state))
        if call.audio_codec:
            st_ru += f"  •  {tr(call.audio_codec)}"
        if call.is_recording:
            st_ru += tr("  •  ● ЗАПИСЬ")
        self.call_status_label.set_label(st_ru)
        rem = self.controller.get_call_remaining_limit(call.call_id)
        if rem is not None:
            self.limit_label.set_markup(
                f'<span foreground="#FFD166"><b>{GLib.markup_escape_text(tr(f"Лимит Opus DRED: осталось {rem} сек"))}</b></span>'
            )
            self.limit_label.set_visible(True)
        else:
            self.limit_label.set_visible(False)

        if not call.has_video:
            self.remote_picture.set_texture(None)
            self.remote_picture.set_visible(False)
            self.preview_picture.set_texture(None)
            self.pip_frame.set_visible(False)
            self.audio_center.set_visible(True)
        elif not call.camera_enabled:
            self.preview_picture.set_texture(None)
            self.pip_frame.set_visible(False)

        # ZRTP / Encryption banner
        self.zrtp_box.remove_css_class("zrtp-verified")
        self.zrtp_box.remove_css_class("zrtp-unverified")
        if call.encryption_mode == "ZRTP":
            algo_info = " / ".join(x for x in [call.cipher_algo, call.key_agreement] if x)
            if call.sas_verified:
                self.zrtp_box.add_css_class("zrtp-verified")
                self.zrtp_icon.set_from_icon_name("security-high-symbolic")
                self.zrtp_title.set_markup(f"<b>{GLib.markup_escape_text(tr('ZRTP подтверждён'))}</b>")
                self.zrtp_detail.set_label(algo_info or tr("Защищённое соединение"))
                self.zrtp_verify_btn.set_label(tr("Сбросить"))
                self.zrtp_verify_btn.remove_css_class("suggested-action")
            else:
                self.zrtp_box.add_css_class("zrtp-unverified")
                self.zrtp_icon.set_from_icon_name("security-medium-symbolic")
                self.zrtp_title.set_markup(f"<b>{GLib.markup_escape_text(tr('ZRTP активен — сверьте код SAS'))}</b>")
                self.zrtp_detail.set_label(algo_info or tr("Назовите код собеседнику для проверки"))
                self.zrtp_verify_btn.set_label(tr("Подтвердить SAS"))
                self.zrtp_verify_btn.add_css_class("suggested-action")
            self.zrtp_sas_label.set_label(call.sas_token or "----")
            self.zrtp_sas_label.set_visible(bool(call.sas_token))
            self.zrtp_verify_btn.set_visible(bool(call.sas_token))
        elif call.encrypted:
            self.zrtp_box.add_css_class("zrtp-verified")
            self.zrtp_icon.set_from_icon_name("security-high-symbolic")
            self.zrtp_title.set_markup(f"<b>{GLib.markup_escape_text(tr(f'Шифрование: {call.encryption_mode}'))}</b>")
            self.zrtp_detail.set_label(tr("Медиапоток зашифрован"))
            self.zrtp_sas_label.set_visible(False)
            self.zrtp_verify_btn.set_visible(False)
        else:
            self.zrtp_icon.set_from_icon_name("security-low-symbolic")
            self.zrtp_title.set_markup(f"<b>{GLib.markup_escape_text(tr('Без шифрования'))}</b>")
            self.zrtp_detail.set_label(tr("Ожидание ZRTP / SRTP..."))
            self.zrtp_sas_label.set_visible(False)
            self.zrtp_verify_btn.set_visible(False)

        self._update_qos_label(call)

        # Control button visual states
        muted = self.controller.is_mic_muted()
        self.mute_btn.set_icon_name(
            "microphone-disabled-symbolic" if muted else "microphone-sensitivity-high-symbolic"
        )
        self._set_class(self.mute_btn, "call-ctrl-active", muted)
        self._set_class(self.video_btn, "call-ctrl-active", call.has_video)
        self.video_btn.set_sensitive(call.state == "streams_running")
        self._set_class(self.cam_btn, "call-ctrl-active", not call.camera_enabled)
        self.cam_btn.set_sensitive(call.has_video)
        self._set_class(self.hold_btn, "call-ctrl-active", call.is_paused)
        self.hold_btn.set_icon_name(
            "media-playback-start-symbolic" if call.is_paused else "media-playback-pause-symbolic"
        )
        self._set_class(self.rec_btn, "call-ctrl-recording", call.is_recording)

    @staticmethod
    def _set_class(widget: Gtk.Widget, cls: str, enabled: bool) -> None:
        if enabled:
            widget.add_css_class(cls)
        else:
            widget.remove_css_class(cls)

    # Handlers
    def _on_switch_call(self, _btn: Gtk.ToggleButton, call_id: int) -> None:
        self.controller.selected_call_id = call_id
        self.refresh()

    def _on_toggle_zrtp_verify(self, _btn: Gtk.Button) -> None:
        call = self._selected_call()
        if not call:
            return
        new_val = not call.sas_verified
        self.controller.set_zrtp_verified(call.call_id, new_val)
        self.on_toast(
            tr("ZRTP SAS подтверждён и сохранён в кэше" if new_val else "Подтверждение ZRTP SAS сброшено")
        )

    def _on_mute(self, _btn: Gtk.Button) -> None:
        self.controller.toggle_mute()

    def _on_video(self, _btn: Gtk.Button) -> None:
        call = self._selected_call()
        if call and not self.controller.toggle_video(call.call_id):
            self.on_toast(tr("Не удалось переключить видео"))

    def _on_camera(self, _btn: Gtk.Button) -> None:
        call = self._selected_call()
        if call:
            self.controller.toggle_camera(call.call_id)

    def _on_hold(self, _btn: Gtk.Button) -> None:
        call = self._selected_call()
        if call:
            self.controller.toggle_hold(call.call_id)

    def _on_dtmf_toggle(self, _btn: Gtk.Button) -> None:
        revealed = not self.dtmf_revealer.get_reveal_child()
        self.dtmf_revealer.set_reveal_child(revealed)
        self._set_class(self.dtmf_btn, "call-ctrl-active", revealed)

    def _on_dtmf_clicked(self, _btn: Gtk.Button, ch: str) -> None:
        call = self._selected_call()
        if call:
            self.controller.send_dtmf(call.call_id, ch)

    def _on_record(self, _btn: Gtk.Button) -> None:
        call = self._selected_call()
        if not call:
            return
        was_recording = call.is_recording
        rec = self.controller.toggle_recording(call.call_id)
        if rec == was_recording:
            self.on_toast(tr("Не удалось остановить запись" if rec else "Не удалось начать запись"))
        elif rec:
            self.on_toast(tr(f"Запись начата: {call.recording_path}"))
        else:
            self.on_toast(tr("Запись остановлена"))

    def _on_hangup(self, _btn: Gtk.Button) -> None:
        call = self._selected_call()
        if call:
            self.controller.hangup_call(call.call_id)

    def _on_show_stats(self, _btn: Gtk.Button) -> None:
        call = self._selected_call()
        if not call:
            return
        parent = self.get_root()
        win = Adw.Window(title=tr("Статистика текущего звонка"), modal=True, transient_for=parent)
        win.set_default_size(380, -1)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.append(Adw.HeaderBar())

        lbl = Gtk.Label(xalign=0)
        lbl.set_margin_top(14)
        lbl.set_margin_bottom(16)
        lbl.set_margin_start(16)
        lbl.set_margin_end(16)
        lbl.set_selectable(True)
        box.append(lbl)

        def _render() -> bool:
            c = self.controller.active_calls.get(call.call_id)
            if not c or not win.get_visible():
                return False
            import time as _t
            dur = max(c.duration_sec, int(_t.time()) - c.connected_at) if c.connected_at else c.duration_sec
            lines = [
                tr(f"Собеседник: {c.remote_name} ({c.remote_uri})"),
                tr(f"Состояние: {STATE_RU.get(c.state, c.state)}"),
                tr(f"Длительность: {format_duration(dur)}"),
                tr(f"Аудиокодек: {c.audio_codec or '—'}"),
            ]
            if c.audio_fmtp:
                lines.append(f"FMTP: {c.audio_fmtp}")
            if c.video_codec:
                lines.append(tr(f"Видеокодек: {c.video_codec}"))
            lines.extend([
                tr(f"RTT (задержка): {c.rtt_ms:.1f} мс"),
                tr(f"Jitter: {c.jitter_ms:.1f} мс"),
                tr(f"Потери пакетов: {c.loss_rate:.1f} %"),
                tr(f"Битрейт: ↓ {c.down_kbps:.1f} / ↑ {c.up_kbps:.1f} кбит/с"),
                tr(f"Шифрование: {c.encryption_mode}{' (SAS подтверждён)' if c.sas_verified else ''}"),
            ])
            if c.cipher_algo or c.key_agreement:
                lines.append(f"ZRTP: {c.cipher_algo} / {c.key_agreement}")
            lbl.set_label("\n".join(lines))
            return True

        win.set_content(box)
        win.present()
        _render()
        GLib.timeout_add(1000, _render)

    def _on_transfer(self, _btn: Gtk.Button) -> None:
        call = self._selected_call()
        if not call:
            return
        parent = self.get_root()
        win = Adw.Window(title=tr("Перевод звонка (Transfer)"), modal=True, transient_for=parent)
        win.set_default_size(400, -1)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        hdr = Adw.HeaderBar()
        box.append(hdr)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.set_margin_top(12)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)

        lbl = Gtk.Label(label="Слепой перевод (Blind Transfer) на SIP URI или номер:", xalign=0)
        content.append(lbl)

        entry = Gtk.Entry(placeholder_text="sip:user@domain или 102")
        content.append(entry)

        blind_btn = Gtk.Button(label="Перевести сейчас")
        blind_btn.add_css_class("suggested-action")

        def _do_blind(_b):
            target = entry.get_text().strip()
            if target:
                self.controller.blind_transfer(call.call_id, target)
                self.on_toast(f"Звонок переведён на {target}")
                win.close()

        blind_btn.connect("clicked", _do_blind)
        entry.connect("activate", _do_blind)
        content.append(blind_btn)

        # Attended transfer if another call exists
        others = [c for c in self.controller.active_calls.values() if c.call_id != call.call_id]
        if others:
            content.append(Gtk.Separator())
            att_lbl = Gtk.Label(label="Сопровождаемый перевод (соединить с другим звонком):", xalign=0)
            content.append(att_lbl)
            for oc in others:
                ob = Gtk.Button(label=f"Соединить с {oc.remote_name} ({oc.remote_uri})")

                def _do_att(_b, dest_id=oc.call_id, dest_name=oc.remote_name):
                    self.controller.attended_transfer(call.call_id, dest_id)
                    self.on_toast(f"Сопровождаемый перевод на {dest_name}")
                    win.close()

                ob.connect("clicked", _do_att)
                content.append(ob)

        box.append(content)
        win.set_content(box)
        translate_gtk_tree(win)
        win.present()
