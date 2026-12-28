# Copyright (c) 2014-2021 Cedric Bellegarde <cedric.bellegarde@adishatz.org>
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>.

from gi.repository import Gio, GLib, Gtk

from lollypop.define import App, ScanType


class ApplicationActions:
    """
        What the keyboard, and other programs of the session, can ask for.
        The window hears its own keys itself (see WallWindow)
    """

    def __init__(self):
        """
            Init actions
        """
        for (name, action) in (
                ("settings", lambda *x: App().window.show_settings()),
                ("update_db", lambda *x: App().scanner.update(ScanType.FULL)),
                ("quit", lambda *x: App().quit(True))):
            self.__add(name, None, action)
        self.__add("seek", "i", self.__on_seek)
        self.__add("shortcut", "s", self.__on_shortcut)
        is_rtl = Gtk.Widget.get_default_direction() == Gtk.TextDirection.RTL
        for (name, keys) in (
                ("update_db", ["<Control>u"]),
                ("settings", ["<Control>comma"]),
                ("quit", ["<Control>q"]),
                ("shortcut::go_back", ["<Alt>Right" if is_rtl else
                                       "<Alt>Left", "Back"]),
                ("shortcut::next_album", ["<Control>n"]),
                ("shortcut::loved", ["<Alt>l"]),
                ("shortcut::volume_up", ["<Shift><Alt>Up"]),
                ("shortcut::volume_down", ["<Shift><Alt>Down"])):
            App().set_accels_for_action("app." + name, keys)

#######################
# PRIVATE             #
#######################
    def __add(self, name, kind, on_activate):
        """
            Make an action
            @param name as str
            @param kind as str/None => what comes with it
            @param on_activate as function
        """
        action = Gio.SimpleAction.new(name, None if kind is None else
                                      GLib.VariantType.new(kind))
        action.connect("activate", on_activate)
        App().add_action(action)

    def __on_seek(self, action, value):
        """
            Go further in the song, or back
            @param action as Gio.SimpleAction
            @param value as GLib.Variant => ms
        """
        player = App().player
        if player.current_track.id is not None:
            player.seek(max(0, player.position + value.get_int32()))

    def __on_shortcut(self, action, value):
        """
            One of the things that have a name
            @param action as Gio.SimpleAction
            @param value as GLib.Variant => str
        """
        (what, player, window) = (value.get_string(), App().player,
                                  App().window)
        if what == "play_pause":
            player.play_pause()
        elif what == "play":
            player.play()
        elif what == "stop":
            player.pause()
        elif what == "next":
            player.next()
        elif what == "prev":
            player.prev()
        elif what == "next_album":
            player.skip_album()
        elif what == "loved":
            window.star_current()
        elif what == "go_back":
            window.go_back()
        elif what in ("volume_up", "volume_down"):
            player.set_volume(player.volume + (
                0.05 if what == "volume_up" else -0.05))
