from __future__ import annotations

from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from ..engine_bridge import PhoneController
from ..models import Contact


class ContactsView(Gtk.Box):
    """Address book screen with search, favorites, CRUD modal, and quick call/video/chat buttons."""

    def __init__(
        self,
        controller: PhoneController,
        on_start_call: Callable[[str, bool], None],
        on_open_chat: Callable[[str], None],
        on_contacts_changed: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.controller = controller
        self.on_start_call = on_start_call
        self.on_open_chat = on_open_chat
        self.on_contacts_changed = on_contacts_changed

        self.set_margin_top(14)
        self.set_margin_bottom(14)
        self.set_margin_start(16)
        self.set_margin_end(16)
        self.set_hexpand(True)
        self.set_vexpand(True)

        # Toolbar
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        self.search_entry = Gtk.SearchEntry(placeholder_text="Поиск контактов...")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("search-changed", lambda _e: self.refresh())
        bar.append(self.search_entry)

        self.fav_toggle = Gtk.ToggleButton(label="Избранные")
        self.fav_toggle.connect("toggled", lambda _b: self.refresh())
        bar.append(self.fav_toggle)

        add_btn = Gtk.Button(label="Добавить контакт")
        add_btn.add_css_class("suggested-action")
        add_btn.connect("clicked", lambda _b: self.open_contact_editor())
        bar.append(add_btn)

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

        self.refresh()

    def refresh(self) -> None:
        while True:
            row = self.list_box.get_first_child()
            if row is None:
                break
            self.list_box.remove(row)

        contacts = self.controller.storage.list_contacts(
            query=self.search_entry.get_text(),
            favorites_only=self.fav_toggle.get_active(),
        )
        if not contacts:
            self.list_box.append(
                Adw.ActionRow(
                    title="Контакты не найдены",
                    subtitle="Нажмите «Добавить контакт», чтобы сохранить SIP-адрес собеседника",
                )
            )
            return

        for c in contacts:
            self.list_box.append(self._build_row(c))

    def _build_row(self, c: Contact) -> Adw.ActionRow:
        sub_parts = [c.sip_uri]
        if c.phone:
            sub_parts.append(c.phone)
        if c.organization:
            sub_parts.append(c.organization)

        row = Adw.ActionRow(title=c.name, subtitle="  •  ".join(sub_parts))
        av = Adw.Avatar(size=36, text=c.name or "?", show_initials=True)
        row.add_prefix(av)

        fav_btn = Gtk.Button.new_from_icon_name(
            "starred-symbolic" if c.favorite else "non-starred-symbolic"
        )
        fav_btn.add_css_class("flat")
        fav_btn.set_valign(Gtk.Align.CENTER)
        fav_btn.set_tooltip_text("Избранное")
        fav_btn.connect("clicked", self._on_toggle_fav, c)
        row.add_suffix(fav_btn)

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

        msg_btn = Gtk.Button.new_from_icon_name("mail-send-symbolic")
        msg_btn.add_css_class("flat")
        msg_btn.set_valign(Gtk.Align.CENTER)
        msg_btn.set_tooltip_text("Написать SIP-сообщение")
        msg_btn.connect("clicked", lambda _b, u=c.sip_uri: self.on_open_chat(u))
        row.add_suffix(msg_btn)

        edit_btn = Gtk.Button.new_from_icon_name("document-edit-symbolic")
        edit_btn.add_css_class("flat")
        edit_btn.set_valign(Gtk.Align.CENTER)
        edit_btn.set_tooltip_text("Редактировать")
        edit_btn.connect("clicked", lambda _b, contact=c: self.open_contact_editor(contact))
        row.add_suffix(edit_btn)

        del_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
        del_btn.add_css_class("flat")
        del_btn.set_valign(Gtk.Align.CENTER)
        del_btn.set_tooltip_text("Удалить")
        del_btn.connect("clicked", self._on_delete, c.id)
        row.add_suffix(del_btn)

        return row

    def _on_toggle_fav(self, _btn: Gtk.Button, contact: Contact) -> None:
        contact.favorite = not contact.favorite
        self.controller.storage.save_contact(contact)
        self.refresh()
        self.on_contacts_changed()

    def _on_delete(self, _btn: Gtk.Button, contact_id: int) -> None:
        self.controller.storage.delete_contact(contact_id)
        self.refresh()
        self.on_contacts_changed()

    def open_contact_editor(
        self,
        contact: Optional[Contact] = None,
        prefill_name: str = "",
        prefill_uri: str = "",
    ) -> None:
        c = contact or Contact(name=prefill_name, sip_uri=prefill_uri)
        parent = self.get_root()
        win = Adw.Window(
            title="Редактировать контакт" if c.id else "Новый контакт",
            modal=True,
            transient_for=parent,
        )
        win.set_default_size(420, -1)

        root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root_box.append(Adw.HeaderBar())

        group = Adw.PreferencesGroup()
        group.set_margin_top(14)
        group.set_margin_bottom(14)
        group.set_margin_start(16)
        group.set_margin_end(16)

        name_row = Adw.EntryRow(title="Имя", text=c.name)
        uri_row = Adw.EntryRow(title="SIP URI (sip:user@domain)", text=c.sip_uri)
        phone_row = Adw.EntryRow(title="Телефон / внутренний номер", text=c.phone)
        org_row = Adw.EntryRow(title="Организация", text=c.organization)
        notes_row = Adw.EntryRow(title="Заметки", text=c.notes)
        fav_row = Adw.SwitchRow(title="Избранный контакт", active=c.favorite)

        for r in [name_row, uri_row, phone_row, org_row, notes_row, fav_row]:
            group.add(r)

        root_box.append(group)

        btn_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_bar.set_halign(Gtk.Align.END)
        btn_bar.set_margin_bottom(16)
        btn_bar.set_margin_end(16)

        cancel_btn = Gtk.Button(label="Отмена")
        cancel_btn.connect("clicked", lambda _b: win.close())
        btn_bar.append(cancel_btn)

        save_btn = Gtk.Button(label="Сохранить")
        save_btn.add_css_class("suggested-action")

        def _save(_b):
            name = name_row.get_text().strip()
            uri = uri_row.get_text().strip()
            if not name or not uri:
                return
            c.name = name
            c.sip_uri = uri
            c.phone = phone_row.get_text().strip()
            c.organization = org_row.get_text().strip()
            c.notes = notes_row.get_text().strip()
            c.favorite = fav_row.get_active()
            self.controller.storage.save_contact(c)
            self.refresh()
            self.on_contacts_changed()
            win.close()

        save_btn.connect("clicked", _save)
        btn_bar.append(save_btn)
        root_box.append(btn_bar)

        win.set_content(root_box)
        from ..i18n import translate_gtk_tree
        translate_gtk_tree(win)
        win.present()
