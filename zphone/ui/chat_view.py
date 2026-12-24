from __future__ import annotations

import datetime
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from ..engine_bridge import PhoneController
from ..models import ChatMessage, ConversationSummary, normalize_sip_uri


STATUS_ICONS = {
    "in_progress": "…",
    "delivered": "✓",
    "delivered_to_user": "✓✓",
    "displayed": "✓✓",
    "not_delivered": "✕",
}


class ChatView(Gtk.Box):
    """SIP MESSAGE chat view with conversation list, unread badges, and message thread."""

    def __init__(
        self,
        controller: PhoneController,
        on_start_call: Callable[[str, bool, int], None],
        on_unread_changed: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.controller = controller
        self.on_start_call = on_start_call
        self.on_unread_changed = on_unread_changed
        self.current_peer_uri: Optional[str] = None
        self.current_account_id = 0
        self.current_target = ""
        self.set_hexpand(True)
        self.set_vexpand(True)

        # Left panel: conversations list
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_size_request(280, -1)
        left.set_margin_top(12)
        left.set_margin_bottom(12)
        left.set_margin_start(12)
        left.set_margin_end(12)

        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.search_entry = Gtk.SearchEntry(placeholder_text="Поиск чатов...")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("search-changed", lambda _e: self.refresh_conversations())
        top_bar.append(self.search_entry)

        new_btn = Gtk.Button.new_from_icon_name("list-add-symbolic")
        new_btn.set_tooltip_text("Новый SIP-чат")
        new_btn.add_css_class("suggested-action")
        new_btn.connect("clicked", self._on_new_chat_clicked)
        top_bar.append(new_btn)
        left.append(top_bar)

        conv_scroll = Gtk.ScrolledWindow()
        conv_scroll.set_vexpand(True)
        conv_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.conv_list = Gtk.ListBox()
        self.conv_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.conv_list.add_css_class("navigation-sidebar")
        self.conv_list.connect("row-selected", self._on_conv_selected)
        conv_scroll.set_child(self.conv_list)
        left.append(conv_scroll)

        self.append(left)
        self.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

        # Right panel: thread + composer
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right.set_hexpand(True)
        right.set_vexpand(True)

        self.empty_thread = Adw.StatusPage(
            icon_name="mail-unread-symbolic",
            title="SIP Сообщения",
            description="Выберите диалог слева или нажмите «+» для отправки SIP MESSAGE.",
        )
        self.empty_thread.set_vexpand(True)
        right.append(self.empty_thread)

        self.thread_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.thread_box.set_hexpand(True)
        self.thread_box.set_vexpand(True)
        self.thread_box.set_visible(False)

        # Thread header
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hdr.set_margin_top(10)
        hdr.set_margin_bottom(10)
        hdr.set_margin_start(16)
        hdr.set_margin_end(16)

        self.peer_avatar = Adw.Avatar(size=36, text="?", show_initials=True)
        hdr.append(self.peer_avatar)

        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_col.set_hexpand(True)
        self.peer_title = Gtk.Label(label="", xalign=0)
        self.peer_title.add_css_class("heading")
        self.peer_subtitle = Gtk.Label(label="", xalign=0)
        self.peer_subtitle.add_css_class("dim-label")
        self.peer_subtitle.add_css_class("caption")
        title_col.append(self.peer_title)
        title_col.append(self.peer_subtitle)
        hdr.append(title_col)

        call_btn = Gtk.Button.new_from_icon_name("call-start-symbolic")
        call_btn.add_css_class("flat")
        call_btn.set_tooltip_text("Аудиозвонок")
        call_btn.connect("clicked", lambda _b: self._call_current(False))
        hdr.append(call_btn)

        vid_btn = Gtk.Button.new_from_icon_name("camera-video-symbolic")
        vid_btn.add_css_class("flat")
        vid_btn.set_tooltip_text("Видеозвонок")
        vid_btn.connect("clicked", lambda _b: self._call_current(True))
        hdr.append(vid_btn)

        del_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
        del_btn.add_css_class("flat")
        del_btn.set_tooltip_text("Удалить переписку")
        del_btn.connect("clicked", self._on_delete_thread)
        hdr.append(del_btn)

        self.thread_box.append(hdr)
        self.thread_box.append(Gtk.Separator())

        # Messages scroll area
        self.msg_scroll = Gtk.ScrolledWindow()
        self.msg_scroll.set_vexpand(True)
        self.msg_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self.msg_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.msg_container.set_margin_top(14)
        self.msg_container.set_margin_bottom(14)
        self.msg_container.set_margin_start(16)
        self.msg_container.set_margin_end(16)
        self.msg_scroll.set_child(self.msg_container)
        self.thread_box.append(self.msg_scroll)

        self.thread_box.append(Gtk.Separator())

        # Composer row
        composer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        composer.set_margin_top(10)
        composer.set_margin_bottom(10)
        composer.set_margin_start(14)
        composer.set_margin_end(14)

        self.msg_entry = Gtk.Entry(placeholder_text="Введите SIP MESSAGE...")
        self.msg_entry.set_hexpand(True)
        self.msg_entry.connect("activate", lambda _e: self._send_current())
        composer.append(self.msg_entry)

        send_btn = Gtk.Button.new_from_icon_name("mail-send-symbolic")
        send_btn.add_css_class("suggested-action")
        send_btn.set_tooltip_text("Отправить")
        send_btn.connect("clicked", lambda _b: self._send_current())
        composer.append(send_btn)

        self.thread_box.append(composer)
        right.append(self.thread_box)
        self.append(right)

        self.controller.subscribe("messages_changed", self._on_messages_changed)
        self.refresh_conversations()

    def open_peer(self, peer_uri: str) -> None:
        target, account_id = self.controller.conversation_target(peer_uri)
        norm = normalize_sip_uri(target)
        if not norm:
            return
        self.current_peer_uri = norm
        self.current_account_id = account_id
        self.current_target = target
        self.controller.storage.mark_conversation_read(norm, account_id=account_id)
        self.on_unread_changed()
        self.refresh_conversations()
        self.refresh_thread()
        self.msg_entry.grab_focus()

    def _on_messages_changed(self, peer_uri: str, account_id: int) -> None:
        root = self.get_root()
        is_viewing = (
            self.get_mapped()
            and root is not None
            and root.get_visible()
            and root.is_active()
        )
        if (is_viewing and self.current_peer_uri and account_id == self.current_account_id
                and peer_uri.lower() == self.current_peer_uri.lower()):
            self.controller.storage.mark_conversation_read(self.current_peer_uri, account_id=account_id)
        self.on_unread_changed()
        self.refresh_conversations()
        if self.current_peer_uri:
            self.refresh_thread()

    def refresh_conversations(self) -> None:
        while True:
            row = self.conv_list.get_first_child()
            if row is None:
                break
            self.conv_list.remove(row)

        convs = self.controller.storage.list_conversations(self.search_entry.get_text())
        selected_row = None
        for conv in convs:
            row = self._build_conv_row(conv)
            self.conv_list.append(row)
            if (self.current_peer_uri and conv.account_id == self.current_account_id
                    and conv.peer_uri.lower() == self.current_peer_uri.lower()):
                selected_row = row

        if selected_row is not None:
            self.conv_list.select_row(selected_row)

    def _build_conv_row(self, conv: ConversationSummary) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.peer_uri = conv.peer_uri  # type: ignore[attr-defined]
        row.account_id = conv.account_id  # type: ignore[attr-defined]

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)

        av = Adw.Avatar(size=36, text=conv.peer_name or "?", show_initials=True)
        box.append(av)

        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        mid.set_hexpand(True)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        account = self.controller.storage.get_account(conv.account_id)
        name = f"{conv.peer_name} · {account.aor}" if account else conv.peer_name
        name_lbl = Gtk.Label(label=name, xalign=0)
        name_lbl.add_css_class("heading")
        name_lbl.set_ellipsize(3)
        name_lbl.set_hexpand(True)
        top.append(name_lbl)

        ts_str = datetime.datetime.fromtimestamp(conv.last_timestamp).strftime("%H:%M")
        ts_lbl = Gtk.Label(label=ts_str)
        ts_lbl.add_css_class("caption")
        ts_lbl.add_css_class("dim-label")
        top.append(ts_lbl)
        mid.append(top)

        bot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        snippet = conv.last_body.replace("\n", " ")
        snip_lbl = Gtk.Label(label=snippet, xalign=0)
        snip_lbl.add_css_class("dim-label")
        snip_lbl.add_css_class("caption")
        snip_lbl.set_ellipsize(3)
        snip_lbl.set_hexpand(True)
        bot.append(snip_lbl)

        if conv.unread_count > 0:
            badge = Gtk.Label(label=str(conv.unread_count))
            badge.add_css_class("unread-badge")
            bot.append(badge)
        mid.append(bot)

        box.append(mid)
        row.set_child(box)
        return row

    def _on_conv_selected(self, _lb: Gtk.ListBox, row: Optional[Gtk.ListBoxRow]) -> None:
        if row is None:
            return
        peer_uri = getattr(row, "peer_uri", None)
        account_id = getattr(row, "account_id", 0)
        if peer_uri and (peer_uri.lower(), account_id) != ((self.current_peer_uri or "").lower(), self.current_account_id):
            self.current_peer_uri = peer_uri
            self.current_account_id = account_id
            self.current_target = peer_uri
            self.controller.storage.mark_conversation_read(peer_uri, account_id=account_id)
            self.on_unread_changed()
            self.refresh_thread()
            GLib.idle_add(self.refresh_conversations)

    def refresh_thread(self) -> None:
        if not self.current_peer_uri:
            self.empty_thread.set_visible(True)
            self.thread_box.set_visible(False)
            return

        self.empty_thread.set_visible(False)
        self.thread_box.set_visible(True)

        name = self.controller.storage.resolve_name(self.current_peer_uri)
        self.peer_avatar.set_text(name)
        self.peer_title.set_label(name)
        self.peer_subtitle.set_label(self.current_peer_uri)

        while True:
            ch = self.msg_container.get_first_child()
            if ch is None:
                break
            self.msg_container.remove(ch)

        msgs = self.controller.storage.get_messages(self.current_peer_uri, account_id=self.current_account_id)
        for m in msgs:
            self.msg_container.append(self._build_bubble(m))

        GLib.idle_add(self._scroll_to_bottom)

    def _scroll_to_bottom(self) -> bool:
        adj = self.msg_scroll.get_vadjustment()
        adj.set_value(adj.get_upper())
        return False

    def _build_bubble(self, msg: ChatMessage) -> Gtk.Box:
        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        is_out = msg.direction == "out"
        outer.set_halign(Gtk.Align.END if is_out else Gtk.Align.START)

        bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        bubble.add_css_class("chat-bubble-out" if is_out else "chat-bubble-in")

        body = Gtk.Label(label=msg.body, xalign=0)
        body.set_wrap(True)
        body.set_max_width_chars(46)
        body.set_selectable(True)
        bubble.append(body)

        ts = datetime.datetime.fromtimestamp(msg.timestamp).strftime("%d.%m %H:%M")
        meta = ts
        if is_out:
            meta += f"  {STATUS_ICONS.get(msg.status, '')}"
        meta_lbl = Gtk.Label(label=meta, xalign=1 if is_out else 0)
        meta_lbl.add_css_class("chat-meta")
        bubble.append(meta_lbl)

        outer.append(bubble)
        return outer

    def _send_current(self) -> None:
        if not self.current_peer_uri:
            return
        text = self.msg_entry.get_text().strip()
        if not text:
            return
        if self.controller.send_sip_message(self.current_target, text, account_id=self.current_account_id):
            self.msg_entry.set_text("")

    def _call_current(self, with_video: bool) -> None:
        if self.current_peer_uri:
            self.on_start_call(self.current_target, with_video, self.current_account_id)

    def _on_delete_thread(self, _btn: Gtk.Button) -> None:
        if not self.current_peer_uri:
            return
        self.controller.storage.delete_conversation(self.current_peer_uri, account_id=self.current_account_id)
        self.current_peer_uri = None
        self.on_unread_changed()
        self.refresh_conversations()
        self.refresh_thread()

    def _on_new_chat_clicked(self, _btn: Gtk.Button) -> None:
        parent = self.get_root()
        win = Adw.Window(title="Новый SIP-чат", modal=True, transient_for=parent)
        win.set_default_size(380, -1)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.append(Adw.HeaderBar())

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.set_margin_top(14)
        content.set_margin_bottom(16)
        content.set_margin_start(16)
        content.set_margin_end(16)

        lbl = Gtk.Label(label="Укажите SIP-адрес или номер получателя:", xalign=0)
        content.append(lbl)

        entry = Gtk.Entry(placeholder_text="sip:alice@example.com")
        content.append(entry)

        open_btn = Gtk.Button(label="Открыть чат")
        open_btn.add_css_class("suggested-action")

        def _open(_w):
            uri = entry.get_text().strip()
            if uri:
                self.open_peer(uri)
                win.close()

        open_btn.connect("clicked", _open)
        entry.connect("activate", _open)
        content.append(open_btn)

        box.append(content)
        win.set_content(box)
        from ..i18n import translate_gtk_tree
        translate_gtk_tree(win)
        win.present()
