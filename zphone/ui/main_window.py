from __future__ import annotations

from typing import Callable, List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GObject, Gtk, Pango

from ..engine_bridge import DemoEngine, PhoneController
from ..i18n import tr, translate_gtk_tree
from ..models import ActiveCall, SipAccount
from .call_view import CallView
from .chat_view import ChatView
from .contacts_view import ContactsView
from .dialer_view import DialerView
from .history_view import HistoryView
from .settings_dialog import SettingsDialog


class MainWindow(Adw.ApplicationWindow):
    """Main ZPhone window with Libadwaita navigation, multi-account status bar, and incoming call banner."""

    def __init__(
        self,
        app: Adw.Application,
        controller: PhoneController,
        on_settings_applied: Callable[[], None],
        on_quit_requested: Callable[[], None],
        is_tray_available: Optional[Callable[[], bool]] = None,
    ) -> None:
        super().__init__(application=app, title="ZPhone")
        self.controller = controller
        self.on_settings_applied = on_settings_applied
        self.on_quit_requested = on_quit_requested
        self.is_tray_available = is_tray_available
        self._accounts_cache: List[SipAccount] = []
        self._updating_acc_combo = False
        self._incoming_call_id: Optional[int] = None

        self.set_default_size(460, 680)
        self.set_size_request(380, 540)

        self.toast_overlay = Adw.ToastOverlay()
        toolbar_view = Adw.ToolbarView()

        # Header Bar
        header = Adw.HeaderBar()

        # Left: Account switcher + live status dot
        acc_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.status_dot = Gtk.Box()
        self.status_dot.add_css_class("status-dot")
        self.status_dot.add_css_class("status-none")
        self.status_dot.set_valign(Gtk.Align.CENTER)
        acc_box.append(self.status_dot)

        self.account_dropdown = Gtk.DropDown.new_from_strings(["Нет SIP-аккаунта"])
        self.account_dropdown.set_tooltip_text("Активный SIP-аккаунт")
        self.account_dropdown.connect("notify::selected", self._on_account_selected)
        acc_box.append(self.account_dropdown)
        header.pack_start(acc_box)

        # Center: Responsive ViewSwitcher (collapses cleanly to bottom bar when window is compact)
        self.view_stack = Adw.ViewStack()
        self.switcher_title = Adw.ViewSwitcherTitle()
        self.switcher_title.set_stack(self.view_stack)
        self.switcher_title.set_title("ZPhone")
        header.set_title_widget(self.switcher_title)

        # Right: Demo incoming test button (only in demo mode) + Settings + Menu
        if self.controller.is_demo:
            demo_in_btn = Gtk.Button.new_from_icon_name("call-incoming-symbolic")
            demo_in_btn.set_tooltip_text("Тест входящего видеозвонка (демо)")
            demo_in_btn.connect("clicked", self._on_demo_incoming)
            header.pack_end(demo_in_btn)

        menu_model = Gio.Menu()
        menu_model.append(tr("Настройки и SIP-аккаунты"), "app.open-settings")
        menu_model.append(tr("Переподключить SIP"), "app.refresh-sip")
        menu_model.append(tr("О программе"), "app.open-about")
        menu_model.append(tr("Выход (полностью)"), "app.quit")

        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu_model)
        menu_btn.set_tooltip_text("Меню")
        header.pack_end(menu_btn)

        settings_btn = Gtk.Button.new_from_icon_name("emblem-system-symbolic")
        settings_btn.set_tooltip_text("Настройки и SIP-аккаунты")
        settings_btn.connect("clicked", lambda _b: self.open_settings())
        header.pack_end(settings_btn)

        toolbar_view.add_top_bar(header)

        # Demo / build hint banner
        self.demo_banner = Adw.Banner()
        if self.controller.is_demo:
            self.demo_banner.set_title(
                self.controller.engine_error
                or "Демо-режим активен — звонки и SIP MESSAGE эмулируются локально"
            )
            self.demo_banner.set_button_label("Скрыть")
            self.demo_banner.set_revealed(True)
            self.demo_banner.connect("button-clicked", lambda b: b.set_revealed(False))
            toolbar_view.add_top_bar(self.demo_banner)

        # Incoming call banner (2-row layout so buttons never clip in compact 380-460px window)
        self.incoming_revealer = Gtk.Revealer()
        self.incoming_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
        in_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        in_bar.add_css_class("incoming-banner")

        in_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        in_icon = Gtk.Image.new_from_icon_name("call-incoming-symbolic")
        in_top.append(in_icon)

        in_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        in_txt.set_hexpand(True)
        self.incoming_title = Gtk.Label(label="Входящий звонок", xalign=0)
        self.incoming_title.add_css_class("heading")
        self.incoming_title.set_ellipsize(Pango.EllipsizeMode.END)
        self.incoming_sub = Gtk.Label(label="", xalign=0)
        self.incoming_sub.add_css_class("caption")
        self.incoming_sub.set_ellipsize(Pango.EllipsizeMode.END)
        in_txt.append(self.incoming_title)
        in_txt.append(self.incoming_sub)
        in_top.append(in_txt)
        in_bar.append(in_top)

        in_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        in_btns.set_homogeneous(True)

        acc_audio_btn = Gtk.Button(label="Ответить")
        acc_audio_btn.add_css_class("call-green-btn")
        acc_audio_btn.connect("clicked", lambda _b: self._accept_incoming(False))
        in_btns.append(acc_audio_btn)

        self.acc_video_btn = Gtk.Button(label="С видео")
        self.acc_video_btn.add_css_class("suggested-action")
        self.acc_video_btn.connect("clicked", lambda _b: self._accept_incoming(True))
        in_btns.append(self.acc_video_btn)

        dec_btn = Gtk.Button(label="Отклонить")
        dec_btn.add_css_class("destructive-action")
        dec_btn.connect("clicked", lambda _b: self._decline_incoming())
        in_btns.append(dec_btn)

        in_bar.append(in_btns)
        self.incoming_revealer.set_child(in_bar)
        toolbar_view.add_top_bar(self.incoming_revealer)

        # Create views
        self.dialer_view = DialerView(
            self.controller,
            on_start_call=self.start_call,
            on_open_chat=self.open_chat,
        )
        self.call_view = CallView(
            self.controller,
            on_toast=self.show_toast,
        )
        self.chat_view = ChatView(
            self.controller,
            on_start_call=self.start_call,
            on_unread_changed=self.update_badges,
        )
        self.history_view = HistoryView(
            self.controller,
            on_start_call=self.start_call,
            on_open_chat=self.open_chat,
            on_add_contact=self._add_contact_from_history,
        )
        self.contacts_view = ContactsView(
            self.controller,
            on_start_call=self.start_call,
            on_open_chat=self.open_chat,
            on_contacts_changed=self._on_contacts_changed,
        )

        # Register pages in ViewStack
        self.dialer_page = self.view_stack.add_titled_with_icon(
            self.dialer_view, "dialer", "Набор", "input-dialpad-symbolic"
        )
        self.call_page = self.view_stack.add_titled_with_icon(
            self.call_view, "call", "Звонок", "call-start-symbolic"
        )
        self.chat_page = self.view_stack.add_titled_with_icon(
            self.chat_view, "chat", "Чаты", "mail-unread-symbolic"
        )
        self.history_page = self.view_stack.add_titled_with_icon(
            self.history_view, "history", "История", "document-open-recent-symbolic"
        )
        self.contacts_page = self.view_stack.add_titled_with_icon(
            self.contacts_view, "contacts", "Контакты", "avatar-default-symbolic"
        )

        toolbar_view.set_content(self.view_stack)

        # Bottom ViewSwitcherBar shown automatically in compact window width
        self.switcher_bar = Adw.ViewSwitcherBar()
        self.switcher_bar.set_stack(self.view_stack)
        self.switcher_title.bind_property(
            "title-visible",
            self.switcher_bar,
            "reveal",
            GObject.BindingFlags.SYNC_CREATE,
        )
        toolbar_view.add_bottom_bar(self.switcher_bar)

        self.toast_overlay.set_child(toolbar_view)
        self.set_content(self.toast_overlay)

        # Subscriptions
        self.controller.subscribe("accounts_changed", self.refresh_account_header)
        self.controller.subscribe("calls_changed", self._on_calls_changed)
        self.controller.subscribe("messages_changed", lambda _peer, _account: self.update_badges())

        self.connect("close-request", self._on_close_request)

        self.refresh_account_header()
        self.update_badges()
        translate_gtk_tree(self)

    def show_toast(self, message: str) -> None:
        self.toast_overlay.add_toast(Adw.Toast.new(tr(message)))

    def start_call(self, target_uri: str, with_video: bool, account_id: Optional[int] = None) -> None:
        if self._incoming_call_id is not None:
            self._accept_incoming(with_video)
            return
        cid = self.controller.make_call(target_uri, with_video=with_video, account_id=account_id)
        if cid > 0:
            self.view_stack.set_visible_child_name("call")
        else:
            self.show_toast("Не удалось инициировать звонок — проверьте SIP-аккаунт и адрес")

    def open_chat(self, peer_uri: str, account_id: Optional[int] = None) -> None:
        self.view_stack.set_visible_child_name("chat")
        self.chat_view.open_peer(peer_uri, account_id=account_id)

    def open_settings(self, initial_page: Optional[str] = None) -> None:
        dlg = SettingsDialog(
            self,
            self.controller,
            on_settings_updated=self._on_settings_closed,
            initial_page=initial_page,
        )
        dlg.present()

    def _on_settings_closed(self) -> None:
        self.refresh_account_header()
        self.on_settings_applied()

    def _add_contact_from_history(self, name: str, uri: str) -> None:
        self.view_stack.set_visible_child_name("contacts")
        self.contacts_view.open_contact_editor(prefill_name=name, prefill_uri=uri)

    def _on_contacts_changed(self) -> None:
        self.dialer_view.refresh_quick_dial()
        self.history_view.refresh()
        self.chat_view.refresh_conversations()

    def _on_demo_incoming(self, _btn: Gtk.Button) -> None:
        if isinstance(self.controller.engine, DemoEngine):
            self.controller.engine.simulate_incoming_call(with_video=True)

    def refresh_account_header(self) -> None:
        self._updating_acc_combo = True
        try:
            self._accounts_cache = self.controller.get_accounts_with_status()
            if not self._accounts_cache:
                self.account_dropdown.set_model(Gtk.StringList.new([tr("Нет SIP-аккаунта")]))
                self.account_dropdown.set_selected(0)
                self._set_status_dot("none")
                return

            labels = [a.display_name or a.aor for a in self._accounts_cache]
            self.account_dropdown.set_model(Gtk.StringList.new(labels))
            def_idx = next((i for i, a in enumerate(self._accounts_cache) if a.is_default), 0)
            self.account_dropdown.set_selected(def_idx)
            self._set_status_dot(self._accounts_cache[def_idx].reg_state)
        finally:
            self._updating_acc_combo = False

    def _set_status_dot(self, state: str) -> None:
        for cls in ("status-ok", "status-progress", "status-failed", "status-none"):
            self.status_dot.remove_css_class(cls)
        cls = f"status-{state}" if state in ("ok", "progress", "failed") else "status-none"
        self.status_dot.add_css_class(cls)

    def _on_account_selected(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._updating_acc_combo or not self._accounts_cache:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(self._accounts_cache):
            acc = self._accounts_cache[idx]
            self.controller.set_default_account(acc.id)

    def _on_calls_changed(self) -> None:
        incoming: Optional[ActiveCall] = None
        for c in self.controller.active_calls.values():
            if c.state in ("incoming", "incoming_early_media"):
                incoming = c
                break

        if incoming is not None:
            self._incoming_call_id = incoming.call_id
            kind = tr("Входящий видеозвонок" if incoming.remote_video else "Входящий аудиозвонок")
            self.incoming_title.set_label(f"{kind}: {incoming.remote_name}")
            self.incoming_sub.set_label(incoming.remote_uri)
            self.incoming_revealer.set_reveal_child(True)
        else:
            self._incoming_call_id = None
            self.incoming_revealer.set_reveal_child(False)

        self.update_badges()

    def _accept_incoming(self, with_video: bool) -> None:
        if self._incoming_call_id is not None:
            cid = self._incoming_call_id
            ok = self.controller.accept_call(cid, with_video=with_video)
            if ok:
                self.view_stack.set_visible_child_name("call")
            else:
                self.show_toast("Не удалось ответить на входящий звонок")

    def _decline_incoming(self) -> None:
        if self._incoming_call_id is not None:
            self.controller.decline_call(self._incoming_call_id)

    def update_badges(self) -> None:
        n_calls = len(self.controller.active_calls)
        self.call_page.set_badge_number(n_calls)
        self.call_page.set_needs_attention(n_calls > 0)

        unread = self.controller.storage.total_unread_messages()
        self.chat_page.set_badge_number(unread)
        self.chat_page.set_needs_attention(unread > 0)

    def _on_close_request(self, _win) -> bool:
        minimize = self.controller.storage.get_setting("minimize_to_tray", "1") == "1"
        tray_ok = self.is_tray_available() if self.is_tray_available is not None else True
        if minimize and tray_ok:
            self.set_visible(False)
            return True  # Keep running in system tray
        self.on_quit_requested()
        return False
