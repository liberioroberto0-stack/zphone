from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import APP_ID
from .engine_bridge import PhoneController
from .i18n import tr
from .models import ActiveCall, ChatMessage
from .notifications import NotificationManager
from .storage import Storage
from .tray import SystemTrayIcon
from .ui.main_window import MainWindow


class ZPhoneApplication(Adw.Application):
    """Main Adw.Application coordinating Storage, Engine, Tray, Notifications, and MainWindow."""

    def __init__(self, force_demo: bool = False, start_minimized: bool = False) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self.force_demo = force_demo
        self.start_minimized = start_minimized
        self.storage: Optional[Storage] = None
        self.controller: Optional[PhoneController] = None
        self.window: Optional[MainWindow] = None
        self.notifications: Optional[NotificationManager] = None
        self.tray: Optional[SystemTrayIcon] = None
        self._notified_call_ids: set[int] = set()

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)

        # Load CSS
        css_path = Path(__file__).resolve().parent / "style.css"
        if css_path.exists():
            provider = Gtk.CssProvider()
            provider.load_from_path(str(css_path))
            display = Gdk.Display.get_default()
            if display is not None:
                Gtk.StyleContext.add_provider_for_display(
                    display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
                )

        # Initialize core services
        self.storage = Storage()
        self.controller = PhoneController(self.storage, force_demo=self.force_demo)
        self.notifications = NotificationManager(self)
        self._apply_notification_settings()

        # Register application actions (used by menu & desktop notification buttons)
        self._register_actions()

        # Subscribe to events for notifications & tray status
        self.controller.subscribe("incoming_call", self._on_incoming_call)
        self.controller.subscribe("stop_ringing", lambda: self.notifications and self.notifications.sound.stop_ringing())
        self.controller.subscribe("calls_changed", self._on_calls_changed)
        self.controller.subscribe("call_limit_reached", self._on_call_limit_reached)
        self.controller.subscribe("message_received", self._on_message_received)
        self.controller.subscribe("accounts_changed", self._update_tray)

        # System tray icon
        self.tray = SystemTrayIcon(
            on_toggle_window=self.toggle_window,
            on_quit=self.quit_app,
        )

        self.controller.start()
        self._update_tray()

    def do_activate(self) -> None:
        if self.window is None:
            assert self.controller is not None
            self.window = MainWindow(
                self,
                self.controller,
                on_settings_applied=self._on_settings_applied,
                on_quit_requested=self.quit_app,
                is_tray_available=lambda: bool(self.tray and self.tray.is_registered),
            )
            if self.start_minimized:
                self.start_minimized = False
                self.window.set_visible(False)
                return
        self.window.set_visible(True)
        self.window.present()

    def do_shutdown(self) -> None:
        if self.notifications:
            for cid in list(self._notified_call_ids):
                self.notifications.clear_call_notification(cid)
            self._notified_call_ids.clear()
            self.notifications.sound.stop_ringing()
        if self.controller:
            self.controller.stop()
        if self.tray:
            self.tray.destroy()
        if self.storage:
            self.storage.close()
        Adw.Application.do_shutdown(self)

    def _register_actions(self) -> None:
        def _add(name: str, cb, param_type=None):
            act = Gio.SimpleAction.new(name, param_type)
            act.connect("activate", cb)
            self.add_action(act)

        _add("show-window", lambda _a, _p: self.show_window())
        _add("open-settings", lambda _a, _p: self._action_open_settings())
        _add("open-about", lambda _a, _p: self._action_open_about())
        _add("refresh-sip", lambda _a, _p: self.controller and self.controller.engine.refresh_registers())
        _add("quit", lambda _a, _p: self.quit_app())
        _add("accept-call", self._action_accept_call, GLib.VariantType.new("i"))
        _add("decline-call", self._action_decline_call, GLib.VariantType.new("i"))
        _add("open-chat", self._action_open_chat, GLib.VariantType.new("s"))

    def show_window(self) -> None:
        if self.window is None:
            self.do_activate()
        else:
            self.window.set_visible(True)
            self.window.present()

    def toggle_window(self) -> None:
        if self.window is None:
            self.do_activate()
            return
        if self.window.get_visible() and self.window.is_active():
            self.window.set_visible(False)
        else:
            self.window.set_visible(True)
            self.window.present()

    def quit_app(self) -> None:
        self.quit()

    def _action_open_settings(self) -> None:
        self.show_window()
        if self.window:
            self.window.open_settings()

    def _action_open_about(self) -> None:
        self.show_window()
        if self.window:
            self.window.open_settings(initial_page="about")

    def _action_accept_call(self, _act, param: GLib.Variant) -> None:
        call_id = param.get_int32()
        if self.notifications:
            self.notifications.clear_call_notification(call_id)
        self._notified_call_ids.discard(call_id)
        self.show_window()
        if self.controller and self.window:
            call = self.controller.active_calls.get(call_id)
            with_video = bool(call and call.remote_video)
            self.controller.accept_call(call_id, with_video=with_video)
            self.window.view_stack.set_visible_child_name("call")

    def _action_decline_call(self, _act, param: GLib.Variant) -> None:
        call_id = param.get_int32()
        if self.notifications:
            self.notifications.clear_call_notification(call_id)
        self._notified_call_ids.discard(call_id)
        if self.controller:
            self.controller.decline_call(call_id)

    def _action_open_chat(self, _act, param: GLib.Variant) -> None:
        raw = param.get_string()
        account_id: Optional[int] = None
        peer_uri = raw
        if "|" in raw:
            acc_str, uri_part = raw.split("|", 1)
            if acc_str.isdigit():
                account_id = int(acc_str)
                peer_uri = uri_part
        self.show_window()
        if self.window:
            self.window.open_chat(peer_uri, account_id=account_id)

    def _apply_notification_settings(self) -> None:
        if not self.storage or not self.notifications:
            return
        self.notifications.enabled = self.storage.get_setting("notifications_enabled", "1") == "1"
        self.notifications.sound.set_custom_ringtone(self.storage.get_setting("ringtone_path", ""))

    def _on_settings_applied(self) -> None:
        self._apply_notification_settings()
        self._update_tray()

    def _on_incoming_call(self, call: ActiveCall) -> None:
        self._notified_call_ids.add(call.call_id)
        if self.notifications:
            self.notifications.notify_incoming_call(
                call.call_id, call.remote_name, call.remote_uri, call.remote_video
            )
        # Bring window forward on incoming call
        self.show_window()
        self._update_tray()

    def _on_call_limit_reached(self, _call_id: int, limit_sec: int) -> None:
        if self.window:
            self.window.show_toast(
                tr(f"Звонок завершён: лимит Opus DRED ({limit_sec} сек) без ключа активации")
            )

    def _on_calls_changed(self) -> None:
        if not self.controller or not self.notifications:
            return
        incoming_ids = {
            c.call_id for c in self.controller.active_calls.values()
            if c.state in ("incoming", "incoming_early_media")
        }
        for cid in list(self._notified_call_ids):
            if cid not in incoming_ids:
                self.notifications.clear_call_notification(cid)
                self._notified_call_ids.discard(cid)
        if not incoming_ids:
            self.notifications.sound.stop_ringing()
        self._update_tray()

    def _on_message_received(self, msg: ChatMessage) -> None:
        if self.notifications:
            # Notify if window is hidden or user isn't actively looking at this exact account+peer chat
            viewing_same = (
                self.window is not None
                and self.window.get_visible()
                and self.window.is_active()
                and self.window.view_stack.get_visible_child_name() == "chat"
                and (self.window.chat_view.current_peer_uri or "").lower() == (msg.peer_uri or "").lower()
                and self.window.chat_view.current_account_id == msg.account_id
            )
            if not viewing_same:
                self.notifications.notify_message(
                    msg.peer_name, msg.peer_uri, msg.body, account_id=msg.account_id
                )
        self._update_tray()

    def _update_tray(self) -> None:
        if not self.tray or not self.controller or not self.storage:
            return
        accounts = self.controller.get_accounts_with_status()
        ok_cnt = sum(1 for a in accounts if a.reg_state == "ok")
        unread = self.storage.total_unread_messages()
        n_calls = len(self.controller.active_calls)

        parts = []
        if self.controller.is_demo:
            parts.append(tr("Демо-режим"))
        elif not accounts:
            parts.append(tr("SIP: нет аккаунтов"))
        else:
            parts.append(tr(f"SIP: {ok_cnt}/{len(accounts)} онлайн"))

        if n_calls > 0:
            parts.append(tr(f"Звонков: {n_calls}"))
        if unread > 0:
            parts.append(tr(f"Сообщений: {unread}"))

        attention = any(c.state == "incoming" for c in self.controller.active_calls.values()) or unread > 0
        self.tray.update_state(" • ".join(parts), attention=attention)


def main(argv: Optional[list[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    force_demo = "--demo" in args
    minimized = "--minimized" in args
    gtk_args = [sys.argv[0]] + [a for a in args if a not in ("--demo", "--minimized")]

    app = ZPhoneApplication(force_demo=force_demo, start_minimized=minimized)
    return app.run(gtk_args)
