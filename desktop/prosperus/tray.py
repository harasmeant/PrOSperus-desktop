# SPDX-License-Identifier: GPL-3.0-only
"""Bandeja del sistema (StatusNotifierItem): el escritorio hace de vigilante y de anfitrión.

Discord, Steam, Telegram… dejan aquí su icono al cerrar la ventana. Sin vigilante en el bus
no tienen dónde ponerlo y quedan abiertas sin forma de volver a ellas.
"""
from gi.repository import Gio, GLib

ITEM = 'org.kde.StatusNotifierItem'
WATCHER_XML = """<node><interface name="org.kde.StatusNotifierWatcher">
<method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
<method name="RegisterStatusNotifierHost"><arg type="s" direction="in"/></method>
<property name="RegisteredStatusNotifierItems" type="as" access="read"/>
<property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
<property name="ProtocolVersion" type="i" access="read"/>
<signal name="StatusNotifierItemRegistered"><arg type="s"/></signal>
<signal name="StatusNotifierItemUnregistered"><arg type="s"/></signal>
<signal name="StatusNotifierHostRegistered"/>
</interface></node>"""


def split_address(argument, sender):
    """(servicio, ruta) de lo que manda una aplicación: un nombre de bus o una ruta de objeto."""
    if argument.startswith('/'):
        return sender, argument
    return argument, '/StatusNotifierItem'


def argb_to_bgra(data):
    """IconPixmap llega en ARGB de red; QImage.Format_ARGB32 en x86 espera B, G, R, A."""
    data = bytes(data); out = bytearray(len(data))
    out[0::4], out[1::4], out[2::4], out[3::4] = data[3::4], data[2::4], data[1::4], data[0::4]
    return bytes(out)


def menu_entries(layout):
    """[(id, texto, activo, separador, hijos)] del árbol de com.canonical.dbusmenu ya desempaquetado."""
    entries = []
    for child in layout[2]:
        child_id, props, children = child
        if not props.get('visible', True):
            continue
        entries.append((child_id, props.get('label', '').replace('__', '\0').replace('_', '').replace('\0', '_'),
                        props.get('enabled', True), props.get('type') == 'separator',
                        menu_entries(child) if props.get('children-display') == 'submenu' else []))
    return entries


class Tray:
    """Mantiene {clave: datos} de los iconos de la bandeja y avisa con changed() al cambiar."""

    def __init__(self, changed):
        self.items = {}
        self.changed = changed
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        info = Gio.DBusNodeInfo.new_for_xml(WATCHER_XML).interfaces[0]
        self.bus.register_object('/StatusNotifierWatcher', info, self._method, self._property, None)
        # shortcut: si otro programa ya es el vigilante (waybar…), no hay bandeja aquí; leerla de él si llega a pasar.
        Gio.bus_own_name_on_connection(self.bus, 'org.kde.StatusNotifierWatcher',
                                       Gio.BusNameOwnerFlags.NONE, None, None)

    def _method(self, bus, sender, path, interface, method, params, invocation):
        if method == 'RegisterStatusNotifierItem':
            self.add(*split_address(params.unpack()[0], sender))
        invocation.return_value(None)

    def _property(self, bus, sender, path, interface, name):
        if name == 'RegisteredStatusNotifierItems':
            return GLib.Variant('as', [s + p for s, p in self.items])
        return GLib.Variant('b', True) if name == 'IsStatusNotifierHostRegistered' else GLib.Variant('i', 0)

    def _emit(self, signal, key):
        self.bus.emit_signal(None, '/StatusNotifierWatcher', 'org.kde.StatusNotifierWatcher', signal,
                             GLib.Variant('(s)', (key[0] + key[1],)))

    def add(self, service, path):
        key = (service, path)
        if key in self.items:
            return
        item = self.items[key] = {'service': service, 'path': path, 'title': service, 'icon_name': '',
                                  'theme_path': '', 'pixmap': None, 'menu': '', 'is_menu': False}
        item['subscription'] = self.bus.signal_subscribe(service, ITEM, None, path, None, Gio.DBusSignalFlags.NONE,
                                                         lambda *args: self.refresh(key))
        item['watch'] = Gio.bus_watch_name_on_connection(self.bus, service, Gio.BusNameWatcherFlags.NONE,
                                                         None, lambda *args: self.remove(key))
        self._emit('StatusNotifierItemRegistered', key)
        self.refresh(key)

    def remove(self, key):
        item = self.items.pop(key, None)
        if item:
            self.bus.signal_unsubscribe(item['subscription']); Gio.bus_unwatch_name(item['watch'])
            self._emit('StatusNotifierItemUnregistered', key)
            self.changed()

    def refresh(self, key):
        def done(bus, result):
            try:
                props = bus.call_finish(result).unpack()[0]
            except GLib.Error:
                return
            item = self.items.get(key)
            if item is None:
                return
            pixmaps = props.get('IconPixmap') or []
            tooltip = props.get('ToolTip')
            item.update(title=(tooltip[2] if tooltip and tooltip[2] else props.get('Title') or props.get('Id') or key[0]),
                        icon_name=props.get('IconName', ''), theme_path=props.get('IconThemePath', ''),
                        pixmap=max(pixmaps, key=lambda p: p[0] * p[1]) if pixmaps else None,
                        menu=props.get('Menu', ''), is_menu=props.get('ItemIsMenu', False),
                        passive=props.get('Status') == 'Passive')
            self.changed()
        self.bus.call(key[0], key[1], 'org.freedesktop.DBus.Properties', 'GetAll', GLib.Variant('(s)', (ITEM,)),
                      None, Gio.DBusCallFlags.NONE, 2000, None, done)

    def activate(self, key, x, y, on_fail):
        """Clic izquierdo: Activate; si la aplicación no lo atiende, on_fail() abre su menú."""
        def done(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error:
                on_fail()
        self.bus.call(key[0], key[1], ITEM, 'Activate', GLib.Variant('(ii)', (x, y)),
                      None, Gio.DBusCallFlags.NONE, 2000, None, done)

    def menu(self, key):
        """Entradas del menú de la aplicación; [] si no tiene o no contesta."""
        item = self.items.get(key)
        if not item or not item['menu']:
            return []
        try:
            self.bus.call_sync(key[0], item['menu'], 'com.canonical.dbusmenu', 'AboutToShow',
                               GLib.Variant('(i)', (0,)), None, Gio.DBusCallFlags.NONE, 1000, None)
        except GLib.Error:
            pass  # opcional en el protocolo
        try:
            layout = self.bus.call_sync(key[0], item['menu'], 'com.canonical.dbusmenu', 'GetLayout',
                                        GLib.Variant('(iias)', (0, -1, [])), None, Gio.DBusCallFlags.NONE,
                                        1000, None).unpack()[1]
        except GLib.Error:
            return []
        return menu_entries(layout)

    def menu_clicked(self, key, entry_id):
        self.bus.call(key[0], self.items[key]['menu'], 'com.canonical.dbusmenu', 'Event',
                      GLib.Variant('(isvu)', (entry_id, 'clicked', GLib.Variant('i', 0), 0)),
                      None, Gio.DBusCallFlags.NONE, 1000, None, None)
