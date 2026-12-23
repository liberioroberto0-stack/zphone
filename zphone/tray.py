from __future__ import annotations

import os
from typing import Callable, Optional

from gi.repository import Gio, GLib

from .i18n import tr

SNI_XML = """
<node>
  <interface name='org.kde.StatusNotifierItem'>
    <property name='Category' type='s' access='read'/>
    <property name='Id' type='s' access='read'/>
    <property name='Title' type='s' access='read'/>
    <property name='Status' type='s' access='read'/>
    <property name='IconName' type='s' access='read'/>
    <property name='AttentionIconName' type='s' access='read'/>
    <property name='ToolTip' type='(sa(iiay)ss)' access='read'/>
    <property name='ItemIsMenu' type='b' access='read'/>
    <property name='Menu' type='o' access='read'/>
    <method name='Activate'>
      <arg name='x' type='i' direction='in'/>
      <arg name='y' type='i' direction='in'/>
    </method>
    <method name='SecondaryActivate'>
      <arg name='x' type='i' direction='in'/>
      <arg name='y' type='i' direction='in'/>
    </method>
    <signal name='NewIcon'/>
    <signal name='NewToolTip'/>
    <signal name='NewStatus'>
      <arg name='status' type='s'/>
    </signal>
  </interface>
</node>
"""

DBUSMENU_XML = """
<node>
  <interface name='com.canonical.dbusmenu'>
    <property name='Version' type='u' access='read'/>
    <property name='Status' type='s' access='read'/>
    <method name='GetLayout'>
      <arg name='parentId' type='i' direction='in'/>
      <arg name='recursionDepth' type='i' direction='in'/>
      <arg name='propertyNames' type='as' direction='in'/>
      <arg name='revision' type='u' direction='out'/>
      <arg name='layout' type='(ia{sv}av)' direction='out'/>
    </method>
    <method name='GetGroupProperties'>
      <arg name='ids' type='ai' direction='in'/>
      <arg name='propertyNames' type='as' direction='in'/>
      <arg name='properties' type='a(ia{sv})' direction='out'/>
    </method>
    <method name='Event'>
      <arg name='id' type='i' direction='in'/>
      <arg name='eventId' type='s' direction='in'/>
      <arg name='data' type='v' direction='in'/>
      <arg name='timestamp' type='u' direction='in'/>
    </method>
    <method name='AboutToShow'>
      <arg name='id' type='i' direction='in'/>
      <arg name='needUpdate' type='b' direction='out'/>
    </method>
    <signal name='LayoutUpdated'>
      <arg name='revision' type='u'/>
      <arg name='parent' type='i'/>
    </signal>
  </interface>
</node>
"""


class SystemTrayIcon:
    """Native Freedesktop/KDE StatusNotifierItem tray icon over Gio.DBus (works on GNOME AppIndicator & KDE)."""

    def __init__(
        self,
        on_toggle_window: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._on_toggle_window = on_toggle_window
        self._on_quit = on_quit
        self._conn: Optional[Gio.DBusConnection] = None
        self._sni_reg_id = 0
        self._menu_reg_id = 0
        self._bus_name_id = 0
        self.is_registered = False

        self._status = "Active"
        self._icon_name = "call-start-symbolic"
        self._tooltip_title = "ZPhone"
        self._tooltip_body = "SIP / ZRTP Softphone"
        self._menu_revision = 1
        self._status_label = tr("SIP: не подключён")

        self._register()

    def _register(self) -> None:
        try:
            self._conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except Exception:
            self._conn = None
            return

        pid = os.getpid()
        self._bus_name = f"org.kde.StatusNotifierItem-{pid}-1"
        self._bus_name_id = Gio.bus_own_name_on_connection(
            self._conn,
            self._bus_name,
            Gio.BusNameOwnerFlags.NONE,
            self._on_name_acquired,
            None,
        )

        sni_info = Gio.DBusNodeInfo.new_for_xml(SNI_XML)
        menu_info = Gio.DBusNodeInfo.new_for_xml(DBUSMENU_XML)

        self._sni_reg_id = self._conn.register_object(
            "/StatusNotifierItem",
            sni_info.interfaces[0],
            self._handle_sni_call,
            self._handle_sni_get_prop,
            None,
        )
        self._menu_reg_id = self._conn.register_object(
            "/MenuBar",
            menu_info.interfaces[0],
            self._handle_menu_call,
            self._handle_menu_get_prop,
            None,
        )

    def _on_name_acquired(self, conn: Gio.DBusConnection, name: str) -> None:
        try:
            conn.call(
                "org.kde.StatusNotifierWatcher",
                "/StatusNotifierWatcher",
                "org.kde.StatusNotifierWatcher",
                "RegisterStatusNotifierItem",
                GLib.Variant("(s)", (name,)),
                None,
                Gio.DBusCallFlags.NONE,
                1000,
                None,
                self._on_sni_registered,
            )
        except Exception:
            self.is_registered = False

    def _on_sni_registered(self, conn: Gio.DBusConnection, res: Gio.AsyncResult) -> None:
        try:
            conn.call_finish(res)
            self.is_registered = True
        except Exception:
            self.is_registered = False

    def update_state(self, status_text: str, attention: bool = False) -> None:
        self._tooltip_body = status_text
        self._status_label = status_text
        self._status = "NeedsAttention" if attention else "Active"
        self._icon_name = "call-incoming-symbolic" if attention else "call-start-symbolic"
        self._menu_revision += 1
        if not self._conn:
            return
        try:
            self._conn.emit_signal(
                None, "/StatusNotifierItem", "org.kde.StatusNotifierItem", "NewIcon", None
            )
            self._conn.emit_signal(
                None, "/StatusNotifierItem", "org.kde.StatusNotifierItem", "NewToolTip", None
            )
            self._conn.emit_signal(
                None,
                "/StatusNotifierItem",
                "org.kde.StatusNotifierItem",
                "NewStatus",
                GLib.Variant("(s)", (self._status,)),
            )
            self._conn.emit_signal(
                None,
                "/MenuBar",
                "com.canonical.dbusmenu",
                "LayoutUpdated",
                GLib.Variant("(ui)", (self._menu_revision, 0)),
            )
        except Exception:
            pass

    def destroy(self) -> None:
        self.is_registered = False
        if self._conn:
            if self._sni_reg_id:
                try:
                    self._conn.unregister_object(self._sni_reg_id)
                except Exception:
                    pass
                self._sni_reg_id = 0
            if self._menu_reg_id:
                try:
                    self._conn.unregister_object(self._menu_reg_id)
                except Exception:
                    pass
                self._menu_reg_id = 0
            self._conn = None
        if self._bus_name_id:
            try:
                Gio.bus_unown_name(self._bus_name_id)
            except Exception:
                pass
            self._bus_name_id = 0

    # SNI D-Bus handlers
    def _handle_sni_call(self, _conn, _sender, _path, _iface, method, _params, invocation):
        if method in ("Activate", "SecondaryActivate"):
            GLib.idle_add(self._on_toggle_window)
        invocation.return_value(None)

    def _handle_sni_get_prop(self, _conn, _sender, _path, _iface, prop):
        if prop == "Category":
            return GLib.Variant("s", "Communications")
        if prop == "Id":
            return GLib.Variant("s", "zphone")
        if prop == "Title":
            return GLib.Variant("s", "ZPhone")
        if prop == "Status":
            return GLib.Variant("s", self._status)
        if prop == "IconName":
            return GLib.Variant("s", self._icon_name)
        if prop == "AttentionIconName":
            return GLib.Variant("s", "call-incoming-symbolic")
        if prop == "ItemIsMenu":
            return GLib.Variant("b", False)
        if prop == "Menu":
            return GLib.Variant("o", "/MenuBar")
        if prop == "ToolTip":
            return GLib.Variant(
                "(sa(iiay)ss)",
                (self._icon_name, [], self._tooltip_title, self._tooltip_body),
            )
        return None

    # DBusMenu handlers
    def _menu_item(self, item_id: int, props: dict, children=None):
        vprops = {k: GLib.Variant("s", v) if isinstance(v, str) else GLib.Variant("b", v) for k, v in props.items()}
        vchildren = [GLib.Variant("(ia{sv}av)", c) for c in (children or [])]
        return (item_id, vprops, vchildren)

    def _build_menu_layout(self):
        items = [
            self._menu_item(1, {"label": self._status_label, "enabled": False}),
            self._menu_item(2, {"type": "separator"}),
            self._menu_item(3, {"label": tr("Показать / скрыть ZPhone"), "enabled": True}),
            self._menu_item(4, {"label": tr("Выход"), "enabled": True}),
        ]
        return self._menu_item(0, {"children-display": "submenu"}, items)

    def _handle_menu_call(self, _conn, _sender, _path, _iface, method, params, invocation):
        if method == "GetLayout":
            layout = self._build_menu_layout()
            invocation.return_value(GLib.Variant("(u(ia{sv}av))", (self._menu_revision, layout)))
        elif method == "GetGroupProperties":
            invocation.return_value(GLib.Variant("(a(ia{sv}))", ([],)))
        elif method == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (False,)))
        elif method == "Event":
            item_id, event_id, _data, _ts = params.unpack()
            if event_id == "clicked":
                if item_id == 3:
                    GLib.idle_add(self._on_toggle_window)
                elif item_id == 4:
                    GLib.idle_add(self._on_quit)
            invocation.return_value(None)
        else:
            invocation.return_value(None)

    def _handle_menu_get_prop(self, _conn, _sender, _path, _iface, prop):
        if prop == "Version":
            return GLib.Variant("u", 3)
        if prop == "Status":
            return GLib.Variant("s", "normal")
        return None
