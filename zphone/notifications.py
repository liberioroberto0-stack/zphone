from __future__ import annotations

import os
from typing import Optional

from gi.repository import Gio, GLib

from .i18n import tr

try:
    import gi

    gi.require_version("Gst", "1.0")
    from gi.repository import Gst

    Gst.init(None)
    HAS_GST = True
except Exception:
    Gst = None
    HAS_GST = False


class SoundAlertPlayer:
    """Synthesizes phone ringtone and chat notification chimes using GStreamer (no external audio assets required)."""

    def __init__(self) -> None:
        self._ring_pipeline = None
        self._ring_timer_id: Optional[int] = None
        self._ring_phase = False
        self._custom_ring_path: str = ""
        self._has_bus_watch = False

    def set_custom_ringtone(self, path: str) -> None:
        self._custom_ring_path = path or ""

    @staticmethod
    def _find_default_ringtone() -> str:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        candidates = [
            os.path.join(base_dir, "assets", "ringtone.wav"),
            "/usr/share/zphone/assets/ringtone.wav",
            "/usr/lib/zphone/sdkshare/sounds/linphone/rings/oldphone-mono.wav",
            "/usr/share/sounds/linphone/rings/oldphone-mono.wav",
        ]
        for p in candidates:
            if os.path.isfile(p):
                return p
        return ""

    def start_ringing(self) -> None:
        if not HAS_GST:
            return
        self.stop_ringing()

        ring_file = (
            self._custom_ring_path
            if (self._custom_ring_path and os.path.isfile(self._custom_ring_path))
            else self._find_default_ringtone()
        )
        if ring_file:
            try:
                uri = GLib.filename_to_uri(os.path.abspath(ring_file))
                pipe = Gst.ElementFactory.make("playbin", "zphone-ring")
                if pipe:
                    pipe.set_property("uri", uri)
                    bus = pipe.get_bus()
                    bus.add_signal_watch()
                    bus.connect("message::eos", self._on_file_eos)
                    pipe.set_state(Gst.State.PLAYING)
                    self._ring_pipeline = pipe
                    self._has_bus_watch = True
                    return
            except Exception:
                pass

        # Synthesized classic European dual-tone ring (425 Hz + 450 Hz) pulsing 1s on / 2s off
        try:
            desc = (
                "audiotestsrc name=src wave=sine freq=440 volume=0.18 ! "
                "audioconvert ! autoaudiosink"
            )
            self._ring_pipeline = Gst.parse_launch(desc)
            self._ring_phase = True
            self._ring_pipeline.set_state(Gst.State.PLAYING)
            self._ring_timer_id = GLib.timeout_add(1100, self._toggle_ring_cadence)
        except Exception:
            self._ring_pipeline = None

    def _on_file_eos(self, _bus, _msg) -> None:
        if self._ring_pipeline:
            self._ring_pipeline.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH, 0)

    def _toggle_ring_cadence(self) -> bool:
        if not self._ring_pipeline:
            self._ring_timer_id = None
            return False
        self._ring_phase = not self._ring_phase
        self._ring_pipeline.set_state(
            Gst.State.PLAYING if self._ring_phase else Gst.State.PAUSED
        )
        return True

    def stop_ringing(self) -> None:
        if self._ring_timer_id is not None:
            GLib.source_remove(self._ring_timer_id)
            self._ring_timer_id = None
        if self._ring_pipeline is not None:
            if self._has_bus_watch:
                try:
                    bus = self._ring_pipeline.get_bus()
                    if bus is not None:
                        bus.remove_signal_watch()
                except Exception:
                    pass
                self._has_bus_watch = False
            try:
                self._ring_pipeline.set_state(Gst.State.NULL)
            except Exception:
                pass
            self._ring_pipeline = None

    def play_message_chime(self) -> None:
        if not HAS_GST:
            return
        try:
            pipe = Gst.parse_launch(
                "audiotestsrc wave=sine freq=880 volume=0.12 num-buffers=5 ! "
                "audioconvert ! autoaudiosink"
            )
            pipe.set_state(Gst.State.PLAYING)
            GLib.timeout_add(350, lambda: (pipe.set_state(Gst.State.NULL), False)[1])
        except Exception:
            pass


class NotificationManager:
    """Desktop notifications via Gio.Notification with interactive call/message actions."""

    def __init__(self, app: Gio.Application) -> None:
        self.app = app
        self.enabled = True
        self.sound = SoundAlertPlayer()

    def notify_incoming_call(self, call_id: int, caller_name: str, caller_uri: str, is_video: bool) -> None:
        if not self.enabled:
            return
        self.sound.start_ringing()
        try:
            notif = Gio.Notification.new(
                tr("Входящий видеозвонок" if is_video else "Входящий звонок")
            )
            notif.set_body(f"{caller_name}\n{caller_uri}")
            notif.set_priority(Gio.NotificationPriority.URGENT)
            notif.set_default_action("app.show-window")
            notif.add_button_with_target(
                tr("Ответить"), "app.accept-call", GLib.Variant.new_int32(call_id)
            )
            notif.add_button_with_target(
                tr("Отклонить"), "app.decline-call", GLib.Variant.new_int32(call_id)
            )
            self.app.send_notification(f"call-{call_id}", notif)
        except Exception:
            pass

    def clear_call_notification(self, call_id: int) -> None:
        self.sound.stop_ringing()
        try:
            self.app.withdraw_notification(f"call-{call_id}")
        except Exception:
            pass

    def notify_message(self, peer_name: str, peer_uri: str, body: str, account_id: int = 0) -> None:
        if not self.enabled:
            return
        self.sound.play_message_chime()
        try:
            notif = Gio.Notification.new(tr(f"SIP сообщение от {peer_name}"))
            preview = body if len(body) <= 160 else body[:157] + "..."
            notif.set_body(preview)
            notif.set_priority(Gio.NotificationPriority.NORMAL)
            notif.set_default_action_and_target(
                "app.open-chat", GLib.Variant.new_string(f"{account_id}|{peer_uri}")
            )
            self.app.send_notification(f"msg-{account_id}-{peer_uri}", notif)
        except Exception:
            pass
