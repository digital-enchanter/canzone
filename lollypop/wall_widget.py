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

from gi.repository import Gio, GLib, GObject

from json import dumps
from time import time

from lollypop.define import App
from lollypop.wall_accent import accent
from lollypop.wall_theme import tone

FOLLOW = 6        # how many of the songs that follow are told


class Desk(GObject.Object):
    """
        Tells the desktop's widget what plays, and does what it asks for.
        Both go over the desktop's message bus as the application's actions:
        "now" holds everything the widget draws, as JSON
    """

    def __init__(self, window):
        """
            Init desk
            @param window as WallWindow
        """
        GObject.Object.__init__(self)
        self.__window = window
        self.__cover = ("", "")
        self.__soon_id = None
        self.__now = Gio.SimpleAction.new_stateful(
            "now", None, GLib.Variant("s", "{}"))
        App().add_action(self.__now)
        for (name, kind, method) in (
                ("star", None, lambda *x: window.star_current()),
                ("jump", "i", self.__on_jump),
                ("seek-to", "i", lambda a, v: App().player.seek(
                    max(0, v.get_int32())))):
            action = Gio.SimpleAction.new(
                name, GLib.VariantType.new(kind) if kind else None)
            action.connect("activate", method)
            App().add_action(action)
        player = App().player
        for signal in ("status-changed", "seeked"):
            player.connect(signal, lambda *x: self.tell())
        window.line.connect("changed", lambda x: self.tell())
        window.covers.connect("loaded", self.__on_loaded)
        accent.connect("changed", lambda x: self.tell())
        self.tell()

    def tell(self):
        """
            Tell what plays, once everything has settled
        """
        if self.__soon_id is None:
            self.__soon_id = GLib.timeout_add(120, self.__tell)

#######################
# PRIVATE             #
#######################
    def __tell(self):
        """
            Put together what the widget shows
        """
        self.__soon_id = None
        player = App().player
        pieces = self.__window.line.pieces
        track = player.current_track
        if track.id is None or not pieces:
            self.__say({})
            return False
        (songs, wanted) = ([], None)
        for (i, piece) in enumerate(pieces[:FOLLOW + 1]):
            row = piece.row
            cover = self.__window.covers.get(row.key) if row else None
            color = cover.color if cover is not None else accent.left_by(
                row.record, "#4a5568") if row and\
                self.__window.covers.is_missing(row.key) else "#4a5568"
            songs.append({
                "name": row.name if row else piece.track.name,
                "artists": row.artists if row else "",
                "seconds": round(piece.seconds),
                "ground": css(tone(color, 0.27 if i == 0 else 0.22, 0.38)),
                "played": css(tone(color, 0.46, 0.42))})
            if i == 0 and row is not None:
                wanted = row.key
        if wanted is not None and self.__cover[0] != wanted:
            # The picture comes in a moment, as a file the desktop can read
            self.__cover = (wanted, "")
            self.__window.covers.save(wanted, 240, self.__on_saved)
        position = player.position
        self.__say({
            "songs": songs, "cover": self.__cover[1],
            "plays": player.is_playing,
            "star": self.__window.library.is_starred(track.id)
            if track.id >= 0 else False,
            "position": round(max(0, position) / 1000, 1), "at": time()})
        return False

    def __say(self, what):
        self.__now.set_state(GLib.Variant("s", dumps(what,
                                                     ensure_ascii=False)))

    def __on_saved(self, key, path):
        """
            The cover is there as a file
            @param key as str
            @param path as str/None
        """
        if self.__cover[0] == key:
            self.__cover = (key, path or "")
            self.tell()
        return False

    def __on_jump(self, action, value):
        """
            Play a song that follows
            @param action as Gio.SimpleAction
            @param value as GLib.Variant => its place on the line
        """
        pieces = self.__window.line.pieces
        if 0 < value.get_int32() < len(pieces):
            App().player.load(pieces[value.get_int32()].track)

    def __on_loaded(self, covers, key):
        """
            A cover came in: its colour may be on the widget
            @param covers as Covers
            @param key as str
        """
        if any(piece.row is not None and piece.row.key == key
               for piece in self.__window.line.pieces[:FOLLOW + 1]):
            self.tell()


def css(color):
    return "#%02x%02x%02x" % tuple(round(v * 255) for v in color)
