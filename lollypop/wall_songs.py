# This file is part of our own version of Lollypop, started 26 Dec 2026.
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

from gi.repository import Gdk, GObject, Gtk, Pango

from lollypop.wall_theme import ms


class SongsPage(Gtk.ScrolledWindow):
    """
        Every song in a list. A click plays it, a click on its star marks it
    """
    __gsignals__ = {
        "play": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "star": (GObject.SignalFlags.RUN_FIRST, None,
                 (GObject.TYPE_PYOBJECT,)),
        "menu": (GObject.SignalFlags.RUN_FIRST, None,
                 (GObject.TYPE_PYOBJECT, GObject.TYPE_PYOBJECT)),
    }

    def __init__(self, library):
        """
            Init page
            @param library as Library
        """
        Gtk.ScrolledWindow.__init__(self)
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.__rows = []
        self.__playing = 0
        self.__model = Gtk.ListStore(str, str, str, str, str, int)
        self.__view = Gtk.TreeView.new_with_model(self.__model)
        self.__view.set_headers_visible(False)
        self.__view.set_enable_search(False)
        self.__view.set_activate_on_single_click(True)
        self.__view.set_fixed_height_mode(True)
        self.__view.get_selection().set_mode(Gtk.SelectionMode.NONE)
        # The three in the middle share what room there is. They ask for
        # little, because no window can be narrower than its list
        for (i, width, expand, color, right) in (
                (0, 46, False, "#eef0f3", False),
                (1, 210, True, "#eef0f3", False),
                (2, 140, True, "#a9aeb7", False),
                (3, 140, True, "#a9aeb7", False),
                (4, 84, False, "#a9aeb7", True)):
            cell = Gtk.CellRendererText(ypad=9, xpad=10, foreground=color,
                                        ellipsize=Pango.EllipsizeMode.END,
                                        xalign=1 if right else 0)
            column = Gtk.TreeViewColumn("", cell, text=i, weight=5)
            column.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
            column.set_fixed_width(width)
            column.set_expand(expand)
            self.__view.append_column(column)
        self.__view.connect("row-activated", self.__on_row_activated)
        self.__view.connect("button-press-event", self.__on_press)
        self.__view.show()
        self.add(self.__view)

    def show_rows(self, rows):
        """
            Show songs
            @param rows as [Row]
        """
        self.__rows = rows
        self.__view.set_model(None)
        self.__model.clear()
        for row in rows:
            self.__model.append(["\u2605" if row.starred else "\u2606",
                                 row.name, row.artists, row.album,
                                 ms(row.duration), self.__weight(row)])
        self.__view.set_model(self.__model)
        self.get_vadjustment().set_value(0)

    def set_playing(self, track_id):
        """
            Mark the song that plays
            @param track_id as int
        """
        (before, self.__playing) = (self.__playing, track_id)
        for (i, row) in enumerate(self.__rows):
            if row.track_id in (before, track_id):
                self.__model[i][5] = self.__weight(row)

    def update_star(self, track_id, starred):
        """
            Show or take a star
            @param track_id as int
            @param starred as bool
        """
        for (i, row) in enumerate(self.__rows):
            if row.track_id == track_id:
                row.starred = starred
                if i < len(self.__model):
                    self.__model[i][0] = "\u2605" if starred else "\u2606"

    def __weight(self, row):
        return 700 if row.track_id == self.__playing else 400

    def __on_row_activated(self, view, path, column):
        self.emit("play", path.get_indices()[0])

    def __on_press(self, view, event):
        """
            Handle the star and the right button before the list does
            @param view as Gtk.TreeView
            @param event as Gdk.EventButton
        """
        found = view.get_path_at_pos(int(event.x), int(event.y))
        if found is None or event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        (path, column) = found[:2]
        row = self.__rows[path.get_indices()[0]]
        if event.button == 3:
            self.emit("menu", None, row)
            return True
        if event.button == 1 and column is view.get_column(0):
            self.emit("star", row)
            return True
        return False
