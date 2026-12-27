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

from gi.repository import GObject, GLib

from lollypop.define import App
from lollypop.search_index import SearchIndex
from lollypop.sqlcursor import SqlCursor


class LocalSearch(GObject.Object):
    """
        Local search
    """
    __gsignals__ = {
        "match-artist": (GObject.SignalFlags.RUN_FIRST, None, (int, int)),
        "match-album": (GObject.SignalFlags.RUN_FIRST, None, (int, int)),
        "match-track": (GObject.SignalFlags.RUN_FIRST, None, (int, int)),
        "finished": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self):
        """
            Init search
        """
        GObject.Object.__init__(self)
        self.__index = None
        App().scanner.connect("updated", self.__on_library_changed)
        App().scanner.connect("scan-finished", self.__on_library_changed)

    def get(self, search, storage_type, cancellable):
        """
            Get match for search
            @param search as str
            @param storage_type as StorageType
            @param cancellable as Gio.Cancellable
        """
        def deliver():
            # All in one go: handed over one by one, each result waits for
            # the window to redraw, seconds for what was found in 0.1 s
            if not cancellable.is_cancelled():
                for (signal, item_ids) in (("match-artist", artist_ids[:25]),
                                           ("match-album", album_ids[:25]),
                                           ("match-track", track_ids)):
                    for item_id in item_ids:
                        self.emit(signal, item_id, storage_type)
            self.emit("finished")

        index = self.__index
        if index is None:
            index = self.__index = self.__load_index()
        (artist_ids, album_ids, track_ids, name) =\
            index.search(search, storage_type)
        # Ahead of the pictures another page may still be loading
        GLib.idle_add(deliver, priority=GLib.PRIORITY_DEFAULT)

#######################
# PRIVATE             #
#######################
    def __load_index(self):
        """
            Read the names in the library
            @return SearchIndex
        """
        with SqlCursor(App().db) as sql:
            songs = list(sql.execute(
                "SELECT tracks.rowid, tracks.album_id, tracks.storage_type,\
                        tracks.name,\
                        (SELECT group_concat(artists.name, ' ')\
                         FROM artists, track_artists\
                         WHERE track_artists.track_id=tracks.rowid\
                         AND artists.rowid=track_artists.artist_id),\
                        albums.name\
                 FROM tracks, albums\
                 WHERE albums.rowid=tracks.album_id\
                 ORDER BY albums.year, albums.name,\
                          tracks.discnumber, tracks.tracknumber"))
            albums = list(sql.execute(
                "SELECT albums.rowid, albums.storage_type, albums.name,\
                        (SELECT group_concat(artists.name, ' ')\
                         FROM artists, album_artists\
                         WHERE album_artists.album_id=albums.rowid\
                         AND artists.rowid=album_artists.artist_id)\
                 FROM albums ORDER BY albums.year, albums.name"))
            artists = {}
            for (artist_id, storage_type, name) in sql.execute(
                    "SELECT artists.rowid, albums.storage_type, artists.name\
                     FROM artists, album_artists, albums\
                     WHERE album_artists.artist_id=artists.rowid\
                     AND album_artists.album_id=albums.rowid\
                     ORDER BY artists.name"):
                known = artists.get(artist_id, (0, name))[0]
                artists[artist_id] = (known | storage_type, name)
        return SearchIndex(songs, albums,
                           [(i, *values) for (i, values) in artists.items()])

    def __on_library_changed(self, *ignore):
        """
            Read the names again at the next search
        """
        self.__index = None
