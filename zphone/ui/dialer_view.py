from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from ..engine_bridge import PhoneController
from ..models import Contact


DIALPAD_ROWS = [
    [("1", ""), ("2", "ABC"), ("3", "DEF")],
    [("4", "GHI"), ("5", "JKL"), ("6", "MNO")],
    [("7", "PQRS"), ("8", "TUV"), ("9", "WXYZ")],
    [("*", ""), ("0", "+"), ("#", "")],
]


class DialerView(Gtk.Box):
    """Sleek modern dialer with circular keypad, circular call dock, and collapsible Quick Dial panel."""

    def __init__(
        self,
        controller: PhoneController,
        on_start_call: Callable[[str, bool], None],
        on_open_chat: Callable[[str], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.controller = controller
        self.on_start_call = on_start_call
        self.on_open_chat = on_open_chat

        self.set_hexpand(True)
        self.set_vexpand(True)

        # Left / main column: centered sleek dialpad card
        main_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        main_col.set_hexpand(True)
        main_col.set_vexpand(True)

        # Top bar inside dialer with Quick Dial toggle pill
        top_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top_strip.set_margin_top(10)
        top_strip.set_margin_start(14)
        top_strip.set_margin_end(14)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        top_strip.append(spacer)

        self.quick_toggle_btn = Gtk.ToggleButton()
        self.quick_toggle_btn.add_css_class("flat")
        self.quick_toggle_btn.add_css_class("quick-toggle-btn")
        self.quick_toggle_btn.set_tooltip_text("Показать или скрыть панель быстрого набора")
        qt_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        qt_box.append(Gtk.Image.new_from_icon_name("starred-symbolic"))
        qt_box.append(Gtk.Label(label="Быстрый набор"))
        self.quick_chevron = Gtk.Image.new_from_icon_name("pan-start-symbolic")
        qt_box.append(self.quick_chevron)
        self.quick_toggle_btn.set_child(qt_box)
        self.quick_toggle_btn.connect("toggled", self._on_quick_toggled)
        top_strip.append(self.quick_toggle_btn)

        main_col.append(top_strip)

        # Centered dialer card
        scroll_dial = Gtk.ScrolledWindow()
        scroll_dial.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll_dial.set_vexpand(True)

        left_clamp = Adw.Clamp(maximum_size=340)
        left_clamp.set_valign(Gtk.Align.CENTER)
        left_clamp.set_margin_top(8)
        left_clamp.set_margin_bottom(18)
        left_clamp.set_margin_start(14)
        left_clamp.set_margin_end(14)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        card.add_css_class("dialer-card")

        # Styled target entry pill
        entry_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        entry_box.add_css_class("dial-entry-box")

        self.uri_entry = Gtk.Entry()
        self.uri_entry.set_placeholder_text("Номер или sip:user@domain")
        self.uri_entry.set_alignment(0.5)
        self.uri_entry.set_hexpand(True)
        self.uri_entry.add_css_class("dial-entry")
        self.uri_entry.connect("activate", lambda _e: self._trigger_call(False))
        entry_box.append(self.uri_entry)

        clear_btn = Gtk.Button.new_from_icon_name("edit-clear-symbolic")
        clear_btn.set_tooltip_text("Стереть символ")
        clear_btn.add_css_class("flat")
        clear_btn.add_css_class("circular")
        clear_btn.set_valign(Gtk.Align.CENTER)
        clear_btn.connect("clicked", self._on_backspace)
        entry_box.append(clear_btn)
        card.append(entry_box)

        # Circular 4x3 keypad
        grid = Gtk.Grid(row_spacing=12, column_spacing=16)
        grid.set_halign(Gtk.Align.CENTER)
        for r_idx, row in enumerate(DIALPAD_ROWS):
            for c_idx, (digit, letters) in enumerate(row):
                btn = Gtk.Button()
                btn.add_css_class("dialpad-key")
                inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
                inner.set_valign(Gtk.Align.CENTER)
                inner.set_halign(Gtk.Align.CENTER)
                d_lbl = Gtk.Label(label=digit)
                d_lbl.add_css_class("dialpad-digit")
                inner.append(d_lbl)
                if letters:
                    l_lbl = Gtk.Label(label=letters)
                    l_lbl.add_css_class("dialpad-letters")
                    inner.append(l_lbl)
                btn.set_child(inner)
                btn.connect("clicked", self._on_key_pressed, digit)
                grid.attach(btn, c_idx, r_idx, 1, 1)
        card.append(grid)

        # Circular call dock: Message | Hero Audio Call | Video Call
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        actions.set_halign(Gtk.Align.CENTER)
        actions.set_margin_top(4)

        msg_btn = Gtk.Button.new_from_icon_name("mail-send-symbolic")
        msg_btn.set_tooltip_text("Написать SIP-сообщение")
        msg_btn.add_css_class("call-secondary-btn")
        msg_btn.set_valign(Gtk.Align.CENTER)
        msg_btn.connect("clicked", self._on_chat_clicked)
        actions.append(msg_btn)

        audio_btn = Gtk.Button()
        audio_btn.add_css_class("call-hero-btn")
        audio_btn.set_tooltip_text("Аудиозвонок")
        audio_icon = Gtk.Image.new_from_icon_name("call-start-symbolic")
        audio_icon.set_pixel_size(26)
        audio_btn.set_child(audio_icon)
        audio_btn.connect("clicked", lambda _b: self._trigger_call(False))
        actions.append(audio_btn)

        video_btn = Gtk.Button()
        video_btn.add_css_class("call-video-btn")
        video_btn.set_tooltip_text("Видеозвонок")
        video_btn.set_valign(Gtk.Align.CENTER)
        vid_icon = Gtk.Image.new_from_icon_name("camera-video-symbolic")
        vid_icon.set_pixel_size(20)
        video_btn.set_child(vid_icon)
        video_btn.connect("clicked", lambda _b: self._trigger_call(True))
        actions.append(video_btn)

        card.append(actions)

        left_clamp.set_child(card)
        scroll_dial.set_child(left_clamp)
        main_col.append(scroll_dial)
        self.append(main_col)

        # Collapsible right drawer: Quick Dial / Favorites (hidden by default for compact window)
        self.quick_revealer = Gtk.Revealer()
        self.quick_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_LEFT)
        self.quick_revealer.set_transition_duration(200)
        self.quick_revealer.set_reveal_child(False)

        drawer_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        drawer_wrap.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right_box.set_size_request(270, -1)
        right_box.set_margin_top(14)
        right_box.set_margin_bottom(14)
        right_box.set_margin_start(14)
        right_box.set_margin_end(14)

        hdr = Gtk.Label(label="Быстрый набор", xalign=0)
        hdr.add_css_class("title-4")
        right_box.append(hdr)

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.quick_list = Gtk.ListBox()
        self.quick_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.quick_list.add_css_class("boxed-list")
        scroll.set_child(self.quick_list)
        right_box.append(scroll)

        drawer_wrap.append(right_box)
        self.quick_revealer.set_child(drawer_wrap)
        self.append(self.quick_revealer)

        self.refresh_quick_dial()

    def _on_quick_toggled(self, btn: Gtk.ToggleButton) -> None:
        opened = btn.get_active()
        self.quick_revealer.set_reveal_child(opened)
        self.quick_chevron.set_from_icon_name(
            "pan-end-symbolic" if opened else "pan-start-symbolic"
        )

    def set_target(self, uri: str) -> None:
        self.uri_entry.set_text(uri)
        self.uri_entry.grab_focus()
        self.uri_entry.set_position(-1)

    def _on_key_pressed(self, _btn: Gtk.Button, digit: str) -> None:
        cur = self.uri_entry.get_text()
        self.uri_entry.set_text(cur + digit)
        self.uri_entry.set_position(-1)

    def _on_backspace(self, _btn: Gtk.Button) -> None:
        cur = self.uri_entry.get_text()
        if cur:
            self.uri_entry.set_text(cur[:-1])

    def _trigger_call(self, with_video: bool) -> None:
        target = self.uri_entry.get_text().strip()
        if not target:
            return
        self.on_start_call(target, with_video)

    def _on_chat_clicked(self, _btn: Gtk.Button) -> None:
        target = self.uri_entry.get_text().strip()
        if target:
            self.on_open_chat(target)

    def refresh_quick_dial(self) -> None:
        while True:
            row = self.quick_list.get_first_child()
            if row is None:
                break
            self.quick_list.remove(row)

        favorites = self.controller.storage.list_contacts(favorites_only=True)
        contacts = favorites if favorites else self.controller.storage.list_contacts()[:8]

        if not contacts:
            empty = Adw.ActionRow(
                title="Нет контактов",
                subtitle="Добавьте контакты на вкладке «Контакты»",
            )
            self.quick_list.append(empty)
            return

        for c in contacts:
            self.quick_list.append(self._build_contact_row(c))

    def _build_contact_row(self, c: Contact) -> Adw.ActionRow:
        row = Adw.ActionRow(title=c.name, subtitle=c.sip_uri)
        row.add_prefix(Adw.Avatar(size=32, text=c.name or "?", show_initials=True))

        call_btn = Gtk.Button.new_from_icon_name("call-start-symbolic")
        call_btn.add_css_class("flat")
        call_btn.set_valign(Gtk.Align.CENTER)
        call_btn.set_tooltip_text("Аудиозвонок")
        call_btn.connect("clicked", lambda _b, u=c.sip_uri: self.on_start_call(u, False))
        row.add_suffix(call_btn)

        vid_btn = Gtk.Button.new_from_icon_name("camera-video-symbolic")
        vid_btn.add_css_class("flat")
        vid_btn.set_valign(Gtk.Align.CENTER)
        vid_btn.set_tooltip_text("Видеозвонок")
        vid_btn.connect("clicked", lambda _b, u=c.sip_uri: self.on_start_call(u, True))
        row.add_suffix(vid_btn)

        return row
