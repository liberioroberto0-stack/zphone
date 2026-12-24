from __future__ import annotations

import datetime
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from ..engine_bridge import PhoneController
from ..models import CallRecord, format_duration


FILTERS = [
    ("all", "Все"),
    ("missed", "Пропущенные"),
    ("incoming", "Входящие"),
    ("outgoing", "Исходящие"),
    ("video", "Видео"),
]


class HistoryView(Gtk.Box):
    """Call history screen with filtering, ZRTP indicators, recordings indicator, and quick callback actions."""

    def __init__(
        self,
        controller: PhoneController,
        on_start_call: Callable[[str, bool], None],
        on_open_chat: Callable[[str], None],
        on_add_contact: Callable[[str, str], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.controller = controller
        self.on_start_call = on_start_call
        self.on_open_chat = on_open_chat
        self.on_add_contact = on_add_contact
        self.current_filter = "all"

        self.set_margin_top(14)
        self.set_margin_bottom(14)
        self.set_margin_start(16)
        self.set_margin_end(16)
        self.set_hexpand(True)
        self.set_vexpand(True)

        # Toolbar: filters on row 1, search + clear on row 2 (fits cleanly inside 380-460px)
        bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        filter_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        filter_box.add_css_class("linked")
        filter_box.set_halign(Gtk.Align.CENTER)
        first_btn = None
        for fid, label in FILTERS:
            btn = Gtk.ToggleButton(label=label)
            if first_btn is None:
                first_btn = btn
                btn.set_active(True)
            else:
                btn.set_group(first_btn)
            btn.connect("toggled", self._on_filter_toggled, fid)
            filter_box.append(btn)
        bar.append(filter_box)

        search_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.search_entry = Gtk.SearchEntry(placeholder_text="Поиск по имени или SIP URI...")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("search-changed", lambda _e: self.refresh())
        search_row.append(self.search_entry)

        clear_btn = Gtk.Button(label="Очистить")
        clear_btn.add_css_class("destructive-action")
        clear_btn.connect("clicked", self._on_clear_all)
        search_row.append(clear_btn)
        bar.append(search_row)

        self.append(bar)

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp(maximum_size=860)
        self.list_box = Gtk.ListBox()
        self.list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.list_box.add_css_class("boxed-list")
        clamp.set_child(self.list_box)
        scroll.set_child(clamp)
        self.append(scroll)

        self.controller.subscribe("history_changed", self.refresh)
        self.refresh()

    def _on_filter_toggled(self, btn: Gtk.ToggleButton, fid: str) -> None:
        if btn.get_active():
            self.current_filter = fid
            self.refresh()

    def _on_clear_all(self, _btn: Gtk.Button) -> None:
        self.controller.storage.clear_call_history()
        self.refresh()

    def refresh(self) -> None:
        while True:
            row = self.list_box.get_first_child()
            if row is None:
                break
            self.list_box.remove(row)

        records = self.controller.storage.list_call_history(
            filter_mode=self.current_filter,
            query=self.search_entry.get_text(),
        )
        if not records:
            self.list_box.append(
                Adw.ActionRow(
                    title="История звонков пуста",
                    subtitle="Совершённые и принятые звонки появятся здесь автоматически",
                )
            )
            return

        for rec in records:
            self.list_box.append(self._build_row(rec))

    def _build_row(self, rec: CallRecord) -> Adw.ActionRow:
        ts = datetime.datetime.fromtimestamp(rec.started_at).strftime("%d.%m.%Y %H:%M")
        parts = [rec.remote_uri, ts]
        if rec.status == "answered":
            parts.append(format_duration(rec.duration_sec))
        elif rec.status == "missed":
            parts.append("Пропущен")
        elif rec.status == "declined":
            parts.append("Отклонён")
        else:
            parts.append("Ошибка")

        if rec.has_video:
            parts.append("Видео")
        if rec.encryption and rec.encryption != "None":
            parts.append(
                f"{rec.encryption} ✓" if rec.zrtp_verified else rec.encryption
            )
        if rec.recording_path:
            parts.append("● Запись")

        row = Adw.ActionRow(title=rec.remote_name or rec.remote_uri, subtitle="  •  ".join(parts))

        if rec.status == "missed":
            icon_name = "call-missed-symbolic"
            row.add_css_class("missed-text")
        elif rec.direction == "incoming":
            icon_name = "call-incoming-symbolic"
        else:
            icon_name = "call-outgoing-symbolic"
        row.add_prefix(Gtk.Image.new_from_icon_name(icon_name))

        if rec.zrtp_verified:
            shield = Gtk.Image.new_from_icon_name("security-high-symbolic")
            shield.set_tooltip_text("ZRTP SAS подтверждён")
            row.add_suffix(shield)

        call_btn = Gtk.Button.new_from_icon_name("call-start-symbolic")
        call_btn.add_css_class("flat")
        call_btn.set_valign(Gtk.Align.CENTER)
        call_btn.set_tooltip_text("Перезвонить")
        call_btn.connect("clicked", lambda _b, u=rec.remote_uri: self.on_start_call(u, False))
        row.add_suffix(call_btn)

        vid_btn = Gtk.Button.new_from_icon_name("camera-video-symbolic")
        vid_btn.add_css_class("flat")
        vid_btn.set_valign(Gtk.Align.CENTER)
        vid_btn.set_tooltip_text("Видеозвонок")
        vid_btn.connect("clicked", lambda _b, u=rec.remote_uri: self.on_start_call(u, True))
        row.add_suffix(vid_btn)

        msg_btn = Gtk.Button.new_from_icon_name("mail-send-symbolic")
        msg_btn.add_css_class("flat")
        msg_btn.set_valign(Gtk.Align.CENTER)
        msg_btn.set_tooltip_text("Написать SIP-сообщение")
        msg_btn.connect("clicked", lambda _b, u=rec.remote_uri: self.on_open_chat(u))
        row.add_suffix(msg_btn)

        add_btn = Gtk.Button.new_from_icon_name("contact-new-symbolic")
        add_btn.add_css_class("flat")
        add_btn.set_valign(Gtk.Align.CENTER)
        add_btn.set_tooltip_text("Добавить в контакты")
        add_btn.connect(
            "clicked", lambda _b, n=rec.remote_name, u=rec.remote_uri: self.on_add_contact(n, u)
        )
        row.add_suffix(add_btn)

        del_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
        del_btn.add_css_class("flat")
        del_btn.set_valign(Gtk.Align.CENTER)
        del_btn.set_tooltip_text("Удалить запись")
        del_btn.connect("clicked", self._on_delete_one, rec.id)
        row.add_suffix(del_btn)

        return row

    def _on_delete_one(self, _btn: Gtk.Button, record_id: int) -> None:
        self.controller.storage.delete_call_record(record_id)
        self.refresh()
